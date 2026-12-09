"""
Desconto automático de punição "por jogos": no máximo uma vez por partida,
mesmo que ela vire "realizada" mais de uma vez. Banco local (SQLite) em
arquivo temporário, como em test_escalacao_api.py.
"""

import os

os.environ["LOCAL_DB"] = "1"

from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import local_db  # noqa: E402


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "punicoes.db")
    import seed_local
    from main import app
    from routers import partidas as rota_partidas

    monkeypatch.setattr(rota_partidas, "buscar_clima", lambda data, horario: None)  # sem rede

    seed_local.main()
    c = TestClient(app)
    r = c.post("/auth/login", json={"email": seed_local.ADMIN[0], "password": seed_local.ADMIN[1]})
    admin = {"Authorization": f"Bearer {r.json()['access_token']}"}

    partida = c.get("/partidas/proximas", headers=admin).json()[0]["id"]
    jogador = next(j for j in c.get("/jogadores/", headers=admin).json() if j["apelido"] == "Igor")
    r = c.post(
        f"/jogadores/{jogador['id']}/punicoes",
        json={"motivo": "teste", "tipo": "jogos", "jogos_totais": 3},
        headers=admin,
    )
    assert r.status_code == 201, r.text
    return {"c": c, "admin": admin, "partida": partida, "jogador": jogador["id"], "punicao": r.json()["id"]}


def _status(api, partida, status):
    r = api["c"].patch(f"/partidas/{partida}", json={"status": status}, headers=api["admin"])
    assert r.status_code == 200, r.text


def _cumpridos(api):
    lista = api["c"].get(f"/jogadores/{api['jogador']}/punicoes", headers=api["admin"]).json()
    return next(p for p in lista if p["id"] == api["punicao"])["jogos_cumpridos"]


def _nova_partida(api):
    corpo = {
        "data": (date.today() + timedelta(days=14)).isoformat(),
        "horario": "20:00:00",
        "adversario": "Outro Time",
        "local": "trieste",
    }
    r = api["c"].post("/partidas/", json=corpo, headers=api["admin"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_virar_realizada_duas_vezes_desconta_uma(api):
    _status(api, api["partida"], "realizada")
    assert _cumpridos(api) == 1
    _status(api, api["partida"], "agendada")
    assert _cumpridos(api) == 1  # voltar não devolve o desconto
    _status(api, api["partida"], "realizada")
    assert _cumpridos(api) == 1  # e marcar de novo não desconta outra vez


def test_editar_partida_ja_realizada_nao_desconta(api):
    _status(api, api["partida"], "realizada")
    r = api["c"].patch(f"/partidas/{api['partida']}", json={"placar_suprema": 3}, headers=api["admin"])
    assert r.status_code == 200
    assert _cumpridos(api) == 1


def test_duas_partidas_diferentes_descontam_duas(api):
    outra = _nova_partida(api)
    _status(api, api["partida"], "realizada")
    _status(api, outra, "realizada")
    assert _cumpridos(api) == 2


def test_ajuste_manual_do_admin_continua_valendo(api):
    _status(api, api["partida"], "realizada")
    assert _cumpridos(api) == 1

    # O admin desfaz o desconto pelo stepper; reabrir e fechar a mesma partida
    # não passa por cima do ajuste dele.
    r = api["c"].patch(
        f"/jogadores/{api['jogador']}/punicoes/{api['punicao']}",
        json={"jogos_cumpridos": 0},
        headers=api["admin"],
    )
    assert r.status_code == 200, r.text
    _status(api, api["partida"], "agendada")
    _status(api, api["partida"], "realizada")
    assert _cumpridos(api) == 0

    # Uma partida nova continua descontando normalmente.
    _status(api, _nova_partida(api), "realizada")
    assert _cumpridos(api) == 1


def test_partida_nao_expoe_a_marca_interna(api):
    _status(api, api["partida"], "realizada")
    partida = api["c"].get(f"/partidas/{api['partida']}", headers=api["admin"]).json()
    assert "punicoes_descontadas" not in partida


def test_sem_a_coluna_desconta_como_antes_e_nao_quebra(monkeypatch):
    """Antes da migração 016: gravar a marca falha, mas o desconto acontece."""
    from routers import punicoes

    chamadas = []

    class TabelaSemColuna:
        def update(self, *_a, **_k):
            raise RuntimeError("column partidas.punicoes_descontadas does not exist")

    class Banco:
        def table(self, nome):
            assert nome == "partidas"
            return TabelaSemColuna()

    monkeypatch.setattr(punicoes, "supabase", Banco())
    monkeypatch.setattr(punicoes, "avancar_punicoes_por_jogos", lambda: chamadas.append(1))

    # Linha lida com select("*") num banco sem a coluna: a chave nem existe.
    assert punicoes.descontar_jogo_da_partida("p1", {"status": "agendada"}) is True
    assert chamadas == [1]
    # Com a marca já gravada, não desconta.
    assert punicoes.descontar_jogo_da_partida("p1", {"punicoes_descontadas": True}) is False
    assert chamadas == [1]
