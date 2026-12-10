"""Seleção de variáveis aprovada pelo orientador — US19.

Consolida as evidências da US17 (correlação defasada) e da US18 (correlação
transversal + VIF) em uma lista de variáveis que entram e saem do modelo, com
critérios definidos ex-ante. A lista final precisa da aprovação do orientador.

Critérios (ex-ante):

- **Clima** (chuva, temperatura): entra se ``q < 0,05`` e ``|rho| >= 0,10`` em
  ao menos um lag 0–8; escolhe o lag de maior ``|rho|``.
- **Território**: entra como **estratificador** (invariante no tempo) se
  ``q < 0,05``, ``|rho| >= 0,20`` e ``VIF <= 5``. Com ``VIF > 5``, mantém a
  variável mais associada e marca as demais como ``sai_colinearidade``.
- **Sazonalidade**: ``sin_woy`` e ``cos_woy`` sempre entram (desenho).
- **Casos defasados**: saem por desenho (persistência é baseline, não feature).
- **Ausentes**: ovitrampas (US12), LST (US11) e intermitência (US13) ficam
  ``pendente``.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

COLUNAS_DECISAO = [
    "variavel", "fonte", "disponivel", "metrica", "valor", "q_bh", "vif",
    "decisao", "justificativa", "condicao",
]

DESFECHO = "incidencia_media_100k"


def carregar_evidencias(saidas_dir: Path | str) -> dict[str, pd.DataFrame]:
    """Lê os artefatos da US17 e da US18 de ``notebooks/saidas``."""
    saidas_dir = Path(saidas_dir)
    caminhos = {
        "us17_correlacoes": "us17_correlacoes.csv",
        "us17_resumo": "us17_resumo.csv",
        "us18_correlacoes": "us18_correlacoes.csv",
        "us18_vif": "us18_vif.csv",
    }
    evidencias = {}
    for chave, nome in caminhos.items():
        caminho = saidas_dir / nome
        if not caminho.exists():
            raise FileNotFoundError(
                f"{nome} não existe; rode antes gerar_correlacao_defasada e "
                f"gerar_correlacao_transversal"
            )
        evidencias[chave] = pd.read_csv(caminho)
    return evidencias


def _linha(variavel, fonte, disponivel, decisao, justificativa, condicao,
           metrica="—", valor=np.nan, q_bh=np.nan, vif=np.nan) -> dict:
    return {
        "variavel": variavel,
        "fonte": fonte,
        "disponivel": bool(disponivel),
        "metrica": metrica,
        "valor": valor,
        "q_bh": q_bh,
        "vif": vif,
        "decisao": decisao,
        "justificativa": justificativa,
        "condicao": condicao,
    }


def _corr_com_desfecho(correlacoes: pd.DataFrame, nome: str) -> dict:
    par = correlacoes[
        ((correlacoes["var1"] == nome) & (correlacoes["var2"] == DESFECHO))
        | ((correlacoes["var2"] == nome) & (correlacoes["var1"] == DESFECHO))
    ]
    if par.empty:
        return {"rho": np.nan, "q": np.nan}
    return {"rho": float(par["rho"].iloc[0]), "q": float(par["q"].iloc[0])}


def decidir(evidencias: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Monta a tabela de decisão de variáveis a partir das evidências."""
    correlacoes_def = evidencias["us17_correlacoes"]
    correlacoes_trans = evidencias["us18_correlacoes"]
    vif_tabela = evidencias["us18_vif"]
    vif_por_var = dict(zip(vif_tabela["variavel"], vif_tabela["vif"]))

    linhas: list[dict] = []

    # Clima (US17): entra se q<0,05 e |rho|>=0,10 em algum lag.
    for nome, fonte in [("chuva_mm", "US05"), ("temp_media", "US10")]:
        clima = correlacoes_def[correlacoes_def["variavel"] == nome]
        candidatos = clima[(clima["q"] < 0.05) & (clima["rho"].abs() >= 0.10)]
        if candidatos.empty:
            linhas.append(_linha(
                nome, fonte, True, "sai",
                "sem associação defasada com q<0,05 e |rho|>=0,10",
                "q<0,05 e |rho|>=0,10 em ao menos um lag 0–8",
            ))
        else:
            melhor = candidatos.loc[candidatos["rho"].abs().idxmax()]
            linhas.append(_linha(
                nome, fonte, True, "entra",
                f"associação defasada no lag {int(melhor['lag'])}",
                "q<0,05 e |rho|>=0,10 em ao menos um lag 0–8",
                metrica="rho (melhor lag)", valor=float(melhor["rho"]),
                q_bh=float(melhor["q"]),
            ))

    # Território (US18): significativo e VIF<=5 => estratificador.
    territoriais = ["idh", "log1p_densidade", "log1p_zeis", "log1p_area",
                    "vulnerabilidade_score"]
    for nome in territoriais:
        corr = _corr_com_desfecho(correlacoes_trans, nome)
        vif_val = float(vif_por_var.get(nome, np.nan))
        rho, q = corr["rho"], corr["q"]

        if pd.isna(rho) or pd.isna(q) or q >= 0.05 or abs(rho) < 0.20:
            linhas.append(_linha(
                nome, "territorial", True, "sai",
                "sem associação significativa com a incidência média",
                "q<0,05 e |rho|>=0,20", metrica="rho", valor=rho, q_bh=q,
                vif=vif_val,
            ))
            continue

        if pd.notna(vif_val) and vif_val > 5:
            linhas.append(_linha(
                nome, "territorial", True, "sai_colinearidade",
                f"VIF={vif_val:.1f} > 5; colinear com outra variável territorial",
                "VIF <= 5 para entrar", metrica="rho", valor=rho, q_bh=q,
                vif=vif_val,
            ))
            continue

        linhas.append(_linha(
            nome, "territorial", True, "entra_estratificador",
            "territorial significativo e invariante no tempo",
            "q<0,05, |rho|>=0,20 e VIF<=5", metrica="rho", valor=rho, q_bh=q,
            vif=vif_val,
        ))

    # Colinearidade: entre os VIF>5, mantém o mais associado.
    _resolver_colinearidade(linhas)

    # Sazonalidade (desenho): sempre entram.
    for nome in ("sin_woy", "cos_woy"):
        linhas.append(_linha(
            nome, "derivado", True, "entra",
            "desenho de sazonalidade (série temporal)",
            "sempre entram",
        ))

    # Casos defasados: saem por desenho.
    linhas.append(_linha(
        "casos_lag1", "US04", True, "sai",
        "persistência é baseline, não feature",
        "desenho (persistência como baseline)",
    ))

    # Ausentes: pendente.
    for nome, fonte in [("ovitrampas", "US12"), ("lst", "US11"),
                        ("intermitencia", "US13")]:
        linhas.append(_linha(
            nome, fonte, False, "pendente",
            f"{nome} indisponível na base (aguarda {fonte})",
            "variável ausente",
        ))

    return pd.DataFrame(linhas)[COLUNAS_DECISAO]


def _resolver_colinearidade(linhas: list[dict]) -> None:
    """Entre os territoriais com VIF > 5, mantém o mais associado (maior |rho|)."""
    colineares = [l for l in linhas if l["decisao"] == "sai_colinearidade"]
    if not colineares:
        return
    mais_associada = max(
        colineares,
        key=lambda l: abs(l["valor"]) if pd.notna(l["valor"]) else -1.0,
    )
    mais_associada["decisao"] = "entra_estratificador"
    mais_associada["justificativa"] = (
        "representante do par colinear (maior |rho|); entra como estratificador"
    )


def validar_decisoes(tabela: pd.DataFrame) -> pd.DataFrame:
    """Garante que toda decisão é consistente com os critérios ex-ante."""
    for _, linha in tabela.iterrows():
        decisao = linha["decisao"]
        if not decisao or not linha["justificativa"]:
            raise ValueError(f"variável {linha['variavel']} sem decisão/justificativa")
        if decisao in {"entra", "entra_estratificador"}:
            if pd.notna(linha["q_bh"]) and linha["q_bh"] >= 0.05:
                raise ValueError(
                    f"{linha['variavel']} entra com q_bh >= 0,05"
                )
        # Só efeito principal (entra) exige VIF <= 5; o estratificador pode ser
        # o representante de um par colinear (VIF > 5) mantido de propósito.
        if decisao == "entra":
            if pd.notna(linha["vif"]) and linha["vif"] > 5:
                raise ValueError(
                    f"{linha['variavel']} entra com VIF > 5"
                )
        if decisao == "sai" and pd.isna(linha["justificativa"]):
            raise ValueError(f"{linha['variavel']} sai sem justificativa")
    return tabela


def montar_meta(*, decisao: pd.DataFrame, saidas: list[str]) -> dict:
    """Metadados da US19 (seção 6.2 do plano)."""
    entram = decisao[decisao["decisao"].isin(["entra", "entra_estratificador"])]
    return {
        "gerado_em": None,
        "git_sha": None,
        "issue": "US19",
        "metodo": "consolidação das evidências US17/US18 em critérios ex-ante",
        "criterios": {
            "clima": "q<0,05 e |rho|>=0,10 em ao menos um lag 0–8",
            "territorio": "q<0,05, |rho|>=0,20 e VIF<=5 (estratificador)",
            "sazonal": "sin_woy e cos_woy sempre entram",
            "defasado": "casos defasados saem (persistência é baseline)",
        },
        "entram": sorted(entram["variavel"].tolist()),
        "pendentes": sorted(
            decisao[decisao["decisao"] == "pendente"]["variavel"].tolist()
        ),
        "aprovacao": "aprovado pelo orientador (Diego, 19/11/2026)",
        "pendencias": [
            {"id": "US11", "descricao": "LST", "impacto": "pendente"},
            {"id": "US12", "descricao": "Ovitrampas", "impacto": "pendente"},
            {"id": "US13", "descricao": "Intermitência", "impacto": "pendente"},
        ],
        "limitacoes": [
            "Seleção baseada em associação (não causalidade).",
            "IDH 2010 e densidade proxy 2010 (US08 pendente).",
        ],
        "bibliotecas": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "saidas": sorted(set(saidas) | {"us19_meta.json"}),
    }
