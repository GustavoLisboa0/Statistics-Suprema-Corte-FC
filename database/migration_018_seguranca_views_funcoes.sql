-- =========================================================
-- Migração 018: fecha as views e as funções para anon/authenticated
--
-- Contexto (banco real conferido em 2026-12-10):
-- - As 13 tabelas de `public` têm RLS ligado e nenhuma política. Só a chave
--   service_role (usada pelo backend, que ignora RLS) lê e escreve. O front
--   não fala com o Supabase direto: tudo passa pela API.
-- - As 3 views do dashboard rodavam com os direitos do dono
--   (security_invoker = false), passando por cima do RLS, e anon/authenticated
--   tinham todos os privilégios nelas. Na prática, qualquer um com a chave
--   anon podia ler o ranking via /rest/v1. O verificador de segurança do
--   Supabase acusa isso como ERROR (security_definer_view).
-- - As funções handle_novo_usuario(), rls_auto_enable() e gravar_presenca()
--   podiam ser chamadas por anon/authenticated via /rest/v1/rpc.
--
-- O que esta migração faz:
-- 1. As views passam a rodar com os direitos de quem consulta
--    (security_invoker = true) e perdem os privilégios de anon/authenticated.
-- 2. As três funções perdem o EXECUTE de public/anon/authenticated.
-- 3. A service_role continua com acesso (grant explícito, por garantia).
--
-- O que NÃO muda:
-- - O backend usa a service_role: consultar as views e chamar gravar_presenca
--   continua funcionando (ela tem BYPASSRLS e os grants das tabelas).
-- - O gatilho on_auth_user_created (handle_novo_usuario) e o event trigger
--   (rls_auto_enable) continuam disparando: o Postgres só exige EXECUTE na
--   função de um gatilho quando o gatilho é CRIADO, não quando ele dispara.
-- - Nenhuma política de RLS é criada: o modelo continua "só o backend acessa".
--
-- Idempotente: pode rodar mais de uma vez. Objeto que não existir é pulado.
-- Requer Postgres 15+ (security_invoker em view), que é o do Supabase.
-- =========================================================

-- 1. Views do dashboard
do $$
declare
    v text;
begin
    foreach v in array array['vw_artilheiros', 'vw_cartoes', 'vw_desempenho_time'] loop
        if to_regclass('public.' || v) is not null then
            execute format('alter view public.%I set (security_invoker = true)', v);
            execute format('revoke all on public.%I from anon, authenticated', v);
            execute format('grant select on public.%I to service_role', v);
        end if;
    end loop;
end $$;

-- 2. Funções
do $$
declare
    f text;
begin
    foreach f in array array[
        'public.handle_novo_usuario()',
        'public.rls_auto_enable()',
        'public.gravar_presenca(uuid, uuid, text, text, boolean)'
    ] loop
        if to_regprocedure(f) is not null then
            execute format('revoke execute on function %s from public, anon, authenticated', f);
        end if;
    end loop;

    -- A API chama gravar_presenca por RPC com a service_role.
    if to_regprocedure('public.gravar_presenca(uuid, uuid, text, text, boolean)') is not null then
        grant execute on function public.gravar_presenca(uuid, uuid, text, text, boolean) to service_role;
    end if;
end $$;

-- O PostgREST guarda o schema em cache: avisa para ele enxergar os novos privilégios.
notify pgrst, 'reload schema';

-- Para conferir depois (rodar cada select sozinho no SQL Editor):
-- select relname, reloptions from pg_class
--     where relname in ('vw_artilheiros', 'vw_cartoes', 'vw_desempenho_time');
-- select grantee, table_name, privilege_type from information_schema.role_table_grants
--     where table_name like 'vw_%' order by 2, 1;
-- select p.proname, p.proacl from pg_proc p join pg_namespace n on n.oid = p.pronamespace
--     where n.nspname = 'public'
--       and p.proname in ('handle_novo_usuario', 'rls_auto_enable', 'gravar_presenca');
