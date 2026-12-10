# US16 — EDA por Distrito Sanitário

**Sprint 1 · Must · 3 pts · Squad Inteligência · jrsga · 04/12/2026**
**Status:** concluído · **Script:** [`backend/scripts/gerar_eda.py`](../../backend/scripts/gerar_eda.py)

## Pergunta

Qual a sazonalidade e quais são os anos epidêmicos por Distrito Sanitário (DS),
para entender o comportamento antes de modelar?

## Dados e método

- **Séries:** casos semanais por DS (soma dos bairros), 8 DS × 522 semanas,
  2016–2025 (US04, notificados não descartados). Ausência de notificação é zero.
- **Incidência:** casos / população do Censo 2022 por 100 mil.
- **Decomposição:** STL robusto, período 52 semanas.
- **Ano epidêmico:** total anual do município ≥ p75 da série 2016–2025
  (critério do data card).

## Resultado

### Anos epidêmicos

| Ano | Casos | Incidência anual média por DS (100k) | Epidêmico |
|---:|---:|---:|---|
| 2016 | 13.368 | 828,5 | ✅ |
| 2017 | 980 | 68,3 | |
| 2018 | 1.197 | 85,0 | |
| 2019 | 4.637 | 330,7 | |
| 2020 | 1.650 | 126,5 | |
| 2021 | 7.392 | 536,2 | ✅ |
| 2022 | 1.354 | 97,0 | |
| 2023 | 1.513 | 109,3 | |
| 2024 | 2.604 | 178,4 | |
| 2025 | 5.625 | 398,0 | ✅ |

A incidência é a média das incidências **anuais** dos 8 DS (não é a incidência
municipal agregada nem uma taxa semanal).

O p75 da série fica em ≈ 5.378 casos; **2016, 2021 e 2025** ficam acima. 2016 é
o maior surto (pico na semana 09, 267 casos/semana no município) e 2025 é o
segundo ano recente em alta.

### Sazonalidade

O pico anual cai em geral no primeiro semestre (2016: SE 09; 2021: SE 26; 2025:
SE 33), mas a semana de pico varia bastante entre anos — a STL capta o
componente sazonal com pico de verão/outono, porém o calendário não é fixo.

### Por DS

Os DS 4 (6.885 casos no total) e DS 2 (6.347) concentram o maior volume em
2016–2025; o DS 1 tem o menor (2.038). A incidência anual acompanha o padrão
municipal em todos os DS (2016, 2021 e 2025 sobem juntos).

## Cautelas

- **2016** é epidêmico (13.368) e **2020** tem subnotificação (1.650,
  COVID) — nenhum dos dois serve de ano "normal" de referência.
- População é do Censo 2022 (US08); a incidência usa o denominador oficial.
- Totais são pós-lookup canônico (94 bairros): diferem do CSV bruto em 36 casos
  fora do lookup (0,09%).

## Artefatos

- Séries: [`us16_series_ds.csv`](../../backend/notebooks/saidas/us16_series_ds.csv)
- Decomposição: [`us16_decomposicao.csv`](../../backend/notebooks/saidas/us16_decomposicao.csv)
- Comparação anual: [`us16_anos.csv`](../../backend/notebooks/saidas/us16_anos.csv)
- Figuras: [`séries`](../../backend/notebooks/saidas/us16_series_ds.png) · [`decomposição`](../../backend/notebooks/saidas/us16_decomposicao_ds.png) · [`heatmap`](../../backend/notebooks/saidas/us16_heatmap_ano_semana.png)
- Metadados: [`us16_meta.json`](../../backend/notebooks/saidas/us16_meta.json)

Reprodução: `cd backend && python scripts/gerar_eda.py`
