"""
PATCH de partida e de estatística: campo ausente não muda, null explícito
limpa, e null num campo obrigatório dá 422. Banco local (SQLite) em arquivo
temporário, como em test_escalacao_api.py.
"""

import os

os.environ["LOCAL_DB"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import local_db  # noqa: E402

CLIMA_FALSO = {
    "temperatura": 18.0,
    "condicao": "Céu limpo",
    "chance_chuva": 10,
    "chuva_mm": None,
    "vento": 5.0,
    "atualizado_em": "2026-12-01T12:00:00",
    "fonte": "previsao",
}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "patch.db")
    import seed_local
    from main import app
    from routers import partidas as rota_partidas

    # Nada de rede nos testes: conta as chamadas e devolve um clima fixo.
    chamadas = []

    def clima_falso(data, horario):
        chamadas.append((data, horario))
        return dict(CLIMA_FALSO)

    monkeypatch.setattr(rota_partidas, "buscar_clima", clima_falso)

    seed_local.main()
    cliente = TestClient(app)
    r = cliente.post("/auth/login", json={"email": seed_local.ADMIN[0], "password": seed_local.ADMIN[1]})
    assert r.status_code == 200
    admin = {"Authorization": f"Bearer {r.json()['access_token']}"}

    partida = cliente.get("/partidas/proximas", headers=admin).json()[0]
    jogador = cliente.get("/jogadores/", headers=admin).json()[0]
    return {"c": cliente, "admin": admin, "partida": partida, "jogador": jogador, "clima": chamadas}


def _patch_partida(api, corpo):
    return api["c"].patch(f"/partidas/{api['partida']['id']}", json=corpo, headers=api["admin"])


# ---------------------------------------------------------------------------
# Partida (F5)
# ---------------------------------------------------------------------------
def test_partida_null_limpa_campos_opcionais(api):
    r = _patch_partida(api, {"observacoes": "levar coletes", "vagas_linha": 14, "valor_quadra": 200})
    assert r.status_code == 200, r.text
    assert r.json()["observacoes"] == "levar coletes"

    r = _patch_partida(api, {"observacoes": None, "vagas_linha": None, "valor_quadra": None})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["observacoes"] is None
    assert corpo["vagas_linha"] is None
    assert corpo["valor_quadra"] is None


def test_partida_campo_ausente_nao_muda(api):
    _patch_partida(api, {"observacoes": "levar coletes", "vagas_linha": 14})
    r = _patch_partida(api, {"adversario": "Outro Time"})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["adversario"] == "Outro Time"
    assert corpo["observacoes"] == "levar coletes"
    assert corpo["vagas_linha"] == 14
    assert corpo["horario"] == api["partida"]["horario"]


@pytest.mark.parametrize(
    "campo",
    ["data", "adversario", "local", "mando", "status", "placar_suprema", "placar_adversario"],
)
def test_partida_obrigatorio_null_da_422(api, campo):
    r = _patch_partida(api, {campo: None})
    assert r.status_code == 422, r.text
    # E nada foi gravado.
    atual = api["c"].get(f"/partidas/{api['partida']['id']}", headers=api["admin"]).json()
    assert atual[campo] == api["partida"][campo]


def test_partida_corpo_vazio_continua_400(api):
    assert _patch_partida(api, {}).status_code == 400


def test_partida_horario_null_limpa_horario_e_clima_sem_buscar(api):
    # Garante um clima salvo antes (a troca de horário busca de novo).
    r = _patch_partida(api, {"horario": "21:00:00"})
    assert r.status_code == 200, r.text
    assert r.json()["clima"] is not None
    antes = len(api["clima"])

    r = _patch_partida(api, {"horario": None})
    assert r.status_code == 200, r.text
    assert r.json()["horario"] is None
    assert r.json()["clima"] is None
    assert len(api["clima"]) == antes  # nenhuma chamada à API de clima


def test_partida_sem_data_nem_horario_nao_busca_clima(api):
    _patch_partida(api, {"observacoes": None})
    _patch_partida(api, {"placar_suprema": 2})
    assert api["clima"] == []


def test_partida_horario_null_com_data_nova_nao_busca_clima(api):
    r = _patch_partida(api, {"horario": None, "data": "2030-01-10"})
    assert r.status_code == 200, r.text
    assert r.json()["data"] == "2030-01-10"
    assert api["clima"] == []


def test_partida_payload_inteiro_do_front_preserva_os_dados(api):
    """O front manda o objeto inteiro, com null só onde o formulário está vazio."""
    p = api["partida"]
    corpo = {
        "data": p["data"],
        "horario": p["horario"],
        "adversario": p["adversario"],
        "local": p["local"],
        "local_detalhe": p["local_detalhe"],
        "mando": p["mando"],
        "status": p["status"],
        "campeonato_ou_amistoso": p["campeonato_ou_amistoso"],
        "observacoes": "nova",
        "placar_suprema": p["placar_suprema"],
        "placar_adversario": p["placar_adversario"],
        "vagas_linha": p["vagas_linha"],
        "valor_quadra": p["valor_quadra"],
        "valor_arbitragem": p["valor_arbitragem"],
        "valor_goleiro": p["valor_goleiro"],
    }
    r = _patch_partida(api, corpo)
    assert r.status_code == 200, r.text
    depois = r.json()
    for campo in corpo:
        if campo != "observacoes":
            assert depois[campo] == p[campo], campo
    assert depois["observacoes"] == "nova"


# ---------------------------------------------------------------------------
# Estatística (F4)
# ---------------------------------------------------------------------------
@pytest.fixture()
def estatistica(api):
    corpo = {
        "jogador_id": api["jogador"]["id"],
        "partida_id": api["partida"]["id"],
        "posicao": api["jogador"]["posicoes"][0],
        "gols": 2,
        "minutos_jogados": 40,
        "defesas": 3,
    }
    r = api["c"].post("/estatisticas/", json=corpo, headers=api["admin"])
    assert r.status_code == 201, r.text
    return r.json()


def _patch_estat(api, est, corpo):
    return api["c"].patch(f"/estatisticas/{est['id']}", json=corpo, headers=api["admin"])


def test_estatistica_null_limpa_posicao(api, estatistica):
    assert estatistica["posicao"] is not None
    r = _patch_estat(api, estatistica, {"posicao": None, "defesas": None})
    assert r.status_code == 200, r.text
    assert r.json()["posicao"] is None
    assert r.json()["defesas"] is None


def test_estatistica_campo_ausente_nao_muda(api, estatistica):
    r = _patch_estat(api, estatistica, {"assistencias": 1})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["assistencias"] == 1
    assert corpo["gols"] == 2
    assert corpo["posicao"] == estatistica["posicao"]
    assert corpo["defesas"] == 3


@pytest.mark.parametrize(
    "campo",
    ["gols", "assistencias", "cartoes_amarelos", "cartoes_vermelhos", "minutos_jogados", "titular"],
)
def test_estatistica_obrigatorio_null_da_422(api, estatistica, campo):
    r = _patch_estat(api, estatistica, {campo: None})
    assert r.status_code == 422, r.text
    atual = api["c"].get(
        f"/estatisticas/?partida_id={api['partida']['id']}", headers=api["admin"]
    ).json()
    assert next(e for e in atual if e["id"] == estatistica["id"])[campo] == estatistica[campo]
