"""Referências socioterritoriais por bairro e Distrito Sanitário.

O IDH vem do Atlas do Desenvolvimento Humano no Brasil (PNUD/Ipea/FJP), que
publica o IDHM no nível de Unidade de Desenvolvimento Humano (UDH). O arquivo
`idh_atlas_2010.json` traz a agregação para os 94 bairros do Recife, gerada por
`scripts/build_idh_atlas.py`. O dado é do Censo 2010 e serve como contexto
socioeconômico — não é variável do modelo de previsão.

População residente e densidade demográfica (hab/km²) vêm do Censo Demográfico
2022 (IBGE, agregados por setor censitário), consolidados em `censo_2022.json`
por `scripts/build_censo_2022.py`.
"""
import json
import logging
from pathlib import Path
import unicodedata

from app import config

log = logging.getLogger(__name__)

IDH_FILE = config.DATA_DIR / "idh_atlas_2010.json"
CENSO_FILE = config.DATA_DIR / "censo_2022.json"

_cache = {"assinatura": None, "dados": None}
_avisou_ausencia = False

_cache_censo = {"assinatura": None, "dados": None}
_avisou_ausencia_censo = False


def _norm(valor) -> str:
    """Remove acentos e normaliza para maiúsculas (mesmo padrão do lookup)."""
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).upper().strip()


def _carregar_arquivo(caminho: Path, cache: dict, ja_avisou: bool,
                      aviso_msg: str) -> tuple[dict, bool]:
    if not caminho.exists():
        if not ja_avisou:
            log.warning(aviso_msg, caminho)
            ja_avisou = True
        return {}, ja_avisou
    assinatura = caminho.stat().st_mtime_ns
    if cache["dados"] is None or cache["assinatura"] != assinatura:
        with open(caminho, encoding="utf-8") as f:
            cache["dados"] = json.load(f)
        cache["assinatura"] = assinatura
    return cache["dados"], ja_avisou


def _carregar() -> dict:
    global _avisou_ausencia
    dados, _avisou_ausencia = _carregar_arquivo(
        IDH_FILE,
        _cache,
        _avisou_ausencia,
        "%s não encontrado — idh virá null em todas as respostas. "
        "Gere com: python -m scripts.build_idh_atlas",
    )
    return dados


def _carregar_censo() -> dict:
    global _avisou_ausencia_censo
    dados, _avisou_ausencia_censo = _carregar_arquivo(
        CENSO_FILE,
        _cache_censo,
        _avisou_ausencia_censo,
        "%s não encontrado — população e densidade do Censo 2022 indisponíveis. "
        "Gere com: python -m scripts.build_censo_2022",
    )
    return dados


def _buscar_bairro(bairros: dict, nome: str):
    if not bairros:
        return None
    chave = _norm(nome)
    if chave in bairros:
        return bairros[chave]
    for nome_bairro, valores in bairros.items():
        if _norm(nome_bairro) == chave:
            return valores
    return None


def disponivel() -> bool:
    """Para o /health: o arquivo de IDH existe e tem bairros carregados."""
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
    """Retorna {'idh': float, 'udhs': int} para o bairro, ou None."""
    return _buscar_bairro(_carregar().get("bairros", {}), nome)


def censo_disponivel() -> bool:
    """Para o /health e cobertura: Censo 2022 existe com bairros e distritos."""
    dados = _carregar_censo()
    return bool(dados.get("bairros") and dados.get("distritos"))


def censo_referencia() -> dict:
    """Metadados da fonte do Censo 2022 para cabeçalhos e auditoria."""
    dados = _carregar_censo()
    if not dados:
        return {}
    return {
        "ano": dados.get("ano_referencia"),
        "fonte": dados.get("fonte"),
        "url": dados.get("url"),
        "indicador": dados.get("indicador"),
        "agregacao": dados.get("agregacao"),
        "total_municipal": dados.get("total_municipal"),
        "area_total_km2": dados.get("area_total_km2"),
        "densidade_municipal_hab_km2": dados.get("densidade_municipal_hab_km2"),
        "cobertura": dados.get("cobertura"),
    }


def populacao_por_bairro(nome: str) -> dict | None:
    """Retorna população, área e densidade do bairro no Censo 2022, ou None."""
    return _buscar_bairro(_carregar_censo().get("bairros", {}), nome)


def populacao_por_ds(ds: str) -> dict | None:
    """Retorna população, área e densidade do Distrito Sanitário no Censo 2022, ou None."""
    distritos = _carregar_censo().get("distritos", {})
    if not distritos or ds is None:
        return None
    chave = str(ds).strip()
    if chave.upper().startswith("DS"):
        chave = chave[2:].strip()
    return distritos.get(chave)
