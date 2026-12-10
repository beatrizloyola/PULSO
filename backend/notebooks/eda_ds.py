"""EDA semanal por Distrito Sanitário — US16.

Séries de casos por DS (soma dos bairros), incidência por 100 mil (população
proxy 2010), decomposição sazonal (STL) e comparação entre anos, com o critério
de ano epidêmico do data card (total anual ≥ p75 da série 2016–2025).

Fontes: casos da US04 (``analise_bairro.carregar_casos_semanais``) e população
proxy 2010 (``carregar_populacao_proxy``). Casos ausentes viram zero (sem
notificação); nunca ``_comum.carregar_populacao()``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import analise_bairro

PERIODO = 52


def carregar_casos_ds() -> pd.DataFrame:
    """Casos por ``ds × semana`` (grade completa, zero onde não há notificação)."""
    casos = analise_bairro.carregar_casos_semanais()
    bairros = analise_bairro.carregar_bairros()
    completo = analise_bairro.completar_semanas(casos, bairros=bairros)

    por_ds = completo.groupby(["ds", "semana"], as_index=False)["casos"].sum()
    por_ds["ano"] = por_ds["semana"] // 100
    return (
        por_ds[["ds", "semana", "ano", "casos"]]
        .sort_values(["ds", "semana"])
        .reset_index(drop=True)
    )


def _populacao_ds() -> pd.Series:
    pop = analise_bairro.carregar_populacao_proxy()[["key", "populacao"]]
    bairros = analise_bairro.carregar_bairros()[["key", "ds"]]
    return bairros.merge(pop, on="key", how="left").groupby("ds")["populacao"].sum()


def adicionar_incidencia(df: pd.DataFrame) -> pd.DataFrame:
    """Adiciona ``populacao`` e ``incidencia_100k`` semanais por DS."""
    faltando = [c for c in ["ds", "casos"] if c not in df.columns]
    if faltando:
        raise ValueError(f"tabela sem colunas para incidência: {faltando}")

    populacao = _populacao_ds()
    resultado = df.merge(
        populacao.rename("populacao"), on="ds", how="left", validate="many_to_one"
    )
    if resultado["populacao"].isna().any() or (resultado["populacao"] <= 0).any():
        raise ValueError("população por DS ausente ou não positiva")

    resultado["incidencia_100k"] = resultado["casos"] / resultado["populacao"] * 100_000
    return resultado


def decompor(serie: pd.Series, periodo: int = PERIODO) -> pd.DataFrame:
    """STL robusto de uma série semanal, com tendência, sazonal e resíduo."""
    from statsmodels.tsa.seasonal import STL

    valores = pd.to_numeric(serie, errors="coerce").astype(float)
    if valores.isna().any():
        raise ValueError("série para decompor não pode ter NaN")
    if len(valores) < 2 * periodo:
        raise ValueError(f"série curta demais para STL com período {periodo}")

    stl = STL(valores, period=periodo, robust=True).fit()
    return pd.DataFrame(
        {
            "observado": stl.observed,
            "tendencia": stl.trend,
            "sazonal": stl.seasonal,
            "residuo": stl.resid,
        },
        index=serie.index,
    )


def comparar_anos(df: pd.DataFrame) -> pd.DataFrame:
    """Por ``ds × ano``: casos, incidência anual, semana de pico e epidêmico.

    ``epidemico`` segue o critério do data card: o total anual do **município**
    (soma dos DS) é epidêmico quando ≥ p75 da série 2016–2025.
    """
    obrigatorias = ["ds", "semana", "ano", "casos", "populacao", "incidencia_100k"]
    faltando = [c for c in obrigatorias if c not in df.columns]
    if faltando:
        raise ValueError(f"tabela sem colunas para comparar anos: {faltando}")

    por_ds_ano = df.groupby(["ds", "ano"], as_index=False).agg(
        casos=("casos", "sum"),
        populacao=("populacao", "first"),
    )
    por_ds_ano["incidencia_100k"] = (
        por_ds_ano["casos"] / por_ds_ano["populacao"] * 100_000
    )

    municipal = por_ds_ano.groupby("ano")["casos"].sum()
    p75 = float(municipal.quantile(0.75))
    anos_epidemicos = set(municipal[municipal >= p75].index)
    por_ds_ano["epidemico"] = por_ds_ano["ano"].isin(anos_epidemicos)

    idx_pico = df.groupby(["ds", "ano"])["casos"].idxmax()
    pico = df.loc[idx_pico, ["ds", "ano", "semana", "casos"]].rename(
        columns={"semana": "semana_pico", "casos": "casos_semana_pico"}
    )

    resultado = por_ds_ano.merge(pico, on=["ds", "ano"], how="left", validate="one_to_one")
    return resultado[
        ["ds", "ano", "casos", "incidencia_100k", "semana_pico",
         "casos_semana_pico", "epidemico"]
    ].sort_values(["ds", "ano"]).reset_index(drop=True)


def anos_epidemicos(df: pd.DataFrame) -> set[int]:
    """Anos epidêmicos do município pelo critério do data card (total ≥ p75)."""
    municipal = df.groupby("ano")["casos"].sum()
    p75 = float(municipal.quantile(0.75))
    return {int(a) for a in municipal[municipal >= p75].index}


def montar_meta(*, series: pd.DataFrame, anos: pd.DataFrame, saidas: list[str]) -> dict:
    """Metadados da US16 (seção 6.2 do plano)."""
    epidemicos = sorted(anos.loc[anos["epidemico"], "ano"].unique().tolist())
    return {
        "gerado_em": None,
        "git_sha": None,
        "issue": "US16",
        "metodo": "séries semanais por DS, STL (período 52) e comparação entre anos",
        "fonte_casos": analise_bairro.FONTE_CASOS,
        "fonte_populacao": analise_bairro.FONTE_POPULACAO,
        "regra_populacao": analise_bairro.REGRA_POPULACAO,
        "ano_populacao": analise_bairro.ANO_POPULACAO,
        "n_ds": int(series["ds"].nunique()),
        "n_semanas": int(series["semana"].nunique()),
        "anos_epidemicos": [int(a) for a in epidemicos],
        "criterio_epidemia": "total anual do município ≥ p75 da série 2016–2025",
        "cobertura": {
            "casos_por_ano": {
                str(int(a)): int(g["casos"].sum())
                for a, g in series.groupby("ano")
            },
        },
        "pendencias": [
            {
                "id": "US08",
                "descricao": "População oficial (Censo 2022)",
                "impacto": "incidência usa o proxy 2010; os valores mudam com a US08",
            },
        ],
        "limitacoes": [
            "2016 é epidêmico (13.375 casos) e 2020 tem subnotificação/COVID; "
            "não usar como anos 'normais'.",
            "População proxy 2010; incidência é preliminar.",
            "STL assume sazonalidade de 52 semanas fixa.",
        ],
        "bibliotecas": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "saidas": sorted(set(saidas) | {"us16_meta.json"}),
    }
