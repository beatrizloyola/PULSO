"""Correlação transversal de fatores territoriais — US18.

Spearman por bairro (n = 94) entre variáveis territoriais e a incidência média,
com correção de Benjamini-Hochberg e VIF para sinalizar colinearidade.

Escopo real: intermitência (US13) e LST (US11) **não existem** na base. A
análise entrega o subconjunto disponível (IDH 2010, densidade proxy, ZEIS,
área e vulnerabilidade) e registra as duas variáveis como pendência — nunca
cria colunas sintéticas de zero.

Dependências: núcleo em pandas/numpy; ``scipy``/``statsmodels`` importados
localmente para Spearman e VIF; ``geopandas`` só via ``perfis.carregar_areas_km2``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import analise_bairro
import perfis

VARIAVEIS_TERRITORIAIS = [
    "idh", "log1p_densidade", "log1p_zeis", "log1p_area",
    "vulnerabilidade_score", "casos_por_km2",
]

PREDITORES_VIF = [
    "idh", "log1p_densidade", "log1p_zeis", "log1p_area", "vulnerabilidade_score",
]

DESFECHO = "incidencia_media_100k"

COLUNAS_CORRELACOES = ["var1", "var2", "rho", "p", "q", "n"]
COLUNAS_VIF = ["variavel", "vif", "status"]


def montar_base_territorial(anos=range(2016, 2026)) -> pd.DataFrame:
    """Uma linha por bairro com atributos territoriais e desfecho.

    ``incidencia_media_100k`` é a média **semanal** por 100 mil em 2016–2025
    (não é incidência anual). A densidade é ``populacao / area_km2`` com o
    proxy 2010 (US08 pendente).
    """
    base = perfis.montar_base_bairros(anos_validacao=list(anos))
    idh = analise_bairro.carregar_idh()[["key", "idh"]]
    base = base.merge(idh, on="key", how="left", validate="one_to_one")

    if base["idh"].isna().any():
        raise ValueError("base territorial tem bairro sem IDH")

    base["densidade"] = base["populacao"] / base["area_km2"]
    base["log1p_densidade"] = np.log1p(base["densidade"])
    base["log1p_zeis"] = np.log1p(base["zeis_ha"])
    base["log1p_area"] = np.log1p(base["area_km2"])

    if base["key"].duplicated().any():
        raise ValueError("base territorial tem chave duplicada")
    if len(base) != 94:
        raise ValueError(f"esperados 94 bairros; encontrados {len(base)}")
    return base.sort_values("key").reset_index(drop=True)


def variaveis_disponiveis() -> list[str]:
    """Variáveis territoriais disponíveis (sem LST nem intermitência)."""
    return list(VARIAVEIS_TERRITORIAIS)


def spearman_pares(base: pd.DataFrame, variaveis: list[str]) -> pd.DataFrame:
    """Todos os pares (i < j) de Spearman, com p e q (Benjamini-Hochberg)."""
    from scipy.stats import spearmanr
    from statsmodels.stats.multitest import multipletests

    variaveis = list(variaveis)
    faltando = [v for v in variaveis if v not in base.columns]
    if faltando:
        raise ValueError(f"base sem variáveis: {faltando}")

    valores = base[variaveis].astype(float)
    linhas = []
    for i in range(len(variaveis)):
        for j in range(i + 1, len(variaveis)):
            v1, v2 = variaveis[i], variaveis[j]
            mascara = valores[[v1, v2]].notna().all(axis=1)
            rho, p = spearmanr(valores.loc[mascara, v1], valores.loc[mascara, v2])
            linhas.append({"var1": v1, "var2": v2, "rho": float(rho),
                           "p": float(p), "n": int(mascara.sum())})

    tabela = pd.DataFrame(linhas)
    tabela["q"] = multipletests(tabela["p"], method="fdr_bh")[1]
    return tabela[COLUNAS_CORRELACOES]


def matriz_correlacao(base: pd.DataFrame, variaveis: list[str]) -> pd.DataFrame:
    """Matriz quadrada de Spearman (diagonal = 1), para a figura e os testes."""
    pares = spearman_pares(base, variaveis)
    variaveis = list(variaveis)

    matriz = pd.DataFrame(
        np.eye(len(variaveis)), index=variaveis, columns=variaveis
    )
    for _, linha in pares.iterrows():
        matriz.loc[linha["var1"], linha["var2"]] = linha["rho"]
        matriz.loc[linha["var2"], linha["var1"]] = linha["rho"]
    return matriz


def vif(base: pd.DataFrame, preditores: list[str]) -> pd.DataFrame:
    """VIF dos preditores (nunca o desfecho), padronizados, com constante."""
    from statsmodels.stats.outliers_influence import variance_inflation_factor

    preditores = list(preditores)
    faltando = [p for p in preditores if p not in base.columns]
    if faltando:
        raise ValueError(f"base sem preditores: {faltando}")

    X = base[preditores].astype(float)
    if X.isna().any().any():
        raise ValueError("preditores com valor ausente")
    constantes = [p for p in preditores if np.isclose(X[p].std(ddof=0), 0.0)]
    if constantes:
        raise ValueError(f"preditores constantes não têm VIF: {constantes}")

    padronizado = (X - X.mean()) / X.std(ddof=0)
    com_constante = padronizado.copy()
    com_constante.insert(0, "constante", 1.0)

    linhas = []
    for i, variavel in enumerate(preditores, start=1):
        valor = float(variance_inflation_factor(com_constante.to_numpy(), i))
        if valor <= 5:
            status = "ok"
        elif valor <= 10:
            status = "atencao"
        else:
            status = "colinear"
        linhas.append({"variavel": variavel, "vif": valor, "status": status})

    return pd.DataFrame(linhas)[COLUNAS_VIF]


def montar_meta(*, base: pd.DataFrame, correlacoes: pd.DataFrame,
                vif_tabela: pd.DataFrame, saidas: list[str]) -> dict:
    """Metadados da US18 (seção 6.2 do plano)."""
    return {
        "gerado_em": None,
        "git_sha": None,
        "issue": "US18",
        "metodo": "Spearman por bairro (n=94) + Benjamini-Hochberg; VIF dos preditores",
        "fonte_populacao": analise_bairro.FONTE_POPULACAO,
        "ano_populacao": analise_bairro.ANO_POPULACAO,
        "n_bairros": int(len(base)),
        "desfecho": DESFECHO,
        "variaveis": variaveis_disponiveis(),
        "preditores_vif": PREDITORES_VIF,
        "cobertura": {
            "anos": [2016, 2025],
            "nota_incidencia": "incidencia_media_100k é a média semanal por 100 mil em 2016–2025",
        },
        "pendencias": [
            {
                "id": "US11",
                "descricao": "LST / zonas de calor",
                "impacto": "não existe na base; fora da correlação",
            },
            {
                "id": "US13",
                "descricao": "Intermitência de água por bairro",
                "impacto": "não existe na base; fora da correlação",
            },
            {
                "id": "US08",
                "descricao": "População oficial (Censo 2022)",
                "impacto": "densidade usa o proxy 2010; muda com a US08",
            },
        ],
        "limitacoes": [
            "Análise ecológica por bairro (n=94); não vale para indivíduos.",
            "IDH é de 2010 (defasado) e densidade usa população proxy 2010.",
            "casos_por_km2 e incidencia_media_100k são desfechos, não preditores.",
        ],
        "bibliotecas": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "saidas": sorted(set(saidas) | {"us18_meta.json"}),
    }
