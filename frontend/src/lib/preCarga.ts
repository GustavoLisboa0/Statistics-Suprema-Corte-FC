import type { QueryClient } from "@tanstack/react-query";

import { getUsuario } from "@/lib/auth";
import { fetchConvocados, fetchEscalacaoSalva } from "@/lib/escalacao";
import {
  fetchActiveInjuries,
  fetchAllStats,
  fetchMatches,
  fetchMeuJogador,
  fetchPlayers,
  fetchPresences,
  type Match,
} from "@/lib/football";

/**
 * Pré-carga dos dados de cada tela interna, com as MESMAS chaves e funções
 * que a tela usa no `useQuery`: o cache é compartilhado, e com o `staleTime`
 * global não busca de novo o que ainda está fresco.
 *
 * Chamada pelo `loader` de cada rota. Com `defaultPreload: "intent"` o
 * router também roda o loader quando o mouse chega no link, o dedo encosta
 * ou o teclado foca nele; então serve tanto para a pré-carga do menu quanto
 * para URL direta e F5, quando os dados saem junto com o código da tela.
 *
 * Nunca bloqueia nem lança erro: as buscas saem sem `await`, e a tela
 * continua mostrando o carregamento e o erro (ErroAoCarregar) como antes.
 */
type Tela = "/" | "/jogadores" | "/partidas" | "/escalacao" | "/meu-jogador";

export function preCarregarTela(qc: QueryClient, tela: Tela): void {
  const usuario = getUsuario();
  if (!usuario) return;
  const editor = usuario.papel === "editor";

  const buscar = (queryKey: unknown[], queryFn: () => Promise<unknown>) => {
    void qc.prefetchQuery({ queryKey, queryFn });
  };

  // O que depende de outro dado (próxima partida, meu jogador) sai assim que
  // ele estiver no cache (na hora, se já estiver).
  const depois = <T>(queryKey: unknown[], queryFn: () => Promise<T>, seguir: (dado: T) => void) => {
    void qc
      .ensureQueryData({ queryKey, queryFn })
      .then((dado) => {
        // A pessoa pode ter saído (ou trocado de conta) enquanto carregava:
        // sem isso a busca seguinte sairia sem token, tomaria 401 e o api.ts
        // recarregaria a página.
        if (getUsuario()?.id !== usuario.id) return;
        seguir(dado);
      })
      .catch(() => {
        // só atalho: se falhar, a tela busca e mostra o erro ao abrir
      });
  };

  switch (tela) {
    case "/":
      buscar(["players"], fetchPlayers);
      buscar(["stats"], fetchAllStats);
      buscar(["active-injuries"], fetchActiveInjuries);
      buscar(["meu-jogador"], fetchMeuJogador);
      // Mesma regra da Visão geral (index.tsx): próxima agendada a partir de hoje.
      depois(["matches"], fetchMatches, (partidas: Match[]) => {
        const hoje = new Date().toISOString().slice(0, 10);
        const proxima = partidas
          .filter((m) => m.status === "agendada" && m.match_date >= hoje)
          .sort((a, b) => a.match_date.localeCompare(b.match_date))[0];
        if (proxima) buscar(["presences", proxima.id], () => fetchPresences(proxima.id));
      });
      return;

    case "/jogadores":
      buscar(["players"], fetchPlayers);
      buscar(["stats"], fetchAllStats);
      buscar(["active-injuries"], fetchActiveInjuries);
      // A tela só usa "meu jogador" para quem não é editor (jogadores.tsx).
      if (!editor) buscar(["meu-jogador"], fetchMeuJogador);
      return;

    case "/partidas":
      buscar(["players"], fetchPlayers);
      // Mesma regra de Partidas (partidas.tsx): a primeira agendada da lista.
      depois(["matches"], fetchMatches, (partidas: Match[]) => {
        const proxima = partidas.find((m) => m.status === "agendada");
        if (proxima) buscar(["presences", proxima.id], () => fetchPresences(proxima.id));
      });
      return;

    case "/escalacao":
      // Mesma regra da Escalação: a próxima agendada, senão a primeira da lista.
      depois(["matches"], fetchMatches, (partidas: Match[]) => {
        const jogo = partidas.find((p) => p.status === "agendada") ?? partidas[0];
        if (!jogo) return;
        buscar(["escalacao", jogo.id], () => fetchEscalacaoSalva(jogo.id));
        // Convocados é rota só de admin (403 para usuário comum).
        if (editor) buscar(["escalacao-convocados", jogo.id], () => fetchConvocados(jogo.id));
      });
      return;

    case "/meu-jogador":
      // A tela só busca as lesões quando a conta já tem jogador (meu-jogador.tsx).
      depois(["meu-jogador"], fetchMeuJogador, (meu) => {
        if (meu) buscar(["active-injuries"], fetchActiveInjuries);
      });
      return;
  }
}
