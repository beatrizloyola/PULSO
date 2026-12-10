# Notebooks e scripts de análise — SP-2, SP-4, SP-5, US20, US21 e US24

Esta pasta guarda os notebooks dos spikes, o módulo `hotspots.py` da US20, a
base compartilhada `analise_bairro.py` + `perfis.py` da US21 e o painel/harness
`glm_contagem.py` da US24, do Squad Inteligência. Eles **não** fazem parte do
runtime da API nem do CI de ML: dependem de `statsmodels` e do stack geoespacial
(`geopandas`, `libpysal`, `esda`), que não são instalados em produção. A US24
também usa `mlflow` para registrar o run.

## Ambiente

Requer Python 3.12. O caminho mais reprodutível é usar `uv`:

```bash
cd backend
uv venv --python 3.12 .venv
uv pip install -r requirements-analysis.txt
source .venv/bin/activate
python -m ipykernel install --user --name pulso-analise --display-name "Pulso análise"
```

Se preferir `pip`:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-analysis.txt
python -m ipykernel install --user --name pulso-analise --display-name "Pulso análise"
```

## Antes de abrir os notebooks

O painel versionado (US14) é a entrada dos spikes SP-2, SP-4 e SP-5 e da
sensibilidade de fonte da US20. Gere-o uma vez:

```bash
cd backend
python scripts/gerar_painel.py
```

Saída esperada: `app/data/painel/painel_bairro_se.csv` e `painel_ds_se.csv`
(ignorados pelo git). Se o arquivo não existir, os notebooks falham com uma
mensagem pedindo esse comando.

A US20 **primária** não depende do painel: ela usa a série US04 versionada em
`app/data/sinan_bairro_se_2016_2025.csv`. Sem o painel, o script gera tudo,
exceto `us20_sensibilidade_fonte.csv`, e avisa no log. A US21 e a US24 também
usam a US04 e não precisam do painel.

## Executar

```bash
cd backend
jupyter lab notebooks/
# ou, sem abrir a interface:
jupyter nbconvert --to notebook --execute --inplace \
  --ExecutePreprocessor.kernel_name=pulso-analise \
  notebooks/sp2_glm_contagem.ipynb
```

| Arquivo | Spike/História | Saídas principais |
|---|---|---|
| `sp2_glm_contagem.ipynb` | GLM Poisson vs binomial negativa + offset | comparação de modelos, IRR, validação temporal |
| `sp4_moran_lisa.ipynb` | Moran global + LISA (2024) | mapa LISA, GeoJSON classificado, diagrama de Moran |
| `sp5_clusters_k.ipynb` | Ward, silhouette e escolha de k | dendrograma, silhouette, mapa de perfis, tabela de k |
| `../scripts/gerar_qualidade.py` | US15: relatório de qualidade por fonte/DS/ano | `us15_qualidade.csv`, `us15_resumo_fonte.csv`, heatmaps e `us15_meta.json` |
| `../scripts/gerar_eda.py` | US16: EDA por DS (séries, STL, anos epidêmicos) | `us16_series_ds.csv`, `us16_decomposicao.csv`, `us16_anos.csv`, figuras e `us16_meta.json` |
| `../scripts/gerar_correlacao_transversal.py` | US18: correlação territorial e VIF | `us18_correlacoes.csv`, `us18_vif.csv`, figuras e `us18_meta.json` |
| `../scripts/gerar_correlacao_defasada.py` | US17: CCF dessazonalizada por DS (lags 0–8) | `us17_correlacoes.csv`, `us17_resumo.csv`, heatmap e `us17_meta.json` |
| `../scripts/gerar_canal_endemico.py` | US22: canal endêmico por bairro e DS | `us22_canal_endemico.csv`, `us22_resumo.csv`, figura e `us22_meta.json` |
| `../scripts/gerar_selecao.py` | US19: seleção de variáveis (entram/saem) | `us19_variaveis.csv` e `us19_meta.json` |
| `baselines.py` + `../scripts/gerar_baselines.py` | US23: persistência, sazonal e canal endêmico no mesmo rolling-origin da US24 | `us23_validacao_temporal.csv`, `us23_previsoes.csv`, `us23_recall_alto_risco.csv`, figura e `us23_meta.json` |
| `../scripts/gerar_hotspots.py` | US20: Moran + LISA por temporada | GeoJSONs `us20_lisa_<temporada>.geojson`, CSVs, mapas e `us20_meta.json` |
| `../scripts/gerar_perfis.py` | US21: perfis territoriais (Ward + k por silhouette) | `us21_bairros.csv`, `us21_perfis.csv`, GeoJSON, figuras e `us21_meta.json` |
| `../scripts/gerar_glm.py` | US24: NB2 com offset e rolling-origin | `us24_comparacao_modelos.csv`, `us24_coeficientes.csv`, `us24_validacao_temporal.csv`, `us24_previsoes.csv`, figuras e `us24_meta.json` |

> **Escopo por branch:** os notebooks são entregues em branches separadas
> (`feature/sp2-glm-contagem`, `feature/sp4-moran-lisa` e `feature/sp5-clusters-k`).
> Se um notebook da tabela não existir na branch atual, ele pertence a outra
> branch do mesmo conjunto.

Figuras, tabelas e GeoJSON vão para `notebooks/saidas/`. Os resumos de 1 página
ficam em [`docs/spikes/`](../../docs/spikes/).

## US15 — qualidade de dados

O script `scripts/gerar_qualidade.py` audita faltantes e outliers (IQR 1,5) por
fonte × variável × DS × ano, lendo as fontes versionadas (SINAN, chuva,
temperatura, IDH, população proxy e território):

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_qualidade.py
```

Regras centrais: chuva ausente é falha de cobertura (não zero); caso ausente no
SINAN é zero (não faltante); população usa o Censo 2022, nunca o placeholder.
Resumo e limitações em
[`docs/spikes/US15-qualidade-dados.md`](../../docs/spikes/US15-qualidade-dados.md).

## US16 — EDA por Distrito Sanitário

O script `scripts/gerar_eda.py` monta as séries semanais por DS, roda a
decomposição STL e compara os anos com o critério de epidemia do data card
(total anual ≥ p75 de 2016–2025):

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_eda.py
```

Anos epidêmicos: **2016, 2021 e 2025**. Resumo em
[`docs/spikes/US16-eda-por-ds.md`](../../docs/spikes/US16-eda-por-ds.md).

## US17 — correlação defasada

O script `scripts/gerar_correlacao_defasada.py` calcula a CCF dessazonalizada
(Spearman, lags 0–8) entre casos e chuva/temperatura por DS, com BH:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_correlacao_defasada.py
# opcional: ovitrampas
python scripts/gerar_correlacao_defasada.py --ovitrampas /caminho/ovitrampas.csv
```

Ovitrampas (US12) não existem na base e ficam como pendência. Resumo em
[`docs/spikes/US17-correlacao-defasada.md`](../../docs/spikes/US17-correlacao-defasada.md).

## US18 — correlação transversal

O script `scripts/gerar_correlacao_transversal.py` calcula Spearman por bairro
(n = 94) entre variáveis territoriais e a incidência média, com BH e VIF:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_correlacao_transversal.py
```

LST (US11) e intermitência (US13) não existem na base e ficam como pendência.
Resumo em
[`docs/spikes/US18-correlacao-transversal.md`](../../docs/spikes/US18-correlacao-transversal.md).

## US22 — canal endêmico

O script `scripts/gerar_canal_endemico.py` calcula limiares semanais de
incidência (p25/p75/p90) nos anos de referência e rotula cada semana por bairro
e por DS:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_canal_endemico.py
```

Anos de referência: 2017, 2018, 2019, 2021, 2022 e 2023 (excluem 2016 epidêmico,
2020 COVID e 2024–2025). Resumo em
[`docs/spikes/US22-canal-endemico.md`](../../docs/spikes/US22-canal-endemico.md).

## US23 — baselines no mesmo esquema de validação

O módulo `baselines.py` e o script `scripts/gerar_baselines.py` avaliam
persistência, sazonal ingênuo e canal endêmico (US22 adaptado à purga) no
mesmo rolling-origin por temporada da US24:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_baselines.py
# smoke test, só 2025:
python scripts/gerar_baselines.py --temporadas 2025 --saida /tmp/us23
```

A persistência bate sazonal ingênuo e canal endêmico em MAE em todos os
folds (2017–2025) — mesmo piso que a US24 já mostrava para a NB2. Resumo e
limitações em
[`docs/spikes/US23-baselines.md`](../../docs/spikes/US23-baselines.md).

## US19 — seleção de variáveis

O script `scripts/gerar_selecao.py` consolida as evidências da US17/US18 em
critérios ex-ante e produz a lista de variáveis que entram e saem:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_selecao.py
```

A lista final precisa da aprovação do orientador (Diego, 19/11/2026). Resumo em
[`docs/spikes/US19-selecao-variaveis.md`](../../docs/spikes/US19-selecao-variaveis.md).

## US20 — hotspots por temporada

O script `scripts/gerar_hotspots.py` lê a série US04, roda Moran global + LISA
por temporada e grava os artefatos `us20_*` em `notebooks/saidas/`:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_hotspots.py
# ou só algumas temporadas:
python scripts/gerar_hotspots.py --temporadas 2024,2025 --permutacoes 999
```

O padrão é 2016–2025, Queen linha-padronizada, 999 permutações e seed 42. A
sensibilidade de fonte roda US04 × painel em 2024–2025 e só é gerada se o painel
existir. Um workflow opcional (follow-up) rodaria os testes
espaciais com `requirements-analysis.txt`. Resumo e decisões em
[`docs/spikes/US20-hotspots-por-temporada.md`](../../docs/spikes/US20-hotspots-por-temporada.md).

## US21 — perfis territoriais

O script `scripts/gerar_perfis.py` lê a série US04 e a geometria, monta a base
por bairro (`analise_bairro.montar_painel_semanal`), roda Ward com k escolhido
por silhouette + bootstrap e grava os artefatos `us21_*` em `notebooks/saidas/`:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_perfis.py
# ou com mais reamostragens:
python scripts/gerar_perfis.py --n-bootstrap 100
```

O padrão é k=2..8, 30 reamostragens de bootstrap e seed 42. Casos e incidência
ficam fora da clusterização e entram só na validação externa (Kruskal-Wallis).
A população é a do **Censo 2022** (US08), usada na incidência e nos casos/km².
Resumo e handoff para a US30 em
[`docs/spikes/US21-perfis-territoriais.md`](../../docs/spikes/US21-perfis-territoriais.md).

## US24 — GLM binomial negativa

O script `scripts/gerar_glm.py` lê a série US04, monta o painel com as features
do SP-2 (`chuva_lag2`, `chuva_roll4`, `temp_media`, `sin_woy`, `cos_woy`) e o
offset `log(população)`, ajusta Poisson e NB2 e roda o rolling-origin por
temporada com baselines. Grava os artefatos `us24_*` em `notebooks/saidas/`:

```bash
cd backend
source .venv/bin/activate
python scripts/gerar_glm.py
# smoke test sem MLflow, só 2025:
python scripts/gerar_glm.py --temporadas 2025 --sem-mlflow --saida /tmp/us24
```

O padrão cobre 2016–2025 com 9 folds (2017–2025), treino só em temporadas
anteriores e purga (`semana_treino_max < semana_teste_min`). O run é registrado
no experimento `pulso-glm-contagem` do `backend/mlflow.db` (gitignored). O
modelo é **explicativo/nowcast** de uma semana: a NB2 bate o Poisson em AIC, mas
perde da persistência em todos os folds, então **não** é promovido para serving
(US26). Resumo e handoff em
[`docs/spikes/US24-glm-binomial-negativa.md`](../../docs/spikes/US24-glm-binomial-negativa.md).

## População

As análises por bairro usam o **Censo 2022** (US08) via
`analise_bairro.carregar_populacao()`: população residente agregada por bairro
pelo IBGE, 94 bairros, soma 1.488.920 (total municipal). Ela substituiu o proxy
2010 das UDHs, que dividia a população de cada UDH igualmente entre os bairros
e chegava a errar por um fator de 8 nos bairros pequenos (ver o
[cartão do Censo 2022](../../docs/governanca/censo_2022.md)).

Os resultados em `saidas/` foram regenerados com o Censo 2022 e registram em
`fonte_populacao` o denominador usado. Se algum artefato ainda disser
"proxy 2010", ele é anterior à troca e deve ser reexecutado.

Os notebooks dos spikes SP-2 e SP-4 chamam `_comum.carregar_populacao()`, que
também lê o Censo 2022. As saídas gravadas neles são históricas (anteriores à
US08) e serão atualizadas se os notebooks forem reexecutados.

## Regras

- Não mover `app/services/forecaster.py` nem o pickle do modelo por causa dos
  notebooks.
- Não adicionar essas dependências ao `requirements.txt` de produção/CI.
- A US20 lê a série US04 versionada; ela não altera o painel nem o pipeline de
  produção.
- A US21 lê US04, a geometria e a população proxy, e grava apenas em
  `notebooks/saidas/`; não altera o painel nem o pipeline de produção.
- A US24 lê US04, clima e população proxy, e grava em `notebooks/saidas/` e no
  MLflow local; não promove modelo nem altera o serving.
- Dados brutos não entram no git; `notebooks/saidas/` e os resumos entram.
