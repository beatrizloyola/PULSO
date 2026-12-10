# US11 · Temperatura de superfície por bairro, 2016–2025

Os mapas mostram, para cada bairro, a diferença em °C entre a temperatura
da superfície do bairro e a de Recife nas mesmas passagens Landsat. Um valor
de +2 °C significa que o bairro estava, em média, dois graus acima da cidade
nas observações selecionadas. Não representa temperatura do ar, previsão
ou classificação de risco à saúde.

| Chuvosa (abril–julho) | Seca (setembro–dezembro) |
|---|---|
| ![Anomalia chuvosa](../../backend/notebooks/saidas/pul20_mapa_chuvosa.png) | ![Anomalia seca](../../backend/notebooks/saidas/pul20_mapa_seca.png) |

**Resultado:** foram consultadas 201 datas em 2016–2025. Dos 94 bairros,
76 atingiram o mínimo de três anos comuns; em todos esses casos os anos foram
**2023, 2024 e 2025**. Os outros 18 tiveram dois anos comuns. Portanto,
2016–2025 é o período pesquisado, não uma década inteira de observações
representadas nas médias finais. Boa Viagem ficou **+1,06 °C** na janela
chuvosa (12 datas aceitas) e **+1,47 °C** na seca (14 datas).

Em 05/07/2022 o ativo térmico `ST_B10` da cena `LC08_L2SP_214065_20220705_02_T1`
retornou HTML em vez de um GeoTIFF. A data consta nas passagens consultadas,
sem observação válida para os bairros.

## Como interpretar as tabelas

1. **Passagem:** as mesmas regras do [piloto em Boa Viagem](US11-piloto-boa-viagem.md)
   são aplicadas a todos os bairros. Combina-se uma única imagem por dia,
   removendo água e leituras inválidas. A data só entra na comparação se
   tanto o bairro quanto Recife tiverem ao menos 50% de área terrestre
   observada. Gaps por nuvem não são preenchidos.
2. **Ano e estação:** a [tabela anual](../../backend/notebooks/saidas/pul20_estacoes_anuais.csv)
   informa passagens disponíveis, datas aceitas, número de meses distintos
   e médias das datas aceitas. As médias anuais servem também para auditoria;
   uma média com poucas datas não entra automaticamente no mapa.
3. **Década:** para cada bairro, conservam-se somente os anos com leituras
   em dois meses distintos ou mais **em cada estação**. Cada ano recebe o
   mesmo peso, independentemente de quantos dias de céu limpo teve. A
   [tabela final](../../backend/notebooks/saidas/pul20_estacoes_2016_2025.csv)
   explicita os anos comuns e o total de datas aceitas neles. Com menos de
   três anos comuns, as temperaturas e a anomalia finais ficam em branco
   nas duas linhas do bairro e ele aparece cinza nos mapas.

Os mapas têm a mesma escala e o zero indica igualdade com o Recife. Os anos
e dias de referência podem variar **entre** bairros. Os resultados descrevem
as passagens com cobertura suficiente, não uma média de todos os dias de cada
estação. A revisão com Inteligência prevista na PUL-20 está pendente.

## Reprodução

Usar o Python, dependências e GeoJSON ESIG descritos no piloto. Na raiz do
repositório, com acesso à internet:

```bash
set -e
dados=backend/app/data/bairros_esig.geojson
saidas=backend/notebooks/saidas
anuais=$(mktemp -d)
cp "$saidas/pul20_bairros_2023.csv" "$anuais/"
for ano in 2016 2017 2018 2019 2020 2021 2022 2024 2025; do
  /tmp/pulso-lst/bin/python backend/scripts/lst_bairros.py "$dados" \
    "$anuais/pul20_bairros_${ano}.csv" --ano "$ano"
done
/tmp/pulso-lst/bin/python backend/scripts/lst_estacoes.py "$dados" "$anuais" "$saidas"
```
