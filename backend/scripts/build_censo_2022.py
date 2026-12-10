#!/usr/bin/env python3
"""
IBGE Censo Demográfico 2022: população residente e área por setor censitário
agregadas para os 94 bairros e 8 Distritos Sanitários (DS) do Recife.

Lê o CSV oficial nacional de setores censitários em chunks (streaming),
filtra o município do Recife (CD_MUN == "2611606"), mapeia cada setor para o
bairro canônico (config.BAIRROS_LOOKUP_FILE), agrega setor -> bairro -> DS
e valida que todas as somas conferem com o total municipal antes de gravar
app/data/censo_2022.json.

Uso (a partir de backend/):

    python -m scripts.build_censo_2022
    python -m scripts.build_censo_2022 --csv caminho/BR_setores_CD2022.csv

Fonte: IBGE — Agregados por Setores Censitários (Censo Demográfico 2022).
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
import re
import sys
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config
from app.shared.territorio import normalizar_nome_bairro

CENSO_URL = (
    "https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/"
    "Agregados_por_Setores_Censitarios/malha_com_atributos/setores/csv/"
    "BR_setores_CD2022.csv"
)
CD_MUN_RECIFE = "2611606"
CD_SIT_MASSA_DAGUA = "9"
MUNICIPIO_RECIFE = "Recife"
OUTPUT_FILE = config.DATA_DIR / "censo_2022.json"
CACHE_CSV_FILE = config.CACHE_DIR / "BR_setores_CD2022.csv"

_ALIASES_BAIRRO = {
    "POCO DA PANELA": "POCO",
    "BAIRRO DO RECIFE": "RECIFE",
    "SITIO DOS PINTOS SAO BRAS": "SITIO DOS PINTOS",
}


def _normalizar_bairro(nome: str) -> str:
    """Normaliza nome de bairro tratando hífens (ex.: 'Pau-Ferro') e aliases oficiais."""
    texto = str(nome or "").replace("-", " ")
    chave = normalizar_nome_bairro(texto)
    return _ALIASES_BAIRRO.get(chave, chave)


def _detectar_delimitador(caminho: Path) -> tuple[str, str]:
    """Detecta delimitador (';' ou ',') e encoding da primeira linha do CSV."""
    bruto = caminho.read_bytes()
    primeira_linha_bytes = bruto.splitlines()[0] if bruto else b""
    encoding = "utf-8-sig"
    try:
        linha = primeira_linha_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        encoding = "latin-1"
        linha = primeira_linha_bytes.decode("latin-1")
    delimitador = ";" if linha.count(";") > linha.count(",") else ","
    return delimitador, encoding


def _resolver_colunas(colunas: list[str]) -> dict[str, str]:
    """Mapeia nomes esperados (case-insensitive) para os nomes reais no CSV."""
    por_upper = {str(col).strip().upper(): str(col) for col in colunas}
    obrigatorias = ("CD_MUN", "NM_BAIRRO", "AREA_KM2", "V0001")
    faltando = [col for col in obrigatorias if col not in por_upper]
    if faltando:
        raise ValueError(
            f"CSV do Censo 2022 sem colunas obrigatórias: {faltando}. "
            f"Colunas disponíveis: {list(colunas)}"
        )
    mapeamento = {col: por_upper[col] for col in obrigatorias}
    for opcional in ("CD_SETOR", "CD_SIT", "SITUACAO"):
        if opcional in por_upper:
            mapeamento[opcional] = por_upper[opcional]
    return mapeamento


def _parse_int_populacao(valor: str, setor: str) -> int:
    """Converte v0001 para inteiro não-negativo; rejeita valores não numéricos."""
    texto = str(valor if valor is not None else "").strip()
    if texto in ("", "."):
        return 0
    normalizado = texto.replace(",", ".")
    try:
        numero = float(normalizado)
    except ValueError as exc:
        raise ValueError(
            f"População inválida (v0001={valor!r}) no setor {setor!r}"
        ) from exc
    if not math.isfinite(numero) or numero < 0 or not numero.is_integer():
        raise ValueError(
            f"População inválida (v0001={valor!r}) no setor {setor!r}"
        )
    return int(numero)


def _parse_area_km2(valor: str, setor: str) -> float:
    """Converte AREA_KM2 (ponto ou vírgula decimal) para float não-negativo."""
    texto = str(valor if valor is not None else "").strip().replace(",", ".")
    try:
        area = float(texto)
    except ValueError as exc:
        raise ValueError(
            f"Área inválida (AREA_KM2={valor!r}) no setor {setor!r}"
        ) from exc
    if not math.isfinite(area) or area < 0:
        raise ValueError(
            f"Área inválida (AREA_KM2={valor!r}) no setor {setor!r}"
        )
    return area


def baixar_csv(
    dest: Path = CACHE_CSV_FILE,
    url: str = CENSO_URL,
    force: bool = False,
) -> Path:
    """Baixa o CSV nacional do Censo 2022 em streaming para o cache local."""
    if dest.exists() and not force:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    with requests.get(url, stream=True, timeout=(15, 120)) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
    tmp.replace(dest)
    return dest


def ler_setores_recife(csv_path: Path, chunksize: int = 50_000) -> pd.DataFrame:
    """Lê o CSV de setores em streaming e retorna apenas os setores do Recife."""
    sep, encoding = _detectar_delimitador(csv_path)
    chunks_recife: list[pd.DataFrame] = []
    cols_map: dict[str, str] | None = None

    reader = pd.read_csv(
        csv_path,
        sep=sep,
        encoding=encoding,
        dtype=str,
        keep_default_na=False,
        chunksize=chunksize,
    )
    for chunk in reader:
        if cols_map is None:
            cols_map = _resolver_colunas(list(chunk.columns))
        col_mun = cols_map["CD_MUN"]
        cod_mun = (
            chunk[col_mun]
            .astype(str)
            .str.strip()
            .str.replace(r"\.0$", "", regex=True)
        )
        filtrado = chunk.loc[cod_mun == CD_MUN_RECIFE, list(cols_map.values())].copy()
        if not filtrado.empty:
            renomear = {origem: canon for canon, origem in cols_map.items()}
            filtrado = filtrado.rename(columns=renomear)
            filtrado["CD_MUN"] = CD_MUN_RECIFE
            chunks_recife.append(filtrado)

    if not chunks_recife:
        raise ValueError(
            f"Nenhum setor censitário de Recife (CD_MUN={CD_MUN_RECIFE}) "
            f"encontrado em {csv_path}"
        )
    return pd.concat(chunks_recife, ignore_index=True)


def agregar_setores(df_setores: pd.DataFrame, bairros_lookup: list[dict]) -> dict:
    """Agrega setores censitários -> bairro -> DS e valida totais municipais."""
    if df_setores.empty:
        raise ValueError("DataFrame de setores do Recife está vazio")

    cols_map = _resolver_colunas(list(df_setores.columns))
    col_bairro = cols_map["NM_BAIRRO"]
    col_area = cols_map["AREA_KM2"]
    col_pop = cols_map["V0001"]
    col_setor = cols_map.get("CD_SETOR")
    col_sit = cols_map.get("CD_SIT")
    col_situacao = cols_map.get("SITUACAO")

    indice_lookup: dict[str, dict] = {}
    for item in bairros_lookup:
        nome = str(item["nome"])
        chave = _normalizar_bairro(nome)
        indice_lookup[chave] = {
            "nome": nome,
            "ds": str(item["ds"]).strip(),
            "rpa": str(item["rpa"]).strip(),
        }

    sem_bairro_invalidos: list[str] = []
    sem_bairro_pop = 0
    sem_bairro_area = 0.0
    sem_bairro_sits: set[str] = set()
    setores_excluidos: list[dict] = []
    area_excluida_bruta = 0.0
    nao_mapeados: dict[str, dict] = defaultdict(lambda: {"setores": 0, "populacao": 0})

    acum_bairro: dict[str, dict] = {
        info["nome"]: {
            "populacao": 0,
            "area_bruta": 0.0,
            "setores": 0,
            "ds": info["ds"],
            "rpa": info["rpa"],
        }
        for info in indice_lookup.values()
    }

    total_setores = 0
    total_pop_setores = 0
    total_area_setores = 0.0

    for idx, linha in df_setores.iterrows():
        setor_id = str(linha[col_setor]).strip() if col_setor else f"linha_{idx}"
        pop = _parse_int_populacao(linha[col_pop], setor_id)
        area = _parse_area_km2(linha[col_area], setor_id)
        bairro_bruto = str(linha[col_bairro] if linha[col_bairro] is not None else "").strip()

        total_setores += 1
        total_pop_setores += pop
        total_area_setores += area

        if bairro_bruto in ("", "."):
            cd_sit = re.sub(r"\.0$", "", str(linha[col_sit]).strip()) if col_sit else ""
            situacao = str(linha[col_situacao]).strip() if col_situacao else ""
            if pop == 0 and cd_sit == CD_SIT_MASSA_DAGUA:
                setores_excluidos.append({
                    "cd_setor": setor_id,
                    "cd_sit": cd_sit,
                    "situacao": situacao or "Massa de água",
                    "motivo": "Massa d'água (CD_SIT=9) sem bairro e população zero",
                    "populacao": 0,
                    "area_km2": round(area, 6),
                })
                area_excluida_bruta += area
            else:
                sem_bairro_invalidos.append(setor_id)
                sem_bairro_pop += pop
                sem_bairro_area += area
                sem_bairro_sits.add(cd_sit)
            continue

        chave = _normalizar_bairro(bairro_bruto)
        if chave not in indice_lookup:
            nao_mapeados[bairro_bruto]["setores"] += 1
            nao_mapeados[bairro_bruto]["populacao"] += pop
            continue

        nome_canonico = indice_lookup[chave]["nome"]
        acum_bairro[nome_canonico]["populacao"] += pop
        acum_bairro[nome_canonico]["area_bruta"] += area
        acum_bairro[nome_canonico]["setores"] += 1

    if sem_bairro_invalidos:
        amostra = sem_bairro_invalidos[:5]
        raise ValueError(
            f"{len(sem_bairro_invalidos)} setor(es) de Recife sem NM_BAIRRO preenchido "
            f"(amostra={amostra}, cd_sit={sorted(sem_bairro_sits)}, "
            f"populacao={sem_bairro_pop}, area_km2={sem_bairro_area:.6f}). "
            f"Corrija o mapeamento antes de agregar."
        )

    if nao_mapeados:
        detalhes = ", ".join(
            f"{nome!r} (setores={v['setores']}, populacao={v['populacao']})"
            for nome, v in sorted(nao_mapeados.items())
        )
        raise ValueError(
            f"Setores de Recife com bairro não mapeado no lookup: {detalhes}"
        )

    bairros_sem_setor = [b for b, v in acum_bairro.items() if v["setores"] == 0]
    if bairros_sem_setor:
        raise ValueError(f"Bairros do lookup sem setor censitário: {bairros_sem_setor}")

    bairros_invalidos = [
        b for b, v in acum_bairro.items()
        if v["populacao"] <= 0 or v["area_bruta"] <= 0
    ]
    if bairros_invalidos:
        raise ValueError(
            f"Bairros com população ou área <= 0 após agregação: {bairros_invalidos}"
        )

    bairros_out: dict[str, dict] = {}
    acum_ds: dict[str, dict] = {}
    for nome in sorted(acum_bairro):
        item = acum_bairro[nome]
        area_bruta = item["area_bruta"]
        bairros_out[nome] = {
            "populacao": item["populacao"],
            "area_km2": round(area_bruta, 6),
            "densidade_hab_km2": round(item["populacao"] / area_bruta, 2),
            "setores": item["setores"],
            "ds": item["ds"],
            "rpa": item["rpa"],
        }

        ds = item["ds"]
        if ds not in acum_ds:
            acum_ds[ds] = {
                "populacao": 0,
                "area_bruta": 0.0,
                "setores": 0,
                "bairros": 0,
                "rpa": item["rpa"],
            }
        acum_ds[ds]["populacao"] += item["populacao"]
        acum_ds[ds]["area_bruta"] += area_bruta
        acum_ds[ds]["setores"] += item["setores"]
        acum_ds[ds]["bairros"] += 1

    distritos_out: dict[str, dict] = {}
    for ds in sorted(acum_ds, key=lambda chave: (int(chave) if chave.isdigit() else 999, chave)):
        item = acum_ds[ds]
        area_bruta_ds = item["area_bruta"]
        distritos_out[ds] = {
            "populacao": item["populacao"],
            "area_km2": round(area_bruta_ds, 6),
            "densidade_hab_km2": round(item["populacao"] / area_bruta_ds, 2),
            "setores": item["setores"],
            "bairros": item["bairros"],
            "rpa": item["rpa"],
        }

    total_municipal = total_pop_setores
    setores_agregados = total_setores - len(setores_excluidos)
    area_bairros_km2 = round(total_area_setores - area_excluida_bruta, 6)
    area_setores_excluidos_km2 = round(area_excluida_bruta, 6)
    area_total_km2 = round(total_area_setores, 6)
    densidade_municipal = round(total_municipal / total_area_setores, 2)

    soma_pop_bairros = sum(b["populacao"] for b in bairros_out.values())
    soma_pop_ds = sum(d["populacao"] for d in distritos_out.values())
    soma_setores_bairros = sum(b["setores"] for b in bairros_out.values())
    soma_setores_ds = sum(d["setores"] for d in distritos_out.values())
    soma_bairros_ds = sum(d["bairros"] for d in distritos_out.values())
    soma_area_bairros = sum(b["area_km2"] for b in bairros_out.values())
    soma_area_ds = sum(d["area_km2"] for d in distritos_out.values())

    if soma_pop_bairros != total_municipal or soma_pop_ds != total_municipal:
        raise ValueError(
            f"Invariante de população violada: setores={total_municipal}, "
            f"bairros={soma_pop_bairros}, distritos={soma_pop_ds}"
        )
    if soma_setores_bairros != setores_agregados or soma_setores_ds != setores_agregados:
        raise ValueError(
            f"Invariante de setores violada: agregados={setores_agregados}, "
            f"bairros={soma_setores_bairros}, distritos={soma_setores_ds}"
        )
    if setores_agregados + len(setores_excluidos) != total_setores:
        raise ValueError("Invariante de contagem total de setores violada")
    if soma_bairros_ds != len(bairros_out):
        raise ValueError(
            f"Invariante de bairros por DS violada: "
            f"bairros={len(bairros_out)}, soma_ds={soma_bairros_ds}"
        )
    if not math.isclose(soma_area_bairros + area_setores_excluidos_km2, area_total_km2, rel_tol=1e-6, abs_tol=1e-3):
        raise ValueError(
            f"Invariante de área (bairros + excluídos) violada: "
            f"{soma_area_bairros + area_setores_excluidos_km2} vs {area_total_km2}"
        )
    if not math.isclose(soma_area_ds + area_setores_excluidos_km2, area_total_km2, rel_tol=1e-6, abs_tol=1e-3):
        raise ValueError(
            f"Invariante de área (distritos + excluídos) violada: "
            f"{soma_area_ds + area_setores_excluidos_km2} vs {area_total_km2}"
        )

    return {
        "fonte": "IBGE — Agregados por Setores Censitários (Censo Demográfico 2022)",
        "url": CENSO_URL,
        "indicador": "População residente (v0001) e densidade demográfica (hab/km²)",
        "ano_referencia": 2022,
        "municipio": MUNICIPIO_RECIFE,
        "cd_mun": CD_MUN_RECIFE,
        "agregacao": "setor_censitario -> bairro -> ds",
        "total_municipal": total_municipal,
        "area_total_km2": area_total_km2,
        "area_bairros_km2": area_bairros_km2,
        "area_setores_excluidos_km2": area_setores_excluidos_km2,
        "densidade_municipal_hab_km2": densidade_municipal,
        "total_setores": total_setores,
        "setores_excluidos": setores_excluidos,
        "cobertura": {
            "setores": setores_agregados,
            "setores_total_csv": total_setores,
            "setores_excluidos": len(setores_excluidos),
            "bairros": len(bairros_out),
            "distritos": len(distritos_out),
            "populacao_municipal": total_municipal,
        },
        "bairros": bairros_out,
        "distritos": distritos_out,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help="Caminho local do BR_setores_CD2022.csv (opcional; se omitido, baixa do IBGE).",
    )
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE)
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Rebaixa o CSV do IBGE mesmo se já existir no cache.",
    )
    parser.add_argument("--chunksize", type=int, default=50_000)
    args = parser.parse_args()

    with open(config.BAIRROS_LOOKUP_FILE, encoding="utf-8") as f:
        bairros_lookup = json.load(f)

    if args.csv is not None:
        csv_path = args.csv
        if not csv_path.exists():
            raise FileNotFoundError(f"Arquivo CSV não encontrado: {csv_path}")
        print(f"[build_censo_2022] Lendo CSV local: {csv_path}")
    else:
        print(f"[build_censo_2022] Baixando/usando cache: {CACHE_CSV_FILE}")
        csv_path = baixar_csv(CACHE_CSV_FILE, CENSO_URL, force=args.force_download)

    df_setores = ler_setores_recife(csv_path, chunksize=args.chunksize)
    print(f"  Setores do Recife carregados: {len(df_setores)}")

    resultado = agregar_setores(df_setores, bairros_lookup)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"  Total municipal: {resultado['total_municipal']:,} hab")
    print(f"  Área total: {resultado['area_total_km2']:.3f} km²")
    print(f"  Densidade municipal: {resultado['densidade_municipal_hab_km2']:.2f} hab/km²")
    print(
        f"  Cobertura: {resultado['cobertura']['bairros']} bairros, "
        f"{resultado['cobertura']['distritos']} DS"
    )
    print(f"  Salvo em: {args.output}")


if __name__ == "__main__":
    main()
