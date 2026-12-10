import json
import pandas as pd
import pytest

from app.services import socioterritorial
from app.shared.territorio import normalizar_nome_bairro, todos_territorios

NIVEIS_VALIDOS = {"baixo", "moderado", "alto", "critico"}
IMPACTOS_VALIDOS = {"positivo", "neutro", "negativo"}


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


@pytest.fixture(scope="module")
def client():
    from app.main import app
    return app.test_client()


def test_derivar_fatores_ds_marca_piora_como_negativo():
    """Chuva/tendência/vulnerabilidade/histórico altos = risco piorando = negativo."""
    from app.main import _derivar_fatores_ds

    grupo = pd.DataFrame({
        "condicoes_climaticas": [90],  # chuva alta -> risco pior
        "vulnerabilidade_territorial": [10],  # vulnerabilidade baixa -> risco melhor
    })
    fatores = {f["fator"]: f["impacto"] for f in _derivar_fatores_ds(grupo)}
    assert fatores["chuva_semanal"] == "negativo"
    assert fatores["vulnerabilidade_territorial"] == "positivo"


def test_risco_distritos_contrato_padrao(client):
    resp = client.get("/risco/distritos")
    assert resp.status_code == 200, resp.get_data(as_text=True)
    data = resp.get_json()

    assert set(data.keys()) == {
        "semana_id",
        "semana_cod",
        "semana_alvo_cod",
        "horizonte",
        "modelo_status",
        "cobertura_dados",
        "distritos",
    }
    assert isinstance(data["semana_id"], str) and "-W" in data["semana_id"]
    assert isinstance(data["semana_cod"], int)
    assert isinstance(data["semana_alvo_cod"], int)
    assert data["horizonte"] == 1
    assert data["modelo_status"] == "mock_agregado"

    cobertura = data["cobertura_dados"]
    assert set(cobertura.keys()) == {
        "semanas_consolidadas",
        "desatualizados",
        "avisos",
        "coletado_em",
        "fontes_disponiveis",
        "fontes_ausentes",
    }
    # CSV versionado no ambiente de teste não é uma coleta recente (test_forecast.py).
    assert cobertura["desatualizados"] is True
    assert cobertura["semanas_consolidadas"] is False
    assert cobertura["coletado_em"] is None
    assert isinstance(cobertura["avisos"], list) and cobertura["avisos"]
    censo_ok = socioterritorial.censo_disponivel()
    if censo_ok:
        assert cobertura["fontes_disponiveis"] == ["SINAN", "APAC", "Open-Meteo", "Censo2022"]
        assert cobertura["fontes_ausentes"] == ["Ovitrampas", "Compesa"]
    else:
        assert cobertura["fontes_disponiveis"] == ["SINAN", "APAC", "Open-Meteo"]
        assert cobertura["fontes_ausentes"] == ["Censo2022", "Ovitrampas", "Compesa"]

    distritos = data["distritos"]
    assert len(distritos) == 8
    assert [d["ds"] for d in distritos] == [str(i) for i in range(1, 9)]

    for distrito in distritos:
        assert set(distrito.keys()) == {
            "ds",
            "rpa",
            "nivel_risco",
            "incidencia_prevista",
            "casos_previstos",
            "bairros_chave",
            "fatores",
        }
        assert distrito["rpa"].startswith("RPA ")
        assert set(distrito["nivel_risco"].keys()) == {"chave", "rotulo"}
        assert distrito["nivel_risco"]["chave"] in NIVEIS_VALIDOS
        assert distrito["nivel_risco"]["rotulo"]
        if censo_ok:
            assert isinstance(distrito["incidencia_prevista"], float)
            assert distrito["incidencia_prevista"] >= 0
        else:
            assert distrito["incidencia_prevista"] is None
        assert isinstance(distrito["casos_previstos"], (int, float))
        assert distrito["casos_previstos"] >= 0

        bairros = distrito["bairros_chave"]
        assert 1 <= len(bairros) <= 3
        for b in bairros:
            assert set(b.keys()) == {"bairro_id", "bairro_nome", "casos_previstos"}
            assert isinstance(b["bairro_id"], str) and b["bairro_id"]
            assert isinstance(b["bairro_nome"], str) and b["bairro_nome"]
            assert isinstance(b["casos_previstos"], (int, float))
        casos_bairros = [b["casos_previstos"] for b in bairros]
        assert casos_bairros == sorted(casos_bairros, reverse=True)

        fatores = distrito["fatores"]
        assert len(fatores) >= 1
        for f in fatores:
            assert set(f.keys()) == {"fator", "descricao", "impacto"}
            assert isinstance(f["fator"], str) and f["fator"]
            assert isinstance(f["descricao"], str) and f["descricao"]
            assert f["impacto"] in IMPACTOS_VALIDOS


def test_risco_distritos_soma_casos_bate_com_prioridade(client):
    resp_dist = client.get("/risco/distritos?semana_id=2025-W20&horizonte=2")
    assert resp_dist.status_code == 200
    data_dist = resp_dist.get_json()
    assert data_dist["semana_id"] == "2025-W20"
    assert data_dist["semana_cod"] == 202520
    assert data_dist["semana_alvo_cod"] == 202522
    assert data_dist["horizonte"] == 2

    resp_prio = client.post("/prioridade", json={"semana_id": "2025-W20", "horizonte": 2})
    assert resp_prio.status_code == 200
    bairros_prio = resp_prio.get_json()["todos"]

    ds_por_bairro = {t.bairro_normalizado: t.ds for t in todos_territorios()}
    esperado_por_ds = {str(i): 0.0 for i in range(1, 9)}
    for item in bairros_prio:
        ds = ds_por_bairro[normalizar_nome_bairro(item["bairro_nome"])]
        esperado_por_ds[ds] += item["metadados"]["casos_previstos"]

    for distrito in data_dist["distritos"]:
        assert distrito["casos_previstos"] == pytest.approx(
            round(esperado_por_ds[distrito["ds"]], 1), abs=0.11
        )


@pytest.mark.parametrize("horizonte", ["0", "5", "-1", "abc"])
def test_risco_distritos_horizonte_invalido_retorna_400(client, horizonte):
    resp = client.get(f"/risco/distritos?horizonte={horizonte}")
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_risco_distritos_semana_invalida_retorna_400(client):
    resp = client.get("/risco/distritos?semana_id=2026-W01")
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_risco_distritos_sem_censo_2022(client, tmp_path, monkeypatch):
    monkeypatch.setattr(socioterritorial, "CENSO_FILE", tmp_path / "ausente.json")

    health = client.get("/health").get_json()
    assert health["censo_2022_disponivel"] is False

    resp = client.get("/risco/distritos")
    assert resp.status_code == 200
    data = resp.get_json()

    assert data["cobertura_dados"]["fontes_disponiveis"] == ["SINAN", "APAC", "Open-Meteo"]
    assert data["cobertura_dados"]["fontes_ausentes"] == ["Censo2022", "Ovitrampas", "Compesa"]
    assert all(d["incidencia_prevista"] is None for d in data["distritos"])


def test_risco_distritos_com_censo_2022_calcula_incidencia(client, tmp_path, monkeypatch):
    censo_file = tmp_path / "censo_2022.json"
    censo_payload = {
        "ano_referencia": 2022,
        "fonte": "IBGE Censo 2022",
        "bairros": {"AFLITOS": {"populacao": 1000, "area_km2": 0.5, "densidade_hab_km2": 2000.0, "setores": 1, "ds": "3", "rpa": "RPA 2"}},
        "distritos": {
            str(i): {
                "populacao": i * 100_000,
                "area_km2": float(i * 10),
                "densidade_hab_km2": 10_000.0,
                "setores": 10,
                "bairros": 10,
                "rpa": "RPA 1",
            }
            for i in range(1, 9)
        },
    }
    censo_file.write_text(json.dumps(censo_payload), encoding="utf-8")
    monkeypatch.setattr(socioterritorial, "CENSO_FILE", censo_file)

    health = client.get("/health").get_json()
    assert health["censo_2022_disponivel"] is True

    resp = client.get("/risco/distritos")
    assert resp.status_code == 200
    data = resp.get_json()

    assert data["cobertura_dados"]["fontes_disponiveis"] == ["SINAN", "APAC", "Open-Meteo", "Censo2022"]
    assert data["cobertura_dados"]["fontes_ausentes"] == ["Ovitrampas", "Compesa"]
    for distrito in data["distritos"]:
        pop = censo_payload["distritos"][distrito["ds"]]["populacao"]
        esperado = round(distrito["casos_previstos"] / pop * 100_000, 2)
        assert distrito["incidencia_prevista"] == pytest.approx(esperado)
