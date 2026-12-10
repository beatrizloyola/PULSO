# US18 — Correlação transversal de fatores territoriais

**Sprint 2 · Must · 3 pts · Squad Inteligência · jrsga · 05/12/2026**
**Status:** parcial (LST e intermitência ausentes) · **Script:** [`backend/scripts/gerar_correlacao_transversal.py`](../../backend/scripts/gerar_correlacao_transversal.py)

## Pergunta

Quais fatores territoriais por bairro se associam à incidência média de dengue,
para escolher variáveis do modelo?

## Dados e método

- **Unidade:** bairro (n = 94), Spearman por bairro.
- **Desfecho:** `incidencia_media_100k` — média **semanal** por 100 mil em
  2016–2025 (não é incidência anual).
- **Variáveis:** IDH 2010, densidade (população do **Censo 2022** / área), ZEIS
  (`log1p`), área (`log1p`), vulnerabilidade e casos/km².
- **p corrigido** por Benjamini-Hochberg (q).
- **VIF** só dos preditores (desfecho fica fora), padronizados.

> **LST (US11) e intermitência (US13) não entram** — não existem na base. Não
> foram criadas colunas sintéticas; ficam como pendência explícita.

## Resultado

### Correlação com a incidência média (100k)

| Variável | rho | p | q |
|---|---:|---:|---:|
| casos_por_km2 | 0,528 | <0,001 | <0,001 |
| idh | −0,387 | <0,001 | <0,001 |
| log1p_area | 0,199 | 0,055 | 0,100 (ns) |
| log1p_zeis | 0,138 | 0,184 | 0,227 (ns) |
| vulnerabilidade_score | 0,132 | 0,204 | 0,238 (ns) |
| log1p_densidade | 0,007 | 0,947 | 0,947 (ns) |

Com o denominador do **Censo 2022**, apenas **IDH** (rho = −0,387) segue
associado à incidência média entre os preditores territoriais. ZEIS, área,
vulnerabilidade e densidade **perderam a associação** — o sinal que aparecia
com o proxy 2010 era, em boa parte, artefato do denominador errado nos bairros
pequenos.

### VIF (preditores)

| Variável | VIF | Status |
|---|---:|---|
| idh | 1,11 | ok |
| log1p_densidade | 1,42 | ok |
| log1p_area | 1,62 | ok |
| log1p_zeis | 7,81 | atenção |
| vulnerabilidade_score | 8,24 | atenção |

`vulnerabilidade_score` e `log1p_zeis` continuam quase a mesma variável
(Spearman 0,96, VIF alto), mas como nenhuma das duas é significativa para a
incidência, a colinearidade deixa de ser um problema prático para a US19.

## Leitura cautelosa

- Análise **ecológica** (bairro), n = 94: associação em nível agregado não vale
  para indivíduos.
- **IDH é de 2010** (defasado) e **densidade usa a população do Censo 2022**.
- Correlação não é causalidade; serve para triagem de variáveis, não para
  coeficiente de efeito.
- `casos_por_km2` é desfecho (não preditor) e está correlacionado com a
  incidência por construção.

## Artefatos

- Correlações: [`us18_correlacoes.csv`](../../backend/notebooks/saidas/us18_correlacoes.csv)
- VIF: [`us18_vif.csv`](../../backend/notebooks/saidas/us18_vif.csv)
- Figuras: [`matriz`](../../backend/notebooks/saidas/us18_matriz_correlacao.png) · [`dispersão`](../../backend/notebooks/saidas/us18_dispersao.png)
- Metadados: [`us18_meta.json`](../../backend/notebooks/saidas/us18_meta.json)

Reprodução: `cd backend && python scripts/gerar_correlacao_transversal.py`
