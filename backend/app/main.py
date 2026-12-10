import json
import os

from flask import Flask, jsonify, request
from flask_cors import CORS

from app import config
from app.services import model as model_svc
from app.services import forecast_serving, data_sync, socioterritorial, censo
from app.services.data_fetch import ensure_all_data_files
from app.shared.territorio import todos_territorios

# Garante que os dados estáticos (geojson/csv do R2) existem antes de ler.
ensure_all_data_files()

# Carregar GeoJSON dos bairros do ESIG (polígonos reais) em memória no startup
GEOJSON_BAIRROS = None
geojson_file = config.DATA_DIR / "bairros_esig.geojson"
if geojson_file.exists():
    with open(geojson_file, "r", encoding="utf-8") as f:
        GEOJSON_BAIRROS = json.load(f)
    features = GEOJSON_BAIRROS.get('features', [])
    print(f"   📍 GeoJSON bairros ESIG carregado: {len(features)} bairros com polígonos reais")
else:
    print("   ⚠️  GeoJSON bairros_esig não encontrado para mapa.")

app = Flask(__name__)
_default_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://sistemapulso.up.railway.app",
]
_extra_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
CORS(app, origins=_default_origins + _extra_origins)

# Startup
print("🚀 [PULSO Backend] Iniciando...")
if not config.BAIRROS_LOOKUP_FILE.exists():
    print("   ⚠️  bairros_lookup.json não encontrado.")
try:
    model_svc.load_forecaster()
    print(f"   🤖 Modelo carregado (MLflow run {model_svc.model_run_id()})")
except FileNotFoundError as e:
    print(f"   ❌ {e}")
print("✅ [PULSO Backend] Pronto!")
data_sync.start_background_sync()


@app.errorhandler(forecast_serving.DadosIndisponiveis)
def dados_indisponiveis(error):
    return jsonify({"error": str(error)}), 503


@app.errorhandler(ValueError)
def dados_invalidos(error):
    return jsonify({"error": str(error)}), 400

def _to_float(val):
    return float(val) if val is not None else 0.0

def _to_int(val):
    return int(val) if val is not None else 0


_FATORES_COMPONENTES = (
    ("condicoes_climaticas", "chuva_semanal", "Acúmulo de chuva nas últimas semanas"),
    ("tendencia_epidemiologica", "tendencia_epidemiologica", "Tendência recente de casos prováveis no distrito"),
    ("vulnerabilidade_territorial", "vulnerabilidade_territorial", "Vulnerabilidade socioambiental no território"),
    ("historico", "historico_sazonal", "Histórico sazonal de transmissão no distrito"),
)


def _parse_horizonte(raw_value) -> int:
    """Valida e converte o query param horizonte contra config.FORECAST_HORIZONS."""
    if raw_value in (None, ""):
        return 1
    try:
        horizonte = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Horizonte deve estar entre 1 e 4 semanas.") from exc
    if horizonte not in config.FORECAST_HORIZONS:
        raise ValueError("Horizonte deve estar entre 1 e 4 semanas.")
    return horizonte


def _formatar_semana_id(semana_cod: int) -> str:
    """Converte código YYYYWW para identificador 'YYYY-Wnn'."""
    return f"{semana_cod // 100}-W{semana_cod % 100:02d}"


def _derivar_fatores_ds(grupo) -> list[dict]:
    """Deriva os principais fatores do distrito a partir dos componentes agregados."""
    fatores = []
    if not grupo.empty:
        for col, fator, descricao in _FATORES_COMPONENTES:
            if col not in grupo.columns:
                continue
            media = float(grupo[col].mean())
            # Nos 4 componentes, valor alto = piora do risco (mais chuva, tendência
            # de alta, mais vulnerabilidade, histórico ruim) — "impacto" reflete o
            # efeito no risco do distrito, não se o valor em si é bom ou ruim.
            if media >= 50:
                impacto = "negativo"
            elif media >= 25:
                impacto = "neutro"
            else:
                impacto = "positivo"
            fatores.append((media, {
                "fator": fator,
                "descricao": descricao,
                "impacto": impacto,
            }))
    fatores.sort(key=lambda item: item[0], reverse=True)
    if fatores:
        return [item[1] for item in fatores[:3]]
    return [{
        "fator": "chuva_semanal",
        "descricao": "Acúmulo de chuva nas últimas semanas",
        "impacto": "neutro",
    }]

@app.route("/health")
def health():
    try:
        run_id = model_svc.model_run_id()
    except FileNotFoundError:
        run_id = None
    lookup_ok = config.BAIRROS_LOOKUP_FILE.exists()
    return jsonify({
        "status": "ok" if (run_id and lookup_ok) else "degraded",
        "modelo_carregado": run_id is not None,
        "modelo_run_id": run_id,
        "bairros_lookup": lookup_ok,
        "idh_disponivel": socioterritorial.disponivel(),
        "censo_2022_disponivel": censo.disponivel(),
    })

@app.route("/bairros")
def listar_bairros():
    with open(config.BAIRROS_LOOKUP_FILE, "r", encoding="utf-8") as f:
        bairros = json.load(f)
    for bairro in bairros:
        idh = socioterritorial.por_bairro(bairro.get("nome"))
        bairro["idh"] = idh["idh"] if idh else None
        bairro["idh_udhs"] = idh["udhs"] if idh else 0
        censo_bairro = censo.por_bairro(bairro.get("nome"))
        bairro["populacao"] = censo_bairro["populacao"] if censo_bairro else None
        bairro["area_km2"] = censo_bairro["area_km2"] if censo_bairro else None
        bairro["densidade_hab_km2"] = censo_bairro["densidade_hab_km2"] if censo_bairro else None
    return jsonify({
        "total": len(bairros),
        "idh_referencia": socioterritorial.referencia(),
        "censo_2022_referencia": censo.referencia(),
        "bairros": bairros,
    })

@app.route("/prioridade", methods=["POST"])
def calcular_prioridade():
    req = request.get_json(silent=True) or {}
    semana_id = req.get("semana_id")
    top_n = req.get("top_n", 8)
    capacidade = req.get("capacidade", 3)
    horizonte = int(req.get("horizonte", 1))
    if horizonte not in config.FORECAST_HORIZONS:
        raise ValueError("Horizonte deve estar entre 1 e 4 semanas.")

    df_features, meta = forecast_serving.build_prioridades(semana_id, horizon=horizonte)
    df_features["classificacao"] = df_features["score"].apply(model_svc.classificar_prioridade)

    df_sorted = df_features.sort_values("score", ascending=False).reset_index(drop=True)
    df_sorted["rank"] = df_sorted.index + 1

    top_n = min(int(top_n), len(df_sorted))
    capacidade = min(int(capacidade), len(df_sorted))
    top_df = df_sorted.head(top_n)
    cobertos = df_sorted.head(capacidade)
    restante = df_sorted.iloc[capacidade:]
    soma_total = float(df_sorted["score"].sum())
    soma_coberta = float(cobertos["score"].sum())
    percentual = round((soma_coberta / soma_total * 100), 1) if soma_total > 0 else 0.0

    def row_to_dict(r):
        idh = socioterritorial.por_bairro(r["bairro_nome"]) or {}
        return {
            "rank": _to_int(r["rank"]),
            "bairro_id": r["bairro_id"],
            "bairro_nome": r["bairro_nome"],
            "ds": r["ds"],
            "rpa": r["rpa"],
            "score": _to_float(r["score"]),
            "classificacao": r["classificacao"],
            "idh": idh.get("idh"),
            "idh_udhs": idh.get("udhs", 0),
            "componentes": {
                "tendencia_epidemiologica": _to_float(r["tendencia_epidemiologica"]),
                "condicoes_climaticas": _to_float(r["condicoes_climaticas"]),
                "focos_identificados": _to_float(r["focos_identificados"]),
                "vulnerabilidade_territorial": _to_float(r["vulnerabilidade_territorial"]),
                "historico": _to_float(r["historico"]),
            },
            "metadados": {
                "casos_previstos": _to_float(r["casos_previstos"]),
                "horizonte": _to_int(r["horizonte"]),
                "casos_semana_atual": _to_int(r["casos_semana_atual"]),
                "casos_semana_anterior": _to_int(r["casos_semana_anterior"]),
                "chuva_mm": _to_float(r["chuva_mm"]),
                "temp_media": _to_float(r["temp_media"]),
                "focos_atuais": _to_int(r["focos_atuais"]),
            },
        }

    return jsonify({
        "semana_id": _formatar_semana_id(meta["semana_cod"]),
        "semanas_disponiveis": meta["semanas_disponiveis"],
        "dados": meta["dados"],
        "fontes": {"clima": meta["fonte_clima"], "casos": meta["fonte_casos"]},
        "idh_referencia": socioterritorial.referencia(),
        "validacao": data_sync.read_json(config.FORECAST_META_FILE).get("backtest", {}).get("metrics", {}),
        "semana_cod": meta["semana_cod"],
        "semana_alvo_cod": meta["semana_alvo_cod"],
        "horizonte": meta["horizonte"],
        "total_bairros": len(df_sorted),
        "top_n": top_n,
        "capacidade": capacidade,
        "cobertura_percentual": float(percentual),
        "top_prioridades": [row_to_dict(r) for _, r in top_df.iterrows()],
        "todos": [row_to_dict(r) for _, r in df_sorted.iterrows()],
        "cobertos": [row_to_dict(r) for _, r in cobertos.iterrows()],
        "restante": [row_to_dict(r) for _, r in restante.iterrows()],
    })

@app.route("/prioridade/<bairro_id>")
def detalhe_bairro(bairro_id):
    semana_id = request.args.get("semana_id")
    horizonte = int(request.args.get("horizonte", 1))
    df_features, _ = forecast_serving.build_prioridades(semana_id, horizon=horizonte)
    row = df_features[df_features["bairro_id"] == bairro_id]
    if row.empty:
        return jsonify({"error": "Bairro não encontrado"}), 404

    r = row.iloc[0]
    score = _to_float(r["score"])
    idh = socioterritorial.por_bairro(r["bairro_nome"]) or {}
    return jsonify({
        "bairro_id": bairro_id,
        "bairro_nome": r["bairro_nome"],
        "ds": r["ds"],
        "rpa": r["rpa"],
        "score": score,
        "classificacao": model_svc.classificar_prioridade(score),
        "idh": idh.get("idh"),
        "idh_udhs": idh.get("udhs", 0),
        "idh_referencia": socioterritorial.referencia(),
        "componentes": {
            "tendencia_epidemiologica": _to_float(r["tendencia_epidemiologica"]),
            "condicoes_climaticas": _to_float(r["condicoes_climaticas"]),
            "focos_identificados": _to_float(r["focos_identificados"]),
            "vulnerabilidade_territorial": _to_float(r["vulnerabilidade_territorial"]),
            "historico": _to_float(r["historico"]),
        },
        "metadados": {
            "casos_previstos": _to_float(r["casos_previstos"]),
            "horizonte": _to_int(r["horizonte"]),
            "casos_semana_atual": _to_int(r["casos_semana_atual"]),
            "casos_semana_anterior": _to_int(r["casos_semana_anterior"]),
            "chuva_mm": _to_float(r["chuva_mm"]),
            "temp_media": _to_float(r["temp_media"]),
            "focos_atuais": _to_int(r["focos_atuais"]),
        },
    })

@app.route("/prioridade/explicacao", methods=["POST"])
def explicacao():
    req = request.get_json(silent=True) or {}
    bairro_id = req.get("bairro_id")
    if not bairro_id:
        return jsonify({"error": "bairro_id é obrigatório"}), 400
    horizonte = int(req.get("horizonte", 1))
    result = forecast_serving.explicar_bairro(bairro_id, req.get("semana_id"), horizon=horizonte)
    if result is None:
        return jsonify({"error": "Bairro não encontrado"}), 404
    return jsonify(result)

@app.route("/risco/distritos/<ds>/explicacao")
def explicacao_distrito(ds):
    """US27: top fatores do DS (SHAP agregado dos bairros), traduzidos para
    termos do glossário — mesmo cálculo de /prioridade/explicacao."""
    semana_id = request.args.get("semana_id")
    horizonte = _parse_horizonte(request.args.get("horizonte"))
    result = forecast_serving.explicar_ds(ds, semana_id, horizon=horizonte)
    if result is None:
        return jsonify({"error": "Distrito Sanitário não encontrado"}), 404
    return jsonify(result)

@app.route("/mapa")
def mapa_prioridade():
    """Retorna GeoJSON dos bairros (ZEIS como polígonos, non-ZEIS como pontos) com scores."""
    if GEOJSON_BAIRROS is None:
        return jsonify({"error": "GeoJSON não disponível"}), 503
    
    semana_id = request.args.get("semana_id")
    horizonte = int(request.args.get("horizonte", 1))
    df_features, _ = forecast_serving.build_prioridades(semana_id, horizon=horizonte)
    df_features["classificacao"] = df_features["score"].apply(model_svc.classificar_prioridade)
    
    # Criar lookup bairro -> score (case-insensitive)
    bairro_scores = {}
    for _, row in df_features.iterrows():
        bairro_scores[row["bairro_nome"].upper().strip()] = {
            "score": _to_float(row["score"]),
            "classificacao": row["classificacao"],
            "ds": row["ds"],
        }
    
    # Clonar GeoJSON e adicionar propriedades
    import copy
    geojson = copy.deepcopy(GEOJSON_BAIRROS)
    for feature in geojson.get("features", []):
        props = feature.get("properties", {})
        # ESIG GeoJSON usa EBAIRRNOME como nome do bairro
        bairro_nome = (props.get("EBAIRRNOME") or props.get("bairro", "")).upper().strip()
        if bairro_nome in bairro_scores:
            info = bairro_scores[bairro_nome]
            props["score"] = info["score"]
            props["classificacao"] = info["classificacao"]["rotulo"]
            props["classificacao_chave"] = info["classificacao"]["chave"]
            props["ds"] = info["ds"]
            props["bairro"] = bairro_nome  # Manter UPPERCASE consistente com /prioridade
        else:
            props["score"] = 0
            props["classificacao"] = "Desconhecido"
            props["classificacao_chave"] = "baixo"
            props["ds"] = "?"
            props["bairro"] = bairro_nome
    
    return jsonify(geojson)


@app.route("/risco/distritos")
def risco_distritos():
    """Retorna risco agregado para os 8 Distritos Sanitários."""
    semana_id = request.args.get("semana_id")
    horizonte = _parse_horizonte(request.args.get("horizonte"))

    df_features, meta = forecast_serving.build_prioridades(semana_id, horizon=horizonte)
    rpa_por_ds = {t.ds: t.rpa for t in todos_territorios()}
    grupos = {str(ds): grupo for ds, grupo in df_features.groupby(df_features["ds"].astype(str))}
    censo_ok = censo.disponivel()

    distritos = []
    for ds in sorted(rpa_por_ds):
        grupo = grupos.get(ds, df_features.iloc[0:0])
        casos_previstos = round(float(grupo["casos_previstos"].sum()), 1) if not grupo.empty else 0.0
        score_ds = float(grupo["score"].mean()) if not grupo.empty else 0.0
        # {chave, rotulo} completo, igual a /prioridade — não só a chave: o
        # frontend não deve reinventar a tradução chave->rótulo (já existe
        # em model_svc/BadgeClassificacao).
        nivel_risco = model_svc.classificar_prioridade(score_ds)
        censo_ds = censo.por_ds(ds)
        populacao_ds = censo_ds.get("populacao") if censo_ds else None
        incidencia_prevista = (
            round(casos_previstos / populacao_ds * 100_000, 2)
            if populacao_ds and populacao_ds > 0
            else None
        )

        top_bairros = grupo.sort_values(
            ["casos_previstos", "score", "bairro_nome"],
            ascending=[False, False, True],
        ).head(3)
        bairros_chave = [
            {
                "bairro_id": str(r["bairro_id"]),
                "bairro_nome": str(r["bairro_nome"]),
                "casos_previstos": round(_to_float(r["casos_previstos"]), 1),
            }
            for _, r in top_bairros.iterrows()
        ]

        distritos.append({
            "ds": ds,
            "rpa": rpa_por_ds[ds],
            "nivel_risco": nivel_risco,
            "incidencia_prevista": incidencia_prevista,
            "casos_previstos": casos_previstos,
            "bairros_chave": bairros_chave,
            "fatores": _derivar_fatores_ds(grupo),
        })

    return jsonify({
        "semana_id": _formatar_semana_id(meta["semana_cod"]),
        "semana_cod": meta["semana_cod"],
        "semana_alvo_cod": meta["semana_alvo_cod"],
        "horizonte": meta["horizonte"],
        "modelo_status": "mock_agregado",
        "cobertura_dados": {
            # Defasagem real do SINAN (mesma checagem usada em /prioridade), não
            # um valor fixo: US31 pede aviso de defasagem, não só a lista de fontes.
            "semanas_consolidadas": not meta["dados"]["desatualizados"],
            "desatualizados": meta["dados"]["desatualizados"],
            "avisos": meta["dados"]["avisos"],
            "coletado_em": meta["dados"]["coletado_em"],
            "fontes_disponiveis": ["SINAN", "APAC", "Open-Meteo"] + (["Censo2022"] if censo_ok else []),
            "fontes_ausentes": ([] if censo_ok else ["Censo2022"]) + ["Ovitrampas", "Compesa"],
        },
        "distritos": distritos,
    })


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=True)
