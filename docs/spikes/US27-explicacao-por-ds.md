# US27 — Top fatores por DS, traduzidos para o glossário

**Sprint · Must · Squad Inteligência · 10/12/2026**
**Status:** concluído · **Endpoint:** `GET /risco/distritos/<ds>/explicacao`

## Pergunta

Top fatores por DS/bairro (SHAP ou coeficientes), traduzidos para termos do
glossário.

## Decisão: SHAP do XGBoost, não coeficientes do GLM/NB2

O critério aceita qualquer um dos dois. A NB2 (US24) é explicativa, não é o
modelo servido, e perde da persistência em todos os folds — usar os
coeficientes dela para explicar a decisão operacional seria explicar com um
modelo em que ninguém confia para prever. O `PulsoForecaster` (XGBoost, US25)
já expõe decomposição SHAP por bairro desde antes desta issue
(`PulsoForecaster.explain`, `pred_contribs`, servido em
`POST /prioridade/explicacao`) — a US27 estende isso para o nível de DS, que
ainda não existia, e traduz os nomes de feature para linguagem do glossário
(que também ainda não existia).

## Método — agregação por DS

Para cada bairro do DS (resolvido pelo mapa canônico de `territorio.py`, não
pela coluna `ds` do painel — evita a divergência conhecida do GeoJSON ESIG),
pega a decomposição SHAP já calculada por bairro e agrega:

- **Importância** de uma feature no DS = média de `|contribuição|` entre os
  bairros do distrito.
- **Direção** = sinal da média (sem módulo) das mesmas contribuições:
  "aumenta o risco" ou "reduz o risco".
- Devolve os top-k (padrão 5) por importância.

[`app/ml/explicacao.py`](../../backend/app/ml/explicacao.py):
`TRADUCAO_FEATURES` (feature → termo do glossário), `traduzir`,
`top_fatores_ds`. Novo endpoint em
[`forecast_serving.explicar_ds`](../../backend/app/services/forecast_serving.py)
e `GET /risco/distritos/<ds>/explicacao` em
[`app/main.py`](../../backend/app/main.py) — aditivo, não muda o contrato de
`/prioridade` nem de `/prioridade/explicacao`.

## Termos do glossário

As 18 features do forecaster (US25) não tinham verbete de produto — só
`temp_media`/`temp_max` eram citadas de passagem. Adicionado o verbete
**"Fatores do modelo de previsão"** em
[`docs/glossario.md`](../glossario.md) com a tradução de cada uma, no mesmo
PR que introduz o uso (regra do próprio glossário).

## Exemplo real — DS 3, horizonte 1, SE 2025-52 (16 bairros)

```json
{
  "ds": "3",
  "horizonte": 1,
  "n_bairros": 16,
  "semana_cod": 202552,
  "semana_alvo_cod": 202553,
  "top_fatores": [
    {"feature": "roll4_mean", "termo": "média de casos das últimas 4 semanas",
     "importancia_media": 0.7547, "contribuicao_media": -0.6451, "direcao": "reduz o risco"},
    {"feature": "casos", "termo": "casos notificados nesta semana",
     "importancia_media": 0.4257, "contribuicao_media": -0.4123, "direcao": "reduz o risco"},
    {"feature": "chuva_roll4", "termo": "chuva acumulada nas últimas 4 semanas",
     "importancia_media": 0.2182, "contribuicao_media": -0.2182, "direcao": "reduz o risco"},
    {"feature": "vizinhos_ds", "termo": "casos dos bairros vizinhos no mesmo DS",
     "importancia_media": 0.1979, "contribuicao_media": -0.1979, "direcao": "reduz o risco"},
    {"feature": "vuln", "termo": "vulnerabilidade territorial (ZEIS)",
     "importancia_media": 0.1512, "contribuicao_media": -0.1109, "direcao": "reduz o risco"}
  ]
}
```

Nesta semana os casos recentes dominam a decomposição e estão puxando o
risco do DS 3 para baixo (poucos casos na janela recente) — consistente com
o período de baixa transmissão do fim de 2025.

## Saídas: endpoint, não artefato estático

O plano sugeria `backend/notebooks/saidas/us27_explicacao_ds.csv`. Optei por
"integração no pipeline existente" (a outra opção do plano): gerar essa
tabela para todos os DS × todas as semanas × todos os horizontes exigiria
rodar a decomposição SHAP de cada bairro em cada combinação (centenas de
chamadas ao XGBoost) só para produzir um CSV que já fica obsoleto na semana
seguinte. O endpoint calcula sob demanda, para a semana e o horizonte que a
tela realmente está mostrando — é a forma que o produto (fila/tela de
decisão) de fato consome.

## Testes

- `backend/tests/test_explicacao.py`: tradução, fallback para features sem
  termo, cobertura das 18 features do modelo, agregação/ordenação por
  importância, direção, respeito ao `k`, erro com lista vazia.
- `backend/tests/test_forecast.py`: `GET /risco/distritos/<ds>/explicacao`
  fim a fim (DS real, 404 para DS inexistente).
- Suíte completa `pytest -q`: só as 3 falhas pré-existentes de
  `test_apac.py` (encoding Windows, não relacionado).

## Limitações

- A importância agregada por DS é a média simples entre bairros — não
  pondera por população ou por quão alto é o risco de cada bairro; um bairro
  pequeno conta igual a um grande.
- Os termos do glossário descrevem a variável, não "por que ela subiu/caiu"
  nesta semana especificamente — fica para a tela decidir como narrar a
  direção e a importância.

## Artefatos

- Módulo: [`backend/app/ml/explicacao.py`](../../backend/app/ml/explicacao.py)
- Endpoint: `GET /risco/distritos/<ds>/explicacao`
- Glossário: [`docs/glossario.md`](../glossario.md) (verbete "Fatores do modelo de previsão")
