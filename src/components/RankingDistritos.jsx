import { useEffect, useState } from "react";
import { usePulso } from "../context/PulsoContext";
import { fetchRiscoDistritos } from "../services/api";
import { ROMANOS } from "../config";
import BadgeClassificacao from "./BadgeClassificacao";

const ORDEM_NIVEL = { critico: 4, alto: 3, moderado: 2, baixo: 1 };
const ROTULO_NIVEL = { critico: "Crítico", alto: "Alto", moderado: "Moderado", baixo: "Baixo" };

function semanaIdDe(cod) {
  return `${Math.floor(cod / 100)}-W${String(cod % 100).padStart(2, "0")}`;
}

// Ranking dos 8 Distritos Sanitários: mais grave primeiro, depois mais casos previstos.
export default function RankingDistritos({ selecionado, onSelecionar }) {
  const { contextoPrevisao } = usePulso();
  const { referenciaCod, horizonte } = contextoPrevisao;
  const [distritos, setDistritos] = useState([]);
  const [modeloStatus, setModeloStatus] = useState(null);
  const [erro, setErro] = useState(null);

  useEffect(() => {
    if (!referenciaCod) return;
    let cancelled = false;
    fetchRiscoDistritos({ semanaId: semanaIdDe(referenciaCod), horizonte })
      .then((data) => {
        if (cancelled) return;
        const ordenados = [...(data.distritos || [])].sort(
          (a, b) =>
            (ORDEM_NIVEL[b.nivel_risco] || 0) - (ORDEM_NIVEL[a.nivel_risco] || 0) ||
            b.casos_previstos - a.casos_previstos
        );
        setDistritos(ordenados);
        setModeloStatus(data.modelo_status);
        setErro(null);
      })
      .catch((err) => {
        if (cancelled) return;
        console.error("[RankingDistritos] Erro ao carregar risco dos distritos:", err);
        setErro("Não foi possível carregar o risco dos distritos.");
      });
    return () => { cancelled = true; };
  }, [referenciaCod, horizonte]);

  if (erro) return <p className="tela__mensagem">{erro}</p>;
  if (distritos.length === 0) return null;

  return (
    <div>
      <h2 className="tela__titulo ranking-ds__titulo">Ranking dos distritos sanitários</h2>
      <div className="card" style={{ padding: 0, overflow: "auto" }}>
        <table className="fila-tabela">
          <thead>
            <tr>
              <th>Posição</th>
              <th>Distrito</th>
              <th>Casos previstos</th>
              <th>Nível</th>
              <th>Bairros-chave</th>
            </tr>
          </thead>
          <tbody>
            {distritos.map((d, i) => {
              const ativo = selecionado === d.ds;
              return (
                <tr
                  key={d.ds}
                  className={ativo ? "ranking-ds__linha--selecionada" : undefined}
                  onClick={() => onSelecionar(ativo ? null : d.ds)}
                  style={{ cursor: "pointer" }}
                  title={ativo ? "Clique para mostrar todos os bairros" : "Clique para ver os bairros deste distrito"}
                >
                  <td className="fila-tabela__posicao">{i + 1}</td>
                  <td className="fila-tabela__nome">DS {ROMANOS[d.ds]}</td>
                  <td className="fila-tabela__score">≈ {Math.round(d.casos_previstos)}</td>
                  <td>
                    <BadgeClassificacao
                      classificacao={{ chave: d.nivel_risco, rotulo: ROTULO_NIVEL[d.nivel_risco] || d.nivel_risco }}
                    />
                  </td>
                  <td>{(d.bairros_chave || []).map((b) => b.bairro_nome).join(", ")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {modeloStatus === "mock_agregado" && (
        <p className="ranking-ds__aviso">
          Nível provisório: calculado pela média dos bairros de cada distrito.
        </p>
      )}
    </div>
  );
}
