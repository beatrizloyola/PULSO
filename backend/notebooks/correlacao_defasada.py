"""Correlação defasada (CCF) entre clima e casos por DS — US17.

Spearman para lags 0–8 entre casos e chuva/temperatura por Distrito Sanitário,
após remoção de sazonalidade (climatologia semanal), com correção de
Benjamini-Hochberg por variável.

Escopo real: chuva e temperatura existem; **ovitrampas não**. O contrato
opcional ``ovitrampas`` (colunas ``ds, semana, ipo, ido``) permite incluir os
índices se um arquivo for passado; sem ele, a variável fica como pendência e a
saída registra ``status = "indisponivel"``. Chuva ausente é falha de cobertura e
**nunca** vira zero.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import analise_bairro

LAGS = list(range(0, 9))

COLUNAS_CORRELACOES = ["variavel", "ds", "lag", "n", "rho", "p", "q", "significativo"]


def montar_serie_ds() -> pd.DataFrame:
    """Painel por DS: casos, chuva, temperatura, população e incidência."""
    painel = analise_bairro.montar_painel_semanal()

    casos = painel.groupby(["ds", "semana"], as_index=False)["casos"].sum()
    chuva = painel[["ds", "semana", "chuva_mm"]].drop_duplicates()
    temp = painel[["semana", "temp_media"]].drop_duplicates()

    pop = analise_bairro.carregar_populacao_proxy()[["key", "populacao"]]
    bairros = analise_bairro.carregar_bairros()[["key", "ds"]]
    pop_ds = bairros.merge(pop, on="key", how="left").groupby("ds")["populacao"].sum()

    df = casos.merge(chuva, on=["ds", "semana"], how="left", validate="one_to_one")
    df = df.merge(temp, on="semana", how="left", validate="many_to_one")
    df = df.merge(pop_ds.rename("populacao"), on="ds", how="left", validate="many_to_one")
    df["incidencia_100k"] = df["casos"] / df["populacao"] * 100_000
    return df


def dessazonalizar(serie: pd.Series, periodo: int = 52) -> pd.Series:
    """Subtrai a climatologia semanal (média da mesma SE, com ``nanmean``).

    Mantém NaN onde o dado original é NaN; chuva ausente não vira zero.
    """
    valores = pd.to_numeric(serie, errors="coerce")
    se = serie.index % 100
    clima = valores.groupby(se).transform("mean")
    return valores - clima


def ccf_spearman(
    casos_resid: pd.Series,
    var_resid: pd.Series,
    lags: list[int] = LAGS,
) -> pd.DataFrame:
    """Spearman de ``casos[t]`` contra ``var[t-lag]`` para cada lag, pares completos."""
    from scipy.stats import spearmanr

    casos = np.asarray(casos_resid, dtype=float)
    var = np.asarray(var_resid, dtype=float)
    linhas = []
    for k in lags:
        x = casos[k:]
        y = var[: len(casos) - k]
        mascara = np.isfinite(x) & np.isfinite(y)
        rho, p = spearmanr(x[mascara], y[mascara])
        linhas.append({"lag": int(k), "n": int(mascara.sum()),
                       "rho": float(rho), "p": float(p)})
    return pd.DataFrame(linhas)


def corrigir_bh(tabela: pd.DataFrame, grupo: tuple[str, ...] = ("variavel",)) -> pd.DataFrame:
    """q (Benjamini-Hochberg) por grupo de testes e flag ``significativo``."""
    from statsmodels.stats.multitest import multipletests

    if "p" not in tabela.columns:
        raise ValueError("tabela sem coluna 'p' para corrigir")

    saida = tabela.copy()
    saida["q"] = np.nan
    for _, idx in saida.groupby(list(grupo), dropna=False).groups.items():
        p = saida.loc[idx, "p"].astype(float)
        saida.loc[idx, "q"] = multipletests(p, method="fdr_bh")[1]
    saida["significativo"] = saida["q"] < 0.05
    return saida


def carregar_ovitrampas(caminho: Path | str) -> pd.DataFrame:
    """Lê ovitrampas (``ds, semana, ipo, ido`` ou ``key, semana, ipo, ido``)."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise FileNotFoundError(f"ovitrampas não existe: {caminho}")

    df = pd.read_csv(caminho)
    if "key" in df.columns and "ds" not in df.columns:
        bairros = analise_bairro.carregar_bairros()[["key", "ds"]]
        df = df.merge(bairros, on="key", how="left").groupby(
            ["ds", "semana"], as_index=False
        ).agg({c: "mean" for c in ["ipo", "ido"]})
    faltando = [c for c in ["ds", "semana", "ipo", "ido"] if c not in df.columns]
    if faltando:
        raise ValueError(f"ovitrampas sem colunas obrigatórias: {faltando}")
    df = df.copy()
    df["ds"] = df["ds"].astype(str)
    df["semana"] = df["semana"].astype(int)
    return df[["ds", "semana", "ipo", "ido"]]


def matriz_ccf(painel_ds: pd.DataFrame, ovitrampas: pd.DataFrame | None = None) -> pd.DataFrame:
    """CCF dessazonalizada por DS para chuva, temperatura e (opcional) ovitrampas."""
    variaveis = {"chuva_mm": "chuva_mm", "temp_media": "temp_media"}
    if ovitrampas is not None:
        variaveis["ipo"] = "ipo"
        variaveis["ido"] = "ido"

    partes = []
    for ds, grupo in painel_ds.groupby("ds"):
        grupo = grupo.sort_values("semana")
        casos = pd.Series(grupo["casos"].to_numpy(), index=grupo["semana"].to_numpy())
        casos_resid = dessazonalizar(casos)

        for coluna, nome in variaveis.items():
            if coluna not in grupo.columns:
                continue
            var = pd.Series(grupo[coluna].to_numpy(), index=grupo["semana"].to_numpy())
            var_resid = dessazonalizar(var)
            ccf = ccf_spearman(casos_resid, var_resid)
            ccf["variavel"] = nome
            ccf["ds"] = ds
            partes.append(ccf)

    if ovitrampas is not None:
        for ds, grupo in ovitrampas.groupby("ds"):
            if ds not in set(painel_ds["ds"]):
                continue
            casos = painel_ds[painel_ds["ds"] == ds].sort_values("semana")
            base = pd.DataFrame({"semana": casos["semana"]})
            base = base.merge(grupo, on="semana", how="left")
            casos_resid = dessazonalizar(
                pd.Series(casos["casos"].to_numpy(), index=casos["semana"].to_numpy())
            )
            for nome in ("ipo", "ido"):
                var = pd.Series(base[nome].to_numpy(), index=base["semana"].to_numpy())
                var_resid = dessazonalizar(var)
                ccf = ccf_spearman(casos_resid, var_resid)
                ccf["variavel"] = nome
                ccf["ds"] = ds
                partes.append(ccf)

    if not partes:
        return pd.DataFrame(columns=COLUNAS_CORRELACOES)

    tabela = pd.concat(partes, ignore_index=True)
    return corrigir_bh(tabela, grupo=("variavel",))[COLUNAS_CORRELACOES]


def montar_meta(*, correlacoes: pd.DataFrame, saidas: list[str],
                ovitrampas_disponivel: bool) -> dict:
    """Metadados da US17 (seção 6.2 do plano)."""
    pendencias = [
        {
            "id": "US08",
            "descricao": "População oficial (Censo 2022)",
            "impacto": "incidência usa o proxy 2010",
        },
    ]
    if not ovitrampas_disponivel:
        pendencias.append({
            "id": "US12",
            "descricao": "Ovitrampas (IPO/IDO)",
            "impacto": "não existe na base; fora da CCF",
        })

    return {
        "gerado_em": None,
        "git_sha": None,
        "issue": "US17",
        "metodo": "Spearman dessazonalizado (climatologia semanal) para lags 0–8, "
                  "com Benjamini-Hochberg por variável",
        "lags": LAGS,
        "variaveis": sorted(correlacoes["variavel"].unique().tolist()),
        "n_ds": int(correlacoes["ds"].nunique()),
        "ovitrampas_disponivel": bool(ovitrampas_disponivel),
        "pendencias": pendencias,
        "limitacoes": [
            "Chuva ausente é falha de cobertura (1.111/4.176), nunca zero.",
            "Dessazonalização por climatologia semanal com 10 anos.",
            "Correlação defasada não é causalidade.",
            "2020 tem subnotificação/COVID.",
        ],
        "bibliotecas": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "saidas": sorted(set(saidas) | {"us17_meta.json"}),
    }
