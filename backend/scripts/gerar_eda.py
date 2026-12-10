"""Gera a EDA por Distrito Sanitário — US16.

Uso:
    cd backend
    python scripts/gerar_eda.py
    python scripts/gerar_eda.py --saida /tmp/eda

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us16_series_ds.csv
    us16_decomposicao.csv
    us16_anos.csv
    us16_series_ds.png
    us16_decomposicao_ds.png
    us16_heatmap_ano_semana.png
    us16_meta.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "notebooks"))

import _comum  # noqa: E402
import eda_ds  # noqa: E402

SAIDA_PADRAO = _comum.SAIDAS_DIR

COLUNAS_SERIES = ["ds", "semana", "ano", "casos", "incidencia_100k"]
COLUNAS_DECOMPOSICAO = ["ds", "semana", "observado", "tendencia", "sazonal", "residuo"]
COLUNAS_ANOS = ["ds", "ano", "casos", "incidencia_100k", "semana_pico",
                "casos_semana_pico", "epidemico"]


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


def _plot_series_ds(series: pd.DataFrame, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(4, 2, figsize=(12, 10), sharex=True)
    for i, (ds, grupo) in enumerate(series.groupby("ds")):
        ax = axes[i // 2, i % 2]
        ax.plot(grupo["semana"], grupo["casos"], linewidth=0.8, color=_comum.CORES_DS[ds])
        ax.set_title(f"DS {ds}")
        ax.grid(alpha=0.25)
    fig.suptitle("US16 · Casos semanais por Distrito Sanitário (2016–2025)")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_decomposicao_ds(series: pd.DataFrame, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(4, 2, figsize=(12, 10), sharex=True)
    for i, ds in enumerate(sorted(series["ds"].unique())):
        grupo = series[series["ds"] == ds].sort_values("semana")
        dec = eda_ds.decompor(
            pd.Series(grupo["casos"].to_numpy(), index=grupo["semana"].to_numpy())
        )
        ax = axes[i // 2, i % 2]
        ax.plot(grupo["semana"], dec["observado"], linewidth=0.7, label="observado", color="black")
        ax.plot(grupo["semana"], dec["tendencia"], linewidth=1.2, label="tendência", color="#e15759")
        ax.set_title(f"DS {ds}")
        ax.grid(alpha=0.25)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2)
    fig.suptitle("US16 · Decomposição STL por DS (observado vs tendência)")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_heatmap(series: pd.DataFrame, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    df = series.copy()
    df["se"] = df["semana"] % 100
    pivot = df.pivot_table(index="ano", columns="se", values="casos", aggfunc="sum")
    pivot = pivot.reindex(sorted(pivot.columns), axis=1).reindex(sorted(pivot.index), axis=0)

    fig, ax = plt.subplots(figsize=(12, 4))
    im = ax.imshow(pivot.values, aspect="auto", cmap="YlOrRd")
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels([str(int(c)) for c in pivot.columns], fontsize=7)
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels([str(int(c)) for c in pivot.index])
    ax.set_title("US16 · Casos por semana epidemiológica e ano (município)")
    ax.set_xlabel("semana epidemiológica")
    ax.set_ylabel("ano")
    fig.colorbar(im, ax=ax, label="casos")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _montar_meta(series: pd.DataFrame, anos: pd.DataFrame, saidas: list[str]) -> dict:
    meta = eda_ds.montar_meta(series=series, anos=anos, saidas=saidas)
    meta["gerado_em"] = datetime.now(timezone.utc).isoformat()
    meta["git_sha"] = _git_sha()
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera a EDA por DS (US16).")
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    args = parser.parse_args(argv)

    series = eda_ds.adicionar_incidencia(eda_ds.carregar_casos_ds())
    anos = eda_ds.comparar_anos(series)

    decomposicoes = []
    for ds, grupo in series.groupby("ds"):
        grupo = grupo.sort_values("semana")
        dec = eda_ds.decompor(
            pd.Series(grupo["casos"].to_numpy(), index=grupo["semana"].to_numpy())
        )
        parte = pd.DataFrame({"ds": ds, "semana": grupo["semana"].to_numpy()})
        parte = pd.concat([parte, dec.reset_index(drop=True)], axis=1)
        decomposicoes.append(parte)
    decomposicao = pd.concat(decomposicoes, ignore_index=True)[COLUNAS_DECOMPOSICAO]

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    gerados: list[str] = []

    series[COLUNAS_SERIES].to_csv(saida_dir / "us16_series_ds.csv", index=False)
    gerados.append("us16_series_ds.csv")
    decomposicao.to_csv(saida_dir / "us16_decomposicao.csv", index=False)
    gerados.append("us16_decomposicao.csv")
    anos[COLUNAS_ANOS].to_csv(saida_dir / "us16_anos.csv", index=False)
    gerados.append("us16_anos.csv")

    _plot_series_ds(series, saida_dir / "us16_series_ds.png")
    gerados.append("us16_series_ds.png")
    _plot_decomposicao_ds(series, saida_dir / "us16_decomposicao_ds.png")
    gerados.append("us16_decomposicao_ds.png")
    _plot_heatmap(series, saida_dir / "us16_heatmap_ano_semana.png")
    gerados.append("us16_heatmap_ano_semana.png")

    meta = _montar_meta(series, anos, gerados)
    (saida_dir / "us16_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    epidemicos = sorted(anos.loc[anos["epidemico"], "ano"].unique().tolist())
    print(f"[gerar_eda] anos epidêmicos: {epidemicos}")
    print(f"[gerar_eda] {len(series)} linhas (8 DS × 522 semanas)")
    print(f"[gerar_eda] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
