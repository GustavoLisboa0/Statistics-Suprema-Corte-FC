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
