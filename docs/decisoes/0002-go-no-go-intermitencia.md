# 0002 — Intermitência de água fora do modelo (PUL-22)

| Campo | Valor |
|---|---|
| Status | **Não avançar nesta versão**; manter em Backlog/Roadmap, não Concluído |
| Data da decisão | 13/11/2026 |
| História | US13 (PUL-22) |
| Contexto | Dados externos · abastecimento de água por bairro |
| Decisão relacionada | [0001 — semana epidemiológica](0001-semana-epidemiologica.md) |

## Decisão

Não incluir intermitência de abastecimento como variável do modelo nesta versão.
PUL-22 retorna a **Backlog/Roadmap** até que exista uma fonte verificável e
validada para calcular dias sem abastecimento por bairro e período.

A decisão de não avançar é de escopo e disponibilidade de dados, não uma conclusão
de que intermitência seja irrelevante. A tarefa permanece aberta para reavaliação;
a decisão não a marca como concluída.

## Motivo

O plano estabeleceu 13/11/2026 como data de corte para fontes externas. Até esse
corte não havia uma série validada da Compesa com a granularidade necessária à
métrica da US13. Sem a série e sua cobertura, não há base para calcular valores
por bairro ou verificar se a informação estaria disponível no instante de cada
previsão.

## Consequências

- Não criar variável, rota da API ou dado derivado de intermitência para a previsão
  atual.
- Não substituir a fonte ausente por estimativa substituta, correspondência
  aproximada, imputação ou zero.
- Não alterar o painel nem retreinar o modelo com essa variável.
- Reabrir a análise quando os dados forem recebidos e aprovados: documentar
  período e granularidade, validar cobertura e mapeamento territorial, revisar
  privacidade e testar disponibilidade temporal para evitar vazamento de
  informação futura.
- Manter o trabalho como item de Backlog/Roadmap e registrar a decisão no
  registro de atividade do PUL-22 no Linear; não marcar a tarefa como concluída.

## Revisão

Esta decisão cobre apenas a versão atual. Qualquer mudança de escopo deve
registrar uma nova decisão que cite este documento e o resultado da validação
dos dados recebidos.
