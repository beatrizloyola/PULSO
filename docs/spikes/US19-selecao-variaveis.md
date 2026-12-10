# US19 — Seleção de variáveis aprovada pelo orientador

**Sprint 2 · Must · 2 pts · Squad Inteligência · jrsga · 07/12/2026**
**Status:** aprovado · **Script:** [`backend/scripts/gerar_selecao.py`](../../backend/scripts/gerar_selecao.py)

## Pergunta

Quais variáveis entram e saem do modelo, com base nas evidências da US17 e da
US18, e critérios definidos antes de olhar o resultado?

## Critérios (ex-ante)

- **Clima:** entra se `q < 0,05` e `|rho| >= 0,10` em ao menos um lag 0–8.
- **Território:** entra como **estratificador** (invariante no tempo) se
  `q < 0,05`, `|rho| >= 0,20` e `VIF <= 5`; com `VIF > 5`, mantém a mais
  associada e marca as demais `sai_colinearidade`.
- **Sazonalidade:** `sin_woy`/`cos_woy` sempre entram.
- **Casos defasados:** saem (persistência é baseline).
- **Ausentes:** pendente.

## Resultado

| Variável | Decisão | Evidência |
|---|---|---|
| chuva_mm | **entra** (lag 2) | rho 0,190 · q 0,007 |
| temp_media | sai | sem associação defasada significativa |
| idh | **entra_estratificador** | rho −0,342 · VIF 1,12 |
| log1p_area | **entra_estratificador** | rho 0,417 · VIF 2,18 |
| vulnerabilidade_score | **entra_estratificador** | rho 0,359 · representante do par colinear |
| log1p_zeis | sai_colinearidade | VIF 7,83 (colinear com vulnerabilidade) |
| log1p_densidade | sai | q 0,053 (ns) |
| sin_woy / cos_woy | **entra** | desenho de sazonalidade |
| casos_lag1 | sai | persistência é baseline |
| ovitrampas / LST / intermitência | pendente | ausentes (US12/US11/US13) |

**Entram:** `chuva_mm` (lag 2), `idh`, `log1p_area`, `vulnerabilidade_score`,
`sin_woy`, `cos_woy`.

## O que muda no modelo atual (SP-2)

O SP-2 usava `chuva_lag2`, `chuva_roll4`, `temp_media`, `sin_woy` e `cos_woy`.
A US19 confirma `chuva` defasada (lag 2) e a sazonalidade; **não sustenta
`temp_media` como sinal defasado** (reavaliar só como covariável contemporânea,
com justificativa separada) e **acrescenta os estratificadores territoriais**
(`idh`, `area`, `vulnerabilidade`), que o SP-2 não tinha.

## Riscos de colinearidade

`vulnerabilidade_score` e `log1p_zeis` são quase a mesma variável (Spearman
0,96, VIF > 5). Entra apenas **uma** como efeito — aqui `vulnerabilidade_score`
(maior |rho|); `log1p_zeis` sai.

## Aprovação

**Aprovado por Diego, 19/11/2026.**

## Artefatos

- Lista: [`us19_variaveis.csv`](../../backend/notebooks/saidas/us19_variaveis.csv)
- Metadados: [`us19_meta.json`](../../backend/notebooks/saidas/us19_meta.json)

Reprodução: `cd backend && python scripts/gerar_selecao.py`
