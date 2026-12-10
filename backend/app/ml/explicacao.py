"""US27 — top fatores por DS, traduzidos para termos do glossário.

Reusa a decomposição SHAP já exposta por `/prioridade/explicacao`
(`PulsoForecaster.explain`, `pred_contribs` do XGBoost) — não os coeficientes
do GLM/NB2 (US24), que não é o modelo servido e já perde da persistência em
todos os folds. Agrega por DS: a importância de uma feature no distrito é a
média de `|contribuição|` entre os bairros do DS; a direção é o sinal da
média (sem módulo) das mesmas contribuições.
"""
from __future__ import annotations

# feature do modelo (US25) -> termo em linguagem do produto, alinhado ao
# glossário (docs/glossario.md). Features sem verbete próprio (clima, IDH,
# vulnerabilidade, sinal espacial) ganham um aqui no mesmo PR que introduz a
# tradução (regra do glossário).
TRADUCAO_FEATURES: dict[str, str] = {
    "casos": "casos notificados nesta semana",
    "casos_lag1": "casos notificados 1 semana antes",
    "casos_lag2": "casos notificados 2 semanas antes",
    "casos_lag3": "casos notificados 3 semanas antes",
    "roll4_mean": "média de casos das últimas 4 semanas",
    "trend": "variação de casos em relação à semana anterior",
    "chuva_mm": "chuva desta semana",
    "chuva_lag2": "chuva acumulada 2 semanas antes",
    "chuva_lag4": "chuva acumulada 4 semanas antes",
    "chuva_roll4": "chuva acumulada nas últimas 4 semanas",
    "temp_media": "temperatura média do ar",
    "temp_max": "temperatura máxima do ar",
    "temp_roll4": "temperatura média das últimas 4 semanas",
    "sin_woy": "sazonalidade do ano (componente seno)",
    "cos_woy": "sazonalidade do ano (componente cosseno)",
    "vuln": "vulnerabilidade territorial (ZEIS)",
    "idh": "IDH do bairro (Atlas 2010)",
    "vizinhos_ds": "casos dos bairros vizinhos no mesmo DS",
}


def traduzir(feature: str) -> str:
    """Termo em linguagem do produto para uma feature; a própria feature se
    não houver tradução (nunca inventa um termo não registrado aqui)."""
    return TRADUCAO_FEATURES.get(feature, feature)


def top_fatores_ds(contribuicoes_por_bairro: list[list[dict]], k: int = 5) -> list[dict]:
    """Agrega as contribuições SHAP de cada bairro do DS (uma lista de
    `PulsoForecaster.explain()["contribuicoes"]` por bairro) nos top-k fatores
    do distrito, ordenados pela importância média (|contribuição|).
    """
    if not contribuicoes_por_bairro:
        raise ValueError("nenhuma contribuição para agregar por DS")

    acumulado: dict[str, list[float]] = {}
    for contribuicoes in contribuicoes_por_bairro:
        for item in contribuicoes:
            acumulado.setdefault(item["feature"], []).append(item["contribuicao"])

    linhas = []
    for feature, valores in acumulado.items():
        media = sum(valores) / len(valores)
        importancia = sum(abs(v) for v in valores) / len(valores)
        linhas.append({
            "feature": feature,
            "termo": traduzir(feature),
            "contribuicao_media": round(media, 4),
            "importancia_media": round(importancia, 4),
            "direcao": (
                "aumenta o risco" if media > 0
                else "reduz o risco" if media < 0
                else "neutro"
            ),
            "n_bairros": len(valores),
        })
    linhas.sort(key=lambda linha: linha["importancia_media"], reverse=True)
    return linhas[:k]
