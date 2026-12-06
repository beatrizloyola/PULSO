"""Smoke test do pipeline US22 (scripts/gerar_canal_endemico.py)."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("matplotlib")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import gerar_canal_endemico  # noqa: E402


def test_gerar_canal_endemico_artefatos(tmp_path):
    (tmp_path / "us22_antigo.csv").write_text("x", encoding="utf-8")

    codigo = gerar_canal_endemico.main(["--saida", str(tmp_path)])
    assert codigo == 0

    meta = json.loads((tmp_path / "us22_meta.json").read_text(encoding="utf-8"))
    assert meta["issue"] == "US22"
    assert meta["anos_referencia"] == [2017, 2018, 2019, 2021, 2022, 2023]
    assert meta["n_bairros"] == 94
    assert meta["n_ds"] == 8
    assert "us22_antigo.csv" not in meta["saidas"]
    assert "us22_meta.json" in meta["saidas"]

    canal = pd.read_csv(tmp_path / "us22_canal_endemico.csv")
    assert set(canal.columns) >= {
        "nivel", "chave", "ds", "semana", "ano", "casos", "populacao",
        "incidencia_100k", "p25", "p75", "p90", "nivel_risco", "em_referencia",
    }
    assert canal.loc[canal["nivel"] == "bairro", "chave"].nunique() == 94
    assert canal.loc[canal["nivel"] == "ds", "chave"].nunique() == 8
    assert set(canal["nivel_risco"]) <= set(gerar_canal_endemico.ce.ROTULOS)

    resumo = pd.read_csv(tmp_path / "us22_resumo.csv")
    assert set(resumo.columns) == {"nivel", "nivel_risco", "n", "total_semanas", "pct"}
    assert resumo["pct"].between(0, 100).all()

    png = tmp_path / "us22_canal_ds.png"
    assert png.exists()
    assert png.stat().st_size > 10_000
    assert "us22_canal_ds.png" in meta["saidas"]
