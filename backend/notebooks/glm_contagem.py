"""US24 — painel semanal e harness de validação temporal do GLM de contagem.

Método herdado do SP-2 e do SP-3:

- **alvo:** casos notificados (US04, não descartados) por bairro × semana;
- **features do SP-2:** ``chuva_lag2``, ``chuva_roll4``, ``temp_media``,
  ``sin_woy`` e ``cos_woy``, com as mesmas definições do painel de produção
  (``app/services/forecast_features.py``);
- **offset:** ``log(população)``. A população é o proxy 2010 do Atlas enquanto
  a US08 não chega;
- **validação:** rolling-origin **por temporada** (ano civil da SE): o modelo de
  cada fold treina só em temporadas anteriores e prevê a temporada seguinte;
- **baselines:** persistência (última semana) e sazonal-ingênuo (mesma semana do
  ano anterior), avaliados no mesmo teste.

Purga: o alvo é da **mesma semana** (nowcast explicativo, como no SP-2), então a
purga é treinar apenas semanas estritamente anteriores à temporada de teste. O
harness rejeita qualquer semana de treino que alcance o teste. Horizontes h > 0
são escopo da US26 e não entram aqui.

Contemporaneidade: ``temp_media`` e as chuvas descrevem a semana do alvo. O
modelo é interpretável e serve para explicar/nowcast, não para prever o ano
seguinte. O offset absorve o tamanho populacional.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import analise_bairro

FEATURES = ["chuva_lag2", "chuva_roll4", "temp_media", "sin_woy", "cos_woy"]
ALVO = "casos"
OFFSET = "log_populacao"
COLUNAS_MODELO = ["key", "semana", "casos", "populacao", OFFSET, *FEATURES]

MODELO_GLM = "glm_nb2"
BASELINE_PERSISTENCIA = "persistencia"
BASELINE_SAZONAL = "sazonal_ingenuo"
BASELINES = (BASELINE_PERSISTENCIA, BASELINE_SAZONAL)

# SP-3: treino mínimo de 39 semanas (≥ 1 temporada útil com falhas de chuva).
MINIMO_SEMANAS_TREINO = 39
# Janela do rolling-origin: primeira temporada é só treino.
PRIMEIRA_TEMPORADA = 2016


def adicionar_features(painel: pd.DataFrame) -> pd.DataFrame:
    """Lags/rolagens de chuva e sazonalidade (definições do painel de produção).

    - ``chuva_lag2 = chuva(t-2)``;
    - ``chuva_roll4 = soma de chuva(t-4..t-1)`` — não inclui a semana do alvo,
      igual a ``forecast_features``;
    - ``sin_woy``/``cos_woy`` = harmônicos do week-of-year com período 52.

    Todas usam apenas dados ≤ t; nenhuma olha para o futuro.
    """
    faltando = [c for c in ["key", "semana", "chuva_mm", "temp_media"] if c not in painel.columns]
    if faltando:
        raise ValueError(f"painel sem colunas para as features: {faltando}")
    if painel.duplicated(["key", "semana"]).any():
        raise ValueError("painel tem (bairro, semana) duplicado")

    df = painel.sort_values(["key", "semana"]).reset_index(drop=True)
    grupo = df.groupby("key", group_keys=False)
    df["chuva_lag2"] = grupo["chuva_mm"].shift(2)
    df["chuva_roll4"] = grupo["chuva_mm"].transform(
        lambda s: s.shift(1).rolling(4).sum()
    )
    woy = df["semana"] % 100
    df["sin_woy"] = np.sin(2 * np.pi * woy / 52)
    df["cos_woy"] = np.cos(2 * np.pi * woy / 52)
    return df


def adicionar_offset(painel: pd.DataFrame) -> pd.DataFrame:
    """Adiciona ``log_populacao`` como offset do GLM."""
    if "populacao" not in painel.columns:
        raise ValueError("painel sem a coluna populacao")
    if painel["populacao"].isna().any() or (painel["populacao"] <= 0).any():
        raise ValueError("população deve ser positiva e não nula")
    df = painel.copy()
    df[OFFSET] = np.log(df["populacao"].astype(float))
    return df


def carregar_painel_semanal(
    anos: list[int] | None = None,
    painel: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Painel bairro × semana com casos, clima, população e features do SP-2.

    ``painel`` default vem de :func:`analise_bairro.montar_painel_semanal`, que
    usa US04 + chuva por DS + temperatura + população proxy 2010. Passar o
    painel pronto permite testar a lógica sem tocar nos CSVs.
    """
    base = (
        analise_bairro.montar_painel_semanal(anos=anos)
        if painel is None
        else painel.copy()
    )
    obrigatorias = ["key", "semana", "casos", "populacao", "chuva_mm", "temp_media"]
    faltando = [c for c in obrigatorias if c not in base.columns]
    if faltando:
        raise ValueError(f"painel sem colunas obrigatórias: {faltando}")

    df = adicionar_features(base)
    df = adicionar_offset(df)
    df["ano"] = df["semana"] // 100
    df["temporada"] = df["ano"]
    return df.sort_values(["key", "semana"]).reset_index(drop=True)


def filtrar_completos(painel: pd.DataFrame) -> pd.DataFrame:
    """Linhas com alvo, features e offset completos (o resto não é modelável)."""
    faltando = [c for c in COLUNAS_MODELO if c not in painel.columns]
    if faltando:
        raise ValueError(f"painel sem colunas do modelo: {faltando}")
    if "ano" not in painel.columns:
        raise ValueError("painel sem a coluna ano")

    df = painel.dropna(subset=COLUNAS_MODELO).copy()
    if df.empty:
        raise ValueError("não há linha com alvo, features e offset completos")
    if (df["casos"] < 0).any():
        raise ValueError("alvo tem caso negativo")
    if not np.isfinite(df[FEATURES + [OFFSET]]).all().all():
        raise ValueError("features do modelo têm valor não finito")
    if not np.isfinite(df[ALVO]).all():
        raise ValueError("alvo tem valor não finito")

    return df.sort_values(["key", "semana"]).reset_index(drop=True)


def casos_observados(painel: pd.DataFrame) -> dict[tuple[str, int], float]:
    """Mapa ``(key, semana) → casos`` da série completa (baselines)."""
    faltando = [c for c in ["key", "semana", "casos"] if c not in painel.columns]
    if faltando:
        raise ValueError(f"painel sem colunas de casos: {faltando}")
    if painel.duplicated(["key", "semana"]).any():
        raise ValueError("painel tem (bairro, semana) duplicado")

    return {
        (linha.key, int(linha.semana)): float(linha.casos)
        for linha in painel[["key", "semana", "casos"]].itertuples()
    }


def _semanas_anteriores(semanas) -> dict[int, int]:
    """Mapa semana → semana epidemiológica imediatamente anterior."""
    ordenadas = sorted({int(s) for s in semanas})
    return {atual: anterior for anterior, atual in zip(ordenadas, ordenadas[1:])}


def prever_persistencia(
    casos: dict[tuple[str, int], float],
    teste: pd.DataFrame,
    anteriores: dict[int, int],
) -> np.ndarray:
    """Baseline: o caso da última semana observada do mesmo bairro."""
    chaves = zip(teste["key"], teste["semana"].map(anteriores))
    return np.array([casos.get((key, semana), np.nan) for key, semana in chaves], dtype=float)


def prever_sazonal_ingenuo(
    casos: dict[tuple[str, int], float],
    teste: pd.DataFrame,
) -> np.ndarray:
    """Baseline: o caso da mesma semana do ano anterior (``semana - 100``)."""
    chaves = zip(teste["key"], teste["semana"] - 100)
    return np.array([casos.get((key, semana), np.nan) for key, semana in chaves], dtype=float)


def folds_por_temporada(
    df: pd.DataFrame,
    anos_teste: list[int] | None = None,
    minimo_semanas_treino: int = MINIMO_SEMANAS_TREINO,
) -> pd.DataFrame:
    """Folds expandindo o treino temporada a temporada.

    Cada fold testa uma temporada inteira e treina só em temporadas anteriores.
    Temporadas com menos de ``minimo_semanas_treino`` semanas de treino não
    geram fold. A purga é garantida: a última semana de treino é sempre menor
    que a primeira de teste.
    """
    faltando = [c for c in ["semana", "temporada"] if c not in df.columns]
    if faltando:
        raise ValueError(f"tabela sem colunas para os folds: {faltando}")
    if minimo_semanas_treino < 1:
        raise ValueError("minimo_semanas_treino deve ser >= 1")

    temporadas_disponiveis = sorted(int(t) for t in df["temporada"].unique())
    candidatas = (
        sorted({int(a) for a in anos_teste})
        if anos_teste is not None
        else temporadas_disponiveis[1:]
    )
    fora = sorted(set(candidatas) - set(temporadas_disponiveis))
    if fora:
        raise ValueError(f"temporadas de teste sem dados: {fora}")

    linhas = []
    for temporada in candidatas:
        treino = df[df["temporada"] < temporada]
        teste = df[df["temporada"] == temporada]
        if treino.empty or teste.empty:
            continue
        semanas_treino = sorted(int(s) for s in treino["semana"].unique())
        semanas_teste = sorted(int(s) for s in teste["semana"].unique())
        if len(semanas_treino) < minimo_semanas_treino:
            continue
        if semanas_treino[-1] >= semanas_teste[0]:
            raise ValueError(
                f"vazamento no fold {temporada}: treino alcança {semanas_treino[-1]} "
                f"e teste começa em {semanas_teste[0]}"
            )
        linhas.append({
            "temporada": temporada,
            "semana_treino_min": semanas_treino[0],
            "semana_treino_max": semanas_treino[-1],
            "semana_teste_min": semanas_teste[0],
            "semana_teste_max": semanas_teste[-1],
            "n_semanas_treino": len(semanas_treino),
            "n_semanas_teste": len(semanas_teste),
            "n_treino": int(len(treino)),
            "n_teste": int(len(teste)),
        })

    resultado = pd.DataFrame(linhas)
    if resultado.empty:
        raise ValueError(
            f"nenhum fold com ao menos {minimo_semanas_treino} semanas de treino"
        )
    if resultado["temporada"].duplicated().any():
        raise ValueError("folds têm temporada duplicada")
    return resultado.reset_index(drop=True)


def metricas(observado, previsto) -> dict:
    """MAE, RMSE, viés e Spearman, ignorando pares com NaN."""
    observado = np.asarray(observado, dtype=float)
    previsto = np.asarray(previsto, dtype=float)
    if observado.shape != previsto.shape:
        raise ValueError("observado e previsto têm tamanhos diferentes")

    validos = np.isfinite(observado) & np.isfinite(previsto)
    n = int(validos.sum())
    if n == 0:
        return {
            "n_validos": 0, "mae": np.nan, "rmse": np.nan,
            "vies": np.nan, "spearman": np.nan,
        }

    obs = observado[validos]
    pred = previsto[validos]
    erro = pred - obs
    spearman = np.nan
    if n >= 2 and np.ptp(obs) > 0 and np.ptp(pred) > 0:
        spearman = float(pd.Series(obs).corr(pd.Series(pred), method="spearman"))

    return {
        "n_validos": n,
        "mae": float(np.mean(np.abs(erro))),
        "rmse": float(np.sqrt(np.mean(erro ** 2))),
        "vies": float(np.mean(erro)),
        "spearman": spearman,
    }


def _formatar_previsao(
    teste: pd.DataFrame, previsto, nome: str, tolerar_nan: bool = False
) -> np.ndarray:
    previsto = np.asarray(previsto, dtype=float)
    if previsto.shape != (len(teste),):
        raise ValueError(
            f"previsão de {nome!r} tem {previsto.shape[0]} valores para "
            f"{len(teste)} linhas de teste"
        )
    if tolerar_nan:
        # Baselines podem não ter a semana de referência; ``metricas`` ignora
        # os pares com NaN, então só rejeitamos infinito.
        if np.isinf(previsto).any():
            raise ValueError(f"previsão de {nome!r} tem valor infinito")
    elif not np.isfinite(previsto).all():
        raise ValueError(f"previsão de {nome!r} tem valor não finito")
    return np.clip(previsto, 0, None)


def avaliar_rolling_origin(
    painel: pd.DataFrame,
    ajustar_prever,
    df: pd.DataFrame | None = None,
    folds: pd.DataFrame | None = None,
    nome_modelo: str = MODELO_GLM,
    minimo_semanas_treino: int = MINIMO_SEMANAS_TREINO,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Avalia o modelo e os baselines no mesmo rolling-origin por temporada.

    ``ajustar_prever(treino, teste)`` deve devolver um vetor de previsões do
    tamanho de ``teste`` (um valor por bairro × semana). O harness não conhece
    a família do modelo: isso mantém o pacote de contagem (e o MLflow) fora
    daqui.

    Devolve ``(validacao, previsoes)``:

    - ``validacao``: uma linha por temporada × modelo, com MAE/RMSE/viés/
      Spearman e ``skill_vs_persistencia``;
    - ``previsoes``: uma linha por bairro × semana de teste, com o observado e
      as previsões do modelo e dos dois baselines.
    """
    if df is None:
        df = filtrar_completos(painel)
    if folds is None:
        folds = folds_por_temporada(df, minimo_semanas_treino=minimo_semanas_treino)

    faltando = [c for c in ["key", "semana", "temporada", ALVO] if c not in df.columns]
    if faltando:
        raise ValueError(f"tabela do modelo sem colunas: {faltando}")
    if nome_modelo in BASELINES:
        raise ValueError(f"nome de modelo reservado para baseline: {nome_modelo!r}")

    casos = casos_observados(painel)
    anteriores = _semanas_anteriores(painel["semana"])
    coluna_modelo = f"pred_{nome_modelo}"

    validacao: list[dict] = []
    previsoes: list[pd.DataFrame] = []
    for linha_fold in folds.itertuples():
        temporada = int(linha_fold.temporada)
        treino = df[df["temporada"] < temporada]
        teste = df[df["temporada"] == temporada].copy()
        if treino.empty or teste.empty:
            raise ValueError(f"fold {temporada} sem treino ou teste")
        if treino["semana"].max() >= teste["semana"].min():
            raise ValueError(f"fold {temporada} viola a purga")

        teste[coluna_modelo] = _formatar_previsao(
            teste, ajustar_prever(treino, teste), nome_modelo
        )
        teste[f"pred_{BASELINE_PERSISTENCIA}"] = _formatar_previsao(
            teste,
            prever_persistencia(casos, teste, anteriores),
            BASELINE_PERSISTENCIA,
            tolerar_nan=True,
        )
        teste[f"pred_{BASELINE_SAZONAL}"] = _formatar_previsao(
            teste,
            prever_sazonal_ingenuo(casos, teste),
            BASELINE_SAZONAL,
            tolerar_nan=True,
        )

        for modelo in [nome_modelo, *BASELINES]:
            resultados = metricas(teste[ALVO], teste[f"pred_{modelo}"])
            validacao.append({
                "temporada": temporada,
                "modelo": modelo,
                "n_treino": int(len(treino)),
                "n_teste": int(len(teste)),
                **resultados,
            })

        colunas = ["temporada", "key", "semana", ALVO, coluna_modelo] + [
            f"pred_{baseline}" for baseline in BASELINES
        ]
        previsoes.append(teste[colunas])

    validacao_df = pd.DataFrame(validacao)
    mae_persistencia = (
        validacao_df.loc[validacao_df["modelo"] == BASELINE_PERSISTENCIA]
        .set_index("temporada")["mae"]
    )
    validacao_df["skill_vs_persistencia"] = (
        validacao_df["mae"] / validacao_df["temporada"].map(mae_persistencia)
    )
    validacao_df = validacao_df[
        ["temporada", "modelo", "n_treino", "n_teste", "n_validos",
         "mae", "rmse", "vies", "spearman", "skill_vs_persistencia"]
    ]
    return validacao_df, pd.concat(previsoes, ignore_index=True)
