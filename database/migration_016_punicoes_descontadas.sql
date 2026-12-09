-- =========================================================
-- Migração 016: desconto de punição "por jogos" uma vez só por partida
-- Execute no SQL Editor do Supabase. É idempotente: rodar duas vezes
-- não quebra nem duplica nada.
--
-- Quando uma partida vira "realizada", a API desconta 1 jogo de cada
-- punição "por jogos" ativa (ver descontar_jogo_da_partida em
-- backend/routers/punicoes.py). Antes, se a partida voltasse para
-- "agendada" e fosse marcada como realizada de novo, o desconto acontecia
-- duas vezes. Esta marca lembra que a partida já foi contada.
--
-- Partidas que já estão "realizada" entram marcadas como descontadas: elas
-- já passaram pelo desconto antigo, e reabri-las e fechá-las de novo não
-- pode descontar outra vez.
-- =========================================================
alter table partidas
    add column if not exists punicoes_descontadas boolean not null default false;

update partidas
    set punicoes_descontadas = true
    where status = 'realizada' and not punicoes_descontadas;
