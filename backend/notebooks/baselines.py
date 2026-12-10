"""US23 — baselines avaliados com o mesmo esquema de validação do US24/SP-3:
persistência, sazonal ingênuo e canal endêmico (US22).

Reaproveita o harness de rolling-origin por temporada de ``glm_contagem``
(``folds_por_temporada``, ``prever_persistencia``, ``prever_sazonal_ingenuo``,
``metricas``) e adiciona o baseline do canal endêmico: a mediana de
incidência do treino por (bairro, semana epidemiológica) vira a previsão de
contagem, e o p90 do treino vira o limiar de "alto risco" usado para medir
recall/precisão por fold.

O canal endêmico (US22) é critério de alerta, não previsão de contagem — ver
``docs/spikes/US22-canal-endemico.md``. Aqui ele entra como previsão pontual
(mediana) e como classificador de alto risco (p90), ambos calculados só com
o treino de cada fold (não os anos de referência fixos da US22), para caber
na mesma purga do rolling-origin.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import glm_contagem as gc

BASELINE_CANAL = "canal_endemico"
BASELINES_US23 = (gc.BASELINE_PERSISTENCIA, gc.BASELINE_SAZONAL, BASELINE_CANAL)


def limiares_canal_treino(treino: pd.DataFrame) -> pd.DataFrame:
    """Mediana (p50, previsão) e p90 (limiar de alto risco) da incidência
    por (bairro, semana epidemiológica), calculados só no treino do fold."""
    faltando = [c for c in ["key", "semana", "incidencia_100k"] if c not in treino.columns]
    if faltando:
        raise ValueError(f"treino sem colunas para limiares do canal: {faltando}")
    if treino.empty:
        raise ValueError("treino vazio não tem limiar de canal endêmico")

    df = treino.copy()
    df["se"] = df["semana"] % 100
    limiares = df.groupby(["key", "se"], as_index=False).agg(
        p50=("incidencia_100k", "median"),
        p90=("incidencia_100k", lambda s: float(s.quantile(0.90))),
    )
    limiares.attrs["p50_global"] = float(df["incidencia_100k"].median())
    limiares.attrs["p90_global"] = float(df["incidencia_100k"].quantile(0.90))
    return limiares


def prever_canal_endemico(treino: pd.DataFrame, teste: pd.DataFrame) -> np.ndarray:
    """Previsão do canal: incidência mediana do treino (bairro × SE) convertida
    em contagem pela população do teste. Sem histórico na SE (equivalente ao
    `historico_insuficiente` da US22), usa a mediana global do treino."""
    faltando = [c for c in ["key", "semana", "populacao"] if c not in teste.columns]
    if faltando:
        raise ValueError(f"teste sem colunas para previsão do canal: {faltando}")

    limiares = limiares_canal_treino(treino)
    t = teste.copy()
    t["se"] = t["semana"] % 100
    t = t.merge(limiares[["key", "se", "p50"]], on=["key", "se"], how="left")
    t["p50"] = t["p50"].fillna(limiares.attrs["p50_global"])
    return (t["p50"].to_numpy() * t["populacao"].to_numpy() / 100_000)


def _limiar_p90(treino: pd.DataFrame, teste: pd.DataFrame) -> np.ndarray:
    """p90 do treino (bairro × SE) aplicado ao teste, para o rótulo de alto risco."""
    limiares = limiares_canal_treino(treino)
    t = teste.copy()
    t["se"] = t["semana"] % 100
    t = t.merge(limiares[["key", "se", "p90"]], on=["key", "se"], how="left")
    t["p90"] = t["p90"].fillna(limiares.attrs["p90_global"])
    return t["p90"].to_numpy()


def avaliar_baselines(
    painel: pd.DataFrame,
    anos_teste: list[int] | None = None,
    minimo_semanas_treino: int = gc.MINIMO_SEMANAS_TREINO,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Avalia persistência, sazonal ingênuo e canal endêmico no mesmo
    rolling-origin por temporada (mesmo esquema do US24/SP-3).

    Devolve ``(validacao, previsoes, recall)``:

    - ``validacao``: MAE/RMSE/viés/Spearman/skill por temporada × baseline;
    - ``previsoes``: observado + previsão dos três baselines por bairro × semana;
    - ``recall``: recall/precisão de "alto risco" (incidência > p90 do treino)
      por temporada × baseline, usando o mesmo p90 para rotular o observado e
      cada previsão — alimenta o gate da US26.
    """
    df = gc.filtrar_completos(painel)
    folds = gc.folds_por_temporada(
        df, anos_teste=anos_teste, minimo_semanas_treino=minimo_semanas_treino
    )
    casos = gc.casos_observados(painel)
    anteriores = gc._semanas_anteriores(painel["semana"])

    validacao: list[dict] = []
    previsoes: list[pd.DataFrame] = []
    recall: list[dict] = []
    for linha_fold in folds.itertuples():
        temporada = int(linha_fold.temporada)
        treino = df[df["temporada"] < temporada]
        teste = df[df["temporada"] == temporada].copy()
        if treino.empty or teste.empty:
            raise ValueError(f"fold {temporada} sem treino ou teste")

        teste[f"pred_{gc.BASELINE_PERSISTENCIA}"] = gc._formatar_previsao(
            teste,
            gc.prever_persistencia(casos, teste, anteriores),
            gc.BASELINE_PERSISTENCIA,
            tolerar_nan=True,
        )
        teste[f"pred_{gc.BASELINE_SAZONAL}"] = gc._formatar_previsao(
            teste,
            gc.prever_sazonal_ingenuo(casos, teste),
            gc.BASELINE_SAZONAL,
            tolerar_nan=True,
        )
        teste[f"pred_{BASELINE_CANAL}"] = gc._formatar_previsao(
            teste, prever_canal_endemico(treino, teste), BASELINE_CANAL
        )

        p90 = _limiar_p90(treino, teste)
        observado_alto = teste["incidencia_100k"].to_numpy() > p90
        for baseline in BASELINES_US23:
            pred_contagem = teste[f"pred_{baseline}"].to_numpy()
            pred_incidencia = pred_contagem / teste["populacao"].to_numpy() * 100_000
            previsto_alto = pred_incidencia > p90
            recall.append(_recall_precisao(temporada, baseline, observado_alto, previsto_alto))

        for baseline in BASELINES_US23:
            resultados = gc.metricas(teste[gc.ALVO], teste[f"pred_{baseline}"])
            validacao.append({
                "temporada": temporada,
                "modelo": baseline,
                "n_treino": int(len(treino)),
                "n_teste": int(len(teste)),
                **resultados,
            })

        colunas = ["temporada", "key", "semana", gc.ALVO] + [
            f"pred_{baseline}" for baseline in BASELINES_US23
        ]
        previsoes.append(teste[colunas])

    validacao_df = pd.DataFrame(validacao)
    mae_persistencia = (
        validacao_df.loc[validacao_df["modelo"] == gc.BASELINE_PERSISTENCIA]
        .set_index("temporada")["mae"]
    )
    validacao_df["skill_vs_persistencia"] = (
        validacao_df["mae"] / validacao_df["temporada"].map(mae_persistencia)
    )
    validacao_df = validacao_df[
        ["temporada", "modelo", "n_treino", "n_teste", "n_validos",
         "mae", "rmse", "vies", "spearman", "skill_vs_persistencia"]
    ]
    previsoes_df = pd.concat(previsoes, ignore_index=True)
    recall_df = pd.DataFrame(recall)
    return validacao_df, previsoes_df, recall_df


def _recall_precisao(temporada: int, baseline: str, observado_alto, previsto_alto) -> dict:
    """Recall/precisão de alto risco de um baseline em uma temporada."""
    observado_alto = np.asarray(observado_alto, dtype=bool)
    previsto_alto = np.asarray(previsto_alto, dtype=bool)
    if observado_alto.shape != previsto_alto.shape:
        raise ValueError("observado e previsto de alto risco têm tamanhos diferentes")

    tp = int(np.sum(observado_alto & previsto_alto))
    fn = int(np.sum(observado_alto & ~previsto_alto))
    fp = int(np.sum(~observado_alto & previsto_alto))
    n_alto = int(observado_alto.sum())
    return {
        "temporada": temporada,
        "modelo": baseline,
        "n_alto_observado": n_alto,
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "recall": tp / n_alto if n_alto else np.nan,
        "precisao": tp / (tp + fp) if (tp + fp) else np.nan,
    }
