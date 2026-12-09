"""
Vagas de linha na confirmação de presença: lotou, vai para a espera; e
contar + decidir + gravar é atômico (função gravar_presenca, migração 017;
no modo local, o equivalente em local_db.py sob o lock do processo).
"""

import os

os.environ["LOCAL_DB"] = "1"

import threading  # noqa: E402
import time  # noqa: E402
from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from postgrest.exceptions import APIError  # noqa: E402

import local_db  # noqa: E402

VAGAS = 10


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "vagas.db")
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
    # Partida nova, sem ninguém confirmado (a do seed já vem lotada).
    r = c.post(
        "/partidas/",
        json={
            "data": (date.today() + timedelta(days=10)).isoformat(),
            "horario": "20:00:00",
            "adversario": "Outro Time",
            "local": "trieste",
            "vagas_linha": VAGAS,
        },
        headers=admin,
    )
    assert r.status_code == 201, r.text
    jogadores = c.get("/jogadores/", headers=admin).json()
    return {
        "c": c,
        "admin": admin,
        "comum": entrar(*seed_local.COMUM),
        "partida": r.json(),
        "goleiros": [j for j in jogadores if j["posicoes"] == ["goleiro"]],
        # Kaique é o usuário comum do seed; fica de fora para os testes de autoatendimento.
        "linha": [j for j in jogadores if j["posicoes"] != ["goleiro"] and j["apelido"] != "Kaique"],
        "kaique": next(j for j in jogadores if j["apelido"] == "Kaique"),
    }


def _pelo_editor(api, jogador):
    r = api["c"].post(
        f"/partidas/{api['partida']['id']}/presenca/{jogador['id']}",
        json={"posicao": jogador["posicoes"][0]},
        headers=api["admin"],
    )
    assert r.status_code == 201, r.text
    return r.json()["status"]


def _lotar(api):
    return [_pelo_editor(api, j) for j in api["linha"][:VAGAS]]


def _confirmados_de_linha(api):
    lista = api["c"].get(f"/partidas/{api['partida']['id']}/presenca", headers=api["admin"]).json()
    return sum(1 for p in lista if p["status"] == "confirmado" and p["posicao"] != "goleiro")


def _pelo_jogador(api, status, posicao=None):
    return api["c"].post(
        f"/partidas/{api['partida']['id']}/presenca",
        json={"status": status, "posicao": posicao, "termos_aceitos": status != "ausente"},
        headers=api["comum"],
    )


# ---------------------------------------------------------------------------
# Regras
# ---------------------------------------------------------------------------
def test_lotar_as_vagas_manda_o_proximo_para_a_espera(api):
    assert _lotar(api) == ["confirmado"] * VAGAS
    assert _pelo_editor(api, api["linha"][VAGAS]) == "espera"
    assert _confirmados_de_linha(api) == VAGAS


def test_goleiro_nao_ocupa_vaga(api):
    _lotar(api)
    assert _pelo_editor(api, api["goleiros"][0]) == "confirmado"


def test_autoatendimento_lotado_vai_para_espera_e_nao_vou_e_livre(api):
    _lotar(api)
    r = _pelo_jogador(api, "confirmado", api["kaique"]["posicoes"][0])
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "espera"

    r = _pelo_jogador(api, "ausente")
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "ausente" and r.json()["posicao"] is None


def test_reconfirmar_quem_ja_esta_confirmado_nao_empurra_para_espera(api):
    _lotar(api)
    assert _pelo_editor(api, api["linha"][0]) == "confirmado"
    assert _confirmados_de_linha(api) == VAGAS


def test_promover_da_espera_continua_com_o_editor(api):
    _lotar(api)
    extra = api["linha"][VAGAS]
    assert _pelo_editor(api, extra) == "espera"
    r = api["c"].patch(
        f"/partidas/{api['partida']['id']}/presenca/{extra['id']}/status",
        json={"status": "confirmado"},
        headers=api["admin"],
    )
    assert r.status_code == 200 and r.json()["status"] == "confirmado"


def test_punicao_continua_bloqueando_antes_das_vagas(api):
    r = api["c"].post(
        f"/jogadores/{api['kaique']['id']}/punicoes",
        json={"motivo": "teste", "tipo": "jogos", "jogos_totais": 1},
        headers=api["admin"],
    )
    assert r.status_code == 201
    r = _pelo_jogador(api, "confirmado", api["kaique"]["posicoes"][0])
    assert r.status_code == 403 and "punição" in r.json()["detail"]


def test_pagamento_nao_muda_ao_reconfirmar(api):
    jogador = api["linha"][0]
    _pelo_editor(api, jogador)
    url = f"/partidas/{api['partida']['id']}/presenca/{jogador['id']}"
    assert api["c"].patch(f"{url}/pagamento", json={"status_pagamento": "pago"}, headers=api["admin"]).status_code == 200
    _pelo_editor(api, jogador)
    lista = api["c"].get(f"/partidas/{api['partida']['id']}/presenca", headers=api["admin"]).json()
    assert next(p for p in lista if p["jogador_id"] == jogador["id"])["status_pagamento"] == "pago"


# ---------------------------------------------------------------------------
# Concorrência
# ---------------------------------------------------------------------------
def _confirmar_juntos(api, jogadores):
    """Dispara `_gravar_presenca` ao mesmo tempo, uma thread por jogador."""
    from routers import presenca

    barreira = threading.Barrier(len(jogadores))
    erros = []

    def rodar(j):
        try:
            barreira.wait()
            presenca._gravar_presenca(api["partida"], j["id"], "confirmado", j["posicoes"][0], True)
        except Exception as e:  # noqa: BLE001
            erros.append(e)

    threads = [threading.Thread(target=rodar, args=(j,)) for j in jogadores]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not erros, erros


def _decisao_lenta(monkeypatch):
    """Abre uma janela entre contar e gravar, para a corrida aparecer se houver."""
    import models
    from routers import presenca

    original = models.status_com_vagas

    def lenta(*args):
        time.sleep(0.2)
        return original(*args)

    monkeypatch.setattr(models, "status_com_vagas", lenta)  # usada pelo RPC local
    monkeypatch.setattr(presenca, "status_com_vagas", lenta)  # usada pelo modo sem RPC


def test_confirmacoes_simultaneas_no_limite_nao_passam_das_vagas(api, monkeypatch):
    for j in api["linha"][: VAGAS - 1]:
        _pelo_editor(api, j)
    _decisao_lenta(monkeypatch)

    _confirmar_juntos(api, api["linha"][VAGAS - 1 : VAGAS + 3])  # 4 disputando 1 vaga

    assert _confirmados_de_linha(api) == VAGAS


class _SemRpc:
    """Banco como em produção antes da migração 017: a função não existe."""

    def __init__(self, real):
        self._real = real

    def table(self, nome):
        return self._real.table(nome)

    def rpc(self, nome, params=None):
        raise APIError({"code": "PGRST202", "message": f"Could not find the function public.{nome}"})


def test_sem_a_funcao_cai_no_modo_antigo_com_aviso(api, monkeypatch, caplog):
    from routers import presenca

    monkeypatch.setattr(presenca, "supabase", _SemRpc(presenca.supabase))
    with caplog.at_level("WARNING", logger="routers.presenca"):
        assert _lotar(api) == ["confirmado"] * VAGAS
        assert _pelo_editor(api, api["linha"][VAGAS]) == "espera"
    assert "migration_017" in caplog.text


def test_sem_a_funcao_a_corrida_volta_a_existir(api, monkeypatch):
    """Prova que o teste de concorrência pega o problema: sem trava, passa do limite."""
    from routers import presenca

    for j in api["linha"][: VAGAS - 1]:
        _pelo_editor(api, j)
    monkeypatch.setattr(presenca, "supabase", _SemRpc(presenca.supabase))
    _decisao_lenta(monkeypatch)

    _confirmar_juntos(api, api["linha"][VAGAS - 1 : VAGAS + 3])

    assert _confirmados_de_linha(api) > VAGAS


def test_outro_erro_da_funcao_nao_cai_no_modo_antigo(api, monkeypatch):
    from routers import presenca

    class _Quebrado(_SemRpc):
        def rpc(self, nome, params=None):
            raise APIError({"code": "23514", "message": "violates check constraint"})

    monkeypatch.setattr(presenca, "supabase", _Quebrado(presenca.supabase))
    with pytest.raises(APIError):
        presenca._gravar_presenca(api["partida"], api["linha"][0]["id"], "confirmado", "zagueiro", True)
