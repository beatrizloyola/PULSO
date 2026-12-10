#!/usr/bin/env python3
"""
Censo Demográfico 2022 (IBGE): população e área por bairro de Recife.

O IBGE publica "Agregados por Setores Censitários" já consolidados no nível
de bairro para municípios que têm bairro como divisão intramunicipal oficial
(é o caso de Recife) — ou seja, a agregação setor censitário -> bairro já é
feita pelo próprio IBGE, com os setores corretamente particionados entre
bairros (sem sobreposição e sem perda). Este script:

  1. baixa (ou reusa, em cache local) a tabela "básico" por bairro e a tabela
     "básico" por município, ambas do Censo 2022;
  2. filtra o município do Recife (código IBGE 2611606);
  3. agrega bairro -> DS usando o mapeamento canônico de
     `app/shared/territorio.py` (os 94 bairros do Recife);
  4. valida que a soma da população dos bairros bate com o total municipal,
     publicado independentemente na tabela de municípios (critério de
     aceite da US08).

Gera app/data/censo_2022_bairro.json. Uso (a partir de backend/):

    python -m scripts.build_censo_2022

Fonte: https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/Agregados_por_Setores_Censitarios/
"""
import argparse
import io
import json
import sys
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config
from app.shared.territorio import BairroDesconhecidoError, territorio_de, todos_territorios

IBGE_BASE = "https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/Agregados_por_Setores_Censitarios"
BAIRRO_ZIP_URL = f"{IBGE_BASE}/Agregados_por_Bairro_csv/Agregados_por_bairros_basico_BR_20260520.zip"
MUNICIPIO_ZIP_URL = f"{IBGE_BASE}/Agregados_por_Municipio_csv/Agregados_por_municipios_basico_BR_20260520.zip"
RECIFE_IBGE = "2611606"

CACHE_SUBDIR = config.CACHE_DIR / "censo_2022"
OUTPUT_FILE = config.DATA_DIR / "censo_2022_bairro.json"

# O nome oficial do IBGE para este bairro inclui o loteamento "São Brás", que
# não existe no cadastro canônico do PULSO (distritos_sanitarios_*.csv usa só
# "Sitio dos Pintos"). É o único dos 94 bairros com essa divergência de nome.
ALIAS_BAIRRO_IBGE = {
    "Sítio dos Pintos - São Brás": "Sitio dos Pintos",
}


def _baixar_zip(url: str, destino: Path) -> Path:
    if destino.exists():
        return destino
    print(f"  -> Baixando {url}")
    resp = requests.get(url, timeout=120)
    resp.raise_for_status()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(resp.content)
    return destino


def _ler_csv_do_zip(caminho_zip: Path) -> pd.DataFrame:
    with zipfile.ZipFile(caminho_zip) as zf:
        nome_csv = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(nome_csv) as f:
            return pd.read_csv(io.BytesIO(f.read()), sep=";", encoding="latin1", dtype=str)


def _parse_numero(valor: str) -> float:
    return float(str(valor).replace(".", "").replace(",", "."))


def carregar_bairros_recife(caminho_zip: Path) -> pd.DataFrame:
    df = _ler_csv_do_zip(caminho_zip)
    df = df[df["CD_MUN"] == RECIFE_IBGE].copy()
    df["populacao"] = df["v0001"].apply(_parse_numero).astype(int)
    df["area_km2"] = df["AREA_KM2"].apply(_parse_numero)
    df["nome_ibge"] = df["NM_BAIRRO"].str.strip()
    return df[["nome_ibge", "populacao", "area_km2"]]


def carregar_total_municipio(caminho_zip: Path) -> int:
    df = _ler_csv_do_zip(caminho_zip)
    linha = df[df["CD_MUN"] == RECIFE_IBGE]
    if len(linha) != 1:
        raise RuntimeError(f"esperava 1 linha para o município {RECIFE_IBGE}, achei {len(linha)}")
    return int(_parse_numero(linha.iloc[0]["v0001"]))


def agregar(df_bairros: pd.DataFrame) -> tuple[dict, dict]:
    """Resolve cada bairro do IBGE para o território canônico e agrega por DS."""
    territorios_total = len(todos_territorios())

    bairros: dict = {}
    distritos: dict = {str(i): {"populacao": 0, "area_km2": 0.0, "bairros": 0} for i in range(1, 9)}

    for _, row in df_bairros.iterrows():
        nome_ibge = row["nome_ibge"]
        nome_busca = ALIAS_BAIRRO_IBGE.get(nome_ibge, nome_ibge)
        try:
            territorio = territorio_de(nome_busca)
        except BairroDesconhecidoError as exc:
            raise BairroDesconhecidoError(
                f"bairro do Censo 2022 sem DS mapeado: {nome_ibge!r} -- {exc}"
            ) from exc

        chave = territorio.bairro_normalizado
        if chave in bairros:
            raise RuntimeError(f"bairro duplicado após normalização: {nome_ibge!r} == {chave!r}")

        populacao = int(row["populacao"])
        area_km2 = float(row["area_km2"])
        bairros[chave] = {
            "nome": territorio.bairro,
            "ds": territorio.ds,
            "populacao": populacao,
            "area_km2": round(area_km2, 4),
            "densidade_hab_km2": round(populacao / area_km2, 1) if area_km2 > 0 else None,
        }

        ds = distritos[territorio.ds]
        ds["populacao"] += populacao
        ds["area_km2"] += area_km2
        ds["bairros"] += 1

    if len(bairros) != territorios_total:
        faltando = {t.bairro_normalizado for t in todos_territorios()} - set(bairros)
        raise RuntimeError(f"{len(faltando)} bairro(s) canônico(s) sem população do Censo: {sorted(faltando)}")

    for ds, dados in distritos.items():
        dados["area_km2"] = round(dados["area_km2"], 4)
        dados["densidade_hab_km2"] = (
            round(dados["populacao"] / dados["area_km2"], 1) if dados["area_km2"] > 0 else None
        )

    return bairros, distritos


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE)
    parser.add_argument("--cache-dir", type=Path, default=CACHE_SUBDIR)
    args = parser.parse_args()

    print("[build_censo_2022] Obtendo agregados do Censo 2022 (IBGE)...")
    zip_bairros = _baixar_zip(BAIRRO_ZIP_URL, args.cache_dir / "agregados_por_bairro_basico.zip")
    zip_municipio = _baixar_zip(MUNICIPIO_ZIP_URL, args.cache_dir / "agregados_por_municipio_basico.zip")

    df_bairros = carregar_bairros_recife(zip_bairros)
    print(f"  Bairros do Recife na tabela do IBGE: {len(df_bairros)}")

    populacao_municipio = carregar_total_municipio(zip_municipio)
    print(f"  População total do Recife (tabela de municípios): {populacao_municipio}")

    bairros, distritos = agregar(df_bairros)

    populacao_soma_bairros = sum(b["populacao"] for b in bairros.values())
    if populacao_soma_bairros != populacao_municipio:
        raise RuntimeError(
            f"soma da população dos bairros ({populacao_soma_bairros}) não bate com o "
            f"total municipal ({populacao_municipio}) -- critério de aceite da US08 falhou"
        )

    resultado = {
        "fonte": "IBGE — Censo Demográfico 2022, Agregados por Setores Censitários",
        "url": f"{IBGE_BASE}/Agregados_por_Bairro_csv/",
        "indicador": "v0001 — população residente; agregação oficial do IBGE por bairro "
                      "(o IBGE já soma os setores censitários dentro de cada bairro)",
        "ano_referencia": 2022,
        "agregacao": (
            "setor censitário -> bairro feita pelo IBGE (tabela 'Agregados por Bairro'); "
            "bairro -> DS feita aqui via app/shared/territorio.py (mapeamento canônico "
            "dos 94 bairros do Recife)."
        ),
        "cobertura": {
            "bairros": len(bairros),
            "distritos_sanitarios": len(distritos),
            "populacao_municipio": populacao_municipio,
            "populacao_soma_bairros": populacao_soma_bairros,
        },
        "bairros": bairros,
        "distritos": distritos,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"  Bairros cobertos: {len(bairros)}/94")
    print(f"  População: {min(b['populacao'] for b in bairros.values())} a "
          f"{max(b['populacao'] for b in bairros.values())} hab. por bairro")
    print(f"  Soma bate com o total municipal: {populacao_soma_bairros} == {populacao_municipio}")
    print(f"  Salvo em: {args.output}")


if __name__ == "__main__":
    main()
