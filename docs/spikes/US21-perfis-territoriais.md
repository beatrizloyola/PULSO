# US21 — Perfis territoriais dos bairros (clusters)

**Sprint 2 · Should · 5 pts · Squad Inteligência · Ariel Cavalcanti · 08/12/2026**
**Operacionaliza:** [SP-5](SP-5-clusterizacao-k.md) · **Alimenta:** US30 e o M2

## Pergunta

Quais bairros do Recife têm perfil socioambiental parecido, para planejar
estratégias por tipo de território? Quantos perfis os proxies atuais sustentam e
eles se distinguem em incidência de dengue?

## O que mudou em relação ao SP-5

O SP-5 provou o método com o painel de notificações (US14) e sem população,
usando casos apenas como desfecho. A US21 operacionaliza o resultado:

- **fontes:** casos da série **US04** (notificados **não descartados**,
  2016–2025) e população do **Censo 2022**; o painel US14 não é usado;
- **população:** Censo 2022 (US08), então a validação externa passa a ser em
  **incidência por 100 mil** e em **casos/km²**, não em casos brutos;
- **nomes gerados por regra**, não por dicionário fixo: faixa de vulnerabilidade
  + área acima/abaixo da mediana dos perfis. Os rótulos por cluster coincidem
  com os do SP-5; muda só a numeração (ver handoff);
- **numeração dos perfis por vulnerabilidade decrescente** (ver o mapa de
  handoff), o que muda os códigos `perfil` do SP-5 para dois clusters;
- artefatos completos: escolha de k, tabela por bairro, GeoJSON, figuras,
  sensibilidades e `us21_meta.json`.

As **variáveis de clusterização são as mesmas do SP-5**, então a composição dos
clusters é idêntica; o que muda é a leitura do desfecho e a numeração.

## Dados e método

- **Unidade:** bairro (n = 94), cadastro canônico `bairros_lookup.json`.
- **Variáveis (padronizadas por z-score):**
  - `vulnerabilidade_score` (25–100; 25 = sem ZEIS, com overrides manuais ≥85);
  - `log1p(zeis_ha)`;
  - `log1p(area_km2)` (SIRGAS 2000 / UTM 25S).
- **Casos e incidência ficam fora da clusterização**, para não criar
  circularidade. Entram só na validação externa.
- **Algoritmo:** Ward (hierárquico). k-means não entra na decisão.
- **Escolha de k:** silhouette para k = 2..8 + estabilidade por **bootstrap**
  (30 reamostragens, ARI contra a solução completa).
- **Critérios ex-ante:** menor cluster ≥ 10 e **ARI no 5º percentil ≥ 0,4**
  (não o mínimo). Entre os admissíveis, maior silhouette.
- **Validação externa:** Kruskal-Wallis dos desfechos entre os clusters:
  - `incidencia_media_100k`: média semanal de `casos / população × 100.000` em
    2024–2025;
  - `casos_por_km2`: média anual de casos em 2024–2025 dividida pela área.
- **População:** Censo 2022 (US08), com a população residente por bairro. Cobre
  os 94 bairros e soma **1.488.920** (total municipal oficial).
- **Cobertura:** 94 bairros, **2.604 casos em 2024** e **5.625 em 2025**. Pau
  Ferro não tem caso no período e entra como zero (93 bairros com casos).

## Resultado

### Escolha de k

| k | Silhouette | Menor cluster | Tamanhos | ARI médio | ARI p05 | % ARI < 0,4 | Admissível |
|---:|---:|---:|---|---:|---:|---:|---|
| 2 | 0,571 | 26 | [68, 26] | 0,740 | 0,385 | 6,7% | ❌ |
| **3** | **0,468** | **19** | **[26, 49, 19]** | **0,700** | **0,509** | **0%** | ✅ |
| 4 | 0,505 | 6 | [49, 6, 19, 20] | 0,805 | 0,551 | 0% | ❌ |
| 5 | 0,528 | 6 | [6, 20, 19, 12, 37] | 0,771 | 0,542 | 3,3% | ❌ |
| 6 | 0,523 | 1 | [19, 20, 5, 12, 37, 1] | — | — | — | ❌ |
| 7 | 0,541 | 1 | [20, 14, 5, 12, 37, 1, 5] | — | — | — | ❌ |
| 8 | 0,537 | 1 | [10, 14, 5, 12, 37, 1, 5, 10] | — | — | — | ❌ |

**k = 3 é o único admissível.** k=2 tem o maior silhouette, mas falha na
estabilidade (ARI p05 = 0,385 e 6,7% dos bootstraps abaixo de 0,4); k ≥ 4 falha
no tamanho do menor cluster (6 ou 1). A partir de k=6 o ARI não é medido: os
clusters já têm um bairro e o bootstrap deixa de informar.

### Perfis encontrados

| Perfil | Cluster | n | Casos médios | Casos/km² | Incidência média | Vulnerabilidade | ZEIS (ha) | Área (km²) | % com ZEIS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Perfil 1 — muito ZEIS / território extenso** | 0 | 26 | 86,98 | 26,85 | 4,68 | 90,03 | 54,66 | 5,36 | 96% |
| **Perfil 2 — ZEIS residual / intermediário** | 2 | 19 | 42,00 | 25,83 | 4,54 | 63,42 | 2,96 | 1,87 | 89% |
| **Perfil 3 — sem ZEIS / território compacto** | 1 | 49 | 21,53 | 28,19 | 5,63 | 25,00 | 0,00 | 0,92 | 0% |

**Como ler "casos/km²":** é a média das densidades por bairro do cluster
(`mean(casos_medios_i / area_km2_i)`), não a razão entre as colunas "Casos
médios" e "Área". A razão dos totais daria outro valor (ex.: 86,98 / 5,36 ≈
16,2 vs 26,85).

Exemplos por perfil (maiores volumes):

| Perfil | Bairros |
|---|---|
| 1 | Boa Viagem, Várzea, Cohab, Imbiribeira, Ibura, Água Fria |
| 2 | Pina, Iputinga, Nova Descoberta, Alto José do Pinho, Caxangá, Macaxeira |
| 3 | Casa Amarela, Cordeiro, Brasília Teimosa, Vasco da Gama, Jordão, Campina do Barreto |

Distribuição por DS:

| Perfil | DS 1 | DS 2 | DS 3 | DS 4 | DS 5 | DS 6 | DS 7 | DS 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 3 | 4 | 0 | 4 | 9 | 3 | 2 | 1 |
| 2 | 1 | 1 | 6 | 4 | 2 | 1 | 0 | 4 |
| 3 | 7 | 13 | 10 | 4 | 5 | 1 | 2 | 7 |

O perfil 3 (compacto/sem ZEIS) é o mais numeroso e se espalha por todos os DS,
com peso no DS 2 e no DS 3. O perfil 1 se concentra no DS 5 e nos bairros
extensos do DS 4/6/7.

### Validação externa

| Métrica | H | p |
|---|---:|---:|
| Incidência média (2024–2025) | 0,042 | 0,9793 |
| Casos por km² | 0,458 | 0,7955 |

**Leitura:** com o Censo 2022, **não há mais diferença de incidência entre os
perfis** (p = 0,979) e tampouco em **casos/km²** (p = 0,795). A diferença de
incidência que aparecia com o proxy 2010 (p = 0,042) era **artefato do
denominador errado** nos bairros pequenos. Com o denominador oficial, os três
perfis deixam de se distinguir no desfecho — o que enfraquece o uso dos perfis
como sinal de risco, e é exatamente o que a US18/US19 corroboram (só IDH segue
associado à incidência).

> **Cautela:** a ausência de diferença (p = 0,979) é um resultado válido e deve
> ser reportada como tal — não significa "perfis iguais em tudo", apenas que
> esses três proxies territoriais não separam incidência com o denominador
> oficial.

### Sensibilidade

Mesmo k=3, especificações alternativas:

| Especificação | Silhouette | Menor cluster | Tamanhos |
|---|---:|---:|---|
| Territorial (primário) | 0,468 | 19 | [26, 49, 19] |
| + histórico de surto | 0,584 | 10 | [25, 59, 10] |
| + casos médios (circular) | 0,408 | 10 | [59, 25, 10] |
| + IDH 2010 (US09) | 0,417 | 25 | [40, 29, 25] |

- **Histórico de surto** aumenta o silhouette, mas é derivado do próprio
  desfecho e por isso fica fora do modelo primário.
- **Casos médios** derruba o silhouette e cria circularidade explícita.
- **IDH** mantém k=3 admissível (menor cluster 25), mas muda a composição:
  ainda não é variável aprovada (US19) e entra apenas como sensibilidade.

## Decisão e recomendação

1. **Adotar Ward com k = 3 como v1 da US21**, com a regra de admissibilidade
   documentada (silhouette + ARI p05 + tamanho mínimo).
2. **Publicar os três perfis com os nomes do SP-5** — eles descrevem proxies
   territoriais (ZEIS e área), não risco final.
3. **Levar `key`, `cluster`, `perfil` e `perfil_nome` para a US30** e usar
   `key` como chave e `cluster` como id estável, nunca o código `perfil` antigo
   do SP-5.
4. **US08 (Censo 2022) já aplicada.** A composição dos clusters e o k não
   mudaram; o denominador oficial alterou só a leitura de incidência. Reexecutar
   na S2 quando chegarem US11 (LST), US13 (intermitência) e US18/US19.
5. **Ler o p = 0,979 como resultado, não como pendência.** Com o Censo 2022 não
   há diferença de incidência entre os perfis; em casos/km² também não
   (p = 0,795).
6. **Não promover os perfis para serving.** Eles alimentam dashboard e
   planejamento; o modelo servido continua sendo o forecast (US26).

## Handoff para a US30

O contrato é o mesmo do mock `sp5_bairros_clusters.csv`, mas a **numeração dos
perfis mudou** (agora ordenada por vulnerabilidade decrescente). O join correto é
por `key` e `cluster`; `perfil`/`perfil_nome` são rótulos de exibição.

| Cluster | SP-5 `perfil` | US21 `perfil` | `perfil_nome` |
|---:|---:|---:|---|
| 0 | 1 | 1 | Perfil 1 — muito ZEIS / território extenso |
| 1 | 2 | 3 | Perfil 3 — sem ZEIS / território compacto |
| 2 | 3 | 2 | Perfil 2 — ZEIS residual / intermediário |

`us21_bairros.csv` (94 linhas):

| Campo | Tipo | Uso |
|---|---|---|
| `key` | string | chave normalizada (join) |
| `bairro_id` | string | id do cadastro canônico |
| `bairro` | string | exibição |
| `ds` / `rpa` | string | agregação territorial |
| `cluster` | int | id do cluster (0..k-1) |
| `perfil` | int | 1..k, ordenado por vulnerabilidade |
| `perfil_nome` | string | rótulo de domínio |
| `casos_2024` / `casos_2025` | int | casos US04 no ano |
| `casos_medios` | float | média anual dos dois anos |
| `casos_por_km2` | float | `casos_medios / area_km2` |
| `incidencia_media_100k` | float | média semanal de incidência |
| `vulnerabilidade_score` | float | proxy do lookup |
| `zeis_ha` | float | ZEIS do lookup |
| `area_km2` | float | área do polígono |
| `populacao` | float | Censo 2022 (US08) |

`us21_perfis_bairros.geojson` tem 94 features, CRS84/EPSG:4326 e as propriedades
`key`, `bairro`, `ds`, `cluster`, `perfil`, `perfil_nome`, `casos_medios`,
`casos_por_km2`, `incidencia_media_100k`, `vulnerabilidade_score`, `zeis_ha`,
`area_km2`.

O CSV e o GeoJSON trazem `cluster` e `perfil`; o mapa pode consumir o GeoJSON
direto, e as demais colunas (casos por ano, população) ficam no CSV.

## Limitações

- **População:** a incidência usa a população residente do Censo 2022 (US08);
  os perfis não mudam, mas a leitura de incidência depende desse denominador.
- **Fonte de casos:** a US04 exclui notificações descartadas; o painel US14
  (todas as notificações) não é usado aqui. Não misturar com números do SP-5.
- **Três proxies, dois quase discretos:** `vulnerabilidade_score` e `log_zeis`
  são quase a mesma variável (Spearman 0,96 por construção); na prática a
  clusterização tem dois eixos, ZEIS e área. O silhouette de 0,468 é moderado.
- **"Sem ZEIS" não é literal em todo bairro de outros perfis:** o lookup tem
  overrides manuais de vulnerabilidade (ex.: Alto José do Pinho, 85 com 0 ha).
  Os nomes descrevem o proxy, não uma auditoria de ZEIS.
- **Casos/km² não é densidade populacional:** é casos por área, não por pessoa;
  ele não mede risco individual nem densidade de habitantes.
- **k = 3 é condicionado aos dados atuais**, não uma verdade do território.
- **Sem diferença externa:** p = 0,979 em incidência e p = 0,795 em casos/km²;
  os perfis não separam o desfecho com o denominador oficial.
- **Ecológico/MAUP:** vale para bairros, não para indivíduos, e depende da malha.
- **Associação não é causalidade.**

## Artefatos e reprodução

```bash
cd backend
source .venv/bin/activate          # ambiente de requirements-analysis.txt
python scripts/gerar_perfis.py     # k=2..8, bootstrap 30, seed 42
# ou só checagem rápida:
python scripts/gerar_perfis.py --n-bootstrap 5
```

Testes (não rodam no CI de ML, que não instala `scipy`/`geopandas`):

```bash
pytest --noconftest tests/test_analise_bairro.py tests/test_perfis.py tests/test_gerar_perfis.py
```

Saídas em `backend/notebooks/saidas/`:

- Escolha de k: [`us21_escolha_k.csv`](../../backend/notebooks/saidas/us21_escolha_k.csv)
- Bairros × perfil (handoff): [`us21_bairros.csv`](../../backend/notebooks/saidas/us21_bairros.csv)
- Perfis: [`us21_perfis.csv`](../../backend/notebooks/saidas/us21_perfis.csv)
- Validação externa: [`us21_validacao_externa.csv`](../../backend/notebooks/saidas/us21_validacao_externa.csv)
- Sensibilidade: [`us21_sensibilidade.csv`](../../backend/notebooks/saidas/us21_sensibilidade.csv)
- GeoJSON: [`us21_perfis_bairros.geojson`](../../backend/notebooks/saidas/us21_perfis_bairros.geojson)
- Silhouette por k e estabilidade: [`us21_silhouette_por_k.png`](../../backend/notebooks/saidas/us21_silhouette_por_k.png)
- Dendrograma: [`us21_dendrograma.png`](../../backend/notebooks/saidas/us21_dendrograma.png)
- Silhouette por bairro: [`us21_silhouette_clusters.png`](../../backend/notebooks/saidas/us21_silhouette_clusters.png)
- Mapa dos perfis: [`us21_mapa_perfis.png`](../../backend/notebooks/saidas/us21_mapa_perfis.png)
- Metadados: [`us21_meta.json`](../../backend/notebooks/saidas/us21_meta.json)

Código:

- Base compartilhada: [`backend/notebooks/analise_bairro.py`](../../backend/notebooks/analise_bairro.py)
- Lógica dos perfis: [`backend/notebooks/perfis.py`](../../backend/notebooks/perfis.py)
- Pipeline: [`backend/scripts/gerar_perfis.py`](../../backend/scripts/gerar_perfis.py)
- Testes: [`backend/tests/test_analise_bairro.py`](../../backend/tests/test_analise_bairro.py),
  [`backend/tests/test_perfis.py`](../../backend/tests/test_perfis.py) e
  [`backend/tests/test_gerar_perfis.py`](../../backend/tests/test_gerar_perfis.py)

## Fala de 15 min (roteiro)

1. Clusterizamos os 94 bairros com três proxies territoriais, padronizados, sem
   usar casos — casos só validam.
2. O silhouette sozinho prefere k=2, mas k=2 é instável (ARI p05 = 0,385); k ≥ 4
   cria clusters menores que 10 bairros. k=3 é o único admissível.
3. Os três perfis se separam em **incidência** (p = 0,042), não em **casos/km²**
   (p = 0,795): é sinal de volume por habitante, não de intensidade territorial.
4. O perfil 3 (compacto/sem ZEIS, 49 bairros) tem a maior densidade de casos por
   área, mas a menor incidência por habitante. Não é "o perfil de menor risco".
5. As sensibilidades são explícitas: histórico de surto e casos médios são
   circulares; IDH mantém k=3, mas ainda não é variável aprovada (US19).
6. Levar para a US30 por `key`/`cluster`; os códigos `perfil` mudaram em relação
   ao SP-5 (o cluster 1 agora é perfil 3).
7. Próximo passo: reexecutar com US08, US11, US13 e a seleção de variáveis da
   US19; espera-se que k e nomes mudem.
