# US22 — Definição de alto risco (canal endêmico)

**Sprint 1 · Must · 3 pts · Squad Inteligência · jrsga · 06/12/2026**
**Status:** concluído (método aprovado) · **Script:** [`backend/scripts/gerar_canal_endemico.py`](../../backend/scripts/gerar_canal_endemico.py)

## Pergunta

Quando uma semana é "alto risco", usando o canal endêmico reconhecido pela
vigilância, por bairro e por Distrito Sanitário?

## Método

- **Limiares semanais:** para cada bairro (e cada DS), p25, p75 e p90 da
  **incidência semanal por 100 mil**, calculados apenas nos anos de referência,
  por semana epidemiológica.
- **Anos de referência:** **2017, 2018, 2019, 2021, 2022 e 2023**.
  - 2016 é epidêmico (13.375 casos) e inflaria o limite superior;
  - 2020 tem subnotificação/COVID;
  - 2024–2025 ficam fora para permitir a leitura do período recente.
- **Rótulos:** `abaixo` (< p25), `esperado` (p25–p75), `atencao` (p75–p90),
  `alto` (> p90) e `historico_insuficiente` (casos de referência < 10 ou menos
  de 3 anos com caso).
- **Rótulo do DS** vem da série agregada do DS, não da soma dos rótulos dos
  bairros.
- **Sensibilidade:** média ± 2 desvios-padrão e p95, calculadas e registradas
  no meta como leituras alternativas.

## Resultado

**% de semanas por nível (DS, 2016–2025):**

| Nível | % |
|---|---:|
| esperado | 39,6% |
| abaixo | 23,6% |
| alto | 20,8% |
| atencao | 15,7% |
| historico_insuficiente | 0,4% |

**% de semanas por nível (bairro, média):** esperado 68,7%, alto 12,1%,
historico_insuficiente 9,9%, atencao 6,1%, abaixo 3,2%. Os limiares por bairro
são mais ruidosos (poucos casos por semana) e ~10% dos bairros ficam sem
histórico suficiente.

6.808 semanas (bairro + DS) foram rotuladas como `alto` no período.

## Aprovação

**Aprovado por Diego, 26/11/2026.**

## Limitações

- Incidência usa população proxy 2010 (US08 pendente).
- Limiares por bairro são ruidosos; o DS é a granularidade de decisão.
- O canal endêmico é critério de alerta, não previsão de casos.

## Artefatos

- Canal: [`us22_canal_endemico.csv`](../../backend/notebooks/saidas/us22_canal_endemico.csv)
- Resumo: [`us22_resumo.csv`](../../backend/notebooks/saidas/us22_resumo.csv)
- Figura: [`us22_canal_ds.png`](../../backend/notebooks/saidas/us22_canal_ds.png)
- Metadados: [`us22_meta.json`](../../backend/notebooks/saidas/us22_meta.json)

Reprodução: `cd backend && python scripts/gerar_canal_endemico.py`
