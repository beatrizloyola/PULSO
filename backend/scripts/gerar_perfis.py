"""Gera os perfis territoriais dos bairros — US21.

Uso:
    cd backend
    python scripts/gerar_perfis.py
    python scripts/gerar_perfis.py --n-bootstrap 100 --saida /tmp/perfis

Método (SP-5):

- variáveis territoriais padronizadas: ``vulnerabilidade_score``,
  ``log1p(zeis_ha)`` e ``log1p(area_km2)``;
- Ward; k por silhouette (2..8) + estabilidade por bootstrap (ARI);
- critérios ex-ante: menor cluster >= 10 e ARI p05 >= 0,4;
- validação externa por Kruskal-Wallis da incidência e dos casos/km².

Casos e incidência não entram na clusterização.

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us21_escolha_k.csv
    us21_bairros.csv
    us21_perfis.csv
    us21_validacao_externa.csv
    us21_sensibilidade.csv
    us21_perfis_bairros.geojson
    us21_silhouette_por_k.png
    us21_dendrograma.png
    us21_silhouette_clusters.png
    us21_mapa_perfis.png
    us21_meta.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "notebooks"))

import _comum  # noqa: E402
import analise_bairro  # noqa: E402
import perfis  # noqa: E402

SAIDA_PADRAO = _comum.SAIDAS_DIR

COLUNAS_BAIRROS = [
    "key", "bairro_id", "bairro", "ds", "rpa", "cluster", "perfil",
    "perfil_nome", "casos_2024", "casos_2025", "casos_medios", "casos_por_km2",
    "incidencia_media_100k", "vulnerabilidade_score", "zeis_ha", "area_km2",
    "populacao",
]
COLUNAS_PERFIS = [
    "cluster", "perfil", "perfil_nome", "n", "casos_medios", "casos_por_km2",
    "incidencia_media_100k", "vulnerabilidade", "zeis_ha", "area_km2",
    "share_ZEIS",
]
COLUNAS_ESCOLHA_K = [
    "k", "silhouette", "menor_cluster", "tamanhos", "ARI_medio", "ARI_mediano",
    "ARI_minimo", "ARI_p05", "ARI_abaixo_0.4", "admissivel",
]
COLUNAS_VALIDACAO = ["metrica", "H", "p", "n_minimo"]
COLUNAS_SENSIBILIDADE = [
    "especificacao", "variaveis", "silhouette", "menor_cluster", "tamanhos",
]
COLUNAS_GEOJSON = [
    "key", "bairro", "ds", "cluster", "perfil", "perfil_nome", "casos_medios",
    "casos_por_km2", "incidencia_media_100k", "vulnerabilidade_score",
    "zeis_ha", "area_km2",
]

PALETA_PERFIS = [
    "#4e79a7", "#e15759", "#59a14f", "#edc948",
    "#b07aa1", "#76b7b2", "#ff9da7", "#9c755f",
]

# Sensibilidade: mesma malha de leitura do SP-5 + IDH (US09).
# Histórico de surto é derivado do desfecho e casos médios é o próprio
# desfecho: as duas especificações são explicitamente circulares.
ESPECIFICACOES_SENSIBILIDADE = [
    ("territorial (primário)", lambda: list(perfis.VARIAVEIS_PRIMARIAS)),
    ("+ histórico de surto", lambda: list(perfis.VARIAVEIS_PRIMARIAS) + ["historico_alto"]),
    ("+ casos médios (circular)", lambda: list(perfis.VARIAVEIS_PRIMARIAS) + ["log_casos"]),
    ("+ IDH 2010 (US09)", lambda: list(perfis.VARIAVEIS_PRIMARIAS) + ["idh"]),
]


def _versao(pacote: str) -> str | None:
    try:
        return version(pacote)
    except PackageNotFoundError:
        return None


def _git_sha() -> str | None:
    try:
        resultado = subprocess.run(
            ["git", "rev-parse", "--short=7", "HEAD"],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return resultado.stdout.strip() or None


def _carregar_geometria():
    geo = _comum.carregar_geo().copy()
    if len(geo) != 94:
        raise ValueError(f"esperados 94 bairros na geometria; encontrados {len(geo)}")
    if geo["key"].duplicated().any():
        raise ValueError("geometria tem chave de bairro duplicada")
    if geo.crs is None:
        geo = geo.set_crs(4326)
    return geo[["key", "geometry"]]


def _tabela_escolha_k(tabela: pd.DataFrame) -> pd.DataFrame:
    """Torna auditável qual k passou nos critérios ex-ante."""
    saida = tabela.copy()
    saida["admissivel"] = (
        (saida["menor_cluster"] >= perfis.MENOR_CLUSTER_MIN)
        & (saida["ARI_p05"] >= perfis.ARI_P05_MIN)
    )
    numericas = [
        "silhouette", "ARI_medio", "ARI_mediano", "ARI_minimo", "ARI_p05",
        "ARI_abaixo_0.4",
    ]
    saida[numericas] = saida[numericas].round(3)
    return saida[COLUNAS_ESCOLHA_K]


def _atributos_de_sensibilidade() -> pd.DataFrame:
    """Histórico de surto (lookup) e IDH 2010 (US09) para as sensibilidades."""
    idh = analise_bairro.carregar_idh()[["key", "idh"]]
    lookup = _comum.carregar_lookup()[["key", "historico_score"]]
    extras = idh.merge(lookup, on="key", how="outer", indicator=True, validate="one_to_one")
    fora = extras[extras["_merge"] != "both"]
    if not fora.empty:
        raise ValueError(
            f"IDH e lookup não cobrem os mesmos bairros: {sorted(fora['key'].tolist())}"
        )
    if extras[["idh", "historico_score"]].isna().any().any():
        raise ValueError("sensibilidade com IDH ou histórico de surto ausente")
    return extras[["key", "idh", "historico_score"]]


def _sensibilidade(base: pd.DataFrame, k: int) -> pd.DataFrame:
    """Roda o mesmo k em especificações alternativas (SP-5 + IDH)."""
    from sklearn.metrics import silhouette_score

    df = base.merge(_atributos_de_sensibilidade(), on="key", how="left", validate="one_to_one")
    df["log_casos"] = np.log1p(df["casos_medios"])
    df["historico_alto"] = (df["historico_score"] >= 75).astype(int)

    linhas = []
    for nome, variaveis_de in ESPECIFICACOES_SENSIBILIDADE:
        variaveis = variaveis_de()
        X = perfis.matriz_para_cluster(df, variaveis)
        labels = perfis.ajustar_clusters(X, k)
        tamanhos = np.bincount(labels, minlength=k)
        linhas.append({
            "especificacao": nome,
            "variaveis": " + ".join(variaveis),
            "silhouette": round(float(silhouette_score(X, labels)), 3),
            "menor_cluster": int(tamanhos.min()),
            "tamanhos": [int(t) for t in tamanhos],
        })
    return pd.DataFrame(linhas)[COLUNAS_SENSIBILIDADE]


def _preparar_bairros(bairros: pd.DataFrame) -> pd.DataFrame:
    faltando = [c for c in COLUNAS_BAIRROS if c not in bairros.columns]
    if faltando:
        raise ValueError(f"tabela de bairros sem colunas: {faltando}")
    saida = bairros[COLUNAS_BAIRROS].copy()
    if saida["key"].duplicated().any():
        raise ValueError("tabela de bairros tem chave duplicada")
    for coluna in ["perfil", "perfil_nome"]:
        if saida[coluna].isna().any():
            raise ValueError(f"tabela de bairros tem {coluna} nulo")
    saida["bairro"] = saida["bairro"].astype(str).str.title()
    ordenado = saida.sort_values(
        ["perfil", "casos_medios", "key"], ascending=[True, False, True]
    )
    return ordenado.reset_index(drop=True)


def _exportar_geojson(
    bairros: pd.DataFrame,
    geometria,
    caminho: Path,
    simplificar_m: float,
) -> None:
    mapa = geometria.merge(
        bairros, on="key", how="left", validate="one_to_one"
    )
    if mapa["perfil"].isna().any():
        faltantes = sorted(mapa.loc[mapa["perfil"].isna(), "key"].tolist())
        raise ValueError(f"bairros sem perfil no GeoJSON: {faltantes}")
    faltando = [c for c in COLUNAS_GEOJSON if c not in mapa.columns]
    if faltando:
        raise ValueError(f"GeoJSON sem colunas: {faltando}")

    exportar = mapa[COLUNAS_GEOJSON + ["geometry"]].to_crs(31985)
    if simplificar_m > 0:
        exportar["geometry"] = exportar.geometry.simplify(
            simplificar_m, preserve_topology=True
        )
    exportar = exportar.to_crs(4326)
    if exportar.geometry.is_empty.any():
        raise ValueError(f"simplificação gerou geometria vazia em {caminho.name}")

    if caminho.exists():
        caminho.unlink()
    exportar.to_file(caminho, driver="GeoJSON")


def _plot_escolha_k(tabela: pd.DataFrame, k: int, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.8))

    ax1.plot(tabela["k"], tabela["silhouette"], marker="o", label="Ward")
    admissiveis = tabela[tabela["admissivel"]]
    ax1.scatter(
        admissiveis["k"], admissiveis["silhouette"], s=180,
        facecolors="none", edgecolors="#2ca02c", linewidths=2,
        label="k admissível", zorder=5,
    )
    ax1.axvline(k, color="red", linestyle=":", label=f"k escolhido = {k}")
    ax1.set_xlabel("k (número de clusters)")
    ax1.set_ylabel("Silhouette médio")
    ax1.set_title("Silhouette por k")
    ax1.set_xticks(tabela["k"])
    ax1.grid(alpha=0.25)
    ax1.legend(fontsize=8)

    ari = tabela.dropna(subset=["ARI_p05"])
    ax2.plot(
        ari["k"], ari["ARI_p05"], marker="o", color="#d62728", label="ARI p05"
    )
    ax2.axhline(
        perfis.ARI_P05_MIN, color="black", linestyle=":",
        label=f"limiar {perfis.ARI_P05_MIN}",
    )
    ax2.set_xlabel("k (número de clusters)")
    ax2.set_ylabel("ARI no 5º percentil (bootstrap)")
    ax2.set_title("Estabilidade por bootstrap")
    ax2.set_xticks(ari["k"])
    ax2.grid(alpha=0.25)
    ax2.legend(fontsize=8)

    fig.suptitle("US21 · Escolha de k — silhouette e estabilidade")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_dendrograma(X: np.ndarray, k: int, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.cluster.hierarchy import dendrogram, linkage

    Z = linkage(X, method="ward")
    corte = (Z[-(k + 1), 2] + Z[-k, 2]) / 2

    fig, ax = plt.subplots(figsize=(12, 5))
    dendrogram(
        Z, truncate_mode="lastp", p=30, leaf_rotation=90, leaf_font_size=8,
        color_threshold=corte, ax=ax,
    )
    ax.axhline(corte, color="red", linestyle="--", linewidth=1, label=f"corte para k={k}")
    ax.set_title("US21 · Dendrograma Ward — bairros padronizados")
    ax.set_xlabel("Bairros (folhas truncadas)")
    ax.set_ylabel("Distância de fusão")
    ax.legend()
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_silhouette_clusters(X: np.ndarray, labels: np.ndarray, k: int, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import silhouette_samples, silhouette_score

    valores = silhouette_samples(X, labels)
    fig, ax = plt.subplots(figsize=(8, 5))
    y_lower = 10
    for cluster in range(k):
        parte = np.sort(valores[labels == cluster])
        y_upper = y_lower + len(parte)
        ax.fill_betweenx(
            np.arange(y_lower, y_upper), 0, parte,
            color=PALETA_PERFIS[cluster % len(PALETA_PERFIS)], alpha=0.85,
        )
        ax.text(-0.05, y_lower + 0.5 * len(parte), f"cluster {cluster}", fontsize=8)
        y_lower = y_upper + 10

    media = silhouette_score(X, labels)
    ax.axvline(media, color="red", linestyle="--", label=f"média = {media:.3f}")
    ax.set_xlabel("Coeficiente de silhouette")
    ax.set_yticks([])
    ax.set_title(f"US21 · Silhouette por bairro — k={k}")
    ax.legend()
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_mapa(
    bairros: pd.DataFrame,
    geometria,
    resumo: pd.DataFrame,
    k: int,
    silhouette: float,
    caminho: Path,
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    mapa = geometria.merge(
        bairros[["key", "perfil"]], on="key", how="left", validate="one_to_one"
    )
    distritos = _comum.carregar_distritos().to_crs(4326)

    fig, ax = plt.subplots(figsize=(9, 8))
    for _, linha in resumo.sort_values("perfil").iterrows():
        parte = mapa[mapa["perfil"] == linha["perfil"]]
        cor = PALETA_PERFIS[(int(linha["perfil"]) - 1) % len(PALETA_PERFIS)]
        parte.plot(ax=ax, color=cor, edgecolor="white", linewidth=0.3)
    distritos.boundary.plot(ax=ax, color="black", linewidth=0.8)

    handles = [
        Patch(
            facecolor=PALETA_PERFIS[(int(linha["perfil"]) - 1) % len(PALETA_PERFIS)],
            label=f"{linha['perfil_nome']} (n={int(linha['n'])})",
        )
        for _, linha in resumo.sort_values("perfil").iterrows()
    ]
    ax.legend(handles=handles, loc="lower left", fontsize=8, framealpha=0.9)
    ax.set_title(
        f"US21 · Perfis territoriais — k={k} · silhouette={silhouette:.3f}"
    )
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _montar_meta(
    *,
    escolha_k: pd.DataFrame,
    k: int,
    resumo: pd.DataFrame,
    validacao: pd.DataFrame,
    sensibilidade: pd.DataFrame,
    bairros: pd.DataFrame,
    saidas: list[str],
    args: argparse.Namespace,
) -> dict:
    linha_k = escolha_k.loc[escolha_k["k"] == k].iloc[0]
    anomalos = bairros.loc[bairros["casos_medios"] == 0, "key"].tolist()

    return {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "git_sha": _git_sha(),
        "metodo": (
            "Ward sobre proxies territoriais padronizados; k por silhouette e "
            "estabilidade bootstrap (ARI); critérios de admissibilidade ex-ante"
        ),
        "fonte_casos": analise_bairro.FONTE_CASOS,
        "fonte_populacao": analise_bairro.FONTE_POPULACAO,
        "regra_populacao": analise_bairro.REGRA_POPULACAO,
        "ano_populacao": analise_bairro.ANO_POPULACAO,
        "anos_validacao": [int(a) for a in perfis.ANO_VALIDACAO],
        "variaveis": list(perfis.VARIAVEIS_PRIMARIAS),
        "n_bairros": int(len(bairros)),
        "bootstrap": {
            "n": int(args.n_bootstrap),
            "seed": int(args.seed),
            "k_max_com_ari": perfis.K_BOOTSTRAP_MAX,
        },
        "criterios": {
            "menor_cluster_min": perfis.MENOR_CLUSTER_MIN,
            "ari_p05_min": perfis.ARI_P05_MIN,
            "escolha": "maior silhouette entre os k admissíveis",
        },
        "k_escolhido": int(k),
        "k_admissiveis": [int(v) for v in escolha_k.loc[escolha_k["admissivel"], "k"]],
        "silhouette": float(linha_k["silhouette"]),
        "ari_p05": float(linha_k["ARI_p05"]),
        "tamanhos": [int(v) for v in linha_k["tamanhos"]],
        "perfis": resumo.drop(columns=["cluster"]).to_dict(orient="records"),
        "validacao_externa": validacao.to_dict(orient="records"),
        "sensibilidade": sensibilidade.to_dict(orient="records"),
        "cobertura": {
            "casos_por_ano": {
                str(ano): int(bairros[f"casos_{ano}"].sum())
                for ano in perfis.ANO_VALIDACAO
            },
            "bairros_com_casos": int((bairros["casos_medios"] > 0).sum()),
            "bairros_sem_casos_no_periodo": sorted(anomalos),
            "incidencia_media_100k": {
                "min": round(float(bairros["incidencia_media_100k"].min()), 4),
                "max": round(float(bairros["incidencia_media_100k"].max()), 4),
            },
        },
        "pendencias": [
            {
                "id": "US08",
                "descricao": "População oficial (Censo 2022)",
                "impacto": (
                    "população é proxy 2010 do Atlas; incidência e casos/km², "
                    "e portanto a validação externa, mudam quando a US08 chegar"
                ),
            },
            {
                "id": "US18",
                "descricao": "Correlação transversal e VIF (densidade, IDH, LST, intermitência)",
                "impacto": "variáveis territoriais adicionais podem mudar o k e os nomes",
            },
            {
                "id": "US19",
                "descricao": "Seleção de variáveis aprovada pelo orientador",
                "impacto": "a lista de proxies ainda não passou pela aprovação do M2",
            },
            {
                "id": "US22",
                "descricao": "Alto risco por canal endêmico",
                "impacto": "a validação usa incidência observada, não o rótulo de alto risco",
            },
            {
                "id": "US23",
                "descricao": "Baselines (persistência e sazonal ingênuo)",
                "impacto": "os perfis ainda não foram comparados com baselines preditivos",
            },
        ],
        "limitacoes": [
            "Três proxies territoriais, dois quase discretos (vulnerabilidade e ZEIS): "
            "o silhouette moderado reflete isso.",
            "vulnerabilidade_score e log_zeis são quase a mesma variável; na prática há "
            "dois eixos, ZEIS e área.",
            "Nomes de perfil descrevem proxies territoriais, não risco final.",
            "k=3 está condicionado aos dados atuais; revisar na S2 com US08/US11/US13.",
            "Cluster ecológico de bairros; não vale para indivíduos (MAUP).",
        ],
        "geometria": {
            "fonte": "bairros_esig.geojson",
            "crs_saida": "EPSG:4326",
            "simplificacao_m": float(args.simplificar),
        },
        "bibliotecas": {
            pacote: _versao(pacote)
            for pacote in [
                "pandas", "numpy", "scikit-learn", "scipy", "geopandas", "matplotlib",
            ]
        },
        "saidas": sorted(set(saidas) | {"us21_meta.json"}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera os perfis territoriais dos bairros (US21)."
    )
    parser.add_argument(
        "--n-bootstrap",
        type=int,
        default=perfis.N_BOOTSTRAP,
        help=f"Reamostragens de bootstrap por k (default: {perfis.N_BOOTSTRAP}).",
    )
    parser.add_argument(
        "--seed", type=int, default=perfis.SEMENTE, help="Seed do bootstrap (default: 42)."
    )
    parser.add_argument(
        "--simplificar",
        type=float,
        default=10.0,
        help="Tolerância de simplificação em metros no GeoJSON (0 desliga; default: 10).",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    args = parser.parse_args(argv)

    if args.n_bootstrap < 1:
        parser.error("--n-bootstrap deve ser >= 1")
    if args.simplificar < 0:
        parser.error("--simplificar deve ser >= 0")

    base = perfis.adicionar_features(perfis.montar_base_bairros())
    X = perfis.matriz_para_cluster(base)

    tabela_k = perfis.avaliar_k(X, n_bootstrap=args.n_bootstrap, semente=args.seed)
    escolha = _tabela_escolha_k(tabela_k)
    k = perfis.escolher_k(escolha)

    labels = perfis.ajustar_clusters(X, k)
    resumo = perfis.perfilar(base, labels)
    bairros = perfis.aplicar_perfis(base, labels, resumo)
    bairros = _preparar_bairros(bairros)
    validacao = perfis.validar_externo(base, labels)
    sensibilidade = _sensibilidade(base, k)
    geometria = _carregar_geometria()

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    gerados: list[str] = []

    escolha.to_csv(saida_dir / "us21_escolha_k.csv", index=False)
    gerados.append("us21_escolha_k.csv")
    bairros[COLUNAS_BAIRROS].to_csv(saida_dir / "us21_bairros.csv", index=False)
    gerados.append("us21_bairros.csv")
    resumo[COLUNAS_PERFIS].to_csv(saida_dir / "us21_perfis.csv", index=False)
    gerados.append("us21_perfis.csv")
    validacao[COLUNAS_VALIDACAO].to_csv(
        saida_dir / "us21_validacao_externa.csv", index=False
    )
    gerados.append("us21_validacao_externa.csv")
    sensibilidade.to_csv(saida_dir / "us21_sensibilidade.csv", index=False)
    gerados.append("us21_sensibilidade.csv")

    _exportar_geojson(
        bairros, geometria, saida_dir / "us21_perfis_bairros.geojson", args.simplificar
    )
    gerados.append("us21_perfis_bairros.geojson")

    linha_k = escolha.loc[escolha["k"] == k].iloc[0]
    _plot_escolha_k(escolha, k, saida_dir / "us21_silhouette_por_k.png")
    gerados.append("us21_silhouette_por_k.png")
    _plot_dendrograma(X, k, saida_dir / "us21_dendrograma.png")
    gerados.append("us21_dendrograma.png")
    _plot_silhouette_clusters(X, labels, k, saida_dir / "us21_silhouette_clusters.png")
    gerados.append("us21_silhouette_clusters.png")
    _plot_mapa(
        bairros, geometria, resumo, k, float(linha_k["silhouette"]),
        saida_dir / "us21_mapa_perfis.png",
    )
    gerados.append("us21_mapa_perfis.png")

    meta = _montar_meta(
        escolha_k=escolha,
        k=k,
        resumo=resumo,
        validacao=validacao,
        sensibilidade=sensibilidade,
        bairros=bairros,
        saidas=gerados,
        args=args,
    )
    (saida_dir / "us21_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    print(
        f"[gerar_perfis] k={k} silhouette={linha_k['silhouette']:.3f} "
        f"ARI_p05={linha_k['ARI_p05']:.3f} tamanhos={linha_k['tamanhos']}"
    )
    for _, linha in resumo.sort_values("perfil").iterrows():
        print(
            f"  perfil {int(linha['perfil'])} (n={int(linha['n'])}): "
            f"{linha['perfil_nome']}"
        )
    for _, linha in validacao.iterrows():
        print(f"  Kruskal {linha['metrica']}: H={linha['H']:.3f} p={linha['p']:.4f}")
    print(f"[gerar_perfis] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
