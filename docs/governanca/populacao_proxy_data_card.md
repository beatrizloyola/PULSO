# Data card — População proxy por bairro (Atlas/UDH, 2010)

## Resumo

| Campo | Valor |
|---|---|
| Arquivo de dados | derivado de `idh_atlas_2010.json` (removido do código; ver abaixo) |
| Fonte | Atlas do Desenvolvimento Humano (UDH), via US09 |
| Ano de referência | 2010 |
| Cobertura | 94 bairros; total **1.537.704** habitantes |
| Grão | bairro |
| Status | **substituído** pelo Censo 2022 (US08) em `analise_bairro.carregar_populacao()` |

> As análises usam o Censo 2022 ([cartão de dados](../data-cards/censo_2022.md)).
> Este cartão fica como registro do denominador usado nas execuções feitas
> antes da troca. O proxy errava muito nos bairros pequenos que dividiam UDH
> com bairros grandes: Jaqueira 11.249 × 1.342 no Censo, Paissandu 3.909 × 568.

## Regra

A população de cada UDH é **dividida igualmente** entre os bairros listados
nela. É a mesma regra documentada no JSON do Atlas. O campo `fonte` deixa
explícito que não é a população oficial.

## Limitações conhecidas

- **Não é a US08:** foi substituído pelo Censo 2022; a incidência e a
  densidade derivadas mudaram.
- **Proporcionalidade grosseira:** bairros que compartilham uma UDH recebem
  cotas iguais, sem ponderar por área ou domicílios.
- **Defasagem:** referência 2010.
