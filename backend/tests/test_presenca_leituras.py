"""
A5 e A6: leituras da presença em paralelo, jogador da conta filtrado no
banco e lesões ativas sem uma consulta por partida. As respostas têm de ser
as mesmas do código antigo (reimplementado aqui como referência).
"""

import os

os.environ["LOCAL_DB"] = "1"

import re  # noqa: E402
import uuid  # noqa: E402
from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import local_db  # noqa: E402
from database import supabase  # noqa: E402
from models import lesao_ativa  # noqa: E402
from routers import presenca  # noqa: E402


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "leituras.db")
    return supabase


def _jogador(banco, **campos):
    doc = {"id": str(uuid.uuid4()), "nome": "X", "posicoes": ["meia"], "ativo": True, **campos}
    return banco.table("jogadores").insert(doc).execute().data[0]


def _so_digitos(v):
    return re.sub(r"\D", "", v or "")


def _referencia_antiga(usuario):
    """O jogador_da_conta de antes (sem gravar): baixa todos e procura."""
    r = supabase.table("jogadores").select("*").eq("perfil_id", usuario["id"]).execute()
    if r.data:
        return r.data[0]["id"]
    email = (usuario.get("email") or "").strip().lower()
    telefone = _so_digitos(usuario.get("telefone"))
    for j in supabase.table("jogadores").select("*").execute().data or []:
        if email and (j.get("email") or "").strip().lower() == email:
            return j["id"]
        if telefone and _so_digitos(j.get("telefone")) == telefone:
            return j["id"]
    return None


def _novo(usuario):
    try:
        return presenca._achar_jogador_da_conta(usuario)["id"]
    except HTTPException as erro:
        assert erro.status_code == 403
        return None


def test_jogador_da_conta_igual_ao_de_antes(banco):
    a = _jogador(banco, email="  Ana.Silva@Exemplo.com ", telefone="(41) 99999-0001")
    b = _jogador(banco, email="a_b@exemplo.com", telefone="41999990002")
    c = _jogador(banco, email=None, telefone="(41) 9 9999-0003")
    d = _jogador(banco, email="vinculado@exemplo.com", perfil_id="conta-d")
    e = _jogador(banco, email="axb@exemplo.com")  # "a_b" não pode cair aqui
    _jogador(banco, email="100%@exemplo.com")

    casos = [
        ({"id": "u1", "email": "ana.silva@exemplo.com"}, a["id"]),         # caixa e espaços
        ({"id": "u2", "email": "a_b@exemplo.com"}, b["id"]),               # "_" literal
        ({"id": "u3", "email": "axb@exemplo.com"}, e["id"]),               # e vice-versa
        ({"id": "u4", "telefone": "(41) 99999-0003"}, c["id"]),            # outra formatação
        ({"id": "u5", "email": "nada@x.com", "telefone": "41999990001"}, a["id"]),
        ({"id": "conta-d", "email": "outro@x.com"}, d["id"]),              # perfil_id primeiro
        ({"id": "u6", "email": "100@exemplo.com"}, None),                 # "%" literal
        ({"id": "u7", "email": "ninguem@x.com", "telefone": "11911112222"}, None),
        ({"id": "u8"}, None),
    ]
    for usuario, esperado in casos:
        assert _referencia_antiga(usuario) == esperado, usuario
        assert _novo(usuario) == esperado, usuario


def test_jogador_da_conta_grava_o_vinculo(banco):
    j = _jogador(banco, email="eu@exemplo.com")
    achado = presenca.jogador_da_conta({"id": "conta-eu", "email": "eu@exemplo.com"})
    assert achado["id"] == j["id"] and achado["perfil_id"] == "conta-eu"
    lido = banco.table("jogadores").select("*").eq("id", j["id"]).execute().data[0]
    assert lido["perfil_id"] == "conta-eu"


def test_filtros_do_banco_local(banco):
    _jogador(banco, email="Um@X.com", telefone="(41) 1")
    _jogador(banco, email=None)
    def t():
        return banco.table("jogadores")

    assert len(t().select("*").ilike("email", "%um@x.com%").execute().data) == 1
    assert len(t().select("*").ilike("email", "u\\_@x.com").execute().data) == 0
    assert len(t().select("*").ilike("email", "u_@x.com").execute().data) == 1  # "_" é curinga; null não casa
    ids = [j["id"] for j in t().select("*").execute().data]
    assert len(t().select("*").in_("id", ids[:1]).execute().data) == 1
    assert t().select("*").in_("id", []).execute().data == []


# ---------------------------------------------------------------------------
# Pela rota
# ---------------------------------------------------------------------------
@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "rota.db")
    import seed_local
    from main import app
    from routers import partidas as rota_partidas

    monkeypatch.setattr(rota_partidas, "buscar_clima", lambda data, horario: None)  # sem rede
    seed_local.main()
    c = TestClient(app)

    def entrar(email, senha):
        r = c.post("/auth/login", json={"email": email, "password": senha})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    admin = entrar(*seed_local.ADMIN)
    r = c.post(
        "/partidas/",
        json={
            "data": (date.today() + timedelta(days=10)).isoformat(),
            "horario": "20:00:00",
            "adversario": "Outro Time",
            "local": "trieste",
            "vagas_linha": 10,
        },
        headers=admin,
    )
    assert r.status_code == 201, r.text
    return {"c": c, "admin": admin, "entrar": entrar, "partida": r.json()}


def _conta_nova(api, email, telefone=None):
    corpo = {"email": email, "password": "senha-123", "nome": "Novo"}
    if telefone:
        corpo["telefone"] = telefone
    r = api["c"].post("/auth/cadastro", json=corpo)
    assert r.status_code in (200, 201), r.text
    return api["entrar"](email, "senha-123")


def test_partida_inexistente_vence_e_nao_grava_vinculo(api):
    c = api["c"]
    j = c.post(
        "/jogadores/",
        json={"nome": "Pre Cadastro", "telefone": "(41) 98888-7777", "email": "pre@exemplo.com",
              "posicoes": ["meia"]},
        headers=api["admin"],
    )
    assert j.status_code == 201, j.text
    # O cadastro já casa o pré-cadastro; desfaz para testar o vínculo pela presença.
    sessao = _conta_nova(api, "pre@exemplo.com", "(41) 98888-7777")
    supabase.table("jogadores").update({"perfil_id": None}).eq("id", j.json()["id"]).execute()

    corpo = {"status": "confirmado", "posicao": "meia", "termos_aceitos": True}
    r = c.post(f"/partidas/{uuid.uuid4()}/presenca", json=corpo, headers=sessao)
    assert r.status_code == 404 and r.json()["detail"] == "Partida não encontrada"
    lido = supabase.table("jogadores").select("*").eq("id", j.json()["id"]).execute().data[0]
    assert lido["perfil_id"] is None

    # Na partida certa, confirma e grava o vínculo.
    r = c.post(f"/partidas/{api['partida']['id']}/presenca", json=corpo, headers=sessao)
    assert r.status_code == 201 and r.json()["status"] == "confirmado"
    lido = supabase.table("jogadores").select("*").eq("id", j.json()["id"]).execute().data[0]
    assert lido["perfil_id"] is not None


def test_conta_sem_jogador_continua_403(api):
    sessao = _conta_nova(api, "solto@exemplo.com", "(41) 97777-6666")
    r = api["c"].post(
        f"/partidas/{api['partida']['id']}/presenca",
        json={"status": "confirmado", "posicao": "meia", "termos_aceitos": True},
        headers=sessao,
    )
    assert r.status_code == 403 and "não está vinculada" in r.json()["detail"]


def test_lesoes_ativas_iguais_ao_algoritmo_antigo(api):
    c, admin = api["c"], api["admin"]
    partidas = c.get("/partidas/", headers=admin).json()
    por_status = {}
    for p in partidas:
        por_status.setdefault(p["status"], p["id"])
    jogadores = [j["id"] for j in c.get("/jogadores/", headers=admin).json()]
    hoje = date.today()
    lesoes = [
        {"tipo": "data", "termina_em": (hoje + timedelta(days=3)).isoformat()},
        {"tipo": "data", "termina_em": hoje.isoformat()},
        {"tipo": "data", "termina_em": (hoje - timedelta(days=1)).isoformat()},
        {"tipo": "proximo_jogo", "partida_id": api["partida"]["id"]},            # agendada
        {"tipo": "proximo_jogo", "partida_id": por_status.get("realizada")},
        {"tipo": "proximo_jogo", "partida_id": str(uuid.uuid4())},              # partida apagada
        {"tipo": "proximo_jogo", "partida_id": None},
        {"tipo": "proximo_jogo", "partida_id": api["partida"]["id"]},            # repetida
    ]
    supabase.table("lesoes").delete().eq("tipo", "data").execute()
    supabase.table("lesoes").delete().eq("tipo", "proximo_jogo").execute()
    for jid, lesao in zip(jogadores, lesoes):
        supabase.table("lesoes").insert({"jogador_id": jid, "motivo": "m", **lesao}).execute()

    def antigo():
        todas = supabase.table("lesoes").select("*").execute().data or []
        saida = []
        for lesao in todas:
            pid = lesao.get("partida_id")
            status = None
            if pid:
                r = supabase.table("partidas").select("status").eq("id", pid).execute()
                status = r.data[0]["status"] if r.data else None
            if lesao_ativa(lesao, status):
                saida.append(lesao)
        return saida

    r = c.get("/lesoes/ativas", headers=admin)
    assert r.status_code == 200
    assert r.json() == antigo()
    assert len(r.json()) == 4  # 2 por data + 2 travadas na partida agendada
