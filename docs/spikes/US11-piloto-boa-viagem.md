# US11 · Temperatura de superfície em Boa Viagem, 2023

O piloto da [PUL-20](https://linear.app/pulso-si/issue/PUL-20) compara o solo
observável de Boa Viagem com o de Recife **no mesmo dia**. Os valores descrevem
a superfície no momento de passagem dos satélites, não a temperatura do ar.

## Como reproduzir

Na raiz do repositório, com Python 3.14 e acesso à internet:

```bash
python3.14 -m venv /tmp/pulso-lst
/tmp/pulso-lst/bin/pip install -r backend/requirements-piloto-lst.txt
/tmp/pulso-lst/bin/python -m unittest discover -s backend/tests -p test_piloto_lst.py
/tmp/pulso-lst/bin/python backend/scripts/piloto_lst.py \
  backend/app/data/bairros_esig.geojson backend/notebooks/saidas
```

O primeiro argumento é o caminho para o GeoJSON ESIG do Pulso; se o arquivo
não estiver localmente, pode ser obtido no `DATA_BASE_URL` do projeto sob o
nome `bairros_esig.geojson`. O arquivo usado tem 94 bairros e SHA-256
`48ead32362262592595b86cdac8c6b245d00f2c5d127a1d0f1f9885fd8ad4c7f`.
O segundo argumento é a pasta de saída. A API da aplicação não é necessária.

## O que conta como observação

- **Período:** abril–julho e setembro–dezembro de 2023. São janelas de trabalho
  chuvosa e seca; agosto e janeiro–março ficam fora. O catálogo considera
  todas as cenas térmicas Landsat 8/9 Tier 1 que interceptam o retângulo de Recife.
- **Território:** centros dos pixels numa grade de 30 m (SIRGAS 2000 / UTM 25S).
  A união dos bairros define Recife; o campo `EBAIRRNOME` identifica Boa Viagem.
  A banda térmica é distribuída nessa resolução, mas o sensor térmico tem
  resolução nativa de 100 m.
- **Área terrestre:** o [ESA WorldCover 2021 v200](https://esa-worldcover.org/en/data-access)
  exclui a água permanente (classe 80) e áreas sem classificação antes de
  calcular a cobertura. Essa referência é fixa; mudanças na costa desde 2021
  não estão representadas. A reamostragem usa o vizinho mais próximo.
- **Leitura térmica:** [Landsat Collection 2 Level-2](https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2),
  `ST_B10`. O valor bruto zero é ausente. A escala e o deslocamento da banda
  dão a temperatura em kelvin; para °C, subtrai-se 273,15. `QA_PIXEL` elimina
  preenchimento, nuvem dilatada, cirrus, nuvem, sombra, neve e água. Onde as
  cenas do mesmo dia se sobrepõem, usa-se o primeiro pixel válido por ordem de ID.
- **Cobertura:** fração da área terrestre com leitura válida. As nuvens
  reduzem a área observada, nunca o denominador. `bairro_c` e `recife_c`
  são as médias dos pixels observados, inclusive para diagnóstico de dias
  rejeitados. `anomalia_c = bairro_c − recife_c` só é publicada quando as
  duas coberturas chegam a 50%. Ausência de valor não significa zero.

## Resultado

Das [30 passagens](../../backend/notebooks/saidas/pul20_passagens.csv), 14
caíram na janela chuvosa e 16 na seca. O teste de sensibilidade abaixo usa
o mesmo corte no bairro e na cidade. A diferença média dá peso igual a cada
data aceita (não é média de todos os dias da estação).

| Cobertura mínima | Datas chuvosas | Diferença média | Datas secas | Diferença média |
|---|---:|---:|---:|---:|
| 40% | 5 | +1,47 °C | 6 | +1,71 °C |
| **50%** | **3** | **+1,08 °C** | **5** | **+1,61 °C** |
| 60% | 2 | +1,43 °C | 3 | +1,64 °C |

**Exemplo conferível:** em 28/10/2023, a cobertura chegou a 99,93% em Boa
Viagem e 97,00% no Recife. A média do bairro foi 40,80 °C e a da cidade,
38,82 °C: a diferença foi **+1,98 °C**. Na imagem abaixo, azul e laranja
escuro indicam leitura válida no Recife e em Boa Viagem, respectivamente;
cinza e laranja claro indicam terra sem leitura. Branco fica fora do recorte
terrestre. As cores mostram **cobertura**, não intensidade de calor.

![Cobertura da passagem de 28 de outubro](../../backend/notebooks/saidas/pul20_cobertura.png)

**Decisão:** vale ampliar a amostra sem reduzir o corte de 50%. Em 2023
houve pelo menos duas datas em meses diferentes nas duas janelas. Porém,
as três datas chuvosas aceitas ficaram em abril e maio; nenhuma representa
junho ou julho. As secas aceitas ficaram entre setembro e novembro.
Em todos os cortes o bairro ficou em média acima da cidade nas datas
observadas, mas um único ano não permite rotulá-lo como ilha de calor
persistente. A expansão para outros anos/bairros e a revisão com Inteligência
continuam fora deste piloto.

## Ampliação para os 94 bairros em 2023

A [tabela por bairro e passagem](../../backend/notebooks/saidas/pul20_bairros_2023.csv)
aplica as mesmas regras às mesmas datas. Cada imagem é processada uma vez:
a referência do Recife é comum a todos os bairros naquele dia. O campo
`bairro` usa o nome do ESIG. Linhas com `aceita_50 = 0` permanecem na tabela,
com `anomalia_c` vazia. Para reproduzir o primeiro dia do tutorial e depois
o ano, use o mesmo ambiente e GeoJSON descritos acima:

```bash
/tmp/pulso-lst/bin/python backend/scripts/lst_bairros.py \
  backend/app/data/bairros_esig.geojson /tmp/pul20_2023-10-28.csv --data 2023-10-28
/tmp/pulso-lst/bin/python backend/scripts/lst_bairros.py \
  backend/app/data/bairros_esig.geojson backend/notebooks/saidas/pul20_bairros_2023.csv
```

O teste `backend/tests/test_lst_bairros_2023.py` confere a presença de cada
bairro em cada data e compara as linhas de Boa Viagem com o CSV do piloto.

Foram 2.820 combinações de bairro e data; 270 passaram pelo corte na janela
chuvosa e 356 na seca. Dos 94 bairros, **80** tiveram observações aceitas em
pelo menos dois meses diferentes **em cada janela**. Os demais 14 permanecem
na tabela, mas 2023 não serve como ano comparável para eles por essa regra.
