"""Gera a correlação defasada (CCF) clima × casos — US17.

Uso:
    cd backend
    python scripts/gerar_correlacao_defasada.py
    python scripts/gerar_correlacao_defasada.py --ovitrampas /caminho/ovitrampas.csv

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us17_correlacoes.csv
    us17_resumo.csv
    us17_heatmap_lag_ds.png
    us17_meta.json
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
import correlacao_defasada as cd  # noqa: E402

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


def _resumo(correlacoes: pd.DataFrame, ovitrampas_disponivel: bool) -> pd.DataFrame:
    linhas = []
    for (variavel, ds), grupo in correlacoes.groupby(["variavel", "ds"]):
        validos = grupo.dropna(subset=["rho"])
        if validos.empty:
            continue
        melhor = validos.loc[validos["rho"].abs().idxmax()]
        linhas.append({
            "variavel": variavel,
            "ds": ds,
            "melhor_lag": int(melhor["lag"]),
            "rho": float(melhor["rho"]),
            "q": float(melhor["q"]),
            "significativo": bool(melhor["significativo"]),
        })
    resumo = pd.DataFrame(linhas)
    if not ovitrampas_disponivel:
        resumo = pd.concat(
            [resumo, pd.DataFrame([{"variavel": "ovitrampas", "status": "indisponivel"}])],
            ignore_index=True,
        )
    return resumo


def _plot_heatmap(correlacoes: pd.DataFrame, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    df = correlacoes.copy()
    df["rotulo"] = df["variavel"] + " / DS " + df["ds"].astype(str)
    pivot = df.pivot_table(index="rotulo", columns="lag", values="rho", aggfunc="mean")
    pivot = pivot.reindex(sorted(pivot.columns), axis=1)

    fig, ax = plt.subplots(figsize=(10, max(6, 0.4 * len(pivot) + 2)))
    im = ax.imshow(pivot.values, aspect="auto", cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels([str(int(c)) for c in pivot.columns], fontsize=9)
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index, fontsize=8)
    ax.set_title("US17 · CCF dessazonalizada — rho por lag, variável e DS")
    ax.set_xlabel("lag (semanas)")
    fig.colorbar(im, ax=ax, label="rho")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _montar_meta(correlacoes, saidas, ovitrampas_disponivel) -> dict:
    meta = cd.montar_meta(
        correlacoes=correlacoes, saidas=saidas,
        ovitrampas_disponivel=ovitrampas_disponivel,
    )
    meta["gerado_em"] = datetime.now(timezone.utc).isoformat()
    meta["git_sha"] = _git_sha()
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera a correlação defasada (US17)."
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    parser.add_argument(
        "--ovitrampas",
        type=Path,
        default=None,
        help="CSV opcional com colunas ds, semana, ipo, ido.",
    )
    args = parser.parse_args(argv)

    painel = cd.montar_serie_ds()

    ovitrampas = None
    if args.ovitrampas is not None:
        ovitrampas = cd.carregar_ovitrampas(args.ovitrampas)

    correlacoes = cd.matriz_ccf(painel, ovitrampas=ovitrampas)
    resumo = _resumo(correlacoes, ovitrampas_disponivel=ovitrampas is not None)

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    gerados: list[str] = []

    correlacoes.to_csv(saida_dir / "us17_correlacoes.csv", index=False)
    gerados.append("us17_correlacoes.csv")
    resumo.to_csv(saida_dir / "us17_resumo.csv", index=False)
    gerados.append("us17_resumo.csv")

    _plot_heatmap(correlacoes, saida_dir / "us17_heatmap_lag_ds.png")
    gerados.append("us17_heatmap_lag_ds.png")

    meta = _montar_meta(correlacoes, gerados, ovitrampas is not None)
    (saida_dir / "us17_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    print(f"[gerar_correlacao_defasada] variáveis: {sorted(correlacoes['variavel'].unique())}")
    print(f"[gerar_correlacao_defasada] ovitrampas: {'sim' if ovitrampas is not None else 'indisponível'}")
    print(f"[gerar_correlacao_defasada] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
