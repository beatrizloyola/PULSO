"""Canal endêmico — definição de alto risco por bairro e DS (US22).

Calcula limiares semanais de incidência a partir de anos de referência e rotula
cada semana de cada bairro (e de cada DS) em ``abaixo``, ``esperado``,
``atencao``, ``alto`` ou ``historico_insuficiente``.

Anos de referência (proposta primária): **2017, 2018, 2019, 2021, 2022 e 2023**.
Excluem 2016 (epidêmico, 13.375 casos), 2020 (subnotificação/COVID) e 2024–2025
(período recente a ser lido). O método e os anos precisam de aprovação do
orientador.

População: proxy 2010 (``carregar_populacao_proxy``). Incidência por 100 mil.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import analise_bairro

ANOS_REFERENCIA = [2017, 2018, 2019, 2021, 2022, 2023]

ROTULOS = ["abaixo", "esperado", "atencao", "alto", "historico_insuficiente"]

COLUNAS_CANAL = [
    "nivel", "chave", "ds", "semana", "ano", "casos", "populacao",
    "incidencia_100k", "p25", "p75", "p90", "nivel_risco", "em_referencia",
]


def serie_semanal() -> pd.DataFrame:
    """Séries de bairro e de DS por semana, com incidência por 100 mil."""
    painel = analise_bairro.montar_painel_semanal()

    bairro = painel[["key", "ds", "semana", "casos", "populacao",
                     "incidencia_100k"]].copy()
    bairro["nivel"] = "bairro"
    bairro["chave"] = bairro["key"]
    bairro["ano"] = bairro["semana"] // 100

    ds = painel.groupby(["ds", "semana"], as_index=False).agg(
        casos=("casos", "sum"),
        populacao=("populacao", "sum"),
    )
    ds["incidencia_100k"] = ds["casos"] / ds["populacao"] * 100_000
    ds["nivel"] = "ds"
    ds["chave"] = ds["ds"]
    ds["ano"] = ds["semana"] // 100

    colunas = ["nivel", "chave", "ds", "semana", "ano", "casos",
               "populacao", "incidencia_100k"]
    resultado = pd.concat([bairro[colunas], ds[colunas]], ignore_index=True)
    return resultado.sort_values(["nivel", "chave", "semana"]).reset_index(drop=True)


def limiares_referencia(
    serie: pd.DataFrame,
    anos_referencia: list[int] = ANOS_REFERENCIA,
) -> pd.DataFrame:
    """Limiares de incidência por unidade e semana epidemiológica.

    Para cada ``(nivel, chave, SE)``, calcula p25, p75, p90 (primário) e ainda
    p95, média e desvio (sensibilidade), usando apenas os anos de referência.
    """
    obrigatorias = ["nivel", "chave", "semana", "ano", "incidencia_100k"]
    faltando = [c for c in obrigatorias if c not in serie.columns]
    if faltando:
        raise ValueError(f"série sem colunas para limiares: {faltando}")

    ref = serie[serie["ano"].isin(anos_referencia)].copy()
    if ref.empty:
        raise ValueError("anos de referência sem dados")
    ref["se"] = ref["semana"] % 100

    limiares = ref.groupby(["nivel", "chave", "se"], as_index=False).agg(
        p25=("incidencia_100k", lambda s: float(s.quantile(0.25))),
        p75=("incidencia_100k", lambda s: float(s.quantile(0.75))),
        p90=("incidencia_100k", lambda s: float(s.quantile(0.90))),
        p95=("incidencia_100k", lambda s: float(s.quantile(0.95))),
        media=("incidencia_100k", "mean"),
        desvio=("incidencia_100k", "std"),
    )
    return limiares


def _info_referencia(serie: pd.DataFrame, anos_referencia: list[int]) -> pd.DataFrame:
    ref = serie[serie["ano"].isin(anos_referencia)]
    anos_com_caso = ref[ref["casos"] > 0].groupby(["nivel", "chave"])["ano"].nunique()
    casos_total = ref.groupby(["nivel", "chave"])["casos"].sum()
    info = pd.DataFrame({"casos_referencia": casos_total, "anos_com_caso": anos_com_caso})
    return info.reset_index()


def _rotulo(incidencia: float, p25: float, p75: float, p90: float,
            casos_referencia: float, anos_com_caso: float) -> str:
    if pd.isna(p75) or casos_referencia < 10 or anos_com_caso < 3:
        return "historico_insuficiente"
    if incidencia < p25:
        return "abaixo"
    if incidencia <= p75:
        return "esperado"
    if incidencia <= p90:
        return "atencao"
    return "alto"


def classificar(
    serie: pd.DataFrame,
    limiares: pd.DataFrame,
    anos_referencia: list[int] = ANOS_REFERENCIA,
) -> pd.DataFrame:
    """Rotula cada semana de cada unidade contra os limiares de referência."""
    dados = serie.copy()
    dados["se"] = dados["semana"] % 100

    info = _info_referencia(dados, anos_referencia)
    dados = dados.merge(limiares, on=["nivel", "chave", "se"], how="left")
    dados = dados.merge(info, on=["nivel", "chave"], how="left")

    dados["nivel_risco"] = [
        _rotulo(float(i), float(p25), float(p75), float(p90), float(cr), float(ac))
        for i, p25, p75, p90, cr, ac in zip(
            dados["incidencia_100k"], dados["p25"], dados["p75"], dados["p90"],
            dados["casos_referencia"], dados["anos_com_caso"],
        )
    ]
    dados["em_referencia"] = dados["ano"].isin(anos_referencia)

    colunas = [c for c in COLUNAS_CANAL if c in dados.columns]
    return dados[colunas].sort_values(["nivel", "chave", "semana"]).reset_index(drop=True)


def rotular(
    painel: pd.DataFrame,
    anos_referencia: list[int] = ANOS_REFERENCIA,
) -> pd.DataFrame:
    """Função reutilizável: painel bairro×semana → rótulo por semana (handoff)."""
    obrigatorias = ["key", "ds", "semana", "casos", "populacao", "incidencia_100k"]
    faltando = [c for c in obrigatorias if c not in painel.columns]
    if faltando:
        raise ValueError(f"painel sem colunas: {faltando}")

    bairro = painel[obrigatorias].copy()
    bairro["nivel"] = "bairro"
    bairro["chave"] = bairro["key"]
    bairro["ano"] = bairro["semana"] // 100

    limiares = limiares_referencia(bairro, anos_referencia)
    resultado = classificar(bairro, limiares, anos_referencia)
    return resultado.rename(columns={"chave": "key"})


def montar_meta(*, classificacao: pd.DataFrame, saidas: list[str]) -> dict:
    """Metadados da US22 (seção 6.2 do plano)."""
    return {
        "gerado_em": None,
        "git_sha": None,
        "issue": "US22",
        "metodo": "canal endêmico por percentis (p25/p75/p90) da incidência semanal "
                  "dos anos de referência",
        "anos_referencia": [int(a) for a in ANOS_REFERENCIA],
        "criterio_historico_insuficiente": "casos de referência < 10 ou < 3 anos com caso",
        "justificativa_anos": [
            "2016 é epidêmico (13.375 casos) e inflaria o limite superior.",
            "2020 tem subnotificação/COVID.",
            "2024–2025 ficam fora para permitir leitura do período recente.",
        ],
        "sensibilidade": ["média ± 2 desvios-padrão", "p95"],
        "aprovacao": "pendente — método e anos de referência precisam do orientador",
        "fonte_populacao": analise_bairro.FONTE_POPULACAO,
        "n_bairros": int(classificacao.loc[classificacao["nivel"] == "bairro", "chave"].nunique()),
        "n_ds": int(classificacao.loc[classificacao["nivel"] == "ds", "chave"].nunique()),
        "pendencias": [
            {
                "id": "US08",
                "descricao": "População oficial (Censo 2022)",
                "impacto": "incidência usa o proxy 2010",
            },
        ],
        "limitacoes": [
            "Limiares por bairro são ruidosos (poucos casos por semana).",
            "Rótulo do DS vem da série agregada do DS, não da soma dos bairros.",
            "Método e anos dependem de aprovação do orientador.",
        ],
        "bibliotecas": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "saidas": sorted(set(saidas) | {"us22_meta.json"}),
    }
