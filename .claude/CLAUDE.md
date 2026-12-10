# Contexto do projeto — Statistics Suprema Corte FC

Arquivo de memória entre sessões. Registra permissões concedidas, decisões
tomadas, features entregues e erros já diagnosticados (com a solução), para
não repetir investigação.

Última atualização: 2026-12-10 (migration 018 aplicada no Supabase)

> **Manutenção obrigatória (instrução do usuário, 2026-08-07):** este arquivo
> deve ser atualizado sempre que houver algo que caiba nas seções abaixo —
> nova permissão concedida, feature ou alteração relevante em algum módulo,
> erro diagnosticado (com causa e solução), commit da frente de trabalho,
> pendência criada ou resolvida, ou decisão combinada.
>
> Fazer isso **junto com a entrega**, sem esperar o usuário pedir, e atualizar
> a data acima. Ajuste pequeno e sem consequência (renomear variável, mexer em
> espaçamento) não precisa entrar — o critério é: alguém que retomar o projeto
> daqui a um mês precisaria saber disso?

---

## 1. Stack e como rodar

| Camada   | Stack                                                          | Porta |
|----------|----------------------------------------------------------------|-------|
| Frontend | TanStack Start (React 19 + Vite + **SSR**), TS, Tailwind v4, shadcn/ui | 3000 |
| Backend  | FastAPI + Pydantic v2, cliente Supabase                        | 8000  |
| Banco    | Supabase (Postgres)                                            | —     |

Ambos sobem via `preview_start` usando `.claude/launch.json` (configs
`frontend` e `backend`). **Não usar Bash para subir servidor.**

Detalhe importante do backend: a config precisa de `"cwd": "backend"`. O
`load_dotenv()` em `backend/database.py` procura o `.env` a partir do
diretório atual — rodando da raiz do repo ele não acha e o app morre com
`RuntimeError: SUPABASE_URL e SUPABASE_KEY precisam estar definidos`.

Verificação padrão de tipos: `npx tsc --noEmit -p .` dentro de `frontend/`.

---

## 2. Permissões já concedidas

Registradas em `.claude/settings.local.json` (allowlist):

- `Bash(npx tsc *)` — type-check
- `Bash(node -e ' *)` — testes rápidos de lógica em Node
- `Bash(./venv/Scripts/python.exe -c ' *)` — testes de modelos Pydantic
- `Bash(python -m pip show pydantic)`
- `Bash(git status *)`, `Bash(git add *)`, `Bash(git commit -m ' *)`, `Bash(git push *)`

### Regras de trabalho combinadas com o usuário

- **Editar este arquivo é livre** (dito pelo usuário em 2026-08-07): não pedir
  permissão nem confirmar antes de atualizar o `CLAUDE.md`. Faz parte da entrega.
- **Commit e push só quando pedido explicitamente.** Nunca por iniciativa própria.
- **Sempre entregar o SQL que precisa ser rodado no Supabase**, junto com a
  alteração. Pedido textual do usuário. O schema versionado diverge do banco
  real, então migração é sempre manual no SQL Editor.
- Idioma de trabalho: **português**. Mensagens de commit em inglês (padrão do repo).
- Separar em commits distintos mudanças que não pertencem ao mesmo assunto.

### Limitação conhecida do ambiente

`mcp__Claude_Browser__navigate` já foi bloqueado pelo classificador de
permissões em uma sessão (erro "Blocked by classifier"), impedindo validação
visual. Voltou a funcionar depois. Se acontecer, avisar o usuário em vez de
tentar contornar.

---

## 3. Features e alterações por módulo

### Banco (`database/schema.sql`)

- `schema.sql` é a **referência consolidada** do banco desde 2026-12-09
  (F10): soma as migrations 004–015 e o que o código usa (`posicoes`, array
  com 13 valores). As migrations 001–003 nunca foram versionadas. Por isso
  as partes que dependem delas (`perfis`, `jogadores.posicoes`,
  `partidas.local`/`mando`) foram reconstruídas do código e estão marcadas
  com `-- conferir no banco real`. O banco real continua sendo migrado à mão
  pelas `migration_*.sql` no SQL Editor. Não rodar o `schema.sql` inteiro
  num banco existente.
- Coluna `telefone text` (nullable de propósito — ver seção 4.1).

SQL já aplicado pelo usuário (nenhuma migração pendente em 2026-08-07):

```sql
alter table jogadores add column if not exists telefone text;
alter table jogadores alter column telefone drop not null;

alter table estatisticas_partida add column if not exists posicao text;
```

A coluna `posicao` foi confirmada no banco com um `PATCH` num id inexistente:
voltou 404 em vez de erro de coluna, sem alterar dado nenhum. Vale como
receita para checar migração sem escrever no banco.

### Backend (`backend/models.py`)

- `TELEFONE_REGEX = r"^\(\d{2}\) \d{5}-\d{4}$"`.
- `telefone` é **obrigatório em `JogadorCreate`** e **opcional em `Jogador`**
  (modelo de leitura) e `JogadorUpdate`. Essa assimetria é intencional e
  crítica — ver 4.1.
- `EstatisticaBase.posicao: Optional[Posicao]` — posição em que o jogador
  atuou naquela partida. Nullable pelo mesmo motivo de 4.1 (lançamentos
  antigos não têm o dado); o front cai na posição principal do jogador.

### Frontend

> **Redesign de 2026-11-12 (branch `redesign`, ver seção 5.10) — prevalece
> sobre os parágrafos de tema/layout logo abaixo, que ficam como histórico.**
> Resumo do estado atual: barra de topo (`components/AppTopbar.tsx`) no lugar
> da sidebar (`AppSidebar.tsx` removido); títulos em **Orbitron** maiúscula
> (`h1/h2/h3` automático), texto em **Archivo**, utilitário `num` (Archivo
> condensada) para números grandes; paleta nova nos dois temas (claro com
> fundo lavanda e cards brancos, escuro quase preto arroxeado hue ~303);
> **escuro é o tema padrão**; tokens novos `raised`, `hero*`, `chart-neg`,
> `sky*`, `warn*`; dourado único continua `#d49c10` (= `accent`); hover de
> `Button` outline/ghost agora é `muted`, não dourado.

**`src/styles.css`** — tema. O bloco `.dark` foi refeito em 2026-08-07 e
rebalanceado no mesmo dia (a primeira versão, quase sem chroma, ficou
"cinza/preta demais" no julgamento do usuário). Regra atual: **roxo emoldura,
cinza acalma, dourado destaca**. O roxo (hue 312) fica forte nas superfícies de
moldura — `sidebar`/`header` chroma 0.055, `background` 0.042 — e fraco no
conteúdo: `card` 0.024, `popover` 0.026. Isso é proposital; se o card subir de
chroma, volta a parecer roxo demais. O `header-foreground` é dourado (antes o
header inteiro era um bloco dourado). Contraste medido: mínimo 7,4:1.

O `@layer base` também define `color-scheme` (light/dark) e o estilo das
**barras de rolagem** (tokens `--scrollbar-thumb` / `--scrollbar-thumb-hover`,
mais `::-webkit-scrollbar` e `scrollbar-width`). O `color-scheme` é o que faz
os controles nativos pararem de aparecer brancos no escuro — não remover.

**Paleta em 2026-11-09:** a frente de escalação (branch de outro dev,
commit `14a76fd`) trocou a paleta inteira (roxo hue 312 → 294, fundo claro
cinza `0.934`, dourado `oklch(0.8037 0.1625 84)`). O usuário pediu para
voltar o **modo claro inteiro** e o **dourado do escuro** ao que eram antes
(commit `0a03704`). Estado atual: `:root` idêntico ao original (branco,
roxo 312); `.dark` com **roxo novo, hue 294** — essa mistura é intencional,
não "corrigir" para 312 sem pedido.

**Dourado único no sistema todo (pedido do usuário, mesmo dia):** o app
tinha quatro dourados (claro `0.727 0.147 82`, escuro `0.78 0.14 82`, título
do header no escuro `0.85 0.12 82` e `#f0b411` fixo na escalação/PDFs).
Agora é **um só, o do modo claro: `oklch(0.727 0.147 82)` = `#d49c10` = RGB
`[212, 156, 16]`** — nos tokens dos dois modos (inclusive
`--header-foreground` do escuro), nos desenhos de campo (`CampoEscalacao`,
`CampoFormacao`, `JogadaEnsaiada`, `QuadroTatico`, que usam hex fixo) e na
constante `DOURADO` de `escalacaoPdf.ts`/`taticaPdf.ts`. Cor nova de
dourado em qualquer lugar deve usar esse valor. Exceção deliberada: os tons
dourados claros de série de gráfico (`--chart-3`/`--chart-4`, hue 88) não
são "o dourado", são variações pra diferenciar séries. O roxo `#6410c9` dos
desenhos de campo continua fixo (não foi pedido).

No índice do git todos os arquivos de `frontend/src` estão em LF
(`git ls-files --eol`: `i/lf`). Nesta máquina, `core.autocrlf=true` faz a
cópia de trabalho sair em CRLF (`w/crlf`), e por isso o `eslint` acusa
milhares de `Delete ␍`. Não é defeito do repositório nem efeito de edição.
Para checar sem esse ruído, rodar o eslint com `--rule '{"prettier/prettier":
["error", {"endOfLine": "auto"}]}'` (ver I9 em `docs/decisoes-para-o-time.md`).
(Corrigido em 2026-12-09, F9: antes dizia que os arquivos tinham sido
commitados com CRLF.)

O tema claro (`:root`) segue branco com roxo/dourado.
Como tudo consome os tokens, mexer neles repagina o app inteiro; evitar cor
fixa nos componentes, exceto onde a cor é semântica (verde de vitória, amarelo
de cartão, roxo do jogador inativo).

**`src/lib/football.ts`** — camada de tradução PT (API) ↔ EN (telas).

- `Player.phone: string | null`, mapeado de/para `telefone`.
- `formatPhone()` — máscara progressiva `(DDD) 91234-1234`; `PHONE_REGEX`.
- `sortMatches()` — próximas partidas primeiro (da mais perto de hoje), depois
  as passadas da mais recente para a mais antiga. Aplicado em `fetchMatches()`.

**`src/components/DatePicker.tsx`** (novo) — campo de data padrão do app.
Usado em jogadores (nascimento) e partidas (data do jogo). Calendário pt-BR,
exibe `dd/MM/yyyy`, dropdowns de mês/ano, fecha ao selecionar, ignora datas
inválidas do banco (existe jogador com `0001-01-01`). Valor trafega em ISO.

**`src/lib/useUsuario.ts`** (novo) — hook que lê a sessão só após a montagem.
Usar **sempre** este hook em vez de `getUsuario()` direto no render (ver 4.2).

**`src/components/NumberInput.tsx`** (novo) — campo numérico padrão do app,
com setas de subir/descer próprias. Usar **sempre** este em vez de
`input[type=number]`: as setas nativas não são estilizáveis de forma
consistente e apareciam brancas no tema escuro. O input por dentro é `text`
com filtro de dígitos (`inputMode="numeric"`), aceita vazio, respeita
`min`/`max`/`maxDigits` e desabilita a seta ao bater no limite. Usado na
camisa do jogador, no placar e em toda a tabela de estatísticas.

**`src/components/ResultBadge.tsx`** (novo) — tag automática de Vitória /
Empate / Derrota, derivada do placar por `matchResult()`. Usada em partidas e
no dashboard. O tema não tem token de "sucesso", então a vitória usa o verde
do Tailwind; empate e derrota reaproveitam `muted` e `destructive`.
Cada variante repete a cor no `hover:` de propósito — o `Badge` traz
`hover:bg-primary/80` embutido, e sem isso a tag mudava de cor ao passar o
mouse (o usuário pediu para não mudar; as cores atuais estão aprovadas).
**Atualizado no redesign (2026-11-12):** as cores viraram as da prévia
aprovada — vitória dourada (`accent`), empate só contorno, derrota roxo
apagado (`chart-neg/30`); e o arquivo ganhou `ResultChip` (quadradinho V/E/D).
O hover neutralizado continua.

**Outras duas exceções aceitas do mesmo tipo** (OBSOLETO desde o redesign:
o clima usa os tokens `sky*` e o gráfico com `oklch(0.6 0.15 145)` saiu do
dashboard) (cor crua fora do sistema de
tokens, sem token semântico equivalente no tema — formalizado aqui a partir
da auditoria de UI/UX de 2026-08-19, ver seção 5.9): o badge de clima em
`partidas.tsx` (`sky-*` do Tailwind, não tem token de "informativo") e a
linha "Vitórias" do gráfico de desempenho em `index.tsx`
(`oklch(0.6 0.15 145)`, mesmo motivo do `ResultBadge` — é literalmente o
mesmo conceito de "vitória", só que num gráfico em vez de badge). Se um
token de sucesso/informativo for adicionado ao tema no futuro, migrar os
três juntos.

**`src/routes/jogadores.tsx`** — campo Telefone obrigatório com máscara;
data de nascimento ao lado do número da camisa. Regras do cadastro
(constantes em `football.ts`): nome sem dígitos e até 100 caracteres, apelido
até 30, camisa só dígitos e até 3, **máximo de 3 posições** (a primeira é a
principal). Card de jogador inativo ganha fundo roxo claro.

**`src/routes/login.tsx`** — (até o redesign) fundo dourado cheio no claro;
no escuro `dark:bg-background` com card de borda e título dourados. **Desde
2026-11-12:** tela dividida, painel `bg-hero` com o `<h1>` real "Suprema
Corte FC" + formulário ao lado; o truque `sr-only`/`aria-hidden` da seção
5.9 saiu (agora há um h1 visível). `cadastro.tsx` segue o mesmo layout.

**`src/routes/partidas.tsx`** — usa o `DatePicker` compartilhado. Lista
dividida em seções Agendadas / Realizadas / Canceladas; no card, status fica
ao lado da data e campo/mando/tipo na linha de baixo; `ResultBadge` ao lado do
placar. No lançamento de estatísticas os jogadores são agrupados por setor
(Goleiro, Defesa, Meio Campo, Ataque) e há coluna **Posição**: mostra apenas a
tag (`POSITION_ABBR`) da posição principal; quem tem mais de uma ganha uma
setinha ao lado para trocar pelas secundárias. Nunca exibir o nome por extenso
nem sufixo "(principal)" — pedido do usuário; o nome completo fica só no
`title` do badge. Para **visualizador** o select nem é renderizado: só a tag,
para não sugerir interação (a proteção real já vinha do `fieldset disabled`).
Títulos e dados da tabela são centralizados e as colunas usam `px-1.5`.

**`src/components/ui/calendar.tsx`** — removido
`data-[selected=true]:rounded-none` do slot `today` (ver 4.3).

---

## 4. Erros já diagnosticados — e como agir se voltarem

### 4.1 Cadastros "sumiram" após adicionar campo obrigatório

**Sintoma:** lista de jogadores vazia / erro 500 no `GET /jogadores/` depois
de tornar um campo obrigatório. Parece perda de dados no banco.

**Causa real:** o campo foi marcado obrigatório em `JogadorBase`, do qual o
modelo de **resposta** `Jogador` herda. Registros antigos com `NULL` eram
rejeitados pelo Pydantic na serialização da resposta. **Nenhum dado foi
perdido** — só a leitura quebrou.

**Como agir:** campo novo obrigatório vai em `JogadorCreate`, nunca em
`JogadorBase`/`Jogador`. No banco, a coluna entra como **nullable**; a
obrigatoriedade é responsabilidade da API. Antes de suspeitar do banco,
conferir `GET` direto em `http://localhost:8000/jogadores/`.

### 4.2 `Hydration failed` (SSR)

**Sintoma:** no console, `Hydration failed because the server rendered HTML
didn't match` e/ou avisos de `className` divergente.

**Causa:** leitura de `localStorage` durante o render. No SSR não existe
`localStorage`, então `getUsuario()` retorna `null` no servidor e o objeto no
cliente → árvores diferentes.

Caso sutil já visto: com `podeEditar` falso no servidor, o botão recebia
`className="hidden"`, e o `twMerge` remove `inline-flex` por conflito de
display → classes diferentes entre servidor e cliente no mesmo botão.

**Como agir:** usar o hook `useUsuario()`. Nunca chamar `getUsuario()` direto
no corpo de um componente.

**Erro que permanece de propósito:** o aviso de `className="dark"` no `<html>`.
Vem do script anti-flash de tema no `<head>` do `__root.tsx`. O usuário
decidiu manter — **não "corrigir"**.

### 4.3 Canto do calendário sem arredondamento

**Sintoma:** no dia de hoje, quando selecionado, um canto aparece quadrado.

**Causa:** o slot `today` tinha `data-[selected=true]:rounded-none`, zerando o
raio da célula enquanto o botão por cima seguia com 8px. **Não era** container
menor que o calendário — foi medido: calendário 235,6px dentro de popover de
237,5px, sem overflow.

**Como agir:** conferir `borderRadius` computado de `<td>` e `<button>` do dia
antes de mexer em tamanho de container.

### 4.4 Rotas protegidas redirecionam no SSR — **corrigido em 2026-11-12 (seção 5.11)**

`beforeLoad` chama `isAutenticado()`, que lê `localStorage` → sempre `false`
no servidor → hard refresh em `/jogadores` caía no `/login` (toda recarga ou
aba nova pedia login de novo).

**Correção:** as 5 telas internas (`index`, `jogadores`, `partidas`,
`escalacao`, `meu-jogador`) têm `ssr: false` no `createFileRoute`, então o
guard roda só no navegador, onde a sessão existe. F5 mantém a pessoa na mesma
tela; sem sessão continua indo pro `/login` (conferido). Rota interna nova
precisa do mesmo `ssr: false`, senão o problema volta.

**Impacto para testes:** agora dá para abrir rota protegida direto no
navegador (com sessão no `localStorage`). O contorno antigo
`if (false && !isAutenticado())` não é mais necessário; se aparecer um,
é resto antigo — `grep -rn "false &&" frontend/src/` antes de commitar.

Não há credenciais de teste disponíveis — não pedir senha ao usuário.

### 4.5 Transições CSS "travadas" ao medir pelo navegador do agente

**Sintoma:** um elemento com `transition` fica com o valor computado preso no
estado inicial, mesmo com o atributo `style`/classe já atualizado pelo React.
Parece bug de CSS não gerado ou de React não re-renderizar.

**Causa:** a aba do preview roda com `document.visibilityState === "hidden"`
(a Browser pane não é exibida), então o navegador não compõe frames e as
`CSSTransition` ficam eternamente em `playState: "running"` — e transição em
andamento tem precedência sobre a declaração inline.

**Como agir:** antes de concluir que o código está errado, checar
`el.getAnimations()` e `document.visibilityState`. Para medir o estado final,
zerar a transição (`el.style.transition = "none"`) e só então ler o
`getComputedStyle`. Não "consertar" código por causa disso — já aconteceu de
eu trocar classes do Tailwind por estilo inline atrás de um problema que não
existia, e depois ter que desfazer.

### 4.6 Checar se um controle está desabilitado por `fieldset`

**Sintoma:** parece que um campo dentro de `<fieldset disabled>` continua
editável, porque `el.disabled` retorna `false`.

**Causa:** a propriedade `.disabled` reflete só o **atributo** do próprio
elemento. O desabilitar herdado de um `fieldset` não escreve o atributo nos
descendentes — mas vale para interação.

**Como agir:** usar `el.matches(":disabled")` (ou tentar clicar de fato) antes
de concluir que há falha de permissão. Já perdi tempo "consertando" uma
proteção que existia.

### 4.7 `routeTree.gen.ts` perde uma rota depois de edição em lote

**Sintoma:** `tsc` acusa `Type '"/jogadores"' is not assignable to
'keyof FileRoutesByPath'` — a rota some da árvore gerada.

**Causa:** o plugin do TanStack Router regenera `src/routeTree.gen.ts` ao ver
mudança em `src/routes/`. Editar com `perl -pi` (que apaga e recria o arquivo)
faz o watcher enxergar o arquivo sumindo e remover a rota.

**Como agir:** não é preciso mexer no arquivo gerado — basta tocar de novo a
rota (qualquer alteração salva) com o dev server rodando e ele se refaz.
Conferir com `grep -c "jogadores" src/routeTree.gen.ts`.

**Correção (2026-11-23):** o arquivo **é versionado** (`git ls-files` o
lista), não gitignorado como dizia aqui antes. O dev server e o `vite build`
o regeneram, e numa máquina com `core.autocrlf=true` só o fim de linha muda.
Se `git diff` não mostrar diferença de conteúdo, restaurar com
`git checkout -- frontend/src/routeTree.gen.ts` antes de commitar. Se a
mudança for de verdade (rota nova/removida), commitar junto com a rota.

### 4.9 Diálogo com barra de rolagem horizontal por causa de texto longo

**Sintoma:** um texto sem quebra de linha (ex: código PIX copia-e-cola) dentro
de um `Dialog` empurra o diálogo inteiro pra largura do texto, mesmo com
`truncate` no elemento que o envolve.

**Causa:** `DialogContent` (`components/ui/dialog.tsx`) é `display: grid`.
Grid item com `overflow: visible` (o padrão) tem "tamanho mínimo automático"
igual ao `min-content` do conteúdo — ou seja, o item-filho direto do grid
nunca encolhe abaixo da largura do texto não quebrável, não importa o que
tenha dentro dele (flexbox, truncate, etc.). `min-w-0`/`flex-1` resolvem esse
problema só dentro do PRÓPRIO container flex onde são aplicados; não mudam
como um ancestral grid enxerga o tamanho mínimo do item.

**Como agir:** aplicar `min-w-0` no filho direto do `DialogContent` (o
primeiro `<div>` logo depois do `DialogHeader`), não só na caixinha do texto.
Validado numericamente injetando a mesma estrutura via `javascript_tool`:
sem o fix, `scrollWidth` do diálogo ficava ~2x o `clientWidth`; com o fix,
ficam idênticos.

### 4.10 Console do navegador acumula mensagens

`read_console_messages` mantém histórico entre navegações. Para saber se um
erro ainda existe, abrir **aba nova** (`tabs_create`). Se suspeitar de módulo
velho no dev server, reiniciar via `preview_stop` + `preview_start`.

### 4.11 Salvar partida demorando muito (>10s) — **confirmado corrigido pelo usuário, 2026-08-14**

**Sintoma:** salvar uma partida qualquer (mesmo só mudando a data) demorava
dez ou mais segundos.

**Causa, em camadas:**
1. `save` chamava `upsertMatchStats` pra todo mundo confirmado **mesmo em
   partida agendada** — as colunas de estatística já tinham sido escondidas
   da tela quando `status !== "realizada"`, mas a lógica de salvar por baixo
   continuou rodando de qualquer forma, sem eu perceber ao fazer a fusão da
   seção 5.1.
2. Esses upserts rodavam um de cada vez (`for...of` com `await`), e cada
   chamada autenticada paga sozinha um round-trip de validação de token no
   Supabase (~0,5-1,2s, medido). 15 jogadores sequenciais = 10s+ só nisso.
3. Causa mais profunda: `usuario_atual` (dependency `async`) chamava
   `_validar_token`/`papel_do_usuario` de forma bloqueante — isso trava o
   único loop de eventos do Uvicorn por chamada, então o servidor processava
   uma requisição de cada vez **mesmo recebendo várias em paralelo**.

**Como agir:** os três pontos foram corrigidos no commit `d2a1078` — (1) só
chama `upsertMatchStats` se `payload.status === "realizada"`; (2) o upsert
roda em `Promise.all`; (3) `usuario_atual` usa `asyncio.to_thread` pras
chamadas bloqueantes. Se voltar a ficar lento, comparar com esse padrão antes
de investigar do zero. Medir round-trip de auth com um token inválido de
propósito é uma forma rápida de isolar esse tipo de custo (`curl`/`fetch`
com `Authorization: Bearer token-invalido` e cronometrar) — mas cuidado, o
Supabase pode ter resposta deliberadamente lenta pra tentativas inválidas
repetidas, o que confunde a medição.

---

## 5. Histórico de commits desta frente

| Commit    | Conteúdo |
|-----------|----------|
| `1309f3b` | Telefone obrigatório (front/back/banco), date picker pt-BR, fix do canto do calendário, `.claude/` no gitignore |
| `a616b5c` | Cor de fundo da tela de login |
| `286f928` | `DatePicker` compartilhado, ordenação das partidas, correção de hidratação (`useUsuario`) |
| `475bc43` | Validações do cadastro de jogador, seções/tags da tela de partidas, posição por partida (`ResultBadge`) |
| `3c3775c` | Repaginação do tema escuro, switch de tema, `NumberInput`, barras de rolagem, ajustes da tabela de estatísticas |
| `8b590f9` | Fechamento da API: login obrigatório em todas as rotas, escrita só para editor |
| `0034171` | Presença, rateio do PIX, lista de espera, baixa de pagamento e tela de cadastro |
| `75058b3` | QR Code e copia-e-cola do PIX gerados na hora, fix do overflow do diálogo |
| `6ab44af` | Editor gerencia presença (posição/cancelar/remover/confirmar por alguém); fusão presença + estatísticas numa lista só |
| `d2a1078` | Perf: parar de salvar estatística de partida não realizada, rodar upserts em paralelo |
| `ed8635e` | TanStack Start atualizado: a Vercel bloqueava `@tanstack/start-server-core@1.169.17` (CVE-2026-102989, XSS) com 403 no `npm install`. Se o deploy voltar a falhar no install, ler o log de build antes de suspeitar do código |
| `0a03704` | Modo claro e dourado do escuro de volta à paleta anterior (ver seção 3, `styles.css`) |
| `076211f` | Dourado único no app todo (`#d49c10`): tokens do escuro, desenhos de campo e PDFs da escalação |

---

## 5.1 Em andamento: presença, pagamento e cadastro (2026-08-08)

Feature nova, decidida com o usuário antes de implementar:

- **Vínculo conta ↔ jogador:** por email (coluna nova em `jogadores`) ou
  telefone; `jogadores.perfil_id` grava o vínculo na primeira vez que casa.
  Só jogador com conta confirma presença. Haverá **tela de cadastro** antes
  do login, **restrita a quem já está no elenco** (decisão minha, comunicada:
  cadastro aberto deixaria estranhos entrarem no app do time).
- **Posição:** o modal de presença oferece as posições do perfil do jogador,
  pré-selecionada a principal. `estatisticas_partida.posicao` continua
  existindo e herda a escolha da presença como padrão.
- **Limite:** `partidas.vagas_linha` (goleiros fora da conta). Ao lotar, a
  confirmação vira **lista de espera** e o editor promove.
- **Rateio (corrigido pelo usuário):** quadra e arbitragem são **rachadas com
  o time adversário**; o goleiro é despesa só nossa. Então
  `custo_do_time = quadra/2 + arbitragem/2 + goleiro`, dividido pelas vagas de
  linha. `vagas_linha` vai de **10 a 20** (validado na API). Fonte da verdade
  no backend: `custo_do_time()` em `models.py`.
- **Chave PIX:** fica só no `.env` (`VITE_PIX_CHAVE`), não neste arquivo — o
  valor foi tirado daqui em 2026-11-12, quando o `CLAUDE.md` passou a ser
  versionado num repositório público. Sem QR code do banco. **Não commitar no
  repositório**, que é público — vai em variável de ambiente.
- **Backend será fechado:** decidido aplicar `usuario_atual`/`exige_editor`
  em todas as rotas, não só nas novas. Hoje só `/auth/me` valida token.

Status: **feature completa** (backend, presença e cadastro). Falta só o
usuário validar o fluxo logado de ponta a ponta.

Cadastro: `POST /auth/cadastro` (rota pública) + tela `/cadastro`. Recusa
email fora do elenco (403) e jogador que já tem conta (409) **antes** de criar
qualquer conta no Supabase; ao criar, grava `jogadores.perfil_id`. Se o
projeto exigir confirmação de email, a tela mostra o aviso em vez de logar.
`RootComponent` não renderiza sidebar/header em `/login` nem `/cadastro`.

Frontend entregue: `components/ConfirmarPresenca.tsx` (modal em 3 passos +
tag `PresenceBadge`), campo Email no cadastro de jogador, vagas e valores no
formulário de partida com prévia do rateio, botão "Confirmar presença" nos
cards agendados, contador `confirmados / vagas`, lista de presença com baixa
de pagamento (editor) e botão de promover da espera.

**Gestão da presença pelo editor (2026-08-11):** na lista de presença (dentro
do editar/cadastrar partida), o editor ganhou três ações além da baixa de
pagamento — todas atrás de `podeEditar`, sem efeito nenhum pra visualizador:
- **Mudar a posição:** mesmo padrão de seletor já usado na tabela de
  estatísticas (`Select` com `Badge` dentro de cada `SelectItem`); só aparece
  se o jogador tiver mais de uma posição cadastrada.
- **Cancelar** (ícone `X`): marca `status = "ausente"` — mesmo efeito de o
  jogador reabrir a confirmação e escolher "Não vou". Reaproveita o endpoint
  de status que já existia pra promover da espera (por isso o mutation foi
  renomeado de `promover` pra `mudarStatus`).
- **Retirar da lista** (ícone `Trash2` + `AlertDialog` de confirmação): apaga
  o registro de presença por completo — novo endpoint
  `DELETE /partidas/{id}/presenca/{jogador_id}`. Diferente de "cancelar": some
  da lista, e só volta se o jogador confirmar de novo pelo próprio card.

Endpoint novo `PATCH .../presenca/{jogador_id}/posicao` valida que a posição
enviada está entre as cadastradas no perfil do jogador (mesma regra do
autoatendimento). `atualizar_status` agora zera `posicao` sempre que o status
vira `"ausente"`, pra não deixar uma tag de posição pendurada num "Não vai".

**Confirmar em nome de alguém (2026-08-11):** as ações acima só valem pra
presença que já existe. Faltava o caso de alguém que avisa por fora do app
(ligação, WhatsApp) ou não tem conta — pedido explícito do usuário. Endpoint
novo `POST /partidas/{id}/presenca/{jogador_id}` (`exige_editor`, diferente do
`POST /partidas/{id}/presenca` de autoatendimento, que resolve o jogador pela
sessão): recebe só a posição, sempre tenta confirmar (caindo pra fila de
espera se lotar as vagas de linha, mesma regra do autoatendimento) e grava
`termos_aceitos = True` automaticamente — o editor está assumindo a
responsabilidade por aquela entrada, não faz sentido pedir pro jogador clicar
num checkbox que ele nem vai ver.

No frontend, dentro da "Lista de presença", um formulário compacto (visível só
pra editor, e só se sobrar alguém sem presença registrada): `Select` de
jogador ainda sem presença → `Select` de posição (pré-selecionada a principal,
só as posições daquele jogador) → botão "Confirmar". `jogadoresSemPresenca`
é `activePlayers` menos quem já tem qualquer linha na tabela `presenca`
daquela partida (independente do status).

**Sobre testar isso no navegador:** com a API fechada (ver 5.1 acima), não dá
pra ver a lista de presença renderizada de verdade sem login — validei via
`openapi.json` que as rotas existem e exigem token (401 sem Authorization),
Pydantic aceitando/rejeitando os payloads certos, e `tsc` limpo. O clique de
verdade fica para o usuário validar.

**Fusão de presença + estatísticas numa lista só (2026-08-11):** decisão do
usuário — em vez de duas seções separadas ("Lista de presença" e
"Estatísticas dos jogadores"), agora é **uma tabela só**, chamada "Jogadores",
agrupada por setor do campo como a tabela de estatísticas já era. Mudanças
combinadas, todas só frontend (nenhum endpoint novo — reaproveita tudo que já
existia):

- **Estatísticas só aparecem com a partida "Realizada".** Antes disso, a
  tabela mostra jogador, posição, confirmação e pagamento — sem as colunas de
  minutos/gols/cartões/etc, que não fazem sentido pra um jogo que ainda não
  aconteceu.
- **A lista mostra confirmado + espera + ausente juntos** (antes eram dois
  filtros: presença mostrava os três, estatística só confirmado). Ausente
  aparece com posição "—" e um controle de **reverter**: `Select` de posição
  + botão (ícone `UserCheck`) que chama o mesmo `adicionarPresenca` usado pra
  "confirmar em nome de alguém" — reconfirma sem endpoint novo, já que é um
  upsert. Pedido explícito do usuário ("a opção dele não ir deve poder ser
  revertida"); antes não existia jeito de desfazer um "Não vou" marcado pelo
  editor.
- **Colunas de estatística só entram na conta de quem confirmou de verdade**
  (`jogadoresComEstatisticas`, novo — filtra por `status === "confirmado"`
  quando há presença; sem presença nenhuma, modo legado, todo mundo entra,
  igual sempre foi). Isso importa pro `save`: sem esse filtro, `rows` teria
  entrada pra espera/ausente e o `upsertMatchStats` gravaria estatística de
  quem não jogou.
- Novo `presencaPorJogador` (Map de `player_id` → presença) substitui as
  buscas repetidas em `(presences ?? []).find(...)` dentro do render.

**Cuidado ao reescrever blocos grandes de JSX por script:** troquei ~270
linhas deste arquivo via Python (`splitlines` + slice + `write_text`) em vez
de `Edit`, pra não arriscar erro de transcrição num bloco desse tamanho.
Isso converteu o arquivo inteiro de LF pra CRLF (o `write_text` do Python no
Windows usa `os.linesep` na escrita, mesmo tendo lido em modo universal), e
só apareceu depois, no `eslint` — o `tsc` não acusa nada sobre isso. Corrigido
normalizando de volta pra LF (`data.replace(b"\r\n", b"\n")`) e rodando
`eslint --fix` pra indentação. **Rodar `eslint`, não só `tsc`, depois de
qualquer edição que passe por fora do `Edit` tool.**

Chave PIX vive em `VITE_PIX_CHAVE` (+ `_BANCO`, `_TITULAR`, `_CIDADE`) no
`.env`, que é gitignorado. **Precisa ser cadastrada no Vercel** ou a tela de
sucesso mostra "chave não configurada".

**QR Code e copia-e-cola (2026-08-08):** gerados na hora pelo app
(`src/lib/pix.ts`), não são imagem anexada em lugar nenhum — o QR estático do
banco não carrega valor, e o valor muda por partida. Implementação própria do
BR Code (padrão EMV/Banco Central): TLV + CRC16. **Validada byte a byte**
contra um código real do banco que o usuário colou no chat (mesma chave, nome,
cidade, sem campo de valor) — o CRC16 calculado bateu exatamente
(`/tmp/testpix.js`, não commitado). Usa `qrcode.react` (zero dependências
transitivas) para desenhar o SVG a partir do código gerado.

> **Mudou a forma de testar:** agora `/jogadores`, `/partidas` e
> `/estatisticas` exigem login válido na API. Para validar tela com dado real
> é preciso login de verdade (ou o modo local, ver 5.10); não há credencial
> de produção disponível e não se pede senha ao usuário.

## 5.2 Cadastro autoatendimento e permissão de dono (2026-08-15)

Redesenho do fluxo de login/cadastro, decidido com o usuário: antes disso, só
quem já tinha sido pré-cadastrado por um editor (com email) conseguia criar
conta. Agora o cadastro é aberto — o vínculo com um pré-cadastro, quando
existe, é oferecido como revisão, não como pré-requisito.

**Fluxo novo:**
1. `/cadastro` pede **nome, telefone, email e senha** (antes só email/senha).
2. `POST /auth/cadastro` cria a conta e procura, entre os jogadores **sem
   `perfil_id`**, algum com o mesmo email OU telefone (mesmo critério de
   `jogador_da_conta()` em `presenca.py`). Se achar, vincula `perfil_id` na
   hora — mas **não pula direto pro dashboard**: o front sempre manda pra
   `/meu-jogador`.
3. `/meu-jogador` (nova rota) é **uma tela só** pra criar ou revisar o
   próprio jogador — o modo é decidido pelo próprio `GET /jogadores/meu`
   (200 = já existe, formulário pré-preenchido pra revisão; 404 = formulário
   em branco pra criar do zero). Isso resolve o pedido do usuário de mostrar
   "identificamos um jogador vinculado ao seu email, confira se está certo"
   sem precisar de uma tela dedicada só pra isso — é a mesma tela de
   edição, só com o banner de contexto quando já havia um jogador.
4. Sem match no passo 2, a pessoa cai no formulário em branco e cria o
   próprio jogador via `POST /jogadores/meu` (autoatendimento, não passa
   pelo `exige_editor`).
5. Login (`/login`) também checa `GET /jogadores/meu` depois de autenticar:
   se a conta não tem jogador vinculado (ex.: fechou a aba no meio do
   cadastro, ou confirmação de email pendente na hora), redireciona pra
   `/meu-jogador` em vez do dashboard.

**Permissão de dono (terceiro nível, além de editor/visualizador):**
`PATCH /jogadores/{id}` agora aceita `Depends(usuario_atual)` em vez de
`exige_editor` — quem não é editor só edita o jogador cujo `perfil_id` bate
com o próprio `usuario.id` (senão 403), e mesmo assim o campo `ativo` é
removido do payload antes de gravar (decisão do usuário: dono só edita,
nunca desativa/exclui o próprio cadastro — isso é gestão de elenco, fica
com o editor). `DELETE` continua **só editor**, sem exceção. Fora isso, o
resto do app permanece igual ao visualizador de hoje (leitura livre,
autoconfirmação de presença já funcionava independente de papel).

**Detalhes de implementação:**
- `POST /jogadores/meu` força `email = usuario["email"]` e `ativo = True`
  no servidor, ignorando o que vier no corpo — evita alguém criar um
  jogador com email diferente da própria conta. Por isso, em
  `meu-jogador.tsx`, o campo Email é **somente leitura** (mostra o email da
  conta, não o que veio de `JogadorApi`).
- `GET /jogadores/meu` e `POST /jogadores/meu` foram registrados **antes**
  de `GET/DELETE /jogadores/{jogador_id}` no router — mesma pegadinha de
  sempre com rotas dinâmicas do FastAPI (`/meu` seria capturado por
  `/{jogador_id}` se viesse depois). Confirmado com `curl` direto (token
  inválido bateu no handler de `/meu`, não num erro de parse de UUID).
- Nenhuma migração nova: `email`, `perfil_id` e `telefone` (com os índices
  únicos `idx_jogadores_email`/`idx_jogadores_perfil`) já existiam desde
  `migration_004_presenca.sql`. O índice único de email já garante que o
  `POST /jogadores/meu` nunca colide — se o email já estivesse em algum
  jogador (reivindicado ou não), o passo 2 já teria encontrado o match.
- Em `jogadores.tsx`, o "card que é meu" (pra mostrar o lápis de
  autoedição em vez do lápis+lixeira de editor) é resolvido via
  `GET /jogadores/meu` (`player.id === meuJogador?.id`), **não** por
  comparação de email — um vínculo feito por telefone pode deixar o email
  do jogador diferente do da conta, então comparar por id é o único jeito
  confiável.
- `api.ts`: o erro lançado por `request()` agora carrega `.status` (além da
  mensagem) — necessário pra `fetchMeuJogador()` diferenciar "404 (sem
  jogador ainda, é esperado)" de um erro de verdade sem duplicar a lógica
  de fetch.

**Nome/telefone repassados do cadastro pra `/meu-jogador` (mesmo dia):**
pedido do usuário — o que a pessoa digita em nome/telefone no `/cadastro`
deve pré-preencher a tela de criação do jogador, do mesmo jeito automático
que o email já fazia (email vem de graça porque é campo nativo da conta
Supabase). Pra nome/telefone não existir esse atalho, então:
- `criar_conta()` (`backend/auth.py`) manda `nome`/`telefone` como
  `user_metadata` no `POST /auth/v1/signup` do Supabase — não em nenhuma
  tabela própria, já que ainda não existe jogador pra guardar isso.
- `usuario_atual()` e `_formatar_sessao()` (login/cadastro/refresh) leem
  esse metadata de volta e expõem `usuario.nome`/`usuario.telefone` no
  objeto de sessão do front. Isso funciona **mesmo com confirmação de email
  pendente**: a pessoa fecha a aba, confirma o link, loga depois — o
  metadata some junto do usuário no Supabase Auth, não da sessão local, então
  volta certinho no login.
- Efeito colateral bom: `usuario["telefone"]` em `auth.py` já era usado por
  `jogador_da_conta()` (`presenca.py`) como critério de match, mas como
  vinha só do campo nativo `phone` do Supabase (auth por SMS, que este app
  não usa), estava **sempre vazio** na prática — esse match por telefone era
  código morto. Com o metadata alimentando o mesmo campo, o match por
  telefone em `jogador_da_conta()` passa a funcionar de verdade.
- `frontend/src/lib/auth.ts`: `Usuario` ganhou `nome`/`telefone` (nullable).
  `meu-jogador.tsx` pré-preenche nome/telefone com esses valores só no modo
  criação (sem jogador ainda); no modo revisão prevalece o que já está
  salvo no jogador, como antes.

**Acesso a `/meu-jogador` pela sidebar (mesmo dia):** não é um item separado
em "Navegação" — o bloco do rodapé que já mostrava o usuário logado
(`AppSidebar.tsx`) virou um `Link` para `/meu-jogador`. Pedido do usuário: o
acesso ao próprio cadastro fica junto de onde a pessoa já vê quem está
logada, não misturado com Estatísticas/Jogadores/Partidas.

**Nome exibido na sidebar (correção no mesmo dia):** a primeira versão usava
`usuario.nome` (metadata da conta, capturado uma vez no `/cadastro`). O
usuário apontou que devia ser "o nome escolhido" — e o nome que realmente
vale é o do **cadastro de jogador** (`jogadores.nome`, editável a qualquer
momento em `/meu-jogador`), não o metadata congelado do cadastro inicial, que
fica desatualizado se a pessoa mudar o nome depois. `AppSidebar.tsx` agora
busca `fetchMeuJogador()` (mesma query key `["meu-jogador"]` usada em
`jogadores.tsx`/`meu-jogador.tsx`, então o cache já vem quente na maioria dos
casos) e usa nessa ordem: nome do jogador → `usuario.nome` (metadata, só
existe um instante antes de o jogador ser criado) → email (fallback final,
conta sem jogador vinculado nenhum).

**Botão Salvar de `/meu-jogador` só habilita com mudança de verdade (mesmo
dia):** pedido do usuário — abrir a tela e clicar em Salvar sem alterar nada
não deveria fazer nada (nem visualmente sugerir que dá pra clicar). Guarda um
`initialForm` (o mesmo objeto usado pra pré-preencher `form`) e compara com
`JSON.stringify` a cada render; o botão usa `disabled={save.isPending ||
!isDirty}` — o próprio `Button` do shadcn já cuida do visual "inativo" via
`disabled`. Depois de salvar com sucesso, `initialForm` é realinhado com o
`form` recém-salvo (`setInitialForm(form)` no `onSuccess`); sem isso o botão
ficaria "sujo" pra sempre depois do primeiro save, já que invalidar a query
não repete o pré-preenchimento (`initialized` já é `true`).

**Limitação conhecida, não implementada:** se o match automático por
email/telefone for falso-positivo (raro, mas telefone não tem índice único
no banco — duplicidade era possível antes disso também), não há um "não sou
eu, criar do zero" na tela de revisão. Precisaria de um editor corrigir via
SQL. Não foi pedido; ficou de fora pra não inflar o escopo.

**Como foi validado:** eu evitei submeter o `/cadastro` de verdade (sem
projeto de teste no Supabase, criaria conta real) e me limitei a `tsc`/
`eslint` limpos, `curl` direto confirmando rota/validação, e estados sem
sessão. O usuário testou o resto ao vivo, direto no ambiente local: cadastro
de verdade (confirmação de email chegou certinho), criação do próprio
jogador (`POST /jogadores/meu` → 201) e login logo em seguida
(`GET /jogadores/meu` → 200) — confirmado pelos logs do Uvicorn. **Ainda não
testado:** o caminho de match por email/telefone pré-cadastrado (a tela de
revisão em `/meu-jogador` com o banner "este é o jogador vinculado...").

## 5.3 Rótulos de papel: "Administrador" e "Usuário" (2026-08-15)

Só troca de texto na tela — pedido explícito de escopo "isso tudo no
frontend". O valor interno do `papel` (`"editor"` / `"visualizador"`)
continua igual no banco, no backend e nas comparações do front
(`usuario?.papel === "editor"` em `jogadores.tsx`/`partidas.tsx` não mudou).

`PAPEL_LABELS` (novo, em `frontend/src/lib/auth.ts`) mapeia
`editor → "Administrador"` e `visualizador → "Usuário"`. Único lugar que
mostrava o valor cru pro usuário era `AppSidebar.tsx` (`{usuario.papel}`,
com `capitalize` — removido, os rótulos novos já vêm com a caixa certa).
Se um rótulo de papel aparecer em alguma tela nova, usar `PAPEL_LABELS`, não
`usuario.papel` direto.

## 5.4 Email de confirmação de cadastro (2026-08-15)

O Supabase só deixa editar o template de email (`Confirm signup` etc.) depois
de ligar SMTP customizado — sem isso ele usa o remetente/template padrão em
inglês. Sem domínio próprio, o caminho combinado foi **Gmail SMTP** (senha de
app, não a senha normal da conta): `smtp.gmail.com`, porta 587, usuário e
"sender email" sendo o mesmo Gmail. Isso é configuração do painel do
Supabase, não do repositório — nenhum arquivo do projeto guarda essas
credenciais.

O HTML do template (branding dourado/roxo do app, com botão
`{{ .ConfirmationURL }}`) e o passo a passo completo foram entregues como
artifact, não como arquivo no repo — não commitado em lugar nenhum. Se
precisar mexer de novo no template ou lembrar os campos do SMTP, pedir pro
usuário o link do artifact ou regerar a partir desta seção.

## 5.5 Número da camisa único entre ativos (2026-08-17)

Pedido do usuário, com um requisito de processo explícito: escrever o teste
unitário **antes** de implementar e mandar o resultado (vermelho) pra
aprovação antes de mexer em código de verdade. Primeira vez que o projeto
ganha um test runner de verdade — não havia `pytest` nem pasta `tests/` até
aqui (só os testes manuais de sempre, `node -e`/`python -c`).

**Setup de teste (novo):** `backend/requirements-dev.txt` (`-r
requirements.txt` + `pytest==8.3.4`, instalado na venv já existente) e
`backend/tests/test_models.py`. Rodar com:
```
cd backend && ./venv/Scripts/python.exe -m pytest tests/ -v
```

**Regra de negócio, decidida com o usuário:** número de camisa é único só
entre jogadores **ativos**. Jogador inativo não segura o número — ele é
**zerado automaticamente** no momento em que o jogador é desativado (pedido
explícito: "não mostrar o número da camisa dele", o front já resolve isso
sozinho porque `PlayerCard` já renderizava `shirt_number ?? "–"`, não precisou
mexer lá).

**`numero_camisa_disponivel()`** (nova, em `backend/models.py`, mesmo padrão
de função pura que `custo_do_time()`): recebe a lista de jogadores (dicts) já
carregada, o número candidato e opcionalmente o id de quem está sendo
editado (pra não conflitar consigo mesmo). `None` sempre disponível. 7 casos
cobertos em `tests/test_models.py`.

**Onde é chamada** (`backend/routers/jogadores.py`, helper `_checar_numero_camisa`,
409 se ocupado):
- `POST /jogadores/` (editor)
- `POST /jogadores/meu` (autoatendimento)
- `PATCH /jogadores/{id}` — só quando `numero_camisa` está de fato mudando no
  payload. Se o payload estiver **desativando** o jogador (`ativo: false`),
  a checagem é pulada e `numero_camisa` é forçado pra `None` em vez disso —
  precedência da desativação sobre qualquer número que tenha vindo junto no
  mesmo request (o dialog do admin sempre manda o objeto inteiro, então
  `ativo` e `numero_camisa` chegam juntos ao desativar alguém).

**Frontend: nenhuma mudança necessária.** O 409 já aparece automaticamente —
tanto `jogadores.tsx` quanto `meu-jogador.tsx` já tinham
`onError: (e) => toast.error("Erro ao salvar: " + e.message)` antes disso.

**SQL entregue** (`database/migration_005_numero_camisa_unico.sql`): índice
único parcial (`where ativo = true`) — rede de segurança contra corrida de
concorrência (dois `PATCH` simultâneos passando pela checagem da API ao
mesmo tempo), não a fonte principal de verdade (essa é a API, que devolve
mensagem amigável; o índice sozinho devolveria erro cru do Postgres).
**Antes de aplicar**, achei 2 jogadores ativos com número 0 no banco real
(um deles era resto de uma conta de teste anterior) — a migração teria falhado (não dá pra criar índice único em cima
de dado que já viola a unicidade). Reportei e o usuário corrigiu direto no
banco antes de eu confirmar a migração.

**Ajuste em `.claude/launch.json` (mesmo dia, sem relação direta com a
feature):** ao instalar o pytest na venv, o `--reload` do Uvicorn watchou a
pasta `venv/` inteira e disparou um reload gigante (centenas de arquivos)
só por causa do `pip install`. Adicionado `--reload-exclude venv/*` e
`--reload-exclude .pytest_cache/*` na config do backend. Não precisa reiniciar
servidor já rodando pra isso valer — só no próximo boot.

## 5.6 Punições de jogador, admin-only (2026-08-17)

Pedido do usuário, decidido em duas rodadas de perguntas antes de implementar:

1. A punição **bloqueia de verdade** a confirmação de presença (não é só uma
   anotação informativa) — decisão do usuário, mais robusta que o padrão que
   eu tinha sugerido.
2. Punição por número de jogos **desconta automaticamente** 1 a cada partida
   marcada como "realizada", mas o **admin pode reverter** o desconto.
3. Quando o jogador é barrado, a mensagem **explica o motivo e o prazo**
   (pedido explícito do usuário, ao contrário do que eu tinha sugerido —
   "genérico, sem contexto"). A punição continua **invisível em qualquer
   outro lugar do app**: não aparece na lista de jogadores, no perfil, em
   lugar nenhum — só quando o próprio jogador tenta confirmar presença
   enquanto ela vale, e só pro admin, na tela dedicada.

**Modelagem (tabela nova `punicoes`, `database/migration_006_punicoes.sql`):**
`jogador_id`, `motivo`, `tipo` (`dias` | `jogos`), e dependendo do tipo:
`termina_em` (data) OU `jogos_totais` + `jogos_cumpridos` (contador). "Ativa"
**nunca é gravado** — é sempre calculado na hora por `punicao_ativa()`
(`backend/models.py`, testada em `tests/test_models.py`: 6 casos, prazo
futuro/hoje/passado e jogos incompletos/completos/além do total). É esse
cálculo dinâmico que permite o admin "reverter" o desconto automático — basta
editar `jogos_cumpridos` pra trás e a punição volta a ficar ativa sozinha.

**Backend:**
- `routers/punicoes.py` (novo, prefixo `/jogadores`, registrado depois de
  `jogadores.router` no `main.py` — mesmo padrão de sub-rota que
  `presenca.py` já usa com `/partidas`). **Toda rota exige `exige_editor`**,
  inclusive o `GET` — diferente de todo o resto do app, aqui nem leitura é
  liberada pra quem não é editor. É isso que garante a invisibilidade pro
  jogador comum.
- `avancar_punicoes_por_jogos()` mora em `punicoes.py` (não em `partidas.py`)
  e é importada por `routers/partidas.py`, chamada em `atualizar_partida()`
  só quando o `status` está **virando** "realizada" (comparado com o status
  atual antes do update) — evita descontar de novo se a partida já realizada
  for editada de novo (ex: correção de placar).
- `routers/presenca.py`: `confirmar_presenca()` ganhou a checagem antes dos
  outros `if` (termos aceitos, posição escolhida) — se `vai_jogar` e existe
  punição ativa pro jogador, 403 com mensagem montada em `_mensagem_punicao()`
  (motivo + prazo formatado). Só bloqueia `confirmado`/`espera`; marcar
  "não vou" continua livre. `confirmar_presenca_editor` (o editor confirma em
  nome de alguém que avisou por fora) **não é bloqueado** — o editor já tem
  visão e controle total sobre as punições, faz sentido poder abrir uma
  exceção manual sem precisar apagar a punição primeiro.

**Frontend:** `PunicoesDialog.tsx` (novo componente), aberto por um ícone
novo (`ShieldAlert`) no card do jogador em `jogadores.tsx`, visível só pra
`podeEditar`. Lista punições com badge Ativa/Encerrada, formulário de criação
(motivo + tipo + prazo ou nº de jogos), exclusão com confirmação, e um
stepper +/- só nas de tipo "jogos" pra ajustar `jogos_cumpridos` — é o
mecanismo de reverter o desconto automático que o usuário pediu.
`ConfirmarPresenca.tsx` não precisou de nenhuma mudança: o erro 403 com a
mensagem completa já aparece via `onError: (e) => toast.error(e.message)`
que já existia.

**Ajuste revertido no mesmo dia:** tentei excluir `venv/` do watch do
`--reload` do Uvicorn (`--reload-exclude venv/*` em `.claude/launch.json`,
pra resolver o mesmo problema de reload gigante da seção 5.5) — quebrou o
boot (`Error: Got unexpected extra arguments`, o glob `venv/*` sendo expandido
antes de chegar no uvicorn nesse ambiente Windows). Revertido pro `--reload`
simples. **Não tentar de novo com esse padrão de glob** sem investigar por
que a expansão está acontecendo antes do uvicorn receber o argumento.

## 5.7 Lesões de jogador, autoatendimento e visível a todos (2026-08-17)

Pedido do usuário, deliberadamente o oposto de punição (5.6) em quase todo
eixo de design — perguntei de novo antes de implementar, e o usuário seguiu
as três recomendações:

1. **Visível pra todo mundo** (não só admin) — vira uma tag "Machucado" no
   card do jogador em `/jogadores`, vista por qualquer conta logada.
2. **"Até o próximo jogo" trava numa partida específica** no momento do
   registro (a próxima com `status = "agendada"`), não fica "sempre a
   próxima, seja qual for" — previsível, e se some sozinha quando essa
   partida deixa de estar agendada (aconteceu ou foi cancelada).
3. **Bloqueia confirmar presença também**, igual punição — mas aqui a
   mensagem **pode contar o motivo e o prazo** sem problema, porque foi o
   próprio jogador que registrou (diferente da punição, que é imposta pelo
   admin e por isso fica sem contexto pro jogador barrado).

**Modelagem (tabela nova `lesoes`, `database/migration_007_lesoes.sql`):**
`jogador_id`, `motivo`, `tipo` (`proximo_jogo` | `data`), e dependendo do
tipo: `partida_id` (travada no registro) OU `termina_em` (data). Mesma
filosofia de punição: "ativa" nunca é gravado, sempre calculado por
`lesao_ativa()` (`backend/models.py`, 6 casos testados em
`tests/test_models.py`) — mas aqui a função **não é totalmente pura**: pro
tipo "proximo_jogo" ela precisa do status atual da partida travada, passado
por quem chama (`status_partida_travada`), já que isso vive numa tabela
diferente e pode mudar (partida sai de "agendada" quando acontece ou é
cancelada) sem a lesão em si ser tocada.

**Backend:**
- `routers/lesoes.py` (novo) — **dois routers no mesmo arquivo**: um com
  prefixo `/jogadores` (rotas aninhadas `/jogadores/{id}/lesoes`, mesmo
  padrão de `punicoes.py`) e outro com prefixo `/lesoes` só pra
  `GET /lesoes/ativas` — agrega as lesões ativas do elenco inteiro numa
  chamada só, pra pintar a tag na lista sem N+1 (uma requisição por
  jogador). Os dois são registrados separadamente no `main.py`
  (`lesoes.router` e `lesoes.router_ativas`).
- Permissão: **leitura aberta** a qualquer `usuario_atual` (diferente de
  punição). Escrita (criar/editar/excluir) é dono-ou-editor —
  `_garantir_dono_ou_editor()` reaproveita exatamente a mesma checagem de
  `perfil_id` que `atualizar_jogador()` em `jogadores.py` já usa pra
  autoedição.
- Só pode existir **uma lesão ativa por vez** por jogador — `POST` rejeita
  com 409 se já existe uma ativa (precisa encerrar/remover a atual antes).
  Pro tipo "próximo jogo", se não houver nenhuma partida "agendada" no
  momento do registro, rejeita com 400 (não tem o que travar).
- `routers/presenca.py`: `confirmar_presenca()` ganhou uma segunda checagem
  (depois da de punição) — `_lesao_que_bloqueia(jogador_id, partida)` recebe
  a **partida sendo confirmada**, não só o jogador, porque o escopo do
  bloqueio é diferente por tipo: "próximo jogo" só bloqueia a partida exata
  travada; "até uma data" bloqueia qualquer partida cuja data caia dentro do
  prazo. Mensagem (`_mensagem_lesao`) inclui motivo e prazo, sem ressalva —
  ao contrário de punição, aqui não tem nada a esconder do próprio jogador.
- **Nenhuma mudança em `partidas.py`**: diferente do desconto automático de
  punição por jogos (que precisa mexer um contador gravado), lesão tipo
  "próximo jogo" só olha o status *atual* da partida travada — não tem
  nenhum campo pra atualizar quando a partida muda de status, então não
  precisa de hook nenhum lá.

**Frontend:**
- `LesaoDialog.tsx` (novo, espelha `PunicoesDialog.tsx`) — gestão pelo admin,
  ícone `HeartPulse` no card do jogador em `jogadores.tsx`, ao lado do de
  punições.
- `/meu-jogador` ganhou uma seção própria (inline, não é dialog — a página já
  é autoatendimento) pra registrar/ver/encerrar a própria lesão. Reaproveita
  `fetchActiveInjuries()` (o mesmo endpoint agregado da lista) filtrado pelo
  próprio `player_id`, em vez de duplicar a lógica de "essa lesão tipo
  próximo-jogo ainda vale" no frontend — essa conta já foi feita no backend.
  "Marcar como recuperado" é um `DELETE` (sem estado de histórico "encerrada
  manualmente" separado — mesma simplificação de punição).
- `jogadores.tsx`: badge "Machucado" (`variant="destructive"`) no card,
  visível a **qualquer usuário logado**, alimentado por
  `fetchActiveInjuries()` — sem tocar em `podeEditar`, é a única tag nova
  desse tipo que aparece pra visualizador também.
- **Motivo e prazo visíveis a todos (2026-08-17, mesmo dia):** pedido do
  usuário — a tag "Machucado" sozinha não bastava, o resto do elenco
  também deve ver o motivo e até quando (ou "só o próximo jogo"). O backend
  já permitia isso desde o início (`GET /jogadores/{id}/lesoes` e
  `/lesoes/ativas` só exigem `usuario_atual`, nunca `exige_editor`) — só
  faltava a UI expor. `PlayersPage` trocou `injuredIds` (um `Set<string>`)
  por `injuriesByPlayer` (`Map<string, Injury>`), e o `PlayerCard` ganhou uma
  linha de texto com `motivo — até DD/MM/AAAA` (ou "só o próximo jogo"),
  visível a qualquer um. **Editar continua só admin** — o ícone `HeartPulse`
  que abre o `LesaoDialog` de gestão segue atrás de `podeEditar`, nada mudou
  aí; só a leitura no card ficou mais completa.
- **Tag virou ícone, e "Machucado" virou "Lesionado" (mesmo dia, ajustes
  finais de UX):** o texto solto no card ("Machucado — motivo — até data")
  ficou apertado demais no card de 256px e duplicava a palavra quando o
  motivo digitado também dizia "machucado". Trocado por um ícone circular
  vermelho (`HeartPulse`, mesmo ícone do botão de admin) ao lado das tags de
  posição — motivo e prazo só aparecem num `Popover` ao clicar (usa
  `PopoverTrigger asChild` em volta de um `<button>` nativo, não do `Badge`
  direto, porque `Badge` não usa `forwardRef` e quebraria o posicionamento
  do Radix). Rótulo em todo lugar (tooltip do ícone, cabeçalho do popover)
  passou de "Machucado" pra "Lesionado".

**Limitação conhecida, não implementada:** o card de lesão tipo "próximo
jogo" não mostra qual partida é (adversário/data) — só "até a próxima
partida agendada", genérico. Buscar os detalhes da partida travada
adicionaria uma chamada extra por lesão; não foi pedido, ficou de fora pra
não inflar o escopo.

**Como foi validado:** mesma limitação de sempre — sem login de verdade,
validado por `tsc`/`eslint`/`pytest` (19 casos, incluindo os 6 novos de
`lesao_ativa`) limpos, e `curl` confirmando que as rotas novas resolvem
(`/lesoes/ativas` e `/jogadores/{id}/lesoes`) com 401 pra token inválido.
Fluxo completo (registrar, ver a tag no elenco, tentar confirmar presença e
ser bloqueado com a mensagem certa, marcar como recuperado) fica para o
usuário validar.

## 5.8 Horário do jogo e previsão do tempo (2026-08-19)

Pedido do usuário: cada partida passa a ter um horário, e a previsão do
tempo pra Curitiba naquele horário fica anexada a ela. Decidido com o
usuário antes de implementar:

1. **Provedor: Open-Meteo**, sem chave de API — mesma filosofia de evitar
   dependência paga/cadastro externo que já guiou o PIX local e o Gmail SMTP.
2. **Busca automática ao criar/editar** a partida (se a data mudou e ainda
   está dentro da janela de previsão, ~16 dias) **+ botão de recarregar**
   pro admin. **Não** implementei recarga automática a cada visita à tela —
   `/partidas` é vista por qualquer usuário logado, não só admin, e recarregar
   a cada acesso bateria na API externa à toa pra todo mundo que abrisse a
   tela. O botão resolve o mesmo problema sem esse desperdício; é trivial
   adicionar auto-refresh depois se ainda fizer falta.
3. **`horario` obrigatório só em partida nova** — mesmo padrão de
   telefone/número da camisa: campo novo obrigatório vai no `Create`, nunca
   no modelo base/leitura, senão partidas antigas sem horário quebrariam a
   listagem.
4. **Clima congela após a partida virar "realizada"** — nem a busca
   automática nem o botão de recarregar mexem mais nela; fica salvo o
   último dado buscado antes do jogo acontecer.
5. **Indisponível vira um badge muted com ícone de nuvem cortada** — só
   aparece quando a partida tem horário mas ainda não tem clima salvo
   (distante demais da janela de previsão, ou a chamada externa falhou).

**Modelagem:** `horario time null` e `clima jsonb null` em `partidas`
(`database/migration_008_horario_clima.sql`). `clima` guarda o retorno bruto
da Open-Meteo (temperatura, condição, chance de chuva, vento, quando foi
buscado) sem normalizar em colunas — é sempre lido/escrito como bloco único,
nunca filtrado por sub-campo.

**`backend/clima.py`** (novo módulo, fora de `routers/` — não é uma rota,
é integração externa reutilizável): `buscar_clima(data, horario)` chama a
Open-Meteo e devolve um dict ou `None` (nunca levanta — clima é best-effort,
não pode impedir salvar uma partida). Arredonda o horário pra hora cheia
mais próxima (`hora_mais_proxima()`, testada) porque a API só dá dados de
hora em hora. Tradução de código de tempo (WMO) pra descrição em português
em `WEATHER_CODES`. Testado ao vivo contra a API real antes de integrar
(amanhã 19:30 → arredonda pra 20h, retorna dado; daqui 60 dias → `None`),
além de 7 testes unitários das funções puras em `tests/test_clima.py`.

**`routers/partidas.py`:**
- `criar_partida`: busca clima antes de inserir, só se `status != "realizada"`.
- `atualizar_partida`: só refaz a busca se `data` ou `horario` estiverem
  de fato no payload desta edição — não bate na API à toa por causa de
  placar/observações mudando. Também respeita o congelamento pós-"realizada".
- `POST /partidas/{id}/clima` (novo): botão de recarregar. Rejeita com 400
  se a partida já foi realizada (clima congelado) ou não tem horário, e 422
  se a previsão ainda não estiver disponível pra essa data.

**Frontend:** campo "Horário" (`input type="time"`, nativo — sem componente
custom, diferente do `DatePicker`/`NumberInput`) ao lado da Data no
formulário, obrigatório com `*` só quando `!editing`. Card da partida mostra
horário junto da data, e uma linha de clima abaixo dos badges de
local/mando/tipo: badge azul-céu com temperatura+condição+chuva quando
disponível, badge muted "Clima indisponível" quando não, e o botão de
recarregar (só `podeEditar`).

**Clima real pra partida passada (2026-08-19, mesmo dia):** o usuário
questionou o design original — "temperatura não é o clima que foi naquele
dia e horário?" — apontando que congelar a última previsão numa partida já
realizada não fazia sentido quando dá pra buscar o que **realmente**
ocorreu. Testei os dois endpoints da Open-Meteo antes de mudar:
- O endpoint de previsão (`/v1/forecast`, o mesmo já usado) também devolve
  dado observado/reanalisado pra até ~93 dias atrás, se `start_date`/
  `end_date` forem no passado.
- Endpoint dedicado de arquivo histórico (`archive-api.open-meteo.com/v1/archive`,
  dados ERA5) cobre datas mais antigas, desde 1940.

`buscar_clima()` (`backend/clima.py`) decide sozinho pela data: futuro →
previsão (`_buscar_previsao`, com `chance_chuva` em %); passado →
`_buscar_historico`, que tenta o endpoint de previsão primeiro e cai pro
arquivo se a data for antiga demais, com `chuva_mm` (medido) em vez de
chance — "% de chance de chuva" não faz sentido pra algo que já aconteceu.
`Clima` (`models.py`) ganhou `chuva_mm` e `fonte` (`"previsao"` |
`"historico"`), pra front e API saberem qual dos dois campos de chuva olhar.

Isso também mudou o "congelamento": em vez de nunca mais tocar no clima
depois de "realizada", `atualizar_partida()` agora **busca o clima de
verdade automaticamente no momento em que a partida vira "realizada"**
(além de continuar buscando quando `data`/`horario` mudam) — substitui a
previsão antiga por um snapshot real assim que possível. O botão manual
(`POST /partidas/{id}/clima`) também deixou de rejeitar partida já
realizada — serve pra tentar de novo se a busca automática não achou dado
ainda (partida muito recente, o histórico da Open-Meteo pode ter um
pequeno atraso).

Extraí `indice_da_hora()` (antes inline em `buscar_clima`) como função pura
testável, usada tanto por `_buscar_previsao` quanto `_buscar_historico`.
Validado ao vivo contra a API real nos três casos (5 dias atrás → histórico
com mm; amanhã → previsão com %; 200 dias atrás → cai pro arquivo) antes de
integrar, além de 11 testes unitários em `tests/test_clima.py` (30 no total
do backend agora).

## 5.9 Skill de checklist de UI/UX (2026-08-19)

O usuário achou duas skills públicas de design (`anthropics/skills/frontend-design`
e `nextlevelbuilder/ui-ux-pro-max-skill`) e pediu avaliação antes de instalar
qualquer uma. Decisão tomada junto:

- `frontend-design` (Anthropic, passou nas 3 auditorias do skills.sh): boa,
  mas calibrada pra landing page/produto com identidade visual própria —
  "escolher uma direção estética" a cada projeto. Não instalada: o app já
  tem sistema de design próprio e aprovado (roxo/dourado, `Bebas Neue`),
  documentado neste arquivo; instalar essa skill competiria com isso.
- `ui-ux-pro-max` (nextlevelbuilder): filosofia melhor pro nosso caso
  (prioriza acessibilidade/toque/performance antes de estilo — mais
  alinhado com ferramenta interna cheia de formulário/tabela). **Mas
  reprovou na auditoria "Gen Agent Trust Hub"** do skills.sh (Socket e Snyk
  passaram). Investiguei o repositório: não é só instrução em markdown,
  instala um CLI em Python de verdade (`uipro-cli`, publicado no npm) com
  scripts que rodam durante o uso e comandos que escrevem arquivo no
  projeto (`uipro init`/`uninstall`) — o próprio `SECURITY.md` do projeto
  lista "execução arbitrária de código via o instalador" como superfície de
  risco reconhecida. Números de estrelas/forks (121k/13k) desproporcionais
  pro nicho, mais um motivo de desconfiança. **Não instalado** — envolveria
  rodar código de terceiro reprovado numa auditoria de confiança, o que cai
  na regra de nunca baixar/executar arquivo de fonte não confiável sem o
  usuário fazer isso ele mesmo, sabendo do risco.

**O que foi feito em vez disso:** escrevi um checklist próprio,
`.claude/commands/ui-ux-checklist.md` — texto puro, nenhum código de
terceiro instalado, inspirado só na *estrutura de priorização* da
ui-ux-pro-max (acessibilidade → toque → performance → estilo → layout →
tipografia → animação → formulários → navegação → gráficos), mas escrito
do zero e específico pras nossas telas/componentes reais (`NumberInput`,
`DatePicker`, badges por cor semântica etc.). Registrado como skill do
projeto (aparece na listagem de skills disponíveis).

Rodei essa checklist contra todas as telas do app e entreguei os achados
como artifact ("Auditoria de Telas"). O usuário pediu implementação de tudo
em duas rodadas (primeiro só o achado crítico, depois "faça todas as
implementações" pro resto) — **os cinco achados estão resolvidos**:

1. **`<h1>` ausente em `login.tsx`/`cadastro.tsx`:** não tinham nenhum
   heading de verdade (o "Suprema Corte FC" é renderizado por `CardTitle`,
   que é só uma `<div>` — confirmado lendo `components/ui/card.tsx`).
   Corrigido sem tocar no componente compartilhado (usado em telas com
   vários cards, onde virar heading geraria hierarquia errada): um `<h1
   className="sr-only">Suprema Corte FC</h1>` visualmente oculto entra antes
   do `CardTitle`, que passou a levar `aria-hidden="true"` pra não duplicar
   a leitura por leitor de tela. Validado via `read_page` (aparece
   `heading "Suprema Corte FC"` na árvore de acessibilidade nas duas telas)
   e console sem erro novo. As outras telas já têm `<h1>` real fora do Card,
   então o problema era só dessas duas.
2. **Sem validação inline de senha divergente no cadastro:** `cadastro.tsx`
   só acusava "As senhas não conferem" no submit. Adicionado
   `senhaDivergente` (compara ao vivo assim que o campo "Repita a senha" tem
   conteúdo) com `aria-invalid`/`aria-describedby` e mensagem abaixo do
   campo — mesmo padrão dos outros erros inline do app.
3. **Diálogo de jogador do admin sem trava de `isDirty`:** `jogadores.tsx`
   ganhou o mesmo padrão de `/meu-jogador` — `initialForm` fixado em
   `openNew`/`openEdit`, `isDirty = JSON.stringify(form) !==
   JSON.stringify(initialForm)`, botão Salvar com `disabled={save.isPending
   || !isDirty}`. Diferente de `/meu-jogador`, não precisa realinhar
   `initialForm` num `onSuccess` porque esse diálogo fecha (`setOpen(false)`)
   assim que salva.
4. **Possível desalinhamento de altura no campo Horário:** verificado ao
   vivo (injeção de DOM via `javascript_tool`) que o campo nativo `input
   type="time"` (via `Input`, `h-9`) e o botão do `DatePicker` (`Button`
   padrão shadcn, também `h-9`) renderizam ambos com exatos 36px — **não
   era bug**, e a localização certa do campo é `partidas.tsx` (o artifact
   original citou `/meu-jogador` por engano, que nem tem esse campo).
5. **Cor crua fora do sistema de tokens** (badge de clima em `partidas.tsx`
   e linha "Vitórias" do gráfico em `index.tsx`): formalizado como exceção
   aceita, mesmo caso do `ResultBadge` — texto adicionado na seção 3, logo
   depois da documentação do `ResultBadge.tsx`.

Validado com `tsc`/`eslint` limpos em cada etapa. Nada disso foi commitado
ainda — segue a regra de só commitar quando pedido.

## 5.10 Redesign visual completo (2026-11-12, branch `redesign`)

O usuário não gostava do design anterior e pediu uma proposta pelo canvas de
design (artifact privado "Redesign Suprema Corte FC", com prévia de todas
as telas; o link fica com o usuário). Decisões dele: fonte de título **Orbitron** (queria a Crospor, que é
paga na Envato — testamos 5 gratuitas e ele escolheu essa), navegação no
topo, escuro como padrão. Depois pediu para implementar as 8 etapas do plano
de uma vez, com agentes em paralelo, e só reportar no fim.

**Como foi feito:** etapas 1–2 (tema em `styles.css` e estrutura
`__root.tsx` + `AppTopbar.tsx`) e o `ResultBadge` compartilhado feitos
direto; etapas 3–7 por 5 agentes em paralelo, cada um com arquivos
exclusivos (dashboard `index.tsx`; partidas `partidas.tsx` +
`ConfirmarPresenca.tsx`; elenco `jogadores.tsx` + diálogos de
punição/lesão/atributos; escalação `escalacao.tsx` + 8 componentes;
`login`/`cadastro`/`meu-jogador`). Etapa 8 (revisão) feita depois.

**Regras que valem daqui pra frente:**
- O layout raiz dá o container (`max-w-[1240px]`, padding). Rota nova não
  coloca max-width/padding externo próprio.
- Cabeçalho de página: sobretítulo `text-[13px] uppercase tracking-[0.08em]
  text-muted-foreground` + `h1 text-3xl`. A Orbitron é larga: nunca reusar
  tamanhos da Bebas Neue antiga (`text-4xl+` em título quebra no celular).
- `bg-accent` = dourado (destaques, chips ativos, barras). `text-primary` =
  texto/link de destaque (roxo no claro, dourado no escuro) — dourado como
  texto sobre fundo branco não passa contraste, por isso não usar
  `text-accent` em texto no claro.
- Badge de presença (`PresenceBadge`) e botões de pagamento saíram do verde
  cru: confirmado dourado, espera contorno dourado, pago com contorno
  dourado, pendente com tokens `warn`.
- Os desenhos de campo seguem com `#6410c9`/`#d49c10` fixos e gramado verde;
  textos SVG trocaram `Barlow` (não carregada mais) por `Archivo`.
- Menus ⋯ que abrem diálogo usam `DropdownMenu modal={false}` (evita o bug do
  Radix que deixa `pointer-events: none` preso no body).

**Testes de ponta a ponta agora são possíveis sem Supabase:** o backend tem
modo local (`LOCAL_DB=1`, SQLite em `backend/local.db`, gitignorado). Config
`backend-local` em `.claude/launch.json` (porta 8000, mesma do `backend`
normal — subir só um dos dois). Seed: `LOCAL_DB=1 ./venv/Scripts/python.exe
seed_local.py` (apaga o banco local; logins de teste no README). Para ter
partidas realizadas/estatísticas no banco local usei um script no scratchpad
que chama a API (não commitado). **Importante:** o `form_input` do navegador
não dispara o `onChange` do React nos inputs controlados — no login, clicar
e digitar com `computer`.

**Validação feita (2026-11-12):** `tsc` limpo, `eslint` limpo exceto os `␍`
pré-existentes dos arquivos CRLF da escalação, `npm run build` ok. No
navegador, logado como admin no banco local: todas as telas no escuro,
dashboard e partidas no claro, diálogo de editar partida, geração de
escalação, menu do celular e ausência de rolagem horizontal em 375px nas
telas internas. Ajustes feitos na revisão: contagem de confirmados do
dashboard passou a ignorar goleiro (igual a partidas), hover dourado dos
botões outline/ghost, pontuação solta em partidas.

## 5.11 Performance: abertura de telas e cliques, principalmente Escalação (2026-11-12)

Queixa do usuário: demora para abrir as telas e para responder aos cliques,
sobretudo na Escalação. Diagnóstico medido (não palpite):

- **Produção roda na Render, plano gratuito** (`render.yaml`): hiberna após
  ~15 min parado (1ª requisição leva dezenas de segundos) e tem CPU
  reduzida, o que amplifica o solver da escalação. Não dá pra resolver só
  com código: ver "O que depende de você" abaixo.
- Local, a API responde em 10–30 ms (SQLite); o custo real vem de rede
  (Supabase, 1 viagem por `.execute()`), do solver e do cache do front.

**O que foi feito:**
1. **Cache do React Query** (`router.tsx`): antes `new QueryClient()` sem
   config (`staleTime` 0) → TODA troca de tela refazia todas as buscas (5+
   requisições por tela). Agora `staleTime` 30 s, `gcTime` 10 min, sem
   retry em 4xx (antes 3 tentativas com espera em 404/403), e o catálogo da
   escalação (`["escalacao-catalogo"]`) vale 1 h. Resultado medido: navegar
   entre telas já visitadas = 0 requisições. **Efeito colateral aceito:**
   mudança feita por OUTRA pessoa pode levar até 30 s para aparecer; as
   próprias mutações continuam invalidando a chave na hora.
2. **Pré-carga** (`defaultPreload: "intent"` + `PRE_CARGA` em
   `AppTopbar.tsx`): ao passar o mouse/encostar no item do menu, carrega o
   código da tela e as consultas dela. Chaves iguais às das telas.
3. **`acordarServidor()`** (`lib/api.ts`, chamado em `__root.tsx`): ping
   `no-cors` ao abrir o site, para a Render sair da hibernação enquanto a
   pessoa digita a senha.
4. **`ssr: false` nas 5 telas internas** (ver 4.4): fim do "F5 = login de
   novo".
5. **Cache de autenticação** (`backend/auth.py`): `usuario_atual` fazia 2
   viagens ao Supabase (validar token + buscar papel) em TODA requisição.
   Agora cache em memória token→usuário, TTL 60 s, máx. 500. **Contrapartida:**
   token revogado ou papel trocado (editor↔visualizador) só vale na API após
   até 60 s. Token inválido nunca entra no cache. Testes:
   `tests/test_auth_cache.py` (um deles pegou bug real: devolvia o mesmo
   objeto guardado no cache).
6. **Consultas em paralelo** (`routers/escalacao.py`,
   `_carregar_partida_e_convocados`): a tela e o "Gerar" faziam 5 consultas
   em fila (partida, jogadores, presença, punições, lesões); agora rodam
   juntas num `ThreadPoolExecutor` (tempo = o da mais lenta).
7. **Solver mais rápido** (`escalacao.py`, `_melhorar`): minutos calculados
   de forma incremental e cópias só das janelas alteradas. **Saída idêntica**
   — verificado com um "retrato" de 15 cenários (11–14 jogadores de linha,
   várias sementes, fixos, duração 60, modo manual) comparado antes/depois.
   Geração de 15 convocados: ~6,2 s → ~3,2 s (−48%); outras requisições
   durante a geração: ~1,1 s → ~0,45 s.
8. **GZip** (`main.py`, `GZipMiddleware(minimum_size=1000)`): respostas ~8×
   menores (ex.: `/estatisticas/` 18 KB → 2,3 KB). CORS conferido.

**Não era o problema:** custo de render no cliente (clique ~0,5 ms + render
50–80 ms em dev) e bundle (jsPDF/html2canvas já são carregados só ao
exportar PDF).

**O que depende de você (não dá pra fazer por código):**
- Render gratuito hiberna. Opções: plano pago (Starter, ~US$ 7/mês, sempre
  ligado e CPU maior — resolve de vez a lentidão do solver também) ou um
  monitor gratuito (UptimeRobot) batendo em `https://<serviço>.onrender.com/`
  a cada 5–10 min para não hibernar. O `acordarServidor()` só ameniza o
  primeiro acesso.
- Região: backend (Render), Supabase e Vercel em regiões diferentes somam
  latência por consulta; conferir se Render e Supabase estão perto (ideal:
  mesma região).

**Não feito (pensado e descartado por ora):** processo separado para o
solver (a CPU da Render gratuita é a mesma); poda do estágio 1 do solver
(poderia mudar a escalação escolhida); incrementalizar o `custo` (ganho ~7%
para risco de divergir). Se a geração ainda incomodar em produção paga, a
próxima alavanca é reduzir candidatos no estágio 1 de `_gerar_automatico_base`.

**Como medir de novo:** `LOCAL_DB=1`, subir `backend-local`, logar
(`admin@suprema.com`) e cronometrar `POST /partidas/{id}/escalacao/gerar`
com `curl -w "%{time_total}"` (body precisa de `goleiro_id`). Para checar
que o solver não mudou de resultado, o script de "retrato" (grava a saída
de `gerar_automatico`/`gerar_escalacao` para vários cenários e compara) está
no scratchpad da sessão — regerar se mexer em `escalacao.py` de novo.
**Cuidado ao medir:** não rodar `pytest` em paralelo (usa o solver e infla os
tempos), e a aba do preview oculta faz `requestAnimationFrame` rodar a ~1 Hz
(ver 4.5) — para custo de clique, medir o tempo dentro de `el.click()`.

**Ressalva (2026-11-23, ver 5.18):** o "~6,2 s → ~3,2 s" acima foi medido
com `comparar_opcoes=false` (corpo só com `goleiro_id`; o padrão do
`GerarPayload` é `False`). O "Gerar" do front manda `comparar_opcoes=true`
no modo automático (`escalacao.tsx:876`), que cai em `opcoes_de_trocas` e
custa bem mais. O caminho medido é o do "trocar fixo".

## 5.12 Goleiro isento de pagamento e links de contato (2026-12-01, branch `updates-breno`)

- **Goleiro não paga** (pedido do usuário): quem confirma com posição
  `goleiro` não vê rateio nem PIX em `ConfirmarPresenca.tsx` (mostra aviso de
  isenção), e em `partidas.tsx` a coluna/lista de pagamento mostra "Isento" em
  vez de Pago/Pendente (sem botão de baixa). Só frontend; o critério é a
  **posição escolhida na presença**, não o perfil do jogador.
- **Menu do usuário (`AppTopbar.tsx`):** "Contato" virou "Grupo do WhatsApp" e
  os links vêm de `VITE_WHATSAPP_URL` / `VITE_INSTAGRAM_URL`. Sem valor, o
  item some. **Precisam ser cadastradas no `.env` e no Vercel.** Instagram
  ainda não existe: o usuário passa o link depois.
- Branch `updates-breno` foi recriada a partir da `main` atual (a antiga
  estava 14 commits atrás, toda contida na main).

## 5.13 Escalador: prioridade (1–5) por posição (2026-12-05, branch `updates-breno`)

**Bug relatado:** volante/zagueiro trocados em campo (Caio, zagueiro→volante,
jogava de volante enquanto Wagner, volante→zagueiro, jogava de zagueiro, no
minuto 54). **Causa:** quem já estava em campo tinha custo 0 para ficar no
lugar (e 10 para mudar de função) sem olhar a preferência do jogador; só quem
*entrava* era avaliado pela ordem das posições. Dois jogadores "presos" nos
lugares errados nunca se corrigiam. Reproduzido com um elenco de teste (130
inversões em 60 gerações) → 0 depois do ajuste.

**Regra nova (pedido do usuário):** o admin dá a cada posição do jogador um
nível de **1 a 5** (5 = sempre que possível ali, 4 prefere, 3 meio a meio, 2
prefere não, 1 só se precisar). Em disputa pela mesma posição, vence o maior
nível. Só admin vê (diálogo de atributos, seção "Prioridade por posição").
- Guardado em `atributos_jogador.prioridades` (jsonb `{posicao: nivel}`),
  **migração `database/migration_014_prioridade_posicoes.sql` — rodar no
  Supabase** antes de salvar prioridades em produção.
- Posição sem nível usa a ordem do cadastro: principal 5, segunda 3, demais 2
  (`NIVEL_PADRAO`). O solver trabalha por **função** (ZAG/LAT/VOL/MEI/ATA);
  posições da mesma função (ex.: lateral dir./esq.) valem pelo maior nível
  (`niveis_por_funcao()` em `escalacao.py`).
- Custo: `_Jogador.custo_prioridade()` = `PESO_NIVEL (3) × (5 − nível)`, somado
  em `_atribuir_lugares` (agora também para quem **continua** em campo) e em
  `_escolher_titulares`. Mudar de função mid-jogo custa 5 (era 10) para que a
  prioridade consiga desfazer uma troca errada; `PESO_NIVEL` maior que 3 já
  quebra `test_composicao_de_atributo_nos_volantes` (a prioridade passa a
  engolir as regras de composição).
- Router: `routers/escalacao.py` agora **sempre** carrega `atributos_jogador`
  (antes só com tática/composição) e passa `prioridades` dentro de `perfis`.
- Testes novos: `test_escalacao.py` (níveis, caso Caio/Wagner, prioridade
  decide) e `test_escalacao_api.py` (salvar/validar, só admin).
- Rodar testes fora do Windows: venv no scratchpad + `LOCAL_DB=1 python -m pytest tests`.

## 5.14 Escalador: preferência de momento da troca por jogador (2026-12-05, `updates-breno`)

Pedido do usuário: nas regras por jogador, poder pedir **quando** ele é
substituído (primeira troca, intervalo, última troca; "começar fora" já
existia). **É preferência, nunca obrigação, e não pode mexer no tempo.**
- Regra nova `troca_pref` (`primeira` | `intervalo` | `ultima`) em
  `RegraJogador` (API) e na coluna **"Troca preferida"** da tabela de regras
  em `escalacao.tsx`. Sem migração (as regras viajam no corpo do `gerar`).
- Solver: `_ajustar_momento_das_trocas()` roda **depois** de `_melhorar` em
  `_gerar_uma`. Só troca a "escala de entradas e saídas" entre dois jogadores
  com **exatamente os mesmos minutos**, aceitando se o desvio ao momento alvo
  cai, o plano continua válido (`_plano_valido`: regras obrigatórias,
  encaixe nas posições, máx. de trocas por vez) e tática/composição não
  piora. Ninguém ganha nem perde minuto. O desvio também entra em `_nota`
  (depois de diferença de minutos e ajustes de posição) para escolher entre
  as tentativas.
- Limite natural: só reorganiza a estrutura de trocas que o solver já montou.
  Quem joga o jogo todo (ex.: único volante) ou cuja posição só tem uma escala
  possível pode não ser atendido; nesse caso nada quebra.
- "Intervalo" = a troca mais próxima de `duracao/2`.
- Testes: `test_escalacao.py` (3 novos, elenco real do time) e
  `test_escalacao_api.py` (aceita/recusa valor inválido). 133 testes ok.

## 5.15 Escalador: preferência de troca e peso no cadastro, ajustes na escalação (2026-12-05, `updates-breno`)

- **Atributos do jogador (só admin)** ganharam `troca_pref` (começar fora, primeira,
  antes do intervalo, intervalo, depois do intervalo, última) e `peso_pref` (1–5;
  organizador = 5, convidado = 1). **Migração `database/migration_015_preferencia_troca.sql`
  — rodar no Supabase** (a 014, de prioridades, também, se ainda não rodou). Banco local não precisa.
- A regra por partida (`regras[jid].troca_pref`) vence o cadastro; valor `"nenhuma"` cancela a do cadastro.
- **Peso maior vence conflito de preferência** e também **prefere começar como titular**,
  salvo se prefere `comeca_fora`. Tempo igual para todos tem sempre prioridade: tudo é
  preferência (penalidade em minutos × peso), nunca obrigação; `_desvio_troca` é chave
  interna do resultado, removida no router.
- **Ajustes na escalação gerada (só admin, `AjustesDoAdmin` em `escalacao.tsx`):** trocar
  duas posições numa janela (`POST /partidas/{id}/escalacao/trocar-posicoes`, só muda
  lugares, não minutos nem entradas/saídas, não grava até salvar) e pedir "substituir
  este jogador em tal momento" (regera com override da regra; avisa se não deu para atender).
- Testes: 141 ok (rodar com venv fora do repo e `LOCAL_DB=1`).

## 5.16 Escalador: lado do campo espelhado (2026-12-05, `updates-breno`)

**Bug relatado (com PDF):** lateral direito saía na esquerda do campinho e o esquerdo
na direita (campo no sistema e nos PDFs). **Causa:** o desenho estava certo (goleiro
embaixo, `LAT1`/`MEI1`/`ATA1` = esquerda, `LAT2`... = direita), mas o solver **não
olhava o lado** do jogador ao escolher entre `LAT1` e `LAT2`: era desempate arbitrário.
**Correção (`escalacao.py`):** `POSICAO_LADO` (esquerdo/direito de lateral, meia e ponta),
`lado_do_lugar()`, `_Jogador.lado` (só quando TODAS as posições dele na função são do
mesmo lado) e `custo_lado()` somado em `_atribuir_lugares` e `_escolher_titulares`.
`CUSTO_LADO = 8` (precisa vencer estabilidade 1 + vaga alheia 5; com 4 ainda errava em
2 de 30 sementes). `_conflitos_de_lado()` evita juntar em campo dois "só direito".
Quem tem posição sem lado (zagueiro, meia...) fica livre; quem joga dos dois lados (ex.: Breno,
esquerdo primeiro) prefere o lado da posição principal (`CUSTO_LADO_PRINCIPAL = 6`, mais fraco),
então só vai ao outro lado quando precisa cobrir (ex.: Thiago descansando). Não há mudança
no frontend nem no banco. Testes: 3 novos; `test_composicao_de_atributo_nos_volantes`
teve a folga baixada de 10 para 5 (o sorteio mudou). 144 testes ok.

## 5.17 `updates-breno` integrada na `main` (2026-12-09)

A pedido do usuário, a `main` do GitHub foi avançada (fast-forward, sem merge
nem force) de `3a6ab58` para `31f69de`, o topo da `updates-breno`: traz as
seções 5.12–5.16 (goleiro isento, prioridade por posição, preferência de
troca, lado do campo, `.bat` local). Os commits de performance de 2026-11-12
(5.11) já estavam dentro da `updates-breno`, então nada ficou pendente na
`main` local. **Lição:** antes de dizer que commit "não subiu", checar com
`git merge-base --is-ancestor` contra a branch de destino já atualizada.
Se a Vercel faz deploy automático da `main`, ele dispara com esse push.

## 5.18 Auditoria de rotas, infra e performance (2026-11-23)

Fase 1, só análise, pedida pelo responsável por rotas/infra/performance
(o time tem 3 devs; regra de negócio, tática, UI, PDFs e testes são dos
outros). Relatórios: `docs/auditoria-rotas-infra.md` (achados do escopo,
fluxo da escalação, Socket.IO, plano) e `docs/achados-fora-de-escopo.md`
(para os outros devs). **Os dois ficam só na máquina do usuário e não são
versionados** (listados em `.git/info/exclude`; o repositório é público).
O que vai para o time está em `docs/decisoes-para-o-time.md`, versionado.

**Benchmark do solver:** `backend/scripts/bench_escalacao.py` (só stdlib,
sem banco nem rede). Modos `real`, `serial` e `medir`. O `medir` separa a
CPU do processo web da CPU dos filhos do pool, mede o pico de memória de cada
filho e simula a cota de CPU (`--cota 0.1`). `--rss-web` mede a memória do
processo web após `import main`. Rodar de dentro de `backend/`. Os números
variam até ~2× entre rodadas nesta máquina: comparar faixas, não uma rodada.

Números medidos (15 / 18 convocados, CPU): "Gerar" padrão 6–7 / 16–23 s;
"Quem joga o jogo todo" 11–16 / 34–47 s; "trocar fixo" 3–5 / 8–14 s.
Processo web 66 MB após `import main`; filho do pool com pico de 25 MB (spawn).
**Dados de produção (2026-11-24, informados pelo usuário):** "Gerar" padrão
(`comparar_opcoes=true`), servidor já acordado, tempo no Network do
navegador: **13 convocados = 24 s e 22 s; 15 convocados = 33,35 s e
32,86 s** (1ª e 2ª tentativa). Local, a mesma chamada gasta 3,3–4,5 s de CPU
com 13 (`--elenco equilibrado`; o padrão com 13 fica sem atacante e é
inviável) e 6,1–8,3 s com 15 (`bench_escalacao.py --modo medir --funcoes
opcoes --repeticoes 3`). **Fator produção/local ≈ 4–6× sobre a CPU local**
(central ~5,6× com 13 e ~4,5× com 15: o fator cai com o tamanho, motivo
desconhecido). Substitui a hipótese antiga da cota de 0,1 CPU (~10×) e o
5–7× calculado antes com 1 amostra só. Estimativas no relatório = CPU local
× 4–6. A 1ª tentativa foi mais lenta nos dois tamanhos (+2 s / +0,5 s):
hipótese de custo de criar o pool na 1ª geração, ou o cache de auth frio.
Com esse fator, o `timeout=120` do pool não dispara com até 18 convocados
(simulado com `--cota 0.17 0.25`). Por isso o I1 caiu de Crítica para Alta,
o P2 de Alta para Média (e desceu no plano); a 2ª rodada não mudou nenhuma
severidade. **O plano free da Render não tem shell**: medir lá só com
middleware de duração por rota + painel de métricas da Render (passo 0 do
plano). CPU, memória e duração por rota no servidor continuam sem medição.

**Decisões para o time (2026-11-24):** `docs/decisoes-para-o-time.md`
reúne o que depende de decisão, custo ou mudança de comportamento que
afeta os outros devs: P1, P5, P3, I1, I2, A2 (só a validação local do
login), A3, I10 e I9. Cada item traz o problema, o dado, a pergunta com
opções, quem decide e o que fica bloqueado. Na tabela da auditoria eles
estão marcados "aguarda decisão do time" e saíram do plano, que ficou só
com o que o usuário faz sozinho. A pedido dele, entraram também A7, A8,
A9, A11, I4, I7 e R9 (16 itens no total). **Achado:** a tela não
exibe mais a `dica_fixos` desde `ed15dd8` (2026-11-09), mas
`routers/escalacao.py:403-408` continua calculando `sugerir_fixos` em todo
"trocar fixo" (2,2–8,9 s de CPU local jogados fora). Pergunta do P5 para o
responsável pela escalação: a dica volta?

**Decisões (2026-11-26):** `docs/decisoes-para-o-time.md` foi dividido em
"Decidir" (11: P1, I1, P3, I10, A8, A3, A7, A2, I2-migrar, I9, A9) e
"Avisar" (3: P5, I2-conferir, A11), em ordem de impacto, com as 4
perguntas principais no topo (P1, I1, I10, P5). O P3 foi para "Decidir"
porque muda o fluxo da tela de escalação e depende do P1. O I2 foi dividido
em conferir a região no painel (Avisar) e migrar (Decidir). I4, I7 e R9
voltaram ao plano do usuário na auditoria (passo 7). **Requisito do I4:** o
`allow_origin_regex` aceita só o padrão de URL dos previews do NOSSO
projeto/time na Vercel, ancorado. Um `*.vercel.app` genérico aceita o app de
qualquer pessoa e equivale ao `*`.

Para `pytest`/build: este clone precisou de `npm ci` e de um `backend/venv`
novo (autorizados pelo usuário). Não existe CI no repositório.

**Tempo da suíte varia com a carga da máquina:** 271,6 s (2026-11-23),
88,2 s e 177,7 s depois, sem mudança no solver nem nos testes. A rodada de
271 s foi num `venv` recém-criado e em paralelo com `npm ci` e `vite build`
(causa provável). Para comparar tempos, rodar a suíte sozinha.

## 5.19 Sessão: logout, erros do Supabase Auth e refresh único (2026-11-24)

Itens R1, A1 e R2 da auditoria (5.18), pedidos pelo usuário. **Mesclados
no `main` em 2026-12-09 (PR #1).**

- **R1, `components/AppTopbar.tsx`:** o `sair` chama `qc.clear()` antes de
  navegar. Antes, quem entrava em seguida na mesma aba via o cache da pessoa
  anterior. O logout forçado de `lib/api.ts` não precisou de mudança: ele já
  faz `window.location.href = "/login"`, e a recarga zera o cache em memória.
- **A1, `backend/auth.py`:** as chamadas ao Supabase Auth passam por
  `_chamar_supabase_auth` (`httpx.request`; timeout ou erro de rede = 503).
  - Login: 400/401 (senha errada = 400 `invalid_grant`) e outros 4xx → 401
    "Email ou senha inválidos"; 429 → 429; 5xx → 503.
  - Refresh e `_validar_token` (`_erro_de_sessao`): 400/401/403 e outros 4xx
    → 401; 429/5xx → 503.
  - 503 nunca entra no cache de token, porque a exceção sobe antes de
    `_guardar_usuario`. `criar_conta` não mudou.
- **A1, front:** `tentarRenovarSessao` agora devolve `"renovada" |
  "invalida" | "indisponivel"` (antes `boolean`). Só `"invalida"` (401 ou
  outro 4xx) apaga a sessão. Em `lib/api.ts`, 503/429 numa requisição ou
  `"indisponivel"` no refresh viram um erro com `status` e a mensagem
  "Servidor indisponível, tente de novo", e a sessão continua.
  - **Ajuste de 2026-11-26:** o toast saiu de `api.ts` (dava aviso
    duplicado nas mutações). Agora o `QueryCache({ onError })` de
    `router.tsx` mostra o toast só para buscas com status 503/429
    (`id: "servidor-indisponivel"`, várias falhas juntas dão 1 aviso só), e
    cada mutação segue com o próprio `onError`.
  - O login **não** passa por `request()`: usa `chamarAuth` (`lib/auth.ts`),
    e o `login.tsx` mostra `err.message`. Por isso um 429 no login mostra a
    mensagem do backend ("Muitas tentativas de login...") e um 503 mostra
    "Servidor de login indisponível...".
  - Todo 503 de qualquer rota que passa por `request()` vira a mensagem
    genérica; hoje nenhuma rota devolve 503 própria.
- **R2, `lib/auth.ts`:** refresh *single-flight*. Uma `Promise` em andamento
  (`renovacaoEmAndamento`) é compartilhada, e as outras requisições aguardam.
  Em `api.ts`, se o token mudou enquanto a requisição estava no ar (outra já
  renovou), ela só repete, sem renovar de novo.
- **Testes:** `backend/tests/test_auth_erros.py` (httpx mockado via
  `monkeypatch`, `auth.LOCAL_DB` forçado a `False`). No front: `tsc` limpo e
  `eslint` limpo nos 3 arquivos, ignorando o `␍` (I9; rodar com
  `--rule '{"prettier/prettier": ["error", {"endOfLine": "auto"}]}'`).
- **Teste no navegador (2026-11-26), todos passaram:**
  - Login com o Supabase fora do ar (porta fechada): "Servidor de login
    indisponível..." em 2,8 s; com o Supabase falso em 503: a mesma mensagem
    em 0,8 s; em 429: "Muitas tentativas de login..." em 0,6 s. Nunca
    "Email ou senha inválidos".
  - R1: admin → Escalação → Sair → `jogador@suprema.com` na mesma aba. O
    topo mostra a conta nova (o jogador vinculado, papel "Usuário"), a Escalação vem na
    visão de usuário comum, e depois do Sair não há requisição à API, 401 nem
    recarga (marcador em `window` sobreviveu).
  - Buscas com 503 (sessão válida, Supabase falso em 503): **o toast leva
    ~5,0 s desde a 1ª requisição** (5,95 s desde o início da navegação),
    porque cada busca tenta 3 vezes (retentativas do React Query com ~1 s e
    ~2 s de espera). Um toast só, a sessão continua e a tela não vai para o
    `/login`.
- **Bug achado no teste e corrigido:** com `qc.clear()` antes do `navigate`,
  as buscas da tela ainda montada repetiam sem sessão, recebiam 401 e o
  `api.ts` recarregava a página. Agora o `sair` faz `await navigate(...)` e
  só depois `qc.clear()`.
- **Como repetir:** `.claude/launch.json` (não versionado; `.claude/` é
  gitignorado, exceto este arquivo) tem `frontend`, `backend-local`
  (`LOCAL_DB_PATH` no scratchpad, seed com `seed_local.py`),
  `backend-auth-fora` (`SUPABASE_URL=http://127.0.0.1:54399`, chave falsa,
  sem `LOCAL_DB`) e `supabase-falso`. O servidor falso é um script de stdlib
  no scratchpad da sessão (`supabase_falso.py [porta] [status]`; troca o
  status com `GET /__modo/429`). Se o scratchpad sumir, recriar: é um
  `ThreadingHTTPServer` que responde tudo com o status escolhido. O
  `load_dotenv()` não sobrescreve variáveis já definidas (`override=False`),
  e este clone não tem `.env`.
- **Achado fora do escopo (F15):** com a busca falhando, o Elenco mostra
  "Nenhum jogador cadastrado ainda." (`jogadores.tsx:539`).
- **Risco restante do R2:** o *single-flight* vale por aba. Duas abas com o
  token vencido ainda renovam cada uma por si. Registrado na auditoria (local), com
  mitigação possível via Web Locks (`navigator.locks`).

## 5.20 Medição de duração por rota (item I11, 2026-11-26)

Até aqui não havia nenhuma medição no servidor. Agora cada requisição gera
uma linha de log e um cabeçalho `Server-Timing`. Branch
`perf/medicao-rotas` (a partir do `origin/main` em `3a6ab58`, separada da
`perf/auditoria-e-sessao`).

- **`backend/medicao.py`:** middleware ASGI puro (`MedicaoMiddleware`, sem
  `BaseHTTPMiddleware`), registrado **por último** no `main.py`, para ficar
  por fora de CORS e GZip e medir o app inteiro.
  - Log: uma linha por requisição no stdout, logger `medicao`, em chave=valor:
    `metodo`, `rota` (o **molde**, ex.: `/partidas/{partida_id}/escalacao/gerar`;
    sem rota casada vira `sem_rota`), `status`, `dur_ms` e as fases
    (`auth_ms`, `auth_cache`, `dados_ms`, `solver_ms`). Acima de
    `LIMITE_LENTO_MS` (2000 ms) a linha sai como `WARNING`.
  - Exceção na rota: registra `status=500` e deixa a exceção subir como antes.
  - Fica fora: `GET`/`HEAD /` (health check da Render, `healthCheckPath: /`)
    e `OPTIONS` (preflight do CORS).
  - **Nunca registra** query string, cabeçalhos, token, corpo nem dado de
    usuário. Há teste para isso.
  - `Server-Timing`: `app;dur=...` (total até o início da resposta) mais as
    fases; `auth` leva `desc="cache"` ou `desc="supabase"`.
    `Timing-Allow-Origin` é derivado da mesma lista do CORS: os dois
    middlewares recebem o mesmo objeto `main.ORIGENS_CORS`, hoje `["*"]`.
    Com uma lista restrita, o cabeçalho devolve a origem da requisição só se
    ela estiver na lista. Quando o I4 restringir o CORS, o
    `Timing-Allow-Origin` acompanha sozinho. Sem esse cabeçalho, o front,
    que está em outra origem, não enxerga as fases pela Resource Timing.
  - `MEDICAO_ATIVA=0` (ou `false`/`off`/`nao`) desliga tudo: sem log e sem
    cabeçalho. O padrão é ligado.
- **Fases:** um coletor por requisição num `ContextVar`, com
  `with medir("nome")` e `marcar("chave", valor)`. Fora de uma requisição
  medida, não fazem nada.
  - `auth.py`: `usuario_atual` mede `auth` e marca `auth_cache` (1 = veio do
    cache, 0 = foi ao Supabase). O corpo virou `_usuario_do_token`, sem
    mudar a lógica.
  - `routers/escalacao.py`: medido com o decorador `cronometrado`, **sem
    mexer no corpo da rota** (o diff no arquivo são só 10 linhas
    adicionadas). `@cronometrado("dados")` está em
    `_carregar_partida_e_convocados`, então a fase aparece no `gerar` e também
    no `GET .../escalacao/convocados`. As 5 funções do solver
    (`avaliar_grupos_de_fixos`, `opcoes_de_trocas`, `gerar_automatico`,
    `gerar_escalacao`, `sugerir_fixos`) são reembrulhadas logo depois dos
    imports e somam na fase `solver`. Só a rota `gerar` as chama. O resto
    fica implícito no total.
  - O contextvar chega à threadpool dos handlers `def`: o anyio copia o
    contexto. O teste das fases do `gerar` prova isso. Os processos filhos
    do pool não são medidos (o tempo deles entra no `solver`).
- **Testes:** `backend/tests/test_medicao.py` (12). Cobrem: cabeçalho,
  molde da rota, nada de query/token/corpo no log, 404 como `sem_rota`,
  exceção como 500, health check e OPTIONS fora, `MEDICAO_ATIVA=0`, fases do
  `gerar`, `auth_cache` 0→1, WARNING acima do limite e
  `Timing-Allow-Origin` acompanhando o CORS (mesma lista no `main.py`;
  origem permitida ecoada, origem de fora sem cabeçalho).
- **Visto no navegador (local, 2026-11-26):** "Gerar" padrão com 18
  convocados do seed, em 4,6 s:
  `WARNING medicao metodo=POST rota=/partidas/{partida_id}/escalacao/gerar status=200 dur_ms=4601.6 auth_ms=0.0 dados_ms=12.9 solver_ms=4566.6 auth_cache=1`.
  O `PerformanceResourceTiming.serverTiming` da página (front na 3000, API
  na 8000) trouxe `app`, `auth` (cache), `dados` e `solver`, porque há
  `Timing-Allow-Origin`. O painel do DevTools em si não abre no navegador
  embutido do agente: conferir lá na primeira medição em produção.

**Como ler depois do deploy:**
- **Logs da Render:** painel → serviço do backend → aba **Logs**. A busca
  filtra por texto:
  - `medicao` mostra só as linhas da medição;
  - `rota=/partidas/{partida_id}/escalacao/gerar` mostra só o "Gerar";
  - `WARNING medicao` mostra só as requisições acima de 2 s.
  
  O plano free guarda pouco histórico [hipótese: conferir a retenção no
  painel]. Copiar as linhas que interessam logo depois do teste.
- **O que olhar na linha:** `dur_ms` é o total. Com `auth_cache=0`, o
  `auth_ms` é a viagem ao Supabase; com `auth_cache=1`, ~0. `dados_ms` são as
  5 consultas da escalação; `solver_ms` é o cálculo. A conta `dur_ms − auth_ms
  − dados_ms − solver_ms` é o resto da rota.
  - Se o `dur_ms` do log for muito menor que o tempo visto no navegador, a
    diferença é rede, região (I2) ou fila de requisições.
  - Se `dados_ms` pesar, o gargalo é o banco/região; se `solver_ms` pesar,
    é CPU (I1/P1).
- **DevTools:** Network → a requisição → aba **Timing** → seção **Server
  Timing**: mostra `app`, `auth`, `dados` e `solver`.
- **Painel de métricas da Render** (aba **Metrics**): CPU e memória do
  serviço durante um "Gerar" e um "Quem joga o jogo todo". Isso confirma o
  fator de CPU (I1) e a memória dos filhos do pool (P2).
- **Desligar:** variável `MEDICAO_ATIVA=0` no painel da Render
  (Environment). A Render reinicia o serviço, mas não precisa de deploy de
  código.
- **Access log do Uvicorn desligado (`--no-access-log` no `startCommand` do
  `render.yaml`, 2026-11-26, pedido do usuário):** o log de acesso padrão
  imprimia o caminho com ids e a query string de cada requisição, e
  duplicava a linha da medição. **Aviso ao time:** sem ele, perdemos o
  caminho exato dos 404. Rota inexistente aparece só como `rota=sem_rota`.
  Para depurar um 404 específico, reproduzir localmente (o `backend-local`
  do `launch.json` não usa `--no-access-log`). [hipótese] Se o serviço na
  Render não for gerenciado pelo Blueprint (`render.yaml`), o comando que
  vale é o do painel (Settings → Start Command), e aí é preciso trocar lá
  também.

## 5.21 Fábrica de software e achados fora do escopo (desde 2026-12-09)

**Modo de trabalho (pedido do usuário):** o Claude principal é o
**Orquestrador**. Ele não implementa: divide o trabalho e abre sessões
aninhadas (visíveis para o usuário) com papéis definidos em `.claude/agents/`
(locais, não versionados):
- `dev-backend` cuida de `backend/` e `database/`;
- `dev-frontend` cuida de `frontend/` e deve usar a skill
  `/frontend-design:frontend-design` em tarefa visual, se estiver instalada
  (em 2026-12-09 não estava). O sistema de design do redesign (5.10)
  prevalece sobre a skill;
- `qa` só revisa e testa, e devolve APROVADO/REPROVADO.

Fluxo: dev implementa → QA revisa → se REPROVADO, volta ao dev → se APROVADO,
o Orquestrador faz a avaliação final, commita e faz push no `main`, e segue
para o próximo item. Nenhum agente faz commit ou push.

**Achados fora do escopo da auditoria (5.18), corrigidos um a um:**
- **F6 (2026-12-09):** as telas de 404 e de erro em `__root.tsx` estão em
  português e no padrão do redesign. Têm sobretítulo, `<h1>`, o número
  "404" decorativo (`aria-hidden`) e o `Button` do shadcn. O comportamento
  não mudou: voltar leva a `/`, e tentar de novo faz `invalidate` + `reset`.
- **F15 (2026-12-09):** uma busca que falha já não aparece como "vazio".
  - O componente novo `components/ErroAoCarregar.tsx` mostra a mensagem e
    um botão "Tentar de novo" (`refetch`, `role="alert"`, sem toast
    próprio: o 503/429 continua no QueryCache do `router.tsx`).
  - Telas com o componente: Elenco, Partidas, Escalação (lista de jogos,
    visão do usuário e do admin), Visão geral e Meu cadastro.
  - O erro só aparece **sem dados em cache**.
  - O 404 de "ainda não existe" continua igual: escalação sem divulgar e
    conta sem jogador seguem tratadas como "não existe", não como erro.
  - Dois bugs reais corrigidos junto:
    - em Meu cadastro, um 503 abria o formulário de **criar** jogador;
    - na Escalação do admin, uma falha ao ler a escalação salva fazia o
      salvar usar POST em vez de PUT.
  - Ficaram fora, só relatados:
    - abas de Partidas mostrando "· 0" durante o erro;
    - buscas secundárias que falham em silêncio (lesões, estatísticas,
      presenças dentro de diálogos);
    - como o `login.tsx` trata um 503 no `fetchMeuJogador` depois de
      entrar.
- **F4/F5 (2026-12-09):** o PATCH de partida e o de estatística agora usam
  `model_dump(exclude_unset=True)`.
  - Campo ausente não muda; `null` explícito limpa um campo opcional
    (horário, observações, `local_detalhe`, vagas, valores, `posicao`,
    `defesas`, `gols_sofridos`).
  - `null` em campo obrigatório dá **422** (`_recusar_nulo_em_obrigatorio`
    em `models.py`). Os obrigatórios são os campos que o modelo de leitura
    exige (4.1); por isso o placar só pode ser zerado, nunca apagado.
  - `horario: null` apaga também o `clima` e não busca de novo.
  - Efeito visível: editar uma partida com local diferente de "outro" apaga
    o `local_detalhe` antigo.
  - O front não precisou mudar: ele só manda `null` em campo já vazio ou
    apagado pela pessoa, e os placares saem com `?? 0`.
  - Testes: `tests/test_patch_nulos.py` (22).
  - Ainda não conferido no Supabase real; pelo schema, as colunas são
    nullable.
- **F3 (2026-12-09):** a regra de bloqueio por punição e lesão ficou num
  lugar só: `punicao_que_bloqueia()` e `lesao_que_bloqueia()` em
  `models.py`, usadas por `routers/presenca.py` e por `_motivo_bloqueio` de
  `routers/escalacao.py`.
  - As duas cópias antigas já davam o mesmo resultado.
  - Mensagens, status HTTP e consultas ao banco não mudaram.
  - Testes: `tests/test_bloqueio.py` (16), incluindo presença e escalação
    com o mesmo resultado para o mesmo jogador.
  - **Regra nova de bloqueio muda só nessas duas funções.**
- **F11 (2026-12-09):** a suíte do backend caiu de ~138–159 s para
  ~115–120 s, mexendo só em parâmetros de testes em `test_tatica.py`,
  `test_escalacao_api.py` e `test_medicao.py`.
  - Nenhum `assert` foi removido e nenhum código de produção mudou.
  - O teste dos volantes ficou mais forte: passa nas sementes 0 a 4.
  - Os testes de tática, de característica e de lado do campo ficaram como
    estavam: acelerar enfraqueceria o que eles provam.
  - Medir sempre com a suíte rodando sozinha.
- **F7–F10 (2026-12-09), documentação:**
  - README: autenticação com o cadastro aberto (5.2), árvore do projeto
    atualizada, `env.example` no back e no front, logins do seed,
    `--no-access-log`/`MEDICAO_ATIVA`.
  - `frontend/env.example` (novo): as 7 `VITE_*`, sem valores reais. O nome
    é sem ponto porque o `.gitignore` ignora `**/.env.example`.
  - `database/schema.sql`: virou a referência consolidada (seção 3, Banco).
  - Seção 3 corrigida: o "Delete ␍" vem do `core.autocrlf`, não de arquivo
    commitado com CRLF.
  - `backend/database.py`: só o texto da mensagem (`env.example`).
  - O QA reprovou uma vez: a CLAUDE.md ainda chamava o schema de
    desatualizado, e o README apontava para um `frontend/.env.example`
    inexistente.
- **F13 (2026-12-09):** `frontend/eslint.config.js` desliga
  `react-refresh/only-export-components` só em `src/components/ui/**` (o
  shadcn exporta variantes junto do componente). O eslint do front inteiro
  agora sai com 0 erros e 0 avisos, ignorando o fim de linha.
- **F2 (2026-12-09):** o desconto de punição "por jogos" é **uma vez por
  partida**.
  - A coluna `partidas.punicoes_descontadas` é gravada na 1ª vez que a
    partida vira "realizada", em `descontar_jogo_da_partida()`
    (`routers/punicoes.py`). Depois disso a partida não desconta mais.
  - Voltar para agendada/cancelada **não devolve** o desconto: o admin
    corrige pelo stepper (5.6).
  - Uma punição criada depois do jogo não é descontada por ele.
  - `atualizar_partida` lê a partida com `select("*")`. Gravar a marca fica
    num `try`: sem a coluna, loga um aviso e segue como antes.
  - Migration 016 (aplicada em 2026-12-10). Testes:
    `tests/test_punicoes_desconto.py` (6).
- **F1 (2026-12-09):** confirmar presença agora conta as vagas de linha e
  grava numa operação só.
  - Isso passa pela função Postgres `gravar_presenca` (RPC, migration 017).
    Ela trava a partida com `select ... for update`, conta os confirmados de
    linha (goleiro fora, o próprio jogador fora) e decide entre `confirmado`
    e `espera`.
  - Sem a função, a confirmação cai no comportamento antigo, com aviso no
    log.
  - As regras de hoje continuam: punição/lesão bloqueiam antes, "não vou" é
    sempre livre, e o editor confirmando em nome de alguém cai na espera se
    lotar.
  - Testes: `tests/test_presenca_vagas.py` (11), incluindo confirmações
    concorrentes.
- **F14 (2026-12-09, decisão do usuário):** saíram o `recharts` e o
  `components/ui/chart.tsx`, que nenhuma tela usava. Gráfico novo terá que
  reinstalar (o chart do shadcn usa recharts).
- **F12 (2026-12-09, decisão do usuário):** o novo `backend/pytest.ini`
  silencia só o `DeprecationWarning` do `starlette.testclient` sobre
  `anyio.abc.BlockingPortal` (vem do FastAPI 0.115.6). A suíte passa sem
  nenhum warning. Tirar o filtro quando o FastAPI for atualizado.
- **Rodada encerrada em 2026-12-09:** todos os achados F1–F15 foram
  corrigidos. As migrations 016 e 017 foram aplicadas no Supabase em
  2026-12-10 (seção 6).

## 5.22 Plano de rotas/infra/perf e segurança do banco (fábrica, desde 2026-12-10)

Depois dos achados fora do escopo (5.21), a fábrica segue o plano da
auditoria (5.18) na ordem combinada com o usuário.

- **Conferência do banco real (2026-12-10, só leitura, pelo conector do
  Supabase):**
  - Região do projeto: **sa-east-1 (São Paulo)**. É o dado de que o I2
    precisava.
  - As partes do `schema.sql` marcadas para conferir batem com o código.
  - Divergências agora documentadas no `schema.sql`:
    - RLS está ligado em todas as 13 tabelas, **sem nenhuma política**: só
      a `service_role` do backend acessa;
    - `jogadores.posicoes` tem duas checks, uma delas antiga e ainda aceita
      `lateral`/`meio`;
    - `presenca.updated_at` não tem gatilho;
    - o gatilho real é `on_auth_user_created` → `handle_novo_usuario()`.
  - O verificador de segurança do Supabase acusou:
    - **ERROR:** as views `vw_artilheiros`, `vw_cartoes` e
      `vw_desempenho_time` rodavam como o dono (ignoravam o RLS) e estavam
      liberadas para `anon`/`authenticated`;
    - **WARN:** as funções `handle_novo_usuario`, `rls_auto_enable` e
      `gravar_presenca` podiam ser chamadas por `anon`/`authenticated`
      via RPC;
    - **WARN:** a proteção contra senhas vazadas está desligada. É um
      interruptor no painel (Authentication), que fica com o usuário.
- **Migration 018** (`database/migration_018_seguranca_views_funcoes.sql`):
  - views com `security_invoker = true`, `revoke all` de
    `anon`/`authenticated` e `grant select` à `service_role`;
  - `revoke execute` das 3 funções para `public`/`anon`/`authenticated`,
    com `grant execute` de `gravar_presenca` à `service_role`;
  - é idempotente e não cria políticas.
- **P4 + P6 (2026-12-10, front da Escalação):**
  - "Quem joga o jogo todo" guarda a Promise em andamento por chave: reabrir
    antes do fim não dispara outro cálculo, e o `AbortController` cancela o
    fetch quando ninguém mais espera.
  - O `removerRestricao` bloqueia enquanto há geração em curso.
  - Só a resposta do último pedido de geração é aplicada.
  - O `api.ts` repassa o `signal` sem mudar o resto (sessão, 401/503 da
    5.19). Um pedido cancelado não vira erro na tela.
- **R5–R7 (2026-12-10):** passar o mouse ou encostar em "Escalação" e
  "Visão geral" pré-carrega os dados da próxima partida, com as mesmas
  chaves das telas.
  - Na Escalação: escalação salva e `convocados` (este só para admin).
  - Na Visão geral: a presença.
  - O login semeia `["meu-jogador"]` em vez de buscar de novo.
- **P2 + I3 (2026-12-10):** mudou como o pool do solver roda
  (`_rodar_em_paralelo` em `escalacao.py`); a saída do solver é idêntica
  com e sem pool.
  - `ESCALACAO_PROCESSOS` (padrão 3; 0/1 = sem pool).
  - Prazo **global** do lote, `ESCALACAO_PRAZO_S`, padrão **600 s**: cerca de
    2× o pior caso estimado em produção para o "Quem joga o jogo todo" com 18
    convocados. A documentação da Render não mostra limite de duração de
    requisição.
  - O pool usa `spawn`. No estouro do prazo, faz `shutdown(cancel_futures=True)`
    e a rota responde **503** "A geração demorou demais...", em vez de refazer
    tudo em série.
  - `PYTHON_VERSION=3.12.10` no `render.yaml` e em `backend/.python-version`.
    Se o serviço não seguir o Blueprint, cadastrar também no painel.
  - Testes: `tests/test_escalacao_pool.py`.
- **Front (2026-12-10):**
  - **Corrida da pré-carga:** o token é conferido antes da 2ª etapa, então
    sair no meio não recarrega a página.
  - **Sobras da F15:**
    - as abas de Partidas não mostram "· 0" durante o erro;
    - aparecem avisos discretos onde buscas secundárias falham (o de lesão
      em Meu cadastro ficou de fora);
    - um 503 no login não manda mais para "criar jogador".
  - **R2 entre abas:** a renovação usa Web Locks (`navigator.locks`, com
    fallback) e relê o `localStorage` dentro do lock. Se outra aba já
    renovou, não renova de novo.
  - **503 com `detail` do nosso backend:** mostra essa mensagem (ex.: o
    estouro de prazo da geração). Sem `detail`, mostra a mensagem genérica.
- **A2 sem risco + A5 + A6 (2026-12-10, back-end):**
  - **A2 (`auth.py`):** *single-flight* por token na validação. Com o cache
    frio, várias requisições do mesmo token fazem 1 ida ao Supabase. Erro
    não fica grudado nem entra no cache. Há também um `httpx.Client`
    compartilhado. A validação local de JWT continua sendo decisão do time.
  - **A5 (`presenca.py`):** as leituras independentes da confirmação rodam
    em paralelo. `jogador_da_conta` busca candidatos no banco por email
    (`ilike`) e por telefone (dígitos em ordem), em vez de baixar o elenco
    inteiro. A comparação exata continua em Python.
    - Mudança deliberada: o telefone é comparado **só pelos dígitos**, então
      casa com qualquer formatação.
    - Não testado contra o PostgREST real: só roda para conta ainda sem
      `perfil_id`. Se uma confirmação de conta nova falhar com erro de
      filtro, olhar aqui primeiro.
  - **A6 (`lesoes.py`):** `/lesoes/ativas` sem N+1 (uma consulta para o
    status das partidas).
  - Testes: `test_auth_singleflight.py`, `test_presenca_leituras.py`.
- **R3 + R4 + R10 + P7 (2026-12-10, front-end):**
  - **R3:** `/login?redirect=` volta à tela de origem. A validação em
    `lib/redirect.ts` aceita só caminho interno e recusa `//`, `http(s):`,
    `\`, `javascript:`, caminhos codificados, `/login` e `/cadastro`.
  - **R4:** `/login` e `/cadastro` mandam quem já está logado para `/`, com
    `beforeLoad` e `ssr: false`. O Sair continua funcionando (logout →
    navigate → clear).
  - **R10:** preconnect de `fonts.gstatic.com` com `crossorigin`.
  - **P7:** a aba Tática da Escalação carrega com `lazy()`. A tela abre com
    ~46% menos JS.
- **Limpezas do back-end (2026-12-10):**
  - **I4:** o CORS vem do ambiente (`backend/cors.py`): `CORS_ORIGINS`
    (lista) e `CORS_ORIGIN_REGEX` (opcional, para os previews da Vercel).
    O regex tem de ser **ancorado e restrito ao nosso projeto**: nunca
    `.*\.vercel\.app`. Sem as variáveis o padrão continua `*`, então nada
    muda até configurar na Render. O `Timing-Allow-Origin` da medição
    segue a mesma regra, inclusive o regex.
  - **I6:** `backend/env.example` lista todas as variáveis. A
    `SUPABASE_KEY` é a `service_role` e nunca vai para o front.
  - **A4:** `resolver_tatica` valida o UUID; um id inválido dá "tática não
    encontrada", e não 500.
  - **A10:** os parâmetros `limite` ganharam teto (`Query(ge, le)`), e
    `status` virou `Literal`. Mudou também o código de "clima ainda não
    disponível" (o front mostra a mesma mensagem).
  - **A12:** a contra-estratégia filtra no banco, e o desconto de punições
    roda em lote/paralelo (a F2 e o stepper continuam iguais).
  - Testes: `tests/test_limpezas.py` (29).
- **R8 (2026-12-10, front-end):** as 5 telas internas têm `loader`, que
  dispara a pré-carga sem bloquear a tela. Menu e loaders usam a mesma
  função, `lib/preCarga.ts`. Com a API em erro, a tela mostra o
  `ErroAoCarregar` como antes.
- **Plano da auditoria concluído em 2026-12-10**, exceto o que depende de
  produção ou do time:
  - medir I7 (boot) e R9 (cold start da Vercel), e medir em produção com o
    log da 5.20;
  - P8 (dividir componentes grandes), só se o Profiler apontar custo;
  - as decisões de `docs/decisoes-para-o-time.md`;
  - configurar `CORS_ORIGINS`/`CORS_ORIGIN_REGEX` na Render (I4).

## 6. Pendências e pontos em aberto

- **Performance (5.11):** commitada e já na `main` do GitHub (commits
  `c360289`, `e534a77`, `0d0e422`, `b5be178`, `544c987`). Falta medir em
  produção (Render + Supabase de verdade): os números acima são do banco local.
- **Migrações 014 e 015** (prioridade por posição, preferência de troca):
  o usuário confirmou em 2026-12-09 que já rodou as duas no Supabase.
- **Migrações 016 e 017 aplicadas** (2026-12-10): o usuário rodou as duas no
  SQL Editor e conferiu. Em `partidas` existe a coluna
  `punicoes_descontadas`, e em `pg_proc` existe a função `gravar_presenca`.
  As proteções do F1 (trava das vagas) e do F2 (desconto único) estão
  ativas em produção. Nenhuma migração pendente.
  - Dica: o SQL Editor mostra só o resultado da **última** consulta quando
    várias rodam juntas. Para conferir, rode cada `select` sozinho.
  - O usuário agora tem acesso próprio ao painel do Supabase, por convite
    para a organização.
- **Migração 018 aplicada** (2026-12-10, pelo conector do Supabase, com
  autorização explícita do usuário; ver 5.22). Conferido: as 3 views estão com
  `security_invoker=true` e só `postgres`/`service_role` têm acesso; as 3
  funções só têm EXECUTE para `postgres`/`service_role`. O verificador de
  segurança não acusa mais o ERROR das views nem o WARN das funções. Restam
  só o INFO "RLS sem política" (proposital) e o WARN de senhas vazadas.
- **Proteção contra senhas vazadas** (Supabase → Authentication): desligada;
  ligar no painel (usuário).

- **Sessão (5.19), decisões (5.18) e medição (5.20):** PRs #1
  (`perf/auditoria-e-sessao`) e #2 (`perf/medicao-rotas`) mescladas no
  `main` em 2026-12-09, por cima da `updates-breno` (5.17). No merge, as
  seções delas viraram 5.18, 5.19 e 5.20 (as 5.12 a 5.17 são do outro
  dev). Falta medir em produção depois do deploy (ver 5.20) e validar a
  sessão no app publicado.

- **Redesign (5.10):** commitado em 6 commits por tela (`bac521f` tema e
  barra de topo, `e930ab3` dashboard, `29b81e2` partidas, `bf07be8` elenco,
  `a986c15` escalação, `53bed38` login/cadastro/meu cadastro) e enviado
  direto pro `main` em 2026-11-12, a pedido; deploy de produção da Vercel
  ficou READY. Não testado: fluxo de usuário comum
  (sem ser admin), confirmar presença de verdade pelo botão novo, salvar
  escalação/PDF, diálogos de punição/lesão/atributos abertos no navegador.
  `NumberInput` continua com 36px de altura (abaixo dos 44px de toque);
  mexer nele afeta todas as telas.

- Horário e clima (5.8): validado com `tsc`/`eslint`/`pytest` limpos e
  chamadas reais à Open-Meteo (não simuladas) confirmando previsão, histórico
  recente e arquivo antigo. Sem teste de ponta a ponta com login de verdade:
  criar partida com horário e ver o clima aparecer no card, o botão de
  recarregar, e a busca automática do clima real ao marcar como realizada.
  Fica para o usuário validar.
- Jogadores antigos estão com `telefone = null`; só preenche ao editar cada um.
- `database/schema.sql` (F10, 2026-12-09): conferir no banco real as partes
  marcadas `-- conferir no banco real` (`perfis`, `jogadores.posicoes`,
  `partidas.local`/`mando`), que vieram das migrations 001–003, nunca
  versionadas.
- Ordenação das partidas: o usuário só validou o caso de jogos futuros. A
  regra para jogos passados (mais recente primeiro) foi decisão minha,
  comunicada e não contestada.
- Roadmap do README ainda aberto: upload de fotos (Supabase Storage) e filtro
  por campeonato no dashboard.
- Não havia jogador inativo cadastrado na validação de 2026-08-07: a cor do
  card inativo foi conferida pelas classes computadas, não com dado real.
- Fluxo de cadastro autoatendimento (5.2): usuário já validou ao vivo o
  caminho sem match (cadastro → cria o jogador do zero → login). Falta
  validar o caminho **com** match (cadastro com email ou telefone que já
  existe num jogador pré-cadastrado sem `perfil_id` → tela de revisão) e a
  edição do próprio jogador depois de já vinculado.
- Sem escape hatch de "não sou eu" na tela de revisão de `/meu-jogador` caso
  o match automático (email/telefone) seja um falso-positivo — ver 5.2.
- Punições (5.6): validado só até `tsc`/`eslint`/`pytest` limpos e `curl` com
  token inválido confirmando que as rotas resolvem. Sem teste com login de
  verdade: criar punição, bloqueio real na confirmação de presença (mensagem
  com motivo+prazo), desconto automático ao marcar partida como realizada, e
  o stepper de reverter jogos cumpridos. Fica para o usuário validar.
- Lesões (5.7): mesma limitação — falta validar com login de verdade o fluxo
  completo (registrar dos dois tipos, tag no elenco, bloqueio na confirmação
  de presença com a mensagem certa, marcar como recuperado, e a lesão tipo
  "próximo jogo" sumir sozinha quando essa partida for marcada como
  realizada ou cancelada).
- A posição por partida foi validada até o nível do banco (coluna aceita) e da
  UI (tag e seletor), mas ainda não houve um salvamento real ponta a ponta —
  isso mudaria dados do usuário, então ficou para ele fazer.
