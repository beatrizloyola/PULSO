import { useEffect, useState } from "react";
import { usePulso } from "../context/PulsoContext";
import { fetchExplicacao } from "../services/api";
import BadgeClassificacao from "../components/BadgeClassificacao";

// Agrupa as features brutas do modelo (SHAP) nas categorias exibidas na tela.
const GRUPOS_FEATURES = {
  tendenciaEpidemiologica: {
    label: "Tendência epidemiológica",
    features: ["casos", "casos_lag1", "casos_lag2", "casos_lag3", "roll4_mean", "trend", "sin_woy", "cos_woy"],
  },
  condicoesClimaticas: {
    label: "Condições climáticas",
    features: ["chuva_mm", "chuva_lag2", "chuva_lag4", "chuva_roll4", "temp_media", "temp_max", "temp_roll4"],
  },
  vulnerabilidadeTerritorial: {
    label: "Vulnerabilidade territorial",
    features: ["vuln", "vizinhos_ds"],
  },
  historico: {
    label: "Histórico",
    features: ["hist"],
  },
};

function agruparContribuicoes(contribuicoes) {
  const porFeature = Object.fromEntries((contribuicoes || []).map((c) => [c.feature, c]));
  const grupos = Object.entries(GRUPOS_FEATURES).map(([chave, def]) => {
    const itens = def.features.map((f) => porFeature[f]).filter(Boolean);
    const somaAbs = itens.reduce((acc, i) => acc + Math.abs(i.contribuicao), 0);
    const somaAssinada = itens.reduce((acc, i) => acc + i.contribuicao, 0);
    return { chave, label: def.label, somaAbs, somaAssinada };
  });
  const totalAbs = grupos.reduce((acc, g) => acc + g.somaAbs, 0) || 1;
  return grupos
    .map((g) => ({ ...g, percentual: (g.somaAbs / totalAbs) * 100 }))
    .sort((a, b) => b.somaAbs - a.somaAbs);
}

export default function TelaExplicacao() {
  const {
    territoriosOrdenados,
    territorioSelecionado,
    irPara,
    idhReferencia,
    semanaSelecionada,
    horizonteSelecionado,
    dadosStatus,
    apiStatus,
  } = usePulso();
  const territorio =
    territoriosOrdenados.find((t) => t.nome?.toUpperCase() === territorioSelecionado?.toUpperCase()) ??
    territoriosOrdenados[0];

  const [explicacao, setExplicacao] = useState(null);
  const [status, setStatus] = useState({ loading: true, error: null });

  useEffect(() => {
    if (!territorio?.bairroId) return;
    let cancelled = false;
    setStatus({ loading: true, error: null });
    fetchExplicacao(territorio.bairroId, semanaSelecionada)
      .then((data) => {
        if (cancelled) return;
        setExplicacao(data);
        setStatus({ loading: false, error: null });
      })
      .catch((e) => {
        if (cancelled) return;
        setStatus({ loading: false, error: e.message });
      });
    return () => { cancelled = true; };
  }, [territorio?.bairroId, semanaSelecionada, horizonteSelecionado]);

  if (!territorio) {
    return (
      <div className="tela">
        <div className="card">
          {apiStatus?.error
            ? `Não foi possível carregar a explicação: ${apiStatus.error}`
            : apiStatus?.loading
            ? "Carregando explicação…"
            : "Nenhum território disponível para exibir."}
        </div>
      </div>
    );
  }

  const idhAno = idhReferencia?.ano ?? 2010;
  const defasagemAnos = Math.max(0, new Date().getFullYear() - idhAno);

  if (status.loading) {
    return (
      <div className="tela">
        <div className="card">Carregando explicação do modelo…</div>
      </div>
    );
  }

  if (status.error || !explicacao) {
    return (
      <div className="tela">
        <div className="card">
          Não foi possível carregar a explicação do modelo para {territorio.nome}.
          {status.error ? ` (${status.error})` : ""}
        </div>
      </div>
    );
  }

  const grupos = agruparContribuicoes(explicacao.contribuicoes);
  const maxPercentual = Math.max(...grupos.map((g) => g.percentual)) || 1;
  const principais = grupos.slice(0, 2).filter((g) => g.somaAbs > 0);

  const casosAtual = territorio.casosSemanaAtual ?? 0;
  const casosAnterior = territorio.casosSemanaAnterior ?? 0;
  const variacaoCasos = casosAnterior > 0
    ? ((casosAtual - casosAnterior) / casosAnterior) * 100
    : null;

  return (
    <div className="tela">
      {/* Breadcrumb */}
      <div style={{ fontSize: 13, color: "var(--text-secondary)", marginBottom: 4 }}>
        Prioridades / {territorio.nome}
      </div>

      {/* Cabeçalho */}
      <div className="card explicacao-cabecalho">
        <div className="explicacao-cabecalho__left">
          <div style={{ fontSize: 20, fontWeight: 700 }}>
            {territorio.nome} — Prioridade {explicacao.score}/100
          </div>
        </div>
        <div className="explicacao__badges">
          <BadgeClassificacao classificacao={territorio.classificacao} />
          <span className="badge-confianca">
            {dadosStatus?.desatualizados ? "Dados desatualizados" : "Dados atualizados"}
          </span>
        </div>
      </div>

      {/* Intro */}
      <div className="card explicacao-intro">
        <div className="explicacao-intro__titulo">
          Por que este território é prioritário?
        </div>
        <div className="explicacao-intro__texto">
          {principais.length > 0
            ? `O modelo identificou ${principais.map((g) => g.label.toLowerCase()).join(" e ")} como os fatores de maior peso na previsão para este território.`
            : "O modelo não identificou fatores com peso relevante na previsão para este território."}
        </div>
      </div>

      {/* Fatores identificados */}
      <div className="fatores-grid">
        {grupos.map((g) => (
          <div key={g.chave} className="card fator-card">
            <div className="fator-card__nome">{g.label}</div>
            <div className={`fator-card__valor ${g.percentual >= 40 ? "fator-card__valor--critico" : g.percentual >= 25 ? "fator-card__valor--alto" : ""}`}>
              {g.somaAssinada >= 0 ? "+" : "-"}{g.percentual.toFixed(0)}%
            </div>
            <div className="fator-card__descricao">
              {g.somaAssinada >= 0
                ? "Contribuiu para aumentar o risco previsto."
                : "Contribuiu para reduzir o risco previsto."}
            </div>
          </div>
        ))}
      </div>

      {/* Contexto socioterritorial — referência, não componente do score */}
      {territorio.idh != null && (
        <div className="card contexto-idh">
          <div className="contexto-idh__topo">
            <div>
              <div className="contexto-idh__titulo">IDH do bairro — Atlas Brasil</div>
              <div className="contexto-idh__fonte">
                {territorio.idhUdhCount > 0 &&
                  `${territorio.idhUdhCount} ${territorio.idhUdhCount === 1 ? "UDH" : "UDHs"} · `}
                Censo {idhAno} · defasagem de {defasagemAnos} anos
              </div>
            </div>
            <span className="contexto-idh__badge">Contexto — não entra no score</span>
          </div>
          <div className="contexto-idh__valor">{territorio.idh.toFixed(3)}</div>
          <p className="contexto-idh__descricao">
            IDHM das Unidades de Desenvolvimento Humano (UDHs) que compõem o
            bairro, ponderado pela população. É um retrato do Censo {idhAno}; serve
            para analisar associação com a incidência, não para medir a condição atual.
          </p>
        </div>
      )}

      {/* Barras de contribuição + variação real de casos */}
      <div className="visao-geral__grid">
        <div className="card contribuicoes-card">
          <div className="contribuicoes-card__titulo">
            Fatores que influenciaram a prioridade
          </div>
          {grupos.map((g) => (
            <div key={g.chave} className="contribuicao-barra-figma">
              <span className="contribuicao-barra-figma__label">{g.label}</span>
              <div className="contribuicao-barra-figma__track">
                <div
                  className="contribuicao-barra-figma__fill"
                  style={{ width: `${(g.percentual / maxPercentual) * 100}%` }}
                />
              </div>
              <span className="contribuicao-barra-figma__percent">
                {g.percentual.toFixed(0)}%
              </span>
            </div>
          ))}
          <div className="nota-metodologica">
            Percentuais calculados a partir da decomposição SHAP da previsão do
            modelo para este território e esta semana; não representam causalidade individual.
          </div>
        </div>

        <div className="card evolucao-card">
          <div className="evolucao-card__titulo">Casos notificados</div>
          <table className="evolucao-tabela">
            <thead>
              <tr>
                <th>Semana</th>
                <th>Casos</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Anterior</td>
                <td>{casosAnterior}</td>
              </tr>
              <tr>
                <td>Atual</td>
                <td>{casosAtual}</td>
              </tr>
            </tbody>
          </table>
          {variacaoCasos != null && (
            <div className="nota-metodologica">
              Variação de {variacaoCasos >= 0 ? "+" : ""}{variacaoCasos.toFixed(0)}% em relação à semana anterior.
            </div>
          )}
        </div>
      </div>

      <button
        className="btn btn--primary"
        style={{ alignSelf: "flex-start" }}
        onClick={() => irPara("recomendacao", territorio.nome)}
      >
        Ver ação recomendada
      </button>
    </div>
  );
}
