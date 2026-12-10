# Data card — Cadastro canônico de bairros (`bairros_lookup.json`)

## Resumo

| Campo | Valor |
|---|---|
| Arquivo de dados | `bairros_lookup.json` |
| Cobertura | 94 bairros, 8 Distritos Sanitários, RPAs |
| Grão | bairro |
| Script | `backend/scripts/build_bairros_lookup.py` |

## Colunas

| Coluna | Descrição |
|---|---|
| `id` / `nome` | Identificador e nome canônico do bairro. |
| `ds` | Distrito Sanitário (1–8). |
| `rpa` | Região Político-Administrativa. |
| `vulnerabilidade_score` | Proxy de vulnerabilidade (25–100; 25 = sem ZEIS, com overrides manuais). |
| `zeis_ha` | Área de ZEIS do bairro (hectares). |

## Limitações conhecidas

- **Grafias fora do lookup:** a série SINAN tem 33 grafias de bairro fora do
  cadastro, somando 36 casos (0,09%); o painel canônico as descarta.
- **`vulnerabilidade_score` é proxy**, não auditoria de ZEIS: bairros sem ZEIS
  podem ter override manual (ex.: Alto José do Pinho, 85 com 0 ha).
- **`vulnerabilidade_score` e `zeis_ha` são quase a mesma variável** (Spearman
  0,96) — ver US18/US19.
