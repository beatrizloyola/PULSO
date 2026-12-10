"""Smoke test do pipeline US18 (scripts/gerar_correlacao_transversal.py)."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("geopandas")
pytest.importorskip("matplotlib")
pytest.importorskip("statsmodels")
pytest.importorskip("scipy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import gerar_correlacao_transversal  # noqa: E402


def test_gerar_correlacao_transversal_artefatos(tmp_path):
    (tmp_path / "us18_antigo.csv").write_text("x", encoding="utf-8")

    codigo = gerar_correlacao_transversal.main(["--saida", str(tmp_path)])
    assert codigo == 0

    meta = json.loads((tmp_path / "us18_meta.json").read_text(encoding="utf-8"))
    assert meta["issue"] == "US18"
    assert meta["n_bairros"] == 94
    assert "us18_antigo.csv" not in meta["saidas"]
    assert "us18_meta.json" in meta["saidas"]
    assert {"US11", "US13"} <= {p["id"] for p in meta["pendencias"]}

    correlacoes = pd.read_csv(tmp_path / "us18_correlacoes.csv")
    assert set(correlacoes.columns) == {"var1", "var2", "rho", "p", "q", "n"}
    assert correlacoes["rho"].between(-1, 1).all()
    assert (correlacoes["q"] >= correlacoes["p"] - 1e-12).all()

    vif = pd.read_csv(tmp_path / "us18_vif.csv")
    assert set(vif.columns) == {"variavel", "vif", "status"}
    assert (vif["vif"] >= 1).all()

    for nome in ["us18_matriz_correlacao.png", "us18_dispersao.png"]:
        caminho = tmp_path / nome
        assert caminho.exists(), nome
        assert caminho.stat().st_size > 10_000, nome
        assert nome in meta["saidas"]
