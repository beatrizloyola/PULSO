import json
import unicodedata
from datetime import date
from typing import List

import numpy as np
import pandas as pd
from epiweeks import Week

from app import config
from app.services import apac_client, data_sync, socioterritorial

HORIZONTES = [1, 2, 3, 4]

# US25: idh (US19, estratificador territorial aprovado) substitui hist (lista
# manual de bairros do hackathon, sem ganho medido). casos/casos_lag1-3/
# roll4_mean/trend ficam como variáveis de PREVISÃO (não de explicação — a
# US19 os tirou como critério para o GLM explicativo da US24, não para o
# forecaster; ver docs/spikes/US25-xgboost-novas-variaveis.md).
FEATURES: List[str] = [
    "casos", "casos_lag1", "casos_lag2", "casos_lag3", "roll4_mean", "trend",
    "chuva_mm", "chuva_lag2", "chuva_lag4", "chuva_roll4",
    "temp_media", "temp_max", "temp_roll4",
    "sin_woy", "cos_woy",
    "vuln", "idh", "vizinhos_ds",
]

# Chuva/temperatura históricas (US05/US10 2016-2025) para anos sem cache vivo
# da APAC (que só cobre o período corrente, ver DATA_START_YEAR). Chuva: média
# dos DS com semana completa, pelo menos a metade (corr. 0,99 com a APAC nos
# anos em comum — ver docs/spikes/US25-xgboost-novas-variaveis.md).
CHUVA_DS_HISTORICO_FILE = config.DATA_DIR / "chuva_ds_se_2016_2025.csv"
TEMPERATURA_HISTORICO_FILE = config.DATA_DIR / "temperatura_se_2016_2025.csv"
SINAN_HISTORICO_FILE = config.DATA_DIR / "sinan_bairro_se_2016_2025.csv"
MIN_DS_COM_CHUVA_COMPLETA = 4


def _norm(s) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s).strip().upper())
                   if unicodedata.category(c) != "Mn")


def semana_seq(anos: List[int]) -> List[int]:
    seq, w = [], Week(min(anos), 1, system="cdc")
    while w.year <= max(anos):
        seq.append(w.year * 100 + w.week)
        w += 1
    return seq


def _aggregate_sinan(year: int) -> pd.DataFrame:
    """Lê o cache do SINAN e agrega casos por bairro (normalizado) e semana."""
    path = config.CACHE_DIR / f"dengue_{year}.csv"
    df = pd.read_csv(path, sep=";", encoding="utf-8", low_memory=False)
    return data_sync.normalize_sinan(df)[0]


def _casos_ano_historico(year: int, bairros_norm: set) -> pd.DataFrame:
    """Casos de um ano a partir do histórico US04 versionado (2016-2025), para
    anos sem cache vivo (`dengue_{year}.csv`). Mesma normalização e junção
    (inner, descarta variante sem bairro canônico) de `analise_bairro`."""
    hist = pd.read_csv(SINAN_HISTORICO_FILE)
    hist = hist[hist["ano"] == year].copy()
    hist["bairro_norm"] = hist["bairro"].map(_norm)
    hist = hist[hist["bairro_norm"].isin(bairros_norm)]
    return hist.groupby(["bairro_norm", "semana"], as_index=False)["casos"].sum()


def _clima_ano_historico(year: int) -> pd.DataFrame:
    """Chuva (média dos DS com semana completa) + temperatura municipal de um
    ano, a partir dos CSVs históricos (US05/US10), para anos sem cache vivo da
    APAC (`apac_clima_semana_{year}.csv`)."""
    chuva = pd.read_csv(CHUVA_DS_HISTORICO_FILE)
    chuva = chuva[(chuva["semana"] // 100 == year) & chuva["completa"]]
    cobertura = chuva.groupby("semana")["ds"].nunique()
    semanas_validas = cobertura[cobertura >= MIN_DS_COM_CHUVA_COMPLETA].index
    chuva_semana = (
        chuva[chuva["semana"].isin(semanas_validas)]
        .groupby("semana", as_index=False)["chuva_mm"].mean()
    )
    temp = pd.read_csv(TEMPERATURA_HISTORICO_FILE)
    temp = temp[temp["semana"] // 100 == year]
    return chuva_semana.merge(
        temp[["semana", "temp_media", "temp_max"]], on="semana", how="inner"
    )[["semana", "chuva_mm", "temp_media", "temp_max"]]


def build_panel(anos: List[int] = None) -> pd.DataFrame:
    lookup = json.load(open(config.BAIRROS_LOOKUP_FILE, encoding="utf-8"))
    bairros = pd.DataFrame([{
        "bairro_id": b["id"], "bairro": b["nome"], "bairro_norm": _norm(b["nome"]),
        "ds": b["ds"], "rpa": b["rpa"], "vuln": b["vulnerabilidade_score"],
        # "hist" não é mais feature do modelo (US25), mas o componente de
        # explicabilidade "historico" do /prioridade (forecast_serving.py,
        # app/main.py) ainda lê essa coluna do painel — mantém o contrato.
        "hist": b["historico_score"],
        "idh": (socioterritorial.por_bairro(b["nome"]) or {}).get("idh"),
    } for b in lookup])
    if bairros["idh"].isna().any():
        faltando = bairros.loc[bairros["idh"].isna(), "bairro"].tolist()
        raise ValueError(f"Bairros sem IDH (US09): {faltando}")

    snapshot = data_sync.load_snapshot()
    if snapshot is not None:
        casos, clima, meta = snapshot
        anos = anos or meta["anos_casos"]
        weeks_with_cases = meta["semanas_casos"]
    else:
        meta = {}
        anos = anos or config.FORECAST_ANOS
        bairros_norm = set(bairros["bairro_norm"])
        frames, periods, climas = [], [], []
        for year in anos:
            cache_sinan = config.CACHE_DIR / f"dengue_{year}.csv"
            if cache_sinan.exists():
                raw = pd.read_csv(cache_sinan, sep=";", low_memory=False)
                grouped, _, last = data_sync.normalize_sinan(raw)
                periods.append((date(year, 1, 1), min(last, date(year, 12, 31))))
            else:
                # Histórico US04 2016-2025 já consolidado: trata o ano como
                # inteiramente coberto (não é dado "ainda chegando").
                grouped = _casos_ano_historico(year, bairros_norm)
                periods.append((date(year, 1, 1), date(year, 12, 31)))
            frames.append(grouped)

            cache_clima = config.CACHE_DIR / f"apac_clima_semana_{year}.csv"
            climas.append(
                apac_client.get_clima_semana(year) if cache_clima.exists()
                else _clima_ano_historico(year)
            )
        casos = pd.concat(frames).groupby(["bairro_norm", "semana"], as_index=False)["casos"].sum()
        weeks_with_cases = data_sync.complete_case_weeks(periods)
        clima = pd.concat(climas, ignore_index=True)
    if clima["semana"].duplicated().any():
        raise ValueError("Clima: semanas duplicadas no histórico")

    weeks = semana_seq(anos)
    grid = bairros.assign(_k=1).merge(
        pd.DataFrame({"semana": weeks, "_k": 1}), on="_k").drop(columns="_k")
    panel = grid.merge(casos, on=["bairro_norm", "semana"], how="left")
    # Ausência de casos vira zero somente dentro da cobertura publicada.
    covered = panel["semana"].isin(weeks_with_cases)
    panel.loc[covered, "casos"] = panel.loc[covered, "casos"].fillna(0)
    panel.loc[~covered, "casos"] = np.nan
    panel = panel.merge(clima, on="semana", how="left")
    panel = panel.sort_values(["bairro", "semana"]).reset_index(drop=True)
    panel.attrs["snapshot_meta"] = meta
    return panel


def _add_lag_roll_climate_features(df: pd.DataFrame, group_col: str) -> pd.DataFrame:
    """Lags/rolling de casos e clima, agrupados por `group_col`. Usado tanto no
    painel bairro x SE quanto no DS x SE (lag/rolling de uma soma por DS não é
    igual à média dos lags por bairro, por isso cada nível recalcula aqui)."""
    g = df.groupby(group_col, group_keys=False)

    df["casos_lag1"] = g["casos"].shift(1)
    df["casos_lag2"] = g["casos"].shift(2)
    df["casos_lag3"] = g["casos"].shift(3)
    df["roll4_mean"] = g["casos"].transform(lambda s: s.shift(1).rolling(4).mean())
    df["trend"] = df["casos"] - df["casos_lag1"]

    df["chuva_lag2"] = g["chuva_mm"].shift(2)
    df["chuva_lag4"] = g["chuva_mm"].shift(4)
    df["chuva_roll4"] = g["chuva_mm"].transform(lambda s: s.shift(1).rolling(4).sum())
    df["temp_roll4"] = g["temp_media"].transform(lambda s: s.shift(1).rolling(4).mean())

    woy = df["semana"] % 100
    df["sin_woy"] = np.sin(2 * np.pi * woy / 52)
    df["cos_woy"] = np.cos(2 * np.pi * woy / 52)
    return df


def add_features(panel: pd.DataFrame) -> pd.DataFrame:
    """Adiciona as colunas em FEATURES ao painel. Todas usam dados <= semana t."""
    df = panel.sort_values(["bairro", "semana"]).reset_index(drop=True)
    df = _add_lag_roll_climate_features(df, "bairro")

    # sinal espacial: média de casos dos OUTROS bairros do mesmo DS na semana t
    ds_sum = df.groupby(["ds", "semana"])["casos"].transform("sum")
    ds_cnt = df.groupby(["ds", "semana"])["casos"].transform("count")
    df["vizinhos_ds"] = (ds_sum - df["casos"]) / (ds_cnt - 1).clip(lower=1)
    return df


def build_panel_ds(panel: pd.DataFrame) -> pd.DataFrame:
    """Agrega o painel bairro x SE (US14) para DS x SE: casos somados por DS;
    clima e índices sociais em média — são ~constantes por semana entre os
    bairros de um mesmo DS, a média só absorve algum NaN pontual de bairro."""
    ds_panel = panel.groupby(["ds", "semana"]).agg(
        casos=("casos", lambda s: s.sum(min_count=1)),
        chuva_mm=("chuva_mm", "mean"),
        temp_media=("temp_media", "mean"),
        temp_max=("temp_max", "mean"),
        vuln=("vuln", "mean"),
        hist=("hist", "mean"),
    ).reset_index()
    return ds_panel.sort_values(["ds", "semana"]).reset_index(drop=True)


def add_features_ds(ds_panel: pd.DataFrame) -> pd.DataFrame:
    """Features do painel DS x SE (mesmas de add_features(), sem vizinhos_ds:
    a comparação entre DS vizinhos não se aplica neste nível)."""
    df = ds_panel.sort_values(["ds", "semana"]).reset_index(drop=True)
    return _add_lag_roll_climate_features(df, "ds")


def add_targets(df: pd.DataFrame, horizontes: List[int] = None) -> pd.DataFrame:
    """Adiciona colunas y_h{h} = casos em t+h (por bairro). Só para treino."""
    horizontes = horizontes or HORIZONTES
    g = df.groupby("bairro", group_keys=False)
    for h in horizontes:
        df[f"y_h{h}"] = g["casos"].shift(-h)
    return df
