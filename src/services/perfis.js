// Hotspots LISA (US20) e perfis territoriais (SP-5) por bairro.
// Os dados vêm de src/mocks/territorio_perfis.json, copiados das saídas dos notebooks,
// porque o backend ainda não tem endpoint para eles.
import dados from "../mocks/territorio_perfis.json";

const TEMPORADAS = Object.keys(Object.values(dados.bairros)[0]?.lisa || {}).sort();

// Rótulo e cor (classe de badge) de cada categoria LISA. "ns" = não significativo.
export const LISA = {
  HH: { rotulo: "Hotspot", chave: "critico", dica: "Muitos casos, cercado de vizinhos com muitos casos" },
  HL: { rotulo: "Alto isolado", chave: "alto", dica: "Muitos casos, cercado de vizinhos com poucos casos" },
  LH: { rotulo: "Baixo entre altos", chave: "moderado", dica: "Poucos casos, cercado de vizinhos com muitos casos" },
  LL: { rotulo: "Área fria", chave: "baixo", dica: "Poucos casos, cercado de vizinhos com poucos casos" },
};

// Temporada (ano) da semana de referência; se ainda não houver LISA para ela, usa a mais recente.
export function temporadaDaSemana(semanaCod) {
  const ano = semanaCod ? String(Math.floor(semanaCod / 100)) : null;
  if (ano && TEMPORADAS.includes(ano)) return ano;
  return TEMPORADAS[TEMPORADAS.length - 1];
}

export function perfilDoBairro(bairroId, temporada) {
  const b = dados.bairros[bairroId];
  if (!b) return { lisa: null, perfil: null, perfilNome: null };
  return {
    lisa: LISA[b.lisa[temporada]] ? b.lisa[temporada] : null,
    perfil: b.perfil ?? null,
    perfilNome: b.perfil ? dados.perfis[String(b.perfil)] : null,
  };
}
