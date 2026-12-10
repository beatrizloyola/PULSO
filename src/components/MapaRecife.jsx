import { useEffect, useState } from "react";
import { MapContainer, TileLayer, GeoJSON } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { usePulso } from "../context/PulsoContext";
import BadgeClassificacao from "./BadgeClassificacao";
import distritos from "../mocks/distritos.json";
const ROMANOS = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII"];

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

function getColor(score) {
  if (score >= 85) return "#ef4444"; // Crítico - vermelho
  if (score >= 70) return "#f97316"; // Alto - laranja
  if (score >= 50) return "#eab308"; // Moderado - amarelo
  return "#22c55e"; // Baixo - verde
}

const COR_NIVEL = {
  critico: "#ef4444",
  alto: "#f97316",
  moderado: "#eab308",
  baixo: "#22c55e",
};

const IMPACTO = {
  negativo: { label: "Agrava o risco", cor: "var(--critico)" },
  neutro: { label: "Neutro", cor: "var(--moderado)" },
  positivo: { label: "Favorável", cor: "var(--baixo)" },
};

function styleFeature(feature) {
  const score = feature?.properties?.score ?? 0;
  return {
    fillColor: getColor(score),
    weight: 2,
    opacity: 1,
    color: "#fff",
    dashArray: "3",
    fillOpacity: 0.7,
  };
}

function PainelDistrito({ distrito, cobertura, onFechar }) {
  return (
    <>
      <div className="painel-distrito__titulo">
        <span>Distrito Sanitário {ROMANOS[distrito.ds]}</span>
        <button className="painel-distrito__fechar" onClick={onFechar} aria-label="Fechar">✕</button>
      </div>
      <BadgeClassificacao classificacao={distrito.nivel_risco} />
      <div style={{ marginTop: 6, color: "var(--text-secondary)" }}>
        {distrito.casos_previstos} casos previstos
      </div>

      <div className="painel-distrito__secao-titulo">Fatores principais</div>
      {(distrito.fatores || []).map((f) => (
        <div className="painel-distrito__fator" key={f.fator}>
          <span>{f.descricao}</span>
          <span style={{ color: IMPACTO[f.impacto]?.cor, fontWeight: 600, whiteSpace: "nowrap" }}>
            {IMPACTO[f.impacto]?.label || f.impacto}
          </span>
        </div>
      ))}

      <div className="painel-distrito__secao-titulo">Confiabilidade dos dados</div>
      {cobertura?.desatualizados ? (
        (cobertura.avisos || []).map((aviso) => (
          <div className="painel-distrito__aviso" key={aviso}>⚠ {aviso}</div>
        ))
      ) : (
        <div className="painel-distrito__aviso painel-distrito__aviso--ok">✓ Dados consolidados</div>
      )}
      {cobertura?.fontes_ausentes?.length > 0 && (
        <div className="painel-distrito__fontes-ausentes">
          Fontes ainda não integradas: {cobertura.fontes_ausentes.join(", ")}
        </div>
      )}
    </>
  );
}

export default function MapaRecife({ onBairroClick }) {
  const { contextoPrevisao, dadosStatus } = usePulso();
  const { referenciaCod, alvoCod } = contextoPrevisao;
  const coletadoEm = dadosStatus?.coletado_em;
  const [geojson, setGeojson] = useState(null);
  const [loading, setLoading] = useState(true);
  const [detalhesPorDs, setDetalhesPorDs] = useState({});
  const [coberturaDados, setCoberturaDados] = useState(null);
  const [riscoErro, setRiscoErro] = useState(null);
  const [camada, setCamada] = useState("bairros");
  const [dsSelecionado, setDsSelecionado] = useState(null);

  useEffect(() => {
    if (!referenciaCod || !alvoCod) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const qs = new URLSearchParams({
      semana_id: `${Math.floor(referenciaCod / 100)}-W${String(referenciaCod % 100).padStart(2, "0")}`,
      horizonte: String(contextoPrevisao.horizonte),
    });
    fetch(`${API_BASE}/mapa?${qs}`)
      .then((r) => {
        if (!r.ok) throw new Error(`Falha no mapa: ${r.status}`);
        return r.json();
      })
      .then((data) => {
        if (cancelled) return;
        setGeojson(data);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        console.error("[MapaRecife] Erro ao carregar GeoJSON:", err);
        setGeojson(null);
        setLoading(false);
      });
    return () => { cancelled = true; };
  }, [referenciaCod, alvoCod, contextoPrevisao.horizonte, coletadoEm]);

    useEffect(() => {
    if (!referenciaCod) return;
    let cancelled = false;
    const semanaId = `${Math.floor(referenciaCod / 100)}-W${String(referenciaCod % 100).padStart(2, "0")}`;
    fetch(`${API_BASE}/risco/distritos?semana_id=${semanaId}&horizonte=${contextoPrevisao.horizonte}`)
      .then((r) => {
        if (!r.ok) throw new Error(`Falha ao carregar risco dos distritos: ${r.status}`);
        return r.json();
      })
      .then((data) => {
        if (cancelled) return;
        const detalhes = {};
        for (const d of data.distritos) {
          detalhes[d.ds] = d;
        }
        setDetalhesPorDs(detalhes);
        setCoberturaDados(data.cobertura_dados || null);
        setRiscoErro(null);
      })
      .catch((err) => {
        if (cancelled) return;
        console.error("[MapaRecife] Erro ao carregar risco dos distritos:", err);
        // Não mantém dados da semana/horizonte anterior: errado silenciosamente
        // mostrar confiabilidade/fatores desatualizados como se fossem atuais.
        setDetalhesPorDs({});
        setCoberturaDados(null);
        setRiscoErro("Não foi possível carregar o risco por distrito para esta seleção.");
      });
    return () => { cancelled = true; };
  }, [referenciaCod, contextoPrevisao.horizonte]);

  if (loading) {
    return <div className="mapa-loading">Carregando mapa...</div>;
  }

  if (!geojson || !geojson.features) {
    return <div className="mapa-loading">Mapa indisponível</div>;
  }

  return (
    <div className="mapa-container">
      <div className="mapa-alternar">
        <button
          className={camada === "bairros" ? "btn btn--primary" : "btn btn--secondary"}
          onClick={() => setCamada("bairros")}
        >
          Bairros
        </button>
        <button
          className={camada === "distritos" ? "btn btn--primary" : "btn btn--secondary"}
          onClick={() => setCamada("distritos")}
        >
          Distritos
        </button>
      </div>
      <MapContainer
        center={[-8.05, -34.9]}
        zoom={12}
        scrollWheelZoom={false}
        style={{ height: "100%", width: "100%", borderRadius: 8 }}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {camada === "bairros" && (
        <GeoJSON
          key={`${referenciaCod}-${alvoCod}-${coletadoEm}`}
          data={geojson}
          style={styleFeature}
          onEachFeature={(feature, layer) => {
            const props = feature.properties || {};
            const nome = props.bairro || "Bairro";
            const score = props.score ?? 0;
            const classificacao = props.classificacao || "Desconhecido";
            const ds = props.ds || "";
            layer.bindTooltip(
                            `<strong>${nome}</strong><br/>DS ${ROMANOS[ds]} — Score: ${score}/100<br/>${classificacao}`,
              { direction: "top", sticky: true }
            );
            layer.on("click", () => {
              if (onBairroClick) onBairroClick(nome);
            });
          }}
        />         
        )}
        <GeoJSON
          data={distritos}
          key={`${camada}-${JSON.stringify(detalhesPorDs)}`}
          style={(feature) => ({
            color: "#1e3a5f",
            weight: 3,
            fillColor: COR_NIVEL[detalhesPorDs[feature.properties.cdistscodi]?.nivel_risco?.chave] || "#9ca3af",
            fillOpacity: camada === "distritos" ? 0.7 : 0,
          })}
          interactive={camada === "distritos"}
          onEachFeature={(feature, layer) => {
            if (camada === "distritos") {
              const numero = feature.properties.cdistscodi;
              layer.bindTooltip(`DS ${ROMANOS[numero]}`, {
                permanent: true,
                direction: "center",
              });
              layer.on("click", () => setDsSelecionado(numero));
            }
          }}
        />

        {camada === "distritos" && dsSelecionado && (
          <GeoJSON
            key={`selecionado-${dsSelecionado}`}
            data={geojson}
            filter={(feature) => feature.properties.CDISTSANTPSAD === dsSelecionado}
            style={styleFeature}
            onEachFeature={(feature, layer) => {
              layer.bindTooltip(
                `<strong>${feature.properties.bairro}</strong><br/>Score: ${feature.properties.score}/100`,
                { sticky: true }
              );
            }}
          />
        )}
      </MapContainer>
      {camada === "distritos" && dsSelecionado && (
        <div className="mapa-painel-distrito">
          {detalhesPorDs[dsSelecionado] ? (
            <PainelDistrito
              distrito={detalhesPorDs[dsSelecionado]}
              cobertura={coberturaDados}
              onFechar={() => setDsSelecionado(null)}
            />
          ) : (
            <div className="painel-distrito__titulo">
              <span>{riscoErro || "Carregando risco do distrito…"}</span>
              <button className="painel-distrito__fechar" onClick={() => setDsSelecionado(null)} aria-label="Fechar">✕</button>
            </div>
          )}
        </div>
      )}
      <div className="mapa-legenda">
        <div className="legenda-titulo">
          {camada === "bairros" ? "Prioridade dos Bairros" : "Risco dos Distritos"}
        </div>
        <div className="legenda-item">
          <span className="legenda-cor" style={{ background: "#ef4444" }} />
          <span>Crítico (≥85)</span>
        </div>
        <div className="legenda-item">
          <span className="legenda-cor" style={{ background: "#f97316" }} />
          <span>Alto (70-84)</span>
        </div>
        <div className="legenda-item">
          <span className="legenda-cor" style={{ background: "#eab308" }} />
          <span>Moderado (50-69)</span>
        </div>
        <div className="legenda-item">
          <span className="legenda-cor" style={{ background: "#22c55e" }} />
          <span>Baixo (&lt;50)</span>
        </div>
      </div>
    </div>
  );
}
