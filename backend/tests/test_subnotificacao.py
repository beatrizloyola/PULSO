"""Testes do indicador de possível subnotificação (US39).

Dependem de ``scipy``/``statsmodels`` (ambiente de análise), que o CI de ML não
instala; o módulo é pulado sem eles.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("scipy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import glm_contagem  # noqa: E402
import subnotificacao as sub  # noqa: E402


@pytest.mark.parametrize("codigo, esperado", [
    ("1023", sub.NATUREZA_PUBLICA),        # órgão público municipal
    ("2011", sub.NATUREZA_PUBLICA),        # empresa pública (EBSERH)
    ("2038", sub.NATUREZA_PUBLICA),        # sociedade de economia mista
    ("2062", sub.NATUREZA_PRIVADA),        # sociedade empresária limitada
    ("4000", sub.NATUREZA_PRIVADA),        # pessoa física
    ("3999", sub.NATUREZA_SEM_FINS),       # associação privada (filantrópica)
    (1244.0, sub.NATUREZA_PUBLICA),        # lido como float pelo pandas
    (None, None),
    (np.nan, None),
    ("", None),
])
def test_classificar_natureza(codigo, esperado):
    assert sub.classificar_natureza(codigo) == esperado


def _oe(temporada: int, observado: list[float], esperado: list[float]) -> pd.DataFrame:
    return pd.DataFrame({
        "key": [f"B{i}" for i in range(len(observado))],
        "temporada": temporada,
        "observado": observado,
        "esperado": esperado,
    })


def test_suavizar_sinaliza_bairro_grande_sem_casos_e_encolhe_bairro_pequeno():
    # B0: esperado alto e nenhum caso -> abaixo. B1: esperado < 1 e nenhum caso
    # -> sem evidência, encolhe para perto da média.
    oe = _oe(2024, [0, 0, 60, 55, 50, 45], [40, 0.5, 40, 40, 40, 40])
    r = sub.suavizar_razao(oe).set_index("key")

    assert r.loc["B0", "abaixo"]
    assert r.loc["B0", "prob_abaixo"] > 0.99
    assert not r.loc["B1", "abaixo"]
    assert r.loc["B1", "razao_eb"] > r.loc["B1", "razao_bruta"]
    assert r.loc["B1", "prob_abaixo"] < sub.PROB_ABAIXO


def test_suavizar_compara_com_os_pares_e_nao_com_o_nivel_da_temporada():
    # Um ano epidêmico mal previsto (esperado 10× menor para todos) não pode
    # mudar a razão de nenhum bairro: a recalibração usa o total da temporada.
    obs = [5, 30, 60, 55, 50, 45]
    esp = [40, 40, 40, 40, 40, 40]
    base = sub.suavizar_razao(_oe(2024, obs, esp)).set_index("key")
    escalado = sub.suavizar_razao(_oe(2024, obs, [e / 10 for e in esp])).set_index("key")

    np.testing.assert_allclose(base["razao_eb"], escalado["razao_eb"])
    np.testing.assert_allclose(base["prob_abaixo"], escalado["prob_abaixo"])
    assert np.isclose(base["esperado_pares"].sum(), sum(obs))


def test_suavizar_rejeita_esperado_nao_positivo():
    with pytest.raises(ValueError, match="esperado deve ser positivo"):
        sub.suavizar_razao(_oe(2024, [1, 2], [1, 0]))


def test_indicadores_notificacao_separam_rede_de_desfecho():
    notif = pd.DataFrame({
        "key": ["A"] * 5,
        "temporada": 2024,
        "cnes": pd.array([1, 2, 2, 3, 99], dtype="Int64"),
        "descartado": [False, False, False, False, True],
        "criterio": [1, 2, np.nan, 1, 1],
        "hospitalizacao": [1, 2, 9, 2, 1],
        "atraso_dias": [3, 5, 2000, 7, 1],
    })
    cnes = pd.DataFrame({
        "cnes": [1, 2, 3],
        "natureza": [sub.NATUREZA_PUBLICA, sub.NATUREZA_PRIVADA, sub.NATUREZA_SEM_FINS],
    })
    r = sub.indicadores_notificacao(notif, cnes).iloc[0]

    assert r["notificacoes"] == 5
    assert r["frac_descartada"] == pytest.approx(0.2)
    # Rede: o CNES 99 não está no cadastro e fica fora do denominador.
    assert r["cobertura_cnes"] == pytest.approx(0.8)
    assert r["frac_rede_nao_publica"] == pytest.approx(3 / 4)
    assert r["frac_rede_privada"] == pytest.approx(2 / 4)
    # Desfechos só entre não descartadas e com o campo informado.
    assert r["frac_confirmacao_lab"] == pytest.approx(2 / 3)
    assert r["frac_hospitalizada"] == pytest.approx(1 / 3)
    # Atraso de 2000 dias é erro de digitação e não entra na mediana.
    assert r["atraso_mediano_dias"] == pytest.approx(5)


def _cenario_sinalizacao():
    keys = [f"B{i}" for i in range(8)]
    bairros = pd.DataFrame({
        "key": keys,
        "bairro": keys,
        "ds": ["1"] * 4 + ["2"] * 4,
        "cluster": [0, 1] * 4,
        "perfil_nome": ["P"] * 8,
        "idh": [0.95, 0.70, 0.70, 0.70, 0.70, 0.70, 0.70, 0.70],
    })
    temporadas = range(2018, 2024)
    razoes = pd.DataFrame([
        {
            "key": k,
            "temporada": t,
            # B0 (renda alta) e B1 abaixo em todas; B2 só em 2023.
            "abaixo": k in {"B0", "B1"} or (k == "B2" and t == 2023),
            "razao_eb": 0.3 if k in {"B0", "B1", "B2"} else 1.1,
        }
        for k in keys for t in temporadas
    ])
    lisa = pd.DataFrame([
        {"key": k, "temporada": t, "cluster": "LH" if k == "B2" else "ns"}
        for k in keys for t in temporadas
    ])
    notificacao = pd.DataFrame([
        {"key": k, "temporada": t, "frac_rede_nao_publica": 0.2, "com_natureza": 10}
        for k in keys for t in temporadas
    ])
    return razoes, bairros, lisa, notificacao


def test_sinalizar_separa_as_tres_hipoteses():
    razoes, bairros, lisa, notificacao = _cenario_sinalizacao()
    r = sub.sinalizar(razoes, bairros, lisa, notificacao, [2024]).set_index("key")

    assert r.loc["B0", "hipoteses"] == "H1;H3"
    assert r.loc["B0", "leitura"] == sub.LEITURA_H1
    assert r.loc["B1", "hipoteses"] == "H3"
    assert r.loc["B1", "leitura"] == sub.LEITURA_ACESSO
    # B2: cercado de casos e abaixo dos pares na mediana, mas abaixo só em 1
    # temporada -> H2 sem H3.
    assert r.loc["B2", "hipoteses"] == "H2"
    assert not r.loc[["B3", "B4", "B5", "B6", "B7"], "possivel_subnotificacao"].any()


def test_sinalizar_exige_temporadas_minimas():
    razoes, bairros, lisa, notificacao = _cenario_sinalizacao()
    # Em 2020 só há 2 temporadas de evidência (2018 e 2019): nada pode sinalizar.
    r = sub.sinalizar(razoes, bairros, lisa, notificacao, [2020])
    assert not r["possivel_subnotificacao"].any()
    assert (r["temporadas_avaliadas"] == 2).all()


def test_sinalizar_nao_usa_temporada_alvo_nem_futuras():
    razoes, bairros, lisa, notificacao = _cenario_sinalizacao()
    antes = sub.sinalizar(razoes, bairros, lisa, notificacao, [2022])

    # Teste canário: bagunçar 2022 em diante não pode mudar o rótulo de 2022.
    futuro_r = razoes["temporada"] >= 2022
    razoes.loc[futuro_r, "abaixo"] = ~razoes.loc[futuro_r, "abaixo"]
    razoes.loc[futuro_r, "razao_eb"] = 9.0
    lisa.loc[lisa["temporada"] >= 2022, "cluster"] = "LH"
    notificacao.loc[notificacao["temporada"] >= 2022, "frac_rede_nao_publica"] = 1.0
    depois = sub.sinalizar(razoes, bairros, lisa, notificacao, [2022])

    pd.testing.assert_frame_equal(antes, depois)


def _painel_pares() -> pd.DataFrame:
    """4 temporadas, 8 bairros em 2 DS × 2 perfis; B0 notifica 20% dos pares.

    O próprio B0 entra no efeito da sua célula DS × perfil (com B4), o que
    atenua a razão: com 20% a razão fica perto de 1/3, não de 0,2.
    """
    rng = np.random.default_rng(7)
    linhas = []
    for i in range(8):
        for ano in range(2019, 2023):
            for w in range(1, 53):
                estacao = np.sin(2 * np.pi * w / 52)
                media = (4.0 + 2.0 * max(estacao, 0)) * (0.2 if i == 0 else 1.0)
                linhas.append({
                    "key": f"B{i}",
                    "semana": ano * 100 + w,
                    "ds": str(1 + i % 2),
                    "cluster": (i // 2) % 2,
                    "casos": float(rng.negative_binomial(5, 5 / (5 + media))),
                    "chuva_mm": 5.0 + 2.0 * estacao + rng.normal(0, 0.5),
                    "temp_media": 26.0 + rng.normal(0, 0.5),
                    "populacao": 10_000.0,
                })
    return glm_contagem.carregar_painel_semanal(painel=pd.DataFrame(linhas))


def test_esperado_dos_pares_fora_da_amostra_detecta_bairro_que_notifica_menos():
    pytest.importorskip("statsmodels")
    oe = sub.esperado_por_temporada(_painel_pares(), anos_teste=[2021, 2022])
    r = sub.suavizar_razao(oe)

    assert sorted(r["temporada"].unique()) == [2021, 2022]
    b0 = r[r["key"] == "B0"]
    assert b0["abaixo"].all()
    assert (b0["razao_eb"] < 0.5).all()
    assert not r.loc[r["key"] != "B0", "abaixo"].any()
