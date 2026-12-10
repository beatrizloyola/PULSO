#!/usr/bin/env python3
"""Gera IPO/IDO por bairro×ciclo e cobertura operacional das ovitrampas.

Entradas não versionadas: as planilhas SMS/GEVACZ 2024/2025 (XLS por DS) e
2026 (XLSX geral). Por padrão, os arquivos já extraídos ficam em
`backend/app/data/cache/ovitrampas_sms/`. Os resultados locais são gravados em
`backend/app/data/`, fora do Git conforme a política do repositório.

Uso (a partir de backend/):

    python scripts/build_ovitrampas.py --input-dir app/data/cache/ovitrampas_sms
"""
import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config
from app.ingestao.ovitrampas import agregar_observacoes, ler_fontes
from app.services.data_fetch import ensure_data_file
from app.shared.territorio import todos_territorios

TERRITORIOS_FILE = "distritos_sanitarios_d8d649d6.csv"
SERIE_FILE = "ovitrampas_bairro_ciclo_2024_2026.csv"
COBERTURA_FILE = "ovitrampas_cobertura_ds_ciclo_2024_2026.csv"
REPORT_FILE = "ovitrampas_report_2024_2026.json"


def _carregar_territorios():
    if not list(config.DATA_DIR.glob("distritos_sanitarios_*.csv")):
        ensure_data_file(TERRITORIOS_FILE)
    return {
        territorio.bairro_normalizado: territorio
        for territorio in todos_territorios()
    }


def _json_seguro(dados):
    """Converte Counter e chaves tuple para valores JSON determinísticos."""
    resultado = {}
    for chave, valor in sorted(dados.items()):
        if isinstance(valor, Counter):
            resultado[chave] = {
                str(k): int(v) for k, v in sorted(valor.items(), key=lambda item: str(item[0]))
            }
        elif isinstance(valor, list):
            resultado[chave] = valor
        elif isinstance(valor, (str, int, float, bool)) or valor is None:
            resultado[chave] = valor
        else:
            resultado[chave] = str(valor)
    return resultado


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=config.CACHE_DIR / "ovitrampas_sms",
        help="diretório com as planilhas OVT extraídas do arquivo fornecido pela SMS",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=config.DATA_DIR,
        help="diretório local dos CSVs/JSON agregados (padrão: backend/app/data)",
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=date.today(),
        help=(
            "data de corte inclusiva (AAAA-MM-DD); resultados com coleta/leitura "
            "posterior são excluídos. Padrão: data local de execução."
        ),
    )
    args = parser.parse_args()

    territorios = _carregar_territorios()
    eventos, qualidade = ler_fontes(
        args.input_dir, territorios, data_corte=args.as_of
    )
    serie, cobertura, qualidade_agregacao = agregar_observacoes(eventos)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    serie_path = args.output_dir / SERIE_FILE
    cobertura_path = args.output_dir / COBERTURA_FILE
    report_path = args.output_dir / REPORT_FILE
    serie.to_csv(serie_path, index=False, encoding="utf-8")
    cobertura.to_csv(cobertura_path, index=False, encoding="utf-8")

    report = {
        "fonte": "SMS Recife / GEVACZ (arquivo INFORMAÇÕES - GEVACZ)",
        "data_corte": args.as_of.isoformat(),
        "periodo": (
            "Planilhas XLS rotuladas 2024/2025 e XLSX 2026. ano_fonte usa o rótulo "
            "dos XLS e a coluna ANO do XLSX; não é derivado da data de coleta. "
            "Ciclos vazios são listados como ausentes, não como zero."
        ),
        "definicoes": {
            "ipo_pct": "armadilhas positivas / leituras válidas × 100",
            "ido": "ovos contabilizados / armadilhas positivas",
            "ano_fonte": (
                "Rótulo da planilha anual nos XLS 2024/2025; para o XLSX geral, "
                "valor da coluna ANO."
            ),
            "versao_fonte": (
                "Versão do arquivo usada internamente para reconciliar registros: "
                "2024, 2025 ou 2026. Não é exportada."
            ),
            "datas": (
                "Datas ausentes, inválidas ou a mais de um ano do ano_fonte ficam "
                "ausentes e são contabilizadas no relatório; os ovos informados "
                "continuam preservados. Registros com coleta ou leitura posterior "
                "à data_corte não entram nos indicadores."
            ),
            "reconciliacao": (
                "Registros com a mesma armadilha e data de coleta em versões "
                "diferentes mantêm a versão mais recente. Conflitos e repetições "
                "em ciclos diferentes dentro da mesma versão são reportados, não "
                "resolvidos por suposição."
            ),
            "armadilhas_ativas_estimadas": (
                "IDs listados no ciclo menos status explicitamente indisponíveis "
                "(F=fechado, E=extraviado, R=recusado, D=desocupado)."
            ),
            "leitura_valida": (
                "N_OVOS numérico não negativo dentro de um ciclo identificado. "
                "Status de indisponibilidade afetam a estimativa de armadilhas ativas, "
                "mas um resultado de ovos existente não é descartado. Datas inválidas "
                "são reportadas; ovos ausentes nunca viram zero."
            ),
        },
        "qualidade_ingestao": _json_seguro(qualidade),
        "qualidade_agregacao": qualidade_agregacao,
        "arquivos_gerados": {
            "serie_bairro_ciclo": SERIE_FILE,
            "cobertura_ds_ciclo": COBERTURA_FILE,
        },
        "privacidade": (
            "IDs de OVT, matrículas, nomes de agentes/técnicos, endereços e coordenadas "
            "não são exportados nos arquivos agregados."
        ),
    }
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    anos = sorted(serie["ano_fonte"].unique().tolist()) if not serie.empty else []
    bairros = int(serie["bairro"].nunique()) if not serie.empty else 0
    ciclos = (
        int(serie[["ano_fonte", "ciclo"]].drop_duplicates().shape[0])
        if not serie.empty else 0
    )
    print(f"Anos com observações: {anos}")
    print(f"Bairros canônicos com série: {bairros}/94")
    print(f"Períodos bairro×ciclo gerados: {len(serie)} (ciclos distintos: {ciclos})")
    print(
        "Duplicatas idênticas removidas: "
        f"{qualidade_agregacao['deduplicacao']['duplicatas_identicas_removidas']}"
    )
    print(
        "Registros de versões antigas substituídos por medição mais recente: "
        f"{qualidade_agregacao['deduplicacao']['duplicatas_entre_versoes_substituidas']}"
    )
    registros_nao_mapeados = sum(
        item["registros"]
        for item in qualidade_agregacao["registros_bairro_nao_mapeado_por_origem"]
    )
    print(f"Observações com bairro sem mapeamento: {registros_nao_mapeados}")
    print(f"Série agregada: {serie_path}")
    print(f"Cobertura por DS×ciclo: {cobertura_path}")
    print(f"Relatório de qualidade: {report_path}")


if __name__ == "__main__":
    main()
