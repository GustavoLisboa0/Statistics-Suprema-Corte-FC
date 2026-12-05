-- =========================================================
-- Migração 014: prioridade (1 a 5) de cada posição do jogador (só admin)
-- Execute no SQL Editor do Supabase. É idempotente.
-- Ex.: {"zagueiro": 5, "volante": 2}. 5 = o escalador põe nessa posição
-- sempre que possível; 1 = só se precisar. Posição sem valor usa a ordem do
-- cadastro (principal 5, segunda 3, demais 2). Fica junto dos atributos
-- (tabela interna do admin), nunca em `jogadores`.
-- =========================================================
alter table atributos_jogador
    add column if not exists prioridades jsonb not null default '{}'::jsonb;
