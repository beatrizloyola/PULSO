"""Testes offline do piloto, executados no ambiente de requirements-piloto-lst."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import rasterio
except ModuleNotFoundError:
    raise unittest.SkipTest("requer ambiente do piloto Landsat")

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import piloto_lst


class TestPilotoLST(unittest.TestCase):
    def test_qa_e_escala_termica(self):
        qa = np.array([64, 64, 1, 2, 4, 8, 16, 32, 128, 0], dtype=np.uint16)
        bruto = np.full(qa.shape, 44000)
        bruto[1] = 0
        resultado = piloto_lst.converter_celsius(bruto, qa, 0.00341802, 149)
        self.assertAlmostEqual(resultado[0], 26.24288)
        self.assertTrue(np.isnan(resultado[1:]).all())

    def test_sobreposicao_e_cobertura_na_mesma_data(self):
        cidade = np.array([[True, True, True, True]])
        bairro = np.array([[True, True, False, False]])
        item = (("chuvosa", "2023-04-03"), [{"id": "a"}, {"id": "b"}])
        camadas = [np.array([[32., np.nan, 28., np.nan]]),
                   np.array([[31., np.nan, np.nan, 30.]])]
        with patch.object(piloto_lst, "temperatura", side_effect=camadas):
            linha, _ = piloto_lst.processar(item, {}, cidade, bairro, "")
        self.assertEqual(linha["cobertura_bairro"], 0.5)
        self.assertEqual(linha["cobertura_recife"], 0.75)
        self.assertEqual(linha["anomalia_c"], 2.)

    def test_cidade_encoberta_impede_comparacao(self):
        cidade = np.array([[True, True, True]])
        bairro = np.array([[True, False, False]])
        item = (("seca", "2023-10-04"), [{"id": "a"}])
        with patch.object(piloto_lst, "temperatura", return_value=np.array([[32., np.nan, np.nan]])):
            linha, _ = piloto_lst.processar(item, {}, cidade, bairro, "")
        self.assertEqual(linha["cobertura_bairro"], 1)
        self.assertEqual(linha["aceita_50"], 0)
        self.assertIsNone(linha["anomalia_c"])
