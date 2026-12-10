# US23 — Baselines avaliados com o mesmo esquema de validação

**Sprint 2–3 · Must · Squad Inteligência · 10/12/2026**
**Status:** concluído · **Script:** [`backend/scripts/gerar_baselines.py`](../../backend/scripts/gerar_baselines.py)

## Pergunta

Persistência, sazonal ingênuo e canal endêmico (US22), avaliados com o mesmo
esquema de validação do GLM (US24/SP-3) — para saber se um modelo agrega
valor além desses baselines.

## Método

- **Esquema:** o mesmo rolling-origin por temporada (ano civil) do US24/SP-3
  (`glm_contagem.folds_por_temporada`): cada fold treina só em temporadas
  anteriores e testa uma temporada inteira; purga garantida (treino não
  alcança o teste); mínimo de 39 semanas de treino por fold.
- **Persistência:** casos da última semana observada do mesmo bairro (mesma
  função `prever_persistencia` da US24).
- **Sazonal ingênuo:** casos da mesma semana do ano anterior (`prever_sazonal_ingenuo`
  da US24).
- **Canal endêmico (US22 adaptado):** o canal da US22 é um critério de
  *alerta* (rótulo `abaixo/esperado/atencao/alto`), não uma previsão de
  contagem — por isso, para caber na mesma validação de MAE/RMSE da US24,
  ele entra aqui com duas leituras, ambas calculadas **só com o treino do
  fold** (não os anos de referência fixos 2017–2019/2021–2023 da US22, que
  misturariam passado e futuro do fold):
  - **previsão pontual:** mediana da incidência do treino por (bairro, semana
    epidemiológica), convertida em contagem pela população do teste. Sem
    histórico na semana (equivalente a `historico_insuficiente` da US22), usa
    a mediana global do treino.
  - **alto risco:** p90 da incidência do treino por (bairro, SE) — mesmo
    método de limiar da US22. Observado e previsto (cada baseline convertido
    de volta para incidência) são rotulados "alto" contra esse mesmo p90, e o
    recall/precisão por fold alimenta o gate da US26.
- **Métricas:** MAE, RMSE, viés e Spearman por fold × baseline (mesma função
  `metricas` da US24), mais `skill_vs_persistencia` (MAE / MAE persistência).

## Resultado

9 folds (temporadas de teste 2017–2025), 94 bairros, 30.133 observações
completas (chuva/temperatura/casos/população).

| Baseline | MAE médio | Skill vs. persistência | Recall alto risco | Precisão alto risco |
|---|---:|---:|---:|---:|
| **Persistência** | 0,577 | 1,000 | 0,416 | 0,412 |
| Sazonal ingênuo | 1,174 | 2,684 | 0,164 | 0,237 |
| Canal endêmico (mediana) | 1,119 | 2,428 | 0,012 | 0,233 |

(Skill = MAE do baseline / MAE da persistência; recall/precisão de alto
risco usam o p90 do treino do próprio fold, não os anos fixos da US22.)

**A persistência é o baseline mais forte em MAE** — bate sazonal ingênuo e
canal endêmico em todos os folds (skill > 1 para ambos). Isso é consistente
com o achado da US24: a NB2 também perde para a persistência em todos os
folds. Qualquer modelo (XGBoost da US25 incluído) precisa superar esse piso
para justificar o investimento.

**Em recall de alto risco, a persistência também lidera** (41,6%): como ela
usa o caso da semana anterior, reage com um passo de atraso a uma alta real.
O canal endêmico como previsão pontual (mediana) quase nunca cruza o próprio
p90 (recall 1,2%) — esperado, já que a mediana é por definição a leitura
"típica", não um sinal de alerta. **Isto não invalida o canal como critério
de alerta operacional** (US22): ele não foi desenhado para prever contagem,
só para classificar uma semana observada. A leitura certa é usar o canal
como *rótulo* do observado (como a US22 já faz) e comparar a *recall* dos
modelos contra esse rótulo — não esperar que a mediana do canal seja um bom
previsor pontual.

## Limitações

- Canal endêmico é critério de alerta (US22), não previsão de contagem; a
  mediana do treino é uma leitura possível entre várias, não a única.
- MAE em contagem bruta é dominado pelos bairros de maior volume (mesma
  limitação da US24).
- Recall/precisão de alto risco usam o p90 do treino do próprio fold, não os
  anos de referência fixos da US22 — os dois métodos podem divergir e isso
  não foi validado com o orientador.

## Pendências

| Pendência | História | Efeito |
|---|---|---|
| p90 por fold vs. anos de referência fixos da US22 | US22 | método de alto risco aqui não é o aprovado na US22; precisa validação do orientador antes de virar gate |
| Gate de recall de alto risco | US26 | esta issue só avalia os baselines; o gate em `export_model.py` é escopo da US26 |

## Artefatos

- Validação temporal: [`us23_validacao_temporal.csv`](../../backend/notebooks/saidas/us23_validacao_temporal.csv)
- Previsões: [`us23_previsoes.csv`](../../backend/notebooks/saidas/us23_previsoes.csv)
- Recall/precisão de alto risco: [`us23_recall_alto_risco.csv`](../../backend/notebooks/saidas/us23_recall_alto_risco.csv)
- Figura: [`us23_baselines.png`](../../backend/notebooks/saidas/us23_baselines.png)
- Metadados: [`us23_meta.json`](../../backend/notebooks/saidas/us23_meta.json)

Reprodução: `cd backend && python scripts/gerar_baselines.py`
