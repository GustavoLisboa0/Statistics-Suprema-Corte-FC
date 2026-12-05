"""Testes do escalador 4-4-2 (funções puras, sem banco)."""

import pytest

from escalacao import (
    POSICAO_PARA_FUNCAO,
    SLOTS,
    EscalacaoInviavel,
    funcoes_do_jogador,
    gerar_escalacao,
    montar_janelas,
)

# Elenco equilibrado: 3 jogadores para cada função + 1 coringa + 2 goleiros.
ELENCO = [
    ("G1", ["goleiro"]),
    ("G2", ["goleiro"]),
    ("Z1", ["zagueiro"]),
    ("Z2", ["zagueiro"]),
    ("Z3", ["zagueiro", "lateral_direito"]),
    ("L1", ["lateral_direito"]),
    ("L2", ["lateral_esquerdo"]),
    ("L3", ["lateral_esquerdo", "zagueiro"]),
    ("V1", ["volante"]),
    ("V2", ["volante"]),
    ("V3", ["volante", "meia"]),
    ("M1", ["meia"]),
    ("M2", ["meia_esquerda"]),
    ("M3", ["meia_atacante", "atacante"]),
    ("A1", ["atacante"]),
    ("A2", ["centro_avante"]),
    ("A3", ["ponta_direita", "ponta_esquerda"]),
]


def jogadores(elenco=ELENCO):
    return [{"id": n, "nome": n, "posicoes": p} for n, p in elenco]


def todas_as_janelas(r):
    return r["janelas"]


def funcoes_permitidas(nome, elenco=ELENCO):
    posicoes = dict(elenco)[nome]
    return set(funcoes_do_jogador(posicoes))


def test_mapeia_as_13_posicoes():
    from models import Posicao
    from typing import get_args

    assert set(POSICAO_PARA_FUNCAO) == set(get_args(Posicao))


def test_442_completo_em_toda_janela():
    r = gerar_escalacao(jogadores(), "G1", duracao=60, n_substituicoes=5, trocas_por_vez=2)
    assert r["formacao"] == "4-4-2"
    assert len(r["janelas"]) == 6
    for janela in r["janelas"]:
        lugares = janela["lugares"]
        assert set(lugares) == set(SLOTS)  # 11 lugares preenchidos
        assert len(set(lugares.values())) == 11  # sem ninguém repetido
        assert lugares["GOL"] == "G1"


def test_ninguem_fora_de_funcao():
    r = gerar_escalacao(jogadores(), "G1", n_substituicoes=7, trocas_por_vez=3)
    for janela in r["janelas"]:
        for lugar, jid in janela["lugares"].items():
            if lugar != "GOL":
                assert lugar[:3] in funcoes_permitidas(jid)


@pytest.mark.parametrize("trocas,subs", [(2, 7), (3, 5), (4, 5), (3, 7), (4, 7), (5, 9)])
def test_minutos_balanceados(trocas, subs):
    r = gerar_escalacao(jogadores(), "G1", duracao=60, n_substituicoes=subs, trocas_por_vez=trocas)
    de_linha = [m for jid, m in r["minutos"].items() if jid not in ("G1", "G2")]
    janela = max(j["fim"] - j["inicio"] for j in r["janelas"])
    assert max(de_linha) - min(de_linha) <= janela
    assert sum(de_linha) == 10 * 60  # 10 de linha durante os 60 minutos


def test_limite_de_trocas_por_vez():
    for limite in (1, 2, 3):
        r = gerar_escalacao(jogadores(), "G1", n_substituicoes=6, trocas_por_vez=limite)
        por_minuto: dict[int, int] = {}
        for t in r["trocas"]:
            por_minuto[t["minuto"]] = por_minuto.get(t["minuto"], 0) + 1
        assert por_minuto and max(por_minuto.values()) <= limite


def test_trocas_em_ordem_cronologica_e_coerentes():
    r = gerar_escalacao(jogadores(), "G1", n_substituicoes=5, trocas_por_vez=2)
    minutos = [t["minuto"] for t in r["trocas"]]
    assert minutos == sorted(minutos)
    em_campo = {j for j in r["janelas"][0]["lugares"].values()}
    for t in r["trocas"]:
        assert t["sai"] in em_campo and t["entra"] not in em_campo
        em_campo = (em_campo - {t["sai"]}) | {t["entra"]}


def test_goleiro_nunca_troca():
    r = gerar_escalacao(jogadores(), "G2", duracao=60, n_substituicoes=8, trocas_por_vez=4)
    assert r["minutos"]["G2"] == 60 and r["minutos"]["G1"] == 0
    assert all("G2" not in (t["sai"], t["entra"]) for t in r["trocas"])
    assert any(b["jogador_id"] == "G1" for b in r["banco"])


def test_grupo_fixo_nao_troca():
    regras = {nome: {"grupo_fixo": True} for nome in ("Z1", "V1", "M1", "A1")}
    r = gerar_escalacao(jogadores(), "G1", duracao=60, n_substituicoes=6, trocas_por_vez=3, regras=regras)
    for nome in regras:
        assert r["minutos"][nome] == 60
        assert all(nome not in (t["sai"], t["entra"]) for t in r["trocas"])


def test_erro_quando_falta_posicao():
    sem_atacantes = [(n, p) for n, p in ELENCO if not n.startswith("A") and n != "M3"]
    # sobram só 0 atacantes de verdade
    with pytest.raises(EscalacaoInviavel, match="atacante"):
        gerar_escalacao(jogadores(sem_atacantes) + [
            {"id": "X1", "nome": "X1", "posicoes": ["zagueiro"]},
            {"id": "X2", "nome": "X2", "posicoes": ["meia"]},
        ], "G1")


def test_erro_quando_um_so_zagueiro():
    elenco = [(n, ["meia"] if n in ("Z2", "L3") else p) for n, p in ELENCO]
    elenco = [(n, ["lateral_direito"] if n == "Z3" else p) for n, p in elenco]
    with pytest.raises(EscalacaoInviavel, match=r"zagueiro \(precisa de 2, tem 1\)"):
        gerar_escalacao(jogadores(elenco), "G1")


def test_erro_poucos_jogadores():
    with pytest.raises(EscalacaoInviavel, match="insuficientes"):
        gerar_escalacao(jogadores(ELENCO[:8]), "G1")


def test_erro_goleiro_fora_da_lista():
    with pytest.raises(EscalacaoInviavel, match="goleiro"):
        gerar_escalacao(jogadores(), "NAO-EXISTE")


def test_comeca_dentro_e_fora_respeitado():
    restricoes = [
        {"jogador_id": "V3", "tipo": "comeca_dentro"},
        {"jogador_id": "Z1", "tipo": "comeca_fora"},
    ]
    r = gerar_escalacao(jogadores(), "G1", restricoes=restricoes)
    titulares = {t["jogador_id"] for t in r["titulares"]}
    assert "V3" in titulares and "Z1" not in titulares
    assert "Z1" in {b["jogador_id"] for b in r["banco"]}


def test_restricao_de_funcao():
    # L3 joga de zagueiro ou lateral; forçamos zagueiro o jogo todo.
    r = gerar_escalacao(
        jogadores(), "G1", restricoes=[{"jogador_id": "L3", "tipo": "funcao", "funcao": "ZAG"}]
    )
    for janela in r["janelas"]:
        for lugar, jid in janela["lugares"].items():
            if jid == "L3":
                assert lugar.startswith("ZAG")


def test_so_segundo_tempo_e_limite_de_minutos():
    regras = {"A3": {"so_segundo_tempo": True}, "M1": {"minutos_max": 20}}
    r = gerar_escalacao(jogadores(), "G1", n_substituicoes=5, trocas_por_vez=3, regras=regras)
    for janela in r["janelas"]:
        if janela["inicio"] < 30:
            assert "A3" not in janela["lugares"].values()
    assert r["minutos"]["M1"] <= 20


def test_janelas_somam_a_duracao():
    janelas = montar_janelas(60, 5)
    assert janelas[0][0] == 0 and janelas[-1][1] == 60
    assert all(a[1] == b[0] for a, b in zip(janelas, janelas[1:]))
    assert montar_janelas(50, 3) == [(0, 12), (12, 25), (25, 38), (38, 50)]


def test_sem_substituicoes_ninguem_troca():
    r = gerar_escalacao(jogadores(), "G1", n_substituicoes=0)
    assert r["trocas"] == [] and len(r["janelas"]) == 1


# ---------------------------------------------------------------------------
# Prioridade (1–5) por posição
# ---------------------------------------------------------------------------
def test_niveis_por_funcao_usa_o_cadastro_e_cai_na_ordem():
    from escalacao import niveis_por_funcao

    # Sem prioridade cadastrada: principal 5, segunda 3, demais 2.
    assert niveis_por_funcao(["zagueiro", "volante", "meia"]) == {"ZAG": 5, "VOL": 3, "MEI": 2}
    # Com prioridade: vale o cadastrado; função com 2 posições usa a maior.
    n = niveis_por_funcao(
        ["lateral_direito", "lateral_esquerdo", "volante"],
        {"lateral_direito": 2, "lateral_esquerdo": 4, "volante": 1},
    )
    assert n == {"LAT": 4, "VOL": 1}
    # Valor inválido é ignorado (cai no padrão da ordem).
    assert niveis_por_funcao(["zagueiro"], {"zagueiro": 9}) == {"ZAG": 5}


def _inversoes(r, principal):
    """Janelas em que dois jogadores estão cada um na função principal do outro."""
    total = 0
    for jan in r["janelas"]:
        pos = {n: lugar[:3] for lugar, n in jan["lugares"].items() if lugar != "GOL"}
        nomes = list(pos)
        for i, a in enumerate(nomes):
            for b in nomes[i + 1 :]:
                if (
                    pos[a] != principal[a]
                    and pos[b] != principal[b]
                    and pos[a] == principal[b]
                    and pos[b] == principal[a]
                ):
                    total += 1
    return total


def test_volante_e_zagueiro_nao_ficam_trocados_de_posicao():
    # Caso real: Caio (zagueiro/volante) e Wagner (volante/zagueiro) não podem
    # estar em campo cada um na posição principal do outro.
    elenco = [
        ("G1", ["goleiro"]),
        ("Caio", ["zagueiro", "volante"]),
        ("Wagner", ["volante", "zagueiro"]),
        ("Z1", ["zagueiro"]),
        ("Z2", ["zagueiro", "lateral_direito"]),
        ("L1", ["lateral_direito", "zagueiro"]),
        ("L2", ["lateral_esquerdo"]),
        ("V1", ["volante", "meia"]),
        ("V2", ["volante"]),
        ("M1", ["meia", "volante"]),
        ("M2", ["meia_esquerda"]),
        ("M3", ["meia_atacante", "atacante"]),
        ("A1", ["atacante"]),
        ("A2", ["centro_avante"]),
        ("A3", ["ponta_direita", "meia"]),
    ]
    js = jogadores(elenco)
    principal = {n: funcoes_do_jogador(p)[0] for n, p in elenco if n != "G1"}
    for semente in range(12):
        for dur in (60, 90):
            r = gerar_escalacao(js, "G1", duracao=dur, semente=semente)
            assert _inversoes(r, principal) == 0


def test_prioridade_maior_decide_quem_joga_na_posicao():
    # Dois jogam de volante ou zagueiro; quem tem prioridade 5 em VOL fica no VOL.
    elenco = [
        ("G1", ["goleiro"]),
        ("A", ["zagueiro", "volante"]),
        ("B", ["zagueiro", "volante"]),
        ("Z1", ["zagueiro"]),
        ("L1", ["lateral_direito"]),
        ("L2", ["lateral_esquerdo"]),
        ("V1", ["volante"]),
        ("M1", ["meia"]),
        ("M2", ["meia"]),
        ("A1", ["atacante"]),
        ("A2", ["atacante"]),
    ]
    js = jogadores(elenco)
    perfis = {
        "A": {"prioridades": {"zagueiro": 5, "volante": 1}},
        "B": {"prioridades": {"zagueiro": 1, "volante": 5}},
    }
    r = gerar_escalacao(js, "G1", duracao=60, n_substituicoes=0, perfis=perfis)
    lugares = r["janelas"][0]["lugares"]
    quem = {n: lugar[:3] for lugar, n in lugares.items()}
    assert quem["A"] == "ZAG" and quem["B"] == "VOL"


# ---------------------------------------------------------------------------
# Preferência de quando o jogador é substituído (não obrigatória, sem mexer no tempo)
# ---------------------------------------------------------------------------
ELENCO_TIME = [
    ("Diego", ["goleiro"]),
    ("Caio", ["zagueiro"]),
    ("Wagner", ["zagueiro"]),
    ("Alex", ["zagueiro"]),
    ("Thiago", ["lateral_direito"]),
    ("Breno", ["lateral_esquerdo"]),
    ("Biel", ["volante"]),
    ("Tiago", ["volante"]),
    ("Liboni", ["meia"]),
    ("Helan", ["meia"]),
    ("Matheus", ["meia"]),
    ("Jose", ["atacante"]),
    ("Gabriel", ["atacante"]),
]


def _viradas(r, jid):
    """Minutos em que o jogador entra ou sai."""
    pres = [jid in j["lugares"].values() for j in r["janelas"]]
    return [r["janelas"][i]["inicio"] for i in range(1, len(pres)) if pres[i] != pres[i - 1]]


def test_preferencia_de_troca_primeira_e_ultima_sem_mudar_os_minutos():
    from escalacao import _diferenca_minutos, gerar_automatico

    js = jogadores(ELENCO_TIME)
    base = gerar_automatico(js, "Diego", duracao=90, semente=1)
    inicios = [j["inicio"] for j in base["janelas"]]
    primeira, ultima = inicios[1], inicios[-1]
    for pref, alvo in (("primeira", primeira), ("ultima", ultima)):
        r = gerar_automatico(
            js, "Diego", duracao=90, semente=1, regras={"Caio": {"troca_pref": pref}}
        )
        assert _viradas(r, "Caio") == [alvo], (pref, _viradas(r, "Caio"))
        # tempo igual: a diferença de minutos entre os jogadores não piora
        assert _diferenca_minutos(r, {}, []) <= _diferenca_minutos(base, {}, [])
        assert r["minutos"]["Caio"] == base["minutos"]["Caio"]


def test_preferencia_de_troca_e_so_preferencia():
    # Os dois volantes são os únicos do elenco: jogam o jogo todo e não têm como
    # "ser substituídos". A preferência não pode dar erro nem mudar nada.
    js = jogadores(ELENCO_TIME)
    r = gerar_escalacao(js, "Diego", duracao=90, semente=1, regras={"Biel": {"troca_pref": "ultima"}})
    assert _viradas(r, "Biel") == []
    assert r["minutos"]["Biel"] == 90


def test_preferencia_de_troca_nao_passa_por_cima_de_regra_obrigatoria():
    from escalacao import gerar_automatico

    js = jogadores(ELENCO_TIME)
    regras = {"Caio": {"troca_pref": "primeira", "comeca": "reserva"}}
    r = gerar_automatico(js, "Diego", duracao=90, semente=1, regras=regras)
    # "começa reserva" (obrigatório) vence: ele não está na 1ª janela.
    assert "Caio" not in r["janelas"][0]["lugares"].values()


def test_preferencia_do_cadastro_do_jogador_e_ajuste_da_partida():
    from escalacao import gerar_automatico

    js = jogadores(ELENCO_TIME)
    base = gerar_automatico(js, "Diego", duracao=90, semente=1)
    ultima = [j["inicio"] for j in base["janelas"]][-1]
    # A preferência vem do cadastro (perfis); sem ajuste na partida, ela vale.
    perfis = {"Caio": {"troca_pref": "ultima", "peso_pref": 5}}
    r = gerar_automatico(js, "Diego", duracao=90, semente=1, perfis=perfis)
    assert _viradas(r, "Caio") == [ultima]
    # "nenhuma" na partida cancela a do cadastro: volta ao resultado sem preferência.
    sem = gerar_automatico(
        js, "Diego", duracao=90, semente=1, perfis=perfis, regras={"Caio": {"troca_pref": "nenhuma"}}
    )
    assert _viradas(sem, "Caio") == _viradas(base, "Caio")
    # A resposta nunca carrega o campo interno do solver depois da rota; aqui só confere que existe.
    assert "_desvio_troca" in r


def test_comeca_fora_como_preferencia():
    from escalacao import gerar_automatico

    js = jogadores(ELENCO_TIME)
    r = gerar_automatico(
        js, "Diego", duracao=90, semente=1, perfis={"Caio": {"troca_pref": "comeca_fora"}}
    )
    assert "Caio" not in r["janelas"][0]["lugares"].values()


def test_peso_maior_vence_o_conflito_de_preferencia():
    # Dois zagueiros querem a mesma troca (a última); só um consegue. Vence quem pesa mais.
    from escalacao import gerar_automatico

    js = jogadores(ELENCO_TIME)
    base = gerar_automatico(js, "Diego", duracao=90, semente=1)
    ultima = [j["inicio"] for j in base["janelas"]][-1]
    for forte, fraco in (("Caio", "Wagner"), ("Wagner", "Caio")):
        perfis = {
            forte: {"troca_pref": "ultima", "peso_pref": 5},
            fraco: {"troca_pref": "ultima", "peso_pref": 1},
        }
        r = gerar_automatico(js, "Diego", duracao=90, semente=1, perfis=perfis)
        assert _viradas(r, forte) == [ultima], (forte, _viradas(r, forte))


def test_trocar_posicoes_so_muda_a_janela_escolhida():
    from escalacao import gerar_automatico, trocar_posicoes

    js = jogadores(ELENCO_TIME)
    r = gerar_automatico(js, "Diego", duracao=90, semente=1)
    r["jogadores"] = {j["id"]: {"nome": j["nome"]} for j in js}
    jan = r["janelas"][1]["lugares"]
    a = next(j for l, j in jan.items() if l == "VOL1")
    b = next(j for l, j in jan.items() if l == "MEI1")
    novo = trocar_posicoes(r, 1, a, b)
    assert novo["janelas"][1]["lugares"]["VOL1"] == b and novo["janelas"][1]["lugares"]["MEI1"] == a
    # as outras janelas e os minutos não mudam; o original também não foi alterado
    assert novo["janelas"][0] == r["janelas"][0] and novo["janelas"][2:] == r["janelas"][2:]
    assert novo["minutos"] == r["minutos"] and r["janelas"][1]["lugares"]["VOL1"] == a
    # quem trocou de função aparece nas mudanças de posição
    assert {x["jogador_id"] for x in novo["ajustes_de_posicao"] if x["minuto"] == r["janelas"][1]["inicio"]} >= {a, b}
    with pytest.raises(EscalacaoInviavel):
        trocar_posicoes(r, 1, a, a)
    with pytest.raises(EscalacaoInviavel):
        trocar_posicoes(r, 1, a, "Diego")  # goleiro
    with pytest.raises(EscalacaoInviavel):
        trocar_posicoes(r, 99, a, b)


def test_peso_maior_comeca_de_titular_sem_mexer_nos_minutos():
    from escalacao import gerar_automatico

    js = jogadores(ELENCO_TIME)
    base = gerar_automatico(js, "Diego", duracao=90, semente=1)
    zags = ["Caio", "Wagner", "Alex"]  # 3 zagueiros para 2 vagas: um começa no banco
    for forte in zags:
        perfis = {z: {"peso_pref": 5 if z == forte else 1} for z in zags}
        r = gerar_automatico(js, "Diego", duracao=90, semente=1, perfis=perfis)
        assert forte in r["janelas"][0]["lugares"].values(), forte
        assert max(r["minutos"][z] for z in zags) - min(r["minutos"][z] for z in zags) <= (
            max(base["minutos"][z] for z in zags) - min(base["minutos"][z] for z in zags)
        )


def test_peso_alto_que_prefere_comecar_fora_comeca_fora():
    from escalacao import gerar_automatico

    js = jogadores(ELENCO_TIME)
    zags = ["Caio", "Wagner", "Alex"]
    perfis = {z: {"peso_pref": 1} for z in zags}
    perfis["Caio"] = {"peso_pref": 5, "troca_pref": "comeca_fora"}
    r = gerar_automatico(js, "Diego", duracao=90, semente=1, perfis=perfis)
    assert "Caio" not in r["janelas"][0]["lugares"].values()


# ---------------------------------------------------------------------------
# Lado do campo: lateral direito na direita, esquerdo na esquerda (e não espelhado)
# ---------------------------------------------------------------------------
def _lado_certo(r):
    """Em toda janela: quem só joga de um lado está no lugar daquele lado."""
    esperado = {"Thiago": "LAT2", "Breno": "LAT1", "Dir": "LAT2", "Esq": "LAT1"}
    for janela in r["janelas"]:
        for lugar, jid in janela["lugares"].items():
            if jid in esperado and lugar[:3] == "LAT":
                assert lugar == esperado[jid], (jid, lugar, janela["inicio"])


def test_lateral_direito_fica_na_direita_e_esquerdo_na_esquerda():
    elenco = [(n, ["lateral_esquerdo"] if n == "Breno" else p) for n, p in ELENCO_TIME]
    for semente in range(1, 25):
        r = gerar_escalacao(jogadores(elenco), "Diego", duracao=90, semente=semente)
        _lado_certo(r)


def test_lado_vale_tambem_com_dois_laterais_reservas():
    elenco = ELENCO_TIME + [("Dir", ["lateral_direito"]), ("Esq", ["lateral_esquerdo"])]
    for semente in range(1, 15):
        r = gerar_escalacao(jogadores(elenco), "Diego", duracao=90, semente=semente)
        _lado_certo(r)


def test_quem_joga_dos_dois_lados_fica_livre():
    elenco = [(n, ["lateral_esquerdo", "lateral_direito"] if n == "Breno" else p) for n, p in ELENCO_TIME]
    r = gerar_escalacao(jogadores(elenco), "Diego", duracao=90, semente=1)
    assert r["minutos"]["Breno"] > 0  # não quebra: sem lado fixo, joga onde precisar
