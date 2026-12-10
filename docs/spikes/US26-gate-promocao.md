# US26 — Validação temporal e gate de promoção

**Sprint · Must · Squad Inteligência · 10/12/2026**
**Status:** concluído · **Script:** [`backend/scripts/export_model.py`](../../backend/scripts/export_model.py)

## Pergunta

O gate de promoção (`export_model.py`) passa a exigir também recall de alto
risco ≥ baseline (persistência), além de MAE e P@K; CI (`ml.yml`) roda o novo
gate; rolling-origin por temporada mantido/documentado.

## Método — recall de alto risco (US22 reusado, sem vazamento)

"Alto risco" usa o canal endêmico já aprovado na US22 (p90 da incidência
semanal, por bairro, pelos anos de referência 2017-2019/2021-2023) — não um
método novo. Isso é possível sem vazamento aqui porque **os anos de
referência da US22 não incluem 2024-2025**, e o backtest do forecaster testa
justamente nas semanas de 2025 (depois do corte
`config.FORECAST_BACKTEST_CUTOFF`). Reusa o artefato já commitado
`backend/notebooks/saidas/us22_canal_endemico.csv` (nível bairro) — não
recalcula limiar nenhum.

[`app/ml/alto_risco.py`](../../backend/app/ml/alto_risco.py):

- `carregar_limiares_bairro()`: `(bairro_norm, semana) → (p90, população)`.
- `recall_alto_risco(test, pred_col, truth_col)`: incidência = contagem /
  população × 100.000; observado "alto" se incidência observada > p90;
  previsto "alto" se incidência prevista > p90; recall = TP / (observado
  "alto"). Devolve `None` quando não há semana de alto risco observada no
  teste do horizonte — **indefinido, não é reprovação** (diferente do P@K:
  numa janela de backtest de ~13 semanas é normal não ter nenhuma semana
  acima do p90 em algum horizonte; tratar isso como falha reprovaria o gate
  por falta de dado, não por o modelo ser pior).

Integrado em `train_forecast.py` (calcula `recall_alto_risco_xgb` e
`recall_alto_risco_persistencia` por horizonte, loga no MLflow) e no gate de
`export_model.py` (reprova se `recall_xgb < recall_persistencia`, quando
ambos estão definidos).

## Resultado (backtest out-of-time, corte 2025-SE20)

| Horizonte | MAE XGB | MAE persist. | P@10 XGB | P@10 persist. | Recall alto risco XGB | Recall alto risco persist. |
|---|---:|---:|---:|---:|---:|---:|
| h1 | 1,2358 | 1,4269 | 0,6548 | 0,5935 | **0,8309** | 0,6683 |
| h2 | 1,2948 | 1,5298 | 0,6467 | 0,5900 | **0,7660** | 0,6267 |
| h3 | 1,3861 | 1,5847 | 0,6207 | 0,5241 | **0,7159** | 0,6322 |
| h4 | 1,3972 | 1,6383 | 0,6000 | 0,5357 | **0,6851** | 0,6045 |

**Gate: aprovado** nos 4 horizontes (MAE, P@10 e recall de alto risco, os
três ≥ a persistência). `run_id`: `8945835c1e9a4954a5223e88decd931e`.

## Rolling-origin por temporada: mantido (não implementado de novo em produção)

O rolling-origin por temporada (treino só em temporadas anteriores, testa a
temporada seguinte) já é o padrão de validação do projeto — SP-3, US23
(baselines) e US24 (GLM) o implementam e documentam
([SP-3-rolling-origin.md](SP-3-rolling-origin.md)). **Esta issue não troca o
backtest de produção** (`train_forecast.py`) de um corte único (treino até
2025-SE20, teste nas semanas seguintes) para múltiplos folds por temporada —
isso exigiria retreinar o XGBoost 9+ vezes por execução de CI, o que não
estava no critério literal ("mantido/documentado", não "implementado em
produção") e não foi pedido. Fica registrado como possível melhoria futura,
não como pendência desta issue.

## CI

`.github/workflows/ml.yml` já roda `train_forecast.py` e `export_model.py`;
nenhuma mudança no workflow foi necessária — o novo gate está dentro de
`export_model.py`, então o CI passa a aplicá-lo automaticamente.

## Testes

- `backend/tests/test_alto_risco.py`: cálculo do recall (casos sintéticos),
  `None` quando não há semana de alto risco, erro quando falta limiar, e
  cobertura dos 94 bairros no artefato real.
- `backend/tests/test_export_model.py`: `gate()` aprova/reprova por MAE, P@K
  e recall de alto risco; `None` de recall não reprova.
- Suíte completa `pytest -q` em `backend/`: só as 3 falhas pré-existentes de
  `test_apac.py` (encoding Windows, não relacionado).

## Limitações

- O limiar de alto risco é por bairro; o canal a nível DS (mais estável,
  menos ruidoso) não é usado aqui — é a granularidade de decisão da US22,
  mas o forecaster opera por bairro.
- Recall de alto risco por horizonte pode ficar indefinido (`None`) se a
  janela de teste do backtest não tiver nenhuma semana acima do p90 — o gate
  não reprova nesse caso, mas também não há garantia de cobertura naquele
  horizonte.

## Artefatos

- Módulo: [`backend/app/ml/alto_risco.py`](../../backend/app/ml/alto_risco.py)
- Limiares reusados: [`backend/notebooks/saidas/us22_canal_endemico.csv`](../../backend/notebooks/saidas/us22_canal_endemico.csv)
- Modelo exportado: `backend/app/models/forecast_meta.json`, `backend/app/models/pulso_forecast/`

Reprodução: `cd backend && python scripts/train_forecast.py && python scripts/export_model.py`
