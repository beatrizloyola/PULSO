"""Gera o canal endêmico por bairro e DS — US22.

Uso:
    cd backend
    python scripts/gerar_canal_endemico.py
    python scripts/gerar_canal_endemico.py --saida /tmp/canal

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us22_canal_endemico.csv
    us22_resumo.csv
    us22_canal_ds.png
    us22_meta.json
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
import canal_endemico as ce  # noqa: E402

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


def _resumo(classificacao: pd.DataFrame) -> pd.DataFrame:
    total = classificacao.groupby("nivel").size().rename("total_semanas")
    por_nivel = classificacao.groupby(["nivel", "nivel_risco"]).size().rename("n")
    resumo = por_nivel.reset_index().merge(
        total.reset_index(), on="nivel", how="left"
    )
    resumo["pct"] = (100.0 * resumo["n"] / resumo["total_semanas"]).round(2)
    return resumo[["nivel", "nivel_risco", "n", "total_semanas", "pct"]]


def _plot_canal_ds(classificacao: pd.DataFrame, caminho: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ds = classificacao[
        (classificacao["nivel"] == "ds") & (classificacao["ano"] >= 2024)
    ].copy()
    cores = {
        "abaixo": "#4575b4", "esperado": "#91bfdb", "atencao": "#fdae61",
        "alto": "#d73027", "historico_insuficiente": "#bdbdbd",
    }

    fig, axes = plt.subplots(4, 2, figsize=(13, 12), sharex=True)
    for i, (chave, grupo) in enumerate(ds.groupby("chave")):
        grupo = grupo.sort_values("semana")
        ax = axes[i // 2, i % 2]
        ax.plot(grupo["semana"], grupo["p90"], linewidth=0.8, color="#b0b0b0",
                linestyle="--", label="p90 (referência)")
        ax.scatter(
            grupo["semana"], grupo["incidencia_100k"], s=10,
            c=[cores.get(r, "#999999") for r in grupo["nivel_risco"]],
        )
        ax.set_title(f"DS {chave} — 2024–2025")
        ax.grid(alpha=0.25)
    fig.suptitle("US22 · Canal endêmico por DS (pontos coloridos pelo nível de risco)")
    fig.tight_layout()
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _montar_meta(classificacao, saidas) -> dict:
    meta = ce.montar_meta(classificacao=classificacao, saidas=saidas)
    meta["gerado_em"] = datetime.now(timezone.utc).isoformat()
    meta["git_sha"] = _git_sha()
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera o canal endêmico (US22).")
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    args = parser.parse_args(argv)

    serie = ce.serie_semanal()
    limiares = ce.limiares_referencia(serie, ce.ANOS_REFERENCIA)
    classificacao = ce.classificar(serie, limiares, ce.ANOS_REFERENCIA)
    resumo = _resumo(classificacao)

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    gerados: list[str] = []

    classificacao.to_csv(saida_dir / "us22_canal_endemico.csv", index=False)
    gerados.append("us22_canal_endemico.csv")
    resumo.to_csv(saida_dir / "us22_resumo.csv", index=False)
    gerados.append("us22_resumo.csv")

    _plot_canal_ds(classificacao, saida_dir / "us22_canal_ds.png")
    gerados.append("us22_canal_ds.png")

    meta = _montar_meta(classificacao, gerados)
    (saida_dir / "us22_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    alto = int((classificacao["nivel_risco"] == "alto").sum())
    print(f"[gerar_canal_endemico] {alto} semanas rotuladas como 'alto'")
    print(f"[gerar_canal_endemico] anos de referência: {ce.ANOS_REFERENCIA}")
    print(f"[gerar_canal_endemico] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
