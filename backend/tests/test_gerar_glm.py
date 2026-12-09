"""Testes do pipeline US24 (scripts/gerar_glm.py).

O ajuste depende de statsmodels, que o CI de ML não instala; por isso o
módulo é pulado quando ele não está disponível. O teste de fumaça roda o
script de verdade em um diretório temporário, com os dados versionados.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels")
pytest.importorskip("matplotlib")

# O matplotlib 3.9 do ambiente de análise usa pyparsing via APIs depreciadas.
pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import gerar_glm  # noqa: E402
import glm_contagem  # noqa: E402


def _painel_sintetico(n_bairros: int = 6, n_semanas: int = 60) -> pd.DataFrame:
    """Painel com contagens Poisson e clima completo, sem depender dos CSVs."""
    rng = np.random.default_rng(42)
    linhas = []
    for i in range(n_bairros):
        for semana in range(n_semanas):
            estacao = np.sin(2 * np.pi * semana / 52)
            media = 1.5 + 0.8 * max(estacao, 0) + 0.1 * i
            # Contagem NB2 (sobredispersa) para o NB2 ter chance de ganhar do
            # Poisson por AIC.
            p = 2.0 / (2.0 + media)
            linhas.append({
                "key": f"BAIRRO {i}",
                "semana": 202301 + semana,
                "casos": float(rng.negative_binomial(2, p)),
                "chuva_mm": 5.0 + 2.0 * estacao + rng.normal(0, 0.5),
                "temp_media": 26.0 + rng.normal(0, 0.5),
                "populacao": 10_000.0 * (i + 1),
            })
    return pd.DataFrame(linhas)


def test_ajustar_poisson_e_nb2_com_offset():
    painel = glm_contagem.carregar_painel_semanal(
        painel=_painel_sintetico()
    )
    df = glm_contagem.filtrar_completos(painel)

    poisson = gerar_glm.ajustar_modelo(df, gerar_glm.MODELO_POISSON)
    nb2 = gerar_glm.ajustar_modelo(df, gerar_glm.MODELO_NB2)

    for resultado in (poisson, nb2):
        assert np.isfinite(resultado.params["const"])
        assert np.isfinite(resultado.llf)
        previsto = gerar_glm.prever(resultado, df, "teste")
        assert previsto.shape == (len(df),)
        assert np.isfinite(previsto).all()
        assert (previsto >= 0).all()
    assert nb2.params["alpha"] > 0
    assert poisson.aic > nb2.aic


def test_ajustar_modelo_rejeita_familia_desconhecida():
    df = glm_contagem.filtrar_completos(
        glm_contagem.carregar_painel_semanal(painel=_painel_sintetico())
    )

    with pytest.raises(ValueError, match="família desconhecida"):
        gerar_glm.ajustar_modelo(df, "zinb")


def test_cli_gera_artefatos_sem_mlflow(tmp_path):
    codigo = gerar_glm.main([
        "--temporadas", "2025",
        "--sem-mlflow",
        "--saida", str(tmp_path),
    ])
    assert codigo == 0

    arquivos = {
        "us24_comparacao_modelos.csv",
        "us24_coeficientes.csv",
        "us24_validacao_temporal.csv",
        "us24_previsoes.csv",
        "us24_ajuste.png",
        "us24_irr.png",
        "us24_meta.json",
    }
    for nome in arquivos:
        assert (tmp_path / nome).exists(), nome

    meta = json.loads((tmp_path / "us24_meta.json").read_text(encoding="utf-8"))
    assert meta["mlflow"] is None
    assert meta["dados"]["n_bairros"] == 94
    assert meta["dados"]["n_obs"] > 0
    assert meta["especificacao"]["offset"] == "log_populacao"
    assert meta["especificacao"]["features"] == glm_contagem.FEATURES
    assert meta["resultados"]["alpha"] > 0
    assert "US08" in [p["dependencia"] for p in meta["pendencias"]]
    assert set(meta["saidas"]) == arquivos
    assert [f["temporada"] for f in meta["validacao"]["folds"]] == [2025]

    comparacao = pd.read_csv(tmp_path / "us24_comparacao_modelos.csv")
    assert set(comparacao["modelo"]) == {"poisson", "glm_nb2"}
    assert comparacao["n_obs"].nunique() == 1
    assert comparacao["convergiu"].all()
    nb2 = comparacao[comparacao["modelo"] == "glm_nb2"].iloc[0]
    assert nb2["alpha"] > 0
    assert nb2["AIC"] < comparacao.loc[
        comparacao["modelo"] == "poisson", "AIC"
    ].iloc[0]

    coef = pd.read_csv(tmp_path / "us24_coeficientes.csv")
    assert set(coef["termo"]) == {"const", *glm_contagem.FEATURES}
    assert set(coef["modelo"]) == {"poisson", "glm_nb2"}
    assert (coef["IC95_inf"] <= coef["coef"]).all()
    assert (coef["coef"] <= coef["IC95_sup"]).all()
    assert (coef["p_valor"].between(0, 1)).all()
    assert np.allclose(coef["IRR"], np.exp(coef["coef"]), rtol=1e-4)

    validacao = pd.read_csv(tmp_path / "us24_validacao_temporal.csv")
    assert set(validacao["temporada"]) == {2025}
    assert set(validacao["modelo"]) == {
        "glm_nb2", "poisson", "persistencia", "sazonal_ingenuo",
    }
    assert validacao["skill_vs_persistencia"].notna().all()

    previsoes = pd.read_csv(tmp_path / "us24_previsoes.csv")
    assert list(previsoes.columns) == gerar_glm.COLUNAS_PREVISOES
    assert (previsoes["pred_glm_nb2"] >= 0).all()
    assert (previsoes["pred_poisson"] >= 0).all()

    for figura in ["us24_ajuste.png", "us24_irr.png"]:
        assert (tmp_path / figura).stat().st_size > 10_000


def test_log_mlflow_registra_run_e_artefatos(tmp_path, monkeypatch):
    mlflow = pytest.importorskip("mlflow")
    from app import config

    monkeypatch.setattr(config, "MLFLOW_ARTIFACT_ROOT", tmp_path / "artefatos")

    validacao = pd.DataFrame([
        {"temporada": 2025, "modelo": "glm_nb2", "mae": 1.0,
         "skill_vs_persistencia": 1.5},
        {"temporada": 2025, "modelo": "poisson", "mae": 1.2,
         "skill_vs_persistencia": 1.8},
        {"temporada": 2025, "modelo": "persistencia", "mae": 0.7,
         "skill_vs_persistencia": 1.0},
        {"temporada": 2025, "modelo": "sazonal_ingenuo", "mae": 2.0,
         "skill_vs_persistencia": 2.9},
    ])
    comparacao = pd.DataFrame([
        {"modelo": "poisson", "AIC": 100.0, "BIC": 110.0, "alpha": np.nan,
         "dispersao_pearson": 5.0, "n_obs": 100},
        {"modelo": "glm_nb2", "AIC": 60.0, "BIC": 70.0, "alpha": 2.0,
         "dispersao_pearson": np.nan, "n_obs": 100},
    ])
    folds = pd.DataFrame([{"temporada": 2025, "n_treino": 100}])
    artefato = tmp_path / "us24_dummy.csv"
    artefato.write_text("x\n1\n", encoding="utf-8")

    info = gerar_glm._log_mlflow(
        tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        experimento="pulso-glm-teste",
        comparacao=comparacao,
        validacao=validacao,
        folds=folds,
        n_obs=100,
        artefatos=[artefato],
    )

    assert info["experimento"] == "pulso-glm-teste"
    assert "tracking_uri" not in info
    mlflow.set_tracking_uri(f"sqlite:///{tmp_path / 'mlflow.db'}")
    client = mlflow.MlflowClient()
    run = client.get_run(info["run_id"])
    assert run.data.tags["historia"] == "US24"
    assert run.data.tags["promovido_para_serving"] == "false"
    assert run.data.metrics["alpha"] == pytest.approx(2.0)
    assert run.data.metrics["fold_2025_mae_nb2"] == pytest.approx(1.0)
    assert "us24_dummy.csv" in [
        a.path for a in client.list_artifacts(info["run_id"])
    ]
