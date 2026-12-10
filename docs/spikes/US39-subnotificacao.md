# US39 — Indicador de possível subnotificação por bairro

**Sprint 3 · Should · 5 pts · Squad Inteligência · João Euclides · 09/12/2026**
**Linear:** [PUL-61](https://linear.app/pulso-si/issue/PUL-61/us39-indicador-de-possivel-subnotificacao-por-bairro) ·
**Usa:** US04, US08, US09, US20, US21, US24 · **Alimenta:** US22, US26, US31, US35

## Pergunta

Um bairro com poucos casos tem risco baixo de verdade ou casos que não chegam ao
SINAN? Quais bairros têm menos casos notificados do que os pares com o mesmo
clima, o mesmo DS e o mesmo perfil territorial, e qual hipótese explica melhor
cada um?

## Hipóteses

| Hipótese | Ideia | Como é testada |
|---|---|---|
| **H1 — rede privada** | Bairros de renda alta usam plano de saúde e laboratório particular, que notificam menos | H3 **e** (IDH acima do p75 dos bairros **ou** fração de notificação não pública acima do p75) |
| **H2 — ilha cercada de casos** | Bairro com poucos casos cercado de vizinhos com muitos casos | LISA "baixo-alto" (LH) da US20 em ≥ 3 temporadas **e** razão mediana < 1 |
| **H3 — perfil parecido, poucos casos** | Bairro abaixo dos bairros do mesmo DS e do mesmo perfil | "abaixo" em ≥ 3 temporadas **e** em ≥ 60% das temporadas avaliadas |

H2/H3 sem H1 recebem a leitura **"possível falha de acesso ou de vigilância"**;
com H1, **"possível notificação baixa da rede privada"**. A ação muda: busca
ativa na rede pública num caso, cobrar notificação da rede privada no outro.

## Dados e método

### 1. Esperado pelos pares

- **Painel:** o mesmo da US24 (US04 2016–2025, chuva por DS, temperatura,
  população do Censo 2022), só bairro-semanas com chuva completa.
- **Modelo:** NB2 com offset `log(população)`, as features da US24
  (`chuva_lag2`, `chuva_roll4`, `temp_media`, `sin_woy`, `cos_woy`) e **efeitos
  fixos de DS e de perfil** (cluster da US21). O esperado de um bairro é o que os
  pares do mesmo DS e perfil, com a mesma população, produziriam naquela semana.
- **Fora da amostra:** cada temporada 2018–2025 é prevista por um modelo treinado
  só nas anteriores (harness da US24). 2017 fica fora: só 48 semanas de treino.
- **Recalibração:** o esperado de cada temporada é multiplicado por `ΣO/ΣE` da
  própria temporada. A razão mede o bairro contra os pares, não o erro de nível
  da cidade num ano epidêmico.
- **Ajuste:** as features contínuas são padronizadas com média e desvio do
  treino, e o BFGS parte do ajuste Poisson. O modelo é o mesmo (há intercepto);
  sem a padronização, a NB2 com dummies perde precisão e falha em alguns folds.

### 2. Suavização (Bayes empírico)

Gama-Poisson por temporada (Marshall, 1991): a priori é estimada por momentos
entre os 94 bairros e a posterior de cada um é `Gama(α + O, β + E)`. Bairro
pequeno com razão extrema encolhe para 1. Uma temporada é **"abaixo"** quando
`P(θ < 1) ≥ 0,95` **e** a razão suavizada é ≤ 0,5 (no máximo metade dos pares).

### 3. Notificação e rede (SINAN bruto + CNES)

- **SINAN:** os mesmos CSVs anuais do CKAN usados pela US04, com o mesmo filtro
  de residência (`ID_MN_RESI`). 2016–2020 têm outro esquema de colunas
  (`co_unidade_notificacao`, `dt_diagnostico_sintoma`, `tp_classificacao_final`…),
  resolvido por `build_sinan_historico._col`.
- **CNES:** cadastro nacional do OpenDataSUS (`cnes_estabelecimentos.zip`, junho
  de 2025). A natureza jurídica classifica a unidade notificadora:
  `1xxx`, `2011` (empresa pública, ex.: EBSERH/HC-UFPE) e `2038` (economia mista)
  são **públicas**; o resto de `2xxx` e `4xxx` é **privado**; `3xxx` é **sem fins
  lucrativos** (filantrópicas). "Não pública" = privada + sem fins.
- **Indicadores por bairro × temporada:** fração de notificação não pública e
  privada (todas as notificações), fração descartada, fração confirmada em
  laboratório, fração hospitalizada e atraso mediano (`DT_NOTIFIC − DT_SIN_PRI`,
  0–365 dias), estes quatro só entre não descartadas com o campo informado.

| Temporada | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Cobertura do CNES | 91,1% | 98,7% | 98,1% | 96,3% | 94,0% | 99,8% | 99,8% | 99,9% | 100% | 99,9% |
| Notificação não pública | 16,5% | 9,2% | 18,0% | 12,0% | 11,0% | 10,9% | 23,0% | 36,6% | 30,8% | 23,7% |

A cobertura de 2016 é menor porque o cadastro é de 2025: unidades fechadas antes
disso não aparecem.

### 4. Sinalização sem vazamento

O rótulo de uma temporada-alvo `T` usa **apenas** evidência de temporadas `< T`:
razões, LISA e notificação. O perfil da US21 usa só variáveis territoriais
estáticas, e o IDH é de 2010. O teste canário
(`test_sinalizar_nao_usa_temporada_alvo_nem_futuras`) altera as temporadas ≥ T e
confere que o rótulo de `T` não muda.

## Resultado

### Rótulo vigente (temporada-alvo 2026, evidência 2018–2025)

**8 de 94 bairros** sinalizados: H1 em 1, H2 em 3, H3 em 6.

| Bairro | DS | Perfil | IDH | Hipóteses | Temporadas abaixo | Temporadas LH | Razão mediana | Não pública | Leitura |
|---|---:|---|---:|---|---:|---:|---:|---:|---|
| Curado | 5 | 1 | 0,69 | H3 | 7/8 | 1 | 0,25 | 26% | acesso/vigilância |
| Mustardinha | 5 | 1 | 0,73 | H3 | 6/8 | 1 | 0,31 | 27% | acesso/vigilância |
| **Barro** | 5 | 1 | 0,70 | **H2**;H3 | 5/8 | 7 | 0,31 | 23% | acesso/vigilância |
| Sancho | 5 | 3 | 0,71 | H3 | 6/8 | 0 | 0,31 | 22% | acesso/vigilância |
| **Rosarinho** | 2 | 3 | 0,91 | **H1**;H3 | 5/8 | 0 | 0,32 | 39% | **rede privada** |
| Coqueiral | 5 | 3 | 0,67 | H3 | 7/8 | 0 | 0,33 | 18% | acesso/vigilância |
| **Jiquiá** | 5 | 2 | 0,72 | **H2** | 4/8 | 5 | 0,43 | 18% | acesso/vigilância |
| **Cacote** | 5 | 1 | 0,64 | **H2** | 4/8 | 7 | 0,44 | 6% | acesso/vigilância |

Cortes de H1 na janela vigente: IDH > 0,84 (p75) ou não pública > 33% (p75).

**Leitura:**

- **Sete dos oito ficam no DS 5** (Curado, Mustardinha, Barro, Sancho,
  Coqueiral, Jiquiá, Cacote), todos de IDH baixo. O padrão aponta para
  acesso/vigilância no oeste do DS 5, não para rede privada. Como o efeito de DS
  entra no modelo, eles estão abaixo **dos outros bairros do próprio DS 5**.
- **H1 aparece só em Rosarinho** (IDH 0,91, 39% da notificação fora da rede
  pública).
- **Aflitos, Cabanga, Jaqueira e Ilha do Leite eram artefato do proxy 2010**,
  que inflava a população desses bairros pequenos (Jaqueira 11.249 × 1.342 no
  Censo). Com o Censo, a razão mediana deles sobe para 0,45, 0,72, 0,93 e 0,71,
  e nenhum passa do critério.
- **Barro é o caso mais robusto:** H2 e H3 juntos, LH em 7 temporadas e abaixo
  dos pares em 5.

### Associações (94 bairros, razão suavizada média 2018–2025)

| Fator | Spearman | p | Leitura |
|---|---:|---:|---|
| IDH | −0,211 | 0,041 | renda mais alta, razão menor: apoia H1 |
| Notificação não pública | −0,266 | 0,010 | mais rede privada, razão menor: apoia H1 |
| Fração hospitalizada | −0,252 | 0,015 | razão menor, internação proporcionalmente maior: faltam os leves |
| Atraso mediano | +0,271 | 0,009 | razão maior, atraso maior: provável efeito de volume (epidemia atrasa a notificação) |
| Confirmação laboratorial | −0,079 | 0,452 | sem associação |

As associações são fracas (|ρ| ≤ 0,27), mas as três que apoiam subnotificação
vão na direção esperada. Entre os 8 sinalizados, a mediana da fração
hospitalizada é 10,8%, contra 8,8% nos demais: proporcionalmente mais casos
graves, compatível com casos leves faltando.

### Estabilidade do rótulo walk-forward

| Temporada-alvo | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Temporadas avaliadas | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| Bairros sinalizados | 1 | 2 | 5 | 9 | 15 | 7 | 7 | 8 |

Com 4 ou 5 temporadas, "3 de 4" ou "3 de 5" basta e o rótulo infla (9 e 15).
A partir de 6 temporadas ele estabiliza entre 7 e 8. **Usar o rótulo só com
≥ 6 temporadas avaliadas** (coluna `temporadas_avaliadas`).

## Decisão e recomendação

1. **Publicar o rótulo vigente** (`us39_bairros.csv`) como camada de
   confiabilidade, sem tirar nenhum bairro do ranking de risco.
2. **US22 (canal endêmico):** para os bairros sinalizados, o canal do bairro sai
   baixo por construção; usar o canal do DS/perfil ou mostrar o alerta com o
   rótulo.
3. **US26 (gate):** reportar o recall de alto risco separado para bairros com e
   sem `possivel_subnotificacao`, usando o rótulo da temporada-alvo do fold.
4. **US31/US35:** mostrar a leitura ("rede privada" ou "acesso/vigilância") na
   tela de confiabilidade e listar o rótulo como limitação no model card.
5. **Levar ao orientador:** os limiares (`P(θ<1) ≥ 0,95`, razão ≤ 0,5, 3
   temporadas e 60%, LH ≥ 3, p75) e a classificação do CNES.
6. **Investigar o DS 5** com a coordenação do distrito: sete bairros vizinhos
   abaixo dos pares do próprio distrito é um padrão operacional, não ruído.

## Handoff

`us39_bairros.csv` (94 linhas, temporada-alvo 2026):

| Campo | Uso |
|---|---|
| `key` | chave de join (igual à US20/US21) |
| `possivel_subnotificacao` | rótulo |
| `hipoteses` | `H1`, `H2`, `H3` separados por `;` |
| `leitura` | texto para a tela |
| `temporadas_avaliadas` / `temporadas_abaixo` / `temporadas_lh` | evidência |
| `razao_eb_mediana` | magnitude (1 = igual aos pares) |
| `frac_rede_nao_publica` / `idh` | contexto de H1 |

`us39_sinalizacao.csv` traz o mesmo rótulo para cada temporada-alvo 2019–2026,
para a US26 usar o rótulo do fold sem vazamento.

## Limitações

- **População fixa do Censo 2022:** o mesmo denominador vale para 2016–2025;
  não acompanha o crescimento ou a perda de população de cada bairro no período.
- **O bairro entra no efeito da própria célula DS × perfil:** um bairro muito
  abaixo puxa o efeito para baixo, e a razão fica atenuada (conservadora).
- **Associação ecológica:** o rótulo indica onde investigar, não prova
  subnotificação. Risco baixo de verdade produz o mesmo padrão de casos.
- **Ovitrampas (US12) ainda não comparadas:** é a confirmação externa que
  separa "vetor alto e poucos casos" (subnotificação) de "vetor baixo e poucos
  casos" (risco baixo). Os dados cobrem só 2024–2026 e o agregado por bairro e
  ciclo ainda não está publicado no repositório nem no R2.
- **CNES de 2025 aplicado a 2016–2025:** a natureza de uma unidade pode ter
  mudado, e unidades fechadas antes de 2025 ficam sem classificação (2016: 91%).
- **Clima:** temperatura é um ponto para a cidade e chuva é por DS; o clima não
  diferencia bairros do mesmo DS (US11 traria calor por bairro).
- **LISA da US20 roda sobre casos brutos:** um bairro pouco populoso cercado de
  bairros populosos tende a sair LH; por isso H2 também exige razão < 1.
- **Corte da US24:** semanas com chuva incompleta ficam fora do observado e do
  esperado (o mesmo corte nos dois lados da razão).

## Artefatos e reprodução

```bash
cd backend
source .venv/bin/activate          # requirements-analysis.txt
python scripts/gerar_subnotificacao.py
# smoke test:
python scripts/gerar_subnotificacao.py --temporadas 2024 2025 --sem-figuras --saida /tmp/us39
```

Na primeira execução, o script baixa os CSVs anuais do SINAN (CKAN) e o
cadastro do CNES (~50 MB) para `app/data/cache/` (não versionados). Leva cerca
de 30 s depois disso.

Testes (pulados no CI de ML, que não instala `scipy`/`statsmodels`):

```bash
pytest --noconftest tests/test_subnotificacao.py
```

Saídas em `backend/notebooks/saidas/`:

- Razão por temporada: [`us39_razao_temporada.csv`](../../backend/notebooks/saidas/us39_razao_temporada.csv)
- Notificação e rede: [`us39_notificacao_temporada.csv`](../../backend/notebooks/saidas/us39_notificacao_temporada.csv)
- Rótulo walk-forward: [`us39_sinalizacao.csv`](../../backend/notebooks/saidas/us39_sinalizacao.csv)
- Rótulo vigente (handoff): [`us39_bairros.csv`](../../backend/notebooks/saidas/us39_bairros.csv)
- Associações: [`us39_associacoes.csv`](../../backend/notebooks/saidas/us39_associacoes.csv)
- Razão × IDH: [`us39_razao_vs_idh.png`](../../backend/notebooks/saidas/us39_razao_vs_idh.png)
- Mapa: [`us39_mapa_sinalizacao.png`](../../backend/notebooks/saidas/us39_mapa_sinalizacao.png)
- Metadados: [`us39_meta.json`](../../backend/notebooks/saidas/us39_meta.json)

Código:

- Lógica: [`backend/notebooks/subnotificacao.py`](../../backend/notebooks/subnotificacao.py)
- Pipeline: [`backend/scripts/gerar_subnotificacao.py`](../../backend/scripts/gerar_subnotificacao.py)
- Testes: [`backend/tests/test_subnotificacao.py`](../../backend/tests/test_subnotificacao.py)
