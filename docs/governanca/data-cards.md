# Data cards — índice

Índice dos data cards das fontes de dados do Pulso. Cada card documenta fonte,
cobertura, grão, pipeline e limitações.

| Fonte | Arquivo | Card |
|---|---|---|
| SINAN (casos) | `sinan_bairro_se_2016_2025.csv` | [`sinan_bairro_se_data_card.md`](../../backend/app/data/sinan_bairro_se_data_card.md) |
| Chuva (APAC, por estação) | `chuva_estacao_se_2016_2025.csv` | [`chuva_estacoes_data_card.md`](../../backend/app/data/chuva_estacoes_data_card.md) |
| Temperatura (Open-Meteo) | `temperatura_se_2016_2025.csv` | [`temperatura_se_data_card.md`](../../backend/app/data/temperatura_se_data_card.md) |
| Censo 2022 (população/densidade) | `censo_2022_bairro.json` | [`censo_2022.md`](censo_2022.md) |
| IDH (Atlas 2010) | `idh_atlas_2010.json` | [`idh_atlas_data_card.md`](idh_atlas_data_card.md) |
| Cadastro de bairros | `bairros_lookup.json` | [`bairros_lookup_data_card.md`](bairros_lookup_data_card.md) |
| Ovitrampas (SMS/GEVACZ) | arquivos operacionais SMS | [`ovitrampas.md`](ovitrampas.md) |

> Os cards de SINAN, chuva e temperatura vivem junto aos dados
> (`backend/app/data/`), baixados do R2 no boot. Os demais ficam versionados em
> `docs/governanca/`.

Modelo: [`model-card.md`](model-card.md).
