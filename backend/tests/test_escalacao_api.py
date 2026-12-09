"""Teste das rotas de escalação, usando o banco local (SQLite) em arquivo temporário."""

import os

os.environ["LOCAL_DB"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import local_db  # noqa: E402


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(local_db, "DB_PATH", tmp_path / "api.db")
    import seed_local
    from main import app

    seed_local.main()
    cliente = TestClient(app)

    def entrar(email, senha):
        r = cliente.post("/auth/login", json={"email": email, "password": senha})
        assert r.status_code == 200
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    partida = cliente.get("/partidas/proximas", headers=entrar(*seed_local.ADMIN)).json()[0]
    jogadores = cliente.get("/jogadores/", headers=entrar(*seed_local.ADMIN)).json()
    return {
        "c": cliente,
        "admin": entrar(*seed_local.ADMIN),
        "comum": entrar(*seed_local.COMUM),
        "partida": partida["id"],
        "goleiro": next(j["id"] for j in jogadores if j["posicoes"] == ["goleiro"]),
        "jogadores": jogadores,
    }


def test_fluxo_gerar_salvar_ler(api):
    c, pid = api["c"], api["partida"]
    base = f"/partidas/{pid}/escalacao"

    conv = c.get(f"{base}/convocados", headers=api["admin"])
    assert conv.status_code == 200 and len(conv.json()["convocados"]) == 16

    corpo = {"goleiro_id": api["goleiro"], "n_substituicoes": 5, "trocas_por_vez": 3}
    gerado = c.post(f"{base}/gerar", json=corpo, headers=api["admin"])
    assert gerado.status_code == 200, gerado.text
    resultado = gerado.json()["resultado"]
    assert len(resultado["titulares"]) == 11 and resultado["formacao"] == "4-4-2"
    assert len(resultado["jogadores"]) == 16  # dados públicos p/ desenhar a tela e o PDF

    # Sem salvar ainda: ninguém vê nada.
    assert c.get(base, headers=api["comum"]).status_code == 404

    salvo = c.post(base, json={"config": gerado.json()["config"], "resultado": resultado}, headers=api["admin"])
    assert salvo.status_code == 201
    assert c.post(base, json={"config": {}, "resultado": resultado}, headers=api["admin"]).status_code == 409
    assert c.put(base, json={"config": {}, "resultado": resultado}, headers=api["admin"]).status_code == 200

    lido = c.get(base, headers=api["comum"])
    assert lido.status_code == 200 and lido.json()["resultado"]["titulares"] == resultado["titulares"]


def test_usuario_comum_nao_gera_nem_salva(api):
    c, pid = api["c"], api["partida"]
    base = f"/partidas/{pid}/escalacao"
    assert c.post(f"{base}/gerar", json={"goleiro_id": api["goleiro"]}, headers=api["comum"]).status_code == 403
    assert c.post(base, json={"config": {}, "resultado": {}}, headers=api["comum"]).status_code == 403
    assert c.get(f"{base}/convocados", headers=api["comum"]).status_code == 403


def test_remover_jogadores_gera_erro_claro(api):
    c, pid = api["c"], api["partida"]
    # Tira todo mundo que joga de atacante/ponta: sobra gente, mas ninguém para o ataque.
    sem_ataque = [
        j["id"]
        for j in api["jogadores"]
        if set(j["posicoes"]) & {"atacante", "centro_avante", "ponta_direita", "ponta_esquerda"}
    ]
    # Repõe jogadores de outras funções para não cair no erro de "poucos jogadores".
    extras = [
        {"nome": f"Extra {i}", "telefone": f"(41) 98888-000{i}", "posicoes": ["zagueiro"]}
        for i in range(4)
    ]
    for e in extras:
        assert c.post("/jogadores/", json=e, headers=api["admin"]).status_code == 201
    novos = [j["id"] for j in c.get("/jogadores/", headers=api["admin"]).json() if j["nome"].startswith("Extra")]
    r = c.post(
        f"/partidas/{pid}/escalacao/gerar",
        json={"goleiro_id": api["goleiro"], "remover": sem_ataque, "incluir": novos},
        headers=api["admin"],
    )
    assert r.status_code == 422
    assert "atacante" in r.json()["detail"]


def test_jogador_com_punicao_sai_dos_convocados(api):
    c, pid = api["c"], api["partida"]
    punido = next(j for j in api["jogadores"] if j["apelido"] == "Igor")
    r = c.post(
        f"/jogadores/{punido['id']}/punicoes",
        json={"motivo": "teste", "tipo": "jogos", "jogos_totais": 2},
        headers=api["admin"],
    )
    assert r.status_code in (200, 201), r.text
    conv = c.get(f"/partidas/{pid}/escalacao/convocados", headers=api["admin"]).json()
    assert punido["id"] not in [j["id"] for j in conv["convocados"]]
    assert [b["motivo"] for b in conv["bloqueados"]] == ["punição ativa"]


# ---------------------------------------------------------------------------
# V2: atributos, tática, nota interna, contra-estratégia (tudo só do admin)
# ---------------------------------------------------------------------------
def test_rotas_internas_sao_so_do_admin(api):
    c, pid = api["c"], api["partida"]
    jid = api["jogadores"][0]["id"]
    rotas = [
        ("get", "/atributos"),
        ("put", f"/atributos/{jid}"),
        ("get", "/escalacao/catalogo"),
        ("get", f"/partidas/{pid}/escalacao/nota"),
        ("put", f"/partidas/{pid}/escalacao/nota"),
        ("get", f"/partidas/{pid}/escalacao/contra-estrategia"),
        ("get", "/adversarios"),
        ("put", "/adversarios"),
    ]
    for metodo, url in rotas:
        r = getattr(c, metodo)(url, headers=api["comum"], **({"json": {"nome": "x"}} if metodo == "put" else {}))
        assert r.status_code == 403, (metodo, url, r.status_code)
        assert getattr(c, metodo)(url).status_code in (401, 403)


def test_atributos_salvar_e_validar(api):
    c = api["c"]
    jid = api["jogadores"][0]["id"]
    ok = c.put(f"/atributos/{jid}", json={"pace": 80, "defesa": 60, "nota": "chuta bem"}, headers=api["admin"])
    assert ok.status_code == 200 and ok.json()["pace"] == 80
    c.put(f"/atributos/{jid}", json={"pace": 85}, headers=api["admin"])  # atualiza, não duplica
    lista = [a for a in c.get("/atributos", headers=api["admin"]).json() if a["jogador_id"] == jid]
    assert len(lista) == 1 and lista[0]["pace"] == 85
    assert c.put(f"/atributos/{jid}", json={"pace": 101}, headers=api["admin"]).status_code == 422
    assert c.put(f"/atributos/{jid}", json={"pace": 0}, headers=api["admin"]).status_code == 422


def test_tatica_gera_analise_e_nada_vaza_para_usuario_comum(api):
    c, pid = api["c"], api["partida"]
    base = f"/partidas/{pid}/escalacao"
    for j in api["jogadores"]:
        c.put(f"/atributos/{j['id']}", json={"pace": 70, "finalizacao": 90, "nota": "SEGREDO-ATRIBUTO"}, headers=api["admin"])
    corpo = {"goleiro_id": api["goleiro"], "tatica": "ofensiva", "estrategia": "forca_no_final"}
    g = c.post(f"{base}/gerar", json=corpo, headers=api["admin"])
    assert g.status_code == 200, g.text
    dados = g.json()
    assert dados["analise"]["tatica"] == "ofensiva" and 0 <= dados["analise"]["nota_geral"] <= 100
    # Automático por padrão: todo mundo joga (quase) o mesmo e o plano vem junto.
    res = dados["resultado"]
    minutos = [m for jid, m in res["minutos"].items() if jid != api["goleiro"] and jid not in res["reservas_goleiro"]]
    # (o elenco de teste tem posições bem presas: aqui aceitamos até uma janela de diferença)
    assert res["duracao"] == 90 and max(minutos) - min(minutos) <= 10
    assert dados["resultado"]["plano"]["cortes"] == sorted(dados["resultado"]["plano"]["cortes"])
    # No elenco de teste há 3 atacantes puros para 2 vagas: o sistema avisa o admin.
    assert any("Igor" in a and "no máximo 60" in a for a in dados["avisos"]), dados["avisos"]
    # O que vai para o PDF/usuário (resultado) não tem atributos nem análise.
    texto = str(dados["resultado"])
    assert "SEGREDO" not in texto and "finalizacao" not in texto and "analise" not in texto

    c.post(base, json={"config": dados["config"], "resultado": dados["resultado"]}, headers=api["admin"])
    c.put(f"{base}/nota", json={"texto": "NOTA-SECRETA do time"}, headers=api["admin"])
    assert c.get(f"{base}/nota", headers=api["admin"]).json()["texto"] == "NOTA-SECRETA do time"

    visto = c.get(base, headers=api["comum"])
    assert visto.status_code == 200
    bruto = visto.text
    assert "NOTA-SECRETA" not in bruto and "SEGREDO" not in bruto
    assert "forca_tatica" not in bruto and "forca_no_final" not in bruto  # nada de config interna
    assert visto.json()["config"] == {}
    # O plano de jogo (nomes e ideias) é público: entra no PDF para todos.
    assert visto.json()["resultado"]["plano_de_jogo"]["tatica"] == "Ofensiva"
    # O admin continua vendo a configuração
    assert c.get(base, headers=api["admin"]).json()["config"]["tatica"] == "ofensiva"


def test_modo_manual_ainda_funciona(api):
    c, pid = api["c"], api["partida"]
    corpo = {"goleiro_id": api["goleiro"], "automatico": False, "duracao": 60,
             "n_substituicoes": 5, "trocas_por_vez": 3}
    r = c.post(f"/partidas/{pid}/escalacao/gerar", json=corpo, headers=api["admin"])
    assert r.status_code == 200 and len(r.json()["resultado"]["janelas"]) == 6
    assert "plano" not in r.json()["resultado"]


def test_tatica_invalida_da_erro_claro(api):
    r = api["c"].post(
        f"/partidas/{api['partida']}/escalacao/gerar",
        json={"goleiro_id": api["goleiro"], "tatica": "voadora"}, headers=api["admin"],
    )
    assert r.status_code == 422


def test_contra_estrategia_usa_perfil_do_adversario(api):
    c, pid = api["c"], api["partida"]
    url = f"/partidas/{pid}/escalacao/contra-estrategia"
    vazio = c.get(url, headers=api["admin"]).json()
    assert vazio["sugestao"] is None and vazio["aviso"]
    nome = vazio["adversario"]
    salvo = c.put("/adversarios", json={"nome": nome.upper(), "ataque": 9, "meio": 5, "defesa": 5}, headers=api["admin"])
    assert salvo.status_code == 200
    # mesmo nome (sem diferenciar maiúsculas) atualiza, não duplica
    c.put("/adversarios", json={"nome": nome, "ataque": 9, "meio": 5, "defesa": 5}, headers=api["admin"])
    assert len(c.get("/adversarios", headers=api["admin"]).json()) == 1
    s = c.get(url, headers=api["admin"]).json()["sugestao"]
    assert s["tatica"] == "defensiva" and s["tatica_nome"] == "Defensiva" and s["motivos"]


def test_formacao_mudanca_composicao_e_caracteristicas(api):
    c, pid = api["c"], api["partida"]
    for j in api["jogadores"][:6]:
        r = c.put(f"/atributos/{j['id']}", json={"pace": 90, "caracteristicas": ["canhoto", "marcador"]}, headers=api["admin"])
        assert r.status_code == 200 and r.json()["caracteristicas"] == ["canhoto", "marcador"]
    assert c.put(f"/atributos/{api['jogadores'][0]['id']}", json={"caracteristicas": ["voa"]}, headers=api["admin"]).status_code == 422
    lista = c.get("/atributos", headers=api["admin"]).json()
    assert any(a["caracteristicas"] == ["canhoto", "marcador"] for a in lista)

    corpo = {
        "goleiro_id": api["goleiro"],
        "formacao": "4-3-3",
        "mudancas_formacao": [{"minuto": 60, "formacao": "4-5-1"}],
        "composicao": [{"funcao": "VOL", "tipo": "atributo", "chave": "pace", "modo": "misto"}],
        "tolerancia_minutos": 10,
        # Só para o teste ser rápido: menos combinações de troca para o
        # automático testar. Nada abaixo depende do tempo de cada um.
        "intervalo_minimo": 15,
        "max_trocas_por_vez": 2,
    }
    g = c.post(f"/partidas/{pid}/escalacao/gerar", json=corpo, headers=api["admin"])
    assert g.status_code == 200, g.text
    res = g.json()["resultado"]
    assert res["formacao"] == "4-3-3" and res["mudancas_formacao"][0]["formacao"] == "4-5-1"
    assert res["plano_de_jogo"]["regras"] and "Volantes" in res["plano_de_jogo"]["regras"][0]
    assert "pace" not in str(res)  # o número do atributo nunca sai no resultado

    for ruim in (
        {"formacao": "9-9-9"},
        {"composicao": [{"funcao": "VOL", "tipo": "atributo", "chave": "pace", "modo": "xx"}]},
        {"mudancas_formacao": [{"minuto": 50, "formacao": "0-0-0"}]},
    ):
        r = c.post(f"/partidas/{pid}/escalacao/gerar", json={"goleiro_id": api["goleiro"], **ruim}, headers=api["admin"])
        assert r.status_code == 422, ruim


def test_sugestao_de_formacao_e_catalogo(api):
    c = api["c"]
    s = c.get("/escalacao/sugestao-formacao?tatica_id=defensiva&duracao=90", headers=api["admin"]).json()
    assert s["mudancas"] == [{"minuto": 60, "formacao": "5-4-1"}] and s["motivo"]
    assert c.get("/escalacao/sugestao-formacao?tatica_id=xx", headers=api["admin"]).status_code == 422
    assert c.get("/escalacao/sugestao-formacao", headers=api["comum"]).status_code == 403
    cat = c.get("/escalacao/catalogo", headers=api["admin"]).json()
    assert {f["id"] for f in cat["formacoes"]} >= {"4-4-2", "4-5-1", "3-5-2"}
    assert cat["pesos_funcao"]["VOL"] and cat["caracteristicas"] and cat["modos_atributo"]


def test_limites_de_troca_chegam_na_api(api):
    c, pid = api["c"], api["partida"]
    corpo = {"goleiro_id": api["goleiro"], "max_momentos": 3, "intervalo_minimo": 15, "tolerancia_minutos": 20}
    r = c.post(f"/partidas/{pid}/escalacao/gerar", json=corpo, headers=api["admin"]).json()["resultado"]
    assert len(r["janelas"]) - 1 <= 3
    r2 = c.post(f"/partidas/{pid}/escalacao/gerar", json={**corpo, "quantos_fixos": 1}, headers=api["admin"]).json()["resultado"]
    assert len(r2["plano"]["fixos"]) == 1


def test_quadro_tatico_crud_e_validacao(api):
    c, pid = api["c"], api["partida"]
    plano = {
        "formacao": "4-4-2",
        "time": {"defesa": 4, "pressao": 5, "largura": 3, "saida": "curta"},
        "jogadores": {
            "LAT1": {"papel": "apoiador", "nota": "Sobe pela linha", "com_bola": {"x": 40, "y": 200}},
            "VOL1": {"papel": "marcador", "sem_bola": {"x": 150, "y": 330}},
        },
        "notas": "Pressionar a saida de bola.",
    }
    corpo = {"nome": "Pressao alta", "descricao": "Linhas altas", "plano": plano}
    # Só admin mexe nas táticas.
    assert c.post("/taticas", json=corpo, headers=api["comum"]).status_code == 403
    assert c.get("/taticas", headers=api["comum"]).status_code == 403
    # Papel que não existe para a posição, lugar inexistente e ajuste fora da faixa.
    ruim = {**corpo, "plano": {**plano, "jogadores": {"LAT1": {"papel": "referencia"}}}}
    assert c.post("/taticas", json=ruim, headers=api["admin"]).status_code == 422
    ruim = {**corpo, "plano": {**plano, "jogadores": {"ATA9": {}}}}
    assert c.post("/taticas", json=ruim, headers=api["admin"]).status_code == 422
    ruim = {**corpo, "plano": {**plano, "time": {"defesa": 9}}}
    assert c.post("/taticas", json=ruim, headers=api["admin"]).status_code == 422

    criada = c.post("/taticas", json=corpo, headers=api["admin"])
    assert criada.status_code == 201, criada.text
    tid = criada.json()["id"]
    assert criada.json()["plano"]["jogadores"]["LAT1"]["com_bola"] == {"x": 40, "y": 200}

    editada = c.put(f"/taticas/{tid}", json={**corpo, "nome": "Pressao total"}, headers=api["admin"])
    assert editada.status_code == 200 and editada.json()["nome"] == "Pressao total"
    assert [t["nome"] for t in c.get("/taticas", headers=api["admin"]).json()] == ["Pressao total"]

    catalogo = c.get("/escalacao/catalogo", headers=api["admin"]).json()
    assert catalogo["papeis"]["LAT"] and any(m["id"] == "pressao" and m["papeis"] for m in catalogo["modelos"])

    assert c.delete(f"/taticas/{tid}", headers=api["admin"]).status_code == 204
    assert c.get("/taticas", headers=api["admin"]).json() == []


def test_jogadas_ensaiadas_crud_e_validacao(api):
    c = api["c"]
    jogada = {
        "nome": "Escanteio curto",
        "descricao": "Toca e cruza",
        "situacao": "escanteio_ataque",
        "plano": {
            "formacao": "4-4-2",
            "passos": [
                {"texto": "Posicionam na area", "posicoes": {"ATA1": {"x": 180, "y": 60}}, "bola": {"x": 380, "y": 20}},
                {"texto": "Toque curto e cruza", "posicoes": {"LAT2": {"x": 330, "y": 80}}},
            ],
            "papeis": {"LAT2": "Cobra o escanteio", "ATA1": "Ataca a primeira trave"},
            "notas": "",
        },
    }
    assert c.post("/jogadas-ensaiadas", json=jogada, headers=api["comum"]).status_code == 403
    assert c.get("/jogadas-ensaiadas", headers=api["comum"]).status_code == 403
    # situação desconhecida, lugar inexistente, sem passos e passos demais
    assert c.post("/jogadas-ensaiadas", json={**jogada, "situacao": "x"}, headers=api["admin"]).status_code == 422
    ruim = {**jogada, "plano": {**jogada["plano"], "papeis": {"ATA9": "x"}}}
    assert c.post("/jogadas-ensaiadas", json=ruim, headers=api["admin"]).status_code == 422
    ruim = {**jogada, "plano": {**jogada["plano"], "passos": []}}
    assert c.post("/jogadas-ensaiadas", json=ruim, headers=api["admin"]).status_code == 422
    ruim = {**jogada, "plano": {**jogada["plano"], "passos": [{"texto": "a", "posicoes": {}}] * 9}}
    assert c.post("/jogadas-ensaiadas", json=ruim, headers=api["admin"]).status_code == 422

    criada = c.post("/jogadas-ensaiadas", json=jogada, headers=api["admin"])
    assert criada.status_code == 201, criada.text
    jid = criada.json()["id"]
    assert criada.json()["plano"]["passos"][0]["bola"] == {"x": 380, "y": 20}

    editada = c.put(f"/jogadas-ensaiadas/{jid}", json={**jogada, "nome": "Escanteio longo"}, headers=api["admin"])
    assert editada.status_code == 200 and editada.json()["nome"] == "Escanteio longo"

    # A tática guarda quais jogadas fazem parte dela.
    tatica = {
        "nome": "Com jogadas",
        "plano": {"formacao": "4-4-2", "time": {"defesa": 3, "pressao": 3, "largura": 3, "saida": "mista"}, "jogadores": {}, "jogadas": [jid]},
    }
    t = c.post("/taticas", json=tatica, headers=api["admin"])
    assert t.status_code == 201 and t.json()["plano"]["jogadas"] == [jid]
    c.delete(f"/taticas/{t.json()['id']}", headers=api["admin"])

    catalogo = c.get("/escalacao/catalogo", headers=api["admin"]).json()
    assert any(s["id"] == "escanteio_ataque" for s in catalogo["situacoes_ensaiadas"])
    assert c.delete(f"/jogadas-ensaiadas/{jid}", headers=api["admin"]).status_code == 204
    assert c.get("/jogadas-ensaiadas", headers=api["admin"]).json() == []


def test_avaliar_grupos_de_quem_joga_o_jogo_todo(api):
    c, pid = api["c"], api["partida"]
    r = c.post(
        f"/partidas/{pid}/escalacao/gerar",
        json={"goleiro_id": api["goleiro"], "avaliar_fixos": 2, "duracao": 60},
        headers=api["admin"],
    )
    assert r.status_code == 200, r.text
    grupos = r.json()["grupos"]
    assert grupos and all(len(g["fixos"]) == 2 for g in grupos)
    assert all({"diferenca_minutos", "momentos", "trocas", "aceitavel"} <= set(g) for g in grupos)
    # ordenados do melhor para o pior e ninguém repetido dentro do grupo
    difs = [g["diferenca_minutos"] for g in grupos]
    assert difs == sorted(difs)
    assert all(len(set(g["fixos"])) == 2 for g in grupos)
    # variedade: nem todo grupo tem o mesmo jogador
    assert len({i for g in grupos for i in g["fixos"]}) > 3


def test_prioridades_por_posicao_salvar_e_validar(api):
    c = api["c"]
    j = next(j for j in api["jogadores"] if "zagueiro" in j["posicoes"])
    url = f"/atributos/{j['id']}"
    ok = c.put(url, json={"prioridades": {"zagueiro": 4}}, headers=api["admin"])
    assert ok.status_code == 200, ok.text
    item = next(a for a in c.get("/atributos", headers=api["admin"]).json() if a["jogador_id"] == j["id"])
    assert item["prioridades"] == {"zagueiro": 4}
    # fora de 1–5, posição inexistente e goleiro são recusados
    assert c.put(url, json={"prioridades": {"zagueiro": 6}}, headers=api["admin"]).status_code == 422
    assert c.put(url, json={"prioridades": {"zagueiro": 0}}, headers=api["admin"]).status_code == 422
    assert c.put(url, json={"prioridades": {"pivo": 3}}, headers=api["admin"]).status_code == 422
    assert c.put(url, json={"prioridades": {"goleiro": 3}}, headers=api["admin"]).status_code == 422
    # usuário comum não vê nem salva
    assert c.put(url, json={"prioridades": {"zagueiro": 5}}, headers=api["comum"]).status_code == 403


def test_gerar_aceita_preferencia_de_troca_por_jogador(api):
    c, pid = api["c"], api["partida"]
    j = next(j for j in api["jogadores"] if j["posicoes"] != ["goleiro"])
    base = f"/partidas/{pid}/escalacao/gerar"
    ok = c.post(
        base,
        # intervalo_minimo 15: só para gerar mais rápido; o teste é que a regra é aceita.
        json={"goleiro_id": api["goleiro"], "intervalo_minimo": 15, "regras": {j["id"]: {"troca_pref": "intervalo"}}},
        headers=api["admin"],
    )
    assert ok.status_code == 200, ok.text
    ruim = c.post(
        base,
        json={"goleiro_id": api["goleiro"], "regras": {j["id"]: {"troca_pref": "quando-quiser"}}},
        headers=api["admin"],
    )
    assert ruim.status_code == 422


def test_atributos_troca_pref_e_peso_salvar_e_validar(api):
    c = api["c"]
    jid = next(j["id"] for j in api["jogadores"] if j["posicoes"] != ["goleiro"])
    url = f"/atributos/{jid}"
    ok = c.put(url, json={"troca_pref": "antes_intervalo", "peso_pref": 5}, headers=api["admin"])
    assert ok.status_code == 200, ok.text
    item = next(a for a in c.get("/atributos", headers=api["admin"]).json() if a["jogador_id"] == jid)
    assert item["troca_pref"] == "antes_intervalo" and item["peso_pref"] == 5
    assert c.put(url, json={"peso_pref": 6}, headers=api["admin"]).status_code == 422
    assert c.put(url, json={"troca_pref": "quando-quiser"}, headers=api["admin"]).status_code == 422
    assert c.put(url, json={"peso_pref": 3}, headers=api["comum"]).status_code == 403


def test_trocar_posicoes_pela_api(api):
    c, pid = api["c"], api["partida"]
    # intervalo_minimo 15: só para gerar mais rápido; qualquer escalação serve.
    gerado = c.post(
        f"/partidas/{pid}/escalacao/gerar",
        json={"goleiro_id": api["goleiro"], "intervalo_minimo": 15},
        headers=api["admin"],
    ).json()["resultado"]
    assert "_desvio_troca" not in gerado  # campo interno não vaza
    lugares = gerado["janelas"][0]["lugares"]
    a, b = lugares["ZAG1"], lugares["ZAG2"]
    corpo = {"resultado": gerado, "janela": 0, "jogador_a": a, "jogador_b": b}
    url = f"/partidas/{pid}/escalacao/trocar-posicoes"
    ok = c.post(url, json=corpo, headers=api["admin"])
    assert ok.status_code == 200, ok.text
    novo = ok.json()["resultado"]["janelas"][0]["lugares"]
    assert novo["ZAG1"] == b and novo["ZAG2"] == a
    assert c.post(url, json={**corpo, "jogador_b": api["goleiro"]}, headers=api["admin"]).status_code == 422
    assert c.post(url, json=corpo, headers=api["comum"]).status_code == 403
