"""Smoke test do pipeline US19 (scripts/gerar_selecao.py)."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import gerar_selecao  # noqa: E402


def test_gerar_selecao_artefatos(tmp_path):
    saidas = Path(__file__).resolve().parents[1] / "notebooks" / "saidas"
    if not (saidas / "us17_correlacoes.csv").exists():
        pytest.skip("saídas da US17/US18 não geradas")

    (tmp_path / "us19_antigo.csv").write_text("x", encoding="utf-8")

    codigo = gerar_selecao.main([
        "--saida", str(tmp_path),
        "--evidencias", str(saidas),
    ])
    assert codigo == 0

    meta = json.loads((tmp_path / "us19_meta.json").read_text(encoding="utf-8"))
    assert meta["issue"] == "US19"
    assert "us19_antigo.csv" not in meta["saidas"]
    assert "us19_meta.json" in meta["saidas"]
    assert {"ovitrampas", "lst", "intermitencia"} <= set(meta["pendentes"])

    tabela = pd.read_csv(tmp_path / "us19_variaveis.csv")
    assert set(tabela.columns) >= {
        "variavel", "fonte", "disponivel", "metrica", "valor", "q_bh", "vif",
        "decisao", "justificativa", "condicao",
    }
    assert tabela["variavel"].is_unique
    assert set(tabela["decisao"]) <= {
        "entra", "entra_estratificador", "sai", "sai_colinearidade", "pendente",
    }
    # sin_woy/cos_woy sempre entram.
    for nome in ("sin_woy", "cos_woy"):
        assert tabela.loc[tabela["variavel"] == nome, "decisao"].iloc[0] == "entra"
