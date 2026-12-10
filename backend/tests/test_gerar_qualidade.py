"""Smoke test do pipeline US15 (scripts/gerar_qualidade.py).

Roda o script de verdade em um diretório temporário. Pula no CI de ML, que não
instala ``geopandas``/``matplotlib``.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("geopandas")
pytest.importorskip("matplotlib")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import gerar_qualidade  # noqa: E402


def test_gerar_qualidade_artefatos(tmp_path):
    (tmp_path / "us15_antigo.csv").write_text("x", encoding="utf-8")

    codigo = gerar_qualidade.main(["--saida", str(tmp_path)])
    assert codigo == 0

    meta = json.loads((tmp_path / "us15_meta.json").read_text(encoding="utf-8"))
    assert meta["issue"] == "US15"
    assert "us15_antigo.csv" not in meta["saidas"]
    assert "us15_meta.json" in meta["saidas"]
    assert {"US11", "US12", "US13"} <= {p["id"] for p in meta["pendencias"]}
    assert "US08" not in {p["id"] for p in meta["pendencias"]}
    assert meta["cobertura"]["chuva_faltantes"] == 1111
    assert meta["cobertura"]["chuva_total"] == 4176
    assert meta["cobertura"]["sinan_fora_lookup"]["grafias"] == 33
    assert meta["cobertura"]["sinan_fora_lookup"]["casos"] == 36

    tabela = pd.read_csv(tmp_path / "us15_qualidade.csv")
    for col in [
        "fonte", "variavel", "ds", "ano", "n", "n_esperado", "faltantes",
        "pct_faltantes", "semanas_sem_notificacao", "outliers", "pct_outliers",
        "minimo", "p25", "mediana", "p75", "maximo", "nota",
    ]:
        assert col in tabela.columns
    assert tabela["pct_faltantes"].between(0, 100).all()
    assert set(tabela["fonte"]) == set(gerar_qualidade.qualidade.FONTES)

    resumo = pd.read_csv(tmp_path / "us15_resumo_fonte.csv")
    assert {"fonte", "ano", "n_esperado", "faltantes"} <= set(resumo.columns)

    for nome in ["us15_faltantes_heatmap.png", "us15_outliers_heatmap.png"]:
        caminho = tmp_path / nome
        assert caminho.exists(), nome
        assert caminho.stat().st_size > 10_000, nome
        assert nome in meta["saidas"]
