-- =========================================================
-- Migração 017: confirmação de presença atômica (vagas de linha)
-- Execute no SQL Editor do Supabase. É idempotente (create or replace).
--
-- Antes, a API contava os confirmados de linha e só depois gravava a
-- presença, em duas chamadas separadas. Duas confirmações quase ao mesmo
-- tempo podiam passar das `partidas.vagas_linha` em vez de uma ir para a
-- lista de espera.
--
-- Esta função faz contar, decidir e gravar numa transação só. O
-- `select ... for update` trava a linha da partida: a segunda confirmação
-- da MESMA partida espera a primeira terminar e já conta com ela.
-- Partidas diferentes não se travam.
--
-- Regras (as mesmas de status_com_vagas() em backend/models.py):
--   * só 'confirmado' pode virar 'espera'; 'espera' e 'ausente' passam direto;
--   * goleiro não ocupa vaga (nem quando confirma, nem na contagem);
--   * vagas_linha nula ou 0 = sem limite;
--   * o próprio jogador não entra na contagem (reconfirmar não o empurra
--     para a espera).
-- Grava como o upsert da API: status, posicao e termos_aceitos; o
-- status_pagamento de quem já tinha presença não muda.
-- =========================================================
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

-- O PostgREST guarda o schema em cache: avisa para ele enxergar a função nova.
notify pgrst, 'reload schema';
