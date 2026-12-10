# US15 — Relatório de qualidade de dados

**Sprint 2 · Should · 3 pts · Squad Inteligência · jrsga · 03/12/2026**
**Status:** concluído · **Script:** [`backend/scripts/gerar_qualidade.py`](../../backend/scripts/gerar_qualidade.py)

## Pergunta

Onde faltam dados e onde há outliers nas fontes usadas pelo Squad Inteligência,
por fonte, variável, Distrito Sanitário e ano?

## Dados e método

- **Fontes auditadas:** SINAN (US04, casos), chuva (US05, por DS), temperatura
  (US10, municipal), IDH 2010 (US09), população proxy 2010 e território (área).
- **Faltante:** chuva `chuva_mm` NaN **ou** `completa == False` é falha de
  cobertura; caso ausente no SINAN é **zero** (sem notificação), não faltante.
- **Outlier:** regra IQR — abaixo de Q1 − 1,5·IQR ou acima de Q3 + 1,5·IQR,
  calculado por DS para as fontes transversais.
- **Granularidade:** uma linha por `fonte × variável × DS × ano`. Fontes
  transversais usam `ano = 2010` (referência).

## Resultado

| Fonte | n esperado | Faltantes | % | Outliers | Leitura |
|---|---:|---:|---:|---:|---|
| SINAN (casos) | 49.068 | 0 | 0,0% | 5.554 | zero é valor, não falta |
| Chuva | 4.176 | **1.111** | **26,6%** | 239 | falha estrutural de cobertura |
| Temperatura | 522 | 0 | 0,0% | 0 | completa |
| IDH 2010 | 94 | 0 | 0,0% | 2 | completa |
| População proxy | 94 | 0 | 0,0% | 11 | proxy 2010 (US08 pendente) |
| Território (área) | 94 | 0 | 0,0% | 8 | completa |

**Chuva por ano (% faltante):** 2019 (40,4%) e 2025 (48,8%) são os piores; 2021
(4,3%) é o melhor. A falha é estrutural — semanas sem cobertura de estação — e
**não** deve ser preenchida com zero.

**SINAN:** 640 semanas-sem-notificação em nível de DS (nenhum bairro do DS
notificou naquela semana). No CSV bruto, **33 grafias** de bairro ficam fora do
lookup canônico, somando **36 casos (0,09%)**; o painel canônico as descarta.

**2020:** 1.651 casos, compatível com subnotificação/COVID — não é um ano
"normal" para referência.

## Limitações

- Chuva ausente é falha de cobertura, não zero; imputar seria errado.
- Outliers por IQR são sensíveis à assimetria (casos e chuva são muito
  assimétricos e zero-inflados).
- População é proxy 2010; a "incidência" derivada muda quando a US08 chegar.
- Ovitrampas (US12), LST (US11) e intermitência (US13) não têm dado na base e,
  portanto, não há o que auditar.

## Artefatos

- Tabela: [`us15_qualidade.csv`](../../backend/notebooks/saidas/us15_qualidade.csv)
- Resumo por fonte: [`us15_resumo_fonte.csv`](../../backend/notebooks/saidas/us15_resumo_fonte.csv)
- Heatmaps: [`faltantes`](../../backend/notebooks/saidas/us15_faltantes_heatmap.png) · [`outliers`](../../backend/notebooks/saidas/us15_outliers_heatmap.png)
- Metadados: [`us15_meta.json`](../../backend/notebooks/saidas/us15_meta.json)

Reprodução: `cd backend && python scripts/gerar_qualidade.py`
