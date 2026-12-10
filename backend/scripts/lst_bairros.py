"""Tabela anual de temperatura e cobertura dos bairros por passagem."""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import rasterio

from catalogo_landsat import passagens, token_landsat
from piloto_lst import GDAL, linha_passagem, montar_mosaico, resumo, territorios_esig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("geojson", type=Path)
    parser.add_argument("saida_csv", type=Path)
    parser.add_argument("--data", help="Selecionar apenas uma passagem (AAAA-MM-DD)")
    parser.add_argument("--ano", type=int, default=2023)
    args = parser.parse_args()
    with rasterio.Env(**GDAL):
        bbox, grade, cidade, bairros = territorios_esig(args.geojson)
    grupos = passagens(bbox, args.ano)
    itens = sorted((item for item in grupos.items() if not args.data or item[0][1] == args.data),
                   key=lambda item: item[0][1])
    if not itens:
        parser.error("Nenhuma passagem encontrada no recorte")
    token = token_landsat()

    def processar(item):
        (estacao, data), cenas = item
        mosaico = montar_mosaico(cenas, grade, cidade.shape, token)
        recife = resumo(mosaico, cidade)
        pixels = mosaico.ravel()
        linhas = []
        for nome, indices in sorted(bairros.items()):
            linha = linha_passagem(data, estacao, cenas, resumo(pixels, indices), recife)
            linhas.append({"bairro": nome, **linha})
        return linhas

    with ThreadPoolExecutor(max_workers=4) as pool:
        linhas = [linha for lote in pool.map(processar, itens) for linha in lote]
    args.saida_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.saida_csv.open("w", newline="", encoding="utf-8") as arquivo:
        writer = csv.DictWriter(arquivo, fieldnames=linhas[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(linhas)


if __name__ == "__main__":
    main()
