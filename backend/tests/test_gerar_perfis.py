"""Smoke test do pipeline US21 (scripts/gerar_perfis.py).

Roda o script de verdade em um diretório temporário, com os dados versionados.
É pulado no CI de ML, que não instala o stack de análise (scipy/geopandas).
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

gpd = pytest.importorskip("geopandas")
pytest.importorskip("sklearn")
pytest.importorskip("scipy")
pytest.importorskip("matplotlib")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import gerar_perfis  # noqa: E402


def test_gerar_perfis_artefatos(tmp_path):
    # Arquivo de uma execução anterior não pode entrar em meta["saidas"].
    (tmp_path / "us21_antigo.csv").write_text("x", encoding="utf-8")

    codigo = gerar_perfis.main([
        "--saida", str(tmp_path),
        "--n-bootstrap", "5",
    ])
    assert codigo == 0

    meta = json.loads((tmp_path / "us21_meta.json").read_text(encoding="utf-8"))
    k = int(meta["k_escolhido"])
    assert 2 <= k <= 8
    assert meta["n_bairros"] == 94
    assert meta["variaveis"] == ["vulnerabilidade_score", "log_zeis", "log_area"]
    assert meta["bootstrap"]["n"] == 5
    assert meta["bootstrap"]["seed"] == 42
    assert meta["criterios"]["menor_cluster_min"] == 10
    assert meta["criterios"]["ari_p05_min"] == 0.4
    assert k in meta["k_admissiveis"]
    assert "US08" in [p["id"] for p in meta["pendencias"]]
    assert {"US18", "US19", "US22", "US23"} <= {p["id"] for p in meta["pendencias"]}
    assert "proxy" in meta["fonte_populacao"]
    assert "us21_antigo.csv" not in meta["saidas"]
    assert "us21_meta.json" in meta["saidas"]

    escolha = pd.read_csv(tmp_path / "us21_escolha_k.csv")
    assert escolha["k"].tolist() == [2, 3, 4, 5, 6, 7, 8]
    assert escolha["admissivel"].any()
    linha_k = escolha.loc[escolha["k"] == k].iloc[0]
    assert bool(linha_k["admissivel"])
    assert 0 <= linha_k["silhouette"] <= 1
    assert linha_k["menor_cluster"] >= 10
    assert linha_k["ARI_p05"] >= 0.4

    bairros = pd.read_csv(tmp_path / "us21_bairros.csv")
    assert len(bairros) == 94
    assert bairros["key"].is_unique
    assert set(bairros["perfil"]) == set(range(1, k + 1))
    assert bairros["perfil_nome"].str.startswith("Perfil ").all()
    assert bairros["casos_2024"].sum() == meta["cobertura"]["casos_por_ano"]["2024"]
    assert bairros["casos_2025"].sum() == meta["cobertura"]["casos_por_ano"]["2025"]
    assert bairros["populacao"].gt(0).all()
    assert bairros["area_km2"].gt(0).all()

    resumo = pd.read_csv(tmp_path / "us21_perfis.csv")
    assert len(resumo) == k
    assert resumo["n"].sum() == 94
    assert resumo["perfil_nome"].is_unique
    assert resumo["share_ZEIS"].between(0, 1).all()
    assert resumo["incidencia_media_100k"].notna().all()

    validacao = pd.read_csv(tmp_path / "us21_validacao_externa.csv")
    assert set(validacao["metrica"]) == {"incidencia_media_100k", "casos_por_km2"}
    assert validacao["p"].between(0, 1).all()
    assert validacao["n_minimo"].ge(2).all()

    sensibilidade = pd.read_csv(tmp_path / "us21_sensibilidade.csv")
    assert len(sensibilidade) == 4
    assert sensibilidade["especificacao"].iloc[0] == "territorial (primário)"
    assert sensibilidade["especificacao"].str.contains("IDH").any()
    assert sensibilidade["silhouette"].between(-1, 1).all()

    geojson_path = tmp_path / "us21_perfis_bairros.geojson"
    dados = json.loads(geojson_path.read_text(encoding="utf-8"))
    assert len(dados["features"]) == 94
    props = dados["features"][0]["properties"]
    assert set(props) == set(gerar_perfis.COLUNAS_GEOJSON)
    assert props["cluster"] in set(range(k))
    assert props["perfil"] in set(range(1, k + 1))
    assert str(props["perfil_nome"]).startswith("Perfil ")
    lido = gpd.read_file(geojson_path)
    assert len(lido) == 94
    assert lido.crs.to_epsg() == 4326
    assert not lido.geometry.is_empty.any()

    for nome in [
        "us21_silhouette_por_k.png",
        "us21_dendrograma.png",
        "us21_silhouette_clusters.png",
        "us21_mapa_perfis.png",
    ]:
        caminho = tmp_path / nome
        assert caminho.exists(), nome
        assert caminho.stat().st_size > 10_000, nome
        assert nome in meta["saidas"]

    assert "bibliotecas" in meta
    assert meta["bibliotecas"]["scikit-learn"]
    assert meta["silhouette"] == pytest.approx(float(linha_k["silhouette"]))
