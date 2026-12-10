"""Teste de fumaça do script da US23 (scripts/gerar_baselines.py).

Roda o script de verdade em um diretório temporário, com os dados
versionados (igual ao padrão de test_gerar_glm.py para a US24).
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("matplotlib")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import analise_bairro  # noqa: E402
import gerar_baselines  # noqa: E402
import baselines as us23_baselines  # noqa: E402

pytestmark = pytest.mark.skipif(
    not analise_bairro.CASOS_HISTORICO.exists(),
    reason="dados históricos US04 (sinan_bairro_se_2016_2025.csv) não gerados neste ambiente",
)


def test_cli_gera_artefatos(tmp_path):
    codigo = gerar_baselines.main([
        "--temporadas", "2025",
        "--saida", str(tmp_path),
    ])
    assert codigo == 0

    arquivos = {
        "us23_validacao_temporal.csv",
        "us23_previsoes.csv",
        "us23_recall_alto_risco.csv",
        "us23_baselines.png",
        "us23_meta.json",
    }
    for nome in arquivos:
        assert (tmp_path / nome).exists(), nome

    meta = json.loads((tmp_path / "us23_meta.json").read_text(encoding="utf-8"))
    assert meta["dados"]["n_obs"] > 0
    assert meta["especificacao"]["baselines"] == list(us23_baselines.BASELINES_US23)
    assert set(meta["saidas"]) == arquivos
    assert [f["temporada"] for f in meta["validacao"]["folds"]] == [2025]
    assert set(meta["resultados"]["mae_medio"]) == set(us23_baselines.BASELINES_US23)

    validacao = pd.read_csv(tmp_path / "us23_validacao_temporal.csv")
    assert set(validacao["temporada"]) == {2025}
    assert set(validacao["modelo"]) == set(us23_baselines.BASELINES_US23)
    assert validacao["skill_vs_persistencia"].notna().all()

    previsoes = pd.read_csv(tmp_path / "us23_previsoes.csv")
    for baseline in us23_baselines.BASELINES_US23:
        # persistência e sazonal toleram NaN (sem semana de referência no histórico).
        assert (previsoes[f"pred_{baseline}"].dropna() >= 0).all()
    assert previsoes["pred_canal_endemico"].notna().all()

    recall = pd.read_csv(tmp_path / "us23_recall_alto_risco.csv")
    assert set(recall["modelo"]) == set(us23_baselines.BASELINES_US23)
    assert recall["precisao"].dropna().between(0, 1).all()

    assert (tmp_path / "us23_baselines.png").stat().st_size > 5_000
