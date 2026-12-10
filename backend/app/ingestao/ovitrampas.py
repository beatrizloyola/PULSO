"""ACL das planilhas de ovitrampas da SMS/GEVACZ.

As planilhas externas (XLS por DS em 2024/2025 e XLSX tabular em 2026) são
normalizadas para observações por armadilha e ciclo. O identificador da
armadilha, matrícula do agente, endereço e coordenadas ficam somente em
memória durante a ingestão; a saída agregada contém bairro × ciclo.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Mapping

import pandas as pd
import xlrd

from app.shared.territorio import TerritorioId, normalizar_nome_bairro

STATUS_INDISPONIVEL = {"F", "E", "R", "D"}
ROMANOS_DS = {
    "I": "1",
    "II": "2",
    "III": "3",
    "IV": "4",
    "V": "5",
    "VI": "6",
    "VII": "7",
    "VIII": "8",
}

# Nomes de áreas operacionais que aparecem nas planilhas da SMS. Os aliases
# são explícitos: não usamos substring ou fuzzy matching para atribuir bairro.
_ALIASES_BAIRRO = {
    "AFOGADOS I": "AFOGADOS",
    "AFOGADOS II": "AFOGADOS",
    "AFOGADOS III": "AFOGADOS",
    "ALTO J. BONIFACIO": "ALTO JOSE BONIFACIO",
    "ALTO J BONIFACIO": "ALTO JOSE BONIFACIO",
    "BARRO II": "BARRO",
    "BRASILIA": "BRASILIA TEIMOSA",
    "BREJO DO BEBERIBE": "BREJO DE BEBERIBE",
    "COHAB 1": "COHAB",
    "COHAB I": "COHAB",
    "COHAB 2": "COHAB",
    "COHAB II": "COHAB",
    "COHAB 3": "COHAB",
    "COHAB III": "COHAB",
    "COHAB 4": "COHAB",
    "COHAB IV": "COHAB",
    "CORR. DO JENIPAPO": "CORREGO DO JENIPAPO",
    "CORREGO DA JENIPAPO": "CORREGO DO JENIPAPO",
    "IBURA 1": "IBURA",
    "IBURA I": "IBURA",
    "IBURA 2": "IBURA",
    "IBURA II": "IBURA",
    "IBURA 3": "IBURA",
    "IBURA III": "IBURA",
    "JARDIM SAO PAULO I": "JARDIM SAO PAULO",
    "JARDIM SAO PAULO II": "JARDIM SAO PAULO",
    "M. DA CONCEICAO": "MORRO DA CONCEICAO",
    "POCO DA PANELA": "POCO",
    "RECIFE ANTIGO": "RECIFE",
    "V. BAIXO": "VARZEA",
    "VARZEA BAIXO": "VARZEA",
    "V. BARREIRAS": "VARZEA",
    "VARZEA BARREIRAS": "VARZEA",
    "V. BRASILIT": "VARZEA",
    "VARZEA BRASILIT": "VARZEA",
    "V. CDU": "VARZEA",
    "VARZEA CDU": "VARZEA",
    "V. UR-7": "VARZEA",
    "VARZEA UR-7": "VARZEA",
}
_ALIASES_BAIRRO = {
    normalizar_nome_bairro(origem): normalizar_nome_bairro(destino)
    for origem, destino in _ALIASES_BAIRRO.items()
}
_BAIRRO_SENTINELAS = {
    "",
    "F",
    "N/A",
    "NA",
    "NAN",
    "NONE",
    "NULL",
    "IGNORADO",
    "NAO INFORMADO",
    "DESCONHECIDO",
}
_AUSENTES = {"", "-", "—", "N/A", "NA", "NAN", "NONE", "NULL"}


def _ausente(valor) -> bool:
    if valor is None:
        return True
    if isinstance(valor, str):
        return valor.strip().upper() in _AUSENTES
    try:
        return bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False


def _normalizar_coluna(valor) -> str:
    texto = "" if _ausente(valor) else str(valor).strip().upper()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", texto).split())


def _normalizar_id(valor) -> str | None:
    if _ausente(valor):
        return None
    if isinstance(valor, (int, float)) and math.isfinite(float(valor)):
        numero = float(valor)
        if numero.is_integer():
            return str(int(numero))
    return str(valor).strip()


def _inteiro(valor, campo: str) -> int | None:
    if _ausente(valor):
        return None
    try:
        numero = float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"Ovitrampas: {campo} contém valor não numérico.") from None
    if not math.isfinite(numero) or numero < 0 or not numero.is_integer():
        raise ValueError(f"Ovitrampas: {campo} deve ser um inteiro não negativo.")
    return int(numero)


def _data_excel(valor, datemode: int = 0) -> date | None:
    if _ausente(valor):
        return None
    if isinstance(valor, pd.Timestamp):
        convertido = valor.date()
        if not 2000 <= convertido.year <= 2040:
            raise ValueError("Ovitrampas: data fora do período válido.")
        return convertido
    if isinstance(valor, datetime):
        convertido = valor.date()
        if not 2000 <= convertido.year <= 2040:
            raise ValueError("Ovitrampas: data fora do período válido.")
        return convertido
    if isinstance(valor, date):
        if not 2000 <= valor.year <= 2040:
            raise ValueError("Ovitrampas: data fora do período válido.")
        return valor
    if isinstance(valor, (int, float)) and math.isfinite(float(valor)):
        try:
            convertido = xlrd.xldate_as_datetime(float(valor), datemode).date()
        except (OverflowError, xlrd.XLDateError):
            raise ValueError("Ovitrampas: data em formato Excel inválido.") from None
        if not 2000 <= convertido.year <= 2040:
            raise ValueError("Ovitrampas: serial fora do período válido de datas.")
        return convertido
    texto = str(valor).strip()
    if not re.search(r"\b(?:19|20)\d{2}\b", texto):
        raise ValueError("Ovitrampas: data textual sem ano explícito.")
    try:
        convertido = pd.to_datetime(texto, dayfirst=True, errors="coerce")
    except (TypeError, ValueError):
        convertido = pd.NaT
    if pd.isna(convertido):
        raise ValueError("Ovitrampas: data em formato desconhecido.")
    if not 2000 <= convertido.year <= 2040:
        raise ValueError("Ovitrampas: data fora do período válido.")
    return convertido.date()


def _ovos(valor, qualidade: Counter) -> tuple[int | None, str | None]:
    if _ausente(valor):
        return None, None
    try:
        return _inteiro(valor, "N_OVOS"), None
    except ValueError:
        # Algumas planilhas antigas têm código de status ou texto em células
        # N_OVOS. Isso não vira zero; status documentado é resgatado, outros
        # valores ficam ausentes e entram no relatório de qualidade.
        status = _status(valor)
        if status and status != "OUTRO":
            qualidade["status_encontrado_na_coluna_ovos"] += 1
            return None, status
        try:
            numero = float(str(valor).strip().replace(",", "."))
        except (TypeError, ValueError):
            qualidade["ovos_nao_numericos"] += 1
            return None, None
        if not math.isfinite(numero) or numero < 0 or not numero.is_integer():
            raise ValueError("Ovitrampas: N_OVOS deve ser inteiro não negativo.")
        return int(numero), None


def _status(valor) -> str | None:
    if _ausente(valor):
        return None
    texto = _normalizar_coluna(valor)
    if not texto:
        return None
    primeiro = texto.split()[0]
    if primeiro in {"F", "E", "R", "D"}:
        return primeiro
    if primeiro == "REC" or texto == "RECUPERADA":
        return "REC"
    palavras = {
        "FECHADO": "F",
        "EXTRAVIADO": "E",
        "RECUSADO": "R",
        "DESOCUPADO": "D",
        "RECUPERADA": "REC",
    }
    return palavras.get(texto, "OUTRO")


def _ds_numero(valor) -> str | None:
    if _ausente(valor):
        return None
    texto = _normalizar_coluna(valor)
    texto = re.sub(r"^DS\s+", "", texto)
    if texto in ROMANOS_DS:
        return ROMANOS_DS[texto]
    try:
        numero = int(float(texto))
    except (ValueError, TypeError):
        return None
    return str(numero) if 1 <= numero <= 8 else None


def _territorio_bairro(nome, territorios: Mapping[str, TerritorioId]):
    """Resolve somente nomes canônicos e aliases explícitos da SMS."""
    chave = normalizar_nome_bairro(str(nome or ""))
    chave = _ALIASES_BAIRRO.get(chave, chave)
    return territorios.get(chave)


def territorios_canonicos() -> dict[str, TerritorioId]:
    """Carrega o shared kernel (94 bairros e DS) a partir do cadastro oficial."""
    from app import config
    from app.services.data_fetch import ensure_data_file
    from app.shared.territorio import todos_territorios

    if not list(config.DATA_DIR.glob("distritos_sanitarios_*.csv")):
        ensure_data_file("distritos_sanitarios_d8d649d6.csv")
    return {
        territorio.bairro_normalizado: territorio
        for territorio in todos_territorios()
    }


def _territorio_da_fonte(
    bairro_origem,
    aba: str,
    territorios: Mapping[str, TerritorioId],
    qualidade: Counter,
):
    bruto = "" if _ausente(bairro_origem) else str(bairro_origem).strip()
    chave = normalizar_nome_bairro(bruto) if bruto else ""
    if chave in _BAIRRO_SENTINELAS:
        bruto = ""
        chave = ""

    if chave:
        territorio = _territorio_bairro(bruto, territorios)
        if territorio:
            if chave in _ALIASES_BAIRRO:
                qualidade["aliases_bairro_aplicados"] += 1
            return territorio, bruto

    # As planilhas antigas têm células de BAIRRO mescladas; o nome da aba
    # identifica a área. Só usamos a aba se ela também resolver exatamente
    # (ou por alias explícito) no território canônico.
    territorio = _territorio_bairro(aba, territorios)
    if territorio:
        qualidade["bairro_resolvido_pela_aba"] += 1
        return territorio, str(aba).strip()

    qualidade["registros_bairro_nao_mapeado"] += 1
    label = bruto or str(aba).strip()
    bairros_nao_mapeados = qualidade.setdefault(
        "bairros_origem_nao_mapeados", Counter()
    )
    bairros_nao_mapeados[label] += 1
    return None, label


def _novo_evento(
    *,
    ano: int,
    versao_fonte: int | None = None,
    ciclo: int,
    id_ovt,
    bairro_origem,
    ds_origem,
    data_coleta,
    data_leitura,
    ovos,
    status,
    formato_origem,
    territorios: Mapping[str, TerritorioId],
    qualidade: Counter,
    aba: str = "",
    datemode: int = 0,
    data_corte: date | None = None,
    # True nos XLS por DS (2024/2025): a planilha tem uma única coluna DATA
    # por ciclo, usada como coleta e leitura. Evita reparse e contagem
    # duplicada de qualidade quando a mesma data é inválida/fora do horizonte.
    mesma_data_coleta_e_leitura: bool = False,
) -> dict:
    ovt_id = _normalizar_id(id_ovt)
    if ovt_id is None:
        qualidade["linhas_sem_id_ovt"] += 1
    territorio, area = _territorio_da_fonte(
        bairro_origem, aba, territorios, qualidade
    )
    ds_src = _ds_numero(ds_origem)
    if ds_src is None:
        qualidade["linhas_sem_ds_origem"] += 1
    ds_canonico = territorio.ds if territorio else None
    if ds_src and ds_canonico and ds_src != str(ds_canonico):
        qualidade["ds_origem_divergente_do_shared_kernel"] += 1
        cruzamento_ds = qualidade.setdefault(
            "cruzamento_ds_origem_canonico", Counter()
        )
        cruzamento_ds[(ds_src, str(ds_canonico))] += 1

    status_norm = _status(status)
    try:
        coleta = _data_excel(data_coleta, datemode)
    except ValueError:
        qualidade["datas_coleta_invalidas"] += 1
        coleta = None
    if coleta is not None and abs(coleta.year - ano) > 1:
        qualidade["datas_coleta_fora_do_horizonte_da_referencia"] += 1
        coleta = None
    if mesma_data_coleta_e_leitura:
        leitura = coleta
    else:
        try:
            leitura = _data_excel(data_leitura, datemode)
        except ValueError:
            qualidade["datas_leitura_invalidas"] += 1
            leitura = None
        if leitura is not None and abs(leitura.year - ano) > 1:
            qualidade["datas_leitura_fora_do_horizonte_da_referencia"] += 1
            leitura = None
    coleta_futura = bool(
        data_corte is not None and coleta is not None and coleta > data_corte
    )
    leitura_futura = bool(
        data_corte is not None and leitura is not None and leitura > data_corte
    )
    observacao_futura = coleta_futura or leitura_futura
    if observacao_futura:
        qualidade["observacoes_com_data_posterior_ao_corte"] += 1
    ovos_total, status_no_campo_ovos = _ovos(ovos, qualidade)
    if status_norm is None:
        status_norm = status_no_campo_ovos
    elif status_no_campo_ovos is not None:
        qualidade["status_duplicado_em_ovos_e_obs"] += 1

    if status_norm == "OUTRO":
        qualidade["observacoes_status_nao_classificadas"] += 1

    return {
        "ano_fonte": int(ano),
        "versao_fonte": int(versao_fonte if versao_fonte is not None else ano),
        "ciclo": int(ciclo),
        "id_ovt": ovt_id,
        "bairro": territorio.bairro if territorio else None,
        "ds": str(ds_canonico) if ds_canonico else None,
        "bairro_origem": area,
        "ds_origem": ds_src,
        "data_coleta": coleta,
        "data_leitura": leitura,
        "ovos": ovos_total,
        "status": status_norm,
        "formato_origem": formato_origem,
        "observacao_futura": observacao_futura,
        "data_coleta_futura": coleta_futura,
        "data_leitura_futura": leitura_futura,
    }


def _cabecalho_linha(df: pd.DataFrame, max_linhas: int = 30) -> int:
    for indice in range(min(max_linhas, len(df))):
        valores = {_normalizar_coluna(v) for v in df.iloc[indice].tolist()}
        if "BAIRRO" in valores and "ID OVT" in valores:
            return indice
    raise ValueError("Ovitrampas: cabeçalho BAIRRO/ID OVT não encontrado.")


def _ciclos_na_linha(row: pd.Series) -> list[tuple[int, int]]:
    ciclos = []
    for coluna, valor in enumerate(row.tolist()):
        if _ausente(valor):
            continue
        encontrado = re.fullmatch(
            r"CICLO\s*(\d+)", _normalizar_coluna(valor)
        )
        if encontrado:
            ciclos.append((int(encontrado.group(1)), coluna))
    return ciclos


def parse_planilha_anual(
    df: pd.DataFrame,
    *,
    ano: int,
    ds_origem: str,
    aba: str,
    territorios: Mapping[str, TerritorioId],
    qualidade: Counter | None = None,
    datemode: int = 0,
    data_corte: date | None = None,
) -> list[dict]:
    """Converte uma aba larga XLS (um grupo DATA/OVOS/OBS por ciclo)."""
    qualidade = qualidade if qualidade is not None else Counter()
    cabecalho = _cabecalho_linha(df)
    if cabecalho == 0:
        raise ValueError("Ovitrampas: linha de ciclos não encontrada.")
    ciclos = _ciclos_na_linha(df.iloc[cabecalho - 1])
    if not ciclos:
        raise ValueError("Ovitrampas: linha de ciclos não encontrada.")

    nomes = [_normalizar_coluna(v) for v in df.iloc[cabecalho].tolist()]
    try:
        bairro_col = nomes.index("BAIRRO")
        id_col = nomes.index("ID OVT")
    except ValueError:
        raise ValueError("Ovitrampas: colunas de bairro/armadilha ausentes.") from None

    eventos = []
    bairro_corrente = None
    for linha in range(cabecalho + 1, len(df)):
        valores = df.iloc[linha].tolist()
        id_ovt = valores[id_col] if id_col < len(valores) else None
        if _ausente(id_ovt):
            continue

        valor_bairro = valores[bairro_col] if bairro_col < len(valores) else None
        area_linha = None
        if not _ausente(valor_bairro):
            valor_normalizado = normalizar_nome_bairro(str(valor_bairro))
            if valor_normalizado not in _BAIRRO_SENTINELAS:
                bairro_corrente = str(valor_bairro).strip()
                area_linha = bairro_corrente
            else:
                qualidade["bairro_fonte_sentinela"] += 1
                area_linha = str(aba).strip()

        area = area_linha or bairro_corrente or str(aba).strip()
        for ciclo, inicio in ciclos:
            data = valores[inicio] if inicio < len(valores) else None
            ovos = valores[inicio + 1] if inicio + 1 < len(valores) else None
            status = valores[inicio + 2] if inicio + 2 < len(valores) else None
            eventos.append(
                _novo_evento(
                    ano=ano,
                    versao_fonte=ano,
                    ciclo=ciclo,
                    id_ovt=id_ovt,
                    bairro_origem=area,
                    ds_origem=ds_origem,
                    data_coleta=data,
                    data_leitura=data,
                    ovos=ovos,
                    status=status,
                    formato_origem="xls_por_ds",
                    territorios=territorios,
                    qualidade=qualidade,
                    aba=aba,
                    datemode=datemode,
                    data_corte=data_corte,
                    mesma_data_coleta_e_leitura=True,
                )
            )
    return eventos


def parse_planilha_2026(
    df: pd.DataFrame,
    *,
    territorios: Mapping[str, TerritorioId],
    qualidade: Counter | None = None,
    data_corte: date | None = None,
) -> list[dict]:
    """Converte a planilha geral 2026 (uma linha por armadilha/ciclo)."""
    qualidade = qualidade if qualidade is not None else Counter()
    colunas = [_normalizar_coluna(c) for c in df.columns]
    indices = {nome: i for i, nome in enumerate(colunas) if nome}
    obs_col = next(
        (i for i, nome in enumerate(colunas) if nome.startswith("OBS")),
        None,
    )
    obrigatorias = {
        "ANO", "CICLOS", "DS", "BAIRRO", "ID OVT",
        "DT COLETA", "DT LEITURA", "N OVOS",
    }
    faltantes = sorted(obrigatorias - set(indices))
    if obs_col is None:
        faltantes.append("OBS")
    if faltantes:
        raise ValueError(
            "Ovitrampas 2026: colunas obrigatórias ausentes: "
            + ", ".join(faltantes)
        )

    eventos = []
    for _, row in df.iterrows():
        id_ovt = row.iloc[indices["ID OVT"]]
        if _ausente(id_ovt):
            continue
        ano = _inteiro(row.iloc[indices["ANO"]], "ANO")
        ciclo = _inteiro(row.iloc[indices["CICLOS"]], "CICLOS")
        if ano is None or ciclo is None or not 1 <= ciclo <= 53:
            raise ValueError("Ovitrampas 2026: ano/ciclo inválido.")
        if ano != 2026:
            qualidade["linhas_ano_diferente_do_arquivo"] += 1

        eventos.append(
            _novo_evento(
                ano=ano,
                versao_fonte=2026,
                ciclo=ciclo,
                id_ovt=id_ovt,
                bairro_origem=row.iloc[indices["BAIRRO"]],
                ds_origem=row.iloc[indices["DS"]],
                data_coleta=row.iloc[indices["DT COLETA"]],
                data_leitura=row.iloc[indices["DT LEITURA"]],
                ovos=row.iloc[indices["N OVOS"]],
                status=row.iloc[obs_col],
                formato_origem="xlsx_2026",
                territorios=territorios,
                qualidade=qualidade,
                data_corte=data_corte,
            )
        )
    return eventos


def ler_fontes(
    input_dir: Path,
    territorios: Mapping[str, TerritorioId],
    *,
    data_corte: date | None = None,
) -> tuple[list[dict], dict]:
    """Lê as planilhas OVT e marca resultados posteriores a ``data_corte``.

    Se o corte não for informado, usa a data local da execução.
    """
    input_dir = Path(input_dir)
    if not input_dir.exists():
        raise FileNotFoundError(f"Diretório de entrada inexistente: {input_dir}")

    qualidade = Counter()
    if data_corte is None:
        data_corte = date.today()
    eventos = []
    arquivos_por_ano = Counter()
    ds_por_ano = defaultdict(set)

    for caminho in sorted(input_dir.rglob("*.xls")):
        if caminho.name.startswith("~$") or not caminho.name.upper().startswith("PLANILHA OVT DS-"):
            continue
        ano_encontrado = re.search(r"OVITRAMPAS\s+(2024|2025)", caminho.as_posix(), re.I)
        if not ano_encontrado:
            continue
        ano = int(ano_encontrado.group(1))
        ds_match = re.search(r"DS-([IVX]+)", caminho.stem, re.I)
        ds_origem = _ds_numero(ds_match.group(1)) if ds_match else None
        if ds_origem is None:
            qualidade["arquivos_ds_nao_identificado"] += 1
            continue
        if ds_origem in ds_por_ano[ano]:
            raise ValueError(f"Ovitrampas {ano}: mais de uma planilha para DS {ds_origem}.")
        ds_por_ano[ano].add(ds_origem)

        excel = pd.ExcelFile(caminho, engine="xlrd")
        datemode = getattr(excel.book, "datemode", 0)
        try:
            for aba in excel.sheet_names:
                df = pd.read_excel(
                    excel, sheet_name=aba, header=None, dtype=object
                )
                eventos.extend(
                    parse_planilha_anual(
                        df,
                        ano=ano,
                        ds_origem=ds_origem,
                        aba=aba,
                        territorios=territorios,
                        qualidade=qualidade,
                        datemode=datemode,
                        data_corte=data_corte,
                    )
                )
        finally:
            excel.close()
        arquivos_por_ano[ano] += 1

    for ano in (2024, 2025):
        faltantes = sorted(set(map(str, range(1, 9))) - ds_por_ano[ano])
        qualidade[f"ds_{ano}_sem_planilha"] = faltantes

    planilhas_2026 = [
        p for p in input_dir.rglob("*.xlsx")
        if "PLANILHA GERAL OVT 2026" in p.name.upper()
        and not p.name.startswith("~$")
    ]
    if len(planilhas_2026) > 1:
        raise ValueError("Ovitrampas 2026: mais de uma planilha geral encontrada.")
    if planilhas_2026:
        caminho = planilhas_2026[0]
        excel = pd.ExcelFile(caminho, engine="openpyxl")
        try:
            escolhida = None
            for aba in excel.sheet_names:
                df = pd.read_excel(excel, sheet_name=aba, dtype=object)
                colunas = {_normalizar_coluna(c) for c in df.columns}
                if {"ANO", "CICLOS", "DS", "BAIRRO", "ID OVT"}.issubset(colunas):
                    escolhida = df
                    break
            if escolhida is None:
                raise ValueError("Ovitrampas 2026: aba geral não encontrada.")
            eventos.extend(
                parse_planilha_2026(
                    escolhida,
                    territorios=territorios,
                    qualidade=qualidade,
                    data_corte=data_corte,
                )
            )
        finally:
            excel.close()
        arquivos_por_ano[2026] += 1
    else:
        qualidade["planilha_geral_2026_ausente"] = 1

    if not eventos:
        raise ValueError("Nenhuma planilha OVT compatível foi encontrada.")

    qualidade["arquivos_lidos_2024_2025"] = sum(
        arquivos_por_ano[ano] for ano in (2024, 2025)
    )
    qualidade["arquivo_geral_2026_lido"] = arquivos_por_ano[2026]
    qualidade["observacoes_lidas"] = len(eventos)
    return eventos, dict(qualidade)


def deduplicar_observacoes(eventos: list[dict]) -> tuple[list[dict], dict]:
    """Deduplica cópias e trata sobreposição entre versões anuais da fonte.

    Linhas repetidas no mesmo arquivo/ano/ciclo só são removidas quando são
    idênticas. Se versões posteriores repetem a mesma armadilha e data de
    coleta, prevalece a versão anual mais recente; conflitos são reportados.
    Repetições da mesma armadilha/data em ciclos diferentes do mesmo arquivo
    são mantidas e reportadas, pois a fonte não informa qual ciclo corrigir.
    """
    unicos = {}
    sem_id = []
    estatisticas = Counter()
    assinatura = (
        "bairro", "ds", "bairro_origem", "ds_origem",
        "data_coleta", "data_leitura", "ovos", "status",
    )
    for evento in eventos:
        id_ovt = evento["id_ovt"]
        if id_ovt is None:
            sem_id.append(evento)
            continue
        versao_fonte = evento.get("versao_fonte", evento["ano_fonte"])
        chave = (
            versao_fonte, evento["ano_fonte"], evento["ciclo"], id_ovt
        )
        valor = tuple(evento[k] for k in assinatura)
        if chave not in unicos:
            unicos[chave] = evento
            continue
        anterior = tuple(unicos[chave][k] for k in assinatura)
        if valor != anterior:
            raise ValueError(
                "Ovitrampas: identificador repetido com dados divergentes "
                "no mesmo ano/ciclo."
            )
        estatisticas["duplicatas_identicas_removidas"] += 1

    por_armadilha_data = defaultdict(list)
    for evento in unicos.values():
        if evento["id_ovt"] is not None and evento["data_coleta"] is not None:
            por_armadilha_data[
                (evento["id_ovt"], evento["data_coleta"])
            ].append(evento)

    mantidos = []
    for grupo in por_armadilha_data.values():
        versoes_fonte = {
            evento.get("versao_fonte", evento["ano_fonte"])
            for evento in grupo
        }
        if len(versoes_fonte) == 1:
            ciclos = {evento["ciclo"] for evento in grupo}
            if len(ciclos) > 1:
                estatisticas["mesma_armadilha_data_multiplos_ciclos"] += 1
                assinaturas = {
                    (evento["ovos"], evento["status"]) for evento in grupo
                }
                if len(assinaturas) > 1:
                    estatisticas[
                        "conflito_mesma_armadilha_data_multiplos_ciclos"
                    ] += 1
            mantidos.extend(grupo)
            continue

        versao_mais_recente = max(versoes_fonte)
        registros_versao_mais_recente = [
            evento for evento in grupo
            if evento.get("versao_fonte", evento["ano_fonte"])
            == versao_mais_recente
        ]
        estatisticas["duplicatas_entre_versoes_substituidas"] += (
            len(grupo) - len(registros_versao_mais_recente)
        )
        # A comparação é feita por versão, sem expor o ID da armadilha.
        assinatura_dados = {
            versao: {
                (
                    evento["ano_fonte"],
                    evento["ciclo"],
                    evento["bairro"],
                    evento["ds"],
                    evento["ovos"],
                    evento["status"],
                )
                for evento in grupo
                if evento.get("versao_fonte", evento["ano_fonte"]) == versao
            }
            for versao in versoes_fonte
        }
        versoes = list(assinatura_dados.values())
        if any(assinatura != versoes[0] for assinatura in versoes[1:]):
            estatisticas["conflitos_entre_versoes"] += 1
        mantidos.extend(registros_versao_mais_recente)

    # Eventos sem data de coleta ou sem ID não podem ser reconciliados entre versões.
    mantidos.extend(
        evento for evento in unicos.values()
        if evento["data_coleta"] is None
    )
    mantidos.extend(sem_id)
    estatisticas["eventos_sem_id_nao_deduplicados"] = len(sem_id)
    estatisticas["observacoes_com_dado_sem_data_nao_reconciliaveis"] = sum(
        evento["data_coleta"] is None
        and (
            evento["data_leitura"] is not None
            or evento["ovos"] is not None
            or evento["status"] is not None
        )
        for evento in [*unicos.values(), *sem_id]
    )
    estatisticas["eventos_apos_deduplicacao"] = len(mantidos)
    return mantidos, dict(estatisticas)


def agregar_observacoes(eventos: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Agrega IPO/IDO por bairro×ciclo e cobertura por DS×ciclo.

    IPO = armadilhas positivas / leituras válidas.
    IDO = ovos / armadilhas positivas. Ausência de leitura nunca vira zero.
    """
    eventos, deduplicacao = deduplicar_observacoes(eventos)
    qualidade = Counter()
    normalizados = []
    for evento in eventos:
        if not evento.get("observacao_futura", False):
            normalizados.append(evento)
            continue

        qualidade["observacoes_futuras_excluidas"] += 1
        if evento["ovos"] is not None:
            qualidade["resultados_ovos_futuros_excluidos"] += 1
        if evento["status"] is not None:
            qualidade["status_futuros_excluidos"] += 1

        observado = dict(evento)
        if evento.get("data_coleta_futura", False):
            observado["data_coleta"] = None
        if evento.get("data_leitura_futura", False):
            observado["data_leitura"] = None
        observado["ovos"] = None
        observado["status"] = None
        normalizados.append(observado)
    eventos = normalizados

    por_periodo = defaultdict(list)
    for evento in eventos:
        por_periodo[(evento["ano_fonte"], evento["ciclo"])].append(evento)

    linhas_bairro = []
    linhas_ds = []
    ciclos_sem_observacao = []
    eventos_bairro_nao_mapeado = Counter()
    ds_crosswalk = Counter()
    resultados_sem_data = 0
    datas_sem_resultado = 0
    status_indisponivel_com_resultado = 0
    status_nao_classificado = 0

    for evento in eventos:
        tem_resultado = evento["ovos"] is not None
        tem_data_leitura = evento["data_leitura"] is not None
        tem_data_coleta = evento["data_coleta"] is not None
        if tem_resultado and not tem_data_coleta:
            resultados_sem_data += 1
        if (
            tem_resultado
            and evento["formato_origem"] == "xlsx_2026"
            and not tem_data_leitura
        ):
            qualidade["ovos_sem_data_leitura_2026"] += 1
        if tem_data_coleta and not tem_resultado:
            datas_sem_resultado += 1
        if (
            evento["status"] in STATUS_INDISPONIVEL
            and (tem_resultado or tem_data_leitura)
        ):
            status_indisponivel_com_resultado += 1
        if evento["status"] == "OUTRO":
            status_nao_classificado += 1

    for (ano_fonte, ciclo), grupo_ciclo in sorted(por_periodo.items()):
        tem_dado = any(
            e["data_coleta"] is not None
            or e["data_leitura"] is not None
            or e["ovos"] is not None
            or e["status"] is not None
            for e in grupo_ciclo
        )
        if not tem_dado:
            ciclos_sem_observacao.append({
                "ano_fonte": ano_fonte, "ciclo": ciclo,
                "armadilhas_listadas": len(grupo_ciclo),
                "motivo": "ciclo sem datas, contagens ou status",
            })
            continue

        por_bairro = defaultdict(list)
        por_ds = defaultdict(list)
        for evento in grupo_ciclo:
            if evento["ds"] and evento["ds_origem"]:
                ds_crosswalk[(evento["ds_origem"], evento["ds"])] += 1
            # A linha ainda participa da cobertura pela DS informada pela SMS
            # mesmo quando o nome do bairro não pôde ser resolvido. Ela não
            # entra na série bairro×ciclo até haver um mapeamento validado.
            if evento["ds"] or evento["ds_origem"]:
                por_ds[(evento["ds"], evento["ds_origem"])].append(evento)
            if not evento["bairro"] or not evento["ds"]:
                eventos_bairro_nao_mapeado[
                    evento["bairro_origem"] or "(vazio)"
                ] += 1
                continue
            por_bairro[(evento["bairro"], evento["ds"])].append(evento)

        for (bairro, ds), observacoes in sorted(por_bairro.items()):
            linhas_bairro.append(_agregar_grupo(
                ano_fonte, ciclo, bairro, ds, observacoes
            ))
        for (ds, ds_origem), observacoes in sorted(
            por_ds.items(),
            key=lambda item: (item[0][0] or "", item[0][1] or ""),
        ):
            linhas_ds.append(_agregar_grupo(
                ano_fonte, ciclo, None, ds, observacoes, ds_origem=ds_origem,
                bairros_cobertos=len({
                    e["bairro"] for e in observacoes if e["bairro"]
                }),
            ))

    colunas = [
        "ano_fonte", "ciclo", "data_coleta_inicio", "data_coleta_fim",
        "bairro", "ds", "armadilhas_cadastradas", "armadilhas_ativas_estimadas",
        "armadilhas_com_leitura", "armadilhas_positivas", "ovos_total",
        "ipo_pct", "ido", "cobertura_leitura_pct",
        "status_fechado", "status_extraviado", "status_recusado",
        "status_desocupado", "status_recuperada", "status_nao_classificado",
    ]
    bairro_df = pd.DataFrame(linhas_bairro, columns=colunas)
    cobertura_colunas = [
        *colunas,
        "ds_origem",
        "bairros_com_armadilhas",
    ]
    ds_df = pd.DataFrame(linhas_ds, columns=cobertura_colunas)
    if not bairro_df.empty:
        bairro_df = bairro_df.sort_values(
            ["ano_fonte", "ciclo", "ds", "bairro"]
        ).reset_index(drop=True)
    if not ds_df.empty:
        ds_df = ds_df.sort_values(["ano_fonte", "ciclo", "ds", "ds_origem"]).reset_index(drop=True)

    quality_report = {
        "deduplicacao": deduplicacao,
        "ciclos_sem_observacao": ciclos_sem_observacao,
        "registros_bairro_nao_mapeado_por_origem": [
            {"bairro_origem": k, "registros": v}
            for k, v in sorted(eventos_bairro_nao_mapeado.items())
        ],
        "cruzamento_ds_origem_canonico": [
            {"ds_origem": origem, "ds_pulso": canonico, "registros": n}
            for (origem, canonico), n in sorted(ds_crosswalk.items())
        ],
        "resultados_sem_data_coleta": resultados_sem_data,
        "datas_coleta_sem_resultado_ovos": datas_sem_resultado,
        "ovos_sem_data_leitura_2026": qualidade["ovos_sem_data_leitura_2026"],
        "observacoes_futuras_excluidas": qualidade["observacoes_futuras_excluidas"],
        "resultados_ovos_futuros_excluidos": (
            qualidade["resultados_ovos_futuros_excluidos"]
        ),
        "status_futuros_excluidos": qualidade["status_futuros_excluidos"],
        "status_indisponivel_com_resultado": status_indisponivel_com_resultado,
        "status_nao_classificado": status_nao_classificado,
    }
    return bairro_df, ds_df, quality_report


def _agregar_grupo(
    ano_fonte: int,
    ciclo: int,
    bairro: str | None,
    ds: str | None,
    observacoes: list[dict],
    *,
    ds_origem: str | None = None,
    bairros_cobertos: int | None = None,
) -> dict:
    status = Counter(e["status"] or "SEM_STATUS" for e in observacoes)
    ativas = sum(
        1 for e in observacoes if e["status"] not in STATUS_INDISPONIVEL
    )
    leituras = [
        e for e in observacoes
        if e["ovos"] is not None
    ]
    ovos_total = sum(e["ovos"] for e in leituras)
    positivas = sum(e["ovos"] > 0 for e in leituras)
    datas = [e["data_coleta"] for e in observacoes if e["data_coleta"]]
    ipo = round(positivas / len(leituras) * 100, 2) if leituras else None
    ido = round(ovos_total / positivas, 2) if positivas else None
    cobertura = round(len(leituras) / ativas * 100, 2) if ativas else None

    return {
        "ano_fonte": ano_fonte,
        "ciclo": ciclo,
        "data_coleta_inicio": min(datas).isoformat() if datas else None,
        "data_coleta_fim": max(datas).isoformat() if datas else None,
        "bairro": bairro,
        "ds": ds,
        "ds_origem": ds_origem,
        "bairros_com_armadilhas": bairros_cobertos,
        "armadilhas_cadastradas": len(observacoes),
        "armadilhas_ativas_estimadas": ativas,
        "armadilhas_com_leitura": len(leituras),
        "armadilhas_positivas": int(positivas),
        "ovos_total": int(ovos_total),
        "ipo_pct": ipo,
        "ido": ido,
        "cobertura_leitura_pct": cobertura,
        "status_fechado": status["F"],
        "status_extraviado": status["E"],
        "status_recusado": status["R"],
        "status_desocupado": status["D"],
        "status_recuperada": status["REC"],
        "status_nao_classificado": status["OUTRO"],
    }
