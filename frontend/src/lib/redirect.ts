/**
 * Volta para a tela em que a pessoa estava depois do login (`/login?redirect=`).
 *
 * O valor vem da URL, então qualquer um pode montar um link com ele: só vale
 * caminho relativo para uma tela interna do app. Assim o login nunca leva para
 * outro site (redirecionamento aberto) nem de volta para /login ou /cadastro.
 */
const TELAS_INTERNAS = new Set(["/", "/jogadores", "/partidas", "/escalacao", "/meu-jogador"]);

export function destinoSeguro(valor: unknown): string | null {
  if (typeof valor !== "string" || !valor.startsWith("/")) return null;
  // "//site.com" e "/\site.com" são lidos pelo navegador como outro domínio.
  if (valor.startsWith("//") || valor.includes("\\")) return null;
  let url: URL;
  try {
    url = new URL(valor, "http://interno.invalid");
  } catch {
    return null;
  }
  if (url.origin !== "http://interno.invalid") return null;
  if (!TELAS_INTERNAS.has(url.pathname)) return null;
  return url.pathname + url.search + url.hash;
}

/** Caminho atual (com query) para mandar no `redirect`, se for tela interna. */
export function destinoAtual(): string | undefined {
  if (typeof window === "undefined") return undefined;
  const { pathname, search, hash } = window.location;
  return destinoSeguro(pathname + search + hash) ?? undefined;
}
