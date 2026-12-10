"""Testes da tradução e agregação por DS dos fatores do modelo (US27)."""
import pytest

from app.ml import explicacao


def test_traduzir_usa_o_dicionario_do_glossario():
    assert explicacao.traduzir("chuva_lag2") == "chuva acumulada 2 semanas antes"
    assert explicacao.traduzir("idh") == "IDH do bairro (Atlas 2010)"


def test_traduzir_sem_entrada_devolve_a_propria_feature():
    assert explicacao.traduzir("feature_desconhecida") == "feature_desconhecida"


def test_todas_as_features_do_modelo_tem_traducao():
    from app.services.forecast_features import FEATURES

    faltando = [f for f in FEATURES if f not in explicacao.TRADUCAO_FEATURES]
    assert faltando == []


def test_top_fatores_ds_ordena_por_importancia_media():
    contribuicoes = [
        [
            {"feature": "chuva_mm", "contribuicao": 0.5},
            {"feature": "idh", "contribuicao": -0.1},
        ],
        [
            {"feature": "chuva_mm", "contribuicao": 0.1},
            {"feature": "idh", "contribuicao": -0.1},
        ],
    ]

    top = explicacao.top_fatores_ds(contribuicoes, k=5)

    assert [linha["feature"] for linha in top] == ["chuva_mm", "idh"]
    assert top[0]["termo"] == "chuva desta semana"
    assert top[0]["importancia_media"] == pytest.approx(0.3)
    assert top[0]["direcao"] == "aumenta o risco"
    assert top[1]["direcao"] == "reduz o risco"
    assert top[0]["n_bairros"] == 2


def test_top_fatores_ds_respeita_k():
    contribuicoes = [[
        {"feature": f"f{i}", "contribuicao": float(i)} for i in range(10)
    ]]

    assert len(explicacao.top_fatores_ds(contribuicoes, k=3)) == 3


def test_top_fatores_ds_rejeita_lista_vazia():
    with pytest.raises(ValueError, match="nenhuma contribuição"):
        explicacao.top_fatores_ds([])
