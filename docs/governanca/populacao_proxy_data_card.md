# Data card — População proxy por bairro (Atlas/UDH, 2010)

## Resumo

| Campo | Valor |
|---|---|
| Arquivo de dados | derivado de `idh_atlas_2010.json` (via `analise_bairro.carregar_populacao_proxy`) |
| Fonte | Atlas do Desenvolvimento Humano (UDH), via US09 |
| Ano de referência | 2010 |
| Cobertura | 94 bairros; total **1.537.704** habitantes |
| Grão | bairro |
| Status | **proxy** — aguarda a US08 (Censo 2022) |

## Regra

A população de cada UDH é **dividida igualmente** entre os bairros listados
nela. É a mesma regra documentada no JSON do Atlas. O campo `fonte` deixa
explícito que não é a população oficial.

## Limitações conhecidas

- **Não é a US08:** quando o Censo 2022 chegar, troca-se apenas
  `carregar_populacao_proxy()`; a incidência e a densidade derivadas mudam.
- **Proporcionalidade grosseira:** bairros que compartilham uma UDH recebem
  cotas iguais, sem ponderar por área ou domicílios.
- **Defasagem:** referência 2010.
