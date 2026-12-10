# Data card — IDH por bairro (Atlas Brasil, 2010)

## Resumo

| Campo | Valor |
|---|---|
| Arquivo de dados | `idh_atlas_2010.json` |
| Fonte | Atlas do Desenvolvimento Humano no Brasil (UDH), via US09 |
| Ano de referência | 2010 |
| Cobertura | 94 bairros canônicos do Recife |
| Grão | bairro |
| Script | `backend/scripts/build_idh_atlas.py` |

## Colunas

| Coluna | Descrição |
|---|---|
| `idh` | IDH 2010 do bairro (agregado das UDHs que o compõem). |
| `udhs` | Lista de UDHs que compõem o bairro. |
| `udhs_compartilhadas` | UDHs divididas entre mais de um bairro. |

## Limitações conhecidas

- **Defasagem temporal:** o IDH é de **2010**; não captura mudanças
  socioeconômicas posteriores.
- **Agregação de UDH:** o bairro nem sempre coincide com os limites das UDHs;
  UDHs compartilhadas são distribuídas por regra documentada no JSON.
- **Não é dado de produção:** entra como variável territorial de análise, não
  no runtime da API.
