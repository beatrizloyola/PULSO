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
| idh | **entra_estratificador** | rho −0,387 · VIF 1,11 |
| log1p_area | sai | q 0,100 (ns) |
| log1p_zeis | sai | q 0,227 (ns) |
| vulnerabilidade_score | sai | q 0,238 (ns) |
| log1p_densidade | sai | q 0,947 (ns) |
| sin_woy / cos_woy | **entra** | desenho de sazonalidade |
| casos_lag1 | sai | persistência é baseline |
| ovitrampas / LST / intermitência | pendente | ausentes (US12/US11/US13) |

**Entram:** `chuva_mm` (lag 2), `idh`, `sin_woy`, `cos_woy`.

## O que muda no modelo atual (SP-2)

O SP-2 usava `chuva_lag2`, `chuva_roll4`, `temp_media`, `sin_woy` e `cos_woy`.
A US19 confirma `chuva` defasada (lag 2) e a sazonalidade; **não sustenta
`temp_media` como sinal defasado** (reavaliar só como covariável contemporânea,
com justificativa separada). Com o Censo 2022, os estratificadores territoriais
se reduzem a **`idh`**: área, ZEIS e vulnerabilidade perderam a associação com a
incidência (ver US18).

## Riscos de colinearidade

`vulnerabilidade_score` e `log1p_zeis` continuam quase a mesma variável
(Spearman 0,96, VIF > 5), mas como **nenhuma** é significativa para a
incidência, nenhuma entra — a colinearidade deixa de ser um problema prático
para a lista final.

## Aprovação

**Aprovado por Diego, 19/11/2026.**

## Artefatos

- Lista: [`us19_variaveis.csv`](../../backend/notebooks/saidas/us19_variaveis.csv)
- Metadados: [`us19_meta.json`](../../backend/notebooks/saidas/us19_meta.json)

Reprodução: `cd backend && python scripts/gerar_selecao.py`
