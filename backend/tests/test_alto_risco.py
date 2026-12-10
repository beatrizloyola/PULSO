"""Testes do recall de alto risco (US26), reusando o limiar do canal
endêmico (US22) — ver app/ml/alto_risco.py."""
import pandas as pd
import pytest

from app.ml import alto_risco


@pytest.fixture
def limiares():
    return pd.DataFrame({
        "bairro_norm": ["A", "A", "B"],
        "semana": [202501, 202502, 202501],
        "p90": [10.0, 10.0, 50.0],
        "populacao": [10_000.0, 10_000.0, 100_000.0],
    })


def test_recall_alto_risco_conta_semanas_observadas_acima_do_p90(limiares):
    # incidência (casos/populacao*100000): A/202501 = 20 (alto, p90=10);
    # A/202502 = 5 (não é alto); B/202501 = 60 (alto, p90=50).
    test = pd.DataFrame({
        "bairro_norm": ["A", "A", "B"],
        "semana": [202501, 202502, 202501],
        "casos": [2.0, 0.5, 60.0],  # observado (truth_col)
        "pred": [2.0, 0.5, 10.0],  # XGB erra a semana de alto risco do B
    })

    recall = alto_risco.recall_alto_risco(test, "pred", "casos", limiares)

    # 2 semanas de alto risco observadas (A/202501, B/202501); só A/202501
    # também é "alto" na previsão -> recall = 1/2.
    assert recall == 0.5


def test_recall_alto_risco_none_sem_semana_de_alto_risco(limiares):
    test = pd.DataFrame({
        "bairro_norm": ["A", "A"],
        "semana": [202501, 202502],
        "casos": [0.1, 0.1],
        "pred": [0.1, 0.1],
    })

    assert alto_risco.recall_alto_risco(test, "pred", "casos", limiares) is None


def test_recall_alto_risco_exige_limiar_para_toda_semana_do_teste(limiares):
    test = pd.DataFrame({
        "bairro_norm": ["A"],
        "semana": [202599],  # sem limiar nesse (bairro, semana)
        "casos": [10.0],
        "pred": [10.0],
    })

    with pytest.raises(ValueError, match="sem limiar do canal endêmico"):
        alto_risco.recall_alto_risco(test, "pred", "casos", limiares)


def test_carregar_limiares_bairro_real_cobre_94_bairros():
    limiares = alto_risco.carregar_limiares_bairro()
    assert limiares["bairro_norm"].nunique() == 94
    assert not limiares.duplicated(["bairro_norm", "semana"]).any()
    assert (limiares["populacao"] > 0).all()
