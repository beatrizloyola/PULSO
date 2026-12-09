"""Gera o indicador de possível subnotificação por bairro — US39.

Uso:
    cd backend
    source .venv/bin/activate          # requirements-analysis.txt
    python scripts/gerar_subnotificacao.py
    python scripts/gerar_subnotificacao.py --temporadas 2024 2025 --sem-figuras --saida /tmp/us39

Fontes:

- **US04** (via painel da US24): casos não descartados por bairro × SE, chuva por
  DS, temperatura e população proxy 2010;
- **US21**: ``us21_bairros.csv`` (cluster/perfil por bairro);
- **US20**: ``us20_lisa_bairro_temporada.csv`` (quadrante LISA por temporada);
- **US09**: IDH 2010 por bairro;
- **SINAN bruto** (CKAN, os mesmos CSVs anuais da US04, em ``app/data/cache``):
  unidade notificadora, classificação, critério, internação e datas;
- **CNES** (OpenDataSUS, cadastro nacional de estabelecimentos): natureza
  jurídica de cada unidade notificadora.

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us39_razao_temporada.csv        observado × esperado dos pares, suavizado
    us39_notificacao_temporada.csv  rede, critério, internação e atraso
    us39_sinalizacao.csv            rótulo walk-forward por temporada-alvo
    us39_bairros.csv                rótulo vigente (handoff US22/US26/US31)
    us39_associacoes.csv            Spearman razão × fatores de H1
    us39_razao_vs_idh.png
    us39_mapa_sinalizacao.png
    us39_meta.json
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "notebooks"))
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

import _comum  # noqa: E402
import analise_bairro  # noqa: E402
import build_sinan_historico as sinan  # noqa: E402
import gerar_glm  # noqa: E402
import glm_contagem  # noqa: E402
import subnotificacao as sub  # noqa: E402
from app import config  # noqa: E402

SAIDA_PADRAO = _comum.SAIDAS_DIR
PERFIS_US21 = _comum.SAIDAS_DIR / "us21_bairros.csv"
LISA_US20 = _comum.SAIDAS_DIR / "us20_lisa_bairro_temporada.csv"
CNES_URL = "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/CNES/cnes_estabelecimentos.zip"
CNES_CACHE = config.CACHE_DIR / "cnes_estabelecimentos.zip"
ANOS_SINAN = sinan.ANOS


# --------------------------------------------------------------------------
# Leitura das fontes
# --------------------------------------------------------------------------

def baixar_cnes(caminho: Path = CNES_CACHE) -> Path:
    """Baixa o cadastro nacional do CNES uma vez para o cache."""
    if caminho.exists():
        return caminho
    print(f"baixando CNES de {CNES_URL} ...")
    resposta = requests.get(CNES_URL, timeout=600)
    resposta.raise_for_status()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(resposta.content)
    return caminho


def carregar_cnes(caminho: Path | None = None) -> pd.DataFrame:
    """CNES → natureza (pública, privada, sem fins lucrativos)."""
    caminho = baixar_cnes() if caminho is None else Path(caminho)
    with zipfile.ZipFile(caminho) as arquivo:
        nome = next(n for n in arquivo.namelist() if n.endswith(".csv"))
        bruto = pd.read_csv(
            arquivo.open(nome), sep=";", dtype=str, encoding="latin-1",
            usecols=["CO_CNES", "CO_NATUREZA_JUR"],
        )
    df = pd.DataFrame({
        "cnes": pd.to_numeric(bruto["CO_CNES"], errors="coerce"),
        "natureza": bruto["CO_NATUREZA_JUR"].map(sub.classificar_natureza),
    }).dropna(subset=["cnes"])
    df["cnes"] = df["cnes"].astype("int64")
    return df.drop_duplicates("cnes").reset_index(drop=True)


def _numero(serie: pd.Series) -> pd.Series:
    return pd.to_numeric(serie, errors="coerce")


def carregar_notificacoes(anos: list[int] = ANOS_SINAN) -> tuple[pd.DataFrame, dict]:
    """Notificações de residentes do Recife, uma por linha, com bairro canônico.

    Usa o mesmo filtro de residência e as mesmas colunas da US04
    (``build_sinan_historico``); aqui **não** se removem os descartados, porque
    eles entram na fração descartada e na rede.
    """
    chaves = set(analise_bairro.carregar_bairros()["key"])
    partes, relatorio = [], {}
    for ano in anos:
        df = sinan._read_year(ano)
        resi = sinan._col(df, ["id_mn_resi", "co_municipio_residencia"])
        municip = sinan._col(df, ["id_municip", "co_municipio_notificacao"])
        df, _ = sinan._filtrar_municipio(df, resi, municip)
        col = {
            "bairro": sinan._col(df, ["nm_bairro", "no_bairro_residencia", "no_bai", "nm_bai"]),
            "semana": sinan._col(df, ["sem_not", "sem_pri", "ds_semana_notificacao", "ds_semana",
                                      "semana_notificacao", "semana"]),
            "cnes": sinan._col(df, ["id_unidade", "co_unidade_notificacao"]),
            "classi": sinan._col(df, ["classi_fin", "tp_classificacao_final"]),
            "criterio": sinan._col(df, ["criterio"]),
            "hosp": sinan._col(df, ["hospitaliz"]),
            "dt_notific": sinan._col(df, ["dt_notific"]),
            "dt_sin": sinan._col(df, ["dt_sin_pri", "dt_diagnostico_sintoma"]),
        }
        faltando = [k for k, v in col.items() if v is None]
        if faltando:
            raise ValueError(f"SINAN {ano} sem colunas: {faltando}")

        semana = _numero(df[col["semana"]])
        atraso = (
            pd.to_datetime(df[col["dt_notific"]], errors="coerce")
            - pd.to_datetime(df[col["dt_sin"]], errors="coerce")
        ).dt.days
        notif = pd.DataFrame({
            "key": df[col["bairro"]].map(sinan._norm).map(
                lambda x: _comum.normalizar(x) if x else None
            ),
            "temporada": semana // 100,
            "cnes": _numero(df[col["cnes"]]),
            "descartado": _numero(df[col["classi"]]) == 5,
            "criterio": _numero(df[col["criterio"]]),
            "hospitalizacao": _numero(df[col["hosp"]]),
            "atraso_dias": atraso,
        })
        mapeadas = notif["key"].isin(chaves) & notif["temporada"].notna()
        relatorio[str(ano)] = {
            "notificacoes_residentes": int(len(notif)),
            "notificacoes_com_bairro": int(mapeadas.sum()),
            "colunas": col,
        }
        partes.append(notif[mapeadas])

    notificacoes = pd.concat(partes, ignore_index=True)
    notificacoes["temporada"] = notificacoes["temporada"].astype(int)
    notificacoes["cnes"] = notificacoes["cnes"].astype("Int64")
    return notificacoes[sub.COLUNAS_NOTIFICACAO], relatorio


def carregar_bairros() -> pd.DataFrame:
    perfis = pd.read_csv(PERFIS_US21)
    idh = analise_bairro.carregar_idh()[["key", "idh"]]
    colunas = ["key", "bairro_id", "bairro", "ds", "cluster", "perfil", "perfil_nome",
               "vulnerabilidade_score"]
    bairros = perfis[colunas].merge(idh, on="key", how="left", validate="one_to_one")
    if len(bairros) != 94 or bairros["idh"].isna().any():
        raise ValueError("perfis da US21 e IDH não cobrem os 94 bairros")
    bairros["ds"] = bairros["ds"].astype(str)
    return bairros


# --------------------------------------------------------------------------
# Figuras
# --------------------------------------------------------------------------

def _plot_razao_vs_idh(vigente: pd.DataFrame, caminho: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    df = vigente.set_index("key")
    fig, ax = plt.subplots(figsize=(8, 5.5))
    cores = {"H1": "#c0392b", "H2": "#8e44ad", "H3": "#e67e22"}
    sem = df[~df["possivel_subnotificacao"]]
    ax.scatter(sem["idh"], sem["razao_eb_mediana"], s=22, c="#95a5a6", label="sem sinal")
    for rotulo, cor in cores.items():
        d = df[df["hipoteses"].str.split(";").str[0] == rotulo]
        if not d.empty:
            ax.scatter(d["idh"], d["razao_eb_mediana"], s=40, c=cor, label=f"{rotulo} (principal)")
            for _, linha in d.iterrows():
                ax.annotate(linha["bairro"], (linha["idh"], linha["razao_eb_mediana"]),
                            fontsize=7, xytext=(3, 2), textcoords="offset points")
    ax.axhline(1, color="black", lw=0.8, ls="--")
    ax.set_yscale("log")
    ax.set_xlabel("IDH 2010 (US09)")
    ax.set_ylabel("razão observado/esperado dos pares (EB, mediana 2018+)")
    ax.set_title("US39 — bairros abaixo dos pares × renda")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)


def _plot_mapa(vigente: pd.DataFrame, caminho: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    geo = _comum.carregar_geo()
    geo = geo.merge(vigente[["key", "hipoteses", "possivel_subnotificacao"]], on="key", how="left")
    geo["classe"] = np.where(
        geo["hipoteses"].fillna("").str.contains("H1"), "H1 rede privada",
        np.where(geo["possivel_subnotificacao"].fillna(False), "H2/H3 acesso ou vigilância", "sem sinal"),
    )
    cores = {"H1 rede privada": "#c0392b", "H2/H3 acesso ou vigilância": "#e67e22", "sem sinal": "#ecf0f1"}
    fig, ax = plt.subplots(figsize=(7, 8))
    for classe, cor in cores.items():
        parte = geo[geo["classe"] == classe]
        if not parte.empty:
            parte.plot(ax=ax, color=cor, edgecolor="#7f8c8d", linewidth=0.4, label=classe)
    ax.set_axis_off()
    from matplotlib.patches import Patch

    ax.legend(handles=[Patch(color=c, label=k) for k, c in cores.items()], loc="lower left", fontsize=8)
    ax.set_title(f"US39 — possível subnotificação (temporada-alvo {int(vigente['temporada_alvo'].iloc[0])})")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    parser.add_argument("--temporadas", type=int, nargs="+", default=None,
                        help="temporadas de teste do esperado (padrão: 2018 em diante)")
    parser.add_argument("--min-temporadas", type=int, default=sub.MIN_TEMPORADAS)
    parser.add_argument("--fracao-temporadas", type=float, default=sub.FRACAO_TEMPORADAS)
    parser.add_argument("--min-temporadas-lh", type=int, default=sub.MIN_TEMPORADAS_LH)
    parser.add_argument("--sem-figuras", action="store_true")
    args = parser.parse_args(argv)
    args.saida.mkdir(parents=True, exist_ok=True)

    bairros = carregar_bairros()
    painel = sub.adicionar_pares(glm_contagem.carregar_painel_semanal(), bairros)
    print("ajustando NB2 dos pares (rolling-origin por temporada)...")
    oe = sub.esperado_por_temporada(painel, anos_teste=args.temporadas)
    razoes = sub.suavizar_razao(oe).merge(
        bairros[["key", "bairro", "ds", "perfil", "perfil_nome"]], on="key", how="left"
    )

    print("lendo SINAN bruto e CNES...")
    notificacoes, relatorio_sinan = carregar_notificacoes()
    cnes = carregar_cnes()
    notificacao = sub.indicadores_notificacao(notificacoes, cnes)

    lisa = pd.read_csv(LISA_US20)[["key", "temporada", "cluster"]]
    temporadas = sorted(razoes["temporada"].unique())
    alvos = [int(t) + 1 for t in temporadas]
    sinalizacao = sub.sinalizar(
        razoes, bairros, lisa, notificacao, alvos,
        min_temporadas=args.min_temporadas, fracao_temporadas=args.fracao_temporadas,
        min_temporadas_lh=args.min_temporadas_lh,
    )
    vigente = sinalizacao[sinalizacao["temporada_alvo"] == max(alvos)].copy()
    associacoes = sub.testar_associacoes(razoes, bairros, notificacao)

    colunas_razao = ["temporada", "key", "bairro", "ds", "perfil", "observado", "esperado",
                     "esperado_pares", "razao_bruta", "razao_eb", "prob_abaixo", "abaixo", "n_semanas"]
    razoes[colunas_razao].to_csv(args.saida / "us39_razao_temporada.csv", index=False)
    notificacao.to_csv(args.saida / "us39_notificacao_temporada.csv", index=False)
    sinalizacao.to_csv(args.saida / "us39_sinalizacao.csv", index=False)
    colunas_vigente = [
        "key", "bairro", "ds", "perfil_nome", "idh", "temporada_alvo", "possivel_subnotificacao",
        "hipoteses", "leitura", "temporadas_avaliadas", "temporadas_abaixo", "temporadas_lh",
        "razao_eb_mediana", "frac_rede_nao_publica",
    ]
    vigente[colunas_vigente].sort_values(
        ["possivel_subnotificacao", "razao_eb_mediana"], ascending=[False, True]
    ).to_csv(args.saida / "us39_bairros.csv", index=False)
    associacoes.to_csv(args.saida / "us39_associacoes.csv", index=False)

    if not args.sem_figuras:
        _plot_razao_vs_idh(vigente, args.saida / "us39_razao_vs_idh.png")
        _plot_mapa(vigente, args.saida / "us39_mapa_sinalizacao.png")

    cobertura_cnes = (
        notificacao.groupby("temporada")[["com_natureza", "notificacoes"]].sum()
        .pipe(lambda d: (d["com_natureza"] / d["notificacoes"]).round(4))
    )
    meta = {
        "us": "US39",
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": gerar_glm._git_sha(),
        "esperado": {
            "modelo": "NB2 com offset log(população), features da US24 e efeitos fixos de DS e perfil (US21)",
            "features": glm_contagem.FEATURES,
            "validacao": "rolling-origin por temporada (treino só em temporadas anteriores)",
            "temporadas_teste": [int(t) for t in temporadas],
            "recalibracao": "esperado × ΣO/ΣE da temporada (compara com os pares, não com o nível da cidade)",
            "suavizacao": "Bayes empírico gama-Poisson por temporada (Marshall, 1991)",
            "populacao": analise_bairro.FONTE_POPULACAO,
        },
        "criterios": {
            "abaixo_na_temporada": f"P(θ<1) >= {sub.PROB_ABAIXO} e razão EB <= {sub.RAZAO_MAXIMA}",
            "H3": (
                f"abaixo em >= {args.min_temporadas} temporadas anteriores à alvo e em "
                f">= {args.fracao_temporadas:.0%} das temporadas avaliadas"
            ),
            "H2": f"LISA LH (US20, Queen, sem BH) em >= {args.min_temporadas_lh} temporadas e razão EB mediana < 1",
            "H1": f"H3 e (IDH > p{int(sub.QUANTIL_H1 * 100)} ou fração não pública > p{int(sub.QUANTIL_H1 * 100)})",
            "sem_vazamento": "temporada-alvo T usa apenas evidência de temporadas < T",
        },
        "resultado": {
            "temporada_alvo_vigente": int(max(alvos)),
            "bairros_sinalizados": int(vigente["possivel_subnotificacao"].sum()),
            "por_hipotese": {
                h: int(vigente["hipoteses"].str.contains(h).sum()) for h in ("H1", "H2", "H3")
            },
        },
        "cnes": {
            "fonte": CNES_URL,
            "classificacao": "natureza jurídica: 1xxx/2011/2038 pública; 2xxx/4xxx privada; 3xxx sem fins lucrativos",
            "cobertura_por_temporada": {str(k): float(v) for k, v in cobertura_cnes.items()},
        },
        "sinan": relatorio_sinan,
        "pendencias": [
            "US08: trocar a população proxy 2010 pelo Censo 2022 e reexecutar",
            "US12: confirmar com ovitrampas (vetor alto e poucos casos sustenta subnotificação)",
            "Orientador: aprovar N de temporadas, limiares e a classificação do CNES",
        ],
    }
    (args.saida / "us39_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    print(json.dumps(meta["resultado"], indent=2, ensure_ascii=False))
    print(associacoes.round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
