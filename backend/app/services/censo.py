"""População e densidade por bairro/DS — Censo 2022 (IBGE), US08.

O IBGE agrega os setores censitários por bairro (ver `scripts/build_censo_2022.py`
para a metodologia e a validação de que a soma bate com o total municipal). Este
módulo só serve os resultados já agregados em `censo_2022_bairro.json`.
"""
import json
import logging

from app import config

log = logging.getLogger(__name__)

CENSO_FILE = config.DATA_DIR / "censo_2022_bairro.json"

_cache = {"assinatura": None, "dados": None}
_avisou_ausencia = False


def _carregar() -> dict:
    global _avisou_ausencia
    if not CENSO_FILE.exists():
        if not _avisou_ausencia:
            log.warning("%s não encontrado — população/densidade virão null em todas as "
                        "respostas. Gere com: python -m scripts.build_censo_2022", CENSO_FILE)
            _avisou_ausencia = True
        return {}
    assinatura = CENSO_FILE.stat().st_mtime_ns
    if _cache["dados"] is None or _cache["assinatura"] != assinatura:
        with open(CENSO_FILE, encoding="utf-8") as f:
            _cache["dados"] = json.load(f)
        _cache["assinatura"] = assinatura
    return _cache["dados"]


def disponivel() -> bool:
    """Para o /health: o arquivo do Censo 2022 existe e tem bairros carregados."""
    return bool(_carregar().get("bairros"))


def referencia() -> dict:
    """Metadados da fonte para o cabeçalho das respostas da API."""
    dados = _carregar()
    if not dados:
        return {}
    return {
        "ano": dados.get("ano_referencia"),
        "fonte": dados.get("fonte"),
        "url": dados.get("url"),
        "indicador": dados.get("indicador"),
        "agregacao": dados.get("agregacao"),
        "cobertura": dados.get("cobertura"),
    }


def por_bairro(nome: str):
    """Retorna {'populacao', 'area_km2', 'densidade_hab_km2'} para o bairro, ou None."""
    bairros = _carregar().get("bairros", {})
    if not bairros:
        return None
    # As chaves já são o bairro_normalizado de app.shared.territorio; replica a
    # normalização aqui evitaria o import, mas duplicaria a função — aceitável
    # importar, já que territorio é shared kernel e censo é um serviço comum.
    from app.shared.territorio import normalizar_nome_bairro
    chave = normalizar_nome_bairro(nome)
    return bairros.get(chave)


def por_ds(ds: str):
    """Retorna {'populacao', 'area_km2', 'densidade_hab_km2', 'bairros'} para o DS, ou None."""
    distritos = _carregar().get("distritos", {})
    if not distritos:
        return None
    return distritos.get(str(ds))
