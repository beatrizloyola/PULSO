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
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "notebooks"))

import _comum  # noqa: E402

SAIDA_PADRAO = _comum.SAIDAS_DIR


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
    parser.parse_args(argv)
    raise NotImplementedError


if __name__ == "__main__":
    raise SystemExit(main())
