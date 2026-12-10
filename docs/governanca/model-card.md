# Model card — Previsão de casos de dengue (Pulso)

Documenta os modelos usados pelo Pulso: o **XGBoost de produção** (servido pela
API) e a **binomial negativa (NB2) explicativa** (análise, não servida).

## 1. Modelo de produção (XGBoost)

| Campo | Valor |
|---|---|
| `run_id` | `dbff822149fb451285d3cba916755eb5` |
| Objetivo | `count:poisson` (contagem de casos) |
| Horizontes | 1–4 semanas |
| Anos de treino | 2024, 2025 |
| Parâmetros | `n_estimators=300`, `max_depth=5`, `learning_rate=0.05`, `subsample=0.8`, `colsample_bytree=0.8`, `random_state=42` |

**Features:** casos e defasagens (`casos_lag1..3`, `roll4_mean`, `trend`),
clima (`chuva_mm`, `chuva_lag2/4`, `chuva_roll4`, `temp_media`, `temp_max`,
`temp_roll4`), sazonalidade (`sin_woy`, `cos_woy`) e território (`vuln`,
`hist`, `vizinhos_ds`).

**Backtest out-of-time** (cutoff 202520, k=10):

| Horizonte | MAE XGB | MAE persistência | Precisão@k XGB | Precisão@k persistência |
|---:|---:|---:|---:|---:|
| h1 | 1,2771 | 1,3909 | 0,6387 | 0,5774 |
| h2 | 1,3375 | 1,4894 | 0,6233 | 0,5767 |
| h3 | 1,3758 | 1,5418 | 0,5931 | 0,5483 |
| h4 | 1,4408 | 1,5824 | 0,5964 | 0,5357 |

O XGBoost supera a persistência em MAE e Precisão@k em todos os horizontes.

**Status do gate (PUL-35): pendente.**

## 2. Modelo explicativo (binomial negativa, NB2)

| Campo | Valor |
|---|---|
| `run_id` | US24 (experimento `pulso-glm-contagem`) |
| AIC | 59.743,2 |
| alpha (dispersão) | 3,492 |
| Cobertura | 30.133/49.068 bairro-semanas (61%) · 27.319/40.320 casos (68%) |
| Persistência | perde em 9/9 folds (MAE 1,388 vs 0,577) |
| Servida? | **não é servida** |

A NB2 é o modelo **explicativo/nowcast** de uma semana: bate o Poisson em AIC,
mas **perde da persistência em todos os folds**, então não é promovida para
serving (US26).

## 3. Uso pretendido

Priorização de bairros/DS para ações de vigilância. Apoio à decisão de gestão,
não decisão clínica individual.

## 4. Limitações

- **Análise ecológica:** bairro/DS; não vale para indivíduos.
- **Subnotificação:** casos dependem de notificação; surtos e COVID (2020)
  distorcem a série.
- **IDH 2010:** defasado.
- **Chuva interpolada:** cobertura de chuva de 73,4% (falhas por estação).
- **População do Censo 2022** (US08); densidade e incidência usam esse denominador.
- **Ovitrampas, LST e intermitência ausentes** (US12/US11/US13).
- **Semana de notificação**, não de início de sintomas.
- **NB2 não supera a persistência** — é explicativa, não preditiva.

## 5. Não uso

- Não usar para diagnóstico ou decisão sobre indivíduos.
- Não promete acurácia absoluta.
- Não extrapolar para outros municípios.

## 6. Versão e reprodução

```bash
cd backend
python scripts/train_forecast.py   # XGBoost de produção
python scripts/gerar_glm.py        # NB2 explicativa
```

`run_id` e métricas vêm de `backend/app/models/forecast_meta.json`.
