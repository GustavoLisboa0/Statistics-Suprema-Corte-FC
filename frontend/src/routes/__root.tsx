import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Outlet,
  Link,
  createRootRouteWithContext,
  type ErrorComponentProps,
  useRouter,
  useRouterState,
  HeadContent,
  Scripts,
} from "@tanstack/react-router";
import { useEffect, type ReactNode } from "react";

import appCss from "../styles.css?url";
import { acordarServidor } from "@/lib/api";
import { Toaster } from "@/components/ui/sonner";
import { AppTopbar } from "@/components/AppTopbar";
import { Button } from "@/components/ui/button";

function NotFoundComponent() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="max-w-md text-center">
        <p className="mb-1.5 text-[13px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
          Erro 404
        </p>
        <p className="num text-7xl font-extrabold leading-none text-primary" aria-hidden="true">
          404
        </p>
        <h1 className="mt-4 text-2xl text-foreground">Página não encontrada</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Essa página não existe ou mudou de endereço.
        </p>
        <div className="mt-6">
          <Button asChild>
            <Link to="/">Voltar ao início</Link>
          </Button>
        </div>
      </div>
    </div>
  );
}

function ErrorComponent({ error, reset }: ErrorComponentProps) {
  console.error(error);
  const router = useRouter();

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="max-w-md text-center">
        <p className="mb-1.5 text-[13px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
          Algo deu errado
        </p>
        <h1 className="text-2xl text-foreground">Não deu para abrir esta página</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Tente de novo ou volte ao início. Se o problema continuar, avise o administrador.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          <Button
            onClick={() => {
              router.invalidate();
              reset();
            }}
          >
            Tentar de novo
          </Button>
          <Button asChild variant="outline">
            <a href="/">Voltar ao início</a>
          </Button>
        </div>
      </div>
    </div>
  );
}

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  head: () => ({
    meta: [
      { charSet: "utf-8" },
      { name: "viewport", content: "width=device-width, initial-scale=1" },
      { title: "SCFC - Estatísticas" },
      {
        name: "description",
        content:
          "Sistema de estatísticas do Suprema Corte FC: elenco, partidas e desempenho do time.",
      },
      { property: "og:title", content: "SCFC - Estatísticas" },
      {
        property: "og:description",
        content: "Elenco, partidas e desempenho do Suprema Corte FC.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
    links: [
      {
        rel: "stylesheet",
        href: appCss,
      },
      { rel: "preconnect", href: "https://fonts.googleapis.com" },
      // Os arquivos das fontes vêm deste outro domínio, pedidos em modo CORS:
      // sem `crossorigin` a conexão aberta antes não seria reaproveitada.
      { rel: "preconnect", href: "https://fonts.gstatic.com", crossOrigin: "anonymous" },
      {
        rel: "stylesheet",
        href: "https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..900&family=Orbitron:wght@500..900&display=swap",
      },
      { rel: "icon", href: "/iconpage.svg", type: "image/x-icon" },
    ],
  }),
  shellComponent: RootShell,
  component: RootComponent,
  notFoundComponent: NotFoundComponent,
  errorComponent: ErrorComponent,
});

function RootShell({ children }: { children: ReactNode }) {
  return (
    <html lang="pt-BR">
      <head>
        <HeadContent />
        <script
          // biome-ignore lint/security/noDangerouslySetInnerHtml: required to avoid theme flash before React hydration
          dangerouslySetInnerHTML={{
            __html: `
              (function() {
                try {
                  // Redesign 2026-11: escuro é o padrão; só fica claro se a
                  // pessoa escolheu claro no switch.
                  const saved = localStorage.getItem("theme");
                  const isDark = saved ? saved === "dark" : true;
                  document.documentElement.classList.toggle("dark", isDark);
                } catch (e) {}
              })();
            `,
          }}
        />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  );
}

function RootComponent() {
  const { queryClient } = Route.useRouteContext();
  const pathname = useRouterState({ select: (s) => s.location.pathname });

  // Uma vez por abertura do site: já liga o servidor (plano gratuito hiberna).
  useEffect(() => {
    acordarServidor();
  }, []);
  // Telas públicas (fora do app): sem barra de topo.
  const semShell = pathname === "/login" || pathname === "/cadastro";

  if (semShell) {
    return (
      <QueryClientProvider client={queryClient}>
        <Outlet />
        <Toaster richColors position="top-right" />
      </QueryClientProvider>
    );
  }

  return (
    <QueryClientProvider client={queryClient}>
      <div className="flex min-h-screen w-full flex-col">
        <AppTopbar />
        {/* Container único de todas as telas internas: as rotas NÃO
            colocam max-width nem padding externo próprio. */}
        <main className="mx-auto w-full max-w-[1240px] flex-1 px-4 pb-16 pt-6 md:px-6 md:pt-8">
          {/* Required: nested routes render here. Removing <Outlet /> breaks all child routes. */}
          <Outlet />
        </main>
      </div>
      <Toaster richColors position="top-right" />
    </QueryClientProvider>
  );
}
