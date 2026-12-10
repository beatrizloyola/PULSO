"""US26 — recall de alto risco (canal endêmico, US22) para o gate de promoção.

Reusa os limiares (p90) já aprovados do canal endêmico — não recalcula nada
novo: lê `backend/notebooks/saidas/us22_canal_endemico.csv` (nível bairro).
Os anos de referência da US22 (2017-2019, 2021-2023) não incluem o período de
teste do backtest do forecaster (2025, após `config.FORECAST_BACKTEST_CUTOFF`),
então reusar o limiar diretamente não tem vazamento aqui.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from app import config

CANAL_FILE = config.BASE_DIR / "notebooks" / "saidas" / "us22_canal_endemico.csv"


def carregar_limiares_bairro() -> pd.DataFrame:
    """(bairro_norm, semana) -> p90/população do canal endêmico (US22, nível bairro)."""
    if not CANAL_FILE.exists():
        raise FileNotFoundError(
            f"{CANAL_FILE} não existe. Rode antes:\n"
            "    cd backend && python scripts/gerar_canal_endemico.py"
        )
    df = pd.read_csv(CANAL_FILE)
    df = df[df["nivel"] == "bairro"][["chave", "semana", "p90", "populacao"]]
    df = df.rename(columns={"chave": "bairro_norm"})
    if df.duplicated(["bairro_norm", "semana"]).any():
        raise ValueError("limiares do canal endêmico têm (bairro, semana) duplicado")
    return df


def recall_alto_risco(
    test: pd.DataFrame, pred_col: str, truth_col: str,
    limiares: Optional[pd.DataFrame] = None,
) -> Optional[float]:
    """Recall de alto risco: fração das semanas observadas acima do p90 (US22)
    que `pred_col` também classifica acima do p90.

    `test` precisa de `bairro_norm`, `semana`, `truth_col` e `pred_col` (ambos
    em contagem de casos, mesma unidade). Devolve ``None`` quando não há
    semana de alto risco observada no teste — recall é indefinido, não uma
    reprovação (diferente de P@K: aqui é normal uma janela curta não ter
    nenhuma semana acima do p90).
    """
    limiares = limiares if limiares is not None else carregar_limiares_bairro()
    faltando = [c for c in ["bairro_norm", "semana"] if c not in test.columns]
    if faltando:
        raise ValueError(f"teste sem colunas para o limiar de alto risco: {faltando}")

    d = test.merge(limiares, on=["bairro_norm", "semana"], how="left", validate="many_to_one")
    if d["p90"].isna().any():
        raise ValueError("semana/bairro do teste sem limiar do canal endêmico (US22)")

    incidencia_obs = d[truth_col] / d["populacao"] * 100_000
    incidencia_pred = d[pred_col] / d["populacao"] * 100_000
    observado_alto = incidencia_obs > d["p90"]
    previsto_alto = incidencia_pred > d["p90"]

    n_alto = int(observado_alto.sum())
    if n_alto == 0:
        return None
    return round(float((observado_alto & previsto_alto).sum() / n_alto), 4)
