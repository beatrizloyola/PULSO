# US17 — Correlação defasada (clima × casos)

**Sprint 2 · Must · 5 pts · Squad Inteligência · jrsga · 06/12/2026**
**Status:** parcial (ovitrampas ausentes) · **Script:** [`backend/scripts/gerar_correlacao_defasada.py`](../../backend/scripts/gerar_correlacao_defasada.py)

## Pergunta

Com quantas semanas de antecedência chuva e temperatura sinalizam aumento de
casos, por Distrito Sanitário?

## Dados e método

- **Séries:** casos e chuva por DS, temperatura municipal, 2016–2025
  (US04/US05/US10), população proxy 2010.
- **Dessazonalização:** subtrai a climatologia semanal (média da mesma semana
  epidemiológica), para separar o sinal defasado do calendário comum.
- **CCF:** Spearman de `casos[t]` contra `clima[t−lag]`, lags 0–8, pares
  completos; **p corrigido por Benjamini-Hochberg** por variável.
- **Chuva ausente é falha de cobertura (1.111/4.176), nunca zero.**

> **Ovitrampas (US12) não existem na base.** O script aceita um CSV opcional
> (`--ovitrampas`, colunas `ds, semana, ipo, ido`); sem ele, registra
> `ovitrampas = indisponível` e não inventa série.

## Resultado

**Melhor lag por DS (chuva):**

| DS | Melhor lag | rho | q | Significativo |
|---:|---:|---:|---:|---|
| 1 | 3 | 0,100 | 0,180 | não |
| 2 | 3 | 0,150 | 0,067 | não |
| 3 | 7 | −0,121 | 0,180 | não |
| 4 | 0 | −0,028 | 0,908 | não |
| 5 | 6 | −0,077 | 0,362 | não |
| 6 | 8 | 0,089 | 0,325 | não |
| 7 | 7 | 0,063 | 0,536 | não |
| **8** | **2** | **0,190** | **0,007** | **sim** |

**Temperatura:** nenhum DS com associação defasada significativa após BH (|rho|
máximo ≈ 0,13, q ≥ 0,14).

## Leitura

O sinal defasado de chuva por DS é **fraco e heterogêneo**: só o DS 8 mostra
associação significativa (lag 2, rho = 0,19). A temperatura municipal não
sinaliza com antecedência. Isso é coerente com o SP-1, que encontrou sinal
defasado curto (lag 2–3) apenas no município, e não deve ser lido como efeito
causal — correlação defasada é triagem de feature, não prova de causalidade.

## Limitações

- Chuva ausente é falha de cobertura (1.111/4.176 registros); semanas sem chuva
  saem do lag correspondente.
- Ovitrampas ausentes (US12) — a dimensão mais específica de antecipação
  entomológica fica de fora.
- 2020 tem subnotificação/COVID.
- População proxy 2010 (US08 pendente); a incidência acompanha.
- Correlação defasada não é causalidade.

## Artefatos

- Correlações: [`us17_correlacoes.csv`](../../backend/notebooks/saidas/us17_correlacoes.csv)
- Resumo (melhor lag): [`us17_resumo.csv`](../../backend/notebooks/saidas/us17_resumo.csv)
- Heatmap: [`us17_heatmap_lag_ds.png`](../../backend/notebooks/saidas/us17_heatmap_lag_ds.png)
- Metadados: [`us17_meta.json`](../../backend/notebooks/saidas/us17_meta.json)

Reprodução: `cd backend && python scripts/gerar_correlacao_defasada.py`
