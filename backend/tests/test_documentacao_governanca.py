"""Testes da documentação de governança — US35.

Verifica que os data cards e o model card existem e contêm as seções e
limitações obrigatórias. Roda no CI sem dependências pesadas (só lê markdown).
"""
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND / "app" / "data"
GOVERNANCA = Path(__file__).resolve().parents[2] / "docs" / "governanca"

CARDS = [
    GOVERNANCA / "censo_2022.md",
    GOVERNANCA / "ovitrampas.md",
    GOVERNANCA / "idh_atlas_data_card.md",
    GOVERNANCA / "bairros_lookup_data_card.md",
    DATA_DIR / "sinan_bairro_se_data_card.md",
    DATA_DIR / "chuva_estacoes_data_card.md",
    DATA_DIR / "temperatura_se_data_card.md",
]

LIMITACOES_OBRIGATORIAS = [
    "ecológica", "subnotificação", "IDH 2010", "chuva interpolada",
]


@pytest.mark.parametrize("caminho", CARDS)
def test_data_card_existe_e_tem_resumo(caminho):
    assert caminho.exists(), f"{caminho.name} não existe"
    texto = caminho.read_text(encoding="utf-8").lower()
    assert "resumo" in texto
    assert "limita" in texto


def test_indice_aponta_para_todos_os_cards():
    indice = GOVERNANCA / "data-cards.md"
    assert indice.exists()
    texto = indice.read_text(encoding="utf-8")
    for card in ["sinan", "chuva", "temperatura", "censo_2022", "idh", "bairros_lookup", "ovitrampas"]:
        assert card in texto


def test_model_card_tem_run_id_e_nao_e_servida():
    card = GOVERNANCA / "model-card.md"
    assert card.exists()
    texto = card.read_text(encoding="utf-8")

    assert "dbff822149fb451285d3cba916755eb5" in texto  # run_id
    assert "não é servida" in texto
    assert "não é servida" in texto


def test_model_card_tem_limitacoes_obrigatorias():
    card = GOVERNANCA / "model-card.md"
    texto = card.read_text(encoding="utf-8").lower()

    for limitacao in LIMITACOES_OBRIGATORIAS:
        assert limitacao.lower() in texto, f"limitação ausente: {limitacao}"


def test_model_card_tem_secoes_obrigatorias():
    card = GOVERNANCA / "model-card.md"
    texto = card.read_text(encoding="utf-8")

    for secao in ["Uso pretendido", "Limitações", "Não uso", "Versão e reprodução"]:
        assert secao in texto, f"seção ausente: {secao}"
