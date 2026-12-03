# SP-1 — Séries temporais, sazonalidade e correlação cruzada (CCF)

**Sprint 0 · Spike · 1 pt · Squad Inteligência · jrsga (refeito por Pedro) · 03/12/2026**
**Status:** concluído · **Artefato:** [`backend/notebooks/sp1_ccf_chuva_casos.ipynb`](../../backend/notebooks/sp1_ccf_chuva_casos.ipynb)

## Pergunta

Como chuva e casos de dengue se relacionam no tempo no painel 2024–2025? Em que
defasagem (lag) a chuva mais se associa aos casos?

## O que este spike faz

Refaz o notebook original de jrsga (branch `feature/sp1-ccf-chuva-casos`), que
usava dois XLSX soltos, agregação mensal e caminho absoluto para um clone
pessoal. Esta versão usa as fontes versionadas (`sinan_bairro_se_2016_2025.csv`,
`chuva_ds_se_2016_2025.csv`) e o painel semanal
(`analise_bairro.montar_painel_semanal`), sem XLSX e sem rede.

## Dados e método

- **Unidade:** município por semana (casos somados nos 94 bairros; chuva = média
  dos 8 Distritos Sanitários), 2024–2025 (105 semanas).
- **Casos:** 2.604 em 2024 e 5.625 em 2025 (US04, notificados não descartados).
- **ACF:** autocorrelação de casos e de chuva até lag 20.
- **CCF:** correlação de Pearson `corr(casos[t], chuva[t-k])` para lag 0–8, com
  pares completos (semanas sem chuva saem só daquele lag).
- **Sensibilidade:** CCF após remover a climatologia semanal (média da mesma
  semana epidemiológica em 2024–2025), para separar associação defasada de
  calendário sazonal comum.

## Resultado

**Autocorrelação:** casos têm memória forte (ACF lag 1 = 0,88; lag 4 = 0,68);
chuva decai mais rápido (lag 1 = 0,49; lag 4 = 0,20).

**CCF bruta** (calendário + efeito defasado):

| lag | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rho | 0,117 | 0,150 | 0,228 | 0,235 | 0,218 | 0,248 | 0,319 | 0,365 | **0,435** |

A associação bruta **cresce com o lag** e atinge o máximo em lag 8 — padrão de
calendário sazonal (as duas séries sobem juntas ao longo do ano), não
necessariamente efeito defasado de 8 semanas.

**CCF dessazonalizada** (fora do calendário):

| lag | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rho | 0,275 | 0,287 | **0,347** | 0,285 | 0,191 | 0,146 | 0,218 | 0,289 | 0,287 |

Depois de tirar a sazonalidade, o pico muda para **lag 2–3** (rho ≈ 0,35) e
decai a partir de lag 4. Ou seja: fora do calendário, o sinal defasado de chuva
sobre casos é mais curto (≈ 2–3 semanas) do que a CCF bruta sugeria.

## Leitura

1. A CCF bruta é dominada pela sazonalidade comum (cresce até lag 8).
2. A CCF dessazonalizada é mais informativa para a US17: o sinal defasado é
   curto, com pico em **lag 2–3**.
3. Correlação não é causalidade: serve para gerar hipótese de feature defasada,
   não para afirmar que chuva causa casos.

## Limitações

- Apenas 2 anos (105 semanas): a climatologia semanal tem no máximo 2 valores por
  SE, então a dessazonalização é grosseira.
- Chuva é a média municipal entre DS, sem capturar variação espacial.
- Pearson assume relação linear; a US17 usa Spearman e corrige por BH.
- Semana de notificação, não de sintomas; o lag real pode ser maior.

## Artefatos

- Notebook executado: [`backend/notebooks/sp1_ccf_chuva_casos.ipynb`](../../backend/notebooks/sp1_ccf_chuva_casos.ipynb)
- Base de dados: [`backend/notebooks/analise_bairro.py`](../../backend/notebooks/analise_bairro.py)
