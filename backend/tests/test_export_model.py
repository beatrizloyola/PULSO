"""Testes do gate de promoção (US26) — scripts/export_model.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import export_model  # noqa: E402


def _metricas(**overrides):
    base = {
        "mae_xgb": 1.0, "mae_persistencia": 2.0,
        "precisao_k_xgb": 0.6, "precisao_k_persistencia": 0.5,
        "recall_alto_risco_xgb": 0.4, "recall_alto_risco_persistencia": 0.3,
    }
    base.update(overrides)
    return base


def test_gate_aprova_quando_tudo_bate_a_persistencia():
    assert export_model.gate({"h1": _metricas()}) == []


def test_gate_reprova_mae_pior_que_persistencia():
    falhas = export_model.gate({"h1": _metricas(mae_xgb=2.5)})
    assert len(falhas) == 1
    assert "MAE" in falhas[0]


def test_gate_reprova_precisao_k_pior_que_persistencia():
    falhas = export_model.gate({"h1": _metricas(precisao_k_xgb=0.1)})
    assert len(falhas) == 1
    assert "P@K" in falhas[0]


def test_gate_reprova_recall_alto_risco_pior_que_persistencia():
    falhas = export_model.gate({"h1": _metricas(recall_alto_risco_xgb=0.1)})
    assert len(falhas) == 1
    assert "recall de alto risco" in falhas[0]


def test_gate_nao_reprova_quando_recall_e_indefinido():
    # None = sem semana de alto risco observada no teste; não é reprovação.
    falhas = export_model.gate({
        "h1": _metricas(recall_alto_risco_xgb=None, recall_alto_risco_persistencia=None),
    })
    assert falhas == []
