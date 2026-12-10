"""Baixa os dados estáticos de app/data/ de um bucket R2 público no boot.

Build fica sem esses arquivos (ver .dockerignore); em runtime, cada um é
baixado uma vez pra DATA_DIR e reusado enquanto existir no disco do container.
"""
import requests

from app import config

DATA_BASE_URL = config.DATA_BASE_URL

# Nomes exatamente como estão no bucket (mesmo nome usado localmente).
MANIFEST = [
    "bairros_combined.geojson",
    "bairros_esig.geojson",
    "bairros_lookup.json",
    "bairros_zeis_merged.geojson",
    "censo_2022_bairro.json",
    "chuva_ds_se_2016_2025.csv",
    "chuva_estacao_se_2016_2025.csv",
    "chuva_estacoes_data_card.md",
    "chuva_estacoes_report.json",
    "dengue_metadados_da_tabela_de_bairros.json",
    "dengue_metadados_da_tabela_de_distrito.json",
    "dengue_metadados_da_tabela_dos_agravos.json",
    "dengue__metadados_da_tabela_municípios.json",
    "dengue_metadados_da_tabela_uf.json",
    "dengue_metadados_dos_caso_confirmados_de_zika.json",
    "dengue_metadados_dos_casos_confirmados_de_chikungunya.json",
    "dengue_metadados_dos_casos_confirmados_de_dengue_2013-2015.json",
    "dengue_metadados_dos_casos_confirmados_de_dengue_a_partir_de_2016.json",
    "dengue_tabela_de_bairros.csv",
    "dengue_tabela_distrito.csv",
    "dengue_tabela_dos_agravos.csv",
    "distritos_sanitarios_8d43533d.geojson",
    "distritos_sanitarios_d8d649d6.csv",
    "estacoes_chuva_recife.csv",
    "idh_atlas_2010.json",
    "sinan_bairro_se_2016_2025.csv",
    "sinan_bairro_se_data_card.md",
    "sinan_bairro_se_report.json",
    "temperatura_se_2016_2025.csv",
    "temperatura_se_data_card.md",
    "temperatura_se_report.json",
    "zeis_esig.geojson",
    "zoneamento_01e27248.geojson",
    "zoneamento_0dc7d3d1.geojson",
    "zoneamento_55b707d1.geojson",
    "zoneamento_73d88bec.geojson",
    "zoneamento_a56c8d9f.geojson",
    "zoneamento_aec1df5d.geojson",
    "zoneamento_cffaefb3.geojson",
    "zoneamento_d9bf87e4.geojson",
    "zoneamento_f3076b94.geojson",
]


def ensure_data_file(filename: str):
    """Garante que DATA_DIR/filename existe localmente, baixando se preciso."""
    path = config.DATA_DIR / filename
    if path.exists():
        return path
    if not DATA_BASE_URL:
        raise RuntimeError(
            f"{filename} ausente e DATA_BASE_URL não configurada para baixar.")
    path.parent.mkdir(parents=True, exist_ok=True)
    response = requests.get(f"{DATA_BASE_URL}/{filename}", timeout=30)
    response.raise_for_status()
    path.write_bytes(response.content)
    return path


def ensure_all_data_files():
    """Baixa todo o manifesto. Chamado uma vez no startup da API."""
    faltando = [f for f in MANIFEST if not (config.DATA_DIR / f).exists()]
    if not faltando:
        return
    if not DATA_BASE_URL:
        print(f"   ⚠️  {len(faltando)} arquivo(s) de dados ausentes e DATA_BASE_URL "
              "não definida — pulando download.")
        return
    print(f"   ⬇️  Baixando {len(faltando)} arquivo(s) de dados estáticos do R2...")
    for filename in faltando:
        try:
            ensure_data_file(filename)
        except Exception as exc:
            print(f"   ⚠️  Falha ao baixar {filename}: {exc}")
