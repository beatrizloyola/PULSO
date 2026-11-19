"""Testes de contrato do módulo de baselines (US23)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import baselines  # noqa: E402
import glm_contagem  # noqa: E402


def test_baselines_us23_inclui_persistencia_sazonal_e_canal():
    assert baselines.BASELINES_US23 == (
        glm_contagem.BASELINE_PERSISTENCIA,
        glm_contagem.BASELINE_SAZONAL,
        baselines.BASELINE_CANAL,
    )
