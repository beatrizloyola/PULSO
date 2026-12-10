import json
import time

import pandas as pd
import pytest

from app import config
from app.services import socioterritorial
from scripts import build_censo_2022

CENSO_FILE = config.DATA_DIR / "censo_2022.json"


@pytest.fixture(autouse=True)
def _limpar_cache_censo():
    """Isola o cache em memória do Censo 2022 entre testes."""
    socioterritorial._cache_censo["dados"] = None
    socioterritorial._cache_censo["assinatura"] = None
    socioterritorial._avisou_ausencia_censo = False
    yield
    socioterritorial._cache_censo["dados"] = None
    socioterritorial._cache_censo["assinatura"] = None
    socioterritorial._avisou_ausencia_censo = False


def _lookup_sintetico():
    return [
        {"id": "b1", "nome": "AGUA FRIA", "ds": "2", "rpa": "RPA 1"},
        {"id": "b2", "nome": "PAU FERRO", "ds": "3", "rpa": "RPA 2"},
        {"id": "b3", "nome": "BOA VIAGEM", "ds": "6", "rpa": "RPA 5"},
    ]


def test_agregar_setores_para_bairro_e_ds_confere_total_municipal():
    lookup = _lookup_sintetico()
    df_setores = pd.DataFrame([
        {"CD_SETOR": "261160605000001", "CD_MUN": "2611606", "NM_BAIRRO": "Água Fria", "AREA_KM2": "0,5", "v0001": "1000"},
        {"CD_SETOR": "261160605000002", "CD_MUN": "2611606", "NM_BAIRRO": "agua fria", "AREA_KM2": "0.5", "v0001": "500"},
        {"CD_SETOR": "261160605000003", "CD_MUN": "2611606", "NM_BAIRRO": "Pau-Ferro", "AREA_KM2": "2.0", "v0001": "400"},
        {"CD_SETOR": "261160605000004", "CD_MUN": "2611606", "NM_BAIRRO": "BOA VIAGEM", "AREA_KM2": "4.0", "v0001": "4000"},
    ])

    res = build_censo_2022.agregar_setores(df_setores, lookup)

    assert res["ano_referencia"] == 2022
    assert res["cd_mun"] == "2611606"
    assert res["agregacao"] == "setor_censitario -> bairro -> ds"
    assert res["total_municipal"] == 5900
    assert res["total_setores"] == 4
    assert res["area_total_km2"] == pytest.approx(7.0)
    assert res["densidade_municipal_hab_km2"] == pytest.approx(round(5900 / 7.0, 2))

    assert res["bairros"]["AGUA FRIA"]["populacao"] == 1500
    assert res["bairros"]["AGUA FRIA"]["area_km2"] == pytest.approx(1.0)
    assert res["bairros"]["AGUA FRIA"]["densidade_hab_km2"] == pytest.approx(1500.0)
    assert res["bairros"]["AGUA FRIA"]["setores"] == 2
    assert res["bairros"]["PAU FERRO"]["populacao"] == 400
    assert res["bairros"]["BOA VIAGEM"]["populacao"] == 4000

    assert res["distritos"]["2"]["populacao"] == 1500
    assert res["distritos"]["2"]["bairros"] == 1
    assert res["distritos"]["3"]["populacao"] == 400
    assert res["distritos"]["6"]["populacao"] == 4000

    assert sum(b["populacao"] for b in res["bairros"].values()) == res["total_municipal"]
    assert sum(d["populacao"] for d in res["distritos"].values()) == res["total_municipal"]
    assert sum(b["setores"] for b in res["bairros"].values()) == res["total_setores"]
    assert sum(d["setores"] for d in res["distritos"].values()) == res["total_setores"]


def test_ler_setores_recife_em_chunks_filtra_municipio_e_detecta_delimitador(tmp_path):
    csv_file = tmp_path / "setores.csv"
    linhas = [
        "\ufeffCD_SETOR;CD_MUN;NM_BAIRRO;AREA_KM2;v0001",
        "260960005000001;2609600;Bairro Novo;1,2;900",
        "261160605000001;2611606;Água Fria;0,5;1000",
        "260790105000001;2607901;Piedade;2,1;1200",
        "261160605000002;2611606;Boa Viagem;4,0;4000",
    ]
    csv_file.write_text("\n".join(linhas), encoding="utf-8")

    df = build_censo_2022.ler_setores_recife(csv_file, chunksize=2)
    assert len(df) == 2
    assert set(df["CD_MUN"]) == {"2611606"}
    assert set(df["NM_BAIRRO"]) == {"Água Fria", "Boa Viagem"}


def test_agregar_setores_falha_em_setor_sem_bairro_desconhecido_ou_cobertura_incompleta():
    lookup = _lookup_sintetico()

    sem_bairro_com_pop = pd.DataFrame([
        {"CD_SETOR": "S1", "CD_MUN": "2611606", "CD_SIT": "9", "NM_BAIRRO": "", "AREA_KM2": "1.0", "v0001": "100"},
    ])
    with pytest.raises(ValueError, match="sem NM_BAIRRO"):
        build_censo_2022.agregar_setores(sem_bairro_com_pop, lookup)

    sem_bairro_nao_massa = pd.DataFrame([
        {"CD_SETOR": "S1", "CD_MUN": "2611606", "CD_SIT": "1", "NM_BAIRRO": "", "AREA_KM2": "1.0", "v0001": "0"},
    ])
    with pytest.raises(ValueError, match="sem NM_BAIRRO"):
        build_censo_2022.agregar_setores(sem_bairro_nao_massa, lookup)

    desconhecido = pd.DataFrame([
        {"CD_SETOR": "S1", "CD_MUN": "2611606", "NM_BAIRRO": "Bairro Fantasma", "AREA_KM2": "1.0", "v0001": "100"},
    ])
    with pytest.raises(ValueError, match="não mapeado"):
        build_censo_2022.agregar_setores(desconhecido, lookup)

    incompleto = pd.DataFrame([
        {"CD_SETOR": "S1", "CD_MUN": "2611606", "NM_BAIRRO": "Água Fria", "AREA_KM2": "1.0", "v0001": "100"},
    ])
    with pytest.raises(ValueError, match="sem setor censitário"):
        build_censo_2022.agregar_setores(incompleto, lookup)


def test_setor_massa_dagua_sem_bairro_com_pop_zero_e_excluido_e_registrado():
    lookup = _lookup_sintetico() + [
        {"id": "b4", "nome": "SITIO DOS PINTOS", "ds": "3", "rpa": "RPA 2"},
    ]
    df_setores = pd.DataFrame([
        {"CD_SETOR": "261160605180149", "CD_MUN": "2611606", "CD_SIT": "9", "SITUACAO": "", "NM_BAIRRO": "", "AREA_KM2": "4.027155", "v0001": "0"},
        {"CD_SETOR": "S2", "CD_MUN": "2611606", "CD_SIT": "1", "SITUACAO": "Urbana", "NM_BAIRRO": "Água Fria", "AREA_KM2": "1.0", "v0001": "1500"},
        {"CD_SETOR": "S3", "CD_MUN": "2611606", "CD_SIT": "1", "SITUACAO": "Urbana", "NM_BAIRRO": "Pau-Ferro", "AREA_KM2": "2.0", "v0001": "400"},
        {"CD_SETOR": "S4", "CD_MUN": "2611606", "CD_SIT": "1", "SITUACAO": "Urbana", "NM_BAIRRO": "Boa Viagem", "AREA_KM2": "4.0", "v0001": "4000"},
        {"CD_SETOR": "S5", "CD_MUN": "2611606", "CD_SIT": "1", "SITUACAO": "Urbana", "NM_BAIRRO": "Sítio dos Pintos - São Brás", "AREA_KM2": "3.0", "v0001": "800"},
    ])

    res = build_censo_2022.agregar_setores(df_setores, lookup)

    assert res["total_municipal"] == 6700
    assert res["total_setores"] == 5
    assert res["cobertura"]["setores"] == 4
    assert res["cobertura"]["setores_excluidos"] == 1
    assert res["bairros"]["SITIO DOS PINTOS"]["populacao"] == 800
    assert len(res["setores_excluidos"]) == 1
    assert res["setores_excluidos"][0]["cd_setor"] == "261160605180149"
    assert res["setores_excluidos"][0]["cd_sit"] == "9"
    assert res["setores_excluidos"][0]["populacao"] == 0
    assert sum(b["populacao"] for b in res["bairros"].values()) == res["total_municipal"]
    assert sum(d["populacao"] for d in res["distritos"].values()) == res["total_municipal"]
    assert res["area_bairros_km2"] + res["area_setores_excluidos_km2"] == pytest.approx(res["area_total_km2"], abs=1e-4)


def test_censo_ausente_nao_quebra_e_avisa_uma_vez(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(socioterritorial, "CENSO_FILE", tmp_path / "nao_existe.json")
    assert socioterritorial.censo_disponivel() is False
    assert socioterritorial.censo_referencia() == {}
    assert socioterritorial.populacao_por_bairro("Boa Vista") is None
    assert socioterritorial.populacao_por_ds("1") is None

    with caplog.at_level("WARNING"):
        socioterritorial.populacao_por_bairro("Boa Vista")
        socioterritorial.populacao_por_ds("2")
    avisos = [r for r in caplog.records if "Censo 2022 indisponíveis" in r.message]
    assert len(avisos) == 1


def test_censo_normalizacao_ds_e_recarga_de_cache(tmp_path, monkeypatch):
    arquivo = tmp_path / "censo_2022.json"
    conteudo = {
        "ano_referencia": 2022,
        "fonte": "IBGE Censo 2022",
        "url": "https://example.test/censo",
        "indicador": "População e densidade",
        "agregacao": "setor_censitario -> bairro -> ds",
        "total_municipal": 1000,
        "area_total_km2": 0.5,
        "densidade_municipal_hab_km2": 2000.0,
        "cobertura": {"setores": 1, "bairros": 1, "distritos": 1, "populacao_municipal": 1000},
        "bairros": {
            "AGUA FRIA": {
                "populacao": 1000,
                "area_km2": 0.5,
                "densidade_hab_km2": 2000.0,
                "setores": 1,
                "ds": "2",
                "rpa": "RPA 1",
            }
        },
        "distritos": {
            "2": {
                "populacao": 1000,
                "area_km2": 0.5,
                "densidade_hab_km2": 2000.0,
                "setores": 1,
                "bairros": 1,
                "rpa": "RPA 1",
            }
        },
    }
    arquivo.write_text(json.dumps(conteudo), encoding="utf-8")
    monkeypatch.setattr(socioterritorial, "CENSO_FILE", arquivo)

    assert socioterritorial.censo_disponivel() is True
    assert socioterritorial.censo_referencia()["ano"] == 2022
    assert socioterritorial.populacao_por_bairro("Água Fria")["populacao"] == 1000
    assert socioterritorial.populacao_por_bairro("água fria")["densidade_hab_km2"] == 2000.0
    assert socioterritorial.populacao_por_ds("2")["populacao"] == 1000
    assert socioterritorial.populacao_por_ds(2)["populacao"] == 1000

    conteudo["bairros"]["AGUA FRIA"]["populacao"] = 1234
    conteudo["distritos"]["2"]["populacao"] = 1234
    time.sleep(0.02)
    arquivo.write_text(json.dumps(conteudo), encoding="utf-8")

    assert socioterritorial.populacao_por_bairro("Água Fria")["populacao"] == 1234
    assert socioterritorial.populacao_por_ds("2")["populacao"] == 1234


def test_artefato_censo_2022_cobre_94_bairros_8_ds_e_soma_municipal():
    if not CENSO_FILE.exists():
        pytest.skip("censo_2022.json ainda não foi gerado em app/data/")

    dados = json.loads(CENSO_FILE.read_text(encoding="utf-8"))
    with open(config.BAIRROS_LOOKUP_FILE, encoding="utf-8") as f:
        nomes_lookup = {b["nome"] for b in json.load(f)}

    assert dados["ano_referencia"] == 2022
    assert set(dados["bairros"]) == nomes_lookup
    assert set(dados["distritos"]) == {str(i) for i in range(1, 9)}

    total_bairros = sum(b["populacao"] for b in dados["bairros"].values())
    total_ds = sum(d["populacao"] for d in dados["distritos"].values())
    assert total_bairros == dados["total_municipal"]
    assert total_ds == dados["total_municipal"]
    assert dados["area_bairros_km2"] + dados["area_setores_excluidos_km2"] == pytest.approx(
        dados["area_total_km2"], abs=1e-3
    )
    assert all(item["populacao"] == 0 for item in dados.get("setores_excluidos", []))

    for nome, item in dados["bairros"].items():
        assert item["populacao"] > 0, nome
        assert item["area_km2"] > 0, nome
        assert item["densidade_hab_km2"] > 0, nome
        assert item["setores"] >= 1, nome

    for ds, item in dados["distritos"].items():
        assert item["populacao"] > 0, ds
        assert item["area_km2"] > 0, ds
        assert item["densidade_hab_km2"] > 0, ds
        assert item["setores"] >= 1, ds
        assert item["bairros"] >= 1, ds
