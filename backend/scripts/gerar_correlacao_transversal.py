"""Gera a correlação transversal de fatores territoriais — US18.

Uso:
    cd backend
    python scripts/gerar_correlacao_transversal.py
    python scripts/gerar_correlacao_transversal.py --saida /tmp/corr

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us18_correlacoes.csv
    us18_vif.csv
    us18_matriz_correlacao.png
    us18_dispersao.png
    us18_meta.json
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
import correlacao_transversal as ct  # noqa: E402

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


def _plot_matriz(matriz: pd.DataFrame, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 7))
    im = ax.imshow(matriz.values, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(matriz.columns)))
    ax.set_xticklabels(matriz.columns, rotation=45, ha="right", fontsize=9)
    ax.set_yticks(range(len(matriz.index)))
    ax.set_yticklabels(matriz.index, fontsize=9)
    for i in range(len(matriz)):
        for j in range(len(matriz)):
            ax.text(j, i, f"{matriz.values[i, j]:.2f}", ha="center", va="center",
                    fontsize=7, color="black")
    ax.set_title("US18 · Correlação de Spearman entre variáveis territoriais")
    fig.colorbar(im, ax=ax, label="rho")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_dispersao(base: pd.DataFrame, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    preditores = ct.PREDITORES_VIF
    fig, axes = plt.subplots(2, 3, figsize=(14, 7))
    for i, preditor in enumerate(preditores):
        ax = axes[i // 3, i % 3]
        ax.scatter(base[preditor], base[ct.DESFECHO], s=18, alpha=0.7, color="#4e79a7")
        ax.set_xlabel(preditor)
        ax.set_ylabel(ct.DESFECHO)
        ax.grid(alpha=0.25)
    axes[1, 2].axis("off")
    fig.suptitle("US18 · Incidência média (100k) × preditores territoriais")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _montar_meta(base, correlacoes, vif_tabela, saidas) -> dict:
    meta = ct.montar_meta(
        base=base, correlacoes=correlacoes, vif_tabela=vif_tabela, saidas=saidas
    )
    meta["gerado_em"] = datetime.now(timezone.utc).isoformat()
    meta["git_sha"] = _git_sha()
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera a correlação transversal (US18)."
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    args = parser.parse_args(argv)

    base = ct.montar_base_territorial()
    variaveis = ct.variaveis_disponiveis() + [ct.DESFECHO]
    correlacoes = ct.spearman_pares(base, variaveis)
    matriz = ct.matriz_correlacao(base, variaveis)
    vif_tabela = ct.vif(base, ct.PREDITORES_VIF)

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    gerados: list[str] = []

    correlacoes.to_csv(saida_dir / "us18_correlacoes.csv", index=False)
    gerados.append("us18_correlacoes.csv")
    vif_tabela.to_csv(saida_dir / "us18_vif.csv", index=False)
    gerados.append("us18_vif.csv")

    _plot_matriz(matriz, saida_dir / "us18_matriz_correlacao.png")
    gerados.append("us18_matriz_correlacao.png")
    _plot_dispersao(base, saida_dir / "us18_dispersao.png")
    gerados.append("us18_dispersao.png")

    meta = _montar_meta(base, correlacoes, vif_tabela, gerados)
    (saida_dir / "us18_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    significativos = correlacoes[correlacoes["q"] < 0.05]
    print(f"[gerar_correlacao_transversal] {len(significativos)} pares com q < 0,05")
    print(f"[gerar_correlacao_transversal] VIF: {vif_tabela.to_dict(orient='records')}")
    print(f"[gerar_correlacao_transversal] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
