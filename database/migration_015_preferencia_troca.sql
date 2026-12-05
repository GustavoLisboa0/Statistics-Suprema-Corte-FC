-- =========================================================
-- Migração 015: preferência de troca e peso da vontade (só admin)
-- Execute no SQL Editor do Supabase. É idempotente.
-- troca_pref: quando o jogador prefere ser substituído
--   (comeca_fora | primeira | antes_intervalo | intervalo | depois_intervalo | ultima).
-- peso_pref: de 1 a 5, quanto a vontade dele pesa quando há conflito
--   (quem organiza o time = 5, convidado = 1). Vazio vale 3.
-- Ficam junto dos atributos (tabela interna do admin), nunca em `jogadores`.
-- =========================================================
alter table atributos_jogador
    add column if not exists troca_pref text
        check (troca_pref in ('comeca_fora','primeira','antes_intervalo','intervalo','depois_intervalo','ultima')),
    add column if not exists peso_pref integer check (peso_pref between 1 and 5);
