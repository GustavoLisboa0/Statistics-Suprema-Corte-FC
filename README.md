# Statistics Suprema Corte FC

Micro-sistema para registro de estatísticas de partidas do Suprema Corte FC (futebol amador).

## Estrutura do projeto

```
Statistics-Suprema-Corte-FC/
├── backend/
│   ├── main.py              # App FastAPI (CORS, GZip, medição, routers)
│   ├── database.py          # Conexão com Supabase (ou banco local com LOCAL_DB=1)
│   ├── models.py            # Schemas Pydantic e regras puras (rateio, punição, lesão...)
│   ├── auth.py              # Login, sessão e papéis (editor / visualizador)
│   ├── medicao.py           # Duração por rota: log + cabeçalho Server-Timing
│   ├── clima.py             # Previsão/clima real do jogo (Open-Meteo)
│   ├── escalacao.py         # Escalador automático (funções puras)
│   ├── tatica.py            # Tática, estratégia e análise do escalador
│   ├── local_db.py          # Banco local SQLite que imita o supabase-py
│   ├── local_auth.py        # Login local (contas de teste, sem Supabase)
│   ├── seed_local.py        # Dados de teste para o banco local
│   ├── seed_elenco.py       # Banco local com o elenco do time
│   ├── routers/
│   │   ├── auth.py          # /auth: login, cadastro, refresh, me
│   │   ├── jogadores.py     # CRUD de jogadores + /jogadores/meu
│   │   ├── partidas.py      # CRUD de partidas + clima
│   │   ├── estatisticas.py  # CRUD + endpoints do dashboard
│   │   ├── presenca.py      # Presença, lista de espera e pagamento
│   │   ├── punicoes.py      # Punições (só administrador)
│   │   ├── lesoes.py        # Lesões (visíveis a todos)
│   │   ├── escalacao.py     # Escalação de cada partida
│   │   └── atributos.py     # Atributos, táticas, jogadas ensaiadas, adversários
│   ├── scripts/
│   │   └── bench_escalacao.py  # Benchmark do escalador
│   ├── tests/               # pytest (rodar com LOCAL_DB=1)
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── env.example          # Variáveis de ambiente (copie para .env)
├── database/
│   ├── schema.sql           # Referência consolidada do banco (ver comentário no topo)
│   └── migration_*.sql      # Migrações, rodadas à mão no SQL Editor do Supabase
├── docs/
│   └── decisoes-para-o-time.md
├── frontend/
│   ├── src/
│   │   ├── routes/           # páginas: dashboard (index), jogadores, partidas,
│   │   │                     # escalacao, meu-jogador, login, cadastro
│   │   ├── components/       # UI (shadcn/ui em components/ui)
│   │   ├── lib/
│   │   │   ├── api.ts         # cliente HTTP para o backend
│   │   │   ├── auth.ts        # sessão e renovação do login
│   │   │   ├── football.ts    # dados + tradução de campos PT <-> EN
│   │   │   └── escalacao.ts   # dados da escalação (+ PDFs em *Pdf.ts)
│   │   ├── router.tsx
│   │   └── start.ts
│   ├── vite.config.ts
│   └── package.json
├── render.yaml              # Deploy do backend na Render
├── rodar-no-computador.bat  # Sobe backend e frontend locais (Windows, sem Supabase)
└── README.md
```

Stack do frontend: TanStack Start (React 19 + Vite + SSR) + TypeScript +
Tailwind CSS v4 + shadcn/ui. Detalhes em `frontend/README.md`.

## Rodar localmente (Windows, sem Supabase)

Dá para testar tudo no seu computador, sem criar conta no Supabase: com
`LOCAL_DB=1` o backend usa um banco SQLite (arquivo `backend/local.db`) e um
login próprio. Precisa de **Python 3.12** e **Node.js** instalados.

**Terminal 1 — backend** (PowerShell):

```powershell
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
$env:LOCAL_DB=1
python seed_local.py        # cria dados de teste (apaga o banco local antes!)
uvicorn main:app --reload
```

**Terminal 2 — frontend**:

```powershell
cd frontend
npm install
npm run dev
```

Abra o endereço que o `npm run dev` mostrar (normalmente `http://localhost:3000`).
Logins de teste criados pelo `seed_local.py` (só existem no banco local):

| Papel | Email | Senha |
|-------|-------|-------|
| Administrador (`editor`) | `admin@suprema.com` | `admin123` |
| Usuário comum (`visualizador`) | `jogador@suprema.com` | `jogador123` |

No Windows, `rodar-no-computador.bat` (na raiz) sobe backend e frontend
sozinho. Na primeira vez ele carrega o `seed_elenco.py` (elenco de exemplo,
não o `seed_local.py`), com os mesmos logins; ali o usuário comum ainda não
tem jogador vinculado.

Para rodar os testes do backend: `cd backend; $env:LOCAL_DB=1; pytest`.
O arquivo `backend/env.example` mostra as variáveis de ambiente possíveis.

## Escalador automático (4-4-2)

Menu **Escalação** no site. O administrador escolhe o jogo, confirma os
convocados (vêm da lista de presença, sem quem está punido ou lesionado),
escolhe o goleiro (fixo, nunca troca), define duração, número de
substituições e quantos jogadores trocam por vez, e clica em **Gerar**. O
sistema monta os 10 de linha (2 zagueiros, 2 laterais, 2 volantes, 2 meias e
2 atacantes) deixando os minutos parecidos e sem deixar nenhuma posição
descoberta. Dá para fixar regras ("começa jogando", "joga de zagueiro"...),
pedir outra opção, salvar e **exportar em PDF**. Usuário comum só vê a
escalação salva.

- Lógica: `backend/escalacao.py` (funções puras, testadas em `backend/tests/test_escalacao.py`).
- Rotas: `backend/routers/escalacao.py` (`/partidas/{id}/escalacao...`).
- No Supabase de verdade, rode antes `database/migration_009_escalacoes.sql`.

### V2: tempo igual, atributos, tática e contra-estratégia

- **Automático (padrão):** jogo de 90 min; o computador escolhe quantas
  substituições e quantos saem por vez para todo mundo jogar o mesmo tempo
  (minutos das trocas arredondados para cima, por causa do acréscimo). Dá para
  desligar e escolher na mão. Se as posições impedirem o tempo igual (ex.: 3
  atacantes para 2 vagas), aparece um aviso dizendo quem e como resolver.
- **Só administrador (papel `editor`):** atributos dos jogadores (velocidade,
  físico, defesa, finalização, passe, visão), nota interna do time, tática,
  estratégia e perfil de adversários. Nada disso aparece para usuário comum
  nem no PDF (as rotas devolvem 403 e a escalação salva sai sem a tática).
- **Tática** (ofensiva, defensiva, posse, contra-ataque, pressão) muda quem
  joga em cada lugar; **estratégia** muda *quando* os melhores jogam (início,
  final). O botão "Sugerir contra o adversário" usa o perfil cadastrado dele e
  o histórico de jogos.
- Lógica: `backend/tatica.py`; rotas: `backend/routers/atributos.py`.
- No Supabase de verdade, rode também `database/migration_010_atributos_taticas.sql`.

### V2.1: formações, trocas sob controle, características e regras de composição

- **Atributos e características** ficam na aba **Jogadores** (menu "⋮" do
  jogador → Atributos; só administrador). Além das 6 notas, há 16
  características (canhoto, jogo aéreo, marcador, armador, fôlego…).
- **Formações:** 4-4-2, 4-3-3, 4-5-1, 4-2-3-1, 3-5-2, 5-3-2, 3-4-3 e 5-4-1, com
  mudança durante o jogo (ex.: 4-4-2 e aos 60' vai para o 4-3-3). O botão
  "Sugerir formação" propõe uma conforme a tática.
- **Trocas:** a diferença de minutos entre os jogadores é de no máximo 5 (o ideal
  é 3 ou menos). O computador sempre mostra **várias opções** e você decide:
  "todo mundo igual" (só aparece se a diferença for pequena), "mudar de formação
  no meio do jogo" e "1, 2 ou mais jogadores jogam o jogo todo" (você pode trocar
  quem fica). O cartão mostra quantos jogadores realmente jogam o jogo todo (com
  nomes). Em "Escolher quem joga o jogo todo" aparecem só as escolhas que ficam
  em até 5 minutos de diferença, com a diferença de cada uma, por grupo (dupla ou
  trio) ou por pessoa. A formação escolhida é só a preferida: se não der para igualar o
  tempo com ela, o sistema sugere mudar de formação em uma das trocas.
- **Formação** escolhida num seletor visual (campinhos com bolinhas), com
  variações do mesmo número (ex.: 4-4-2 e 4-4-2 losango). Mudança de formação
  no jogo acontece junto com uma troca de jogadores, não cria momento extra.
- **Aba "Tática e estratégia"** (só administrador), com quatro partes:
  - **Táticas** (quadro tático, estilo FIFA): é a *orientação do time* para treino
    e jogo e **não muda a escalação**. Escolha um modelo pronto ou crie do zero:
    arraste os jogadores no campinho "com a bola" e "sem a bola", escolha o papel
    de cada um (ex.: lateral ala, volante primeiro passe), escreva uma orientação
    por lugar e ajuste o time todo (altura da defesa, pressão, largura, saída de
    bola). Dá para salvar, editar, duplicar e apagar táticas.
  - **Jogadas ensaiadas**: jogadas combinadas para um momento (escanteio a favor
    ou contra, falta, lateral, saída de bola, tiro de meta...). Monte passo a passo
    (até 8): arraste os jogadores e a bola em cada passo, escreva o que acontece e o
    que cada posição faz. Dentro de cada tática você marca quais jogadas entram.
  - **PDF de táticas**, separado do PDF da escalação, para você escolher se manda:
    o geral e as jogadas ensaiadas (para todo o grupo), só as jogadas, e/ou uma
    página por posição (que também traz o que aquela posição faz em cada jogada).
    Sem notas nem atributos.
  - **Montagem do time**: regras que **mudam a escalação**, montadas clicando no
    setor do campinho (ex.: "atacantes: pelo menos um rápido", "laterais: pelo
    menos um canhoto", "um rápido e um mais lento"). O tempo igual continua mandando.
  - **Adversário**: perfil e sugestão de modelo de tática (dá para abrir o modelo
    sugerido direto no quadro tático).
- **Quem joga** mostra a posição principal de cada jogador. Há também a formação
  4-4-2 com dois volantes e dois meias por dentro (o 4-4-2 de verdade) e o 4-4-2 meias abertos.
- **Como dividir o tempo**: só aparecem as opções que funcionam, e a lista de quem
  pode jogar o jogo todo só traz jogadores para os quais isso funciona.
- No Supabase de verdade, rode também `database/migration_012_taticas.sql` e
  `database/migration_013_jogadas_ensaiadas.sql`.
- O botão "?" no topo da página mostra os pesos usados nas contas.
- **PDF** com várias páginas: capa com plano de jogo (formação, tática,
  estratégia), titulares, banco e trocas, mais uma página por momento do jogo.
  Nunca leva atributos, notas, análise nem regras de composição.
- No Supabase de verdade, rode também `database/migration_011_caracteristicas.sql`.

## Setup

### 1. Banco de dados (Supabase)

1. Crie um projeto em [supabase.com](https://supabase.com)
2. Vá em **SQL Editor** e rode o conteúdo de `database/schema.sql`
3. Em **Project Settings → API**, copie a `URL` do projeto e a chave (`anon` para começar)

### 2. Backend (FastAPI)

```bash
cd backend
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp env.example .env           # depois edite com SUPABASE_URL e SUPABASE_KEY

uvicorn main:app --reload
```

A API sobe em `http://127.0.0.1:8000`. Documentação interativa automática em
`http://127.0.0.1:8000/docs`.

**Em produção (Render, `render.yaml`):** o Uvicorn sobe com `--no-access-log`.
No lugar do log de acesso, `backend/medicao.py` grava uma linha por
requisição (molde da rota, status e duração, sem ids, query string nem token)
e devolve o cabeçalho `Server-Timing`. Para desligar a medição, defina
`MEDICAO_ATIVA=0` nas variáveis de ambiente do serviço.

**CORS:** sem configuração, a API aceita qualquer origem. Para restringir,
defina no serviço:

- `CORS_ORIGINS`: lista separada por vírgula, por exemplo
  `https://<seu-front>.vercel.app,http://localhost:3000`;
- `CORS_ORIGIN_REGEX` (opcional), para os previews da Vercel:
  `^https://<projeto>-[a-z0-9-]+-<escopo>\.vercel\.app$`.

O regex precisa ser ancorado e casar só com o nosso projeto. Um padrão largo
como `.*\.vercel\.app` aceitaria o app de qualquer pessoa: a API o ignora e
registra um erro no log. O `Timing-Allow-Origin` da medição segue as mesmas
origens. As demais variáveis (`SUPABASE_KEY` como `service_role`, banco
local, escalação) estão descritas em `backend/env.example`.

### 3. Endpoints principais

| Método | Rota                                       | Descrição                          |
|--------|---------------------------------------------|-------------------------------------|
| GET    | `/jogadores/`                                | Lista jogadores                     |
| POST   | `/jogadores/`                                | Cria jogador                        |
| PATCH  | `/jogadores/{id}`                            | Atualiza jogador                    |
| DELETE | `/jogadores/{id}`                            | Remove jogador                      |
| GET    | `/partidas/`                                 | Lista partidas                      |
| POST   | `/partidas/`                                 | Cria partida                        |
| GET    | `/estatisticas/?partida_id=...`              | Estatísticas de uma partida         |
| POST   | `/estatisticas/`                             | Lança estatística de um jogador     |
| GET    | `/estatisticas/dashboard/artilheiros`        | Ranking de artilheiros              |
| GET    | `/estatisticas/dashboard/cartoes`            | Ranking de cartões                  |
| GET    | `/estatisticas/dashboard/desempenho-time`    | Vitórias/empates/derrotas/gols      |

### 4. Frontend

```bash
cd frontend
npm install
cp env.example .env     # ajuste VITE_API_BASE_URL se o backend não estiver em 127.0.0.1:8000
npm run dev
```

O `frontend/env.example` lista as variáveis `VITE_*`. Os valores reais (chave
PIX, link do grupo de WhatsApp, Instagram) ficam só no `.env` local, que não
é versionado, e nas variáveis de ambiente do projeto na Vercel.

Acesse `http://localhost:3000`. Com o backend rodando em paralelo
(`http://127.0.0.1:8000`), o app já carrega jogadores, partidas e o dashboard.

### 5. Autenticação (editor / visualizador)

O app tem login obrigatório, com dois papéis: **editor** (aparece na tela como
"Administrador": cria, edita e exclui) e **visualizador** ("Usuário": lê, confirma
a própria presença e edita o próprio jogador).

**Cadastro aberto (tela `/cadastro`):** qualquer pessoa cria a conta com nome,
telefone, email e senha. Toda conta nova entra como `visualizador`.

- Se já existe um jogador cadastrado pelo administrador, ainda sem conta, com
  o **mesmo email ou telefone**, a conta é vinculada a ele na hora.
- Depois do cadastro (e do login, se a conta ainda não tem jogador), a pessoa
  vai para **`/meu-jogador`**: revisa o jogador vinculado ou cria o próprio do
  zero, com nome e telefone do cadastro já preenchidos.
- Se o projeto do Supabase exigir confirmação de email, a tela avisa e o
  login só funciona depois de confirmar.

**a) Rode a migração:** a tabela `perfis` (papel de cada conta) e o gatilho
que dá `visualizador` a toda conta nova estão em `database/schema.sql`. Num
banco novo, o `schema.sql` já cria tudo; num banco antigo, rode as
`migration_*.sql` que faltarem.

**b) Promova quem administra a editor:** depois que a pessoa criar a conta
pelo `/cadastro`, pegue o UUID dela em **Authentication → Users** e rode no
SQL Editor:
```sql
update perfis set papel = 'editor' where id = 'COLE-O-UUID-AQUI';
```

**c) Pronto:** o `editor` vê os botões de criar/editar/excluir; o
`visualizador` navega, confirma presença e cuida do próprio cadastro.

## Roadmap

- [x] Backend (FastAPI + Supabase)
- [x] Frontend (jogadores, partidas + estatísticas, dashboard) — TanStack Start
- [ ] Upload de fotos de jogadores (Supabase Storage) — v2
- [x] Autenticação/login para edição (papéis editor/visualizador)
- [ ] Filtro por campeonato no dashboard
