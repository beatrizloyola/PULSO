# Spikes — Inteligência

Resumos de 1 página dos spikes e das histórias do Squad Inteligência, para a
sessão com o orientador. Cada resumo aponta para o notebook/script executável e
para as saídas em `backend/notebooks/saidas/`.

| Spike/História | Tema | Sprint | Status | Resumo |
|---|---|---|---|---|
| **SP-1** | Séries temporais, sazonalidade e CCF chuva × casos | S0 | ✅ concluído | [SP-1-series-temporais.md](SP-1-series-temporais.md) |
| **SP-2** | Modelos de contagem: Poisson vs binomial negativa, offset | S0 | ✅ concluído | [SP-2-modelos-contagem.md](SP-2-modelos-contagem.md) |
| **SP-4** | Estatística espacial: Moran global e LISA | S1 | ✅ concluído | [SP-4-estatistica-espacial.md](SP-4-estatistica-espacial.md) |
| **SP-5** | Clusterização e escolha de k | S1 | ✅ concluído | [SP-5-clusterizacao-k.md](SP-5-clusterizacao-k.md) |
| **US15** | Relatório de qualidade de dados | S2 | ✅ concluído | [US15-qualidade-dados.md](US15-qualidade-dados.md) |
| **US16** | EDA por Distrito Sanitário | S1 | ✅ concluído | [US16-eda-por-ds.md](US16-eda-por-ds.md) |
| **US17** | Correlação defasada (clima × casos) | S2 | ⚠️ parcial (ovitrampas) | [US17-correlacao-defasada.md](US17-correlacao-defasada.md) |
| **US18** | Correlação transversal e VIF | S2 | ⚠️ parcial (LST/intermitência) | [US18-correlacao-transversal.md](US18-correlacao-transversal.md) |
| **US19** | Seleção de variáveis | S2 | ✅ aprovado | [US19-selecao-variaveis.md](US19-selecao-variaveis.md) |
| **US20** | Hotspots LISA por temporada (operacionaliza o SP-4) | S2 | ✅ concluído | [US20-hotspots-por-temporada.md](US20-hotspots-por-temporada.md) |
| **US21** | Perfis territoriais por bairro (operacionaliza o SP-5) | S2 | ✅ concluído (v1) | [US21-perfis-territoriais.md](US21-perfis-territoriais.md) |
| **US22** | Canal endêmico por bairro e DS | S1 | ✅ aprovado | [US22-canal-endemico.md](US22-canal-endemico.md) |
| **US23** | Baselines (persistência, sazonal, canal endêmico) no mesmo esquema de validação | S2–S3 | ✅ concluído | [US23-baselines.md](US23-baselines.md) |
| **US24** | GLM binomial negativa com offset de população (operacionaliza SP-2/SP-3) | S2–S3 | ✅ concluído (v1) | [US24-glm-binomial-negativa.md](US24-glm-binomial-negativa.md) |
| **US25** | Evolução do PulsoForecaster (XGBoost): idh no lugar de hist, treino 2016–2025 | S2–S3 | ✅ concluído (divergência da US19 pendente de validação) | [US25-xgboost-novas-variaveis.md](US25-xgboost-novas-variaveis.md) |
| **US26** | Gate de promoção: recall de alto risco (US22) ≥ persistência | S2–S3 | ✅ concluído | [US26-gate-promocao.md](US26-gate-promocao.md) |
| **US27** | Top fatores por DS (SHAP), traduzidos para o glossário | S2–S3 | ✅ concluído | [US27-explicacao-por-ds.md](US27-explicacao-por-ds.md) |
| **US35** | Data cards e model card | — | ✅ documentação | [`docs/governanca/`](../governanca/data-cards.md) |

> **US20 não é um spike novo:** é a história que operacionaliza o SP-4, com 10
> temporadas (2016–2025), GeoJSON por temporada e sensibilidades de fonte e pesos.
> **US21** operacionaliza o SP-5 com a população do Censo 2022, validação em
> incidência e handoff para a US30. **US24** operacionaliza o SP-2 e o SP-3 com a
> US04 2016–2025, rolling-origin por temporada e run no MLflow.

## Como reproduzir

```bash
cd backend
uv venv --python 3.12 .venv
uv pip install -r requirements-analysis.txt
source .venv/bin/activate
python -m ipykernel install --user --name pulso-analise --display-name "Pulso análise"
python scripts/gerar_painel.py
jupyter nbconvert --to notebook --execute --inplace \
  --ExecutePreprocessor.kernel_name=pulso-analise \
  notebooks/sp2_glm_contagem.ipynb notebooks/sp4_moran_lisa.ipynb notebooks/sp5_clusters_k.ipynb

# US20 — hotspots por temporada (script, não notebook)
python scripts/gerar_hotspots.py

# US21 — perfis territoriais dos bairros (script, não notebook)
python scripts/gerar_perfis.py

# US23 — baselines no mesmo esquema de validação (script, não notebook)
python scripts/gerar_baselines.py

# US24 — GLM binomial negativa com offset (script, não notebook)
python scripts/gerar_glm.py

# US15 — qualidade de dados · US16 — EDA por DS · US18 — correlação transversal
python scripts/gerar_qualidade.py
python scripts/gerar_eda.py
python scripts/gerar_correlacao_transversal.py

# US17 — correlação defasada (ovitrampas opcional) · US22 — canal endêmico
python scripts/gerar_correlacao_defasada.py
python scripts/gerar_canal_endemico.py

# US19 — seleção de variáveis (depende das saídas US17/US18)
python scripts/gerar_selecao.py
```

Detalhes em [`backend/notebooks/README.md`](../../backend/notebooks/README.md).
A sensibilidade de fonte da US20 usa o painel; sem ele, o script avisa e pula
essa tabela.

## Decisões que os spikes e as histórias destravam

- **US24 (GLM binomial negativa):** NB2 com offset `log(população)` é a família
  adequada (Poisson tem dispersão 5,92; a NB2 reduz o AIC em ~40%). A NB2 bate o
  Poisson em 4 de 9 folds (empata em 2019), mas **perde da persistência em
  todos** — é modelo explicativo/nowcast, e a persistência é o gate da US26.
- **US20 (hotspots LISA):** Moran global + LISA (Queen, 999 permutações) por
  temporada, 2016–2025, com a US04 (casos não descartados); núcleo persistente
  sob Queen em Ibura, Imbiribeira e Jordão; BH conservador e sensível à fonte/pesos.
- **US21 (perfis territoriais):** Ward com k=3 é o único admissível com os
  proxies atuais; com o Censo 2022 os perfis **não diferem** em incidência
  (p = 0,979) nem em casos/km² (p = 0,795); reexecutar com US11, US13 e US19.

## Pendências que afetam as análises

| Pendência | História | Efeito |
|---|---|---|
| IDH | US09 | variável do SP-5; sensibilidade da US21 |
| Ovitrampas (IPO/IDO) | US12 | variável da US17; ausente, a CCF fica só com clima |
| Intermitência de água | US13 | variável do SP-5 / US21 e da US18; ausente |
| LST / ilhas de calor | US11 | variável do SP-5 / US21 e da US18; ausente |
| Decisão `DT_SIN_PRI` × `DT_NOTIFIC` | US01 | semana epidemiológica de todos (a US20 usa notificação) |
| Integração do histórico SINAN ao painel | US14 | a US20 e a US24 já usam a série 2016–2025; SP-2/SP-3 ainda no painel 2024–25 |
| p90 por fold (US23) vs. anos de referência fixos da US22 | US22/US23 | método da US23 (avaliação) ainda não é o aprovado na US22; falta validação do orientador. O gate de produção (US26) usa o método da US22 direto, sem esse problema |
| Horizontes h > 0 e serving | US26 | a US24 é nowcast de uma semana e não é promovida |
| DS divergente no GeoJSON ESIG (Ibura/Jordão) | issue de dados | tabela HH por DS; a US20 usa o lookup canônico |

Os resultados das análises que usam população (US15 a US24) foram regenerados
com a população do **Censo 2022 (US08)** — o denominador oficial por bairro
(ver [`backend/notebooks/README.md`](../../backend/notebooks/README.md#população)).

> O plano canônico continua em [`docs/Plano de ação PULSO (Scrum + DDD).md`](<../Plano de ação PULSO (Scrum + DDD).md>).
> O link `docs/PLANEJAMENTO.md` citado nos cartões do Linear ainda não existe no
> repositório.
