# US24 — GLM binomial negativa com offset de população

**S2–S3 · Must · 5 pts · Squad Inteligência · Ariel Cavalcanti · 08/12/2026**
**Operacionaliza:** [SP-2](SP-2-modelos-contagem.md) e [SP-3](SP-3-rolling-origin.md) · **Alimenta:** US26, US23 e o M2

## Pergunta

Qual modelo de contagem explica os casos de dengue por bairro × semana quando o
alvo tem sobredispersão e o offset de população entra na taxa? A binomial
negativa (NB2) é melhor que o Poisson e o que ela acrescenta ao forecast?

## O que mudou em relação ao SP-2 e ao SP-3

O SP-2 provou a família NB2 com o painel 2024–2025 e população placeholder
(offset = 0); o SP-3 definiu o rolling-origin. A US24 operacionaliza os dois:

- **fonte e janela:** série **US04** (notificados não descartados),
  **2016–2025**, em vez do painel 2024–2025;
- **offset real (proxy):** `log(população)` com a população **proxy 2010** do
  Atlas, não o placeholder de 1 habitante;
- **validação:** rolling-origin **por temporada** em 9 folds (2017–2025), com
  purga e baselines de persistência e sazonal-ingênuo;
- **registro:** run no MLflow (`pulso-glm-contagem`), com coeficientes, IRR,
  validação e figuras anexadas;
- **escopo explícito:** é um modelo **explicativo/nowcast** de uma semana, não
  o previsor multi-semana da US26.

A especificação de covariáveis é **a mesma do SP-2**; a US24 não faz seleção de
variáveis nem adiciona lags de casos.

## Dados e método

- **Unidade:** bairro × semana epidemiológica (SE), 94 bairros.
- **Alvo:** `casos` notificados não descartados na semana (US04).
- **Cobertura modelável:** **30.133 de 49.068 bairro-semanas (61%)** e
  **27.319 de 40.320 casos (68%)**, 94 bairros e 504 semanas com alguma
  observação modelável. Semanas com chuva incompleta e a janela de lags ficam
  fora (por isso 2019 tem 38 semanas de teste, não 52).
- **Features (SP-2):**
  - `chuva_lag2` = chuva em t−2;
  - `chuva_roll4` = soma da chuva em t−4..t−1 (não inclui a semana do alvo);
  - `temp_media` = temperatura média da semana do alvo;
  - `sin_woy` e `cos_woy` = harmônicos da SE com período 52.
- **Offset:** `log(populacao)`; a população é o proxy 2010 do Atlas/UDH
  (US08 pendente), dividida entre os bairros de cada UDH.
- **Famílias:**
  - Poisson via GLM, como referência de equidispersão;
  - **NB2** com `alpha` estimado por máxima verossimilhança, em que
    `Var(Y) = μ + α·μ²`.
- **Validação:** expanding window por temporada (ano civil), treino só em
  temporadas anteriores e **purga** (`semana_treino_max < semana_teste_min`).
  Mínimo de 39 semanas de treino; o primeiro fold (2017) tem 48.
- **Baselines:** persistência (última semana observada do bairro) e
  sazonal-ingênuo (mesma SE do ano anterior), avaliados no mesmo teste.
- **Métricas:** MAE, RMSE, viés e Spearman; `skill = MAE / MAE_persistência`
  (abaixo de 1 = melhor que a persistência).
- **MLflow:** experimento `pulso-glm-contagem`, tracking sqlite local
  (`backend/mlflow.db`, gitignored); o meta guarda experimento e `run_id`, não o
  caminho do tracking. O modelo **não** é promovido para serving.

## Resultado

### Poisson × NB2 no painel modelável

| Modelo | log-veross. | AIC | BIC | alpha | Dispersão de Pearson |
|---|---:|---:|---:|---:|---:|
| Poisson | −50.263,3 | 100.538,5 | 100.588,4 | — | **5,83** |
| **NB2 + offset** | **−30.176,4** | **60.366,7** | **60.424,9** | **3,687** | — |

A dispersão de Pearson do Poisson (5,83) confirma a sobredispersão já vista no
SP-2. A NB2 reduz o AIC em **40%** (100.538 → 60.367) e estima `alpha = 3,69`:
com `μ = 1`, a variância implícita é 4,69; com `μ = 5`, é 97,2. O Poisson
subestima a incerteza e não é adequado para este alvo.

### Coeficientes da NB2 (IRR com IC 95%)

| Covariável | coef | IRR | IC 95% do IRR | p |
|---|---:|---:|---|---:|
| `const` | −4,6158 | 0,0099 | 0,0022 – 0,0446 | <0,001 |
| `chuva_lag2` | 0,0006 | 1,0006 | 0,9998 – 1,0013 | 0,124 |
| `chuva_roll4` | −0,0004 | 0,9996 | 0,9992 – 0,9999 | 0,016 |
| `temp_media` | −0,2040 | 0,8154 | 0,7697 – 0,8639 | <0,001 |
| `sin_woy` | 0,6081 | 1,8370 | 1,7280 – 1,9528 | <0,001 |
| `cos_woy` | −0,3572 | 0,6996 | 0,6446 – 0,7593 | <0,001 |

**Como ler o offset:** o intercepto é uma taxa basal **por habitante** (com o
proxy), não um número de casos. Um IRR de 1,0006 em `chuva_lag2` significa
+0,06% na taxa por +1 mm; em `chuva_roll4`, +100 mm acumulados em 4 semanas
reduzem a taxa em ~4,4% (IRR 0,9996¹⁰⁰). A sazonalidade domina o ajuste: os
dois harmônicos têm IRR 1,84 (`sin_woy`) e 0,70 (`cos_woy`), como esperado para
dengue.

> **Cautela com `temp_media`:** o sinal negativo (−18,5% por °C) é
> contra-intuitivo e não deve ser lido como efeito protetor. É um modelo
> *pooled*, sem efeito de bairro, com temperatura contemporânea e colinearidade
> com a sazonalidade; o SP-2, em 2024, encontrava sinal positivo e IC cruzando
> 1. O coeficiente é descritivo, não causal.

### Rolling-origin por temporada

| Temporada | Semanas treino | MAE NB2 | MAE Poisson | MAE persistência | MAE sazonal | Skill NB2 |
|---:|---:|---:|---:|---:|---:|---:|
| 2017 | 48 | 2,717 | 2,956 | **0,293** | 3,226 | 9,28 |
| 2018 | 100 | 0,918 | 1,341 | **0,321** | 0,337 | 2,86 |
| 2019 | 152 | 1,573 | 1,645 | **0,911** | 1,055 | 1,73 |
| 2020 | 190 | 1,157 | 1,202 | **0,491** | 1,057 | 2,36 |
| 2021 | 243 | 1,758 | 1,898 | **1,236** | 1,547 | 1,42 |
| 2022 | 295 | 1,108 | 1,167 | **0,309** | 1,142 | 3,59 |
| 2023 | 347 | 0,836 | 0,842 | **0,351** | 0,377 | 2,38 |
| 2024 | 399 | 0,636 | 0,650 | **0,321** | 0,415 | 1,98 |
| 2025 | 451 | 1,362 | 1,350 | **0,964** | 1,412 | 1,41 |
| **Média** | — | **1,341** | **1,450** | **0,577** | **1,174** | **3,00** |

- **A NB2 bate o Poisson em 8 dos 9 folds** (perde por 0,9% em 2025) e reduz o
  MAE médio em ~7,5%. A vantagem é consistente, mas modesta em contagem bruta.
- **A NB2 nunca bate a persistência:** o skill fica entre 1,41 (2025) e 9,28
  (2017). Em 2025 o sazonal-ingênuo também tem MAE menor (1,412 vs 1,362).
- **2017 é um fold de partida fria:** só uma temporada de treino (48 semanas) e
  a NB2 extrapola o nível de 2016; chega a prever ~53 casos para Boa Viagem em
  semanas com 0 observado. Isso explica o MAE de 2,72 e o skill de 9,28.
- **2025 mostra o limite da especificação:** sem lags de casos, o modelo desenha
  um pico sazonal suave e adiantado, enquanto a persistência acompanha o pico
  epidêmico. A figura `us24_ajuste.png` deixa isso visível.

### Comparação com o SP-2

| Métrica | SP-2 (2024→2025, offset 0) | US24 (9 folds, offset proxy) |
|---|---:|---:|
| alpha NB2 | 1,88 | 3,69 |
| AIC NB2 | ~34,0 mil | 60,4 mil |
| MAE NB2 no holdout de 2025 | 2,279 | 1,362 |
| Ganho de MAE da NB2 sobre o Poisson | 4,4% | 7,5% (média) |

Os números não são diretamente comparáveis: o SP-2 usou o painel de
notificações (US14) e um único holdout; a US24 usa a US04, 10 temporadas e
offset de população. A conclusão qualitativa se mantém: **a NB2 é a família
adequada; a especificação simples não é um bom preditor**.

## Decisão e recomendação

1. **Adotar a NB2 com offset `log(população)` como v1 explicativa da US24** e
   descartar o Poisson para este alvo (dispersão 5,83).
2. **Registrar o run no MLflow e não promovê-lo para serving.** A promoção e os
   horizontes h > 0 são da US26.
3. **Usar a persistência como gate do forecast da US26.** A NB2 explicativa
   perde da persistência em todos os folds; qualquer modelo candidato precisa
   vencê-la com o mesmo rolling-origin.
4. **Manter a especificação do SP-2 nesta entrega.** Lags de casos, efeitos de
   bairro/DS e seleção de variáveis entram na US26/US19, não aqui.
5. **Reexecutar quando a US08 chegar.** Só o offset muda; coeficientes, IC e
   escala da taxa serão recalculados automaticamente.
6. **Testar hurdle/zero-inflado depois.** Com 73,6% de zeros na base modelável,
   a NB2 ainda concentra o excesso em `alpha`; é uma extensão, não um bloqueio
   da v1.
7. **Tratar os p-valores como descritivos.** O painel é ecológico e o ajuste é
   *pooled*; não há identificação causal.

## Handoff para a US26 e a US23

O esquema de validação e os baselines são reutilizáveis. O contrato dos
artefatos:

| Arquivo | Conteúdo | Uso |
|---|---|---|
| `us24_comparacao_modelos.csv` | Poisson × NB2: `llf`, `AIC`, `BIC`, `alpha`, dispersão, n | registrar a escolha da família |
| `us24_coeficientes.csv` | `modelo`, termo, `coef`, erro-padrão, IC95, IRR e p | tabela interpretável |
| `us24_validacao_temporal.csv` | temporada × modelo: MAE, RMSE, viés, Spearman, `skill_vs_persistencia` | gate da US26 |
| `us24_previsoes.csv` | bairro × semana de teste: observado e previsões (NB2, Poisson, baselines) | erros por bairro/semana |
| `us24_meta.json` | especificação, folds, purga, pendências, versões e run MLflow | auditoria |

- **US26:** reaproveitar `folds_por_temporada` e `avaliar_rolling_origin` de
  `notebooks/glm_contagem.py`, com a **mesma purga**, e comparar qualquer modelo
  contra `pred_persistencia`.
- **US23:** a coluna `skill_vs_persistencia` é o baseline direto para o canal
  endêmico; o sazonal-ingênuo já está calculado.
- **US30/dashboard:** a NB2 não é servida; os perfis da US21 continuam sendo a
  camada territorial.

## Limitações

- **Contemporaneidade:** chuva e temperatura descrevem a semana do alvo. É
  nowcast explicativo; não serve para prever h > 0 sem defasagem ou previsão
  meteorológica.
- **População proxy:** o offset usa o proxy 2010 (US08 pendente); a escala dos
  coeficientes e o intercepto mudam quando o denominador oficial chegar.
- **Modelo pooled:** sem efeito fixo/aleatório de bairro ou DS; heterogeneidade
  não observada fica nos resíduos.
- **Sem lags de casos:** por desenho (SP-2), o modelo não usa a autocorrelação
  semanal — que é justamente o que faz a persistência ganhar.
- **Zero-inflação:** 73,6% de zeros na base modelável; a NB2 não é hurdle.
- **Corte não aleatório:** 39% das bairro-semanas e 32% dos casos ficam fora
  por chuva incompleta (US05) ou janela de lags; se a falha de estação coincide
  com eventos extremos, a amostra sub-representa picos e o MAE fica otimista.
- **Fonte US04:** exclui notificações descartadas e não corrige subnotificação
  nem atraso do SINAN.
- **MAE em contagem bruta:** é dominado pelos bairros de maior volume; o skill
  relativo à persistência é a leitura mais justa.
- **Fold de 2017:** treino de apenas 48 semanas; instável e não representativo
  da maturidade do modelo.
- **p-valores descritivos:** associação ecológica, não causalidade; MAUP.
- **MLflow local:** o run está no `backend/mlflow.db` (gitignored); o `run_id`
  no meta é uma referência local e pode ser reproduzido reexecutando o script.

## Artefatos e reprodução

```bash
cd backend
source .venv/bin/activate        # requirements-analysis.txt (inclui mlflow)
python scripts/gerar_glm.py      # 9 folds, grava e registra no MLflow

# smoke test sem MLflow, só 2025:
python scripts/gerar_glm.py --temporadas 2025 --sem-mlflow --saida /tmp/us24
```

Testes (pulados no CI de ML, que não instala `statsmodels`):

```bash
pytest --noconftest tests/test_glm_contagem.py tests/test_gerar_glm.py
```

Run registrado:

```text
experimento: pulso-glm-contagem
run:         9e21117ed84e41c198f17a95662fa029
```

Para inspecionar: `mlflow ui --backend-store-uri sqlite:///backend/mlflow.db`.

Saídas em `backend/notebooks/saidas/`:

- Comparação: [`us24_comparacao_modelos.csv`](../../backend/notebooks/saidas/us24_comparacao_modelos.csv)
- Coeficientes: [`us24_coeficientes.csv`](../../backend/notebooks/saidas/us24_coeficientes.csv)
- Validação temporal: [`us24_validacao_temporal.csv`](../../backend/notebooks/saidas/us24_validacao_temporal.csv)
- Previsões: [`us24_previsoes.csv`](../../backend/notebooks/saidas/us24_previsoes.csv)
- Ajuste (observado × NB2 × persistência e skill por temporada): [`us24_ajuste.png`](../../backend/notebooks/saidas/us24_ajuste.png)
- IRR: [`us24_irr.png`](../../backend/notebooks/saidas/us24_irr.png)
- Metadados: [`us24_meta.json`](../../backend/notebooks/saidas/us24_meta.json)

Código:

- Painel e harness: [`backend/notebooks/glm_contagem.py`](../../backend/notebooks/glm_contagem.py)
- Pipeline/MLflow: [`backend/scripts/gerar_glm.py`](../../backend/scripts/gerar_glm.py)
- Testes: [`backend/tests/test_glm_contagem.py`](../../backend/tests/test_glm_contagem.py) e
  [`backend/tests/test_gerar_glm.py`](../../backend/tests/test_gerar_glm.py)

## Fala de 15 min (roteiro)

1. O alvo é contagem por bairro × semana; o Poisson tem dispersão de Pearson
   5,83 e subestima a incerteza.
2. A NB2 com `log(população)` reduz o AIC em 40% e estima `alpha = 3,69`;
   os coeficientes saem com IC e IRR.
3. A validação é rolling-origin por temporada, com purga e 9 folds; não é um
   único holdout.
4. A NB2 bate o Poisson em 8 de 9 folds, mas **perde da persistência em todos**;
   em 2025 o MAE é 1,36 vs 0,96 da persistência.
5. Isso não invalida a US24: o modelo é **explicativo/nowcast**. A persistência
   é o gate que a US26 precisa vencer.
6. O fold de 2017 é partida fria (48 semanas de treino) e mostra a instabilidade
   de um modelo sem lags de casos.
7. Próximos passos: US08 (offset), US26 (lags/efeitos de bairro/horizontes) e
   US22/US23 (canal endêmico) — com o mesmo esquema de validação.
