# Cartão de dados — Ovitrampas SMS/GEVACZ

## Resumo

Camada descritiva de ovitrampas (IPO, IDO e cobertura operacional) por
bairro/ciclo e DS/ciclo, derivada das planilhas operacionais da SMS/GEVACZ.
Não entra no modelo de previsão de dengue.

## Finalidade e escopo

Camada descritiva de IPO, IDO e cobertura operacional por bairro/ciclo e DS/ciclo.
Não integra o modelo de previsão de dengue; qualquer uso como variável exige
aprovação metodológica separada.

## Fonte e ingestão

- **Fonte:** planilhas operacionais SMS Recife / GEVACZ fornecidas para 2024,
  2025 e 2026.
- **Formatos:** XLS por DS nos arquivos rotulados 2024/2025; XLSX geral em 2026.
- **Reprodução:** `backend/scripts/build_ovitrampas.py`, com os arquivos de entrada
  locais apontados por `--input-dir` e `--as-of 2026-12-09` para reproduzir o
  corte desta execução.
- **Privacidade:** planilhas brutas, IDs de armadilhas, matrículas, nomes de
  agentes, endereços e coordenadas não são versionados nem exportados. O parser
  não usa esses campos para calcular as métricas; permanecem apenas em memória
  durante a ingestão.

## Saídas locais

| Arquivo | Grão | Observação |
|---|---|---|
| `ovitrampas_bairro_ciclo_2024_2026.csv` | `ano_fonte × ciclo × bairro × DS canônico` | IPO, IDO, contagens, status agregados e intervalo de datas válido |
| `ovitrampas_cobertura_ds_ciclo_2024_2026.csv` | `ano_fonte × ciclo × DS canônico × DS de origem` | Mantém o DS informado pela SMS separado do DS canônico |
| `ovitrampas_report_2024_2026.json` | execução | Contagens de qualidade, ciclos sem observação e cruzamento de DS |

Os três arquivos são gerados localmente em `backend/app/data/` por padrão, que
permanece fora do Git.

## Semântica

- `ano_fonte` é o rótulo do arquivo nos XLS 2024/2025 e a coluna `ANO` no XLSX
  geral. Não é calculado a partir da data de coleta. A versão do arquivo é usada
  internamente para reconciliar sobreposições e não é exportada.
- Datas de coleta/leitura inválidas ou a mais de um ano de `ano_fonte` são
  convertidas em ausentes e contabilizadas no relatório. O valor informado de
  ovos continua disponível, sem inventar data nem transformar resultado ausente
  em zero.
- Registros com coleta ou leitura posterior a `data_corte` são excluídos dos
  indicadores de ovos e status. As armadilhas listadas permanecem no
  denominador como ativas estimadas, com leitura/status ausente.
- **Leitura válida:** valor numérico inteiro e não negativo em `N_OVOS`, inclusive
  zero.
- **IPO (%):** armadilhas com ovos > 0 ÷ leituras válidas × 100.
- **IDO:** total de ovos ÷ armadilhas positivas. Sem armadilha positiva, IDO fica
  ausente.
- **Ativas estimadas:** linhas de armadilhas listadas menos status explicitamente
  indisponíveis (`F` fechado, `E` extraviado, `R` recusado, `D` desocupado).
  Status em branco ou não classificado não são presumidos indisponíveis.
- **Cobertura de leitura:** leituras válidas ÷ ativas estimadas × 100. Um ovo
  informado junto a status de indisponibilidade é mantido e sinalizado para
  revisão.
- Cópias idênticas no mesmo ciclo são removidas. Para a mesma armadilha e data
  em versões de arquivo diferentes, prevalece a versão mais recente; conflitos
  são contados. Repetições da mesma armadilha/data em ciclos diferentes dentro
  de uma versão são mantidas e reportadas, pois a fonte não define qual ciclo
  corrigir.

## Cobertura observada na execução de referência

Foram lidas 16 planilhas XLS (oito por ano em 2024/2025) e uma planilha geral
XLSX de 2026. Com corte em **2026-12-09**, a entrada produziu 162.963 linhas de
observação antes de deduplicar; 52 cópias idênticas foram removidas e 55
registros de versões anteriores foram substituídos. A série contém 4.428 linhas
bairro-ciclo, cobrindo 86 dos 94 bairros canônicos em pelo menos um período:

| `ano_fonte` | Ciclos com dados | Bairros com série | Intervalo de coleta válido |
|---:|---:|---:|---|
| 2024 | 24 | 72 | 2024-01-02 a 2025-12-30 |
| 2025 | 24 | 74 | 2025-01-06 a 2026-12-09 |
| 2026 | 12 | 86 | 2026-01-26 a 2026-07-15 |

Os intervalos confirmam que o rótulo anual não equivale ao ano-calendário das
coletas. Ciclos sem qualquer data, resultado ou status são reportados como
ausentes, nunca como períodos com zero ovos.

## Limitações e qualidade

- **Divergência de DS:** o território segue o mapeamento canônico do PULSO; o DS
  de origem é preservado em `ds_origem`. Foram sinalizados 39.096 registros
  divergentes, principalmente origem 7 → canônico 8 (18.771) e origem 8 →
  canônico 7 (17.865). O kernel compartilhado não é alterado por esta ingestão.
- **Ciclo ambíguo:** 952 grupos de armadilha/data aparecem em mais de um ciclo da
  mesma versão; 945 têm resultado ou status divergente. São mantidos sem escolha
  automática, podendo afetar comparações entre ciclos.
- **Datas:** 48 datas inválidas e duas fora do horizonte de referência foram
  sinalizadas na execução. Datas são deixadas ausentes; contagens de ovos não
  são descartadas.
- **Corte temporal:** 4.719 registros têm coleta ou leitura posterior a
  2026-12-09; 4.718 resultados de ovos e 141 status foram excluídos dos
  indicadores. As linhas permanecem na contagem de armadilhas como ativas
  estimadas, sem leitura/status futuros; `data_corte` fica registrado no JSON.
- **Conferência com consolidado:** ao comparar valores numéricos de IDO dos
  consolidadores de 2024/2025 com a razão recalculada nas planilhas detalhadas
  brutas (antes do corte temporal),
  1.161/1.465 (2024) e 1.257/1.572 (2025) ficaram a até 0,02 do valor publicado.
  Outros 97 e 90 valores, respectivamente, diferiram; em 207 e 225 casos não
  havia armadilha positiva correspondente nas linhas detalhadas. Não foi
  aplicada correção automática; os valores divergentes precisam de validação
  com a SMS/GEVACZ antes de interpretação epidemiológica.
- Status desconhecidos e ovos associados a status indisponível permanecem
  contabilizados e sinalizados no relatório. O indicador de armadilhas ativas é
  uma estimativa operacional, não uma confirmação de atividade no campo.

Os números acima descrevem a execução com os arquivos fornecidos; o JSON local é
a referência para a contagem detalhada de qualidade. Não se devem inferir valores
ausentes, corrigir os cruzamentos manualmente ou incorporar estas métricas ao
modelo sem validação e aprovação.
