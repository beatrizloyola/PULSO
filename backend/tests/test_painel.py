import pandas as pd
import pytest

from app import config
from app.services import forecast_features as ff
from app.shared.painel_schema import (
    SchemaInvalidoError,
    validar_painel_bairro,
    validar_painel_ds,
)


def test_features_us25_troca_hist_por_idh():
    assert "idh" in ff.FEATURES
    assert "hist" not in ff.FEATURES
    assert "casos_lag1" in ff.FEATURES  # casos defasados ficam como previsão (US25)


def test_build_panel_mantem_hist_para_o_painel_de_prioridades():
    # "hist" não é mais feature do forecaster, mas o /prioridade ainda lê essa
    # coluna do painel para o componente "historico" (forecast_serving.py).
    panel = ff.build_panel(config.FORECAST_ANOS)
    assert "hist" in panel.columns
    assert "idh" in panel.columns
    assert panel["idh"].notna().all()


def test_casos_ano_historico_normaliza_e_filtra_bairro_canonico(tmp_path, monkeypatch):
    caminho = tmp_path / "sinan_historico.csv"
    caminho.write_text(
        "bairro,semana,casos,ano\n"
        "AGUA FRIA,201601,8,2016\n"
        "AGUA FRIA,201602,1,2017\n"  # outro ano, não deve entrar
        "BAIRRO INEXISTENTE,201601,99,2016\n",  # sem bairro canônico, descartado
        encoding="utf-8",
    )
    monkeypatch.setattr(ff, "SINAN_HISTORICO_FILE", caminho)

    resultado = ff._casos_ano_historico(2016, {"AGUA FRIA"})

    assert resultado.to_dict("records") == [
        {"bairro_norm": "AGUA FRIA", "semana": 201601, "casos": 8}
    ]


def test_clima_ano_historico_exige_minimo_de_ds_completos(tmp_path, monkeypatch):
    chuva = tmp_path / "chuva_ds.csv"
    chuva.write_text(
        "ds,semana,chuva_mm,completa\n"
        "1,201601,10.0,True\n"
        "2,201601,20.0,True\n"
        "3,201601,30.0,False\n"  # incompleta, não entra na média
        "1,201602,5.0,True\n"  # só 1 DS completo na semana 201602 (< mínimo)
        "1,201701,1.0,True\n",  # outro ano
        encoding="utf-8",
    )
    temp = tmp_path / "temperatura.csv"
    temp.write_text(
        "semana,temp_media,temp_max\n"
        "201601,26.0,30.0\n"
        "201602,27.0,31.0\n"
        "201701,25.0,29.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ff, "CHUVA_DS_HISTORICO_FILE", chuva)
    monkeypatch.setattr(ff, "TEMPERATURA_HISTORICO_FILE", temp)
    monkeypatch.setattr(ff, "MIN_DS_COM_CHUVA_COMPLETA", 2)

    resultado = ff._clima_ano_historico(2016)

    assert resultado.to_dict("records") == [
        {"semana": 201601, "chuva_mm": 15.0, "temp_media": 26.0, "temp_max": 30.0}
    ]


@pytest.fixture(scope="module")
def panel_cru():
    return ff.build_panel(config.FORECAST_ANOS)


@pytest.fixture(scope="module")
def painel_bairro(panel_cru):
    return ff.add_features(panel_cru)


@pytest.fixture(scope="module")
def painel_ds(panel_cru):
    return ff.add_features_ds(ff.build_panel_ds(panel_cru))


def test_painel_bairro_valido(painel_bairro):
    validar_painel_bairro(painel_bairro)  # não levanta


def test_painel_ds_valido(painel_ds):
    validar_painel_ds(painel_ds)  # não levanta
    assert set(painel_ds["ds"].unique()) == {str(i) for i in range(1, 9)}


def test_painel_ds_soma_casos_dos_bairros(painel_bairro, painel_ds):
    # Semana com cobertura garantida (nem a primeira nem a última do histórico).
    semanas_cobertas = sorted(painel_bairro.dropna(subset=["casos"])["semana"].unique())
    semana = semanas_cobertas[len(semanas_cobertas) // 2]
    for ds in painel_ds["ds"].unique():
        esperado = painel_bairro[(painel_bairro["ds"] == ds) & (painel_bairro["semana"] == semana)]["casos"].sum(min_count=1)
        obtido = painel_ds[(painel_ds["ds"] == ds) & (painel_ds["semana"] == semana)]["casos"].iloc[0]
        assert obtido == pytest.approx(esperado)


def test_validacao_falha_com_chave_duplicada():
    df = pd.DataFrame({
        "bairro_id": ["b1", "b1"], "bairro": ["X", "X"], "ds": ["1", "1"], "rpa": ["RPA 1", "RPA 1"],
        "semana": [202501, 202501], "casos": [1, 2], "chuva_mm": [0, 0], "temp_media": [25, 25],
    })
    with pytest.raises(SchemaInvalidoError, match="não é única"):
        validar_painel_bairro(df)


def test_validacao_falha_com_valor_fora_da_faixa():
    df = pd.DataFrame({
        "bairro_id": ["b1"], "bairro": ["X"], "ds": ["1"], "rpa": ["RPA 1"],
        "semana": [202501], "casos": [-5], "chuva_mm": [0], "temp_media": [25],
    })
    with pytest.raises(SchemaInvalidoError, match="casos"):
        validar_painel_bairro(df)


def test_validacao_falha_com_coluna_faltando():
    df = pd.DataFrame({"bairro_id": ["b1"], "semana": [202501]})
    with pytest.raises(SchemaInvalidoError, match="colunas obrigatórias ausentes"):
        validar_painel_bairro(df)


def test_features_bairro_nao_usam_dado_futuro():
    """Nenhuma feature na semana t pode mudar se dados de semanas > t mudarem."""
    panel = ff.build_panel(config.FORECAST_ANOS)
    semanas = sorted(panel["semana"].unique())
    corte = semanas[len(semanas) // 2]

    completo = ff.add_features(panel)
    truncado = ff.add_features(panel[panel["semana"] <= corte].copy())

    a = (completo[completo["semana"] <= corte]
         .sort_values(["bairro", "semana"]).reset_index(drop=True)[ff.FEATURES])
    b = truncado.sort_values(["bairro", "semana"]).reset_index(drop=True)[ff.FEATURES]
    pd.testing.assert_frame_equal(a, b)


def test_features_ds_nao_usam_dado_futuro():
    panel = ff.build_panel(config.FORECAST_ANOS)
    semanas = sorted(panel["semana"].unique())
    corte = semanas[len(semanas) // 2]

    completo = ff.add_features_ds(ff.build_panel_ds(panel))
    truncado = ff.add_features_ds(ff.build_panel_ds(panel[panel["semana"] <= corte].copy()))

    cols = [c for c in completo.columns if c not in ("ds", "semana")]
    a = (completo[completo["semana"] <= corte]
         .sort_values(["ds", "semana"]).reset_index(drop=True)[cols])
    b = truncado.sort_values(["ds", "semana"]).reset_index(drop=True)[cols]
    pd.testing.assert_frame_equal(a, b)
