"""US39 — indicador de possível subnotificação por bairro.

Um bairro com poucos casos pode ter risco baixo de verdade ou casos que não
chegam ao SINAN. Este módulo separa três hipóteses:

- **H1 — rede privada:** bairro abaixo do esperado, com renda alta (IDH) ou
  muita notificação vinda de unidade não pública (CNES);
- **H2 — ilha cercada de casos:** bairro "baixo-alto" (LH) no LISA da US20 em
  várias temporadas e abaixo do esperado para os pares;
- **H3 — perfil parecido, poucos casos:** bairro persistentemente abaixo do
  esperado para o próprio DS e o próprio perfil (US21).

**Esperado.** NB2 com offset ``log(população)``, as features da US24 e efeitos
fixos de DS e de perfil (cluster da US21). Cada temporada é prevista por um
modelo treinado só nas anteriores (rolling-origin da US24). O esperado de cada
temporada é recalibrado pelo total observado dela (``ΣO/ΣE``): a razão passa a
medir o bairro **contra os pares na mesma temporada**, e não o erro de nível da
cidade num ano epidêmico.

**Suavização.** Bayes empírico gama-Poisson (Marshall, 1991) por temporada:
bairro pequeno com razão extrema encolhe para 1. ``prob_abaixo`` é
``P(θ < 1)`` na posterior.

**Sem vazamento.** A sinalização de uma temporada-alvo ``T`` usa apenas
evidência de temporadas ``< T`` (razões, LISA e notificações). O perfil da US21
usa só variáveis territoriais estáticas, e o IDH é de 2010.

Este módulo não importa ``statsmodels``/``scipy`` no topo: o CI de ML não
instala o ambiente de análise.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import glm_contagem

# Critério da temporada "abaixo dos pares": evidência estatística (P(θ<1)) e
# magnitude (no máximo metade do esperado). Com 0,8 o rótulo pegava 43 dos 94
# bairros: a distribuição das razões é assimétrica e metade fica abaixo de 1.
PROB_ABAIXO = 0.95
RAZAO_MAXIMA = 0.5
# H3: abaixo em pelo menos MIN_TEMPORADAS e na maioria (FRACAO_TEMPORADAS) das
# temporadas avaliadas. Os limiares são decisão do orientador.
MIN_TEMPORADAS = 3
FRACAO_TEMPORADAS = 0.6
MIN_TEMPORADAS_LH = 3
# H1: IDH ou fração de notificação não pública acima deste quantil dos bairros.
QUANTIL_H1 = 0.75
# A temporada 2017 é partida fria (48 semanas de treino; ver US24).
PRIMEIRA_TEMPORADA_TESTE = 2018

MODELO = "nb2_pares"
NATUREZA_PUBLICA = "publica"
NATUREZA_PRIVADA = "privada"
NATUREZA_SEM_FINS = "sem_fins_lucrativos"
# Natureza jurídica (CONCLA): empresa pública e sociedade de economia mista
# começam com 2, mas são administração indireta (ex.: EBSERH, HC-UFPE).
NATUREZAS_PUBLICAS_GRUPO_2 = {"2011", "2038"}
# Atraso acima de um ano é erro de digitação da data de sintomas (SP-3).
ATRASO_MAXIMO_DIAS = 365

COLUNAS_NOTIFICACAO = [
    "key", "temporada", "cnes", "descartado", "criterio", "hospitalizacao",
    "atraso_dias",
]
LEITURA_H1 = "possível notificação baixa da rede privada"
LEITURA_ACESSO = "possível falha de acesso ou de vigilância"


def classificar_natureza(codigo) -> str | None:
    """Classifica a natureza jurídica do CNES em pública, privada ou sem fins.

    ``1xxx`` é administração pública; ``2011``/``2038`` são empresa pública e
    sociedade de economia mista; o resto de ``2xxx`` e ``4xxx`` (pessoa física)
    é privado; ``3xxx`` é entidade sem fins lucrativos (filantrópicas).
    """
    if codigo is None or (isinstance(codigo, float) and np.isnan(codigo)):
        return None
    texto = str(codigo).strip().split(".")[0].zfill(4)
    if not texto.isdigit() or texto == "0000":
        return None
    if texto[0] == "1" or texto in NATUREZAS_PUBLICAS_GRUPO_2:
        return NATUREZA_PUBLICA
    if texto[0] in {"2", "4"}:
        return NATUREZA_PRIVADA
    if texto[0] == "3":
        return NATUREZA_SEM_FINS
    return None


def _exigir(df: pd.DataFrame, colunas: list[str], contexto: str) -> None:
    faltando = [c for c in colunas if c not in df.columns]
    if faltando:
        raise ValueError(f"{contexto} sem colunas: {faltando}")


# --------------------------------------------------------------------------
# Esperado pelos pares (NB2 + DS + perfil)
# --------------------------------------------------------------------------

def adicionar_pares(painel: pd.DataFrame, perfis: pd.DataFrame) -> pd.DataFrame:
    """Junta o ``cluster`` da US21 ao painel (chave ``key``)."""
    _exigir(painel, ["key", "ds"], "painel")
    _exigir(perfis, ["key", "cluster"], "perfis")
    if perfis["key"].duplicated().any():
        raise ValueError("perfis têm bairro duplicado")
    df = painel.merge(perfis[["key", "cluster"]], on="key", how="left", validate="many_to_one")
    if df["cluster"].isna().any():
        faltando = sorted(df.loc[df["cluster"].isna(), "key"].unique())
        raise ValueError(f"bairros sem perfil da US21: {faltando}")
    df["cluster"] = df["cluster"].astype(int)
    df["ds"] = df["ds"].astype(str)
    return df


def _matriz_pares(df: pd.DataFrame, categorias: dict[str, list]) -> pd.DataFrame:
    """Features da US24 + dummies de DS e de perfil com categorias fixas.

    As categorias vêm do painel inteiro para treino e teste terem as mesmas
    colunas; a primeira de cada fator é a referência.
    """
    partes = [df[glm_contagem.FEATURES].astype(float)]
    for coluna, valores in categorias.items():
        fator = pd.Categorical(df[coluna], categories=valores)
        if pd.isna(fator).any():
            raise ValueError(f"{coluna} com categoria fora do painel")
        dummies = pd.get_dummies(fator, prefix=coluna, drop_first=True, dtype=float)
        dummies.index = df.index
        partes.append(dummies)
    X = pd.concat(partes, axis=1)
    X.insert(0, "const", 1.0)
    return X


def ajustar_prever_pares(categorias: dict[str, list], maxiter: int = 300):
    """Função ``(treino, teste) -> previsão`` para o harness da US24."""

    def _funcao(treino: pd.DataFrame, teste: pd.DataFrame) -> np.ndarray:
        import warnings

        import statsmodels.api as sm

        X_treino = _matriz_pares(treino, categorias)
        # Fator sem nenhuma linha no treino não é identificável: sai do modelo
        # e o bairro herda a referência.
        X_treino = X_treino.loc[:, (X_treino != 0).any(axis=0)]
        # Padroniza as features contínuas com média e desvio do treino. O modelo
        # é o mesmo (há intercepto), mas o BFGS deixa de perder precisão com a
        # chuva em mm ao lado de dummies; sem isso, folds diferentes falham
        # conforme o offset.
        media = X_treino[glm_contagem.FEATURES].mean()
        desvio = X_treino[glm_contagem.FEATURES].std().replace(0, 1.0)
        X_treino[glm_contagem.FEATURES] = (X_treino[glm_contagem.FEATURES] - media) / desvio
        y = treino[glm_contagem.ALVO].astype(float)
        offset = treino[glm_contagem.OFFSET].astype(float)
        # BFGS partindo do ajuste Poisson.
        poisson = sm.GLM(y, X_treino, family=sm.families.Poisson(), offset=offset).fit()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            with np.errstate(all="ignore"):
                resultado = sm.NegativeBinomial(y, X_treino, offset=offset).fit(
                    start_params=np.append(poisson.params.to_numpy(), 1.0),
                    method="bfgs", disp=0, maxiter=maxiter,
                )
        if not bool(resultado.mle_retvals.get("converged", True)):
            raise RuntimeError("NB2 dos pares não convergiu")
        X_teste = _matriz_pares(teste, categorias)[X_treino.columns]
        X_teste[glm_contagem.FEATURES] = (X_teste[glm_contagem.FEATURES] - media) / desvio
        return np.asarray(
            resultado.predict(X_teste, offset=teste[glm_contagem.OFFSET].astype(float)),
            dtype=float,
        )

    return _funcao


def esperado_por_temporada(
    painel: pd.DataFrame,
    anos_teste: list[int] | None = None,
    ajustar_prever=None,
) -> pd.DataFrame:
    """Observado e esperado (fora da amostra) por bairro × temporada.

    ``painel`` precisa ter as colunas do GLM da US24 mais ``ds`` e ``cluster``.
    O esperado de cada temporada vem de um modelo treinado só nas anteriores.
    """
    _exigir(painel, ["ds", "cluster"], "painel")
    df = glm_contagem.filtrar_completos(painel)
    if anos_teste is None:
        anos_teste = sorted(
            t for t in df["temporada"].unique() if t >= PRIMEIRA_TEMPORADA_TESTE
        )
    folds = glm_contagem.folds_por_temporada(df, anos_teste=anos_teste)
    if ajustar_prever is None:
        categorias = {
            "ds": sorted(df["ds"].unique()),
            "cluster": sorted(df["cluster"].unique()),
        }
        ajustar_prever = ajustar_prever_pares(categorias)
    _, previsoes = glm_contagem.avaliar_rolling_origin(
        painel, ajustar_prever, df=df, folds=folds, nome_modelo=MODELO
    )
    return (
        previsoes.groupby(["key", "temporada"], as_index=False)
        .agg(
            observado=(glm_contagem.ALVO, "sum"),
            esperado=(f"pred_{MODELO}", "sum"),
            n_semanas=("semana", "nunique"),
        )
        .sort_values(["temporada", "key"])
        .reset_index(drop=True)
    )


# --------------------------------------------------------------------------
# Razão observado/esperado suavizada
# --------------------------------------------------------------------------

def _priori_gama(observado: np.ndarray, esperado: np.ndarray) -> tuple[float, float]:
    """Priori gama da razão por momentos (Marshall, 1991).

    Devolve ``(forma, taxa)``. Sem variabilidade além da de Poisson, a
    variância da priori vai a um piso pequeno: o encolhimento é quase total.
    """
    media = observado.sum() / esperado.sum()
    razao = observado / esperado
    variancia = (esperado * (razao - media) ** 2).sum() / esperado.sum() - media / esperado.mean()
    variancia = max(variancia, 1e-6 * media ** 2)
    return media ** 2 / variancia, media / variancia


def suavizar_razao(oe: pd.DataFrame) -> pd.DataFrame:
    """Recalibra o esperado por temporada e aplica Bayes empírico gama-Poisson.

    Colunas adicionadas: ``esperado_pares`` (esperado × ΣO/ΣE da temporada),
    ``razao_bruta``, ``razao_eb`` (média da posterior), ``prob_abaixo``
    (``P(θ < 1)``) e ``abaixo`` (``prob_abaixo ≥ PROB_ABAIXO`` e
    ``razao_eb ≤ RAZAO_MAXIMA``).
    """
    from scipy import stats

    _exigir(oe, ["key", "temporada", "observado", "esperado"], "observado/esperado")
    if (oe["esperado"] <= 0).any() or oe["esperado"].isna().any():
        raise ValueError("esperado deve ser positivo")
    if (oe["observado"] < 0).any():
        raise ValueError("observado negativo")

    partes = []
    for _, grupo in oe.groupby("temporada", sort=True):
        g = grupo.copy()
        total_obs = float(g["observado"].sum())
        if total_obs == 0:
            raise ValueError(f"temporada {int(g['temporada'].iloc[0])} sem casos")
        g["esperado_pares"] = g["esperado"] * total_obs / float(g["esperado"].sum())
        obs = g["observado"].to_numpy(float)
        esp = g["esperado_pares"].to_numpy(float)
        forma, taxa = _priori_gama(obs, esp)
        forma_post, taxa_post = forma + obs, taxa + esp
        g["razao_bruta"] = obs / esp
        g["razao_eb"] = forma_post / taxa_post
        g["prob_abaixo"] = stats.gamma.cdf(1.0, a=forma_post, scale=1.0 / taxa_post)
        partes.append(g)
    resultado = pd.concat(partes, ignore_index=True)
    resultado["abaixo"] = (
        (resultado["prob_abaixo"] >= PROB_ABAIXO)
        & (resultado["razao_eb"] <= RAZAO_MAXIMA)
    )
    return resultado


# --------------------------------------------------------------------------
# Indicadores da notificação (CNES, critério, internação, atraso)
# --------------------------------------------------------------------------

def indicadores_notificacao(notificacoes: pd.DataFrame, cnes: pd.DataFrame) -> pd.DataFrame:
    """Indicadores por bairro × temporada a partir das notificações brutas.

    ``notificacoes`` tem uma linha por notificação de residente do Recife, com
    as colunas de :data:`COLUNAS_NOTIFICACAO`; ``cnes`` tem ``cnes`` e
    ``natureza``. A rede usa todas as notificações (onde a pessoa buscou
    atendimento); os demais indicadores usam só as não descartadas.
    """
    _exigir(notificacoes, COLUNAS_NOTIFICACAO, "notificações")
    _exigir(cnes, ["cnes", "natureza"], "CNES")
    if cnes["cnes"].duplicated().any():
        raise ValueError("CNES duplicado no cadastro")

    df = notificacoes.merge(cnes[["cnes", "natureza"]], on="cnes", how="left")
    validas = ~df["descartado"].astype(bool)
    criterio_inf = validas & df["criterio"].isin([1, 2])
    hosp_inf = validas & df["hospitalizacao"].isin([1, 2])
    atraso_ok = validas & df["atraso_dias"].between(0, ATRASO_MAXIMO_DIAS)
    natureza_inf = df["natureza"].notna()

    base = df.assign(
        _validas=validas,
        _natureza_inf=natureza_inf,
        _nao_publica=natureza_inf & (df["natureza"] != NATUREZA_PUBLICA),
        _privada=df["natureza"] == NATUREZA_PRIVADA,
        _criterio_inf=criterio_inf,
        _lab=criterio_inf & (df["criterio"] == 1),
        _hosp_inf=hosp_inf,
        _hosp=hosp_inf & (df["hospitalizacao"] == 1),
        _atraso=df["atraso_dias"].where(atraso_ok),
    )
    agregado = base.groupby(["key", "temporada"], as_index=False).agg(
        notificacoes=("descartado", "size"),
        nao_descartadas=("_validas", "sum"),
        com_natureza=("_natureza_inf", "sum"),
        nao_publicas=("_nao_publica", "sum"),
        privadas=("_privada", "sum"),
        criterio_informado=("_criterio_inf", "sum"),
        confirmadas_lab=("_lab", "sum"),
        hosp_informada=("_hosp_inf", "sum"),
        hospitalizadas=("_hosp", "sum"),
        atraso_mediano_dias=("_atraso", "median"),
    )

    def _fracao(num: str, den: str) -> pd.Series:
        return agregado[num] / agregado[den].where(agregado[den] > 0)

    agregado["frac_descartada"] = 1 - _fracao("nao_descartadas", "notificacoes")
    agregado["frac_rede_nao_publica"] = _fracao("nao_publicas", "com_natureza")
    agregado["frac_rede_privada"] = _fracao("privadas", "com_natureza")
    agregado["frac_confirmacao_lab"] = _fracao("confirmadas_lab", "criterio_informado")
    agregado["frac_hospitalizada"] = _fracao("hospitalizadas", "hosp_informada")
    agregado["cobertura_cnes"] = _fracao("com_natureza", "notificacoes")
    return agregado.sort_values(["temporada", "key"]).reset_index(drop=True)


# --------------------------------------------------------------------------
# Sinalização walk-forward
# --------------------------------------------------------------------------

def _media_ponderada(df: pd.DataFrame, valor: str, peso: str) -> pd.Series:
    validos = df[valor].notna() & (df[peso] > 0)
    d = df[validos]
    soma = (d[valor] * d[peso]).groupby(d["key"]).sum()
    return soma / d[peso].groupby(d["key"]).sum()


def sinalizar(
    razoes: pd.DataFrame,
    bairros: pd.DataFrame,
    lisa: pd.DataFrame,
    notificacao: pd.DataFrame,
    temporadas_alvo: list[int],
    min_temporadas: int = MIN_TEMPORADAS,
    fracao_temporadas: float = FRACAO_TEMPORADAS,
    min_temporadas_lh: int = MIN_TEMPORADAS_LH,
    quantil_h1: float = QUANTIL_H1,
) -> pd.DataFrame:
    """Rótulo de possível subnotificação por bairro × temporada-alvo.

    Para cada temporada-alvo ``T``, só entra evidência de temporadas ``< T``:

    - ``H3``: ``abaixo`` em pelo menos ``min_temporadas`` temporadas **e** em
      pelo menos ``fracao_temporadas`` das temporadas avaliadas;
    - ``H2``: LISA ``LH`` em pelo menos ``min_temporadas_lh`` temporadas e
      razão suavizada mediana < 1 (abaixo dos pares, não só cercado de casos);
    - ``H1``: ``H3`` e (IDH ou fração de notificação não pública acima do
      quantil ``quantil_h1`` dos bairros na mesma janela).

    ``bairros`` traz ``key``, ``bairro``, ``ds``, ``cluster``, ``perfil_nome``
    e ``idh`` (estáticos). ``lisa`` traz ``key``, ``temporada`` e ``cluster``
    (quadrante da US20).
    """
    _exigir(razoes, ["key", "temporada", "razao_eb", "abaixo"], "razões")
    _exigir(bairros, ["key", "bairro", "ds", "cluster", "perfil_nome", "idh"], "bairros")
    _exigir(lisa, ["key", "temporada", "cluster"], "LISA")
    _exigir(notificacao, ["key", "temporada", "frac_rede_nao_publica", "com_natureza"], "notificação")
    if min_temporadas < 1 or min_temporadas_lh < 1:
        raise ValueError("mínimos de temporadas devem ser >= 1")
    if not 0 < quantil_h1 < 1 or not 0 < fracao_temporadas <= 1:
        raise ValueError("quantil_h1 deve estar em (0, 1) e fracao_temporadas em (0, 1]")

    base = bairros[["key", "bairro", "ds", "cluster", "perfil_nome", "idh"]].set_index("key")
    corte_idh = float(base["idh"].quantile(quantil_h1))
    linhas = []
    for alvo in sorted({int(t) for t in temporadas_alvo}):
        r = razoes[razoes["temporada"] < alvo]
        l = lisa[lisa["temporada"] < alvo]
        n = notificacao[notificacao["temporada"] < alvo]
        janela = pd.DataFrame(index=base.index)
        janela["temporada_alvo"] = alvo
        janela["temporadas_avaliadas"] = r.groupby("key")["temporada"].nunique()
        janela["temporadas_abaixo"] = r.groupby("key")["abaixo"].sum()
        janela["razao_eb_mediana"] = r.groupby("key")["razao_eb"].median()
        janela["temporadas_lh"] = (l["cluster"] == "LH").groupby(l["key"]).sum()
        janela["frac_rede_nao_publica"] = _media_ponderada(n, "frac_rede_nao_publica", "com_natureza")
        janela[["temporadas_avaliadas", "temporadas_abaixo", "temporadas_lh"]] = (
            janela[["temporadas_avaliadas", "temporadas_abaixo", "temporadas_lh"]]
            .fillna(0).astype(int)
        )
        janela = janela.join(base)

        corte_rede = janela["frac_rede_nao_publica"].quantile(quantil_h1)
        exigidas = np.maximum(
            min_temporadas, np.ceil(fracao_temporadas * janela["temporadas_avaliadas"])
        )
        janela["h3_perfil_parecido"] = janela["temporadas_abaixo"] >= exigidas
        janela["h2_ilha"] = (
            (janela["temporadas_lh"] >= min_temporadas_lh)
            & (janela["razao_eb_mediana"] < 1)
        )
        # Estritamente acima do quantil: com valores empatados ninguém se
        # destaca e ninguém deve virar H1.
        renda_alta = janela["idh"] > corte_idh
        rede_alta = janela["frac_rede_nao_publica"] > corte_rede
        janela["h1_rede_privada"] = janela["h3_perfil_parecido"] & (renda_alta | rede_alta)
        janela["corte_idh"] = corte_idh
        janela["corte_rede_nao_publica"] = corte_rede
        linhas.append(janela.reset_index())

    resultado = pd.concat(linhas, ignore_index=True)
    flags = {"H1": "h1_rede_privada", "H2": "h2_ilha", "H3": "h3_perfil_parecido"}
    resultado["hipoteses"] = resultado.apply(
        lambda x: ";".join(nome for nome, col in flags.items() if x[col]), axis=1
    )
    resultado["possivel_subnotificacao"] = resultado["hipoteses"] != ""
    resultado["leitura"] = np.select(
        [resultado["h1_rede_privada"], resultado["possivel_subnotificacao"]],
        [LEITURA_H1, LEITURA_ACESSO],
        default="",
    )
    return resultado.sort_values(["temporada_alvo", "key"]).reset_index(drop=True)


def testar_associacoes(razoes: pd.DataFrame, bairros: pd.DataFrame, notificacao: pd.DataFrame) -> pd.DataFrame:
    """Spearman entre a razão suavizada média do bairro e os fatores de H1.

    Testa se bairros abaixo dos pares têm renda mais alta (IDH) e mais
    notificação não pública, e se têm internação proporcionalmente maior
    (sinal de que faltam os casos leves).
    """
    from scipy import stats

    razao = razoes.groupby("key")["razao_eb"].mean().rename("razao_eb_media")
    fatores = {
        "idh": bairros.set_index("key")["idh"],
        "frac_rede_nao_publica": _media_ponderada(notificacao, "frac_rede_nao_publica", "com_natureza"),
        "frac_hospitalizada": _media_ponderada(notificacao, "frac_hospitalizada", "hosp_informada"),
        "frac_confirmacao_lab": _media_ponderada(notificacao, "frac_confirmacao_lab", "criterio_informado"),
        "atraso_mediano_dias": _media_ponderada(notificacao, "atraso_mediano_dias", "nao_descartadas"),
    }
    linhas = []
    for nome, serie in fatores.items():
        par = pd.concat([razao, serie.rename(nome)], axis=1).dropna()
        rho, p = stats.spearmanr(par["razao_eb_media"], par[nome])
        linhas.append({"fator": nome, "n_bairros": len(par), "spearman": float(rho), "p_valor": float(p)})
    return pd.DataFrame(linhas)
