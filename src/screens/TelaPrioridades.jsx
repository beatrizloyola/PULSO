import { useState } from "react";
import { usePulso } from "../context/PulsoContext";
import BadgeClassificacao from "../components/BadgeClassificacao";
import RankingDistritos from "../components/RankingDistritos";
import PainelDistrito from "../components/PainelDistrito";
import { formatSemana, ROMANOS } from "../config";
import { LISA, perfilDoBairro, temporadaDaSemana } from "../services/perfis";

function getTendenciaTexto(tendencia) {
  if (tendencia >= 70) return { texto: "Subindo", classe: "fila-tabela__tendencia--subindo" };
  if (tendencia <= 30) return { texto: "Recuando", classe: "fila-tabela__tendencia--estavel" };
  return { texto: "Estável", classe: "fila-tabela__tendencia--estavel" };
}

export default function TelaPrioridades() {
  const { territoriosOrdenados, capacidadeEquipes, irPara, contextoPrevisao } = usePulso();

  const semanaAlvo = formatSemana(contextoPrevisao.alvoCod);
  const temporada = temporadaDaSemana(contextoPrevisao.referenciaCod);

  const [dsFiltro, setDsFiltro] = useState(null);

  const top3 = territoriosOrdenados.slice(0, 3);

  // Sem filtro: a fila mostra do 4º bairro em diante.
  // Com um distrito escolhido: mostra todos os bairros dele, mantendo a posição geral.
  const linhasFila = territoriosOrdenados
    .map((territorio, i) => ({ territorio, posicao: i + 1 }))
    .filter(({ territorio, posicao }) =>
      dsFiltro ? String(territorio.ds) === dsFiltro : posicao > 3
    );

  return (
    <div className="tela">
      <p className="tela__mensagem">
        Territórios ordenados pela <strong>previsão de casos</strong> para a {semanaAlvo},
        considerando risco e capacidade operacional.
      </p>

      {/* Header capacidade */}
      <div className="capacidade-header">
        <div className="capacidade-header__info">
          <div className="capacidade-header__label">
            Capacidade operacional de hoje
          </div>
          <div className="capacidade-header__valor">
            {capacidadeEquipes} {capacidadeEquipes === 1 ? "equipe" : "equipes"} disponíveis
          </div>
        </div>
        <button
          className="btn btn--secondary"
          onClick={() => irPara("planejamento")}
        >
          Ajustar capacidade
        </button>
      </div>

      {/* Top 3 cards */}
      <div className="top3-grid">
        {top3.map((territorio, i) => {
          const cls = territorio.classificacao?.chave || "baixo";
          const sinais = [
            `Tendência epidemiológica: ${territorio.tendenciaEpidemiologica?.toFixed(0)}/100`,
            `Condições climáticas: ${territorio.condicoesClimaticas?.toFixed(0)}/100`,
            `Focos identificados: ${territorio.focosIdentificados?.toFixed(0)}/100`,
          ];
          return (
            <div key={territorio.nome} className={`card top3-card top3-card--${cls}`}>
              <div className="top3-card__header">
                <div className="top3-card__rank">{i + 1}</div>
                <div className="top3-card__nome">{territorio.nome}</div>
                <BadgeClassificacao classificacao={territorio.classificacao} />
              </div>
              <div className="top3-card__score">
                <span className="top3-card__previsao">
                  ≈ {territorio.casosPrevistos} casos previstos
                </span>
                <span className="top3-card__previsao-sub">
                  {semanaAlvo} · índice {territorio.score}/100
                </span>
              </div>
              <div className="top3-card__sinais">
                <div className="top3-card__sinais-titulo">Principais sinais</div>
                {sinais.slice(0, 3).map((s, idx) => (
                  <div key={idx} className="top3-card__sinal">
                    {s}
                  </div>
                ))}
              </div>
              <button
                className="btn btn--primary btn--block"
                onClick={() => irPara("recomendacao", territorio.nome)}
              >
                Ver recomendação
              </button>
            </div>
          );
        })}
      </div>

      <RankingDistritos selecionado={dsFiltro} onSelecionar={setDsFiltro} />

      {dsFiltro && (
        <PainelDistrito
          ds={dsFiltro}
          bairros={linhasFila.map(({ territorio }) => territorio)}
          temporada={temporada}
        />
      )}

      {/* Tabela de acompanhamento */}
      <div>
        <h2 className="tela__titulo fila__titulo">
          {dsFiltro ? `Bairros do DS ${ROMANOS[dsFiltro]}` : "Fila de acompanhamento"}
          {dsFiltro && (
            <button className="btn btn--secondary fila__limpar" onClick={() => setDsFiltro(null)}>
              Mostrar todos
            </button>
          )}
        </h2>
        <div className="card" style={{ padding: 0, overflow: "auto" }}>
          <table className="fila-tabela">
            <thead>
              <tr>
                <th>Posição</th>
                <th>Território</th>
                <th>Casos previstos</th>
                <th>Índice</th>
                <th>Nível</th>
                <th>Tendência</th>
                {dsFiltro && <th>Hotspot ({temporada})</th>}
                {dsFiltro && <th>Perfil</th>}
              </tr>
            </thead>
            <tbody>
              {linhasFila.map(({ territorio, posicao }) => {
                const tendencia = getTendenciaTexto(territorio.tendenciaEpidemiologica);
                const perfil = dsFiltro ? perfilDoBairro(territorio.id, temporada) : null;
                return (
                  <tr
                    key={territorio.nome}
                    onClick={() => irPara("explicacao", territorio.nome)}
                    style={{ cursor: "pointer" }}
                  >
                    <td className="fila-tabela__posicao">{posicao}</td>
                    <td className="fila-tabela__nome">{territorio.nome}</td>
                    <td className="fila-tabela__score">≈ {territorio.casosPrevistos}</td>
                    <td className="fila-tabela__score">{territorio.score}</td>
                    <td>
                      <BadgeClassificacao classificacao={territorio.classificacao} />
                    </td>
                    <td className={tendencia.classe}>{tendencia.texto}</td>
                    {perfil && (
                      <td title={perfil.lisa ? LISA[perfil.lisa].dica : "Sem padrão espacial significativo"}>
                        {perfil.lisa ? <BadgeClassificacao classificacao={LISA[perfil.lisa]} /> : "—"}
                      </td>
                    )}
                    {perfil && (
                      <td title={perfil.perfilNome || undefined}>
                        {perfil.perfil ? `Perfil ${perfil.perfil}` : "—"}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <p className="tela__mensagem" style={{ color: "var(--primary-blue)", fontWeight: 600 }}>
        {Math.min(capacidadeEquipes, 3)} de {territoriosOrdenados.length} territórios priorizados para atuação imediata com a capacidade atual.
      </p>
    </div>
  );
}
