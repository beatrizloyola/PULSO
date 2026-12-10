"""Smoke test do pipeline US16 (scripts/gerar_eda.py)."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("statsmodels")
pytest.importorskip("matplotlib")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import gerar_eda  # noqa: E402


def test_gerar_eda_artefatos(tmp_path):
    (tmp_path / "us16_antigo.csv").write_text("x", encoding="utf-8")

    codigo = gerar_eda.main(["--saida", str(tmp_path)])
    assert codigo == 0

    meta = json.loads((tmp_path / "us16_meta.json").read_text(encoding="utf-8"))
    assert meta["issue"] == "US16"
    assert meta["n_ds"] == 8
    assert meta["n_semanas"] == 522
    assert meta["anos_epidemicos"] == [2016, 2021, 2025]
    assert "us16_antigo.csv" not in meta["saidas"]
    assert "us16_meta.json" in meta["saidas"]

    series = pd.read_csv(tmp_path / "us16_series_ds.csv")
    assert set(series.columns) == set(gerar_eda.COLUNAS_SERIES)
    assert series["ds"].nunique() == 8
    assert series["semana"].nunique() == 522
    assert (series["incidencia_100k"] >= 0).all()

    dec = pd.read_csv(tmp_path / "us16_decomposicao.csv")
    assert set(dec.columns) == set(gerar_eda.COLUNAS_DECOMPOSICAO)
    # Reconstrução aditiva por amostragem (sem NaN).
    amostra = dec.dropna()
    assert np_allclose(amostra["tendencia"] + amostra["sazonal"] + amostra["residuo"],
                       amostra["observado"], atol=1e-6)

    anos = pd.read_csv(tmp_path / "us16_anos.csv")
    assert set(anos.columns) == set(gerar_eda.COLUNAS_ANOS)
    assert len(anos) == 80
    assert set(anos.loc[anos["epidemico"], "ano"]) == {2016, 2021, 2025}

    for nome in ["us16_series_ds.png", "us16_decomposicao_ds.png", "us16_heatmap_ano_semana.png"]:
        caminho = tmp_path / nome
        assert caminho.exists(), nome
        assert caminho.stat().st_size > 10_000, nome
        assert nome in meta["saidas"]


def np_allclose(a, b, atol=1e-6):
    import numpy as np
    return np.allclose(a, b, atol=atol)
