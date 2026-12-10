"""Confere a tabela publicada contra o piloto independente de Boa Viagem."""

import csv
import unittest
from collections import defaultdict
from pathlib import Path


SAIDAS = Path(__file__).resolve().parents[1] / "notebooks" / "saidas"


class TestTabelaBairros(unittest.TestCase):
    def test_bairros_e_referencia_por_data(self):
        with (SAIDAS / "pul20_passagens.csv").open(encoding="utf-8") as arquivo:
            piloto = {linha["data"]: linha for linha in csv.DictReader(arquivo)}
        por_data = defaultdict(list)
        with (SAIDAS / "pul20_bairros_2023.csv").open(encoding="utf-8") as arquivo:
            for linha in csv.DictReader(arquivo):
                por_data[linha["data"]].append(linha)
        self.assertEqual(set(por_data), set(piloto))
        self.assertEqual(len(por_data), 30)
        nomes = {linha["bairro"] for linha in next(iter(por_data.values()))}
        self.assertEqual(len(nomes), 94)
        for data, linhas in por_data.items():
            with self.subTest(data=data):
                self.assertCountEqual([linha["bairro"] for linha in linhas], nomes)
                for linha in linhas:
                    self.assertEqual(linha["recife_c"], piloto[data]["recife_c"])
                    self.assertEqual(linha["cobertura_recife"], piloto[data]["cobertura_recife"])
                    aceita = min(float(linha[k]) for k in ("cobertura_recife", "cobertura_bairro")) >= 0.5
                    self.assertEqual(linha["aceita_50"], str(int(aceita)))
                    self.assertEqual(bool(linha["anomalia_c"]), aceita)
                    if linha["bairro"] == "BOA VIAGEM":
                        self.assertEqual({k: linha[k] for k in piloto[data]}, piloto[data])
