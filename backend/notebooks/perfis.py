"""Lógica da US21 — perfis territoriais dos bairros do Recife.

Método herdado do SP-5:

- três proxies **territoriais** padronizados: ``vulnerabilidade_score``,
  ``log1p(zeis_ha)`` e ``log1p(area_km2)``;
- clusterização hierárquica de **Ward**;
- escolha de k por ``silhouette`` (k = 2..8) **e** estabilidade por bootstrap
  (ARI contra a solução completa);
- critérios de admissibilidade definidos antes de olhar o resultado:
  menor cluster >= 10 e ARI no 5º percentil >= 0,4;
- validação externa por **Kruskal-Wallis** sobre desfechos que NÃO entram na
  clusterização (incidência e casos/km²), para não criar circularidade.

Casos e incidência nunca entram nas variáveis de clusterização; são apenas
desfecho de validação.

Dependências: numpy/pandas no núcleo. ``scikit-learn`` só nas funções de
clusterização e ``geopandas`` só em :func:`carregar_areas_km2`, ambos com
import local para o CI de ML (que instala apenas ``requirements.txt``) não
pagar o stack de análise.

População: ``analise_bairro.carregar_populacao_proxy()`` (proxy 2010 do Atlas,
US08 pendente). A incidência é calculada com esse denominador; quando a US08
chegar, o painel muda e esta base acompanha sem alteração de código.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import analise_bairro

# Variáveis do modelo primário (mesmas do SP-5).
VARIAVEIS_PRIMARIAS = ["vulnerabilidade_score", "log_zeis", "log_area"]

# Busca de k e estabilidade (SP-5).
K_MIN = 2
K_MAX = 8
N_BOOTSTRAP = 30
SEMENTE = 42
# Acima de k=5 o SP-5 não mediu ARI: os clusters ficam com 1 bairro e o
# bootstrap deixa de ser informativo.
K_BOOTSTRAP_MAX = 5

# Critérios de admissibilidade definidos antes do resultado.
MENOR_CLUSTER_MIN = 10
ARI_P05_MIN = 0.4

# Anos usados na validação externa (casos e incidência observados).
ANO_VALIDACAO = (2024, 2025)

# Faixas de vulnerabilidade do lookup (25 = sem ZEIS; 30-100 = ZEIS).
# São faixas de leitura do proxy, não verdades do território: revisar quando
# US08/US11 chegarem.
FAIXAS_VULNERABILIDADE = (
    (66.0, "muito ZEIS"),
    (40.0, "ZEIS residual"),
)
ROTULO_VULNERABILIDADE_BAIXA = "sem ZEIS"
ROTULO_VULNERABILIDADE_RESIDUAL = "ZEIS residual"
ROTULO_AREA_EXTENSA = "território extenso"
ROTULO_AREA_COMPACTA = "território compacto"
ROTULO_INTERMEDIARIO = "intermediário"

# Desfechos de validação externa (nunca entram na clusterização).
DESFECHOS_VALIDACAO = ("incidencia_media_100k", "casos_por_km2")

COLUNAS_BASE = [
    "key", "bairro_id", "bairro", "ds", "rpa", "populacao",
    "vulnerabilidade_score", "zeis_ha", "area_km2",
    "casos_2024", "casos_2025", "casos_medios", "casos_por_km2",
    "incidencia_media_100k",
]


def carregar_areas_km2() -> pd.DataFrame:
    """Área do polígono de cada bairro em km² (SIRGAS 2000 / UTM 25S).

    Importa ``geopandas`` apenas aqui: o restante do módulo roda só com
    numpy/pandas. A área é um proxy territorial, não um dado de produção.
    """
    import _comum

    geo = _comum.carregar_geo()
    faltando = [c for c in ["key", "area_km2"] if c not in geo.columns]
    if faltando:
        raise ValueError(f"geometria dos bairros sem colunas obrigatórias: {faltando}")

    areas = pd.DataFrame({
        "key": geo["key"].astype(str),
        "area_km2": pd.to_numeric(geo["area_km2"], errors="coerce"),
    })
    if areas["key"].duplicated().any():
        raise ValueError("geometria dos bairros tem chave duplicada")
    if areas["area_km2"].isna().any() or (areas["area_km2"] <= 0).any():
        raise ValueError("geometria dos bairros tem área ausente ou não positiva")

    return areas.sort_values("key").reset_index(drop=True)


def _validar_anos(anos) -> list[int]:
    lista = sorted({int(a) for a in anos})
    if not lista:
        raise ValueError("nenhum ano de validação informado")
    return lista


def _agregar_desfechos(painel: pd.DataFrame, anos: list[int]) -> pd.DataFrame:
    """Casos por ano e incidência média semanal de cada bairro."""
    faltando = [
        c for c in ["key", "semana", "casos", "populacao", "incidencia_100k"]
        if c not in painel.columns
    ]
    if faltando:
        raise ValueError(f"painel sem colunas para os desfechos: {faltando}")

    df = painel.copy()
    df["semana"] = pd.to_numeric(df["semana"], errors="coerce")
    df["anos"] = df["semana"] // 100
    df = df[df["anos"].isin(anos)]
    if df.empty:
        raise ValueError(f"painel não tem semanas dos anos {anos}")

    casos = (
        df.pivot_table(index="key", columns="anos", values="casos", aggfunc="sum")
        .reindex(columns=anos)
        .fillna(0)
        .astype(int)
    )
    casos.columns = [f"casos_{ano}" for ano in anos]
    incidencia = df.groupby("key")["incidencia_100k"].mean().rename(
        "incidencia_media_100k"
    )

    agregado = casos.join(incidencia)
    agregado["casos_medios"] = agregado[[f"casos_{ano}" for ano in anos]].mean(axis=1)
    return agregado.reset_index()


def montar_base_bairros(
    painel: pd.DataFrame | None = None,
    areas: pd.DataFrame | None = None,
    anos_validacao=ANO_VALIDACAO,
) -> pd.DataFrame:
    """Uma linha por bairro com atributos territoriais e desfechos observados.

    ``painel`` default é o painel semanal dos anos de validação (US04 + clima +
    população proxy). ``areas`` default vem da geometria versionada. Em testes,
    ambos podem ser passados prontos, sem geopandas nem CSV.
    """
    anos = _validar_anos(anos_validacao)
    bairros = analise_bairro.carregar_bairros()
    populacao = analise_bairro.carregar_populacao_proxy()[["key", "populacao"]]
    areas = carregar_areas_km2() if areas is None else areas.copy()

    for nome, tabela, obrigatorias in [
        ("áreas", areas, ["key", "area_km2"]),
        ("população", populacao, ["key", "populacao"]),
    ]:
        faltando = [c for c in obrigatorias if c not in tabela.columns]
        if faltando:
            raise ValueError(f"tabela de {nome} sem colunas obrigatórias: {faltando}")

    if painel is None:
        painel = analise_bairro.montar_painel_semanal(anos=anos)
    desfechos = _agregar_desfechos(painel, anos)

    base = (
        bairros[["key", "bairro_id", "bairro", "ds", "rpa",
                 "vulnerabilidade_score", "zeis_ha"]]
        .merge(populacao, on="key", how="left", validate="one_to_one")
        .merge(areas[["key", "area_km2"]], on="key", how="left", validate="one_to_one")
        .merge(desfechos, on="key", how="left", validate="one_to_one")
    )

    obrigatorias = [
        "populacao", "vulnerabilidade_score", "zeis_ha", "area_km2",
        "incidencia_media_100k", "casos_medios",
    ]
    ausentes = base[base[obrigatorias].isna().any(axis=1)]
    if not ausentes.empty:
        raise ValueError(
            "bairros sem atributo ou desfecho: "
            f"{sorted(ausentes['key'].tolist())}"
        )
    if (base["area_km2"] <= 0).any():
        raise ValueError("base de bairros tem área não positiva")
    if (base["populacao"] <= 0).any():
        raise ValueError("base de bairros tem população não positiva")
    if (base["casos_medios"] < 0).any():
        raise ValueError("base de bairros tem casos médios negativos")

    base["casos_por_km2"] = base["casos_medios"] / base["area_km2"]
    if base["key"].duplicated().any():
        raise ValueError("base de bairros tem chave duplicada")

    colunas = [c for c in COLUNAS_BASE if c in base.columns]
    return base[colunas].sort_values("key").reset_index(drop=True)


def adicionar_features(base: pd.DataFrame) -> pd.DataFrame:
    """Adiciona ``log_zeis`` e ``log_area`` (log1p) às variáveis do SP-5."""
    faltando = [c for c in ["zeis_ha", "area_km2"] if c not in base.columns]
    if faltando:
        raise ValueError(f"base sem colunas para as features: {faltando}")
    if base[["zeis_ha", "area_km2"]].isna().any().any():
        raise ValueError("base tem ZEIS ou área ausente")
    if (base["zeis_ha"] < 0).any():
        raise ValueError("base tem ZEIS negativa")
    if (base["area_km2"] <= 0).any():
        raise ValueError("base tem área não positiva")

    resultado = base.copy()
    resultado["log_zeis"] = np.log1p(resultado["zeis_ha"].astype(float))
    resultado["log_area"] = np.log1p(resultado["area_km2"].astype(float))
    return resultado


def matriz_para_cluster(
    base: pd.DataFrame,
    variaveis=VARIAVEIS_PRIMARIAS,
) -> np.ndarray:
    """Matriz padronizada (z-score) das variáveis de clusterização.

    Rejeita variável constante: com desvio zero ela não separa nada e o
    silhouette passa a medir ruído.
    """
    from sklearn.preprocessing import StandardScaler

    variaveis = list(variaveis)
    faltando = [c for c in variaveis if c not in base.columns]
    if faltando:
        raise ValueError(f"base sem variáveis de clusterização: {faltando}")
    if len(base) < K_MIN + 1:
        raise ValueError(f"são necessários ao menos {K_MIN + 1} bairros")

    valores = base[variaveis].astype(float)
    if not np.isfinite(valores.to_numpy()).all():
        raise ValueError("variáveis de clusterização têm valor não finito")

    constantes = [c for c in variaveis if np.isclose(valores[c].std(ddof=0), 0.0)]
    if constantes:
        raise ValueError(f"variáveis constantes não clusterizam: {constantes}")

    return StandardScaler().fit_transform(valores)


def _bootstrap_ari(X: np.ndarray, k: int, n_bootstrap: int, semente: int) -> dict:
    """Estabilidade do cluster por ARI em reamostragens com reposição."""
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.metrics import adjusted_rand_score

    base = AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(X)
    aris = []
    for b in range(n_bootstrap):
        rng = np.random.default_rng(semente + b)
        idx = rng.choice(len(X), len(X), replace=True)
        if len(np.unique(idx)) < k:
            continue
        alternativo = AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(X[idx])
        aris.append(adjusted_rand_score(base[idx], alternativo))

    vazio = {
        "ARI_medio": np.nan, "ARI_mediano": np.nan, "ARI_minimo": np.nan,
        "ARI_p05": np.nan, "ARI_abaixo_0.4": np.nan,
    }
    if not aris:
        return vazio
    aris = np.asarray(aris, dtype=float)
    return {
        "ARI_medio": float(np.mean(aris)),
        "ARI_mediano": float(np.median(aris)),
        "ARI_minimo": float(np.min(aris)),
        "ARI_p05": float(np.quantile(aris, 0.05)),
        "ARI_abaixo_0.4": float(np.mean(aris < 0.4)),
    }


def avaliar_k(
    X: np.ndarray,
    k_min: int = K_MIN,
    k_max: int = K_MAX,
    n_bootstrap: int = N_BOOTSTRAP,
    semente: int = SEMENTE,
) -> pd.DataFrame:
    """Avalia cada k por silhouette e por estabilidade de bootstrap.

    Retorna uma linha por k com ``silhouette``, ``menor_cluster``, tamanhos e
    as métricas de ARI. k acima de :data:`K_BOOTSTRAP_MAX` ficam sem ARI,
    como no SP-5 (os clusters já têm 1 bairro e o bootstrap não informa nada).
    """
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.metrics import silhouette_score

    X = np.asarray(X, dtype=float)
    if X.ndim != 2:
        raise ValueError("a matriz de clusterização deve ser 2-D")
    if k_max >= len(X):
        raise ValueError(f"k_max={k_max} não pode alcançar n={len(X)}")
    if k_min < 2:
        raise ValueError("k_min deve ser >= 2")
    if n_bootstrap < 1:
        raise ValueError("n_bootstrap deve ser >= 1")

    linhas = []
    for k in range(k_min, k_max + 1):
        labels = AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(X)
        tamanhos = np.bincount(labels, minlength=k)
        ari = (
            _bootstrap_ari(X, k, n_bootstrap, semente)
            if k <= K_BOOTSTRAP_MAX
            else {
                "ARI_medio": np.nan, "ARI_mediano": np.nan, "ARI_minimo": np.nan,
                "ARI_p05": np.nan, "ARI_abaixo_0.4": np.nan,
            }
        )
        linhas.append({
            "k": k,
            "silhouette": float(silhouette_score(X, labels)),
            "menor_cluster": int(tamanhos.min()),
            "tamanhos": [int(t) for t in tamanhos],
            **ari,
        })

    return pd.DataFrame(linhas)


def escolher_k(
    tabela: pd.DataFrame,
    menor_cluster_min: int = MENOR_CLUSTER_MIN,
    ari_p05_min: float = ARI_P05_MIN,
) -> int:
    """Maior silhouette entre os k admissíveis (SP-5, critérios ex-ante)."""
    faltando = [c for c in ["k", "silhouette", "menor_cluster", "ARI_p05"]
                if c not in tabela.columns]
    if faltando:
        raise ValueError(f"tabela de k sem colunas obrigatórias: {faltando}")

    admissiveis = tabela[
        (tabela["menor_cluster"] >= menor_cluster_min)
        & (tabela["ARI_p05"] >= ari_p05_min)
    ]
    if admissiveis.empty:
        detalhe = ", ".join(
            f"k={int(r.k)} (menor={int(r.menor_cluster)}, "
            f"ARI_p05={r.ARI_p05:.3f})"
            for r in tabela.itertuples()
        )
        raise ValueError(
            "nenhum k admissível com "
            f"menor_cluster >= {menor_cluster_min} e ARI p05 >= {ari_p05_min}: "
            f"{detalhe}"
        )

    melhor = admissiveis.sort_values("silhouette", ascending=False).iloc[0]
    return int(melhor["k"])


def ajustar_clusters(X: np.ndarray, k: int) -> np.ndarray:
    """Rótulos de cluster (Ward) para o k escolhido."""
    from sklearn.cluster import AgglomerativeClustering

    X = np.asarray(X, dtype=float)
    if not 2 <= k < len(X):
        raise ValueError(f"k={k} inválido para n={len(X)}")
    return AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(X)


def resumir_perfis(base: pd.DataFrame, labels) -> pd.DataFrame:
    """Médias de cada cluster nas variáveis originais e nos desfechos."""
    obrigatorias = [
        "key", "vulnerabilidade_score", "zeis_ha", "area_km2",
        "casos_medios", "casos_por_km2", "incidencia_media_100k",
    ]
    faltando = [c for c in obrigatorias if c not in base.columns]
    if faltando:
        raise ValueError(f"base sem colunas para resumir perfis: {faltando}")

    labels = np.asarray(labels)
    if len(labels) != len(base):
        raise ValueError("rótulos e base têm tamanhos diferentes")

    df = base.copy()
    df["cluster"] = labels.astype(int)
    df["tem_zeis"] = df["zeis_ha"] > 0

    resumo = df.groupby("cluster", as_index=False).agg(
        n=("key", "size"),
        casos_medios=("casos_medios", "mean"),
        casos_por_km2=("casos_por_km2", "mean"),
        incidencia_media_100k=("incidencia_media_100k", "mean"),
        vulnerabilidade=("vulnerabilidade_score", "mean"),
        zeis_ha=("zeis_ha", "mean"),
        area_km2=("area_km2", "mean"),
        share_ZEIS=("tem_zeis", "mean"),
    )
    numericas = [
        "casos_medios", "casos_por_km2", "incidencia_media_100k",
        "vulnerabilidade", "zeis_ha", "area_km2", "share_ZEIS",
    ]
    resumo[numericas] = resumo[numericas].round(2)
    return resumo


def _rotulo_vulnerabilidade(score: float) -> str:
    for limite, rotulo in FAIXAS_VULNERABILIDADE:
        if score >= limite:
            return rotulo
    return ROTULO_VULNERABILIDADE_BAIXA


def _rotulo_area(area: float, referencia: float) -> str:
    return ROTULO_AREA_EXTENSA if area > referencia else ROTULO_AREA_COMPACTA


def nomear_perfis(resumo: pd.DataFrame, area_referencia: float) -> pd.DataFrame:
    """Nomes em linguagem de domínio + numeração estável dos perfis.

    A numeração segue a vulnerabilidade média decrescente (perfil 1 = mais
    ZEIS). ``area_referencia`` é a área mediana entre os perfis: "território
    extenso" é acima dela. As faixas vêm do proxy de vulnerabilidade do
    lookup e não devem ser lidas como risco final.
    """
    obrigatorias = ["cluster", "vulnerabilidade", "area_km2"]
    faltando = [c for c in obrigatorias if c not in resumo.columns]
    if faltando:
        raise ValueError(f"resumo de perfis sem colunas: {faltando}")
    if not np.isfinite(area_referencia) or area_referencia <= 0:
        raise ValueError("área de referência deve ser positiva")

    tabela = resumo.copy()
    tabela["_ordem"] = np.arange(len(tabela))
    tabela = tabela.sort_values(
        ["vulnerabilidade", "_ordem"], ascending=[False, True]
    ).reset_index(drop=True)
    tabela["perfil"] = np.arange(1, len(tabela) + 1)

    nomes = []
    for _, linha in tabela.iterrows():
        vulnerabilidade = _rotulo_vulnerabilidade(float(linha["vulnerabilidade"]))
        if vulnerabilidade == ROTULO_VULNERABILIDADE_BAIXA:
            complemento = _rotulo_area(float(linha["area_km2"]), area_referencia)
        elif vulnerabilidade == ROTULO_VULNERABILIDADE_RESIDUAL:
            complemento = ROTULO_INTERMEDIARIO
        else:
            complemento = _rotulo_area(float(linha["area_km2"]), area_referencia)
        nomes.append(f"{vulnerabilidade} / {complemento}")
    tabela["perfil_nome"] = [f"Perfil {p} — {n}" for p, n in zip(tabela["perfil"], nomes)]

    tabela = tabela.drop(columns="_ordem")
    colunas = ["cluster", "perfil", "perfil_nome"] + [
        c for c in tabela.columns if c not in {"cluster", "perfil", "perfil_nome"}
    ]
    return tabela[colunas].sort_values("perfil").reset_index(drop=True)


def perfilar(base: pd.DataFrame, labels) -> pd.DataFrame:
    """Resumo + nomes dos perfis.

    A referência de área é a mediana das áreas médias dos **perfis**: um
    perfil é "território extenso" quando é maior que o perfil mediano. Isso
    compara perfis entre si, não bairros isolados (a média do cluster e a área
    de um bairro não estão na mesma escala).
    """
    resumo = resumir_perfis(base, labels)
    return nomear_perfis(resumo, float(resumo["area_km2"].median()))


def aplicar_perfis(
    base: pd.DataFrame,
    labels,
    resumo: pd.DataFrame,
) -> pd.DataFrame:
    """Anexa ``cluster``, ``perfil`` e ``perfil_nome`` a cada bairro.

    O contrato de handoff da US30 é ``key``, ``cluster``, ``perfil`` e
    ``perfil_nome``.
    """
    faltando = [c for c in ["cluster", "perfil", "perfil_nome"] if c not in resumo.columns]
    if faltando:
        raise ValueError(f"resumo sem colunas do handoff: {faltando}")
    labels = np.asarray(labels)
    if len(labels) != len(base):
        raise ValueError("rótulos e base têm tamanhos diferentes")

    df = base.copy()
    df["cluster"] = labels.astype(int)
    saida = df.merge(
        resumo[["cluster", "perfil", "perfil_nome"]],
        on="cluster",
        how="left",
        validate="many_to_one",
    )
    if saida[["perfil", "perfil_nome"]].isna().any().any():
        raise ValueError("algum cluster ficou sem perfil após o merge")

    colunas = list(base.columns)
    return saida[colunas + ["cluster", "perfil", "perfil_nome"]].sort_values(
        "key"
    ).reset_index(drop=True)


def validar_externo(
    base: pd.DataFrame,
    labels,
    desfechos=DESFECHOS_VALIDACAO,
) -> pd.DataFrame:
    """Kruskal-Wallis dos desfechos entre os clusters (não circular).

    Se o p for alto, os perfis não se distinguem no desfecho: é um resultado
    válido e deve ser reportado, não escondido.
    """
    from scipy.stats import kruskal

    labels = np.asarray(labels)
    if len(labels) != len(base):
        raise ValueError("rótulos e base têm tamanhos diferentes")
    desfechos = list(desfechos)
    faltando = [c for c in desfechos if c not in base.columns]
    if faltando:
        raise ValueError(f"base sem desfechos de validação: {faltando}")

    grupos_unicos = sorted(set(labels.tolist()))
    if len(grupos_unicos) < 2:
        raise ValueError("a validação externa precisa de ao menos 2 clusters")
    if any((labels == grupo).sum() < 2 for grupo in grupos_unicos):
        raise ValueError("todo cluster precisa de ao menos 2 bairros para o teste")

    linhas = []
    for desfecho in desfechos:
        grupos = [base.loc[labels == grupo, desfecho].astype(float) for grupo in grupos_unicos]
        if any(grupo.isna().any() for grupo in grupos):
            raise ValueError(f"desfecho {desfecho} tem valor ausente")
        teste = kruskal(*grupos)
        linhas.append({
            "metrica": desfecho,
            "H": float(teste.statistic),
            "p": float(teste.pvalue),
            "n_minimo": int(min(len(grupo) for grupo in grupos)),
        })

    return pd.DataFrame(linhas)
