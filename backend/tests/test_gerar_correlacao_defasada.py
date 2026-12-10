"""Smoke test do pipeline US17 (scripts/gerar_correlacao_defasada.py)."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("scipy")
pytest.importorskip("statsmodels")
pytest.importorskip("matplotlib")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import gerar_correlacao_defasada  # noqa: E402


def test_gerar_correlacao_defasada_artefatos(tmp_path):
    (tmp_path / "us17_antigo.csv").write_text("x", encoding="utf-8")

    codigo = gerar_correlacao_defasada.main(["--saida", str(tmp_path)])
    assert codigo == 0

    meta = json.loads((tmp_path / "us17_meta.json").read_text(encoding="utf-8"))
    assert meta["issue"] == "US17"
    assert meta["ovitrampas_disponivel"] is False
    assert "us17_antigo.csv" not in meta["saidas"]
    assert "us17_meta.json" in meta["saidas"]
    assert "US12" in [p["id"] for p in meta["pendencias"]]

    correlacoes = pd.read_csv(tmp_path / "us17_correlacoes.csv")
    assert set(correlacoes["variavel"]) == {"chuva_mm", "temp_media"}
    assert correlacoes["ds"].nunique() == 8
    assert set(correlacoes["lag"]) == set(range(0, 9))
    assert correlacoes["rho"].between(-1, 1).all()

    resumo = pd.read_csv(tmp_path / "us17_resumo.csv")
    assert (resumo["variavel"] == "ovitrampas").any()
    ov = resumo[resumo["variavel"] == "ovitrampas"].iloc[0]
    assert ov["status"] == "indisponivel"

    heatmap = tmp_path / "us17_heatmap_lag_ds.png"
    assert heatmap.exists()
    assert heatmap.stat().st_size > 10_000
    assert "us17_heatmap_lag_ds.png" in meta["saidas"]


def test_gerar_correlacao_defasada_com_ovitrampas(tmp_path):
    ovitrampas = tmp_path / "ovitrampas.csv"
    # Dois anos (mesmas SE) com padrões diferentes, para a climatologia semanal
    # não zerar os resíduos.
    semanas = [201601 + i for i in range(8)] + [201701 + i for i in range(8)]
    n = len(semanas)
    pd.DataFrame({
        "ds": ["1"] * n,
        "semana": semanas,
        "ipo": [1.0, 2, 3, 4, 5, 6, 7, 8] + [8.0, 7, 6, 5, 4, 3, 2, 1],
        "ido": [10.0, 20, 30, 40, 50, 60, 70, 80] + [80.0, 70, 60, 50, 40, 30, 20, 10],
    }).to_csv(ovitrampas, index=False)

    codigo = gerar_correlacao_defasada.main([
        "--saida", str(tmp_path / "out"),
        "--ovitrampas", str(ovitrampas),
    ])
    assert codigo == 0

    meta = json.loads((tmp_path / "out" / "us17_meta.json").read_text(encoding="utf-8"))
    assert meta["ovitrampas_disponivel"] is True

    correlacoes = pd.read_csv(tmp_path / "out" / "us17_correlacoes.csv")
    assert {"ipo", "ido"} <= set(correlacoes["variavel"])
