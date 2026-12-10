"""Relatório de qualidade de dados por fonte, variável, DS e ano — US15.

Mostra faltantes e outliers de cada fonte usada pelo Squad de Inteligência, para
saber onde confiar nos dados antes de modelar. As fontes temporais (SINAN, chuva
e temperatura) são quebradas por Distrito Sanitário e ano; as fontes
transversais (IDH, população proxy e território) são quebradas por DS, com
``ano = 2010`` como referência (IDH/população são do Atlas 2010; a área usa a
geometria atual, rotulada com o mesmo ano de referência por uniformidade).

Regras centrais:

- **Chuva ausente não é zero.** ``chuva_mm`` NaN ou ``completa == False`` é
  falha de cobertura e conta como faltante.
- **Casos ausentes na fonte é zero** (sem notificação), não faltante. Por isso o
  SINAN nunca conta "semana sem linha" como faltante; reporta
  ``semanas_sem_notificacao`` separadamente.
- **População:** sempre ``analise_bairro.carregar_populacao_proxy()``, nunca o
  placeholder de 1 habitante.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import analise_bairro
import perfis

FONTES = ("sinan", "chuva", "temperatura", "idh", "populacao", "territorio")

ANO_REFERENCIA = 2010

COLUNAS_QUALIDADE = [
    "fonte", "variavel", "ds", "ano", "n", "n_esperado",
    "faltantes", "pct_faltantes", "semanas_sem_notificacao",
    "outliers", "pct_outliers", "minimo", "p25", "mediana", "p75",
    "maximo", "nota",
]


def _carregar_territorio() -> pd.DataFrame:
    """Área (km²) por bairro com DS, da geometria versionada."""
    areas = perfis.carregar_areas_km2()[["key", "area_km2"]]
    bairros = analise_bairro.carregar_bairros()[["key", "ds"]]
    df = bairros.merge(areas, on="key", how="left", validate="one_to_one")
    if df["area_km2"].isna().any():
        raise ValueError("território tem bairro sem área")
    return df[["ds", "area_km2"]]


def _carregar_populacao() -> pd.DataFrame:
    """População proxy 2010 por bairro com DS (US08 pendente)."""
    pop = analise_bairro.carregar_populacao_proxy()[["key", "populacao"]]
    bairros = analise_bairro.carregar_bairros()[["key", "ds"]]
    df = bairros.merge(pop, on="key", how="left", validate="one_to_one")
    if df["populacao"].isna().any():
        raise ValueError("população proxy tem bairro sem valor")
    return df[["ds", "populacao"]]


def carregar_fontes() -> dict[str, pd.DataFrame]:
    """Lê as fontes versionadas em um dicionário ``fonte -> DataFrame``."""
    return {
        "sinan": analise_bairro.carregar_casos_semanais(),
        "chuva": analise_bairro.carregar_chuva_ds(),
        "temperatura": analise_bairro.carregar_temperatura(),
        "idh": analise_bairro.carregar_idh()[["ds", "idh"]],
        "populacao": _carregar_populacao(),
        "territorio": _carregar_territorio(),
    }


def detectar_outliers_iqr(serie: pd.Series) -> pd.Series:
    """Marca outliers pelo critério Q1 − 1,5·IQR / Q3 + 1,5·IQR.

    Valores NaN não são marcados (ficam ``False``); o chamador decide como
    tratar faltantes.
    """
    valores = pd.to_numeric(serie, errors="coerce")
    q1 = valores.quantile(0.25)
    q3 = valores.quantile(0.75)
    iqr = q3 - q1
    limite_inf = q1 - 1.5 * iqr
    limite_sup = q3 + 1.5 * iqr
    return (valores < limite_inf) | (valores > limite_sup)


def _semanas_do_ano(semanas: list[int], ano: int) -> list[int]:
    return sorted(s for s in semanas if s // 100 == ano)


def _resumo(serie: pd.Series) -> dict:
    """Estatísticas descritivas de uma série não vazia de valores finitos."""
    valores = pd.to_numeric(serie, errors="coerce").dropna()
    if valores.empty:
        return {c: np.nan for c in ["minimo", "p25", "mediana", "p75", "maximo"]}
    return {
        "minimo": float(valores.min()),
        "p25": float(valores.quantile(0.25)),
        "mediana": float(valores.median()),
        "p75": float(valores.quantile(0.75)),
        "maximo": float(valores.max()),
    }


def _linha(
    fonte: str,
    variavel: str,
    ds: str,
    ano: int,
    n: int,
    n_esperado: int,
    faltantes: int,
    semanas_sem_notificacao: int,
    valores: pd.Series,
    nota: str = "",
) -> dict:
    outliers = detectar_outliers_iqr(valores)
    n_nao_faltante = max(len(valores.dropna()), 0)
    linha = {
        "fonte": fonte,
        "variavel": variavel,
        "ds": ds,
        "ano": int(ano),
        "n": int(n),
        "n_esperado": int(n_esperado),
        "faltantes": int(faltantes),
        "pct_faltantes": round(100.0 * faltantes / n_esperado, 2) if n_esperado else np.nan,
        "semanas_sem_notificacao": int(semanas_sem_notificacao),
        "outliers": int(outliers.sum()),
        "pct_outliers": round(100.0 * outliers.sum() / n_nao_faltante, 2) if n_nao_faltante else np.nan,
        "nota": nota,
    }
    linha.update(_resumo(valores))
    return linha


def _linhas_sinan(casos: pd.DataFrame, bairros: pd.DataFrame, semanas: list[int]) -> list[dict]:
    """SINAN: grade completa com zero; ausência é zero, não faltante."""
    completo = analise_bairro.completar_semanas(casos, semanas=semanas, bairros=bairros)
    n_bairros_por_ds = bairros.groupby("ds")["key"].nunique().to_dict()
    linhas = []
    for ano in sorted({s // 100 for s in semanas}):
        semanas_ano = _semanas_do_ano(semanas, ano)
        for ds, grupo in completo.groupby("ds"):
            parte = grupo[grupo["semana"].floordiv(100) == ano]
            n_esperado = int(n_bairros_por_ds[ds] * len(semanas_ano))
            casos_ds_semana = parte.groupby("semana")["casos"].sum()
            semanas_sem = int((casos_ds_semana == 0).sum())
            nota = "subnotificação/COVID" if ano == 2020 else ""
            linhas.append(_linha(
                "sinan", "casos", ds, ano,
                n=n_esperado, n_esperado=n_esperado, faltantes=0,
                semanas_sem_notificacao=semanas_sem,
                valores=parte["casos"], nota=nota,
            ))
    return linhas


def _linhas_chuva(chuva: pd.DataFrame, semanas: list[int]) -> list[dict]:
    linhas = []
    for ano in sorted({s // 100 for s in semanas}):
        semanas_ano = _semanas_do_ano(semanas, ano)
        for ds, grupo in chuva.groupby("ds"):
            parte = grupo[grupo["semana"].floordiv(100) == ano]
            faltante = parte["chuva_mm"].isna() | (~parte["completa"])
            n_esperado = len(semanas_ano)
            nota = "falha de cobertura" if faltante.any() else ""
            linhas.append(_linha(
                "chuva", "chuva_mm", ds, ano,
                n=int((~faltante).sum()), n_esperado=n_esperado,
                faltantes=int(faltante.sum()),
                semanas_sem_notificacao=0,
                valores=parte.loc[~faltante, "chuva_mm"], nota=nota,
            ))
    return linhas


def _linhas_temperatura(temperatura: pd.DataFrame, semanas: list[int]) -> list[dict]:
    linhas = []
    for ano in sorted({s // 100 for s in semanas}):
        semanas_ano = _semanas_do_ano(semanas, ano)
        parte = temperatura[temperatura["semana"].floordiv(100) == ano]
        faltante = parte["temp_media"].isna()
        n_esperado = len(semanas_ano)
        linhas.append(_linha(
            "temperatura", "temp_media", "municipio", ano,
            n=int((~faltante).sum()), n_esperado=n_esperado,
            faltantes=int(faltante.sum()),
            semanas_sem_notificacao=0,
            valores=parte.loc[~faltante, "temp_media"], nota="",
        ))
    return linhas


def _linhas_transversal(
    fonte: str, variavel: str, df: pd.DataFrame, bairros: pd.DataFrame
) -> list[dict]:
    """IDH, população e território: por DS, referência 2010, outlier por DS."""
    n_bairros_por_ds = bairros.groupby("ds")["key"].nunique().to_dict()
    linhas = []
    for ds, grupo in df.groupby("ds"):
        valores = grupo[variavel]
        faltante = valores.isna()
        n_esperado = int(n_bairros_por_ds[ds])
        linhas.append(_linha(
            fonte, variavel, ds, ANO_REFERENCIA,
            n=int((~faltante).sum()), n_esperado=n_esperado,
            faltantes=int(faltante.sum()),
            semanas_sem_notificacao=0,
            valores=valores.loc[~faltante], nota="",
        ))
    return linhas


def tabela_qualidade(fontes: dict[str, pd.DataFrame] | None = None) -> pd.DataFrame:
    """Uma linha por ``fonte × variável × DS × ano`` com faltantes e outliers."""
    if fontes is None:
        fontes = carregar_fontes()

    bairros = analise_bairro.carregar_bairros()
    casos = fontes["sinan"]
    chuva = fontes["chuva"]
    temperatura = fontes["temperatura"]

    semanas = sorted(
        set(casos["semana"].astype(int))
        | set(chuva["semana"].astype(int))
        | set(temperatura["semana"].astype(int))
    )

    linhas = (
        _linhas_sinan(casos, bairros, semanas)
        + _linhas_chuva(chuva, semanas)
        + _linhas_temperatura(temperatura, semanas)
        + _linhas_transversal("idh", "idh", fontes["idh"], bairros)
        + _linhas_transversal("populacao", "populacao", fontes["populacao"], bairros)
        + _linhas_transversal("territorio", "area_km2", fontes["territorio"], bairros)
    )

    tabela = pd.DataFrame(linhas)[COLUNAS_QUALIDADE]
    return tabela.sort_values(
        ["fonte", "ds", "ano"], key=lambda s: s.astype(str)
    ).reset_index(drop=True)


def resumo_por_fonte(tabela: pd.DataFrame) -> pd.DataFrame:
    """Agrega por fonte e ano para leitura rápida (totais de faltantes)."""
    faltando = [c for c in ["fonte", "ano", "n_esperado", "faltantes", "outliers"]
                if c not in tabela.columns]
    if faltando:
        raise ValueError(f"tabela sem colunas para resumo: {faltando}")

    resumo = tabela.groupby(["fonte", "ano"], as_index=False).agg(
        n=("n", "sum"),
        n_esperado=("n_esperado", "sum"),
        faltantes=("faltantes", "sum"),
        outliers=("outliers", "sum"),
    )
    resumo["pct_faltantes"] = (100.0 * resumo["faltantes"] / resumo["n_esperado"]).round(2)
    return resumo.sort_values(["fonte", "ano"]).reset_index(drop=True)


def montar_meta(*, tabela: pd.DataFrame, resumo: pd.DataFrame, saidas: list[str]) -> dict:
    """Metadados do relatório de qualidade (seção 6.2 do plano)."""
    casos = analise_bairro.carregar_casos_semanais()
    chuva = analise_bairro.carregar_chuva_ds()

    chuva_total = int(resumo.loc[resumo["fonte"] == "chuva", "n_esperado"].sum())
    chuva_faltantes = int(resumo.loc[resumo["fonte"] == "chuva", "faltantes"].sum())

    return {
        "gerado_em": None,  # preenchido pelo script com datetime.now(timezone.utc)
        "git_sha": None,  # preenchido pelo script
        "issue": "US15",
        "metodo": "faltantes e outliers (IQR 1,5) por fonte × variável × DS × ano",
        "fontes": {
            "sinan": "sinan_bairro_se_2016_2025.csv",
            "chuva": "chuva_ds_se_2016_2025.csv",
            "temperatura": "temperatura_se_2016_2025.csv",
            "idh": "idh_atlas_2010.json",
            "populacao": "idh_atlas_2010.json (proxy UDH)",
            "territorio": "bairros_esig.geojson",
        },
        "cobertura": {
            "chuva_total": chuva_total,
            "chuva_faltantes": chuva_faltantes,
            "sinan_fora_lookup": {
                "grafias": len(casos.attrs.get("bairros_fora_lookup", [])),
                "casos": int(casos.attrs.get("casos_fora_lookup", 0)),
            },
        },
        "pendencias": [
            {
                "id": "US08",
                "descricao": "População oficial (Censo 2022)",
                "impacto": "população é proxy 2010 do Atlas",
            },
            {
                "id": "US12",
                "descricao": "Ovitrampas (IPO/IDO)",
                "impacto": "sem dado na base; não há fonte a auditar",
            },
            {
                "id": "US11",
                "descricao": "LST / zonas de calor",
                "impacto": "sem dado na base; não há fonte a auditar",
            },
            {
                "id": "US13",
                "descricao": "Intermitência de água",
                "impacto": "sem dado na base; não há fonte a auditar",
            },
        ],
        "limitacoes": [
            "Chuva ausente é falha de cobertura (1.111 de 4.176 registros), não zero.",
            "2020 tem 1.651 casos, compatível com subnotificação/COVID.",
            "População é proxy 2010; incidência muda quando a US08 chegar.",
            "Outliers por IQR são sensíveis à distribuição assimétrica de casos e chuva.",
        ],
        "bibliotecas": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "saidas": sorted(set(saidas) | {"us15_meta.json"}),
    }
