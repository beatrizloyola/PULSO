"""Ajusta o GLM binomial negativa (NB2) com offset de população — US24.

Uso:
    cd backend
    source .venv/bin/activate
    python scripts/gerar_glm.py
    python scripts/gerar_glm.py --temporadas 2025 --sem-mlflow --saida /tmp/glm

Método (SP-2 + SP-3):

- **alvo:** casos notificados (US04, não descartados) por bairro × semana;
- **especificação:** ``chuva_lag2``, ``chuva_roll4``, ``temp_media``,
  ``sin_woy`` e ``cos_woy`` (as mesmas do SP-2);
- **offset:** ``log(população)``, com a população do Censo 2022 (US08);
- **comparação:** Poisson × binomial negativa NB2 no painel modelável;
- **validação:** rolling-origin por temporada (ano civil), treino só em
  temporadas anteriores, com baselines de persistência e sazonal-ingênuo;
- **registro:** um run no experimento ``pulso-glm-contagem`` do MLflow, sem
  promover o modelo para serving (US26).

Contemporaneidade: as chuvas e a temperatura descrevem a semana do alvo. Este é
um modelo **explicativo/nowcast**, não um previsor multi-semana. A purga garante
que nenhuma semana de treino alcança a temporada de teste.

Saídas (em ``backend/notebooks/saidas`` por padrão):
    us24_comparacao_modelos.csv
    us24_coeficientes.csv
    us24_validacao_temporal.csv
    us24_previsoes.csv
    us24_ajuste.png
    us24_irr.png
    us24_meta.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import warnings
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "notebooks"))

import _comum  # noqa: E402
import analise_bairro  # noqa: E402
import glm_contagem  # noqa: E402

SAIDA_PADRAO = _comum.SAIDAS_DIR
EXPERIMENTO_PADRAO = "pulso-glm-contagem"
MODELO_POISSON = "poisson"
MODELO_NB2 = glm_contagem.MODELO_GLM
MAXITER_NB2 = 300

COLUNAS_COMPARACAO = [
    "modelo", "familia", "log_verossimilhanca", "AIC", "BIC", "alpha",
    "dispersao_pearson", "n_obs", "n_bairros", "n_semanas", "convergiu",
]
COLUNAS_COEFICIENTES = [
    "modelo", "termo", "coef", "erro_padrao", "IC95_inf", "IC95_sup",
    "IRR", "IRR_inf", "IRR_sup", "p_valor",
]
COLUNAS_PREVISOES = [
    "temporada", "key", "semana", "casos", "pred_glm_nb2", "pred_poisson",
    "pred_persistencia", "pred_sazonal_ingenuo",
]


def _versao(pacote: str) -> str | None:
    try:
        return version(pacote)
    except PackageNotFoundError:
        return None


def _git_sha() -> str | None:
    try:
        resultado = subprocess.run(
            ["git", "rev-parse", "--short=7", "HEAD"],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return resultado.stdout.strip() or None


def _matriz(df: pd.DataFrame) -> pd.DataFrame:
    import statsmodels.api as sm

    faltando = [c for c in glm_contagem.FEATURES if c not in df.columns]
    if faltando:
        raise ValueError(f"painel sem features do modelo: {faltando}")
    return sm.add_constant(df[glm_contagem.FEATURES].astype(float), has_constant="add")


def _exigir_colunas(df: pd.DataFrame, colunas: list[str], contexto: str) -> None:
    faltando = [c for c in colunas if c not in df.columns]
    if faltando:
        raise ValueError(f"{contexto} sem colunas: {faltando}")


def ajustar_modelo(df: pd.DataFrame, familia: str):
    """Ajusta Poisson ou NB2 com offset ``log_populacao`` no dataframe."""
    import statsmodels.api as sm

    _exigir_colunas(
        df, ["casos", glm_contagem.OFFSET, *glm_contagem.FEATURES], "treino"
    )
    X = _matriz(df)
    y = df["casos"].astype(float)
    offset = df[glm_contagem.OFFSET].astype(float)

    if familia == MODELO_POISSON:
        return sm.GLM(y, X, family=sm.families.Poisson(), offset=offset).fit()
    if familia == MODELO_NB2:
        return _ajustar_nb2(y, X, offset)
    raise ValueError(f"família desconhecida: {familia!r}")


def _ajustar_nb2(y: np.ndarray, X, offset: np.ndarray):
    """NB2 robusta: tenta bfgs, depois Poisson-start + bfgs, depois lbfgs.

    Com a população do Censo 2022, o bfgs padrão produz log-verossimilhança
    NaN em alguns folds (ex.: temporada 2018). Reiniciar do Poisson e, em
    último caso, lbfgs, estabiliza o ajuste sem mudar o modelo.
    """
    import statsmodels.api as sm

    def _fit(**kwargs):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            with np.errstate(all="ignore"):
                return sm.NegativeBinomial(y, X, offset=offset).fit(
                    disp=0, maxiter=MAXITER_NB2, **kwargs
                )

    resultado = _fit()
    if np.isfinite(resultado.llf):
        return resultado

    poisson = sm.GLM(y, X, family=sm.families.Poisson(), offset=offset).fit()
    start = np.concatenate([np.asarray(poisson.params), [1.0]])
    resultado = _fit(start_params=start)
    if np.isfinite(resultado.llf):
        return resultado

    resultado = _fit(method="lbfgs")
    if not np.isfinite(resultado.llf):
        raise RuntimeError("NB2 não convergiu no ajuste completo")
    return resultado


def prever(resultado, teste: pd.DataFrame, familia: str) -> np.ndarray:
    """Previsões do modelo ajustado para as linhas de teste."""
    _exigir_colunas(teste, [glm_contagem.OFFSET, *glm_contagem.FEATURES], "teste")
    X = _matriz(teste)
    offset = teste[glm_contagem.OFFSET].astype(float)
    previsto = np.asarray(resultado.predict(X, offset=offset), dtype=float)
    if previsto.shape != (len(teste),):
        raise ValueError(
            f"previsão de {familia!r} tem {previsto.shape[0]} valores para "
            f"{len(teste)} linhas de teste"
        )
    return previsto


def _ajustar_prever(familia: str):
    def _funcao(treino: pd.DataFrame, teste: pd.DataFrame) -> np.ndarray:
        return prever(ajustar_modelo(treino, familia), teste, familia)

    return _funcao


def _tabela_comparacao(df: pd.DataFrame, modelos: dict) -> pd.DataFrame:
    linhas = []
    for nome, familia in [(MODELO_POISSON, MODELO_POISSON), (MODELO_NB2, MODELO_NB2)]:
        resultado = modelos[nome]
        if familia == MODELO_POISSON:
            dispersao = float(resultado.pearson_chi2 / resultado.df_resid)
            alpha = np.nan
            bic = float(resultado.bic_llf)
            convergiu = True
        else:
            dispersao = np.nan
            alpha = float(resultado.params["alpha"])
            bic = float(resultado.bic)
            convergiu = bool(resultado.mle_retvals.get("converged", True))
        linhas.append({
            "modelo": nome,
            "familia": familia,
            "log_verossimilhanca": float(resultado.llf),
            "AIC": float(resultado.aic),
            "BIC": bic,
            "alpha": alpha,
            "dispersao_pearson": dispersao,
            "n_obs": int(resultado.nobs),
            "n_bairros": int(df["key"].nunique()),
            "n_semanas": int(df["semana"].nunique()),
            "convergiu": convergiu,
        })
    return pd.DataFrame(linhas)[COLUNAS_COMPARACAO]


def _tabela_coeficientes(modelos: dict) -> pd.DataFrame:
    termos_validos = {"const", *glm_contagem.FEATURES}
    linhas = []
    for nome in [MODELO_POISSON, MODELO_NB2]:
        resultado = modelos[nome]
        intervalo = resultado.conf_int()
        termos = [c for c in resultado.params.index if c in termos_validos]
        for termo in termos:
            coef = float(resultado.params[termo])
            ic_inf = float(intervalo.loc[termo, 0])
            ic_sup = float(intervalo.loc[termo, 1])
            linhas.append({
                "modelo": nome,
                "termo": termo,
                "coef": coef,
                "erro_padrao": float(resultado.bse[termo]),
                "IC95_inf": ic_inf,
                "IC95_sup": ic_sup,
                "IRR": float(np.exp(coef)),
                "IRR_inf": float(np.exp(ic_inf)),
                "IRR_sup": float(np.exp(ic_sup)),
                "p_valor": float(resultado.pvalues[termo]),
            })
    return pd.DataFrame(linhas)[COLUNAS_COEFICIENTES]


def _validacao_combinada(
    validacao_nb: pd.DataFrame, validacao_poisson: pd.DataFrame
) -> pd.DataFrame:
    """Junta NB2 + Poisson e mantém uma cópia dos baselines."""
    baselines = validacao_nb[
        validacao_nb["modelo"].isin(glm_contagem.BASELINES)
    ]
    combinada = pd.concat(
        [
            validacao_nb[validacao_nb["modelo"] == MODELO_NB2],
            validacao_poisson[validacao_poisson["modelo"] == MODELO_POISSON],
            baselines,
        ],
        ignore_index=True,
    )
    ordem_modelos = {
        MODELO_NB2: 0,
        MODELO_POISSON: 1,
        glm_contagem.BASELINE_PERSISTENCIA: 2,
        glm_contagem.BASELINE_SAZONAL: 3,
    }
    combinada["_ordem"] = combinada["modelo"].map(ordem_modelos)
    return (
        combinada.sort_values(["temporada", "_ordem"])
        .drop(columns="_ordem")
        .reset_index(drop=True)
    )


def _previsoes_combinadas(
    previsoes_nb: pd.DataFrame, previsoes_poisson: pd.DataFrame
) -> pd.DataFrame:
    chave = ["temporada", "key", "semana", "casos"]
    combinada = previsoes_nb.merge(
        previsoes_poisson[["temporada", "key", "semana", "pred_poisson"]],
        on=["temporada", "key", "semana"],
        how="inner",
        validate="one_to_one",
    )
    if len(combinada) != len(previsoes_nb) or len(combinada) != len(previsoes_poisson):
        raise ValueError("previsões de Poisson e NB2 não cobrem o mesmo teste")
    colunas_numericas = [c for c in COLUNAS_PREVISOES if c.startswith("pred_")]
    combinada[colunas_numericas] = combinada[colunas_numericas].round(4)
    return combinada[COLUNAS_PREVISOES].sort_values(chave).reset_index(drop=True)


def _plot_ajuste(validacao: pd.DataFrame, previsoes: pd.DataFrame, caminho: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ultima = int(previsoes["temporada"].max())
    teste = previsoes[previsoes["temporada"] == ultima]
    obs = teste.groupby("semana")["casos"].sum()
    nb2 = teste.groupby("semana")["pred_glm_nb2"].sum()
    persistencia = teste.groupby("semana")["pred_persistencia"].sum()

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), height_ratios=[2, 1])
    ax1.plot(obs.index.astype(str), obs.values, marker="o", color="black",
             linewidth=2, label="Observado")
    ax1.plot(nb2.index.astype(str), nb2.values, marker="^", alpha=0.85,
             label="NB2 + offset")
    ax1.plot(persistencia.index.astype(str), persistencia.values, marker="s",
             alpha=0.7, linestyle="--", label="Persistência")
    ax1.set_title(f"US24 · Casos semanais observados vs previstos — {ultima}")
    ax1.set_xlabel("Semana epidemiológica")
    ax1.set_ylabel("Casos")
    passo = max(1, len(obs) // 13)
    ax1.set_xticks(range(0, len(obs), passo))
    ax1.set_xticklabels(obs.index.astype(str)[::passo], rotation=90)
    ax1.legend()
    ax1.grid(alpha=0.25)

    temporadas = sorted(validacao["temporada"].unique())

    def _skills(modelo: str) -> list[float]:
        return [
            float(
                validacao[
                    (validacao["temporada"] == t) & (validacao["modelo"] == modelo)
                ]["skill_vs_persistencia"].iloc[0]
            )
            for t in temporadas
        ]

    posicoes = np.arange(len(temporadas))
    nb_skill = _skills(MODELO_NB2)
    po_skill = _skills(MODELO_POISSON)
    ax2.bar(posicoes - 0.2, nb_skill, width=0.4, label="NB2")
    ax2.bar(posicoes + 0.2, po_skill, width=0.4, label="Poisson")
    ax2.axhline(1, color="black", linestyle="--", linewidth=1)
    ax2.set_xticks(posicoes, [str(t) for t in temporadas])
    ax2.set_ylabel("MAE / MAE persistência")
    ax2.set_title("Skill vs persistência por temporada (abaixo de 1 = melhor)")
    ax2.legend()
    ax2.grid(axis="y", alpha=0.25)

    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)


def _plot_irr(coeficientes: pd.DataFrame, caminho: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    nb2 = coeficientes[
        (coeficientes["modelo"] == MODELO_NB2) & (coeficientes["termo"] != "const")
    ]
    ordem = nb2["termo"].tolist()[::-1]
    linhas = nb2.set_index("termo").loc[ordem]
    posicoes = np.arange(len(linhas))

    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.errorbar(
        linhas["IRR"],
        posicoes,
        xerr=[linhas["IRR"] - linhas["IRR_inf"], linhas["IRR_sup"] - linhas["IRR"]],
        fmt="o",
        color="#2c7fb8",
        capsize=4,
    )
    ax.axvline(1, color="black", linestyle="--", linewidth=1)
    ax.set_xscale("log")
    ax.set_yticks(posicoes, ordem)
    ax.set_xlabel("IRR (razão de taxas, escala log) com IC 95%")
    ax.set_title("US24 · Efeito das covariáveis — NB2 com offset de população")
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)


def _metricas_mlflow(
    comparacao: pd.DataFrame, validacao: pd.DataFrame
) -> dict[str, float]:
    def _valor(modelo: str, coluna: str) -> float:
        return float(validacao.loc[validacao["modelo"] == modelo, coluna].mean())

    linhas = comparacao.set_index("modelo")
    metricas = {
        "n_obs": float(linhas.loc[MODELO_NB2, "n_obs"]),
        "alpha": float(linhas.loc[MODELO_NB2, "alpha"]),
        "aic_nb2": float(linhas.loc[MODELO_NB2, "AIC"]),
        "aic_poisson": float(linhas.loc[MODELO_POISSON, "AIC"]),
        "bic_nb2": float(linhas.loc[MODELO_NB2, "BIC"]),
        "bic_poisson": float(linhas.loc[MODELO_POISSON, "BIC"]),
        "dispersao_pearson_poisson": float(
            linhas.loc[MODELO_POISSON, "dispersao_pearson"]
        ),
        "mae_medio_nb2": _valor(MODELO_NB2, "mae"),
        "mae_medio_poisson": _valor(MODELO_POISSON, "mae"),
        "mae_medio_persistencia": _valor(
            glm_contagem.BASELINE_PERSISTENCIA, "mae"
        ),
        "skill_medio_nb2": _valor(MODELO_NB2, "skill_vs_persistencia"),
        "skill_medio_poisson": _valor(MODELO_POISSON, "skill_vs_persistencia"),
        "n_folds": float(validacao["temporada"].nunique()),
    }
    for temporada in sorted(validacao["temporada"].unique()):
        for modelo, rotulo in [
            (MODELO_NB2, "nb2"),
            (MODELO_POISSON, "poisson"),
            (glm_contagem.BASELINE_PERSISTENCIA, "persistencia"),
        ]:
            linha = validacao[
                (validacao["temporada"] == temporada) & (validacao["modelo"] == modelo)
            ].iloc[0]
            metricas[f"fold_{temporada}_mae_{rotulo}"] = float(linha["mae"])
        for modelo, rotulo in [(MODELO_NB2, "nb2"), (MODELO_POISSON, "poisson")]:
            linha = validacao[
                (validacao["temporada"] == temporada) & (validacao["modelo"] == modelo)
            ].iloc[0]
            metricas[f"fold_{temporada}_skill_{rotulo}"] = float(
                linha["skill_vs_persistencia"]
            )
    return metricas


def _log_mlflow(
    *,
    tracking_uri: str,
    experimento: str,
    comparacao: pd.DataFrame,
    validacao: pd.DataFrame,
    folds: pd.DataFrame,
    n_obs: int,
    artefatos: list[Path],
) -> dict:
    import mlflow

    from app import config

    mlflow.set_tracking_uri(tracking_uri)
    existente = mlflow.get_experiment_by_name(experimento)
    if existente is None:
        localizacao = None
        if tracking_uri.startswith("sqlite:"):
            localizacao = config.MLFLOW_ARTIFACT_ROOT.as_uri()
        experimento_id = mlflow.create_experiment(experimento, artifact_location=localizacao)
    else:
        experimento_id = existente.experiment_id
    mlflow.set_experiment(experiment_id=experimento_id)

    carimbo = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    nome_run = f"nb2-offset-{n_obs}obs-{carimbo}"
    with mlflow.start_run(run_name=nome_run) as run:
        mlflow.log_params({
            "alvo": "casos (US04, não descartados)",
            "features": ", ".join(glm_contagem.FEATURES),
            "offset": "log(população Censo 2022)",
            "familia": "NB2 (alpha estimado por MV)",
            "esquema_validacao": "rolling-origin por temporada",
            "purga": "treino só em semanas anteriores à temporada de teste",
            "baselines": ", ".join(glm_contagem.BASELINES),
            "fonte_casos": "US04 SINAN 2016-2025",
            "fonte_populacao": analise_bairro.FONTE_POPULACAO,
            "n_obs": n_obs,
            "n_folds": int(folds["temporada"].nunique()),
        })
        mlflow.log_metrics(_metricas_mlflow(comparacao, validacao))
        mlflow.set_tags({
            "historia": "US24",
            "versao": "v1",
            "uso": "explicativo/nowcast",
            "promovido_para_serving": "false",
        })
        for artefato in artefatos:
            mlflow.log_artifact(str(artefato))

        return {
            "experimento": experimento,
            "experimento_id": experimento_id,
            "run_id": run.info.run_id,
            "run_name": nome_run,
        }


def _montar_meta(
    *,
    comparacao: pd.DataFrame,
    validacao: pd.DataFrame,
    folds: pd.DataFrame,
    df: pd.DataFrame,
    mlflow_info: dict | None,
    saidas: list[str],
) -> dict:
    linhas = comparacao.set_index("modelo")
    nb2 = validacao[validacao["modelo"] == MODELO_NB2]
    persistencia = validacao[
        validacao["modelo"] == glm_contagem.BASELINE_PERSISTENCIA
    ]
    return {
        "historia": "US24 — GLM binomial negativa com offset de população",
        "versao": "v1",
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": _git_sha(),
        "especificacao": {
            "alvo": "casos notificados não descartados (US04)",
            "features": list(glm_contagem.FEATURES),
            "offset": glm_contagem.OFFSET,
            "familia": "NB2; comparada com Poisson",
            "contemporaneidade": (
                "chuva e temperatura descrevem a semana do alvo; modelo "
                "explicativo/nowcast, não previsão multi-semana"
            ),
        },
        "dados": {
            "fonte_casos": "US04 SINAN 2016-2025",
            "fonte_populacao": analise_bairro.FONTE_POPULACAO,
            "regra_populacao": analise_bairro.REGRA_POPULACAO,
            "ano_populacao": analise_bairro.ANO_POPULACAO,
            "n_obs": int(len(df)),
            "n_bairros": int(df["key"].nunique()),
            "n_semanas": int(df["semana"].nunique()),
            "casos_total": int(df["casos"].sum()),
            "temporadas": sorted(int(t) for t in df["temporada"].unique()),
        },
        "validacao": {
            "esquema": "rolling-origin por temporada (ano civil)",
            "purga": "treino só em semanas estritamente anteriores ao teste",
            "minimo_semanas_treino": glm_contagem.MINIMO_SEMANAS_TREINO,
            "baselines": list(glm_contagem.BASELINES),
            "folds": json.loads(folds.to_json(orient="records")),
        },
        "resultados": {
            "alpha": float(linhas.loc[MODELO_NB2, "alpha"]),
            "aic_nb2": float(linhas.loc[MODELO_NB2, "AIC"]),
            "aic_poisson": float(linhas.loc[MODELO_POISSON, "AIC"]),
            "dispersao_pearson_poisson": float(
                linhas.loc[MODELO_POISSON, "dispersao_pearson"]
            ),
            "mae_medio_nb2": float(nb2["mae"].mean()),
            "mae_medio_persistencia": float(persistencia["mae"].mean()),
            "skill_medio_nb2": float(nb2["skill_vs_persistencia"].mean()),
        },
        "mlflow": mlflow_info,
        "pendencias": [
            {
                "dependencia": "US19",
                "impacto": "seleção de variáveis pode revisar a especificação do SP-2",
            },
            {
                "dependencia": "US22/US23",
                "impacto": "canal endêmico e limiares ainda não entram na avaliação",
            },
            {
                "dependencia": "US26",
                "impacto": "horizontes h>0 e promoção para serving não são escopo",
            },
        ],
        "limitacoes": [
            "Chuva/temperatura contemporâneas ao alvo: não é previsão multi-semana.",
            "População fixa do Censo 2022: não acompanha a variação entre 2016 e 2025.",
            "Casos US04 excluem notificações descartadas e não corrigem subnotificação.",
            "MAE em contagem bruta é dominada pelos bairros de maior volume.",
            "NB2 não modela inflação de zeros; o excesso de zeros fica em alpha.",
            "Ajuste e p-valores são descritivos, não causais (dados ecológicos).",
        ],
        "versoes": {
            pacote: _versao(pacote)
            for pacote in ["pandas", "numpy", "scipy", "statsmodels", "matplotlib", "mlflow"]
        },
        "saidas": sorted(set(saidas) | {"us24_meta.json"}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ajusta o GLM binomial negativa com offset (US24)."
    )
    parser.add_argument(
        "--temporadas",
        type=int,
        nargs="+",
        default=None,
        help="Temporadas de teste no rolling-origin (default: todas após a primeira).",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=SAIDA_PADRAO,
        help=f"Diretório de saída (default: {SAIDA_PADRAO}).",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI do MLflow (default: sqlite do projeto em backend/mlflow.db).",
    )
    parser.add_argument(
        "--experimento",
        default=EXPERIMENTO_PADRAO,
        help=f"Experimento do MLflow (default: {EXPERIMENTO_PADRAO}).",
    )
    parser.add_argument(
        "--sem-mlflow",
        action="store_true",
        help="Não registra o run no MLflow (usado no teste de fumaça).",
    )
    args = parser.parse_args(argv)

    painel = glm_contagem.carregar_painel_semanal()
    df = glm_contagem.filtrar_completos(painel)
    folds = glm_contagem.folds_por_temporada(df, anos_teste=args.temporadas)

    modelos = {
        MODELO_POISSON: ajustar_modelo(df, MODELO_POISSON),
        MODELO_NB2: ajustar_modelo(df, MODELO_NB2),
    }
    comparacao = _tabela_comparacao(df, modelos)
    coeficientes = _tabela_coeficientes(modelos)

    validacao_nb, previsoes_nb = glm_contagem.avaliar_rolling_origin(
        painel,
        _ajustar_prever(MODELO_NB2),
        df=df,
        folds=folds,
        nome_modelo=MODELO_NB2,
    )
    validacao_poisson, previsoes_poisson = glm_contagem.avaliar_rolling_origin(
        painel,
        _ajustar_prever(MODELO_POISSON),
        df=df,
        folds=folds,
        nome_modelo=MODELO_POISSON,
    )
    validacao = _validacao_combinada(validacao_nb, validacao_poisson)
    previsoes = _previsoes_combinadas(previsoes_nb, previsoes_poisson)

    saida_dir = Path(args.saida)
    saida_dir.mkdir(parents=True, exist_ok=True)
    caminhos: list[Path] = []

    caminho = saida_dir / "us24_comparacao_modelos.csv"
    comparacao.round(4).to_csv(caminho, index=False)
    caminhos.append(caminho)
    caminho = saida_dir / "us24_coeficientes.csv"
    coeficientes.round(6).to_csv(caminho, index=False)
    caminhos.append(caminho)
    caminho = saida_dir / "us24_validacao_temporal.csv"
    validacao.round(4).to_csv(caminho, index=False)
    caminhos.append(caminho)
    caminho = saida_dir / "us24_previsoes.csv"
    previsoes.to_csv(caminho, index=False)
    caminhos.append(caminho)

    caminho = saida_dir / "us24_ajuste.png"
    _plot_ajuste(validacao, previsoes, caminho)
    caminhos.append(caminho)
    caminho = saida_dir / "us24_irr.png"
    _plot_irr(coeficientes, caminho)
    caminhos.append(caminho)

    mlflow_info = None
    if not args.sem_mlflow:
        from app import config

        mlflow_info = _log_mlflow(
            tracking_uri=args.tracking_uri or config.MLFLOW_TRACKING_URI,
            experimento=args.experimento,
            comparacao=comparacao,
            validacao=validacao,
            folds=folds,
            n_obs=len(df),
            artefatos=caminhos,
        )

    meta = _montar_meta(
        comparacao=comparacao,
        validacao=validacao,
        folds=folds,
        df=df,
        mlflow_info=mlflow_info,
        saidas=[caminho.name for caminho in caminhos],
    )
    caminho_meta = saida_dir / "us24_meta.json"
    caminho_meta.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    caminhos.append(caminho_meta)

    if mlflow_info is not None:
        import mlflow

        mlflow.MlflowClient().log_artifact(
            mlflow_info["run_id"], str(caminho_meta)
        )

    linhas = comparacao.set_index("modelo")
    print(
        f"[gerar_glm] n={len(df)} bairros={df['key'].nunique()} "
        f"semanas={df['semana'].nunique()} folds={folds['temporada'].nunique()}"
    )
    print(
        f"  alpha={linhas.loc[MODELO_NB2, 'alpha']:.3f} "
        f"AIC NB2={linhas.loc[MODELO_NB2, 'AIC']:.1f} "
        f"AIC Poisson={linhas.loc[MODELO_POISSON, 'AIC']:.1f} "
        f"dispersão Poisson={linhas.loc[MODELO_POISSON, 'dispersao_pearson']:.2f}"
    )
    nb2 = validacao[validacao["modelo"] == MODELO_NB2]
    persistencia = validacao[
        validacao["modelo"] == glm_contagem.BASELINE_PERSISTENCIA
    ]
    print(
        f"  MAE médio NB2={nb2['mae'].mean():.3f} "
        f"persistência={persistencia['mae'].mean():.3f} "
        f"skill={nb2['skill_vs_persistencia'].mean():.3f}"
    )
    if mlflow_info is not None:
        print(
            f"  MLflow {mlflow_info['experimento']}: run {mlflow_info['run_id']}"
        )
    print(f"[gerar_glm] saídas em {saida_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
