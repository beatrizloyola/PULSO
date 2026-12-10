import json
import time

import pytest

from app import config
from app.services import censo
from app.shared.territorio import todos_territorios

CENSO_FILE = config.DATA_DIR / "censo_2022_bairro.json"


@pytest.fixture(autouse=True)
def _limpar_cache_censo():
    """Isola o cache em memória de censo entre testes."""
    censo._cache["dados"] = None
    censo._cache["assinatura"] = None
    censo._avisou_ausencia = False
    yield
    censo._cache["dados"] = None
    censo._cache["assinatura"] = None


def _dados():
    with open(CENSO_FILE, encoding="utf-8") as f:
        return json.load(f)


def test_todos_os_94_bairros_canonicos_tem_populacao_do_censo_2022():
    dados = _dados()
    territorios = {t.bairro_normalizado: t for t in todos_territorios()}

    assert dados["ano_referencia"] == 2022
    assert "IBGE" in dados["fonte"]
    assert set(dados["bairros"]) == set(territorios)
    assert dados["cobertura"]["bairros"] == len(territorios)

    for chave, item in dados["bairros"].items():
        assert item["populacao"] > 0, chave
        assert item["area_km2"] > 0, chave
        assert item["densidade_hab_km2"] == pytest.approx(
            item["populacao"] / item["area_km2"], rel=1e-3
        ), chave
        assert item["ds"] == territorios[chave].ds, chave


def test_soma_da_populacao_dos_bairros_bate_com_o_total_municipal():
    dados = _dados()
    cobertura = dados["cobertura"]
    assert cobertura["populacao_soma_bairros"] == cobertura["populacao_municipio"]
    assert sum(b["populacao"] for b in dados["bairros"].values()) == cobertura["populacao_municipio"]


def test_distritos_sanitarios_agregam_os_bairros_que_contem():
    dados = _dados()
    assert set(dados["distritos"]) == {str(i) for i in range(1, 9)}

    for ds, agregado in dados["distritos"].items():
        bairros_do_ds = [b for b in dados["bairros"].values() if b["ds"] == ds]
        assert agregado["bairros"] == len(bairros_do_ds)
        assert agregado["populacao"] == sum(b["populacao"] for b in bairros_do_ds)
        assert agregado["area_km2"] == pytest.approx(
            sum(b["area_km2"] for b in bairros_do_ds), abs=0.01
        )

    assert sum(d["populacao"] for d in dados["distritos"].values()) == dados["cobertura"]["populacao_municipio"]


def test_servico_resolve_bairro_ignorando_acento_e_caixa():
    item = censo.por_bairro("Água Fria")
    assert item is not None
    assert item["populacao"] == _dados()["bairros"]["AGUA FRIA"]["populacao"]
    assert censo.por_bairro("bairro inexistente") is None


def test_servico_por_ds_expoe_agregado():
    item = censo.por_ds("1")
    assert item is not None
    assert item["populacao"] == _dados()["distritos"]["1"]["populacao"]
    assert censo.por_ds("99") is None


def test_referencia_expoe_metadados_da_fonte():
    referencia = censo.referencia()
    assert referencia["ano"] == 2022
    assert referencia["fonte"].startswith("IBGE")
    assert referencia["cobertura"]["bairros"] == 94


def test_api_bairros_expoe_populacao_e_densidade():
    from app.main import app

    client = app.test_client()
    resposta = client.get("/bairros")
    assert resposta.status_code == 200
    data = resposta.get_json()

    assert data["censo_2022_referencia"]["ano"] == 2022
    for bairro in data["bairros"]:
        assert bairro["populacao"] > 0, bairro["nome"]
        assert bairro["densidade_hab_km2"] > 0, bairro["nome"]


def test_health_expoe_disponibilidade_do_censo():
    from app.main import app

    client = app.test_client()
    data = client.get("/health").get_json()
    assert data["censo_2022_disponivel"] is True


def test_arquivo_ausente_nao_quebra_e_avisa_uma_vez(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(censo, "CENSO_FILE", tmp_path / "nao_existe.json")
    assert censo.por_bairro("Boa Vista") is None
    assert censo.por_ds("1") is None
    assert censo.referencia() == {}
    assert censo.disponivel() is False
    with caplog.at_level("WARNING"):
        censo.por_bairro("Boa Vista")
    avisos = [r for r in caplog.records if "população/densidade virão null" in r.message]
    assert len(avisos) == 1  # loga uma vez, não a cada chamada


def test_normalizacao_de_nomes_e_recarga_de_cache(tmp_path, monkeypatch):
    arquivo = tmp_path / "censo.json"
    conteudo = {
        "ano_referencia": 2022, "fonte": "IBGE — Censo Demográfico 2022",
        "bairros": {"AGUA FRIA": {"nome": "Água Fria", "ds": "5", "populacao": 100,
                                   "area_km2": 1.0, "densidade_hab_km2": 100.0}},
        "distritos": {"5": {"populacao": 100, "area_km2": 1.0, "bairros": 1, "densidade_hab_km2": 100.0}},
        "cobertura": {"bairros": 1, "distritos_sanitarios": 1,
                      "populacao_municipio": 100, "populacao_soma_bairros": 100},
    }
    arquivo.write_text(json.dumps(conteudo), encoding="utf-8")
    monkeypatch.setattr(censo, "CENSO_FILE", arquivo)

    assert censo.por_bairro("Água Fria")["populacao"] == 100
    assert censo.por_bairro("água fria")["populacao"] == 100
    assert censo.disponivel() is True

    conteudo["bairros"]["AGUA FRIA"]["populacao"] = 150
    time.sleep(0.01)  # garante mtime_ns diferente, mesmo em filesystems de baixa resolução
    arquivo.write_text(json.dumps(conteudo), encoding="utf-8")
    assert censo.por_bairro("Água Fria")["populacao"] == 150  # recarrega pelo mtime
