"""Seleciona passagens Landsat nas janelas seca e chuvosa do Recife."""

from collections import defaultdict

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


BUSCA = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
JANELAS = {"chuvosa": ("04-01", "07-31"), "seca": ("09-01", "12-31")}


def consultar(url, params=None):
    tentativas = Retry(total=4, backoff_factor=2, status_forcelist=[429, 502, 503, 504])
    with requests.Session() as sessao:
        sessao.mount("https://", HTTPAdapter(max_retries=tentativas))
        resposta = sessao.get(url, params=params, timeout=60)
        resposta.raise_for_status()
        return resposta.json()


def passagens(bbox, ano=2023):
    """Agrupa cenas do mesmo dia para não contar duas vezes uma sobreposição."""
    grupos = defaultdict(list)
    vistos = set()
    for estacao, (inicio, fim) in JANELAS.items():
        url = BUSCA
        params = {
            "collections": "landsat-c2-l2",
            "bbox": ",".join(map(str, bbox)),
            "datetime": f"{ano}-{inicio}T00:00:00Z/{ano}-{fim}T23:59:59Z",
            "limit": 100,
        }
        while url:
            pagina = consultar(url, params)
            for cena in pagina["features"]:
                p = cena["properties"]
                if (p["platform"] in {"landsat-8", "landsat-9"}
                        and p["landsat:collection_category"] == "T1"
                        and "lwir11" in cena["assets"] and cena["id"] not in vistos):
                    grupos[estacao, p["datetime"][:10]].append(cena)
                    vistos.add(cena["id"])
            url = next((link["href"] for link in pagina["links"] if link["rel"] == "next"), None)
            params = None
    return grupos


def token_landsat():
    """Uma autorização de leitura cobre todos os rasters do contêiner."""
    return consultar("https://planetarycomputer.microsoft.com/api/sas/v1/token/landsateuwest/landsat-c2")["token"]
