"""Testes do módulo de baselines (US23): persistência, sazonal ingênuo e
canal endêmico no mesmo rolling-origin por temporada do US24/SP-3."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import baselines  # noqa: E402
import glm_contagem  # noqa: E402


def _painel_sintetico(n_bairros: int = 4, anos: tuple[int, ...] = (2022, 2023)) -> pd.DataFrame:
    """Painel com 52 semanas por ano e sazonalidade, sem depender dos CSVs."""
    rng = np.random.default_rng(7)
    linhas = []
    for ano in anos:
        for se in range(1, 53):
            semana = ano * 100 + se
            estacao = np.sin(2 * np.pi * se / 52)
            for i in range(n_bairros):
                media = 1.5 + 0.8 * max(estacao, 0) + 0.1 * i
                casos = float(rng.poisson(media))
                populacao = 10_000.0 * (i + 1)
                linhas.append({
                    "key": f"BAIRRO {i}",
                    "semana": semana,
                    "casos": casos,
                    "chuva_mm": 5.0 + 2.0 * estacao + rng.normal(0, 0.5),
                    "temp_media": 26.0 + rng.normal(0, 0.5),
                    "populacao": populacao,
                    "incidencia_100k": casos / populacao * 100_000,
                })
    return pd.DataFrame(linhas)


def test_baselines_us23_inclui_persistencia_sazonal_e_canal():
    assert baselines.BASELINES_US23 == (
        glm_contagem.BASELINE_PERSISTENCIA,
        glm_contagem.BASELINE_SAZONAL,
        baselines.BASELINE_CANAL,
    )


def test_limiares_canal_treino_tem_p50_e_p90_por_bairro_e_se():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_sintetico())
    df = glm_contagem.filtrar_completos(painel)
    temporada_teste = sorted(df["temporada"].unique())[-1]
    treino = df[df["temporada"] < temporada_teste]

    limiares = baselines.limiares_canal_treino(treino)

    assert {"key", "se", "p50", "p90"}.issubset(limiares.columns)
    assert (limiares["p50"] <= limiares["p90"]).all()
    assert np.isfinite(limiares.attrs["p50_global"])
    assert np.isfinite(limiares.attrs["p90_global"])


def test_prever_canal_endemico_usa_mediana_do_treino():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_sintetico())
    df = glm_contagem.filtrar_completos(painel)
    temporada_teste = sorted(df["temporada"].unique())[-1]
    treino = df[df["temporada"] < temporada_teste]
    teste = df[df["temporada"] == temporada_teste].copy()

    previsto = baselines.prever_canal_endemico(treino, teste)

    assert previsto.shape == (len(teste),)
    assert np.isfinite(previsto).all()
    assert (previsto >= 0).all()


def test_prever_canal_endemico_sem_historico_usa_mediana_global():
    treino = pd.DataFrame({
        "key": ["A", "A", "B"],
        "semana": [202301, 202302, 202301],
        "incidencia_100k": [10.0, 20.0, 5.0],
    })
    teste = pd.DataFrame({
        "key": ["A"],
        "semana": [202350],
        "populacao": [100_000.0],
    })

    previsto = baselines.prever_canal_endemico(treino, teste)

    mediana_global = float(pd.Series([10.0, 20.0, 5.0]).median())
    assert previsto[0] == pytest.approx(mediana_global * 100_000 / 100_000)


def test_avaliar_baselines_tem_persistencia_sazonal_e_canal():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_sintetico())
    validacao, previsoes, recall = baselines.avaliar_baselines(painel)

    assert set(validacao["modelo"]) == set(baselines.BASELINES_US23)
    assert validacao["skill_vs_persistencia"].notna().all()

    colunas_previstas = [f"pred_{b}" for b in baselines.BASELINES_US23]
    assert list(previsoes.columns) == ["temporada", "key", "semana", "casos", *colunas_previstas]
    assert (previsoes[colunas_previstas] >= 0).all().all()

    assert set(recall["modelo"]) == set(baselines.BASELINES_US23)
    assert recall["precisao"].dropna().between(0, 1).all()
    assert recall["recall"].dropna().between(0, 1).all()


def test_recall_precisao_conta_tp_fn_fp():
    observado = np.array([True, True, False, False])
    previsto = np.array([True, False, True, False])

    resultado = baselines._recall_precisao(2025, "teste", observado, previsto)

    assert resultado == {
        "temporada": 2025,
        "modelo": "teste",
        "n_alto_observado": 2,
        "tp": 1,
        "fn": 1,
        "fp": 1,
        "recall": 0.5,
        "precisao": 0.5,
    }


def test_recall_precisao_sem_alto_observado_e_nan():
    observado = np.array([False, False])
    previsto = np.array([False, True])

    resultado = baselines._recall_precisao(2025, "teste", observado, previsto)

    assert resultado["n_alto_observado"] == 0
    assert np.isnan(resultado["recall"])
