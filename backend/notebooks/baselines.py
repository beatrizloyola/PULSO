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
    """Mediana (p50) e p90 da incidência por (bairro, SE), só com o treino."""
    raise NotImplementedError


def prever_canal_endemico(treino: pd.DataFrame, teste: pd.DataFrame) -> np.ndarray:
    """Previsão do canal: incidência mediana do treino convertida em contagem."""
    raise NotImplementedError


def avaliar_baselines(
    painel: pd.DataFrame,
    anos_teste: list[int] | None = None,
    minimo_semanas_treino: int = gc.MINIMO_SEMANAS_TREINO,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Avalia persistência, sazonal ingênuo e canal endêmico no mesmo
    rolling-origin por temporada. Devolve (validacao, previsoes, recall)."""
    raise NotImplementedError


def _recall_precisao(temporada: int, baseline: str, observado_alto, previsto_alto) -> dict:
    """Recall/precisão de alto risco de um baseline em uma temporada."""
    raise NotImplementedError
