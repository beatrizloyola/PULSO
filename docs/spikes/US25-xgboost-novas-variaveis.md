# US25 — Evolução do PulsoForecaster com as variáveis aprovadas

**Sprint · Must · Squad Inteligência · 10/12/2026**
**Status:** concluído · **Script:** [`backend/scripts/train_forecast.py`](../../backend/scripts/train_forecast.py)

## Pergunta

Evoluir o `PulsoForecaster` (XGBoost) com as variáveis aprovadas na US19,
comparar com o GLM no MLflow, e mover `app.services.forecaster` só junto com
o retreino.

## Decisão de features (divergência da leitura literal da US19 — registrada antes de aprovação do orientador)

A US19 aprovou `chuva_mm` (lag 2), `idh`, `sin_woy`/`cos_woy` como entrada, e
tirou `casos_lag1` com a justificativa "persistência é baseline, não
variável" (ver [US19-selecao-variaveis.md](US19-selecao-variaveis.md)). Esse
critério resolve bem a pergunta do GLM/US24 (**explicar** a incidência), mas
aplicado ao pé da letra ao forecaster (**prever** a próxima semana) repete o
problema que já reprovou a NB2 na US24: sem os casos recentes, o modelo só
desenha a curva sazonal média.

Uma avaliação paralela (fora do Linear, mesma validação por temporada do
SP-3/US24) comparou quatro variantes e confirmou isso: a versão só com as 6
variáveis da US19 teve erro 35% **pior** que a persistência; a versão que
mantém os casos defasados e acrescenta `idh`/`area` teve erro 11-13% **melhor**.
`area` (`log1p_area`) foi descartada aqui porque a própria US19 a excluiu por
falta de significância (`q=0,100`, ver US19) — a avaliação paralela citava
"IDH e área" como aprovadas, o que não confere com o texto da US19; mantida
só `idh`. **Confirmado com o Pedro:** `idh` entra como feature de previsão,
mudando a decisão de design anterior documentada em
[`socioterritorial.py`](../../backend/app/services/socioterritorial.py) (que
tratava o IDH como contexto, não variável do modelo) — essa divergência
**ainda precisa de validação do orientador**, não é aprovação formal da US19
(que só aprovou IDH como estratificador para o GLM).

**Features do forecaster (US25), antes → depois:**

| Removida | Adicionada | Mantidas (casos defasados + clima + sazonalidade + vuln + espacial) |
|---|---|---|
| `hist` (lista manual de bairros do hackathon, corte em 2024; sem ganho medido) | `idh` (US19, Atlas 2010) | `casos`, `casos_lag1-3`, `roll4_mean`, `trend`, `chuva_mm`, `chuva_lag2`, `chuva_lag4`, `chuva_roll4`, `temp_media`, `temp_max`, `temp_roll4`, `sin_woy`, `cos_woy`, `vuln`, `vizinhos_ds` |

`hist` continua no painel (não é mais feature do modelo), porque o componente
de explicabilidade `historico` do `/prioridade` (`forecast_serving.py`,
`app/main.py`) ainda lê essa coluna — contrato do painel preservado.

## Janela de treino: 2016–2025 (não só 2024–2025)

A mesma avaliação paralela mostrou que, isoladamente, treinar com o histórico
completo já tira o modelo do empate com a persistência (skill 1,00 → 0,91).
Para isso, `app/services/forecast_features.build_panel` ganhou um fallback
para os anos sem cache vivo (2016–2023):

- **Casos:** `sinan_bairro_se_2016_2025.csv` (US04 consolidado), normalizado e
  filtrado contra o lookup canônico de bairros — mesma convenção de
  `analise_bairro.carregar_casos_semanais` (variantes sem bairro canônico são
  descartadas, não inventadas).
- **Chuva:** `chuva_ds_se_2016_2025.csv` (US05), média dos DS com semana
  completa (mínimo 4 de 8), correlação de 0,99 com a APAC nos anos em comum.
- **Temperatura:** `temperatura_se_2016_2025.csv` (US10), já municipal.
- 2024–2025 continuam vindo do cache vivo (APAC/SINAN), sem mudança.

`config.FORECAST_ANOS` passou de `[2024, 2025]` para `list(range(2016, 2026))`.
O `app/services/forecast_serving.py` (previsão em produção, semana corrente)
**não foi alterado** — continua lendo o cache vivo normalmente; o fallback
histórico só é exercido quando os anos pedidos não têm cache (o caso do
retreino).

## Resultado do retreino (backtest out-of-time, corte 202520)

| Horizonte | MAE XGB | MAE persistência | P@10 XGB | P@10 persistência |
|---|---:|---:|---:|---:|
| h1 | 1,2358 | 1,4269 | 0,6548 | 0,5935 |
| h2 | 1,2948 | 1,5298 | 0,6467 | 0,5900 |
| h3 | 1,3861 | 1,5847 | 0,6207 | 0,5241 |
| h4 | 1,3972 | 1,6383 | 0,6000 | 0,5357 |

**Gate (`export_model.py`): aprovado** — bate a persistência em MAE e P@10
nos 4 horizontes. `run_id`: `e848e6a889b84ebb91193d73c11ca8e3` · `model_uri`:
`models:/m-fb4181d6ec3c4f38b9b8abf5bb88100d` (experimento `pulso-forecast`,
`backend/mlflow.db`).

## Comparação com o GLM (US24) no MLflow

Rodado no mesmo `backend/mlflow.db`, experimento `pulso-glm-contagem`,
`run_id` `95685276ce354481bb4381eb42e37520`: NB2 com offset de população,
rolling-origin por temporada (2017–2025, 9 folds) — **MAE médio 1,388,
skill 3,133 (perde da persistência em todos os folds)**, mesmo resultado já
documentado na US24.

**Atenção:** os dois esquemas de validação não são diretamente comparáveis —
o forecaster usa um único corte out-of-time (treino até a SE 202520, teste
nas semanas seguintes de 2025); o GLM usa rolling-origin por temporada
completa (2017–2025). A persistência tem MAE diferente em cada um (1,43 no
backtest do forecaster vs. 0,58 no rolling-origin do GLM) só porque os
conjuntos de teste são diferentes — **a leitura válida é o *skill* (MAE do
modelo / MAE da persistência no mesmo teste), não o MAE bruto entre os dois
runs**. Por essa métrica: forecaster bate a persistência (skill ≈0,85-0,87
nos 4 horizontes); GLM não bate (skill 3,13). O forecaster evoluído é a opção
melhor posicionada para servir, mantendo o que a US24 já tinha concluído.

## Testes

- `backend/tests/test_painel.py`: `FEATURES` tem `idh`/não tem `hist`;
  `build_panel` preserva `hist` para o `/prioridade`; `idh` sem nulos;
  `_casos_ano_historico`/`_clima_ano_historico` (normalização, filtro de ano,
  mínimo de DS completos) com dados sintéticos.
- `backend/tests/test_forecast.py`, `test_gerar_glm.py` e suíte completa:
  `pytest -q` em `backend/` — só as 3 falhas pré-existentes de
  `test_apac.py` (encoding Windows/cp1252, não relacionado).

## Pendências

| Pendência | Efeito |
|---|---|
| `idh` como feature de previsão diverge da decisão de design anterior (`socioterritorial.py`) e da leitura literal da US19 (que só aprova IDH como estratificador do GLM) | Precisa de validação do orientador antes de ser considerado definitivo |
| "área" foi citada como aprovada numa avaliação informal, mas a US19 a descartou (`q=0,100`, ns) | Não entrou; se alguém quiser reabrir, checar com quem fez o teste informal qual variável de área usaram |
| Comparação XGBoost × GLM usa esquemas de validação diferentes (corte único vs. rolling-origin por temporada) | A leitura por *skill* é válida; uma comparação direta exigiria rodar o GLM com o mesmo corte do forecaster — fora do escopo desta issue |

## Artefatos

- Modelo exportado: `backend/app/models/forecast_meta.json`, `backend/app/models/pulso_forecast/`
- Run XGBoost: `pulso-forecast` / `e848e6a889b84ebb91193d73c11ca8e3`
- Run GLM (comparação): `pulso-glm-contagem` / `95685276ce354481bb4381eb42e37520`

Reprodução: `cd backend && python scripts/train_forecast.py && python scripts/export_model.py`
