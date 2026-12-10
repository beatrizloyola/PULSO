"""Gera o relatório de qualidade de dados — US15.

Uso:
    cd backend
    python scripts/gerar_qualidade.py
    python scripts/gerar_qualidade.py --saida /tmp/qualidade

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us15_qualidade.csv
    us15_resumo_fonte.csv
    us15_faltantes_heatmap.png
    us15_outliers_heatmap.png
    us15_meta.json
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
import qualidade  # noqa: E402

SAIDA_PADRAO = _comum.SAIDAS_DIR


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


def _heatmap(tabela: pd.DataFrame, coluna: str, titulo: str, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    df = tabela.copy()
    df["rotulo"] = df["fonte"].astype(str) + " / DS " + df["ds"].astype(str)
    pivot = (
        df.pivot_table(index="rotulo", columns="ano", values=coluna, aggfunc="sum")
        .fillna(0)
    )
    pivot = pivot.reindex(sorted(pivot.columns), axis=1)

    fig, ax = plt.subplots(figsize=(12, max(6, 0.35 * len(pivot) + 2)))
    im = ax.imshow(pivot.values, aspect="auto", cmap="YlOrRd")
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels([str(int(c)) for c in pivot.columns], fontsize=9)
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index, fontsize=8)
    ax.set_title(titulo)
    ax.set_xlabel("ano")
    fig.colorbar(im, ax=ax, label=coluna)
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _montar_meta(tabela: pd.DataFrame, resumo: pd.DataFrame, saidas: list[str]) -> dict:
    meta = qualidade.montar_meta(tabela=tabela, resumo=resumo, saidas=saidas)
    meta["gerado_em"] = datetime.now(timezone.utc).isoformat()
    meta["git_sha"] = _git_sha()
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera o relatório de qualidade de dados (US15)."
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    args = parser.parse_args(argv)

    tabela = qualidade.tabela_qualidade()
    resumo = qualidade.resumo_por_fonte(tabela)

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    gerados: list[str] = []

    tabela.to_csv(saida_dir / "us15_qualidade.csv", index=False)
    gerados.append("us15_qualidade.csv")
    resumo.to_csv(saida_dir / "us15_resumo_fonte.csv", index=False)
    gerados.append("us15_resumo_fonte.csv")

    _heatmap(
        tabela, "pct_faltantes",
        "US15 · % de faltantes por fonte/DS e ano",
        saida_dir / "us15_faltantes_heatmap.png",
    )
    gerados.append("us15_faltantes_heatmap.png")
    _heatmap(
        tabela, "outliers",
        "US15 · nº de outliers (IQR 1,5) por fonte/DS e ano",
        saida_dir / "us15_outliers_heatmap.png",
    )
    gerados.append("us15_outliers_heatmap.png")

    meta = _montar_meta(tabela, resumo, gerados)
    (saida_dir / "us15_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    chuva = resumo[resumo["fonte"] == "chuva"]
    print(
        f"[gerar_qualidade] chuva {int(chuva['faltantes'].sum())}/"
        f"{int(chuva['n_esperado'].sum())} registros com falha de cobertura"
    )
    print(f"[gerar_qualidade] {len(tabela)} linhas na tabela de qualidade")
    print(f"[gerar_qualidade] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
