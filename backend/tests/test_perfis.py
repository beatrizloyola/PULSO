"""Testes da lógica da US21 — perfis territoriais dos bairros.

``scikit-learn`` e ``scipy`` vêm de ``requirements.txt`` e rodam também no CI
de ML. O único teste que depende do stack geoespacial (``geopandas``) é pulado
lá, porque esse pacote só existe no ambiente de análise.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")
pytest.importorskip("scipy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import analise_bairro
import perfis


def _base_sintetica(
    tamanhos=(26, 49, 19),
    vulnerabilidade=(90.0, 25.0, 63.4),
    zeis=(54.0, 0.0, 3.0),
    areas=(5.36, 0.92, 1.87),
    incidencia=(120.0, 40.0, 80.0),
):
    """Base com três grupos de perfis iguais aos do SP-5."""
    linhas = []
    indice = 0
    for cluster, tamanho in enumerate(tamanhos):
        for _ in range(tamanho):
            indice += 1
            linhas.append({
                "key": f"BAIRRO_{indice:03d}",
                "bairro_id": f"b{indice:03d}",
                "bairro": f"Bairro {indice}",
                "ds": "1",
                "rpa": "RPA 1",
                "populacao": 10_000.0,
                "vulnerabilidade_score": vulnerabilidade[cluster],
                "zeis_ha": zeis[cluster],
                "area_km2": areas[cluster],
                "casos_2024": 10.0 + indice % 5,
                "casos_2025": 8.0 + indice % 3,
                "casos_medios": 9.0,
                "casos_por_km2": 9.0 / areas[cluster],
                "incidencia_media_100k": incidencia[cluster] + indice % 3,
            })
    base = pd.DataFrame(linhas)
    labels = np.repeat(np.arange(len(tamanhos)), tamanhos)
    return base, labels


def _blobs(n_por_grupo=30, semente=0):
    rng = np.random.default_rng(semente)
    centros = np.array([[0.0, 0.0, 0.0], [8.0, 0.0, 0.0], [0.0, 8.0, 0.0]])
    partes = [rng.normal(centro, 0.4, size=(n_por_grupo, 3)) for centro in centros]
    X = np.vstack(partes)
    verdadeiros = np.repeat(np.arange(len(centros)), n_por_grupo)
    return X, verdadeiros


def test_carregar_areas_km2_cobre_94_bairros_positivos():
    pytest.importorskip("geopandas")
    areas = perfis.carregar_areas_km2()

    assert len(areas) == 94
    assert areas["key"].is_unique
    assert (areas["area_km2"] > 0).all()


def test_montar_base_bairros_agrega_desfechos_e_calcula_densidade():
    bairros = analise_bairro.carregar_bairros()
    registros = []
    for i, key in enumerate(bairros["key"]):
        populacao = 1_000.0 + i
        for ano, casos in ((2024, i % 7), (2025, i % 5)):
            registros.append({
                "key": key,
                "semana": ano * 100 + 5,
                "casos": casos,
                "populacao": populacao,
                "incidencia_100k": casos / populacao * 100_000,
            })
    painel = pd.DataFrame(registros)
    areas = pd.DataFrame({
        "key": bairros["key"],
        "area_km2": 0.5 + np.arange(len(bairros)) * 0.1,
    })

    base = perfis.montar_base_bairros(painel=painel, areas=areas)

    assert len(base) == 94
    assert base["key"].is_unique
    assert {"casos_2024", "casos_2025", "casos_medios", "casos_por_km2",
            "incidencia_media_100k", "populacao"} <= set(base.columns)
    assert base["casos_2024"].sum() == sum(i % 7 for i in range(94))
    assert base["casos_2025"].sum() == sum(i % 5 for i in range(94))
    assert np.allclose(
        base["casos_medios"],
        (base["casos_2024"] + base["casos_2025"]) / 2,
    )
    assert np.allclose(base["casos_por_km2"], base["casos_medios"] / base["area_km2"])
    assert base["incidencia_media_100k"].notna().all()
    assert base["populacao"].gt(0).all()


def test_montar_base_bairros_rejeita_bairro_sem_desfecho():
    bairros = analise_bairro.carregar_bairros()
    painel = pd.DataFrame({
        "key": bairros["key"].iloc[1:],
        "semana": 202401,
        "casos": 1,
        "populacao": 1_000.0,
        "incidencia_100k": 100.0,
    })
    areas = pd.DataFrame({"key": bairros["key"], "area_km2": 1.0})

    with pytest.raises(ValueError, match="sem atributo ou desfecho"):
        perfis.montar_base_bairros(painel=painel, areas=areas)


def test_adicionar_features_usa_log1p():
    base, _ = _base_sintetica()

    resultado = perfis.adicionar_features(base)

    assert np.allclose(resultado["log_zeis"], np.log1p(base["zeis_ha"]))
    assert np.allclose(resultado["log_area"], np.log1p(base["area_km2"]))
    assert resultado.loc[resultado["zeis_ha"] == 0, "log_zeis"].eq(0).all()


def test_adicionar_features_rejeita_zeis_negativa():
    base, _ = _base_sintetica()
    base.loc[0, "zeis_ha"] = -1.0

    with pytest.raises(ValueError, match="ZEIS negativa"):
        perfis.adicionar_features(base)


def test_matriz_para_cluster_padroniza_variaveis():
    base = perfis.adicionar_features(_base_sintetica()[0])

    X = perfis.matriz_para_cluster(base)

    assert X.shape == (94, 3)
    assert np.allclose(X.mean(axis=0), 0, atol=1e-9)
    assert np.allclose(X.std(axis=0), 1, atol=1e-9)


def test_matriz_para_cluster_rejeita_variavel_constante():
    base = perfis.adicionar_features(_base_sintetica()[0])
    base["vulnerabilidade_score"] = 50.0

    with pytest.raises(ValueError, match="constantes"):
        perfis.matriz_para_cluster(base)


def test_avaliar_k_estrutura_e_determinismo():
    X, _ = _blobs()

    tabela = perfis.avaliar_k(X, k_min=2, k_max=4, n_bootstrap=5)
    repetida = perfis.avaliar_k(X, k_min=2, k_max=4, n_bootstrap=5)

    assert tabela["k"].tolist() == [2, 3, 4]
    assert all(sum(tamanhos) == len(X) for tamanhos in tabela["tamanhos"])
    assert tabela["silhouette"].between(-1, 1).all()
    assert tabela["menor_cluster"].gt(0).all()
    assert tabela["ARI_p05"].notna().all()
    pd.testing.assert_frame_equal(tabela, repetida)


def test_avaliar_k_recupera_grupos_separados():
    X, verdadeiros = _blobs()

    labels = perfis.ajustar_clusters(X, k=3)

    from sklearn.metrics import adjusted_rand_score

    assert adjusted_rand_score(verdadeiros, labels) == pytest.approx(1.0)


def test_escolher_k_escolhe_maior_silhouette_admissivel():
    tabela = pd.DataFrame([
        {"k": 2, "silhouette": 0.571, "menor_cluster": 26, "ARI_p05": 0.220},
        {"k": 3, "silhouette": 0.468, "menor_cluster": 19, "ARI_p05": 0.522},
        {"k": 4, "silhouette": 0.505, "menor_cluster": 6, "ARI_p05": 0.544},
        {"k": 5, "silhouette": 0.528, "menor_cluster": 6, "ARI_p05": 0.647},
    ])

    assert perfis.escolher_k(tabela) == 3


def test_escolher_k_falha_sem_k_admissivel():
    tabela = pd.DataFrame([
        {"k": 2, "silhouette": 0.571, "menor_cluster": 26, "ARI_p05": 0.220},
        {"k": 4, "silhouette": 0.505, "menor_cluster": 6, "ARI_p05": 0.544},
    ])

    with pytest.raises(ValueError, match="nenhum k admissível"):
        perfis.escolher_k(tabela)


def test_escolher_k_ignora_k_sem_ari():
    tabela = pd.DataFrame([
        {"k": 3, "silhouette": 0.468, "menor_cluster": 19, "ARI_p05": 0.522},
        {"k": 6, "silhouette": 0.523, "menor_cluster": 19, "ARI_p05": np.nan},
    ])

    assert perfis.escolher_k(tabela) == 3


def test_resumir_perfis_agrega_medias_e_share_zeis():
    base, labels = _base_sintetica()

    resumo = perfis.resumir_perfis(base, labels)

    assert resumo["n"].sum() == len(base)
    assert set(resumo["cluster"]) == {0, 1, 2}
    assert resumo.loc[resumo["cluster"] == 0, "share_ZEIS"].iloc[0] == 1.0
    assert resumo.loc[resumo["cluster"] == 1, "share_ZEIS"].iloc[0] == 0.0
    assert resumo.loc[resumo["cluster"] == 2, "vulnerabilidade"].iloc[0] == 63.4


def test_nomear_perfis_reproduz_nomes_do_sp5():
    base, labels = _base_sintetica()
    resumo = perfis.resumir_perfis(base, labels)

    perfis_nomeados = perfis.perfilar(base, labels)

    assert perfis_nomeados["perfil"].tolist() == [1, 2, 3]
    assert perfis_nomeados["perfil_nome"].tolist() == [
        "Perfil 1 — muito ZEIS / território extenso",
        "Perfil 2 — ZEIS residual / intermediário",
        "Perfil 3 — sem ZEIS / território compacto",
    ]
    # Numeração por vulnerabilidade decrescente, independente do id do cluster.
    assert perfis_nomeados["cluster"].tolist() == [0, 2, 1]
    assert len(resumo) == 3


def test_aplicar_perfis_entrega_contrato_de_handoff():
    base, labels = _base_sintetica()
    resumo = perfis.perfilar(base, labels)

    saida = perfis.aplicar_perfis(base, labels, resumo)

    assert len(saida) == len(base)
    assert {"key", "perfil", "perfil_nome"} <= set(saida.columns)
    assert set(saida["perfil"]) == {1, 2, 3}
    assert saida[["perfil", "perfil_nome"]].notna().all().all()
    por_perfil = saida.groupby("perfil")["perfil_nome"].nunique()
    assert por_perfil.eq(1).all()


def test_validar_externo_detecta_diferenca_na_incidencia():
    base, labels = _base_sintetica()

    validacao = perfis.validar_externo(base, labels)

    assert validacao["metrica"].tolist() == list(perfis.DESFECHOS_VALIDACAO)
    incidencia = validacao[validacao["metrica"] == "incidencia_media_100k"].iloc[0]
    assert incidencia["p"] < 0.01
    assert validacao["n_minimo"].tolist() == [19, 19]


def test_validar_externo_nao_inventa_diferenca():
    base, labels = _base_sintetica()
    base["incidencia_media_100k"] = 50.0 + np.arange(len(base)) % 3

    validacao = perfis.validar_externo(base, labels, desfechos=("incidencia_media_100k",))

    assert validacao.loc[0, "p"] > 0.05


def test_validar_externo_rejeita_cluster_com_um_bairro():
    base, labels = _base_sintetica()
    labels = labels.copy()
    labels[0] = 99

    with pytest.raises(ValueError, match="ao menos 2 bairros"):
        perfis.validar_externo(base, labels)
