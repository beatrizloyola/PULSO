"""Base de dados compartilhada das análises de bairro (US21 e US24).

Este módulo concentra o carregamento e a montagem do painel bairro x semana
usado pelos perfis territoriais (US21) e pelo GLM binomial negativa (US24).
Ele não é usado pelo runtime da API nem pelo CI de ML.

Fontes:

- **US04**: ``sinan_bairro_se_2016_2025.csv``, casos notificados não
  descartados, 2016-2025.
- **US05**: ``chuva_ds_se_2016_2025.csv``, chuva por DS e semana.
- **US10**: ``temperatura_se_2016_2025.csv``, temperatura municipal por semana.
- **US09**: ``idh_atlas_2010.json``. A população das UDHs é usada como
  *proxy* 2010 enquanto a US08 (Censo 2022) não chega.

Sobre a população:
    ``carregar_populacao_proxy()`` divide a população de cada UDH igualmente
    entre seus bairros, a mesma regra documentada no JSON do Atlas. O
    resultado cobre os 94 bairros e soma 1.537.704. NÃO é a US08 e não deve
    ser tratado como população oficial; quando a US08 chegar, troque apenas
    esta função.
"""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

import _comum

CASOS_HISTORICO = _comum.DATA_DIR / "sinan_bairro_se_2016_2025.csv"
CHUVA_DS = _comum.DATA_DIR / "chuva_ds_se_2016_2025.csv"
TEMPERATURA = _comum.DATA_DIR / "temperatura_se_2016_2025.csv"
IDH_ATLAS = _comum.DATA_DIR / "idh_atlas_2010.json"

FONTE_CASOS = "US04 SINAN 2016-2025 (casos não descartados)"
FONTE_POPULACAO = "proxy 2010 (Atlas/UDH via US09); US08 pendente"
REGRA_POPULACAO = "população da UDH dividida igualmente entre seus bairros"
ANO_POPULACAO = 2010

COLUNAS_BAIRRO = [
    "key", "bairro_id", "bairro", "ds", "rpa",
    "vulnerabilidade_score", "zeis_ha",
]
COLUNAS_CASOS = [
    "semana", "key", "bairro_id", "bairro", "ds", "rpa", "casos", "fonte",
]
COLUNAS_PAINEL = [
    "semana", "key", "bairro_id", "bairro", "ds", "rpa",
    "casos", "chuva_mm", "chuva_completa", "temp_media", "temp_max",
    "populacao", "incidencia_100k",
    "vulnerabilidade_score", "zeis_ha",
]


def _ler_json(caminho: Path, descricao: str):
    if not caminho.exists():
        raise FileNotFoundError(f"{caminho} não existe ({descricao})")
    return json.loads(caminho.read_text(encoding="utf-8"))


def _validar_semana(valor) -> int:
    """Valida e devolve uma semana no formato ``YYYYWW`` (1-53)."""
    try:
        codigo = int(valor)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"semana inválida: {valor!r} (esperado YYYYWW)") from exc
    if codigo < 100000 or not 1 <= codigo % 100 <= 53:
        raise ValueError(f"semana inválida: {valor!r} (esperado YYYYWW com semana 1-53)")
    return codigo


def carregar_bairros() -> pd.DataFrame:
    """Cadastro canônico dos 94 bairros, com chave normalizada."""
    bruto = _ler_json(_comum.BAIRROS_LOOKUP, "bairros_lookup.json")
    if not isinstance(bruto, list) or not bruto:
        raise ValueError("bairros_lookup.json deve ser uma lista não vazia")

    df = pd.DataFrame(bruto).copy()
    faltando = [c for c in ["id", "nome", "ds", "rpa"] if c not in df.columns]
    if faltando:
        raise ValueError(f"bairros_lookup.json sem colunas obrigatórias: {faltando}")

    df = df.rename(columns={"id": "bairro_id", "nome": "bairro"})
    df["key"] = df["bairro"].map(_comum.normalizar)
    df["ds"] = df["ds"].astype(str)
    df["rpa"] = df["rpa"].astype(str)
    df["bairro_id"] = df["bairro_id"].astype(str)

    if len(df) != 94:
        raise ValueError(f"bairros_lookup.json deve ter 94 bairros; tem {len(df)}")
    if df["key"].duplicated().any():
        duplicados = sorted(df.loc[df["key"].duplicated(), "key"].unique().tolist())
        raise ValueError(f"bairros_lookup.json tem chave duplicada: {duplicados}")
    if df["key"].isna().any() or (df["key"] == "").any():
        raise ValueError("bairros_lookup.json tem bairro sem nome")
    if df["bairro_id"].duplicated().any():
        raise ValueError("bairros_lookup.json tem bairro_id duplicado")

    if "vulnerabilidade_score" not in df.columns:
        df["vulnerabilidade_score"] = np.nan
    if "zeis_ha" not in df.columns:
        df["zeis_ha"] = np.nan

    return df[COLUNAS_BAIRRO].sort_values("key").reset_index(drop=True)


def carregar_idh() -> pd.DataFrame:
    """IDH 2010 por bairro (US09), com a mesma chave do lookup."""
    idh = _ler_json(IDH_ATLAS, "idh_atlas_2010.json")
    bairros = idh.get("bairros")
    if not isinstance(bairros, dict) or not bairros:
        raise ValueError("idh_atlas_2010.json sem o mapa 'bairros'")

    df = pd.DataFrame([
        {
            "key": _comum.normalizar(nome),
            "idh": valores.get("idh"),
            "udhs": valores.get("udhs"),
            "udhs_compartilhadas": valores.get("udhs_compartilhadas"),
        }
        for nome, valores in bairros.items()
    ])
    if df["key"].duplicated().any():
        raise ValueError("idh_atlas_2010.json tem bairro duplicado após normalização")
    if df["idh"].isna().any() or ((df["idh"] < 0) | (df["idh"] > 1)).any():
        raise ValueError("idh_atlas_2010.json tem IDH ausente ou fora de [0, 1]")

    bairros_df = carregar_bairros()[["key", "bairro_id", "bairro", "ds"]]
    resultado = bairros_df.merge(df, on="key", how="outer", indicator=True)
    fora = resultado[resultado["_merge"] != "both"]
    if not fora.empty:
        nomes = sorted(fora["key"].tolist())
        raise ValueError(f"IDH e lookup não cobrem os mesmos bairros: {nomes}")

    return resultado[
        ["key", "bairro_id", "bairro", "ds", "idh", "udhs", "udhs_compartilhadas"]
    ].sort_values("key").reset_index(drop=True)


def carregar_populacao_proxy() -> pd.DataFrame:
    """População por bairro como proxy 2010 (US08 pendente).

    A regra é a mesma do Atlas: a população da UDH é dividida igualmente entre
    os bairros listados nela. O campo ``fonte`` deixa explícito que não é a
    US08; a troca pela população oficial deve acontecer só nesta função.
    """
    idh = _ler_json(IDH_ATLAS, "idh_atlas_2010.json")
    udhs = idh.get("udhs")
    if not isinstance(udhs, list) or not udhs:
        raise ValueError("idh_atlas_2010.json sem a lista 'udhs'")

    linhas = []
    for udh in udhs:
        populacao = udh.get("populacao")
        bairros = udh.get("bairros")
        if not isinstance(bairros, list) or not bairros:
            raise ValueError(f"UDH {udh.get('id')} sem bairros")
        if populacao is None or float(populacao) < 0:
            raise ValueError(f"UDH {udh.get('id')} com população inválida")
        cota = float(populacao) / len(bairros)
        for nome in bairros:
            linhas.append({
                "key": _comum.normalizar(nome),
                "populacao": cota,
                "udh_id": udh.get("id"),
            })

    pop = (
        pd.DataFrame(linhas)
        .groupby("key", as_index=False)
        .agg(populacao=("populacao", "sum"), n_udhs=("udh_id", "nunique"))
    )
    if pop["key"].duplicated().any():
        raise ValueError("população proxy tem chave de bairro duplicada")
    if (pop["populacao"] <= 0).any():
        raise ValueError("população proxy tem bairro com população <= 0")

    bairros_df = carregar_bairros()[["key", "bairro_id", "bairro"]]
    resultado = bairros_df.merge(pop, on="key", how="outer", indicator=True)
    fora = resultado[resultado["_merge"] != "both"]
    if not fora.empty:
        nomes = sorted(fora["key"].tolist())
        raise ValueError(f"população proxy e lookup não cobrem os mesmos bairros: {nomes}")

    total_esperado = (idh.get("cobertura") or {}).get("populacao_udhs")
    if total_esperado is not None:
        total = float(resultado["populacao"].sum())
        if not np.isclose(total, float(total_esperado), rtol=1e-9, atol=1e-6):
            raise ValueError(
                f"população proxy soma {total:.0f}; esperado {float(total_esperado):.0f}"
            )

    resultado["fonte"] = FONTE_POPULACAO
    resultado["regra"] = REGRA_POPULACAO
    resultado["ano_referencia"] = ANO_POPULACAO
    return resultado[
        ["key", "bairro_id", "bairro", "populacao", "n_udhs",
         "fonte", "regra", "ano_referencia"]
    ].sort_values("key").reset_index(drop=True)


def carregar_casos_semanais(caminho: Path | str | None = None) -> pd.DataFrame:
    """Casos por bairro e semana da série US04 (2016-2025).

    Retorna apenas as linhas com notificação. A grade completa, com zero onde
    não houve caso, é materializada por :func:`completar_semanas`.
    """
    caminho = Path(caminho) if caminho is not None else CASOS_HISTORICO
    if not caminho.exists():
        raise FileNotFoundError(
            f"{caminho} não existe. Rode antes:\n"
            "    cd backend && python scripts/build_sinan_historico.py"
        )

    bruto = pd.read_csv(caminho)
    faltando = [c for c in ["bairro", "semana", "casos"] if c not in bruto.columns]
    if faltando:
        raise ValueError(f"casos semanais sem colunas obrigatórias: {faltando}")

    df = bruto.copy()
    df["semana"] = df["semana"].map(_validar_semana)
    df["casos"] = pd.to_numeric(df["casos"], errors="coerce")
    if df["casos"].isna().any():
        raise ValueError("casos semanais têm valor ausente ou não numérico")
    if (df["casos"] < 0).any():
        raise ValueError("casos semanais têm valor negativo")
    if df["bairro"].isna().any():
        raise ValueError("casos semanais têm bairro ausente")

    if "ano" in df.columns:
        ano = pd.to_numeric(df["ano"], errors="coerce")
        if ano.isna().any() or (ano.astype(int) != df["semana"] // 100).any():
            raise ValueError("coluna 'ano' dos casos não confere com a semana")

    df["key"] = df["bairro"].map(_comum.normalizar)
    bairros = carregar_bairros()[["key", "bairro_id", "bairro", "ds", "rpa"]]
    mapeado = df.merge(bairros, on="key", how="inner", suffixes=("_origem", ""))
    descartado = df[~df["key"].isin(bairros["key"])]

    casos = (
        mapeado.groupby(
            ["semana", "key", "bairro_id", "bairro", "ds", "rpa"],
            as_index=False,
        )["casos"]
        .sum()
    )
    casos["casos"] = casos["casos"].astype(int)
    casos["fonte"] = FONTE_CASOS

    resultado = casos[COLUNAS_CASOS].sort_values(["semana", "key"]).reset_index(drop=True)
    resultado.attrs["registros_brutos"] = int(len(df))
    resultado.attrs["casos_brutos"] = int(df["casos"].sum())
    resultado.attrs["registros_fora_lookup"] = int(len(descartado))
    resultado.attrs["casos_fora_lookup"] = int(descartado["casos"].sum())
    resultado.attrs["bairros_fora_lookup"] = sorted(
        descartado["bairro"].unique().tolist()
    )
    resultado.attrs["fonte"] = FONTE_CASOS
    return resultado


def completar_semanas(
    casos: pd.DataFrame,
    semanas: list[int] | None = None,
    bairros: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Materializa a grade bairro x semana, com zero onde não há notificação.

    Zero é um valor observado (não houve caso naquela semana), não um dado
    faltante. Semanas ausentes por falha de cobertura não devem entrar aqui;
    o chamador passa explicitamente a lista de semanas válidas.
    """
    if casos.empty:
        raise ValueError("não há casos para completar")
    faltando = [c for c in ["semana", "key", "casos", "fonte"] if c not in casos.columns]
    if faltando:
        raise ValueError(f"casos sem colunas obrigatórias: {faltando}")
    if casos.duplicated(["semana", "key"]).any():
        raise ValueError("casos têm (semana, bairro) duplicado")

    bairros_df = carregar_bairros() if bairros is None else bairros
    obrigatorias = ["key", "bairro_id", "bairro", "ds", "rpa"]
    faltando = [c for c in obrigatorias if c not in bairros_df.columns]
    if faltando:
        raise ValueError(f"cadastro de bairros sem colunas obrigatórias: {faltando}")

    semanas_validas = semanas if semanas is not None else casos["semana"].unique()
    lista_semanas = sorted(int(s) for s in semanas_validas)
    if not lista_semanas:
        raise ValueError("lista de semanas vazia")

    fontes = casos.groupby("semana")["fonte"].nunique()
    if (fontes > 1).any():
        raise ValueError("cada semana deve vir de uma única fonte")
    fonte_por_semana = casos.groupby("semana")["fonte"].first().to_dict()

    grade = (
        bairros_df[["key", "bairro_id", "bairro", "ds", "rpa"]]
        .assign(_k=1)
        .merge(pd.DataFrame({"semana": lista_semanas, "_k": 1}), on="_k")
        .drop(columns="_k")
    )
    completos = grade.merge(
        casos[["semana", "key", "casos"]],
        on=["semana", "key"],
        how="left",
    )
    completos["casos"] = completos["casos"].fillna(0).astype(int)
    completos["fonte"] = completos["semana"].map(fonte_por_semana)
    # Semana sem nenhuma notificação na fonte ainda é uma semana coberta: o
    # caso é zero. Só é possível preencher a fonte se ela for única.
    if completos["fonte"].isna().any() and casos["fonte"].nunique() == 1:
        completos["fonte"] = completos["fonte"].fillna(casos["fonte"].iloc[0])

    if completos.duplicated(["semana", "key"]).any():
        raise ValueError("grade completada tem (semana, bairro) duplicado")
    if completos["fonte"].isna().any():
        raise ValueError("grade completada tem semana sem fonte")

    return completos[COLUNAS_CASOS].sort_values(["semana", "key"]).reset_index(drop=True)


def carregar_chuva_ds(caminho: Path | str | None = None) -> pd.DataFrame:
    """Chuva semanal por Distrito Sanitário (US05)."""
    caminho = Path(caminho) if caminho is not None else CHUVA_DS
    if not caminho.exists():
        raise FileNotFoundError(f"{caminho} não existe")

    df = pd.read_csv(caminho)
    faltando = [c for c in ["ds", "semana", "chuva_mm", "completa"] if c not in df.columns]
    if faltando:
        raise ValueError(f"chuva por DS sem colunas obrigatórias: {faltando}")

    df = df.copy()
    df["ds"] = df["ds"].astype(str)
    df["semana"] = df["semana"].map(_validar_semana)
    df["chuva_mm"] = pd.to_numeric(df["chuva_mm"], errors="coerce")
    df["completa"] = df["completa"].astype(bool)
    if df.duplicated(["ds", "semana"]).any():
        raise ValueError("chuva por DS tem (ds, semana) duplicado")
    if not set(df["ds"].unique()) <= {str(i) for i in range(1, 9)}:
        raise ValueError("chuva por DS tem DS fora de 1-8")

    colunas = [
        "ds", "semana", "chuva_mm", "completa", "falha",
        "dias_com_estimativa", "n_estacoes", "dist_media_km",
    ]
    return df[[c for c in colunas if c in df.columns]].sort_values(
        ["ds", "semana"]
    ).reset_index(drop=True)


def carregar_temperatura(caminho: Path | str | None = None) -> pd.DataFrame:
    """Temperatura semanal municipal (US10)."""
    caminho = Path(caminho) if caminho is not None else TEMPERATURA
    if not caminho.exists():
        raise FileNotFoundError(f"{caminho} não existe")

    df = pd.read_csv(caminho)
    faltando = [c for c in ["semana", "temp_media"] if c not in df.columns]
    if faltando:
        raise ValueError(f"temperatura semanal sem colunas obrigatórias: {faltando}")

    df = df.copy()
    df["semana"] = df["semana"].map(_validar_semana)
    if df["semana"].duplicated().any():
        raise ValueError("temperatura semanal tem semana duplicada")
    if df["temp_media"].isna().any():
        raise ValueError("temperatura semanal tem temp_media ausente")

    colunas = ["semana", "temp_media", "temp_max", "temp_max_abs", "dias"]
    return df[[c for c in colunas if c in df.columns]].sort_values(
        "semana"
    ).reset_index(drop=True)


def adicionar_incidencia(df: pd.DataFrame) -> pd.DataFrame:
    """Adiciona ``incidencia_100k = casos / populacao * 100.000``."""
    faltando = [c for c in ["casos", "populacao"] if c not in df.columns]
    if faltando:
        raise ValueError(f"tabela sem colunas para incidência: {faltando}")
    if (df["populacao"] <= 0).any() or df["populacao"].isna().any():
        raise ValueError("população deve ser positiva e não nula")

    resultado = df.copy()
    resultado["incidencia_100k"] = resultado["casos"] / resultado["populacao"] * 100_000
    return resultado


def montar_painel_semanal(
    anos: list[int] | None = None,
    caminho_casos: Path | str | None = None,
    caminho_chuva: Path | str | None = None,
    caminho_temperatura: Path | str | None = None,
) -> pd.DataFrame:
    """Painel bairro x semana com casos, clima, população e incidência.

    A grade usa a união das semanas presentes em casos, chuva e temperatura.
    Casos ausentes viram zero (não houve notificação); chuva incompleta fica
    como NaN, nunca como zero, para não esconder falha de cobertura.
    """
    bairros = carregar_bairros()
    casos = carregar_casos_semanais(caminho_casos)
    chuva = carregar_chuva_ds(caminho_chuva)
    temperatura = carregar_temperatura(caminho_temperatura)
    populacao = carregar_populacao_proxy()

    semanas = sorted(
        set(casos["semana"].astype(int))
        | set(chuva["semana"].astype(int))
        | set(temperatura["semana"].astype(int))
    )
    if anos:
        anos = {int(a) for a in anos}
        semanas = [s for s in semanas if s // 100 in anos]
    if not semanas:
        raise ValueError(f"não há semanas para os anos {sorted(anos) if anos else 'todos'}")

    painel = completar_semanas(casos, semanas=semanas, bairros=bairros)
    painel = painel.merge(
        chuva.rename(columns={"completa": "chuva_completa"}),
        on=["ds", "semana"],
        how="left",
        validate="many_to_one",
    )
    painel = painel.merge(
        temperatura,
        on="semana",
        how="left",
        validate="many_to_one",
    )
    painel = painel.merge(
        populacao[["key", "populacao"]],
        on="key",
        how="left",
        validate="many_to_one",
    )
    painel = adicionar_incidencia(painel)

    if painel.duplicated(["key", "semana"]).any():
        raise ValueError("painel semanal tem (bairro, semana) duplicado")
    if painel["populacao"].isna().any():
        raise ValueError("painel semanal tem bairro sem população")
    if painel["casos"].isna().any() or (painel["casos"] < 0).any():
        raise ValueError("painel semanal tem casos ausente ou negativo")

    colunas = [c for c in COLUNAS_PAINEL if c in painel.columns]
    resultado = painel[colunas].sort_values(["key", "semana"]).reset_index(drop=True)
    resultado.attrs["fonte_casos"] = FONTE_CASOS
    resultado.attrs["fonte_populacao"] = FONTE_POPULACAO
    resultado.attrs["casos_fora_lookup"] = int(casos.attrs.get("casos_fora_lookup", 0))
    resultado.attrs["semanas"] = [int(s) for s in semanas]
    resultado.attrs["n_bairros"] = int(resultado["key"].nunique())
    resultado.attrs["casos_total"] = int(resultado["casos"].sum())
    resultado.attrs["cobertura_chuva"] = float(resultado["chuva_completa"].mean())
    return resultado
