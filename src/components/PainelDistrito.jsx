import { ROMANOS } from "../config";
import { LISA, perfilDoBairro } from "../services/perfis";

// Resumo de um Distrito Sanitário: quantos bairros em nível crítico/alto,
// quais são hotspots LISA e qual perfil territorial predomina.
export default function PainelDistrito({ ds, bairros, temporada }) {
  const comPerfil = bairros.map((t) => ({ territorio: t, ...perfilDoBairro(t.id, temporada) }));

  const emAlerta = bairros.filter((t) => ["critico", "alto"].includes(t.classificacao?.chave));
  const hotspots = comPerfil.filter((b) => b.lisa === "HH").map((b) => b.territorio.nome);

  const contagemPerfis = {};
  for (const b of comPerfil) {
    if (b.perfil) contagemPerfis[b.perfil] = (contagemPerfis[b.perfil] || 0) + 1;
  }
  const [perfilComum, qtdPerfil] =
    Object.entries(contagemPerfis).sort((a, b) => b[1] - a[1])[0] || [];
  const nomePerfilComum = comPerfil.find((b) => String(b.perfil) === perfilComum)?.perfilNome;

  return (
    <div className="card painel-ds">
      <div className="painel-ds__cabecalho">
        <span className="painel-ds__titulo">Distrito Sanitário {ROMANOS[ds]}</span>
        <span className="painel-ds__subtitulo">
          {bairros.length} {bairros.length === 1 ? "bairro" : "bairros"}
        </span>
      </div>
      <div className="painel-ds__grade">
        <div className="painel-ds__item">
          <div className="painel-ds__valor">{emAlerta.length}</div>
          <div className="painel-ds__rotulo">em nível crítico ou alto</div>
        </div>
        <div className={`painel-ds__item${hotspots.length > 0 ? " painel-ds__item--alerta" : ""}`}>
          <div className="painel-ds__valor">{hotspots.length}</div>
          <div className="painel-ds__rotulo">
            {hotspots.length === 1 ? "hotspot" : "hotspots"} em {temporada}
            {hotspots.length > 0 && <>: {hotspots.join(", ")}</>}
          </div>
        </div>
        {perfilComum && (
          <div className="painel-ds__item">
            <div className="painel-ds__valor">Perfil {perfilComum}</div>
            <div className="painel-ds__rotulo">
              {nomePerfilComum} ({qtdPerfil} de {bairros.length})
            </div>
          </div>
        )}
      </div>
      <p className="painel-ds__nota" title={LISA.HH.dica}>
        Hotspot: bairro com muitos casos cercado de vizinhos também com muitos casos (LISA, {temporada}).
      </p>
    </div>
  );
}
