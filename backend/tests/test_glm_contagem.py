"""Testes do painel e do harness de validação temporal da US24.

Só dependem de pandas/numpy; o GLM e o MLflow ficam em `scripts/gerar_glm.py`
e são pulados no CI de ML.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import glm_contagem


def _painel_fake(anos=(2023, 2024), n_bairros=3) -> pd.DataFrame:
    """Painel sintético completo: 52 semanas por ano, sem NaN."""
    linhas = []
    semanas = [
        ano * 100 + semana
        for ano in anos
        for semana in range(1, 53)
    ]
    for i, key in enumerate([f"BAIRRO {j}" for j in range(n_bairros)]):
        for semana in semanas:
            linhas.append({
                "key": key,
                "semana": semana,
                "casos": float((semana % 7) + i),
                "chuva_mm": 10.0 + (semana % 5),
                "temp_media": 26.0,
                "populacao": 10_000.0 * (i + 1),
            })
    return pd.DataFrame(linhas)


def test_adicionar_features_usa_lags_e_nao_vaza_a_semana_do_alvo():
    painel = _painel_fake(n_bairros=1).head(8).copy()
    painel["chuva_mm"] = [1, 2, 3, 4, 5, 6, 7, 8]

    df = glm_contagem.adicionar_features(painel)

    # chuva_lag2 na 3ª linha = chuva da 1ª linha.
    assert df.loc[2, "chuva_lag2"] == 1
    # chuva_roll4 na 5ª linha = soma das semanas t-4..t-1 = 1+2+3+4.
    assert df.loc[4, "chuva_roll4"] == 10
    # As duas primeiras linhas não têm lag2/roll4 (viram NaN).
    assert df.loc[:1, "chuva_lag2"].isna().all()
    assert df.loc[:3, "chuva_roll4"].isna().all()
    # Harmônicos ficam no intervalo [-1, 1].
    assert df["sin_woy"].between(-1, 1).all()
    assert df["cos_woy"].between(-1, 1).all()


def test_adicionar_features_rejeita_bairro_semana_duplicado():
    painel = _painel_fake(n_bairros=1).head(4).copy()
    painel = pd.concat([painel, painel.iloc[[0]]], ignore_index=True)

    with pytest.raises(ValueError, match="duplicado"):
        glm_contagem.adicionar_features(painel)


def test_adicionar_offset_e_log_da_populacao():
    painel = pd.DataFrame({"populacao": [1_000.0, 5_000.0]})

    df = glm_contagem.adicionar_offset(painel)

    assert np.allclose(df["log_populacao"], np.log([1_000.0, 5_000.0]))


def test_adicionar_offset_rejeita_populacao_invalida():
    with pytest.raises(ValueError, match="popula"):
        glm_contagem.adicionar_offset(pd.DataFrame({"populacao": [0.0]}))


def test_filtrar_completos_remove_nan_e_rejeita_negativo():
    painel = _painel_fake(n_bairros=1).head(10)
    bruto = glm_contagem.carregar_painel_semanal(painel=painel)
    completo = glm_contagem.filtrar_completos(bruto)
    assert len(completo) > 0
    assert len(completo) < len(bruto)  # as primeiras semanas não têm lag/roll

    incompleto = completo.copy()
    incompleto.loc[incompleto.index[0], "casos"] = np.nan
    assert len(glm_contagem.filtrar_completos(incompleto)) == len(completo) - 1

    negativo = completo.copy()
    negativo.loc[negativo.index[0], "casos"] = -1
    with pytest.raises(ValueError, match="negativo"):
        glm_contagem.filtrar_completos(negativo)


def test_folds_por_temporada_treinam_so_no_passado_e_respeitam_purga():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_fake())
    df = glm_contagem.filtrar_completos(painel)

    folds = glm_contagem.folds_por_temporada(df)

    assert folds["temporada"].tolist() == [2024]
    fold = folds.iloc[0]
    assert fold["semana_treino_max"] < fold["semana_teste_min"]
    assert fold["semana_treino_min"] // 100 == 2023
    # 52 semanas menos as 4 iniciais sem lag/roll.
    assert fold["n_semanas_treino"] == 48


def test_folds_rejeitam_temporada_sem_dados_e_treino_curto():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_fake())
    df = glm_contagem.filtrar_completos(painel)

    with pytest.raises(ValueError, match="sem dados"):
        glm_contagem.folds_por_temporada(df, anos_teste=[2030])

    with pytest.raises(ValueError, match="nenhum fold"):
        glm_contagem.folds_por_temporada(df, minimo_semanas_treino=100)


def test_baselines_de_persistencia_e_sazonal_usam_a_serie_observada():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_fake())
    casos = glm_contagem.casos_observados(painel)
    anteriores = glm_contagem._semanas_anteriores(painel["semana"])
    teste = painel[painel["semana"] >= 202401].head(2)

    persistencia = glm_contagem.prever_persistencia(casos, teste, anteriores)
    sazonal = glm_contagem.prever_sazonal_ingenuo(casos, teste)

    # Primeira semana de 2024 → última semana de 2023.
    assert persistencia[0] == casos[("BAIRRO 0", 202352)]
    # Mesma semana do ano anterior.
    assert sazonal[0] == casos[("BAIRRO 0", 202301)]


def test_metricas_ignoram_nan_e_calculam_vies():
    resultado = glm_contagem.metricas(
        observado=[1, 2, np.nan, 4],
        previsto=[2, 2, 9, 3],
    )

    assert resultado["n_validos"] == 3
    assert resultado["mae"] == pytest.approx(2 / 3)
    assert resultado["vies"] == pytest.approx((1 + 0 - 1) / 3)
    assert resultado["spearman"] is not None


def test_avaliar_rolling_origin_devolve_uma_linha_por_modelo_e_temporada():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_fake())

    def ajustar_prever(treino, teste):
        # "Modelo" trivial: média de casos do treino no mesmo bairro.
        media = treino.groupby("key")["casos"].mean()
        return teste["key"].map(media).fillna(0).to_numpy()

    validacao, previsoes = glm_contagem.avaliar_rolling_origin(
        painel, ajustar_prever
    )

    assert set(validacao["temporada"]) == {2024}
    assert set(validacao["modelo"]) == {
        glm_contagem.MODELO_GLM,
        *glm_contagem.BASELINES,
    }
    assert validacao["skill_vs_persistencia"].notna().all()
    persistencia = validacao[validacao["modelo"] == "persistencia"].iloc[0]
    assert persistencia["skill_vs_persistencia"] == pytest.approx(1.0)
    assert set(previsoes.columns) == {
        "temporada", "key", "semana", "casos",
        "pred_glm_nb2", "pred_persistencia", "pred_sazonal_ingenuo",
    }
    assert (previsoes["pred_glm_nb2"] >= 0).all()


def test_avaliar_rolling_origin_rejeita_nome_de_baseline():
    painel = glm_contagem.carregar_painel_semanal(painel=_painel_fake())

    with pytest.raises(ValueError, match="reservado"):
        glm_contagem.avaliar_rolling_origin(
            painel,
            lambda treino, teste: np.zeros(len(teste)),
            nome_modelo="persistencia",
        )


def test_painel_real_tem_features_e_offset():
    painel = glm_contagem.carregar_painel_semanal()
    df = glm_contagem.filtrar_completos(painel)

    assert painel["key"].nunique() == 94
    assert set(glm_contagem.FEATURES).issubset(painel.columns)
    assert (painel["populacao"] > 0).all()
    assert np.allclose(df["log_populacao"], np.log(df["populacao"]))
    assert len(df) > 0
    # Ano civil = temporada neste recorte.
    assert (df["temporada"] == df["semana"] // 100).all()
