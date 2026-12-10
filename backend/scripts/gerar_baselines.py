"""Avalia os baselines da US23 — persistência, sazonal ingênuo e canal
endêmico — no mesmo rolling-origin por temporada da US24/SP-3.

Uso:
    cd backend
    python scripts/gerar_baselines.py
    python scripts/gerar_baselines.py --temporadas 2025 --saida /tmp/us23

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us23_validacao_temporal.csv
    us23_previsoes.csv
    us23_recall_alto_risco.csv
    us23_baselines.png
    us23_meta.json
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

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "notebooks"))

import _comum  # noqa: E402
import baselines  # noqa: E402
import glm_contagem  # noqa: E402

SAIDA_PADRAO = _comum.SAIDAS_DIR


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


def _plot_baselines(validacao, caminho: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    temporadas = sorted(validacao["temporada"].unique())
    posicoes = np.arange(len(temporadas))
    largura = 0.25

    fig, ax = plt.subplots(figsize=(9, 4.5))
    for deslocamento, baseline in zip(
        [-largura, 0.0, largura], baselines.BASELINES_US23
    ):
        skills = [
            float(
                validacao[
                    (validacao["temporada"] == t) & (validacao["modelo"] == baseline)
                ]["skill_vs_persistencia"].iloc[0]
            )
            for t in temporadas
        ]
        ax.bar(posicoes + deslocamento, skills, width=largura, label=baseline)
    ax.axhline(1, color="black", linestyle="--", linewidth=1)
    ax.set_xticks(posicoes, [str(t) for t in temporadas])
    ax.set_ylabel("MAE / MAE persistência")
    ax.set_title("US23 · Skill dos baselines por temporada (persistência = 1)")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)


def _montar_meta(*, validacao, recall, folds, df, saidas: list[str]) -> dict:
    por_modelo = {
        baseline: validacao[validacao["modelo"] == baseline]
        for baseline in baselines.BASELINES_US23
    }
    return {
        "historia": "US23 — baselines avaliados com o mesmo esquema de validação",
        "versao": "v1",
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": _git_sha(),
        "especificacao": {
            "baselines": list(baselines.BASELINES_US23),
            "persistencia": "casos da última semana observada do mesmo bairro",
            "sazonal_ingenuo": "casos da mesma semana do ano anterior",
            "canal_endemico": (
                "mediana de incidência do treino por (bairro, SE), convertida em "
                "contagem pela população do teste — US22 adaptada à purga do "
                "rolling-origin (anos de referência = temporadas de treino do fold, "
                "não os anos fixos aprovados na US22)"
            ),
            "alto_risco": (
                "incidência > p90 do treino por (bairro, SE), mesmo método da "
                "US22, calculado só com o treino do fold"
            ),
        },
        "dados": {
            "fonte_casos": "US04 SINAN 2016-2025",
            "fonte_populacao": "Censo 2022 (IBGE, US08)",
            "n_obs": int(len(df)),
            "n_bairros": int(df["key"].nunique()),
            "n_semanas": int(df["semana"].nunique()),
            "temporadas": sorted(int(t) for t in df["temporada"].unique()),
        },
        "validacao": {
            "esquema": "rolling-origin por temporada (ano civil), igual à US24/SP-3",
            "purga": "treino só em semanas estritamente anteriores ao teste",
            "minimo_semanas_treino": glm_contagem.MINIMO_SEMANAS_TREINO,
            "folds": json.loads(folds.to_json(orient="records")),
        },
        "resultados": {
            "mae_medio": {
                baseline: float(tabela["mae"].mean())
                for baseline, tabela in por_modelo.items()
            },
            "skill_medio_vs_persistencia": {
                baseline: float(tabela["skill_vs_persistencia"].mean())
                for baseline, tabela in por_modelo.items()
            },
            "recall_medio_alto_risco": {
                baseline: float(recall.loc[recall["modelo"] == baseline, "recall"].mean())
                for baseline in baselines.BASELINES_US23
            },
            "precisao_media_alto_risco": {
                baseline: float(recall.loc[recall["modelo"] == baseline, "precisao"].mean())
                for baseline in baselines.BASELINES_US23
            },
        },
        "pendencias": [
            {
                "dependencia": "US22",
                "impacto": (
                    "o limiar de alto risco (p90) aqui é recalculado por fold "
                    "(treino do rolling-origin), não os anos de referência fixos "
                    "aprovados na US22 (2017-2019, 2021-2023); os dois métodos "
                    "podem divergir e isso não foi validado com o orientador"
                ),
            },
            {
                "dependencia": "US26",
                "impacto": (
                    "esta issue só avalia os baselines; o gate que exige recall "
                    "de alto risco >= baseline em export_model.py é escopo da US26"
                ),
            },
        ],
        "limitacoes": [
            "Canal endêmico é critério de alerta (US22), não previsão de contagem; "
            "a mediana do treino é uma leitura possível, não a única.",
            "MAE em contagem bruta é dominado pelos bairros de maior volume (ver US24).",
            "Recall/precisão de alto risco usam o p90 do treino do próprio fold.",
        ],
        "versoes": {
            pacote: _versao(pacote) for pacote in ["pandas", "numpy", "matplotlib"]
        },
        "saidas": sorted(set(saidas) | {"us23_meta.json"}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Avalia os baselines da US23 (persistência, sazonal, canal endêmico)."
    )
    parser.add_argument(
        "--temporadas",
        type=int,
        nargs="+",
        default=None,
        help="Temporadas de teste no rolling-origin (default: todas após a primeira).",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    args = parser.parse_args(argv)

    painel = glm_contagem.carregar_painel_semanal()
    df = glm_contagem.filtrar_completos(painel)
    folds = glm_contagem.folds_por_temporada(df, anos_teste=args.temporadas)
    validacao, previsoes, recall = baselines.avaliar_baselines(
        painel, anos_teste=args.temporadas
    )

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    caminhos: list[Path] = []

    caminho = saida_dir / "us23_validacao_temporal.csv"
    validacao.round(4).to_csv(caminho, index=False)
    caminhos.append(caminho)
    caminho = saida_dir / "us23_previsoes.csv"
    previsoes.round(4).to_csv(caminho, index=False)
    caminhos.append(caminho)
    caminho = saida_dir / "us23_recall_alto_risco.csv"
    recall.round(4).to_csv(caminho, index=False)
    caminhos.append(caminho)

    caminho = saida_dir / "us23_baselines.png"
    _plot_baselines(validacao, caminho)
    caminhos.append(caminho)

    meta = _montar_meta(
        validacao=validacao,
        recall=recall,
        folds=folds,
        df=df,
        saidas=[caminho.name for caminho in caminhos],
    )
    caminho_meta = saida_dir / "us23_meta.json"
    caminho_meta.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    caminhos.append(caminho_meta)

    print(
        f"[gerar_baselines] n={len(df)} bairros={df['key'].nunique()} "
        f"semanas={df['semana'].nunique()} folds={folds['temporada'].nunique()}"
    )
    for baseline in baselines.BASELINES_US23:
        tabela = validacao[validacao["modelo"] == baseline]
        recall_baseline = recall[recall["modelo"] == baseline]
        print(
            f"  {baseline}: MAE médio={tabela['mae'].mean():.3f} "
            f"skill={tabela['skill_vs_persistencia'].mean():.3f} "
            f"recall_alto_risco={recall_baseline['recall'].mean():.3f}"
        )
    print(f"[gerar_baselines] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
