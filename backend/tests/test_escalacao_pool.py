"""
Execução em paralelo do escalador (`escalacao._rodar_em_paralelo`): nº de
processos por env, prazo global do lote, erro claro no estouro e resultado
idêntico com e sem pool.
"""

import os

os.environ["LOCAL_DB"] = "1"

import time  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import escalacao  # noqa: E402
import local_db  # noqa: E402
from escalacao import (  # noqa: E402
    EscalacaoDemorada,
    MSG_DEMORADA,
    avaliar_grupos_de_fixos,
    opcoes_de_trocas,
)

CICLO = [
    ["zagueiro", "lateral_direito"], ["zagueiro", "volante"], ["lateral_esquerdo", "zagueiro"],
    ["lateral_direito", "meia"], ["volante", "meia"], ["volante", "zagueiro"],
    ["meia", "atacante"], ["meia_esquerda", "volante"], ["atacante", "meia"],
    ["centro_avante", "atacante"], ["ponta_direita", "lateral_direito"],
    ["ponta_esquerda", "lateral_esquerdo"], ["meia_atacante", "atacante"],
    ["zagueiro", "lateral_esquerdo"], ["volante", "meia"], ["atacante", "ponta_direita"],
]


def elenco(n):
    ps = [["goleiro"]] + CICLO[: n - 1]
    return [{"id": f"J{i}", "nome": f"J{i}", "posicoes": p} for i, p in enumerate(ps)]


# Trabalho falso para o pool. Fica no nível do módulo para o processo filho
# (spawn) conseguir importá-lo.
def _dorme(argumentos):
    time.sleep(argumentos[2]["dormir"])
    return {"dormiu": argumentos[2]["dormir"]}


@pytest.fixture(autouse=True)
def pool_limpo():
    escalacao._descartar_piscina(escalacao._PISCINA)
    yield
    escalacao._descartar_piscina(escalacao._PISCINA)


def test_processos_e_prazo_vem_do_ambiente(monkeypatch):
    monkeypatch.delenv("ESCALACAO_PROCESSOS", raising=False)
    monkeypatch.delenv("ESCALACAO_PRAZO_S", raising=False)
    assert escalacao._processos_do_pool() == 3  # padrão igual ao de antes
    assert escalacao._prazo_do_lote() == 600.0
    monkeypatch.setenv("ESCALACAO_PROCESSOS", "2")
    monkeypatch.setenv("ESCALACAO_PRAZO_S", "45")
    assert escalacao._processos_do_pool() == 2
    assert escalacao._prazo_do_lote() == 45.0
    monkeypatch.setenv("ESCALACAO_PROCESSOS", "abc")
    monkeypatch.setenv("ESCALACAO_PRAZO_S", "0")
    assert escalacao._processos_do_pool() == 3
    assert escalacao._prazo_do_lote() == 600.0


def test_contexto_e_spawn():
    assert escalacao._contexto_mp().get_start_method() == "spawn"


def test_prazo_estourado_da_erro_claro_e_nao_refaz_em_serie(monkeypatch):
    monkeypatch.setenv("ESCALACAO_PROCESSOS", "2")
    monkeypatch.setenv("ESCALACAO_PRAZO_S", "1")
    monkeypatch.setattr(escalacao, "_gerar_ou_none", _dorme)
    trabalhos = [(None, None, {"dormir": 30}) for _ in range(3)]

    inicio = time.monotonic()
    with pytest.raises(EscalacaoDemorada) as erro:
        escalacao._rodar_em_paralelo(trabalhos)
    gasto = time.monotonic() - inicio

    assert str(erro.value) == MSG_DEMORADA
    # Refazer em série levaria 90 s; esperar os filhos, 30 s.
    assert gasto < 15, gasto
    # O pool foi descartado e os filhos, encerrados.
    assert escalacao._PISCINA is None


def test_prazo_estourado_encerra_os_processos_filhos(monkeypatch):
    monkeypatch.setenv("ESCALACAO_PROCESSOS", "2")
    monkeypatch.setenv("ESCALACAO_PRAZO_S", "1")
    monkeypatch.setattr(escalacao, "_gerar_ou_none", _dorme)
    piscina = escalacao._piscina(2)
    with pytest.raises(EscalacaoDemorada):
        escalacao._rodar_em_paralelo([(None, None, {"dormir": 30}) for _ in range(2)])
    filhos = list((piscina._processes or {}).values())
    limite = time.monotonic() + 10
    while any(f.is_alive() for f in filhos) and time.monotonic() < limite:
        time.sleep(0.1)
    assert not any(f.is_alive() for f in filhos)


def test_dentro_do_prazo_devolve_na_ordem(monkeypatch):
    monkeypatch.setenv("ESCALACAO_PROCESSOS", "2")
    monkeypatch.setenv("ESCALACAO_PRAZO_S", "60")
    monkeypatch.setattr(escalacao, "_gerar_ou_none", _dorme)
    res = escalacao._rodar_em_paralelo([(None, None, {"dormir": d}) for d in (0.3, 0, 0.1)])
    assert [r["dormiu"] for r in res] == [0.3, 0, 0.1]
    assert escalacao._PISCINA is not None  # reaproveitado na próxima geração


def test_um_processo_roda_em_serie_sem_pool(monkeypatch):
    monkeypatch.setenv("ESCALACAO_PROCESSOS", "1")
    ops = opcoes_de_trocas(elenco(14), "J0", duracao=90, intervalo_minimo=3, tolerancia=1)
    assert ops and ops[0]["quantos_fixos"] == 0
    assert escalacao._PISCINA is None


@pytest.mark.parametrize("semente", [7])
def test_resultado_igual_com_e_sem_pool(monkeypatch, semente):
    entrada = dict(duracao=90, intervalo_minimo=3, tolerancia=1, semente=semente)

    monkeypatch.setenv("ESCALACAO_PROCESSOS", "1")
    sem_pool = opcoes_de_trocas(elenco(14), "J0", **entrada)
    grupos_sem = avaliar_grupos_de_fixos(elenco(14), "J0", 1, **entrada)

    monkeypatch.setenv("ESCALACAO_PROCESSOS", "3")
    com_pool = opcoes_de_trocas(elenco(14), "J0", **entrada)
    grupos_com = avaliar_grupos_de_fixos(elenco(14), "J0", 1, **entrada)
    assert escalacao._PISCINA is not None  # passou mesmo pelo pool

    assert com_pool == sem_pool
    assert grupos_com == grupos_sem


# ---------------------------------------------------------------------------
# Rota: prazo estourado vira 503 com mensagem em português
# ---------------------------------------------------------------------------
@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "api.db")
    import seed_local
    from main import app

    seed_local.main()
    cliente = TestClient(app)
    r = cliente.post("/auth/login", json={"email": seed_local.ADMIN[0], "password": seed_local.ADMIN[1]})
    admin = {"Authorization": f"Bearer {r.json()['access_token']}"}
    partida = cliente.get("/partidas/proximas", headers=admin).json()[0]
    jogadores = cliente.get("/jogadores/", headers=admin).json()
    return {
        "c": cliente,
        "admin": admin,
        "url": f"/partidas/{partida['id']}/escalacao/gerar",
        "goleiro": next(j["id"] for j in jogadores if j["posicoes"] == ["goleiro"]),
    }


def _estoura(_trabalhos):
    raise EscalacaoDemorada(MSG_DEMORADA)


@pytest.mark.parametrize(
    "extra",
    [{"automatico": True, "comparar_opcoes": True}, {"avaliar_fixos": 2, "duracao": 60}],
)
def test_rota_gerar_responde_503_no_estouro(api, monkeypatch, extra):
    monkeypatch.setattr(escalacao, "_rodar_em_paralelo", _estoura)
    r = api["c"].post(api["url"], json={"goleiro_id": api["goleiro"], **extra}, headers=api["admin"])
    assert r.status_code == 503
    assert r.json()["detail"] == MSG_DEMORADA
