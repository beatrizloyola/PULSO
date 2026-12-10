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
- **Variáveis:** IDH 2010, densidade proxy (`populacao 2010 / area`), ZEIS
  (`log1p`), área (`log1p`), vulnerabilidade e casos/km².
- **p corrigido** por Benjamini-Hochberg (q).
- **VIF** só dos preditores (desfecho fica fora), padronizados.

> **LST (US11) e intermitência (US13) não entram** — não existem na base. Não
> foram criadas colunas sintéticas; ficam como pendência explícita.

## Resultado

### Correlação com a incidência média (100k)

| Variável | rho | p | q |
|---|---:|---:|---:|
| casos_por_km2 | 0,551 | <0,001 | <0,001 |
| log1p_area | 0,417 | <0,001 | <0,001 |
| vulnerabilidade_score | 0,359 | <0,001 | 0,001 |
| idh | −0,342 | 0,001 | 0,002 |
| log1p_zeis | 0,331 | 0,001 | 0,002 |
| log1p_densidade | −0,223 | 0,030 | 0,053 (ns) |

Bairros maiores, com mais ZEIS e mais vulnerabilidade têm incidência média mais
alta; bairros com IDH maior têm incidência menor. A densidade proxy não é
significativa após correção (q = 0,053).

### VIF (preditores)

| Variável | VIF | Status |
|---|---:|---|
| idh | 1,12 | ok |
| log1p_densidade | 1,85 | ok |
| log1p_area | 2,18 | ok |
| log1p_zeis | 7,83 | atenção |
| vulnerabilidade_score | 8,03 | atenção |

`vulnerabilidade_score` e `log1p_zeis` são quase a mesma variável (Spearman
0,96) e têm VIF alto — **entram como efeito principal apenas uma das duas**, ou
combinadas como um único eixo de ZEIS/vulnerabilidade.

## Leitura cautelosa

- Análise **ecológica** (bairro), n = 94: associação em nível agregado não vale
  para indivíduos.
- **IDH é de 2010** e **densidade usa população proxy 2010** (US08 pendente) —
  os valores mudam quando a população oficial chegar.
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
