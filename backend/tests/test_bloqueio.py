"""
Regra única de bloqueio por punição/lesão (models.py), usada pela
confirmação de presença e pela lista de convocados da escalação.
"""

import os

os.environ["LOCAL_DB"] = "1"

from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import local_db  # noqa: E402
from models import lesao_que_bloqueia, punicao_que_bloqueia  # noqa: E402

HOJE = date.today()
J = "jogador-1"
OUTRO = "jogador-2"
PARTIDA = {"id": "partida-1", "status": "agendada", "data": (HOJE + timedelta(days=7)).isoformat()}


def _dia(delta: int) -> str:
    return (HOJE + timedelta(days=delta)).isoformat()


# ---------------------------------------------------------------------------
# Unidade: punição
# ---------------------------------------------------------------------------
def test_punicao_por_dias_ativa_bloqueia():
    p = {"jogador_id": J, "tipo": "dias", "termina_em": _dia(1)}
    assert punicao_que_bloqueia(J, [p]) is p


def test_punicao_por_dias_vencida_nao_bloqueia():
    assert punicao_que_bloqueia(J, [{"jogador_id": J, "tipo": "dias", "termina_em": _dia(-1)}]) is None


def test_punicao_por_jogos_pendente_bloqueia_e_cumprida_nao():
    pendente = {"jogador_id": J, "tipo": "jogos", "jogos_totais": 2, "jogos_cumpridos": 1}
    cumprida = {"jogador_id": J, "tipo": "jogos", "jogos_totais": 2, "jogos_cumpridos": 2}
    assert punicao_que_bloqueia(J, [cumprida, pendente]) is pendente
    assert punicao_que_bloqueia(J, [cumprida]) is None


def test_punicao_de_outro_jogador_nao_bloqueia():
    p = {"jogador_id": OUTRO, "tipo": "jogos", "jogos_totais": 2, "jogos_cumpridos": 0}
    assert punicao_que_bloqueia(J, [p]) is None


# ---------------------------------------------------------------------------
# Unidade: lesão
# ---------------------------------------------------------------------------
def test_lesao_proximo_jogo_bloqueia_so_a_partida_travada():
    lesao = {"jogador_id": J, "tipo": "proximo_jogo", "partida_id": PARTIDA["id"]}
    assert lesao_que_bloqueia(J, PARTIDA, [lesao]) is lesao
    outra = {**PARTIDA, "id": "partida-2"}
    assert lesao_que_bloqueia(J, outra, [lesao]) is None


def test_lesao_proximo_jogo_deixa_de_valer_se_partida_nao_esta_agendada():
    lesao = {"jogador_id": J, "tipo": "proximo_jogo", "partida_id": PARTIDA["id"]}
    for status in ("realizada", "cancelada"):
        assert lesao_que_bloqueia(J, {**PARTIDA, "status": status}, [lesao]) is None


def test_lesao_ate_data_bloqueia_partida_dentro_do_prazo():
    lesao = {"jogador_id": J, "tipo": "data", "termina_em": PARTIDA["data"]}  # último dia conta
    assert lesao_que_bloqueia(J, PARTIDA, [lesao]) is lesao


def test_lesao_ate_data_nao_bloqueia_partida_depois_do_prazo():
    lesao = {"jogador_id": J, "tipo": "data", "termina_em": _dia(2)}
    assert lesao_que_bloqueia(J, PARTIDA, [lesao]) is None


def test_lesao_ate_data_vencida_nao_bloqueia():
    lesao = {"jogador_id": J, "tipo": "data", "termina_em": _dia(-1)}
    assert lesao_que_bloqueia(J, {**PARTIDA, "data": _dia(-3)}, [lesao]) is None


def test_lesao_de_outro_jogador_nao_bloqueia():
    lesao = {"jogador_id": OUTRO, "tipo": "data", "termina_em": _dia(30)}
    assert lesao_que_bloqueia(J, PARTIDA, [lesao]) is None


# ---------------------------------------------------------------------------
# Presença e escalação dão o mesmo resultado para o mesmo jogador
# ---------------------------------------------------------------------------
@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "bloqueio.db")
    import seed_local
    from main import app

    seed_local.main()
    cliente = TestClient(app)

    def entrar(email, senha):
        r = cliente.post("/auth/login", json={"email": email, "password": senha})
        assert r.status_code == 200
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    admin = entrar(*seed_local.ADMIN)
    partida = cliente.get("/partidas/proximas", headers=admin).json()[0]
    # O usuário comum do seed é o "Kaique", confirmado na partida.
    jogador = next(j for j in cliente.get("/jogadores/", headers=admin).json() if j["apelido"] == "Kaique")
    return {"c": cliente, "admin": admin, "comum": entrar(*seed_local.COMUM), "partida": partida, "jogador": jogador}


CENARIOS = {
    "punicao_dias": ("punicoes", {"motivo": "teste", "tipo": "dias", "termina_em": _dia(3)}, True),
    "punicao_jogos": ("punicoes", {"motivo": "teste", "tipo": "jogos", "jogos_totais": 1}, True),
    "lesao_proximo_jogo": ("lesoes", {"motivo": "tornozelo", "tipo": "proximo_jogo"}, True),
    "lesao_ate_data_cobre_o_jogo": ("lesoes", {"motivo": "joelho", "tipo": "data", "termina_em": _dia(10)}, True),
    "lesao_ate_data_antes_do_jogo": ("lesoes", {"motivo": "joelho", "tipo": "data", "termina_em": _dia(1)}, False),
    "sem_registro": (None, None, False),
}


@pytest.mark.parametrize("cenario", list(CENARIOS))
def test_presenca_e_escalacao_concordam(api, cenario):
    c, pid, jid = api["c"], api["partida"]["id"], api["jogador"]["id"]
    tabela, corpo, deve_bloquear = CENARIOS[cenario]
    if tabela:
        r = c.post(f"/jogadores/{jid}/{tabela}", json=corpo, headers=api["admin"])
        assert r.status_code == 201, r.text

    # Escalação, com a lista do elenco carregada de uma vez.
    conv = c.get(f"/partidas/{pid}/escalacao/convocados", headers=api["admin"]).json()
    bloqueado_na_escalacao = jid in [b["id"] for b in conv["bloqueados"]]
    assert bloqueado_na_escalacao != (jid in [j["id"] for j in conv["convocados"]])

    # Presença, confirmando como o próprio jogador.
    r = c.post(
        f"/partidas/{pid}/presenca",
        json={"status": "confirmado", "posicao": api["jogador"]["posicoes"][0], "termos_aceitos": True},
        headers=api["comum"],
    )
    assert r.status_code in (201, 403), r.text
    bloqueado_na_presenca = r.status_code == 403

    assert bloqueado_na_presenca == bloqueado_na_escalacao == deve_bloquear
