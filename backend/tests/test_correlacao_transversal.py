"""Testes da correlação transversal — US18.

``scipy`` e ``statsmodels`` vêm só do ambiente de análise (``requirements-analysis.txt``);
no CI de ML (que instala apenas ``requirements.txt``) o arquivo inteiro é pulado.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("scipy")
pytest.importorskip("statsmodels")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import correlacao_transversal as ct


def _base_sintetica(n=94, semente=0):
    rng = np.random.default_rng(semente)
    return pd.DataFrame({
        "key": [f"b{i:03d}" for i in range(n)],
        "idh": np.linspace(0.5, 0.9, n) + rng.normal(0, 0.01, n),
        "log1p_densidade": np.linspace(1, 5, n),
        "log1p_zeis": np.linspace(0, 3, n),
        "log1p_area": np.linspace(0, 2, n),
        "vulnerabilidade_score": np.linspace(25, 100, n),
        "casos_por_km2": np.linspace(5, 50, n),
        "incidencia_media_100k": np.linspace(1, 100, n),
    })


def test_variaveis_disponiveis_sem_lst_nem_intermitencia():
    variaveis = ct.variaveis_disponiveis()

    assert "idh" in variaveis
    assert "log1p_densidade" in variaveis
    assert "lst" not in variaveis
    assert "intermitencia" not in variaveis


def test_spearman_pares_diagonal_e_limites():
    base = _base_sintetica()
    variaveis = ct.variaveis_disponiveis()

    matriz = ct.matriz_correlacao(base, variaveis)
    pares = ct.spearman_pares(base, variaveis)

    # Diagonal = 1 (por construção da matriz).
    assert np.allclose(np.diag(matriz.values), 1.0)
    # rho em [-1, 1].
    assert pares["rho"].between(-1, 1).all()
    # BH: q >= p para todo par.
    assert (pares["q"] >= pares["p"] - 1e-12).all()
    # n = 94 em todos os pares.
    assert (pares["n"] == 94).all()


def test_spearman_pares_correlacao_perfeita():
    base = pd.DataFrame({
        "a": np.arange(20, dtype=float),
        "b": np.arange(20, dtype=float) * 2 + 1,
    })

    pares = ct.spearman_pares(base, ["a", "b"])

    assert pares.loc[0, "rho"] == pytest.approx(1.0)


def test_vif_maior_ou_igual_a_um():
    base = _base_sintetica()
    tabela = ct.vif(base, ct.PREDITORES_VIF)

    assert (tabela["vif"] >= 1.0).all()
    assert set(tabela["variavel"]) == set(ct.PREDITORES_VIF)
    assert set(tabela["status"]) <= {"ok", "atencao", "colinear"}


def test_vif_rejeita_variavel_constante():
    base = _base_sintetica()
    base["log1p_area"] = 1.0

    with pytest.raises(ValueError, match="constantes"):
        ct.vif(base, ct.PREDITORES_VIF)


def test_montar_base_territorial_94_bairros():
    pytest.importorskip("geopandas")
    base = ct.montar_base_territorial()

    assert len(base) == 94
    assert base["key"].is_unique
    assert {"idh", "densidade", "log1p_densidade", "log1p_zeis", "log1p_area",
            "incidencia_media_100k"} <= set(base.columns)
    assert (base["densidade"] > 0).all()


def test_meta_tem_pendencias_lst_e_intermitencia():
    pytest.importorskip("geopandas")
    base = ct.montar_base_territorial()
    pares = ct.spearman_pares(base, ct.variaveis_disponiveis() + [ct.DESFECHO])
    vif_tabela = ct.vif(base, ct.PREDITORES_VIF)

    meta = ct.montar_meta(base=base, correlacoes=pares, vif_tabela=vif_tabela, saidas=[])

    ids = {p["id"] for p in meta["pendencias"]}
    assert "US11" in ids
    assert "US13" in ids
