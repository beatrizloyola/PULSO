# Cartão de dados — Censo Demográfico 2022 (população e densidade)

## Resumo

População residente e densidade por bairro e DS do Recife, do Censo 2022
(IBGE). É o denominador oficial de incidência (casos / população × 100 000) e
cobre os 94 bairros, somando 1.488.920 habitantes — igual ao total municipal.

## Finalidade e escopo

Denominador populacional por bairro e DS (US08), usado para calcular
incidência (casos / população × 100 000). Sem esta camada, SP-4, SP-5, US20 e
o modelo de previsão atual usam contagem de casos, que favorece bairros
populosos — ver "Incidência" e "Setor censitário" no [glossário](../glossario.md).

## Fonte e ingestão

- **Fonte:** IBGE, Censo Demográfico 2022 — "Agregados por Setores
  Censitários", tabela "básico" agregada por bairro e por município.
- **URL:** https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/Agregados_por_Setores_Censitarios/
- **Reprodução:** `backend/scripts/build_censo_2022.py` (baixa os dois ZIPs,
  cacheia em `app/data/cache/censo_2022/`; `--cache-dir` para apontar outro
  diretório).
- **Agregação setor censitário → bairro:** feita pelo próprio IBGE. O produto
  "Agregados por Bairro" existe porque Recife tem bairro como divisão
  intramunicipal oficial no Censo — os setores já vêm particionados entre
  bairros, sem sobreposição e sem perda. Não refazemos essa etapa com uma
  sobreposição geométrica própria (setor × polígono de bairro), que seria uma
  aproximação pior do que a partição oficial do IBGE.
- **Agregação bairro → DS:** feita neste script via `app/shared/territorio.py`
  (mapeamento canônico dos 94 bairros do Recife).

## Saída local

`app/data/censo_2022_bairro.json` (listado no manifesto de
`app/services/data_fetch.py` para download do bucket R2 em produção — **a
cópia gerada nesta execução precisa ser enviada ao bucket manualmente antes do
deploy**, como foi feito para `idh_atlas_2010.json`).

| Campo | Descrição |
|---|---|
| `bairros[BAIRRO].populacao` | população residente (`v0001`) do bairro, Censo 2022 |
| `bairros[BAIRRO].area_km2` | área do bairro, conforme malha do IBGE |
| `bairros[BAIRRO].densidade_hab_km2` | `populacao / area_km2` |
| `bairros[BAIRRO].ds` | Distrito Sanitário canônico (`"1"`–`"8"`) |
| `distritos[DS]` | mesmos campos, somados pelos bairros do DS |
| `cobertura.populacao_soma_bairros` / `.populacao_municipio` | validação do critério de aceite (ver abaixo) |

Servido pela API via `app/services/censo.py` (`por_bairro`, `por_ds`,
`referencia`, `disponivel`), no mesmo padrão de `socioterritorial.py` (US09 —
IDH). Exposto em `/bairros` (`populacao`, `area_km2`, `densidade_hab_km2`) e em
`/health` (`censo_2022_disponivel`).

## Critério de aceite da US08

"Agregação setor censitário → bairro → DS; soma confere com o total
municipal." O script falha (`RuntimeError`) se a soma da população dos 94
bairros não bater exatamente com o total municipal, lido de uma tabela do
IBGE separada (`Agregados_por_Municipio_csv`) — não é uma soma circular dos
mesmos números. Na execução de referência: **1.488.920 = 1.488.920**, nos 94
bairros e nos 8 DS.

## Limitações e qualidade

- **Nome de bairro divergente:** o IBGE publica "Sítio dos Pintos - São
  Brás"; o cadastro canônico do PULSO usa apenas "Sitio dos Pintos". É o único
  dos 94 bairros com esse problema; o alias está em
  `ALIAS_BAIRRO_IBGE` no script, com o motivo documentado no código.
- **Área municipal não bate por construção:** a soma das áreas dos 94 bairros
  (214,82 km²) é menor que a área do município na tabela de municípios
  (218,84 km², ~1,8% de diferença) — provavelmente água/área não loteada que
  o IBGE não atribui a nenhum bairro. A validação de aceite da US08 é sobre
  população, não área; a densidade por bairro/DS usa a área do próprio
  bairro/DS, não uma fração da área municipal.
- **Defasagem zero, mas não é tempo real:** é o Censo 2022; não captura
  crescimento populacional posterior. Ao contrário do IDH (Atlas 2010, US09),
  esta é a fonte populacional mais recente disponível — correta para dividir
  por incidência, mas revisões futuras do Censo (contagens, estimativas
  intercensitárias do IBGE) não são incorporadas automaticamente.
- **Propagado às análises:** `notebooks/analise_bairro.py` e
  `notebooks/_comum.py` já leem `censo_2022_bairro.json`; as saídas de US15 a
  US24 foram regeneradas com este denominador. O proxy 2010 das UDHs foi
  removido.
- **Não propagado ao `/risco/distritos`:** o pipeline de previsão
  (`forecast_serving`) ainda não usa população como offset; `Censo2022`
  permanece em `fontes_ausentes` nesse endpoint porque o *modelo* ainda não
  consome o dado, mesmo que o dado já exista. Atualizar isso é parte da
  integração do offset `log(população)` no GLM (SP-2/US24), não desta US08.
