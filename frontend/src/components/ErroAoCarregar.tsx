import { CircleAlert, RotateCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Bloco de erro para quando uma busca falha (API ou Supabase fora do ar).
 * Serve para não confundir "não deu para carregar" com "lista vazia".
 * O aviso em toast de 503/429 já vem do QueryCache (router.tsx); este bloco
 * só mostra o estado na própria tela e oferece tentar de novo.
 *
 * Ao tentar de novo, a query sem dados volta para "carregando" no React
 * Query, então a tela mostra o próprio esqueleto até a resposta chegar.
 */
/**
 * Aviso curto, na linha, para um dado secundário que não carregou (lesões,
 * presenças, estatísticas...). Fica no lugar onde o dado faltaria, para a
 * tela não parecer "vazia" ou "zerada" sem estar. Sem toast: o 503/429 já
 * avisa pelo QueryCache.
 */
export function AvisoIndisponivel({
  oQue,
  aoTentarDeNovo,
  className,
}: {
  /** Complemento de "Não deu para carregar ...", ex.: "a lista de presença". */
  oQue: string;
  aoTentarDeNovo: () => void;
  className?: string;
}) {
  return (
    <p
      role="status"
      className={cn("flex items-start gap-2 text-sm text-muted-foreground", className)}
    >
      <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-hidden="true" />
      <span className="min-w-0">
        Não deu para carregar {oQue}.{" "}
        <button
          type="button"
          onClick={aoTentarDeNovo}
          className="rounded-sm font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Tentar de novo
        </button>
      </span>
    </p>
  );
}

export function ErroAoCarregar({
  mensagem,
  aoTentarDeNovo,
  className,
}: {
  mensagem: string;
  aoTentarDeNovo: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col items-center gap-3 rounded-2xl border bg-card px-5 py-10 text-center",
        className,
      )}
    >
      <CircleAlert className="h-6 w-6 text-destructive" aria-hidden="true" />
      <div>
        <p className="font-semibold text-foreground">{mensagem}</p>
        <p className="mt-1 text-sm text-muted-foreground">
          Pode ser instabilidade no servidor. Tente de novo em instantes.
        </p>
      </div>
      <Button variant="outline" onClick={aoTentarDeNovo}>
        <RotateCw aria-hidden="true" />
        Tentar de novo
      </Button>
    </div>
  );
}
