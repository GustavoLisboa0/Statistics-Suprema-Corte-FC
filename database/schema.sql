-- =========================================================
-- Schema: Statistics Suprema Corte FC — REFERÊNCIA CONSOLIDADA
--
-- Este arquivo descreve o banco como ele está hoje: o schema original
-- somado às migrações de `database/` (004 a 018). As partes que vieram das
-- migrações 001 a 003, nunca versionadas (tabela perfis, posicoes em array,
-- local/mando de partida), foram conferidas no banco real em 2026-12-10.
--
-- O banco real (Supabase) NÃO é criado por este arquivo: ele é migrado à mão,
-- rodando cada `migration_*.sql` no SQL Editor.
--
-- Acesso: as 13 tabelas têm RLS ligado e NENHUMA política (de propósito).
-- Só a chave service_role, usada pelo backend e que ignora RLS, lê e escreve.
-- O front nunca fala com o Supabase direto: tudo passa pela API. Por isso não
-- há `create policy` aqui. As views rodam com os direitos de quem consulta
-- (security_invoker) e as funções não podem ser chamadas por anon nem
-- authenticated (migração 018).
--
-- Serve para criar um banco NOVO do zero (rodar tudo no SQL Editor) e como
-- documentação. É idempotente: rodar duas vezes não quebra nem duplica nada.
-- =========================================================

-- Extensão necessária para gerar UUIDs
create extension if not exists "pgcrypto";

-- =========================================================
-- Tabela: perfis (papel de cada conta do Supabase Auth)
-- Valores internos: 'editor' (tela: "Administrador") e 'visualizador'
-- (tela: "Usuário"). Toda conta nova entra como 'visualizador' pelo gatilho
-- abaixo; promover a editor é um UPDATE manual (ver README).
-- =========================================================
create table if not exists perfis (
    id          uuid primary key references auth.users(id) on delete cascade,
    papel       text not null default 'visualizador'
                    check (papel in ('editor', 'visualizador')),
    created_at  timestamptz not null default now()
);

-- Cria o perfil 'visualizador' de toda conta nova (nomes iguais aos do banco real).
create or replace function handle_novo_usuario()
returns trigger as $$
begin
    insert into public.perfis (id, papel) values (new.id, 'visualizador')
        on conflict (id) do nothing;
    return new;
end;
$$ language plpgsql security definer set search_path = public;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function handle_novo_usuario();

-- Ninguém chama a função direto: o gatilho dispara sem precisar de EXECUTE
-- (migração 018).
revoke execute on function handle_novo_usuario() from public, anon, authenticated;

-- =========================================================
-- Tabela: jogadores
-- =========================================================
create table if not exists jogadores (
    id              uuid primary key default gen_random_uuid(),
    nome            text not null,
    apelido         text,
    -- Nullable de propósito: jogadores antigos não têm. A obrigatoriedade
    -- ao cadastrar é da API (JogadorCreate), nunca do banco (CLAUDE.md 4.1).
    telefone        text,
    -- Dado que casa a conta do Supabase Auth com o jogador (migração 004).
    email           text,
    -- Posições do jogador; a primeira é a principal. Máximo de 3 na API.
    -- Valores: os 13 de `Posicao` em backend/models.py. Sem default.
    posicoes        text[] not null,
    numero_camisa   integer,
    data_nascimento date,
    ativo           boolean not null default true,
    -- Vínculo com a conta, gravado na primeira vez que email/telefone casam.
    perfil_id       uuid,
    created_at      timestamptz not null default now(),

    -- O banco real tem TRÊS checks em posicoes, que se sobrepõem:
    -- - jogadores_posicoes_validas: contido nas 13 posições atuais. É a que vale.
    -- - jogadores_posicoes_check: não vazio E contido numa lista antiga de 15,
    --   que ainda aceita 'lateral' e 'meio'. Ficou para trás quando as posições
    --   foram detalhadas; a de cima já é mais restrita.
    -- - jogadores_posicoes_nao_vazio: array não vazio.
    -- Mantidas aqui como estão no banco (a expressão exata da antiga pode
    -- variar na forma, não no efeito). Limpar a duplicata é decisão à parte.
    constraint jogadores_posicoes_validas check (posicoes <@ array[
        'goleiro', 'lateral_direito', 'lateral_esquerdo', 'zagueiro',
        'volante', 'meia', 'meia_esquerda', 'meia_direita',
        'meia_atacante', 'atacante', 'ponta_esquerda', 'ponta_direita',
        'centro_avante'
    ]::text[]),
    constraint jogadores_posicoes_check check (
        cardinality(posicoes) > 0 and posicoes <@ array[
            'goleiro', 'lateral', 'lateral_direito', 'lateral_esquerdo', 'zagueiro',
            'volante', 'meio', 'meia', 'meia_esquerda', 'meia_direita',
            'meia_atacante', 'atacante', 'ponta_esquerda', 'ponta_direita',
            'centro_avante'
        ]::text[]),
    constraint jogadores_posicoes_nao_vazio check (cardinality(posicoes) > 0)
);

-- Um perfil só pode estar amarrado a um jogador, e vice-versa (migração 004).
create unique index if not exists idx_jogadores_perfil
    on jogadores (perfil_id)
    where perfil_id is not null;

-- Email é comparado sem diferenciar maiúsculas (migração 004).
create unique index if not exists idx_jogadores_email
    on jogadores (lower(email))
    where email is not null;

-- Número da camisa único entre jogadores ativos (migração 005). A API checa
-- antes e devolve mensagem amigável; o índice é a rede contra corrida.
create unique index if not exists idx_jogadores_numero_camisa_ativo
    on jogadores (numero_camisa)
    where ativo = true and numero_camisa is not null;

-- =========================================================
-- Tabela: partidas
-- =========================================================
create table if not exists partidas (
    id                      uuid primary key default gen_random_uuid(),
    data                    date not null,
    -- Obrigatório só para partida nova (PartidaCreate); antigas não têm (migração 008).
    horario                 time,
    adversario              text not null,
    local                   text not null
                                check (local in ('trieste', 'iguacu', 'outro')),
    -- Nome do campo quando local = 'outro'.
    local_detalhe           text,
    mando                   text not null default 'mandante'
                                check (mando in ('mandante', 'visitante')),
    status                  text not null default 'agendada'
                                check (status in ('agendada', 'realizada', 'cancelada')),
    placar_suprema          integer not null default 0,
    placar_adversario       integer not null default 0,
    campeonato_ou_amistoso  text,
    observacoes             text,
    -- Vagas de linha (goleiros fora da conta); null = sem limite. A API aceita 10 a 20.
    vagas_linha             integer,
    -- Custo do jogo, valores cheios. Rateio em custo_do_time() (backend/models.py).
    valor_quadra            numeric(10, 2),
    valor_arbitragem        numeric(10, 2),
    valor_goleiro           numeric(10, 2),
    -- Retorno da Open-Meteo (previsão ou clima real), lido/gravado como bloco (migração 008).
    clima                   jsonb,
    -- Já descontou 1 jogo das punições "por jogos"? Gravado na 1ª vez que a
    -- partida vira "realizada"; impede descontar de novo (migração 016).
    punicoes_descontadas    boolean not null default false,
    created_at              timestamptz not null default now()
);

-- =========================================================
-- Tabela: estatisticas_partida
-- Uma linha por jogador por partida
-- =========================================================
create table if not exists estatisticas_partida (
    id                  uuid primary key default gen_random_uuid(),
    jogador_id          uuid not null references jogadores(id) on delete cascade,
    partida_id          uuid not null references partidas(id) on delete cascade,

    -- Posição em que o jogador atuou nesta partida. Nullable: lançamentos
    -- antigos não têm o dado e o front cai na posição principal do jogador.
    posicao             text,

    gols                integer not null default 0,
    assistencias        integer not null default 0,
    cartoes_amarelos    integer not null default 0,
    cartoes_vermelhos   integer not null default 0,
    minutos_jogados     integer not null default 0,
    titular             boolean not null default false,

    -- Campos específicos de goleiro (ficam nulos para os demais jogadores)
    defesas             integer,
    gols_sofridos       integer,

    created_at          timestamptz not null default now(),

    -- Um jogador só pode ter uma linha de estatística por partida
    unique (jogador_id, partida_id)
);

-- Índices para acelerar consultas de dashboard
create index if not exists idx_estatisticas_jogador on estatisticas_partida (jogador_id);
create index if not exists idx_estatisticas_partida on estatisticas_partida (partida_id);

-- =========================================================
-- Tabela: presenca (migração 004)
-- Uma linha por jogador por partida. 'espera' existe porque o limite de
-- vagas_linha põe quem chegou depois na fila, e o editor promove.
-- =========================================================
create table if not exists presenca (
    id                uuid primary key default gen_random_uuid(),
    partida_id        uuid not null references partidas(id) on delete cascade,
    jogador_id        uuid not null references jogadores(id) on delete cascade,

    status            text not null check (status in ('confirmado', 'espera', 'ausente')),
    posicao           text,
    termos_aceitos    boolean not null default false,
    status_pagamento  text not null default 'pendente'
                        check (status_pagamento in ('pendente', 'pago')),

    created_at        timestamptz not null default now(),
    -- Sem gatilho no banco real: fica com a hora do INSERT e não muda nos
    -- UPDATEs (a migração 004 previa um gatilho, que não existe lá). A API
    -- não usa esta coluna para nada. O banco local (local_db.py) a atualiza
    -- a cada upsert, então ali o valor difere do real.
    updated_at        timestamptz not null default now(),

    -- Permite o UPSERT: reconfirmar sobrescreve em vez de duplicar.
    unique (partida_id, jogador_id),

    -- Quem vai jogar (ou está na fila) precisa ter aceitado os termos.
    constraint presenca_termos_quando_vai
        check (status = 'ausente' or termos_aceitos)
);

create index if not exists idx_presenca_partida on presenca (partida_id);
create index if not exists idx_presenca_jogador on presenca (jogador_id);

-- Confirmação atômica (migração 017): conta as vagas de linha, decide
-- confirmado/espera e grava numa transação só, com a partida travada.
-- A API chama por RPC; mesma regra de status_com_vagas() (backend/models.py).
create or replace function gravar_presenca(
    p_partida_id uuid,
    p_jogador_id uuid,
    p_status text,
    p_posicao text,
    p_termos_aceitos boolean
)
returns setof presenca
language plpgsql
set search_path = public
as $$
declare
    v_vagas integer;
    v_confirmados integer;
    v_status text := p_status;
    v_linha presenca;
begin
    select vagas_linha into v_vagas
        from partidas
        where id = p_partida_id
        for update;

    if v_status = 'confirmado'
       and p_posicao is distinct from 'goleiro'
       and coalesce(v_vagas, 0) > 0 then
        select count(*) into v_confirmados
            from presenca
            where partida_id = p_partida_id
              and status = 'confirmado'
              and posicao is distinct from 'goleiro'
              and jogador_id <> p_jogador_id;
        if v_confirmados >= v_vagas then
            v_status := 'espera';
        end if;
    end if;

    insert into presenca (partida_id, jogador_id, status, posicao, termos_aceitos)
        values (p_partida_id, p_jogador_id, v_status, p_posicao, p_termos_aceitos)
        on conflict (partida_id, jogador_id) do update
            set status = excluded.status,
                posicao = excluded.posicao,
                termos_aceitos = excluded.termos_aceitos
        returning * into v_linha;
    return next v_linha;
end;
$$;

-- Só a API (service_role) chama esta função (migração 018).
revoke execute on function gravar_presenca(uuid, uuid, text, text, boolean)
    from public, anon, authenticated;
grant execute on function gravar_presenca(uuid, uuid, text, text, boolean) to service_role;

-- =========================================================
-- Tabela: punicoes (migração 006) — só administrador
-- "Ativa" nunca é gravado: é calculado por punicao_ativa() (backend/models.py).
-- =========================================================
create table if not exists punicoes (
    id                uuid primary key default gen_random_uuid(),
    jogador_id        uuid not null references jogadores(id) on delete cascade,

    motivo            text not null,
    tipo              text not null check (tipo in ('dias', 'jogos')),

    -- Exatamente um dos dois é preenchido, de acordo com `tipo` (a API valida).
    termina_em        date,
    jogos_totais      integer,
    jogos_cumpridos   integer not null default 0,

    criado_por        uuid,
    criado_em         timestamptz not null default now()
);

create index if not exists idx_punicoes_jogador on punicoes (jogador_id);

-- =========================================================
-- Tabela: lesoes (migração 007) — autoatendimento, visível a todos
-- "Ativa" nunca é gravado: é calculado por lesao_ativa() (backend/models.py).
-- =========================================================
create table if not exists lesoes (
    id            uuid primary key default gen_random_uuid(),
    jogador_id    uuid not null references jogadores(id) on delete cascade,

    motivo        text not null,
    tipo          text not null check (tipo in ('proximo_jogo', 'data')),

    -- Exatamente um dos dois é preenchido, de acordo com `tipo` (a API valida).
    termina_em    date,
    -- Travada no registro: a próxima partida "agendada" naquele momento.
    partida_id    uuid references partidas(id) on delete set null,

    criado_em     timestamptz not null default now()
);

create index if not exists idx_lesoes_jogador on lesoes (jogador_id);

-- =========================================================
-- Tabela: escalacoes (migração 009)
-- Uma escalação salva por partida; config e resultado em jsonb.
-- =========================================================
create table if not exists escalacoes (
    id            uuid primary key default gen_random_uuid(),
    partida_id    uuid not null references partidas(id) on delete cascade,

    formacao      text not null default '4-4-2',
    config        jsonb not null default '{}'::jsonb,
    resultado     jsonb not null default '{}'::jsonb,

    criado_por    uuid,
    created_at    timestamptz not null default now()
);

create unique index if not exists idx_escalacoes_partida on escalacoes (partida_id);

-- =========================================================
-- Tabelas internas do administrador (migrações 010 a 015)
-- Só a API (service role) mexe nelas; nada disso vai para usuário comum nem PDF.
-- =========================================================

-- Atributos de 1 a 100, características, prioridade por posição e
-- preferência de troca de cada jogador.
create table if not exists atributos_jogador (
    jogador_id       uuid primary key references jogadores(id) on delete cascade,
    pace             integer check (pace between 1 and 100),
    fisico           integer check (fisico between 1 and 100),
    defesa           integer check (defesa between 1 and 100),
    finalizacao      integer check (finalizacao between 1 and 100),
    passe            integer check (passe between 1 and 100),
    visao            integer check (visao between 1 and 100),
    nota             text,
    -- Lista de textos, ex.: ["canhoto", "marcador"] (migração 011).
    caracteristicas  jsonb not null default '[]'::jsonb,
    -- {posicao: nivel 1-5}; sem valor usa a ordem do cadastro (migração 014).
    prioridades      jsonb not null default '{}'::jsonb,
    -- Quando prefere ser substituído e quanto isso pesa (migração 015).
    troca_pref       text check (troca_pref in
                         ('comeca_fora', 'primeira', 'antes_intervalo',
                          'intervalo', 'depois_intervalo', 'ultima')),
    peso_pref        integer check (peso_pref between 1 and 5),
    updated_at       timestamptz not null default now()
);

-- Nota interna do time para a escalação de uma partida.
create table if not exists escalacao_notas (
    partida_id   uuid primary key references partidas(id) on delete cascade,
    texto        text not null default '',
    updated_at   timestamptz not null default now()
);

-- Perfil de cada adversário (para a contra-estratégia).
create table if not exists adversarios (
    id           uuid primary key default gen_random_uuid(),
    nome         text not null,
    ataque       integer check (ataque between 1 and 10),
    meio         integer check (meio between 1 and 10),
    defesa       integer check (defesa between 1 and 10),
    estilo       text check (estilo in ('equilibrado','retranca','ataque','posse','contra_ataque')),
    observacoes  text,
    created_at   timestamptz not null default now()
);
create unique index if not exists idx_adversarios_nome on adversarios (lower(nome));

-- Quadro tático (só orientação; não muda a escalação) (migração 012).
create table if not exists taticas (
    id          uuid primary key default gen_random_uuid(),
    nome        text not null,
    descricao   text,
    plano       jsonb not null default '{}'::jsonb,
    created_at  timestamptz not null default now()
);

-- Jogadas ensaiadas (escanteio, falta, saída de bola...) (migração 013).
create table if not exists jogadas_ensaiadas (
    id          uuid primary key default gen_random_uuid(),
    nome        text not null,
    descricao   text,
    situacao    text not null default 'outra',
    plano       jsonb not null default '{}'::jsonb,
    created_at  timestamptz not null default now()
);

-- =========================================================
-- Segurança: RLS ligado em todas as 13 tabelas, sem nenhuma política.
-- Só a service_role (backend) acessa; anon/authenticated não leem nada.
-- No banco real, a função de event trigger rls_auto_enable() (SECURITY
-- DEFINER) liga o RLS sozinha em toda tabela nova; ela não é recriada aqui,
-- só tem o EXECUTE fechado pela migração 018.
-- =========================================================
alter table perfis               enable row level security;
alter table jogadores            enable row level security;
alter table partidas             enable row level security;
alter table estatisticas_partida enable row level security;
alter table presenca             enable row level security;
alter table punicoes             enable row level security;
alter table lesoes               enable row level security;
alter table escalacoes           enable row level security;
alter table atributos_jogador    enable row level security;
alter table escalacao_notas      enable row level security;
alter table adversarios          enable row level security;
alter table taticas              enable row level security;
alter table jogadas_ensaiadas    enable row level security;

-- =========================================================
-- Views auxiliares para o dashboard
-- (espelhadas em Python por backend/local_db.py para o banco local)
-- security_invoker = true: rodam com os direitos de quem consulta, então o
-- RLS das tabelas vale também aqui. anon/authenticated não têm acesso
-- (migração 018); a API consulta com a service_role.
-- =========================================================

-- Ranking de artilheiros
create or replace view vw_artilheiros with (security_invoker = true) as
select
    j.id as jogador_id,
    j.nome,
    j.apelido,
    coalesce(sum(e.gols), 0) as total_gols,
    coalesce(sum(e.assistencias), 0) as total_assistencias
from jogadores j
left join estatisticas_partida e on e.jogador_id = j.id
group by j.id, j.nome, j.apelido
order by total_gols desc;

-- Ranking de cartões
create or replace view vw_cartoes with (security_invoker = true) as
select
    j.id as jogador_id,
    j.nome,
    j.apelido,
    coalesce(sum(e.cartoes_amarelos), 0) as total_amarelos,
    coalesce(sum(e.cartoes_vermelhos), 0) as total_vermelhos
from jogadores j
left join estatisticas_partida e on e.jogador_id = j.id
group by j.id, j.nome, j.apelido
order by total_amarelos desc, total_vermelhos desc;

-- Desempenho geral do time (para o card do dashboard)
create or replace view vw_desempenho_time with (security_invoker = true) as
select
    count(*) as total_partidas,
    count(*) filter (where placar_suprema > placar_adversario) as vitorias,
    count(*) filter (where placar_suprema = placar_adversario) as empates,
    count(*) filter (where placar_suprema < placar_adversario) as derrotas,
    coalesce(sum(placar_suprema), 0) as gols_marcados,
    coalesce(sum(placar_adversario), 0) as gols_sofridos
from partidas
where status = 'realizada';

revoke all on vw_artilheiros, vw_cartoes, vw_desempenho_time from anon, authenticated;
grant select on vw_artilheiros, vw_cartoes, vw_desempenho_time to service_role;
