"""Piloto US11: temperatura de superfície de Boa Viagem e do Recife em 2023."""

import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from PIL import Image, ImageDraw
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_geom
from shapely.geometry import shape

from catalogo_landsat import passagens, token_landsat


# Água permanente: classe 80. Referência fixa inclusive em dias nublados.
WORLDCOVER = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
    "ESA_WorldCover_10m_2021_v200_S09W036_Map.tif"
)
CRS = "EPSG:31985"  # SIRGAS 2000 / UTM 25S, unidades em metros
GDAL = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "3"}


def ler_grade(url, grade):
    with rasterio.open(url) as fonte, WarpedVRT(fonte, **grade, nodata=0) as vrt:
        return vrt.read(1)


def territorios_esig(arquivo):
    bairros = json.loads(arquivo.read_text())["features"]
    geometrias = [f["geometry"] for f in bairros]
    limites = np.array([shape(g).bounds for g in geometrias])
    bbox = [*limites[:, :2].min(axis=0), *limites[:, 2:].max(axis=0)]
    projetadas = [transform_geom("EPSG:4326", CRS, g) for g in geometrias]
    limites = np.array([shape(g).bounds for g in projetadas])
    oeste, sul = np.floor(limites[:, :2].min(axis=0) / 30).astype(int)
    leste, norte = np.ceil(limites[:, 2:].max(axis=0) / 30).astype(int)
    grade = dict(crs=CRS, transform=Affine(30, 0, oeste * 30, 0, -30, norte * 30),
                 width=int(leste - oeste), height=int(norte - sul))
    superficie = ler_grade(WORLDCOVER, grade)
    terra = (superficie != 0) & (superficie != 80)

    def mascara(poligonos):
        return terra & geometry_mask(poligonos, superficie.shape, grade["transform"], invert=True)

    cidade = mascara(projetadas)
    indices = {}
    for bairro, geometria in zip(bairros, projetadas):
        nome = bairro["properties"]["EBAIRRNOME"]
        if nome in indices:
            raise ValueError(f"Bairro duplicado no ESIG: {nome}")
        indices[nome] = np.flatnonzero(mascara([geometria]))
    return bbox, grade, cidade, indices


def preparar_territorio(arquivo):
    bbox, grade, cidade, indices = territorios_esig(arquivo)
    bairro = np.zeros_like(cidade)
    bairro.flat[indices["BOA VIAGEM"]] = True
    if not bairro.any():
        raise ValueError("Boa Viagem sem área terrestre na grade")
    return bbox, grade, cidade, bairro


def temperatura(cena, grade, token):
    ativos = cena["assets"]
    qa = ler_grade(f'{ativos["qa_pixel"]["href"]}?{token}', grade)
    bruto = ler_grade(f'{ativos["lwir11"]["href"]}?{token}', grade)
    banda = ativos["lwir11"]["raster:bands"][0]
    return converter_celsius(bruto, qa, banda["scale"], banda["offset"])


def converter_celsius(bruto, qa, escala, deslocamento):
    # QA_PIXEL bits 0–5: fill, nuvem dilatada, cirrus, nuvem, sombra e neve.
    # Bit 7: água identificada na passagem.
    valido = (qa != 0) & ((qa & 0b10111111) == 0) & (bruto != 0)
    celsius = bruto.astype(float) * escala + deslocamento - 273.15
    return np.where(valido, celsius, np.nan)


def resumo(mosaico, territorio):
    valores = mosaico[territorio]
    if not valores.size:
        return 0.0, None
    validos = valores[np.isfinite(valores)]
    return validos.size / valores.size, validos.mean() if validos.size else None


def montar_mosaico(cenas, grade, forma, token):
    mosaico = np.full(forma, np.nan)
    with rasterio.Env(**GDAL):
        for cena in sorted(cenas, key=lambda c: c["id"]):
            # O ST_B10 desta cena no Planetary Computer contém HTML em vez
            # de GeoTIFF. Preservar a passagem no inventário, sem leitura.
            if cena["id"] == "LC08_L2SP_214065_20220705_02_T1":
                continue
            camada = temperatura(cena, grade, token)
            np.copyto(mosaico, camada, where=np.isnan(mosaico))
    return mosaico


def linha_passagem(data, estacao, cenas, resumo_bairro, resumo_recife):
    cb, tb = resumo_bairro
    cr, tr = resumo_recife
    aceita = min(cb, cr) >= 0.5
    return dict(data=data, estacao=estacao, cenas=";".join(sorted(c["id"] for c in cenas)),
                cobertura_bairro=cb, cobertura_recife=cr, aceita_50=int(aceita),
                bairro_c=tb, recife_c=tr, anomalia_c=tb - tr if aceita else None)


def processar(item, grade, cidade, bairro, token):
    (estacao, data), cenas = item
    mosaico = montar_mosaico(cenas, grade, cidade.shape, token)
    linha = linha_passagem(data, estacao, cenas, resumo(mosaico, bairro), resumo(mosaico, cidade))
    print(data, f"bairro {linha['cobertura_bairro']:.0%}, Recife {linha['cobertura_recife']:.0%}", flush=True)
    return linha, mosaico


def previa(path, mosaico, cidade, bairro, data):
    imagem = np.full((*cidade.shape, 3), 255, dtype=np.uint8)
    imagem[cidade] = (200, 200, 200)
    visivel = np.isfinite(mosaico)
    imagem[cidade & visivel] = (65, 125, 150)
    imagem[bairro] = (230, 180, 145)
    imagem[bairro & visivel] = (170, 75, 20)
    mapa = Image.fromarray(imagem)
    ImageDraw.Draw(mapa).text((8, 8), f"Recife | Boa Viagem | {data}", fill="black")
    mapa.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("geojson", type=Path)
    parser.add_argument("saida", type=Path)
    args = parser.parse_args()
    with rasterio.Env(**GDAL):
        bbox, grade, cidade, bairro = preparar_territorio(args.geojson)
    grupos = passagens(bbox)
    if not grupos:
        raise RuntimeError("Nenhuma cena encontrada")
    linhas = []
    melhor = -1
    token = token_landsat()
    with ThreadPoolExecutor(max_workers=4) as pool:
        resultados = pool.map(lambda item: processar(item, grade, cidade, bairro, token),
                              sorted(grupos.items()))
        for linha, mosaico in resultados:
            linhas.append(linha)
            cobertura = min(linha["cobertura_bairro"], linha["cobertura_recife"])
            if cobertura > melhor:
                melhor = cobertura
                exemplo = mosaico
                data = linha["data"]
    args.saida.mkdir(parents=True, exist_ok=True)
    with (args.saida / "pul20_passagens.csv").open("w", newline="") as saida:
        writer = csv.DictWriter(saida, fieldnames=linhas[0], lineterminator="\n")
        writer.writeheader()
        for linha in sorted(linhas, key=lambda l: l["data"]):
            writer.writerow(linha)
    previa(args.saida / "pul20_cobertura.png", exemplo, cidade, bairro, data)


if __name__ == "__main__":
    main()
