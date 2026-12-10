"""
Limpezas do plano de performance: CORS por ambiente (I4), id de tática
inválido (A4), limites e status nas listas e código do clima (A10), filtros
no banco da contra-estratégia e descontos de punição em paralelo (A12).
"""

import os

os.environ["LOCAL_DB"] = "1"

import uuid  # noqa: E402
from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import cors  # noqa: E402
import local_db  # noqa: E402
import tatica as tt  # noqa: E402
from database import supabase  # noqa: E402
from medicao import MedicaoMiddleware  # noqa: E402
from models import punicao_ativa  # noqa: E402

NOSSO_REGEX = r"^https://meuapp-[a-z0-9-]+-meutime\.vercel\.app$"
PREVIEW = "https://meuapp-git-main-abc123-meutime.vercel.app"


# ---------------------------------------------------------------------------
# I4 — CORS
# ---------------------------------------------------------------------------
@pytest.fixture()
def ambiente_cors(monkeypatch):
    def configurar(origens=None, regex=None):
        for nome, valor in (("CORS_ORIGINS", origens), ("CORS_ORIGIN_REGEX", regex)):
            if valor is None:
                monkeypatch.delenv(nome, raising=False)
            else:
                monkeypatch.setenv(nome, valor)
        return cors.origens_do_ambiente()

    return configurar


def test_sem_variaveis_continua_estrela(ambiente_cors):
    assert ambiente_cors() == (["*"], None)


def test_lista_e_regex_do_nosso_projeto(ambiente_cors):
    origens, regex = ambiente_cors(" https://front.exemplo.com/ , http://localhost:3000,", NOSSO_REGEX)
    assert origens == ["https://front.exemplo.com", "http://localhost:3000"]
    assert regex == NOSSO_REGEX


@pytest.mark.parametrize(
    "ruim",
    [
        r".*\.vercel\.app",                       # sem âncora
        r"^https://.*\.vercel\.app$",             # qualquer app da Vercel
        r"^https://[a-z0-9-]+\.vercel\.app$",     # idem
        r"^https://meuapp-[a-z0-9-]+-meutime\.vercel\.app",  # sem $
        r"^(",                                    # nem compila
    ],
)
def test_regex_largo_ou_invalido_e_ignorado(ambiente_cors, ruim):
    assert not cors.regex_seguro(ruim)
    assert ambiente_cors("https://front.exemplo.com", ruim) == (["https://front.exemplo.com"], None)
    # Sem lista e com regex ruim: falha fechada, nada de "*".
    assert ambiente_cors(None, ruim) == ([], None)


def _app_com_cors(origens, regex):
    app = FastAPI()

    @app.get("/x")
    def x():
        return {"ok": True}

    app.add_middleware(
        CORSMiddleware, allow_origins=origens, allow_origin_regex=regex,
        allow_methods=["*"], allow_headers=["*"],
    )
    app.add_middleware(MedicaoMiddleware, origens_timing=origens, regex_timing=regex)
    return TestClient(app)


@pytest.mark.parametrize(
    "origem, aceita",
    [
        (PREVIEW, True),
        ("https://front.exemplo.com", True),
        ("https://outro-projeto-abc-outro-time.vercel.app", False),
        ("https://meuapp-x-meutime.vercel.app.exemplo.com", False),
    ],
)
def test_cors_e_timing_allow_origin_seguem_lista_e_regex(origem, aceita):
    c = _app_com_cors(["https://front.exemplo.com"], NOSSO_REGEX)
    r = c.get("/x", headers={"Origin": origem})
    assert r.status_code == 200
    assert (r.headers.get("access-control-allow-origin") == origem) is aceita
    assert (r.headers.get("timing-allow-origin") == origem) is aceita


def test_estrela_continua_estrela_no_timing():
    r = _app_com_cors(["*"], None).get("/x", headers={"Origin": "https://qualquer.com"})
    assert r.headers.get("timing-allow-origin") == "*"


# ---------------------------------------------------------------------------
# API (banco local)
# ---------------------------------------------------------------------------
@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "limpezas.db")
    import seed_local
    from main import app
    from routers import partidas as rota_partidas

    monkeypatch.setattr(rota_partidas, "buscar_clima", lambda data, horario: None)  # sem rede
    seed_local.main()
    c = TestClient(app)
    r = c.post("/auth/login", json={"email": seed_local.ADMIN[0], "password": seed_local.ADMIN[1]})
    admin = {"Authorization": f"Bearer {r.json()['access_token']}"}
    partida = c.get("/partidas/proximas", headers=admin).json()[0]
    jogadores = c.get("/jogadores/", headers=admin).json()
    return {"c": c, "admin": admin, "partida": partida, "jogadores": jogadores}


# ---------------------------------------------------------------------------
# A4 — id de tática fora do formato
# ---------------------------------------------------------------------------
def test_tatica_com_id_invalido_e_desconhecida_sem_ir_ao_banco(api, monkeypatch):
    from routers import atributos

    def nao_chamar(*_a, **_k):
        raise AssertionError("não devia consultar o banco")

    monkeypatch.setattr(atributos.supabase, "table", nao_chamar)
    assert atributos.resolver_tatica("nao-e-uuid") is None
    assert atributos.resolver_tatica("123") is None


def test_gerar_com_tatica_invalida_da_422(api):
    goleiro = next(j["id"] for j in api["jogadores"] if j["posicoes"] == ["goleiro"])
    r = api["c"].post(
        f"/partidas/{api['partida']['id']}/escalacao/gerar",
        json={"goleiro_id": goleiro, "tatica": "nao-e-uuid"},
        headers=api["admin"],
    )
    assert r.status_code == 422 and r.json()["detail"] == "Tática desconhecida"


def test_tatica_salva_ainda_e_achada_pelo_id(api):
    from routers import atributos

    tid = str(uuid.uuid4())
    supabase.table("taticas").insert({"id": tid, "nome": "Minha", "plano": {}}).execute()
    assert atributos.resolver_tatica(tid)["nome"] == "Minha"
    assert atributos.resolver_tatica(tid.upper())["id"] == tid


# ---------------------------------------------------------------------------
# A10 — limites, status e clima
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "rota, limite, status",
    [
        ("/partidas/proximas", 0, 422),
        ("/partidas/proximas", 51, 422),
        ("/partidas/proximas", 50, 200),
        ("/partidas/resultados", -1, 422),
        ("/partidas/resultados", 5, 200),
        ("/estatisticas/dashboard/artilheiros", 101, 422),
        ("/estatisticas/dashboard/artilheiros", 100, 200),
        ("/estatisticas/dashboard/cartoes", 0, 422),
        ("/estatisticas/dashboard/cartoes", 10, 200),
    ],
)
def test_limites_das_listas(api, rota, limite, status):
    assert api["c"].get(f"{rota}?limite={limite}", headers=api["admin"]).status_code == status


def test_status_da_lista_de_partidas(api):
    c, h = api["c"], api["admin"]
    assert c.get("/partidas/?status=inventado", headers=h).status_code == 422
    agendadas = c.get("/partidas/?status=agendada", headers=h)
    assert agendadas.status_code == 200
    assert agendadas.json() and all(p["status"] == "agendada" for p in agendadas.json())


def test_clima_indisponivel_da_404_com_a_mesma_mensagem(api):
    r = api["c"].post(f"/partidas/{api['partida']['id']}/clima", headers=api["admin"])
    assert r.status_code == 404
    assert r.json()["detail"] == "Clima ainda não disponível para essa data."


# ---------------------------------------------------------------------------
# A12 — contra-estratégia e punições
# ---------------------------------------------------------------------------
def test_achar_adversario_igual_ao_de_antes(api):
    from routers.atributos import achar_adversario

    for nome in ("Time  Azul", "  Leões FC ", "A_B", "AXB", "100%", "Outro"):
        supabase.table("adversarios").insert({"nome": nome}).execute()

    def antigo(nome):
        alvo = (nome or "").strip().lower()
        todos = supabase.table("adversarios").select("*").execute().data or []
        return next((a for a in todos if a["nome"].strip().lower() == alvo), None)

    for busca in ("time  azul", "LEÕES fc", " a_b ", "axb", "100%", "100", "", "Ninguém"):
        assert achar_adversario(busca) == antigo(busca), busca


def test_contra_estrategia_usa_o_mesmo_historico(api):
    c, h = api["c"], api["admin"]
    nome = api["partida"]["adversario"]
    hoje = date.today()
    for i, (adv, gols) in enumerate([(nome.upper(), (2, 1)), (f"  {nome} ", (0, 3)), ("Outro", (5, 0))]):
        r = c.post(
            "/partidas/",
            json={"data": (hoje - timedelta(days=10 + i)).isoformat(), "horario": "20:00:00",
                  "adversario": adv, "local": "trieste", "status": "realizada",
                  "placar_suprema": gols[0], "placar_adversario": gols[1]},
            headers=h,
        )
        assert r.status_code == 201, r.text

    todas = supabase.table("partidas").select("*").execute().data
    anteriores = [
        p for p in todas
        if p["id"] != api["partida"]["id"]
        and (p.get("adversario") or "").strip().lower() == nome.strip().lower()
    ]
    r = c.get(f"/partidas/{api['partida']['id']}/escalacao/contra-estrategia", headers=h)
    assert r.status_code == 200
    assert r.json()["historico"] == tt.resumir_historico(anteriores)
    assert r.json()["historico"]["jogos"] == 2


def test_avancar_punicoes_igual_ao_laco_de_antes(api):
    from routers.punicoes import avancar_punicoes_por_jogos

    ids = [j["id"] for j in api["jogadores"]]
    casos = [(3, 0), (3, 2), (3, 3), (1, 0), (5, 4), (2, 5)]  # (totais, cumpridos)
    for jid, (totais, cumpridos) in zip(ids, casos):
        supabase.table("punicoes").insert(
            {"jogador_id": jid, "motivo": "m", "tipo": "jogos",
             "jogos_totais": totais, "jogos_cumpridos": cumpridos}
        ).execute()
    supabase.table("punicoes").insert(
        {"jogador_id": ids[0], "motivo": "m", "tipo": "dias",
         "termina_em": (date.today() + timedelta(days=5)).isoformat()}
    ).execute()

    antes = supabase.table("punicoes").select("*").execute().data
    esperado = {
        p["id"]: (min(p["jogos_cumpridos"] + 1, p["jogos_totais"])
                  if p["tipo"] == "jogos" and punicao_ativa(p) else p.get("jogos_cumpridos"))
        for p in antes
    }
    avancar_punicoes_por_jogos()
    depois = {p["id"]: p.get("jogos_cumpridos") for p in supabase.table("punicoes").select("*").execute().data}
    assert depois == esperado
