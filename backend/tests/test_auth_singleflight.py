"""Single-flight da validação de token e cliente HTTP compartilhado (auth.py)."""

import asyncio
import threading
import time

import httpx
import pytest
from fastapi import HTTPException

import auth


@pytest.fixture(autouse=True)
def _limpa_cache():
    auth.limpar_cache_usuarios()
    yield
    auth.limpar_cache_usuarios()


@pytest.fixture
def supabase_lento(monkeypatch):
    """Validação que demora 0,2 s e conta as idas ao "Supabase" (sem rede)."""
    estado = {"validar": 0, "papel": 0, "falhar": None}
    trava = threading.Lock()

    def validar(token):
        with trava:
            estado["validar"] += 1
        time.sleep(0.2)
        if estado["falhar"] is not None:
            raise HTTPException(status_code=estado["falhar"], detail="falhou")
        return {"id": f"u-{token}", "email": "a@b.c", "user_metadata": {}}

    def papel(_user_id):
        with trava:
            estado["papel"] += 1
        return "editor"

    monkeypatch.setattr(auth, "_validar_token", validar)
    monkeypatch.setattr(auth, "papel_do_usuario", papel)
    return estado


async def _varias(token, n=5):
    return await asyncio.gather(
        *(auth.usuario_atual(f"Bearer {token}") for _ in range(n)), return_exceptions=True
    )


def test_cinco_chamadas_juntas_vao_uma_vez_ao_supabase(supabase_lento):
    resultados = asyncio.run(_varias("t1"))
    assert supabase_lento["validar"] == 1 and supabase_lento["papel"] == 1
    assert all(r["id"] == "u-t1" and r["papel"] == "editor" for r in resultados)
    # cada um recebe a sua cópia
    resultados[0]["papel"] = "mexido"
    assert resultados[1]["papel"] == "editor"
    assert auth._buscas_em_andamento == {}


def test_tokens_diferentes_nao_esperam_um_pelo_outro(supabase_lento):
    async def duas():
        return await asyncio.gather(auth.usuario_atual("Bearer a"), auth.usuario_atual("Bearer b"))

    a, b = asyncio.run(duas())
    assert (a["id"], b["id"]) == ("u-a", "u-b")
    assert supabase_lento["validar"] == 2


@pytest.mark.parametrize("status", [401, 503])
def test_erro_vale_para_quem_esperava_e_nao_gruda(supabase_lento, status):
    supabase_lento["falhar"] = status
    resultados = asyncio.run(_varias("t2"))
    assert supabase_lento["validar"] == 1
    assert all(isinstance(r, HTTPException) and r.status_code == status for r in resultados)
    assert auth._buscas_em_andamento == {}
    assert auth._usuario_em_cache("t2") is None

    # A próxima tentativa vai de novo ao Supabase e agora dá certo.
    supabase_lento["falhar"] = None
    assert asyncio.run(auth.usuario_atual("Bearer t2"))["id"] == "u-t2"
    assert supabase_lento["validar"] == 2


def test_quem_desiste_nao_cancela_a_busca_dos_outros(supabase_lento):
    async def cenario():
        primeira = asyncio.ensure_future(auth.usuario_atual("Bearer t3"))
        segunda = asyncio.ensure_future(auth.usuario_atual("Bearer t3"))
        await asyncio.sleep(0.05)
        primeira.cancel()
        return await segunda

    assert asyncio.run(cenario())["id"] == "u-t3"
    assert supabase_lento["validar"] == 1


def test_cliente_http_e_reaproveitado(monkeypatch):
    monkeypatch.setattr(auth, "_cliente_http", None)
    primeiro = auth._cliente()
    try:
        assert isinstance(primeiro, httpx.Client)
        assert auth._cliente() is primeiro
    finally:
        primeiro.close()
