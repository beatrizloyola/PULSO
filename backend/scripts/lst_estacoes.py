"""Compara temperatura de superfície por bairro nas janelas de 2016–2025."""

import argparse
import csv
from collections import defaultdict
from math import ceil
from pathlib import Path
from statistics import fmean

import numpy as np
import rasterio
from PIL import Image, ImageDraw

from piloto_lst import GDAL, territorios_esig


ANOS = range(2016, 2026)
ESTACOES = ("chuvosa", "seca")
CAMPOS = ("bairro_c", "recife_c", "anomalia_c")


def resumir_ano(arquivo, ano, bairros):
    grupos = defaultdict(dict)
    datas = defaultdict(set)
    with arquivo.open(encoding="utf-8") as entrada:
        for linha in csv.DictReader(entrada):
            nome, data, estacao = linha["bairro"], linha["data"], linha["estacao"]
            grupo = grupos[nome, estacao]
            if (nome not in bairros or estacao not in ESTACOES or
                    not data.startswith(f"{ano}-") or data in grupo):
                raise ValueError(f"Registro inesperado em {arquivo}: {nome}, {data}, {estacao}")
            grupo[data] = linha
            datas[estacao].add(data)

    resumos = []
    for nome in sorted(bairros):
        for estacao in ESTACOES:
            grupo = grupos[nome, estacao]
            if not grupo or grupo.keys() != datas[estacao]:
                raise ValueError(f"Tabela incompleta em {arquivo}: {nome}, {estacao}")
            aceitas = [r for _, r in sorted(grupo.items()) if r["aceita_50"] == "1"]
            meses = {r["data"][5:7] for r in aceitas}
            linha = dict(bairro=nome, ano=ano, estacao=estacao, passagens=len(grupo),
                         datas_validas=len(aceitas), meses_validos=len(meses),
                         datas_aceitas=";".join(r["data"] for r in aceitas))
            for campo in CAMPOS:
                linha[campo] = fmean(float(r[campo]) for r in aceitas) if aceitas else None
            resumos.append(linha)
    return resumos


def comparar(anuais):
    grupos = defaultdict(dict)
    for linha in anuais:
        grupos[linha["bairro"]][linha["ano"], linha["estacao"]] = linha
    saida = []
    for nome, grupo in sorted(grupos.items()):
        anos = [ano for ano in ANOS if all(grupo[ano, e]["meses_validos"] >= 2 for e in ESTACOES)]
        for estacao in ESTACOES:
            amostra = [grupo[ano, estacao] for ano in anos]
            linha = dict(bairro=nome, estacao=estacao, anos_comuns=len(anos),
                         anos=";".join(map(str, anos)),
                         datas_validas=sum(r["datas_validas"] for r in amostra))
            for campo in CAMPOS:
                linha[campo] = fmean(r[campo] for r in amostra) if len(anos) >= 3 else None
            saida.append(linha)
    return saida


def gravar_csv(arquivo, linhas):
    with arquivo.open("w", newline="", encoding="utf-8") as saida:
        writer = csv.DictWriter(saida, fieldnames=linhas[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(linhas)


def cor(valor, limite):
    if valor is None:
        return (165, 165, 165)
    extremo = (178, 24, 43) if valor >= 0 else (33, 102, 172)
    fracao = min(1, abs(valor) / limite)
    return tuple(round(247 + fracao * (canal - 247)) for canal in extremo)


def desenhar(arquivo, estacao, resumo, cidade, bairros, limite):
    pixels = np.full((*cidade.shape, 3), 255, dtype=np.uint8)
    cores = pixels.reshape(-1, 3)
    for linha in resumo:
        if linha["estacao"] == estacao:
            cores[bairros[linha["bairro"]]] = cor(linha["anomalia_c"], limite)
    mapa = Image.new("RGB", (pixels.shape[1], pixels.shape[0] + 105), "white")
    mapa.paste(Image.fromarray(pixels), (0, 46))
    texto = ImageDraw.Draw(mapa)
    texto.text((10, 4), f"Recife | Janela {estacao} | 2016–2025", fill="black", font_size=19)
    texto.text((10, 28), "Temperatura da superfície do bairro menos a do Recife (°C)", fill="black")
    y = mapa.height - 54
    for x in range(201):
        texto.line((12 + x, y, 12 + x, y + 12), fill=cor((x - 100) * limite / 100, limite))
    for x, rotulo in [(12, f"-{limite} °C"), (105, "0"), (190, f"+{limite} °C")]:
        texto.text((x, y + 15), rotulo, fill="black")
    texto.rectangle((240, y, 253, y + 12), fill=cor(None, limite))
    texto.text((260, y), "Dados insuficientes", fill="black")
    mapa.save(arquivo)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("geojson", type=Path)
    parser.add_argument("pasta_anuais", type=Path)
    parser.add_argument("saida", type=Path)
    args = parser.parse_args()
    with rasterio.Env(**GDAL):
        _, _, cidade, bairros = territorios_esig(args.geojson)
    anuais = []
    for ano in ANOS:
        anuais.extend(resumir_ano(args.pasta_anuais / f"pul20_bairros_{ano}.csv", ano, bairros))
    resumo = comparar(anuais)
    valores = [abs(r["anomalia_c"]) for r in resumo if r["anomalia_c"] is not None]
    limite = max(1, ceil(max(valores, default=0)))
    args.saida.mkdir(parents=True, exist_ok=True)
    gravar_csv(args.saida / "pul20_estacoes_anuais.csv", anuais)
    gravar_csv(args.saida / "pul20_estacoes_2016_2025.csv", resumo)
    for estacao in ESTACOES:
        desenhar(args.saida / f"pul20_mapa_{estacao}.png", estacao, resumo, cidade, bairros, limite)


if __name__ == "__main__":
    main()
