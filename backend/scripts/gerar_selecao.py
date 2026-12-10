"""Gera a lista de variáveis que entram e saem — US19.

Uso:
    cd backend
    python scripts/gerar_selecao.py
    python scripts/gerar_selecao.py --saida /tmp/selecao

Depende das saídas da US17 e da US18 em ``notebooks/saidas``.

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us19_variaveis.csv
    us19_meta.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR / "notebooks"))

import _comum  # noqa: E402
import selecao_variaveis as sv  # noqa: E402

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera a lista de variáveis (US19)."
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    parser.add_argument(
        "--evidencias",
        type=Path,
        default=SAIDA_PADRAO,
        help="Diretório com us17_*/us18_* (default: mesmo de --saida).",
    )
    args = parser.parse_args(argv)

    evidencias = sv.carregar_evidencias(args.evidencias)
    decisao = sv.decidir(evidencias)
    sv.validar_decisoes(decisao)

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)

    decisao.to_csv(saida_dir / "us19_variaveis.csv", index=False)

    meta = sv.montar_meta(decisao=decisao, saidas=["us19_variaveis.csv"])
    meta["gerado_em"] = datetime.now(timezone.utc).isoformat()
    meta["git_sha"] = _git_sha()
    (saida_dir / "us19_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    entram = decisao[decisao["decisao"].isin(["entra", "entra_estratificador"])]
    print(f"[gerar_selecao] entram: {sorted(entram['variavel'].tolist())}")
    print(f"[gerar_selecao] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
