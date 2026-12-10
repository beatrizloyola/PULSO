from collections import Counter
from datetime import date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from app.ingestao.ovitrampas import (
    agregar_observacoes,
    deduplicar_observacoes,
    parse_planilha_2026,
    parse_planilha_anual,
)
from app.shared.territorio import normalizar_nome_bairro


def territory_map():
    bairros = [
        ("AFOGADOS", "5"),
        ("VARZEA", "4"),
        ("COHAB", "7"),
        ("RECIFE", "1"),
        ("POCO", "3"),
    ]
    return {
        normalizar_nome_bairro(nome): SimpleNamespace(bairro=nome, ds=ds)
        for nome, ds in bairros
    }


def wide_source():
    # Mesma estrutura das planilhas OVT por DS: cabeçalho de ciclos acima da
    # linha fixa, seguido por trincas DATA / NÚMERO OVOS / OBS.
    return pd.DataFrame([
        [None, None, None, None, None, None, "CICLO 1", None, None,
         "CICLO 2", None, None],
        ["BAIRRO", "AGENTE / MATRICULA", None, "QT", "ID. OVT", None,
         "DATA", "NÚMERO OVOS", "OBS", "DATA", "NÚMERO OVOS", "OBS"],
        ["Afogados I", "agente fixture", None, 1, "OVT-1", None,
         date(2024, 1, 1), 5, None, date(2024, 1, 15), 0, "REC"],
        [None, "agente fixture", None, 1, "OVT-2", None,
         date(2024, 1, 1), 0, None, None, None, "E"],
        ["F", "agente fixture", None, 1, "OVT-3", None,
         None, None, None, None, None, "F"],
    ], dtype=object)


def test_cabecalho_na_primeira_linha_falha_em_vez_de_ler_a_ultima_linha():
    # Sem linha de ciclos acima do cabeçalho, df.iloc[cabecalho - 1] não deve
    # dar wraparound para a última linha da planilha (índice -1 do pandas).
    frame = wide_source().iloc[1:].reset_index(drop=True)
    with pytest.raises(ValueError, match="linha de ciclos não encontrada"):
        parse_planilha_anual(
            frame,
            ano=2024,
            ds_origem="5",
            aba="AFOGADOS I",
            territorios=territory_map(),
        )


def test_xls_wide_adapter_normalizes_alias_and_cycle_groups():
    qualidade = Counter()
    events = parse_planilha_anual(
        wide_source(),
        ano=2024,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
        qualidade=qualidade,
    )

    assert len(events) == 6
    assert {e["bairro"] for e in events} == {"AFOGADOS"}
    assert {e["ds"] for e in events} == {"5"}
    assert {e["ciclo"] for e in events} == {1, 2}
    assert events[0]["id_ovt"] == "OVT-1"
    assert events[0]["data_leitura"] == date(2024, 1, 1)
    assert events[0]["ovos"] == 5
    assert qualidade["bairro_fonte_sentinela"] == 1


def test_indicadores_contam_zero_como_leitura_e_nao_como_ausencia():
    events = parse_planilha_anual(
        wide_source(),
        ano=2024,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
    )
    serie, cobertura, qualidade = agregar_observacoes(events)

    ciclo1 = serie.query("ano_fonte == 2024 and ciclo == 1").iloc[0]
    assert ciclo1["bairro"] == "AFOGADOS"
    assert ciclo1["armadilhas_cadastradas"] == 3
    assert ciclo1["armadilhas_ativas_estimadas"] == 3
    assert ciclo1["armadilhas_com_leitura"] == 2
    assert ciclo1["armadilhas_positivas"] == 1
    assert ciclo1["ovos_total"] == 5
    assert ciclo1["ipo_pct"] == 50
    assert ciclo1["ido"] == 5
    assert ciclo1["cobertura_leitura_pct"] == pytest.approx(66.67)

    # No ciclo 2, E e F são indisponibilidades explícitas; ovos ausentes não
    # são transformados em zero e a leitura com zero ovos conta como IPO=0.
    ciclo2 = serie.query("ano_fonte == 2024 and ciclo == 2").iloc[0]
    assert ciclo2["armadilhas_cadastradas"] == 3
    assert ciclo2["armadilhas_ativas_estimadas"] == 1
    assert ciclo2["armadilhas_com_leitura"] == 1
    assert ciclo2["armadilhas_positivas"] == 0
    assert ciclo2["ovos_total"] == 0
    assert ciclo2["ipo_pct"] == 0
    assert pd.isna(ciclo2["ido"])
    assert cobertura["ds"].tolist() == ["5", "5"]
    assert cobertura["ds_origem"].tolist() == ["5", "5"]
    assert cobertura["bairros_com_armadilhas"].tolist() == [1, 1]
    campos_sensiveis = (
        "id_ovt", "matricula", "agente", "endereco", "latitude", "longitude"
    )
    for frame in (serie, cobertura):
        assert not any(
            campo in coluna.lower()
            for campo in campos_sensiveis
            for coluna in frame.columns
        )
    assert qualidade["ciclos_sem_observacao"] == []


def test_ciclos_vazios_nao_viram_zero_ou_periodo_coberto():
    events = parse_planilha_anual(
        wide_source(),
        ano=2024,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
    )
    # Adiciona o placeholder de um ciclo sem qualquer dado para os 3 OVTs.
    for event in [e for e in events if e["ciclo"] == 1]:
        events.append({
            **event,
            "ciclo": 3,
            "data_coleta": None,
            "data_leitura": None,
            "ovos": None,
            "status": None,
        })

    serie, _, qualidade = agregar_observacoes(events)
    assert 3 not in serie["ciclo"].tolist()
    assert qualidade["ciclos_sem_observacao"] == [{
        "ano_fonte": 2024,
        "ciclo": 3,
        "armadilhas_listadas": 3,
        "motivo": "ciclo sem datas, contagens ou status",
    }]


def test_resultado_de_ovos_com_status_de_indisponibilidade_e_sinalizado():
    events = parse_planilha_anual(
        wide_source(),
        ano=2024,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
    )
    event = next(e for e in events if e["id_ovt"] == "OVT-1" and e["ciclo"] == 1)
    event["status"] = "E"

    serie, _, qualidade = agregar_observacoes(events)
    ciclo1 = serie.query("ano_fonte == 2024 and ciclo == 1").iloc[0]
    assert ciclo1["armadilhas_com_leitura"] == 2
    assert ciclo1["ovos_total"] == 5
    assert qualidade["status_indisponivel_com_resultado"] == 1


def test_data_excel_fora_do_periodo_e_reportada_sem_transformar_ovos_em_zero():
    frame = wide_source()
    frame.iloc[2, 6] = datetime(1900, 1, 2)
    qualidade = Counter()
    events = parse_planilha_anual(
        frame,
        ano=2024,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
        qualidade=qualidade,
    )
    serie, _, _ = agregar_observacoes(events)
    ciclo1 = serie.query("ano_fonte == 2024 and ciclo == 1").iloc[0]

    assert qualidade["datas_coleta_invalidas"] == 1
    assert qualidade["datas_leitura_invalidas"] == 0
    assert ciclo1["armadilhas_com_leitura"] == 2
    assert ciclo1["ovos_total"] == 5


def test_data_fora_do_horizonte_da_referencia_fica_ausente_e_ovos_sao_preservados():
    frame = wide_source()
    frame.iloc[2, 6] = date(2023, 1, 1)
    qualidade = Counter()
    events = parse_planilha_anual(
        frame,
        ano=2025,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
        qualidade=qualidade,
    )
    serie, _, _ = agregar_observacoes(events)
    ciclo1 = serie.query("ano_fonte == 2025 and ciclo == 1").iloc[0]
    evento_fora_horizonte = next(
        e for e in events if e["id_ovt"] == "OVT-1" and e["ciclo"] == 1
    )

    assert evento_fora_horizonte["data_coleta"] is None
    assert qualidade["datas_coleta_fora_do_horizonte_da_referencia"] == 1
    assert ciclo1["armadilhas_com_leitura"] == 2
    assert ciclo1["ovos_total"] == 5


def test_resultados_e_status_depois_da_data_de_corte_nao_entram_nos_indicadores():
    frame = wide_source()
    frame.iloc[2, 6] = datetime(2026, 12, 10)
    frame.iloc[2, 8] = "E"
    qualidade = Counter()
    events = parse_planilha_anual(
        frame,
        ano=2025,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
        qualidade=qualidade,
        data_corte=date(2026, 12, 9),
    )
    serie, _, qualidade_agregacao = agregar_observacoes(events)
    ciclo1 = serie.query("ano_fonte == 2025 and ciclo == 1").iloc[0]
    evento_futuro = next(
        e for e in events if e["id_ovt"] == "OVT-1" and e["ciclo"] == 1
    )

    assert evento_futuro["observacao_futura"]
    assert evento_futuro["ovos"] == 5  # preservado até a camada de agregação
    assert qualidade["observacoes_com_data_posterior_ao_corte"] == 1
    assert ciclo1["armadilhas_cadastradas"] == 3
    assert ciclo1["armadilhas_ativas_estimadas"] == 3
    assert ciclo1["armadilhas_com_leitura"] == 1
    assert ciclo1["ovos_total"] == 0
    assert qualidade_agregacao["observacoes_futuras_excluidas"] == 1
    assert qualidade_agregacao["resultados_ovos_futuros_excluidos"] == 1
    assert qualidade_agregacao["status_futuros_excluidos"] == 1


def test_leitura_futura_exclui_ovos_mas_preserva_data_de_coleta_passada():
    df = pd.DataFrame({
        "Ano": [2026],
        "CICLOS": [1],
        "DS": ["V"],
        "BAIRRO": ["Afogados"],
        "ID_OVT": ["OVT-A"],
        "DT_COLETA": [pd.Timestamp("2026-12-08")],
        "DT_LEITURA": [pd.Timestamp("2026-12-10")],
        "N_OVOS": [5],
        "OBS": [None],
    })
    events = parse_planilha_2026(
        df,
        territorios=territory_map(),
        data_corte=date(2026, 12, 9),
    )

    serie, _, qualidade = agregar_observacoes(events)
    ciclo1 = serie.query("ano_fonte == 2026 and ciclo == 1").iloc[0]

    assert events[0]["data_coleta_futura"] is False
    assert events[0]["data_leitura_futura"] is True
    assert ciclo1["data_coleta_inicio"] == "2026-12-08"
    assert ciclo1["armadilhas_com_leitura"] == 0
    assert ciclo1["ovos_total"] == 0
    assert qualidade["resultados_ovos_futuros_excluidos"] == 1


def test_xlsx_adapter_usa_bairro_canonico_e_registra_ds_divergente():
    df = pd.DataFrame({
        "Ano": [2026, 2026],
        "CICLOS": [1, 1],
        "DS": ["VIII", "VIII"],
        "BAIRRO": ["Cohab", "Cohab"],
        "BAIRRO_AREA": ["Cohab 1", "Cohab 1"],
        "ID_OVT": ["OVT-A", "OVT-B"],
        "DT_COLETA": [pd.Timestamp("2026-01-15"), pd.Timestamp("2026-01-15")],
        "DT_LEITURA": [pd.Timestamp("2026-01-20"), pd.Timestamp("2026-01-20")],
        "N_OVOS": [3, 0],
        "OBS F (Fechado); E (Extraviado); R (Recusado); D (Desocupado); Rec (Recuperada)": [
            None, None
        ],
    })
    quality = Counter()
    events = parse_planilha_2026(df, territorios=territory_map(), qualidade=quality)

    assert len(events) == 2
    assert {e["bairro"] for e in events} == {"COHAB"}
    assert {e["ds"] for e in events} == {"7"}
    assert {e["ds_origem"] for e in events} == {"8"}
    assert quality["ds_origem_divergente_do_shared_kernel"] == 2


def test_falha_se_a_planilha_2026_nao_tiver_colunas_de_contrato():
    with pytest.raises(ValueError, match="colunas obrigatórias ausentes"):
        parse_planilha_2026(
            pd.DataFrame({"Ano": [2026], "CICLOS": [1]}),
            territorios=territory_map(),
        )


def test_contagem_de_ovos_invalida_falha_em_vez_de_tratar_como_zero():
    frame = wide_source()
    frame.iloc[2, 7] = -1
    with pytest.raises(ValueError, match="inteiro não negativo"):
        parse_planilha_anual(
            frame,
            ano=2024,
            ds_origem="5",
            aba="AFOGADOS I",
            territorios=territory_map(),
        )


def test_dedup_remove_linha_identica_e_falha_em_conflito():
    events = parse_planilha_anual(
        wide_source(),
        ano=2024,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
    )
    de_duplicados, estatisticas = deduplicar_observacoes(events + [events[0]])
    assert estatisticas["duplicatas_identicas_removidas"] == 1
    assert len(de_duplicados) == len(events)

    conflito = {**events[0], "ovos": 999}
    with pytest.raises(ValueError, match="dados divergentes"):
        deduplicar_observacoes(events + [conflito])


def test_versao_anual_recente_substitui_sobreposicao_e_conflito_fica_reportado():
    df = pd.DataFrame({
        "Ano": [2026],
        "CICLOS": [1],
        "DS": ["VIII"],
        "BAIRRO": ["Cohab"],
        "BAIRRO_AREA": ["Cohab 1"],
        "ID_OVT": ["OVT-A"],
        "DT_COLETA": [pd.Timestamp("2026-01-15")],
        "DT_LEITURA": [pd.Timestamp("2026-01-20")],
        "N_OVOS": [7],
        "OBS": [None],
    })
    atual = parse_planilha_2026(df, territorios=territory_map())[0]
    atual["ano_fonte"] = 2025
    anterior = {
        **atual,
        "versao_fonte": 2025,
        "ciclo": 24,
        "ovos": 3,
    }

    eventos, estatisticas = deduplicar_observacoes([anterior, atual])

    assert len(eventos) == 1
    assert eventos[0]["ano_fonte"] == 2025
    assert eventos[0]["versao_fonte"] == 2026
    assert eventos[0]["ciclo"] == 1
    assert eventos[0]["ovos"] == 7
    assert estatisticas["duplicatas_entre_versoes_substituidas"] == 1
    assert estatisticas["conflitos_entre_versoes"] == 1


def test_mesma_armadilha_data_em_ciclos_diferentes_fica_sinalizada_sem_deduplicar():
    df = pd.DataFrame({
        "Ano": [2026],
        "CICLOS": [1],
        "DS": ["VIII"],
        "BAIRRO": ["Cohab"],
        "BAIRRO_AREA": ["Cohab 1"],
        "ID_OVT": ["OVT-A"],
        "DT_COLETA": [pd.Timestamp("2026-01-15")],
        "DT_LEITURA": [pd.Timestamp("2026-01-20")],
        "N_OVOS": [7],
        "OBS": [None],
    })
    primeiro = parse_planilha_2026(df, territorios=territory_map())[0]
    segundo = {**primeiro, "ciclo": 2, "ovos": 3}

    eventos, estatisticas = deduplicar_observacoes([primeiro, segundo])

    assert len(eventos) == 2
    assert estatisticas["mesma_armadilha_data_multiplos_ciclos"] == 1
    assert estatisticas["conflito_mesma_armadilha_data_multiplos_ciclos"] == 1


def test_eventos_sem_id_sao_preservados_e_marcados_como_nao_deduplicaveis():
    events = parse_planilha_anual(
        wide_source(),
        ano=2024,
        ds_origem="5",
        aba="AFOGADOS I",
        territorios=territory_map(),
    )
    sem_id = {**events[0], "id_ovt": None}

    mantidos, estatisticas = deduplicar_observacoes([sem_id])

    assert mantidos == [sem_id]
    assert estatisticas["eventos_sem_id_nao_deduplicados"] == 1


def test_area_nao_mapeda_nao_usa_matching_por_substring():
    df = wide_source()
    df.iloc[2, 0] = "TORREAO"
    quality = Counter()
    events = parse_planilha_anual(
        df,
        ano=2024,
        ds_origem="5",
        aba="TORREAO",
        territorios=territory_map(),
        qualidade=quality,
    )
    # A aba TORREAO não é uma chave do mapa de teste; Torreão também não deve
    # ser confundido com Torre por substring.
    assert all(e["bairro"] is None for e in events)
    assert quality["registros_bairro_nao_mapeado"] > 0
    serie, cobertura, _ = agregar_observacoes(events)
    assert serie.empty
    assert cobertura["ds"].isna().all()
    assert cobertura["ds_origem"].tolist() == ["5", "5"]
    assert cobertura["bairros_com_armadilhas"].tolist() == [0, 0]
