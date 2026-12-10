"""
Escalador automático V1 — formação fixa 4-4-2.

Funções puras (sem banco, sem rede): recebem dicionários e devolvem
dicionários, então são fáceis de testar. O router (routers/escalacao.py) só
busca os dados e chama `gerar_escalacao`.

Ideia geral
-----------
1. A partida é dividida em *janelas* de tempo (ex.: 60 min com 5 trocas = 6
   janelas de 10 min). Em cada janela jogam o goleiro (sempre o mesmo) e 10
   jogadores de linha.
2. Cada posição cadastrada do jogador (13 no sistema) vira uma das 5 funções
   do 4-4-2: ZAG, LAT, VOL, MEI, ATA (mais GOL).
3. Na 1ª janela escolhemos os 10 titulares; nas seguintes trocamos, no
   máximo, `trocas_por_vez` jogadores, sempre tirando quem já jogou mais e
   colocando quem jogou menos — assim os minutos ficam parecidos.
4. Toda escolha é validada com um casamento (algoritmo húngaro): os 10 de
   linha precisam caber nos 10 lugares (2 ZAG, 2 LAT, 2 VOL, 2 MEI, 2 ATA),
   cada um numa função que ele sabe jogar. Se não couber, a troca é
   descartada, então nunca falta gente numa posição.
"""

from __future__ import annotations

import logging
import math
import os
import random
import threading
from functools import lru_cache
from itertools import combinations, product
from typing import Any, Optional

from tatica import pesos_das_janelas

FORMACAO = "4-4-2"

# Formações disponíveis: quantos jogadores de linha em cada função (sempre 10).
# O goleiro é fixo. Os lugares se chamam ZAG1, ZAG2... da esquerda para a direita.
FORMACOES: dict[str, dict[str, int]] = {
    "4-4-2": {"ZAG": 2, "LAT": 2, "VOL": 2, "MEI": 2, "ATA": 2},
    "4-3-3": {"ZAG": 2, "LAT": 2, "VOL": 1, "MEI": 2, "ATA": 3},
    "4-5-1": {"ZAG": 2, "LAT": 2, "VOL": 2, "MEI": 3, "ATA": 1},
    "4-2-3-1": {"ZAG": 2, "LAT": 2, "VOL": 2, "MEI": 3, "ATA": 1},
    "3-5-2": {"ZAG": 3, "LAT": 2, "VOL": 1, "MEI": 2, "ATA": 2},
    "5-3-2": {"ZAG": 3, "LAT": 2, "VOL": 1, "MEI": 2, "ATA": 2},
    "3-4-3": {"ZAG": 3, "LAT": 2, "VOL": 0, "MEI": 2, "ATA": 3},
    "5-4-1": {"ZAG": 3, "LAT": 2, "VOL": 2, "MEI": 2, "ATA": 1},
    # Variações com o mesmo "número" mas jeito diferente de organizar o time.
    "4-4-2 losango": {"ZAG": 2, "LAT": 2, "VOL": 1, "MEI": 3, "ATA": 2},
    "4-4-2 meias abertos": {"ZAG": 2, "LAT": 2, "VOL": 2, "MEI": 2, "ATA": 2},
    "4-1-4-1": {"ZAG": 2, "LAT": 2, "VOL": 1, "MEI": 4, "ATA": 1},
    "4-3-3 duplo volante": {"ZAG": 2, "LAT": 2, "VOL": 2, "MEI": 1, "ATA": 3},
    "3-4-1-2": {"ZAG": 3, "LAT": 2, "VOL": 2, "MEI": 1, "ATA": 2},
}


def slots_da_formacao(formacao: str) -> tuple[str, ...]:
    """Lugares de linha da formação, na ordem ZAG, LAT, VOL, MEI, ATA."""
    if formacao not in FORMACOES:
        raise EscalacaoInviavel(f"Formação desconhecida: {formacao!r}")
    contagem = FORMACOES[formacao]
    return tuple(f"{f}{i}" for f in ("ZAG", "LAT", "VOL", "MEI", "ATA") for i in range(1, contagem[f] + 1))

# Lugares em campo. A ordem aqui é a ordem em que aparecem no resultado.
SLOTS: list[str] = [
    "GOL",
    "ZAG1", "ZAG2",
    "LAT1", "LAT2",
    "VOL1", "VOL2",
    "MEI1", "MEI2",
    "ATA1", "ATA2",
]
SLOTS_LINHA: list[str] = [s for s in SLOTS if s != "GOL"]
FUNCOES_LINHA: list[str] = ["ZAG", "LAT", "VOL", "MEI", "ATA"]

NOMES_FUNCAO = {
    "GOL": "goleiro",
    "ZAG": "zagueiro",
    "LAT": "lateral",
    "VOL": "volante",
    "MEI": "meia",
    "ATA": "atacante",
}

# As 13 posições do cadastro -> função no 4-4-2.
POSICAO_PARA_FUNCAO: dict[str, str] = {
    "goleiro": "GOL",
    "zagueiro": "ZAG",
    "lateral_direito": "LAT",
    "lateral_esquerdo": "LAT",
    "volante": "VOL",
    "meia": "MEI",
    "meia_esquerda": "MEI",
    "meia_direita": "MEI",
    "meia_atacante": "MEI",
    "atacante": "ATA",
    "ponta_esquerda": "ATA",
    "ponta_direita": "ATA",
    "centro_avante": "ATA",
}

# Lado das posições que têm lado: "E" = esquerda do campo, "D" = direita
# (olhando do gol do time para o ataque, como o campinho é desenhado).
POSICAO_LADO: dict[str, str] = {
    "lateral_esquerdo": "E",
    "lateral_direito": "D",
    "meia_esquerda": "E",
    "meia_direita": "D",
    "ponta_esquerda": "E",
    "ponta_direita": "D",
}
# Quanto custa pôr no lado errado quem só joga de um lado (ex.: só lateral direito).
# Maior que trocar de lugar (1) somado a ocupar vaga alheia (5), para o lado vencer a estabilidade.
CUSTO_LADO = 8.0
# Quem joga dos dois lados prefere o da posição principal dele (ex.: Breno, esquerdo primeiro).
CUSTO_LADO_PRINCIPAL = 6.0


def lado_do_lugar(lugar: str, slots: tuple[str, ...]) -> Optional[str]:
    """"E"/"D" se o lugar é o da ponta esquerda/direita da sua função; None no meio."""
    mesma = [s for s in slots if s[:3] == lugar[:3]]
    if len(mesma) < 2:
        return None
    if lugar == mesma[0]:
        return "E"
    if lugar == mesma[-1]:
        return "D"
    return None


TENTATIVAS = 6  # quantas escalações candidatas gerar para escolher a mais equilibrada
DURACAO_PADRAO = 90
SUBSTITUICOES_PADRAO = 5
TROCAS_POR_VEZ_PADRAO = 2

# Prioridade de 1 a 5 que o admin dá a cada posição do jogador (5 = sempre que
# possível ali, 1 = só se precisar). Sem valor cadastrado, vale pela ordem das
# posições: principal 5, segunda 3, demais 2.
NIVEL_MAX = 5
NIVEL_PADRAO = (5, 3, 2)
PESO_NIVEL = 3.0  # custo de cada nível abaixo de 5 (precisa vencer a "estabilidade" de quem já está em campo)

# Quando o jogador prefere ser substituído (preferência, nunca obrigação).
# "comeca_fora" = prefere começar no banco; as demais apontam a troca (entrada ou saída)
# que ele prefere. "nenhuma" (só como ajuste de uma partida) cancela a do cadastro.
PREFERENCIAS_DE_TROCA = (
    "comeca_fora",
    "primeira",
    "antes_intervalo",
    "intervalo",
    "depois_intervalo",
    "ultima",
)
PESO_PREF_PADRAO = 3  # importância (1–5) da vontade do jogador quando há conflito

_PROIBIDO = 1_000_000  # custo de um encaixe impossível no húngaro
_OBRIGATORIO = -1_000  # custo (bônus) de quem tem que estar em campo


class EscalacaoInviavel(ValueError):
    """Não existe escalação possível com os dados/regras recebidos."""


class EscalacaoDemorada(RuntimeError):
    """As gerações em paralelo passaram do prazo (ESCALACAO_PRAZO_S)."""


# ---------------------------------------------------------------------------
# Húngaro (casamento de custo mínimo) — sem bibliotecas externas
# ---------------------------------------------------------------------------
def _hungaro(custo: list[list[float]]) -> list[int]:
    """
    Para cada linha, devolve a coluna escolhida, minimizando o custo total.
    Exige n_linhas <= n_colunas (algoritmo clássico O(n²·m)).
    """
    n = len(custo)
    m = len(custo[0]) if n else 0
    inf = float("inf")
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    caminho = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [inf] * (m + 1)
        usado = [False] * (m + 1)
        while True:
            usado[j0] = True
            i0 = p[j0]
            delta = inf
            j1 = 0
            for j in range(1, m + 1):
                if not usado[j]:
                    atual = custo[i0 - 1][j - 1] - u[i0] - v[j]
                    if atual < minv[j]:
                        minv[j] = atual
                        caminho[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(m + 1):
                if usado[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = caminho[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    resposta = [0] * n
    for j in range(1, m + 1):
        if p[j]:
            resposta[p[j] - 1] = j - 1
    return resposta


_SLOTS_442 = tuple(s for s in SLOTS if s != "GOL")


@lru_cache(maxsize=None)
def _cabe_chaves(
    chaves: tuple[tuple[str, ...], ...], slots: tuple[str, ...] = _SLOTS_442
) -> bool:
    return _cabe_nos_lugares([set(c) for c in chaves], slots)


def _cabe_nos_lugares(
    funcoes_por_jogador: list[set[str]], slots: tuple[str, ...] = _SLOTS_442
) -> bool:
    """
    Dá para colocar estes jogadores (um por lugar) nos 10 lugares de linha?
    Casamento simples por caminhos aumentantes — mais rápido que o húngaro,
    usado só para testar combinações.
    """
    dono: dict[int, int] = {}  # índice do lugar -> índice do jogador

    def tenta(j: int, vistos: set[int]) -> bool:
        for s, slot in enumerate(slots):
            if slot[:3] in funcoes_por_jogador[j] and s not in vistos:
                vistos.add(s)
                if s not in dono or tenta(dono[s], vistos):
                    dono[s] = j
                    return True
        return False

    return all(tenta(j, set()) for j in range(len(funcoes_por_jogador)))


# ---------------------------------------------------------------------------
# Preparação dos dados
# ---------------------------------------------------------------------------
def niveis_por_funcao(posicoes: list[str], prioridades: Optional[dict] = None) -> dict[str, int]:
    """
    Prioridade (1–5) do jogador em cada função do campo. Uma função reúne várias
    posições (ex.: lateral direito e esquerdo viram LAT): vale a maior
    prioridade entre as posições dela.
    """
    prioridades = prioridades or {}
    niveis: dict[str, int] = {}
    for i, pos in enumerate(posicoes or []):
        funcao = POSICAO_PARA_FUNCAO.get(pos)
        if not funcao:
            continue
        nivel = prioridades.get(pos)
        if not isinstance(nivel, int) or not 1 <= nivel <= NIVEL_MAX:
            nivel = NIVEL_PADRAO[min(i, len(NIVEL_PADRAO) - 1)]
        niveis[funcao] = max(niveis.get(funcao, 0), nivel)
    return niveis


def funcoes_do_jogador(posicoes: list[str]) -> list[str]:
    """Funções do 4-4-2 que o jogador joga, na ordem (principal primeiro)."""
    vistas: list[str] = []
    for pos in posicoes or []:
        funcao = POSICAO_PARA_FUNCAO.get(pos)
        if funcao and funcao not in vistas:
            vistas.append(funcao)
    return vistas


def aplicar_restricoes(
    regras: Optional[dict[str, dict]], restricoes: Optional[list[dict]]
) -> dict[str, dict]:
    """
    Junta as restrições do tipo "regerar com ajuste" às regras por jogador.

    Cada restrição: {"jogador_id": ..., "tipo": "comeca_dentro" | "comeca_fora"
    | "funcao", "funcao": "ZAG"}.
    """
    resultado = {k: dict(v) for k, v in (regras or {}).items()}
    for r in restricoes or []:
        regra = resultado.setdefault(str(r["jogador_id"]), {})
        tipo = r.get("tipo")
        if tipo == "comeca_dentro":
            regra["comeca"] = "titular"
        elif tipo == "comeca_fora":
            regra["comeca"] = "reserva"
        elif tipo == "funcao":
            if r.get("funcao") not in FUNCOES_LINHA:
                raise EscalacaoInviavel(f"Função inválida na restrição: {r.get('funcao')!r}")
            regra["funcao"] = r["funcao"]
        else:
            raise EscalacaoInviavel(f"Restrição desconhecida: {tipo!r}")
    return resultado


class _Preferencias:
    """
    Regras de composição escolhidas pelo administrador, ex.: "nos volantes, um
    rápido e um lento" ou "pelo menos um canhoto nos laterais".

    Cada regra: {"funcao": "VOL", "tipo": "atributo"|"carac", "chave": "pace",
    "modo": ...}. Modos de atributo: "misto" (1º lugar alto, último baixo),
    "altos", "baixos", "pelo_menos_um" (um bom no atributo). Modos de característica: "todos", "nenhum",
    "pelo_menos_um". São preferências fortes, mas não impedem a escalação.
    """

    PESO = 15.0  # custo por regra não cumprida num lugar (comparável aos custos de encaixe)

    def __init__(self, regras: list[dict]):
        self.regras = [r for r in regras if r.get("funcao") in FUNCOES_LINHA]
        self._memo: dict = {}

    def __bool__(self) -> bool:
        return bool(self.regras)

    def custo_slot(self, j: "_Jogador", lugar: str, slots: tuple[str, ...]) -> float:
        funcao, indice = lugar[:3], int(lugar[3:])
        n = sum(1 for s in slots if s[:3] == funcao)
        total = 0.0
        for r in self.regras:
            if r["funcao"] != funcao:
                continue
            modo = r.get("modo")
            if r.get("tipo") == "carac":
                tem = 1.0 if r.get("chave") in j.carac else 0.0
                if modo == "todos":
                    total += 1 - tem
                elif modo == "nenhum":
                    total += tem
                elif modo == "pelo_menos_um" and indice == 1:
                    total += 1 - tem
            else:
                a = j.attr.get(r.get("chave"), 50) / 100
                if modo == "pelo_menos_um" and indice == 1:
                    total += 1 - a
                elif modo == "altos":
                    total += 1 - a
                elif modo == "baixos":
                    total += a
                elif modo == "misto" and n >= 2:
                    if indice == 1:
                        total += 1 - a
                    elif indice == n:
                        total += a
        return self.PESO * total

    def custo_conjunto(self, campo: list["_Jogador"], slots: tuple[str, ...]) -> float:
        """Menor custo de composição possível para este grupo de 10 (0 = tudo certo)."""
        if not self.regras:
            return 0.0
        chave = (frozenset(j.id for j in campo), slots)
        achado = self._memo.get(chave)
        if achado is not None:
            return achado
        custo = [
            [
                _PROIBIDO if lugar[:3] not in j.funcoes else self.custo_slot(j, lugar, slots)
                for j in campo
            ]
            for lugar in slots
        ]
        escolha = _hungaro(custo)
        valor = sum(custo[i][c] for i, c in enumerate(escolha) if custo[i][c] < _PROIBIDO)
        self._memo[chave] = valor
        return valor


class _Jogador:
    """Dados de um jogador de linha já preparados para o algoritmo."""

    def __init__(
        self,
        dados: dict,
        regra: dict,
        qual: Optional[dict] = None,
        perfil: Optional[dict] = None,
    ):
        self.id = str(dados["id"])
        perfil = perfil or {}
        self.attr: dict[str, int] = {k: v for k, v in (perfil.get("attr") or {}).items() if v}
        self.carac: set[str] = set(perfil.get("carac") or [])
        self.nome = dados.get("nome") or self.id
        self.funcoes = [f for f in funcoes_do_jogador(dados.get("posicoes", [])) if f != "GOL"]
        forcada = regra.get("funcao")
        if forcada:
            # "Y joga na função Z": só essa função vale para ele.
            self.funcoes = [forcada]
        self.minutos_max: Optional[int] = regra.get("minutos_max")
        self.so_segundo_tempo: bool = bool(regra.get("so_segundo_tempo"))
        self.comeca: Optional[str] = regra.get("comeca")  # "titular" | "reserva"
        # Preferência (não obrigação) de QUANDO ele é substituído: na "primeira"
        # troca, no "intervalo" ou na "ultima" troca. Só vale se o tempo dele
        # (e de todos) continuar igual — veja `_ajustar_momento_das_trocas`.
        # O ajuste da partida (regra) vale mais que o do cadastro do jogador (perfil).
        pref = regra["troca_pref"] if "troca_pref" in regra else perfil.get("troca_pref")
        self.troca_pref: Optional[str] = pref if pref in PREFERENCIAS_DE_TROCA else None
        peso = perfil.get("peso_pref")
        self.peso_pref: int = peso if isinstance(peso, int) and 1 <= peso <= 5 else PESO_PREF_PADRAO
        self.grupo_fixo: bool = bool(regra.get("grupo_fixo"))
        self.nao_sai: bool = bool(regra.get("nao_sai")) or self.grupo_fixo
        # Quem está no grupo fixo começa em campo, a menos que o usuário
        # tenha dito o contrário (aí a regra é contraditória e dá erro).
        if self.grupo_fixo and self.comeca is None:
            self.comeca = "titular"
        niveis = niveis_por_funcao(dados.get("posicoes", []), perfil.get("prioridades"))
        self.nivel: dict[str, int] = {f: niveis.get(f, NIVEL_PADRAO[1]) for f in self.funcoes}
        # Lado em cada função, só quando TODAS as posições dele nela têm lado e é o mesmo
        # (ex.: só lateral direito -> "D"). Posição sem lado (zagueiro, meia...) ou os
        # dois lados deixam o jogador livre.
        lados: dict[str, set] = {}
        principal: dict[str, str] = {}
        for pos in dados.get("posicoes", []) or []:
            funcao_pos = POSICAO_PARA_FUNCAO.get(pos)
            if funcao_pos:
                lados.setdefault(funcao_pos, set()).add(POSICAO_LADO.get(pos))
                if POSICAO_LADO.get(pos):
                    principal.setdefault(funcao_pos, POSICAO_LADO[pos])
        self.lado: dict[str, Optional[str]] = {
            f: (next(iter(v)) if len(v) == 1 else None) for f, v in lados.items()
        }
        # Dos dois lados (e nenhuma posição sem lado na função): prefere o principal.
        self.lado_principal: dict[str, str] = {
            f: principal[f] for f, v in lados.items() if None not in v and len(v) == 2
        }
        self.chave = tuple(sorted(self.funcoes))  # para o cache de encaixe
        # Qualidade por função (V2, só com tática): {"ZAG": 0.6, ...}
        qual = qual or {}
        self.q = {f: qual.get(f, 0.5) for f in self.funcoes} if qual else {}
        self.qmax = max(self.q.values()) if self.q else 0.0
        self.acumulado = 0  # minutos já jogados
        self.dentro = False  # está em campo agora?

    def rank_funcao(self, funcao: str) -> int:
        return self.funcoes.index(funcao)

    def custo_prioridade(self, funcao: str) -> float:
        """0 na função preferida (nível 5); sobe quanto menor a prioridade dele ali."""
        # Quanto mais peso a pessoa tem (1–5), mais a preferência dela de posição conta.
        return (
            PESO_NIVEL
            * (NIVEL_MAX - self.nivel.get(funcao, NIVEL_PADRAO[1]))
            * self.peso_pref
            / PESO_PREF_PADRAO
        )

    def custo_lado(self, lugar: str, slots: tuple[str, ...]) -> float:
        """Custo de jogar em `lugar` do lado oposto ao da posição dele."""
        alvo = lado_do_lugar(lugar, slots)
        if not alvo:
            return 0.0
        meu = self.lado.get(lugar[:3])
        if meu:
            return CUSTO_LADO if meu != alvo else 0.0
        pref = self.lado_principal.get(lugar[:3])
        return CUSTO_LADO_PRINCIPAL if pref and pref != alvo else 0.0

    def disponivel(self, janela: tuple[int, int], duracao: int, indice: int) -> bool:
        inicio, fim = janela
        if self.so_segundo_tempo and inicio < duracao / 2:
            return False
        if indice == 0 and self.comeca == "reserva":
            return False
        if self.minutos_max is not None and self.acumulado + (fim - inicio) > self.minutos_max:
            return False
        return True


# ---------------------------------------------------------------------------
# Janelas
# ---------------------------------------------------------------------------
def montar_janelas(duracao: int, n_substituicoes: int) -> list[tuple[int, int]]:
    """Divide o jogo em n_substituicoes + 1 janelas de tamanho (quase) igual."""
    total = n_substituicoes + 1
    cortes = [round(i * duracao / total) for i in range(total + 1)]
    return [(cortes[i], cortes[i + 1]) for i in range(total) if cortes[i + 1] > cortes[i]]


def janelas_dos_cortes(duracao: int, cortes: list[int]) -> list[tuple[int, int]]:
    """Janelas a partir dos minutos das substituições (ex.: [15, 30] -> 0-15, 15-30, 30-fim)."""
    pontos = [0] + sorted({c for c in cortes if 0 < c < duracao}) + [duracao]
    return list(zip(pontos[:-1], pontos[1:]))


# ---------------------------------------------------------------------------
# Validação de entrada
# ---------------------------------------------------------------------------
def _explicar_falta(jogadores: list[_Jogador], formacao: str = "4-4-2") -> str:
    """Mensagem clara dizendo qual posição não tem gente suficiente."""
    faltas = []
    for funcao in FUNCOES_LINHA:
        tem = sum(1 for j in jogadores if funcao in j.funcoes)
        precisa = FORMACOES[formacao][funcao]
        if tem < precisa:
            nome = NOMES_FUNCAO[funcao]
            faltas.append(f"{nome} (precisa de {precisa}, tem {tem})")
    if faltas:
        return "Faltam jogadores para: " + ", ".join(faltas) + "."
    return (
        f"Os jogadores convocados não conseguem cobrir as 10 vagas de linha da formação "
        f"{formacao} ao mesmo tempo: alguns jogam só as mesmas posições. "
        "Convoque alguém para as posições mais concorridas ou escolha outra formação."
    )


def _validar_entrada(
    jogadores: list[dict], goleiro_id: str, duracao: int, n_subs: int, trocas: int
) -> None:
    if duracao < 10 or duracao > 120:
        raise EscalacaoInviavel("A duração do jogo deve ficar entre 10 e 120 minutos.")
    if n_subs < 0 or n_subs > 20:
        raise EscalacaoInviavel("O número de substituições deve ficar entre 0 e 20.")
    if trocas < 1 or trocas > 10:
        raise EscalacaoInviavel("Quantos trocam por vez deve ficar entre 1 e 10.")
    ids = [str(j["id"]) for j in jogadores]
    if len(set(ids)) != len(ids):
        raise EscalacaoInviavel("Há jogador repetido na lista de convocados.")
    if goleiro_id not in ids:
        raise EscalacaoInviavel("Escolha um goleiro entre os convocados.")


# ---------------------------------------------------------------------------
# Atribuição de lugares
# ---------------------------------------------------------------------------
def _atribuir_lugares(
    campo: list[_Jogador],
    anterior: dict[str, str],
    slots: tuple[str, ...] = _SLOTS_442,
    prefs: Optional[_Preferencias] = None,
) -> Optional[dict[str, str]]:
    """
    Distribui os 10 de linha nos 10 lugares (ids -> lugar), ou None se não couber.

    `anterior` diz onde cada um estava na janela passada: quem continua em
    campo tende a ficar no mesmo lugar, e quem entra tende a pegar o lugar
    de quem saiu.
    """
    lugares_ocupados = set(anterior.values())
    ids_campo = {j.id for j in campo}
    vagos = {lugar for jid, lugar in anterior.items() if jid not in ids_campo}
    custo: list[list[float]] = []
    for lugar in slots:
        linha = []
        for j in campo:
            funcao = lugar[:3]
            if funcao not in j.funcoes:
                linha.append(_PROIBIDO)
            elif j.id in anterior:  # continua em campo
                # Estabilidade (ficar onde está) + prioridade do jogador na função:
                # dois que se trocariam de função só ficam assim se a prioridade pedir.
                if anterior[j.id] == lugar:
                    base = 0
                elif anterior[j.id][:3] == funcao:
                    base = 1
                else:
                    base = 5
                linha.append(base + j.custo_prioridade(funcao) + j.custo_lado(lugar, slots))
            else:  # entrando (ou 1ª janela)
                base = j.custo_prioridade(funcao) + j.custo_lado(lugar, slots)
                if lugares_ocupados:
                    base += 0 if lugar in vagos else 5
                linha.append(base)
        if prefs:
            linha = [
                c if c >= _PROIBIDO else c + prefs.custo_slot(j, lugar, slots)
                for c, j in zip(linha, campo)
            ]
        custo.append(linha)
    escolha = _hungaro(custo)
    if any(custo[i][c] >= _PROIBIDO for i, c in enumerate(escolha)):
        return None
    return {campo[c].id: slots[i] for i, c in enumerate(escolha)}


def _escolher_titulares(
    linha: list[_Jogador],
    janela: tuple[int, int],
    duracao: int,
    rng: Optional[random.Random] = None,
    peso_q: float = 0.0,
    slots: tuple[str, ...] = _SLOTS_442,
    prefs: Optional[_Preferencias] = None,
) -> list[_Jogador]:
    """Escolhe os 10 de linha da 1ª janela respeitando as regras de início."""
    candidatos = [j for j in linha if j.disponivel(janela, duracao, 0)]
    for j in linha:
        if j.comeca == "titular" and j not in candidatos:
            raise EscalacaoInviavel(
                f"{j.nome} está marcado para começar jogando, mas outra regra dele "
                "(só 2º tempo / minutos máximos) o impede."
            )
    obrigatorios = [j for j in candidatos if j.comeca == "titular"]
    if len(obrigatorios) > len(slots):
        raise EscalacaoInviavel("Há mais de 10 jogadores de linha marcados para começar jogando.")
    if len(candidatos) < len(slots):
        raise EscalacaoInviavel(
            f"Só {len(candidatos)} jogador(es) de linha podem começar o jogo; são necessários 10."
        )

    custo = []
    for lugar in slots:
        funcao = lugar[:3]
        linha_custo = []
        for ordem, j in enumerate(candidatos):
            if funcao not in j.funcoes:
                linha_custo.append(_PROIBIDO)
            else:
                bonus = _OBRIGATORIO if j in obrigatorios else 0
                desempate = rng.random() * 0.9 if rng else ordem * 0.001
                linha_custo.append(
                    bonus + j.custo_prioridade(funcao) + j.custo_lado(lugar, slots) + desempate - peso_q * j.q.get(funcao, 0.0)
                )
        custo.append(linha_custo)
    escolha = _hungaro(custo)
    if any(custo[i][c] >= _PROIBIDO for i, c in enumerate(escolha)):
        raise EscalacaoInviavel(_explicar_falta(candidatos))
    escolhidos = [candidatos[c] for c in escolha]
    for j in obrigatorios:
        if j not in escolhidos:
            raise EscalacaoInviavel(
                f"Não deu para colocar {j.nome} entre os titulares junto com os outros "
                "jogadores obrigatórios: as posições deles se atrapalham."
            )
    return escolhidos


def _proxima_janela(
    campo: list[_Jogador],
    linha: list[_Jogador],
    janela: tuple[int, int],
    indice: int,
    duracao: int,
    max_trocas: int,
    anterior: dict[str, str],
    rng: Optional[random.Random] = None,
    slots: tuple[str, ...] = _SLOTS_442,
    prefs: Optional[_Preferencias] = None,
    mudou_formacao: bool = False,
) -> tuple[list[_Jogador], dict[str, str]]:
    """Decide quem sai e quem entra na janela seguinte (no máximo `max_trocas`)."""
    ids_campo = {j.id for j in campo}
    banco = [j for j in linha if j.id not in ids_campo]

    # Quem é obrigado a sair (estourou o limite de minutos).
    obrigados = [j for j in campo if not j.disponivel(janela, duracao, indice)]
    if len(obrigados) > max_trocas:
        nomes = ", ".join(j.nome for j in obrigados)
        raise EscalacaoInviavel(
            f"No minuto {janela[0]} precisam sair {len(obrigados)} jogadores ({nomes}) "
            f"por limite de minutos, mas só {max_trocas} podem trocar por vez. "
            "Aumente quantos trocam por vez ou relaxe os limites de minutos."
        )
    # Quem não pode sair: grupo fixo / "não sai".
    opcionais = [j for j in campo if j not in obrigados and not j.nao_sai]
    entram_possiveis = [j for j in banco if j.disponivel(janela, duracao, indice)]

    tamanho_janela = janela[1] - janela[0]
    resolucao = max(tamanho_janela / 2, 1)

    def melhor(m: int, ampliar: bool):
        """Melhor combinação de exatamente m trocas, ou None."""
        extra = m - len(obrigados)
        if m > len(entram_possiveis) or extra < 0 or extra > len(opcionais):
            return None
        pool_sai = sorted(opcionais, key=lambda j: -j.acumulado)
        pool_entra = sorted(entram_possiveis, key=lambda j: j.acumulado)
        if not ampliar:
            pool_sai = pool_sai[: extra + 3]
            pool_entra = pool_entra[: m + 3]
        melhor_combo = None
        melhor_chave = None
        for saem_extra in combinations(pool_sai, extra):
            saem = list(obrigados) + list(saem_extra)
            fica = [j for j in campo if j not in saem]
            for entram in combinations(pool_entra, m):
                # Cada troca precisa melhorar o equilíbrio de minutos.
                ganho = sum(j.acumulado for j in saem) - sum(j.acumulado for j in entram)
                if m > len(obrigados) and ganho <= 0:
                    continue
                if not _cabe_chaves(tuple(sorted(j.chave for j in fica + list(entram))), slots):
                    continue
                # Troca "pura": quem entra joga a função de quem sai.
                puras = _contar_trocas_puras(saem, entram, anterior)
                ruido = rng.uniform(-0.6, 0.6) if rng else 0.0
                # Não juntar em campo dois que só jogam do mesmo lado (dois "só direito"):
                # um deles cairia no lado errado.
                lado_ruim = _conflitos_de_lado(fica + list(entram))
                chave = (-lado_ruim, round(ganho / resolucao + ruido), puras, ganho)
                if melhor_chave is None or chave > melhor_chave:
                    melhor_chave, melhor_combo = chave, (saem, list(entram))
        return (melhor_chave, melhor_combo) if melhor_combo else None

    escolha = None
    melhor_geral = None
    # Ao mudar de formação sem ninguém sair, só vale se o time atual já cabe nela.
    campo_cabe = _cabe_chaves(tuple(sorted(j.chave for j in campo)), slots)
    minimo = len(obrigados) if (mudou_formacao and campo_cabe) else max(len(obrigados), 1)
    for m in range(minimo, min(max_trocas, len(entram_possiveis)) + 1):
        achado = melhor(m, ampliar=False) or melhor(m, ampliar=True)
        if achado and (melhor_geral is None or achado[0] > melhor_geral[0]):
            melhor_geral = achado
    if melhor_geral:
        escolha = melhor_geral[1]

    if not escolha:
        if obrigados:
            raise EscalacaoInviavel(
                f"No minuto {janela[0]} não há reserva que possa entrar no lugar de "
                f"{', '.join(j.nome for j in obrigados)} sem deixar uma posição sem jogador."
            )
        if mudou_formacao:
            lugares = _atribuir_lugares(campo, anterior, slots, prefs)
            if lugares is None:
                raise EscalacaoInviavel(
                    f"No minuto {janela[0]} não dá para mudar de formação: com os jogadores "
                    "disponíveis alguma posição ficaria sem ninguém."
                )
            return campo, lugares
        return campo, anterior  # ninguém troca nesta janela

    saem, entram = escolha
    novo_campo = [j for j in campo if j not in saem] + entram
    # Ordena estável (mesma ordem de linha) só por previsibilidade.
    lugares = _atribuir_lugares(novo_campo, anterior, slots, prefs)
    if lugares is None:  # não deveria acontecer: já testamos o encaixe
        raise EscalacaoInviavel("Não foi possível encaixar os jogadores nas posições.")
    return novo_campo, lugares


def _conflitos_de_lado(campo: list[_Jogador]) -> int:
    """Quantos jogadores sobram do mesmo lado numa função (só contam os de função única)."""
    contagem: dict[tuple[str, str], int] = {}
    for j in campo:
        if len(j.funcoes) == 1 and j.lado.get(j.funcoes[0]):
            chave = (j.funcoes[0], j.lado[j.funcoes[0]])
            contagem[chave] = contagem.get(chave, 0) + 1
    return sum(max(0, n - 1) for n in contagem.values())


def _contar_trocas_puras(
    saem: list[_Jogador], entram: list[_Jogador], anterior: dict[str, str]
) -> int:
    """Quantas trocas dá para fazer 'função por função' (zagueiro por zagueiro...)."""
    funcoes_que_saem = [anterior[j.id][:3] for j in saem]
    puras = 0
    for entrante in entram:
        for f in funcoes_que_saem:
            if f in entrante.funcoes:
                funcoes_que_saem.remove(f)
                puras += 1
                break
    return puras


# ---------------------------------------------------------------------------
# API principal
# ---------------------------------------------------------------------------
def gerar_escalacao(
    jogadores: list[dict],
    goleiro_id: str,
    duracao: int = DURACAO_PADRAO,
    n_substituicoes: int = SUBSTITUICOES_PADRAO,
    trocas_por_vez: int = TROCAS_POR_VEZ_PADRAO,
    regras: Optional[dict[str, dict]] = None,
    restricoes: Optional[list[dict]] = None,
    semente: int = 0,
    qualidade: Optional[dict[str, dict[str, float]]] = None,
    estrategia: str = "uniforme",
    forca: int = 50,
    cortes: Optional[list[int]] = None,
    formacao: str = "4-4-2",
    mudancas_formacao: Optional[list[dict]] = None,
    perfis: Optional[dict[str, dict]] = None,
    composicao: Optional[list[dict]] = None,
) -> dict[str, Any]:
    """
    Monta a escalação (4-4-2 por padrão; veja `FORMACOES`).

    Gera uma tentativa "pura" (sem sorteio) e várias outras com pequenos
    sorteios (a `semente` deixa o resultado reprodutível; mudar a semente dá
    outra escalação igualmente válida). Fica com a mais equilibrada em minutos.

    jogadores: [{"id", "nome", "posicoes": [...]}] — todos os convocados,
               inclusive o goleiro.
    goleiro_id: o goleiro fixo (nunca é trocado).
    regras: por id de jogador — {"minutos_max": int, "so_segundo_tempo": bool,
            "comeca": "titular"|"reserva", "nao_sai": bool, "grupo_fixo": bool,
            "funcao": "ZAG"...}.
    restricoes: ajustes feitos na prévia ("X começa dentro", "Y joga de ZAG"),
            veja `aplicar_restricoes`.

    qualidade: (V2) por id de jogador, a qualidade em cada função (0–1.3),
            já calculada com a tática escolhida — veja `tatica.py`. Sem isto,
            só os minutos importam (comportamento da V1).
    estrategia: "uniforme" | "forca_no_inicio" | "forca_no_final".
    forca: 10–100, quanto a qualidade pesa frente ao equilíbrio de minutos.

    formacao / mudancas_formacao: formação inicial e, se quiser mudar durante o
            jogo, [{"minuto": 60, "formacao": "4-5-1"}].
    perfis: por id, {"attr": {"pace": 80, ...}, "carac": ["canhoto", ...]}.
    composicao: regras de composição (veja `_Preferencias`).

    Levanta `EscalacaoInviavel` (mensagem em português) se não houver solução.
    """
    extra = {
        "qualidade": qualidade,
        "estrategia": estrategia,
        "forca": forca,
        "cortes": cortes,
        "formacao": formacao,
        "mudancas_formacao": mudancas_formacao,
        "perfis": perfis,
        "composicao": composicao,
    }
    # A 1ª tentativa é determinística: se ela não tem solução, o erro dela é
    # o que explica o problema ao usuário.
    melhor = _gerar_uma(
        jogadores, goleiro_id, duracao, n_substituicoes, trocas_por_vez, regras, restricoes, None,
        **extra,
    )
    melhor_nota = _nota(melhor, jogadores, regras, restricoes, qualidade)
    rng = random.Random(semente)
    for _ in range(TENTATIVAS):
        try:
            candidata = _gerar_uma(
                jogadores, goleiro_id, duracao, n_substituicoes, trocas_por_vez,
                regras, restricoes, rng, **extra,
            )
        except EscalacaoInviavel:
            continue  # essa tentativa sorteada não deu certo; as outras seguem
        nota = _nota(candidata, jogadores, regras, restricoes, qualidade)
        if nota < melhor_nota:
            melhor, melhor_nota = candidata, nota
    return melhor


def _diferenca_minutos(resultado: dict, regras: Optional[dict], restricoes: Optional[list]) -> int:
    """Maior diferença de minutos entre jogadores sem regra própria de tempo."""
    regras_finais = aplicar_restricoes(regras, restricoes)
    iguais = []
    for jid, minutos in resultado["minutos"].items():
        regra = regras_finais.get(jid, {})
        if jid == resultado["goleiro_id"] or jid in resultado["reservas_goleiro"]:
            continue
        if any(regra.get(k) for k in ("minutos_max", "so_segundo_tempo", "grupo_fixo")):
            continue
        if regra.get("comeca") == "reserva":
            continue
        iguais.append(minutos)
    return (max(iguais) - min(iguais)) if iguais else 0


def _nota(
    resultado: dict,
    jogadores: list[dict],
    regras: Optional[dict],
    restricoes: Optional[list],
    qualidade: Optional[dict] = None,
) -> tuple:
    """
    Quanto menor, melhor. V1: (diferença de minutos, trocas de função, nº de trocas).
    Com tática: a diferença de minutos conta por "janelas" inteiras e, entre
    as parecidas, vence a de maior qualidade em campo.
    """
    regras_finais = aplicar_restricoes(regras, restricoes)
    iguais = []
    for jid, minutos in resultado["minutos"].items():
        regra = regras_finais.get(jid, {})
        if jid == resultado["goleiro_id"] or jid in resultado["reservas_goleiro"]:
            continue
        # Quem tem regra própria de tempo não entra na conta de equilíbrio.
        if any(regra.get(k) for k in ("minutos_max", "so_segundo_tempo", "grupo_fixo")):
            continue
        if regra.get("comeca") == "reserva":
            continue
        iguais.append(minutos)
    diferenca = (max(iguais) - min(iguais)) if iguais else 0
    desvio = resultado.get("_desvio_troca", 0)
    if qualidade:
        janela = resultado["duracao"] / max(len(resultado["janelas"]), 1)
        total = 0.0
        for jan in resultado["janelas"]:
            for lugar, jid in jan["lugares"].items():
                total += (jan["fim"] - jan["inicio"]) * qualidade.get(jid, {}).get(lugar[:3], 0.5)
        return (
            round(diferenca / janela),
            -round(total, 2),
            len(resultado["ajustes_de_posicao"]),
            desvio,
            len(resultado["trocas"]),
        )
    return (diferenca, len(resultado["ajustes_de_posicao"]), desvio, len(resultado["trocas"]))


def _gerar_uma(
    jogadores: list[dict],
    goleiro_id: str,
    duracao: int,
    n_substituicoes: int,
    trocas_por_vez: int,
    regras: Optional[dict[str, dict]],
    restricoes: Optional[list[dict]],
    rng: Optional[random.Random],
    qualidade: Optional[dict[str, dict[str, float]]] = None,
    estrategia: str = "uniforme",
    forca: int = 50,
    cortes: Optional[list[int]] = None,
    tentativas_busca: int = 1500,
    formacao: str = "4-4-2",
    mudancas_formacao: Optional[list[dict]] = None,
    perfis: Optional[dict[str, dict]] = None,
    composicao: Optional[list[dict]] = None,
) -> dict[str, Any]:
    """Uma tentativa de escalação (com ou sem sorteio nos desempates)."""
    goleiro_id = str(goleiro_id)
    if cortes is not None:
        n_substituicoes = len(cortes)
    _validar_entrada(jogadores, goleiro_id, duracao, n_substituicoes, trocas_por_vez)
    regras_finais = aplicar_restricoes(regras, restricoes)

    goleiro = next(j for j in jogadores if str(j["id"]) == goleiro_id)
    prefs = _Preferencias(composicao or [])
    todos = [
        _Jogador(
            j,
            regras_finais.get(str(j["id"]), {}),
            (qualidade or {}).get(str(j["id"])),
            (perfis or {}).get(str(j["id"])),
        )
        for j in jogadores
    ]
    # Só entram na rotação quem sabe jogar em alguma função de linha. Quem é
    # só goleiro (o reserva dele) fica no banco sem jogar.
    linha = [j for j in todos if j.id != goleiro_id and j.funcoes]
    reservas_goleiro = [j for j in todos if j.id != goleiro_id and not j.funcoes]

    if len(linha) < len(SLOTS_LINHA):
        raise EscalacaoInviavel(
            f"Convocados insuficientes: há {len(linha)} jogador(es) de linha e são necessários 10."
        )
    janelas = janelas_dos_cortes(duracao, cortes) if cortes is not None else montar_janelas(
        duracao, n_substituicoes
    )
    # Formação de cada janela: a inicial, trocando nos minutos pedidos.
    mudancas = sorted(mudancas_formacao or [], key=lambda m: m["minuto"])
    for m in mudancas:
        if m["formacao"] not in FORMACOES:
            raise EscalacaoInviavel(f"Formação desconhecida: {m['formacao']!r}")
        if not 0 < m["minuto"] < duracao:
            raise EscalacaoInviavel("O minuto da mudança de formação deve ficar dentro do jogo.")
    slots_formacao_inicial = slots_da_formacao(formacao)  # valida o nome
    if mudancas:  # os minutos das mudanças viram momentos de troca
        pontos = {j[1] for j in janelas[:-1]} | {m["minuto"] for m in mudancas}
        janelas = janelas_dos_cortes(duracao, sorted(pontos))
    formacoes: list[str] = []
    for ini, _fim in janelas:
        atual = formacao
        for m in mudancas:
            if m["minuto"] <= ini:
                atual = m["formacao"]
        formacoes.append(atual)
    slots_por_janela = [slots_da_formacao(f) for f in formacoes]

    # Com todos os convocados dá para formar o time (em cada formação usada)?
    for nome_f in dict.fromkeys(formacoes):
        if not _tem_time_possivel(linha, slots_da_formacao(nome_f)):
            raise EscalacaoInviavel(_explicar_falta(linha, nome_f))

    fixos = [j for j in linha if j.grupo_fixo]
    if len(fixos) > len(SLOTS_LINHA):
        raise EscalacaoInviavel("O grupo que não roda tem mais de 10 jogadores de linha.")

    # Na "força no final" os melhores não precisam começar; na "força no
    # início" começar com eles pesa em dobro.
    primeiro = pesos_das_janelas(len(janelas), estrategia)[0]
    peso_q = 8.0 * max(0.0, 1 + 2 * (primeiro - 1)) if qualidade else 0.0
    campo = _escolher_titulares(
        linha, janelas[0], duracao, rng, peso_q, slots_formacao_inicial, prefs
    )
    lugares = _atribuir_lugares(campo, {}, slots_formacao_inicial, prefs)
    if lugares is None:
        raise EscalacaoInviavel(_explicar_falta(linha, formacoes[0]))

    # Fase 1 (gulosa): janela por janela, tira quem jogou mais e põe quem jogou menos.
    campos: list[list[_Jogador]] = []
    for indice, janela in enumerate(janelas):
        if indice > 0:
            campo, lugares = _proxima_janela(
                campo, linha, janela, indice, duracao, trocas_por_vez, lugares, rng,
                slots_por_janela[indice], prefs, formacoes[indice] != formacoes[indice - 1],
            )
        for j in campo:
            j.acumulado += janela[1] - janela[0]
        campos.append(list(campo))

    # Fase 2 (busca local): tenta trocar jogadores de lugar no tempo para
    # deixar os minutos ainda mais parecidos, sem quebrar nenhuma regra.
    pesos = pesos_das_janelas(len(janelas), estrategia) if qualidade else None
    campos = _melhorar(
        campos, linha, janelas, duracao, trocas_por_vez, rng or random.Random(0),
        tentativas=tentativas_busca,
        pesos_janela=pesos, k_qualidade=300.0 if qualidade else 0.0,
        folga_extra=round(forca / 100 * min(j[1] - j[0] for j in janelas))
        if (qualidade or prefs)
        else 0,
        slots_por_janela=slots_por_janela,
        prefs=prefs,
    )
    # Fase 3: respeita (se der) quando cada um prefere ser substituído, trocando
    # só "quem faz qual escala de entradas e saídas" entre jogadores com o MESMO
    # tempo — ninguém ganha nem perde minuto.
    campos = _ajustar_momento_das_trocas(
        campos, linha, janelas, duracao, trocas_por_vez, slots_por_janela,
        pesos, 300.0 if qualidade else 0.0, prefs,
    )

    historico: list[dict] = []
    trocas: list[dict] = []
    ajustes: list[dict] = []
    por_id = {j.id: j for j in todos}
    minutos_linha = {j.id: 0 for j in linha}
    anterior: dict[str, str] = {}
    for i, (janela, campo) in enumerate(zip(janelas, campos)):
        lugares = _atribuir_lugares(campo, anterior, slots_por_janela[i], prefs)
        if lugares is None:  # não deveria acontecer: a busca valida o encaixe
            raise EscalacaoInviavel("Não foi possível encaixar os jogadores nas posições.")
        if anterior:
            _registrar_trocas(janela[0], anterior, lugares, por_id, trocas, ajustes)
        for j in campo:
            minutos_linha[j.id] += janela[1] - janela[0]
        historico.append(
            {
                "inicio": janela[0],
                "fim": janela[1],
                "formacao": formacoes[i],
                "lugares": {"GOL": goleiro_id, **{lugar: jid for jid, lugar in lugares.items()}},
            }
        )
        anterior = lugares

    titulares = [
        {
            "lugar": lugar,
            "funcao": lugar[:3],
            "jogador_id": historico[0]["lugares"][lugar],
            "nome": _nome(jogadores, historico[0]["lugares"][lugar]),
        }
        for lugar in ("GOL", *slots_formacao_inicial)
    ]
    ids_titulares = {t["jogador_id"] for t in titulares}
    banco = [
        {"jogador_id": str(j["id"]), "nome": j.get("nome")}
        for j in jogadores
        if str(j["id"]) not in ids_titulares
    ]
    minutos = {str(j["id"]): 0 for j in jogadores}
    minutos[goleiro_id] = duracao
    minutos.update(minutos_linha)

    return {
        "formacao": formacoes[0],
        "mudancas_formacao": [
            {"minuto": janelas[i][0], "formacao": formacoes[i]}
            for i in range(1, len(janelas))
            if formacoes[i] != formacoes[i - 1]
        ],
        "duracao": duracao,
        "goleiro_id": goleiro_id,
        "goleiro_nome": goleiro.get("nome"),
        "janelas": historico,
        "titulares": titulares,
        "banco": banco,
        "trocas": trocas,
        "ajustes_de_posicao": ajustes,
        "minutos": minutos,
        "reservas_goleiro": [j.id for j in reservas_goleiro],
        # Uso interno (escolher entre tentativas); a rota remove antes de responder.
        "_desvio_troca": _desvio_das_preferencias(historico, linha, duracao),
    }


# ---------------------------------------------------------------------------
# Fase 2: busca local para equilibrar minutos
# ---------------------------------------------------------------------------
def _plano_valido(
    campos: list[set[str]],
    por_id: dict[str, _Jogador],
    janelas: list[tuple[int, int]],
    duracao: int,
    max_trocas: int,
    slots_por_janela: Optional[list[tuple[str, ...]]] = None,
) -> bool:
    """Confere todas as regras de um plano (um conjunto de 10 por janela)."""
    for i, ids in enumerate(campos):
        slots = slots_por_janela[i] if slots_por_janela else _SLOTS_442
        if not _cabe_chaves(tuple(sorted(por_id[j].chave for j in ids)), slots):
            return False
        if i and len(ids - campos[i - 1]) > max_trocas:
            return False
    total = len(janelas)
    for jid, j in por_id.items():
        presentes = [i for i, ids in enumerate(campos) if jid in ids]
        if j.grupo_fixo and len(presentes) != total:
            return False
        if j.comeca == "titular" and (not presentes or presentes[0] != 0):
            return False
        if j.comeca == "reserva" and presentes and presentes[0] == 0:
            return False
        if j.so_segundo_tempo and any(janelas[i][0] < duracao / 2 for i in presentes):
            return False
        if j.minutos_max is not None and (
            sum(janelas[i][1] - janelas[i][0] for i in presentes) > j.minutos_max
        ):
            return False
        if j.nao_sai and presentes and presentes != list(range(presentes[0], total)):
            return False
    return True


def _melhorar(
    campos_ini: list[list[_Jogador]],
    linha: list[_Jogador],
    janelas: list[tuple[int, int]],
    duracao: int,
    max_trocas: int,
    rng: random.Random,
    tentativas: int = 1500,
    pesos_janela: Optional[list[float]] = None,
    k_qualidade: float = 0.0,
    folga_extra: int = 0,
    slots_por_janela: Optional[list[tuple[str, ...]]] = None,
    prefs: Optional[_Preferencias] = None,
) -> list[list[_Jogador]]:
    """
    Busca local: troca "a sai, b entra" durante um trecho de janelas e fica com
    a mudança se o plano continuar válido e os minutos ficarem mais parecidos.
    """
    por_id = {j.id: j for j in linha}
    campos = [{j.id for j in c} for c in campos_ini]
    tamanho = [fim - ini for ini, fim in janelas]
    slots_j = slots_por_janela or [_SLOTS_442] * len(janelas)
    modo_pref = bool(k_qualidade or prefs)  # tática/regras de composição ativas
    # Quem tem regra própria de tempo não entra na conta de equilíbrio.
    equilibrar = [
        j.id
        for j in linha
        if not (j.minutos_max is not None or j.so_segundo_tempo or j.grupo_fixo or j.comeca == "reserva")
    ]
    if len(equilibrar) < 2 or len(janelas) < 2:
        return campos_ini

    def minutos(plano: list[set[str]]) -> dict[str, int]:
        m = {jid: 0 for jid in por_id}
        for ids, t in zip(plano, tamanho):
            for jid in ids:
                m[jid] += t
        return m

    comp_memo: dict = {}

    def comp_janela(i: int, ids: set[str]) -> float:
        """Custo de composição (regras do admin) de um time, vezes o tempo da janela."""
        chave = (i, frozenset(ids))
        v = comp_memo.get(chave)
        if v is None:
            v = 3.0 * tamanho[i] * prefs.custo_conjunto([por_id[j] for j in ids], slots_j[i])
            comp_memo[chave] = v
        return v

    def minutos_apos(
        m_base: dict[str, int], plano: list[set[str]], novo: list[set[str]]
    ) -> dict[str, int]:
        """
        Minutos de `novo` a partir dos de `plano`, mexendo só nas janelas que
        mudaram (as demais são o MESMO objeto set). Dá o mesmo resultado de
        `minutos(novo)`, sem refazer a conta das ~12 janelas a cada tentativa.
        """
        m = dict(m_base)
        for i, (antigo, atual_i) in enumerate(zip(plano, novo)):
            if atual_i is antigo:
                continue
            t = tamanho[i]
            for jid in antigo - atual_i:
                m[jid] -= t
            for jid in atual_i - antigo:
                m[jid] += t
        return m

    def custo(
        plano: list[set[str]],
        comp: Optional[float] = None,
        m: Optional[dict[str, int]] = None,
    ) -> float:
        if m is None:
            m = minutos(plano)
        quadrados = sum(m[jid] ** 2 for jid in equilibrar)
        entradas = sum(len(plano[i] - plano[i - 1]) for i in range(1, len(plano)))
        ganho_q = 0.0
        if k_qualidade and pesos_janela:
            ganho_q = k_qualidade * sum(
                t * p * sum(por_id[j].qmax for j in ids)
                for ids, t, p in zip(plano, tamanho, pesos_janela)
            )
        if comp is None:
            comp = sum(comp_janela(i, ids) for i, ids in enumerate(plano)) if prefs else 0.0
        return quadrados + 0.001 * entradas - ganho_q + comp

    comp_por_janela = [comp_janela(i, ids) if prefs else 0.0 for i, ids in enumerate(campos)]
    atual = custo(campos, sum(comp_por_janela))
    sem_melhora = 0
    # Com tática, a qualidade só reorganiza QUEM fica no banco e QUANDO: a
    # diferença de minutos entre os jogadores não pode passar da que já havia
    # (mais uma pequena folga), para continuar todo mundo jogando o mesmo.
    m0 = minutos(campos)
    limite_folga = max(m0[j] for j in equilibrar) - min(m0[j] for j in equilibrar) + folga_extra
    m = m0  # minutos do plano atual; só muda quando uma troca é aceita

    # Caminho rápido (sem tática nem regras de composição, o uso normal): cada
    # tentativa mexe só em "a sai, b entra" num trecho de janelas, então o
    # custo novo sai do atual somando só a diferença — em vez de refazer a
    # soma dos quadrados e das entradas do plano inteiro (~12 janelas) a cada
    # uma das centenas de tentativas. Os números são inteiros, então o
    # resultado é idêntico ao do cálculo completo (`custo`), tentativa a
    # tentativa, e as sorteios de `rng` seguem na mesma ordem.
    rapido = not modo_pref
    equil_set = set(equilibrar)
    n_janelas = len(campos)
    min_tam = min(tamanho)
    quad = sum(m[j] ** 2 for j in equilibrar)
    ent = sum(len(campos[i] - campos[i - 1]) for i in range(1, n_janelas))
    folga = max(m[j] for j in equilibrar) - min(m[j] for j in equilibrar)
    # Por janela: quem está em campo (ordenado) e quem está fora, na ordem de
    # `por_id`. Só mudam quando uma troca é aceita; antes eram refeitos a cada
    # tentativa. Mesma ordem de antes, então o sorteio escolhe os mesmos jogadores.
    em_campo_ord: list[Optional[list[str]]] = [None] * n_janelas
    fora_de_campo: list[Optional[list[str]]] = [None] * n_janelas
    for _ in range(tentativas):
        if not rapido:
            folga = max(m[j] for j in equilibrar) - min(m[j] for j in equilibrar)
        if folga <= min_tam and sem_melhora > 200 and not modo_pref:
            break
        if modo_pref and sem_melhora > 350:
            break
        novo = None
        if modo_pref and len(campos) > 1 and rng.random() < 0.5:
            # Troca de "horários": a joga onde b ia jogar e b onde a ia jogar.
            # Os minutos de cada um quase não mudam; só muda QUANDO cada um joga.
            w1, w2 = rng.sample(range(len(campos)), 2)
            a_opcoes = sorted(campos[w1] - campos[w2])
            b_opcoes = sorted(campos[w2] - campos[w1])
            if a_opcoes and b_opcoes:
                a, b = rng.choice(a_opcoes), rng.choice(b_opcoes)
                novo = list(campos)  # só as janelas mexidas viram cópia nova
                novo[w1], novo[w2] = set(campos[w1]), set(campos[w2])
                novo[w1].remove(a)
                novo[w1].add(b)
                novo[w2].remove(b)
                novo[w2].add(a)
        if novo is None:
            w = rng.randrange(len(campos))
            if rapido:
                if em_campo_ord[w] is None:
                    em_campo_ord[w] = sorted(campos[w])
                    fora_de_campo[w] = [jid for jid in por_id if jid not in campos[w]]
                saem, entram = em_campo_ord[w], fora_de_campo[w]
            else:
                saem = sorted(campos[w])
                entram = [jid for jid in por_id if jid not in campos[w]]
            if not entram:
                break
            a, b = rng.choice(saem), rng.choice(entram)
            lo = hi = w
            while lo > 0 and a in campos[lo - 1] and b not in campos[lo - 1]:
                lo -= 1
            while hi < len(campos) - 1 and a in campos[hi + 1] and b not in campos[hi + 1]:
                hi += 1
            lo, hi = rng.randint(lo, w), rng.randint(w, hi)
            novo = list(campos)  # só as janelas mexidas viram cópia nova
            for i in range(lo, hi + 1):
                novo[i] = set(campos[i])
                novo[i].remove(a)
                novo[i].add(b)
            if rapido:
                dur = sum(tamanho[lo : hi + 1])  # minutos que a perde e b ganha
                qa, qb = m[a], m[b]
                quad_novo = quad
                if a in equil_set:
                    quad_novo += (qa - dur) ** 2 - qa**2
                if b in equil_set:
                    quad_novo += (qb + dur) ** 2 - qb**2
                # "Entradas" só mudam nas fronteiras que encostam no trecho mexido.
                ent_novo = ent
                for p in range(max(lo, 1), min(hi + 1, n_janelas - 1) + 1):
                    ent_novo += len(novo[p] - novo[p - 1]) - len(campos[p] - campos[p - 1])
                valor = quad_novo + 0.001 * ent_novo
                if valor < atual - 1e-9 and _plano_valido(
                    novo, por_id, janelas, duracao, max_trocas, slots_j
                ):
                    campos, atual, sem_melhora = novo, valor, 0
                    m = dict(m)
                    m[a] -= dur
                    m[b] += dur
                    quad, ent = quad_novo, ent_novo
                    folga = max(m[j] for j in equilibrar) - min(m[j] for j in equilibrar)
                    for i in range(lo, hi + 1):  # essas janelas mudaram de gente
                        em_campo_ord[i] = None
                else:
                    sem_melhora += 1
                continue
        if prefs:
            comp_nova = list(comp_por_janela)
            for i in range(len(novo)):
                if novo[i] != campos[i]:
                    comp_nova[i] = comp_janela(i, novo[i])
        else:
            comp_nova = comp_por_janela
        mn = minutos_apos(m, campos, novo)
        valor = custo(novo, sum(comp_nova), mn)
        if modo_pref:
            if max(mn[j] for j in equilibrar) - min(mn[j] for j in equilibrar) > limite_folga:
                sem_melhora += 1
                continue
        if valor < atual - 1e-9 and _plano_valido(
            novo, por_id, janelas, duracao, max_trocas, slots_j
        ):
            campos, atual, sem_melhora, m = novo, valor, 0, mn
            comp_por_janela = comp_nova
        else:
            sem_melhora += 1
    return [[por_id[jid] for jid in sorted(ids)] for ids in campos]


def _momento_alvo(pref: str, inicios: list[int], duracao: int) -> int:
    """Início (em minutos) da troca que o jogador prefere."""
    trocas = inicios[1:]  # início de cada janela depois da primeira = momentos de troca
    if not trocas:
        return 0
    meio = min(range(len(trocas)), key=lambda i: abs(trocas[i] - duracao / 2))
    if pref == "primeira":
        return trocas[0]
    if pref == "ultima":
        return trocas[-1]
    if pref == "antes_intervalo":
        return trocas[max(meio - 1, 0)]
    if pref == "depois_intervalo":
        return trocas[min(meio + 1, len(trocas) - 1)]
    return trocas[meio]  # intervalo


def _desvio_de_um(pref: str, presente: list[bool], inicios: list[int], duracao: int) -> int:
    """Quão longe (em minutos) o jogador está do que prefere; 0 = como queria."""
    if len(inicios) < 2:
        return 0
    if pref == "comeca_fora":
        return (inicios[1] - inicios[0]) if presente[0] else 0
    alvo = _momento_alvo(pref, inicios, duracao)
    return sum(
        abs(inicios[i] - alvo) for i in range(1, len(presente)) if presente[i] != presente[i - 1]
    )


def _desvio_do_jogador(j: _Jogador, presente: list[bool], inicios: list[int], duracao: int) -> int:
    """
    Quanto o plano está longe do que este jogador "pede":
    - a troca que prefere (se escolheu), vezes o peso dele (1–5);
    - e, quanto maior o peso, mais ele deveria começar de titular — a menos que
      ele mesmo prefira começar fora. Peso médio (3) não puxa nem empurra ninguém.
    """
    total = 0
    if j.troca_pref:
        total += j.peso_pref * _desvio_de_um(j.troca_pref, presente, inicios, duracao)
    if len(inicios) >= 2 and not presente[0] and j.troca_pref != "comeca_fora":
        total += (j.peso_pref - 1) * (inicios[1] - inicios[0])
    return total


def _desvio_das_preferencias(historico: list[dict], linha: list[_Jogador], duracao: int) -> int:
    """Soma, de todos, do desvio ao que cada um prefere (ponderado pelo peso)."""
    inicios = [j["inicio"] for j in historico]
    return sum(
        _desvio_do_jogador(
            j, [j.id in jan["lugares"].values() for jan in historico], inicios, duracao
        )
        for j in linha
    )


def _ajustar_momento_das_trocas(
    campos: list[list[_Jogador]],
    linha: list[_Jogador],
    janelas: list[tuple[int, int]],
    duracao: int,
    max_trocas: int,
    slots_por_janela: list[tuple[str, ...]],
    pesos_janela: Optional[list[float]],
    k_qualidade: float,
    prefs: Optional[_Preferencias],
) -> list[list[_Jogador]]:
    """
    Preferência de momento da troca (1ª, intervalo ou última). Nunca é
    obrigatória: só troca de lugar, no tempo, dois jogadores que jogam EXATAMENTE
    o mesmo número de minutos (a "escala" de entradas e saídas de um passa para
    o outro), e só se o plano continuar valendo todas as regras e a tática/
    composição não piorar. Assim ninguém ganha nem perde minuto. Também decide,
    entre quem joga o mesmo tempo, quem começa: o de maior peso, salvo se ele
    preferir começar fora.
    """
    # Há o que ajustar se alguém escolheu uma troca ou se os pesos diferem (quem
    # pesa mais começa de titular).
    if len(janelas) < 2 or not (
        any(j.troca_pref for j in linha) or len({j.peso_pref for j in linha}) > 1
    ):
        return campos
    por_id = {j.id: j for j in linha}
    plano = [{j.id for j in c} for c in campos]
    inicios = [ini for ini, _ in janelas]
    tamanho = [fim - ini for ini, fim in janelas]

    def desvio(p: list[set[str]]) -> int:
        return sum(
            _desvio_do_jogador(j, [j.id in s for s in p], inicios, duracao) for j in linha
        )

    def extra(p: list[set[str]]) -> float:
        """Tática e composição (menor = melhor), igual à busca anterior."""
        total = 0.0
        if k_qualidade and pesos_janela:
            total -= k_qualidade * sum(
                t * w * sum(por_id[j].qmax for j in ids)
                for ids, t, w in zip(p, tamanho, pesos_janela)
            )
        if prefs:
            total += sum(
                3.0 * t * prefs.custo_conjunto([por_id[j] for j in ids], slots)
                for ids, t, slots in zip(p, tamanho, slots_por_janela)
            )
        return total

    atual, base_extra = desvio(plano), extra(plano)
    for _ in range(20):
        if atual <= 0:
            break
        minutos = {
            jid: sum(t for ids, t in zip(plano, tamanho) if jid in ids) for jid in por_id
        }
        melhor: Optional[tuple[int, list[set[str]]]] = None
        for a, b in combinations(sorted(por_id), 2):
            if minutos[a] != minutos[b]:
                continue
            novo = []
            mudou = False
            for ids in plano:
                if (a in ids) != (b in ids):
                    ids = (ids - {a}) | {b} if a in ids else (ids - {b}) | {a}
                    mudou = True
                novo.append(ids)
            if not mudou:
                continue
            d = desvio(novo)
            if d >= atual or (melhor and d >= melhor[0]):
                continue
            if not _plano_valido(novo, por_id, janelas, duracao, max_trocas, slots_por_janela):
                continue
            if extra(novo) > base_extra + 1e-6:
                continue
            melhor = (d, novo)
        if not melhor:
            break
        atual, plano = melhor
        base_extra = extra(plano)
    return [[por_id[jid] for jid in sorted(ids)] for ids in plano]


def _nome(jogadores: list[dict], jogador_id: str) -> Optional[str]:
    return next((j.get("nome") for j in jogadores if str(j["id"]) == jogador_id), None)


def _tem_time_possivel(linha: list[_Jogador], slots: tuple[str, ...] = _SLOTS_442) -> bool:
    """Existe alguma escolha de 10 entre `linha` que preencha todos os lugares?"""
    custo = [[0 if lugar[:3] in j.funcoes else _PROIBIDO for j in linha] for lugar in slots]
    escolha = _hungaro(custo)
    return all(custo[i][c] < _PROIBIDO for i, c in enumerate(escolha))


def _registrar_trocas(
    minuto: int,
    anterior: dict[str, str],
    atual: dict[str, str],
    por_id: dict[str, _Jogador],
    trocas: list[dict],
    ajustes: list[dict],
) -> None:
    """Escreve as substituições (sai/entra) e mudanças de função desta janela."""
    saem = [jid for jid in anterior if jid not in atual]
    entram = [jid for jid in atual if jid not in anterior]
    restantes = list(saem)
    for jid in entram:
        funcao = atual[jid][:3]
        # Prefere casar com quem saiu da mesma função (zagueiro por zagueiro).
        par = next((s for s in restantes if anterior[s][:3] == funcao), None) or restantes[0]
        restantes.remove(par)
        trocas.append(
            {
                "minuto": minuto,
                "sai": par,
                "sai_nome": por_id[par].nome,
                "entra": jid,
                "entra_nome": por_id[jid].nome,
                "funcao": funcao,
                "lugar": atual[jid],
            }
        )
    for jid, lugar in atual.items():
        if jid in anterior and anterior[jid][:3] != lugar[:3]:
            ajustes.append(
                {
                    "minuto": minuto,
                    "jogador_id": jid,
                    "nome": por_id[jid].nome,
                    "de": anterior[jid][:3],
                    "para": lugar[:3],
                }
            )


def trocar_posicoes(resultado: dict, indice_janela: int, jogador_a: str, jogador_b: str) -> dict:
    """
    Ajuste manual do administrador: dois jogadores EM CAMPO numa janela trocam de
    lugar entre si. Só muda aquela janela — quem entra e quem sai, e os minutos,
    ficam exatamente como estão; só as listas de substituições e "mudanças de
    posição" são refeitas. Devolve uma cópia do resultado.
    """
    from copy import deepcopy
    from types import SimpleNamespace

    novo = deepcopy(resultado)
    janelas = novo["janelas"]
    if not 0 <= indice_janela < len(janelas):
        raise EscalacaoInviavel("Momento do jogo inválido.")
    if jogador_a == jogador_b:
        raise EscalacaoInviavel("Escolha dois jogadores diferentes.")
    lugares = janelas[indice_janela]["lugares"]  # lugar -> jogador
    onde = {jid: lugar for lugar, jid in lugares.items()}
    for jid in (jogador_a, jogador_b):
        if jid not in onde:
            raise EscalacaoInviavel("Os dois jogadores precisam estar em campo neste momento.")
        if onde[jid] == "GOL":
            raise EscalacaoInviavel("O goleiro não troca de posição.")
    lugares[onde[jogador_a]], lugares[onde[jogador_b]] = jogador_b, jogador_a

    jogadores = novo.get("jogadores", {})
    por_id = {
        jid: SimpleNamespace(nome=(jogadores.get(jid) or {}).get("nome") or jid)
        for jan in janelas
        for jid in jan["lugares"].values()
    }
    trocas: list[dict] = []
    ajustes: list[dict] = []
    anterior: dict[str, str] = {}
    for jan in janelas:
        atual = {jid: lugar for lugar, jid in jan["lugares"].items() if lugar != "GOL"}
        if anterior:
            _registrar_trocas(jan["inicio"], anterior, atual, por_id, trocas, ajustes)  # type: ignore[arg-type]
        anterior = atual
    novo["trocas"], novo["ajustes_de_posicao"] = trocas, ajustes
    if indice_janela == 0:  # os titulares mostram a 1ª janela
        for t in novo.get("titulares", []):
            if t["lugar"] != "GOL":
                t["jogador_id"] = janelas[0]["lugares"][t["lugar"]]
                t["nome"] = (jogadores.get(t["jogador_id"]) or {}).get("nome") or t["jogador_id"]
    novo.pop("_desvio_troca", None)
    return novo


# ---------------------------------------------------------------------------
# Modo automático: o computador escolhe quando trocar e quantos trocam
# ---------------------------------------------------------------------------
def _cortes_uniformes(duracao: int, n_janelas: int) -> list[int]:
    """
    Janelas quase iguais (diferem no máximo 1 minuto). Cada corte é arredondado
    PARA CIMA (por causa do acréscimo).
    """
    cortes = {math.ceil(duracao * i / n_janelas - 1e-9) for i in range(1, n_janelas)}
    return sorted(c for c in cortes if 0 < c < duracao)


def _encaixar_mudancas(mudancas: Optional[list[dict]], cortes: list[int]) -> list[dict]:
    """
    A mudança de formação acontece junto com uma troca de jogadores (não faz
    sentido parar o jogo só para mudar o desenho do time): leva cada mudança
    para o momento de troca mais próximo.
    """
    if not mudancas or not cortes:
        return list(mudancas or [])
    saida: dict[int, dict] = {}
    for m in sorted(mudancas, key=lambda m: m["minuto"]):
        alvo = min(cortes, key=lambda c: (abs(c - m["minuto"]), c))
        saida[alvo] = {"minuto": alvo, "formacao": m["formacao"]}
    return [saida[k] for k in sorted(saida)]


def _cortes_ciclicos(n_linha: int, duracao: int) -> list[int]:
    """
    Minutos de troca de um rodízio em que cada um fica no banco o mesmo tempo.

    Cada vaga do banco é uma "pista" de `duracao` minutos; os jogadores
    sentam um depois do outro, cada um por `duracao * banco / n_linha`
    minutos. Os minutos em que alguém senta/levanta viram as trocas, sempre
    arredondados para cima (por causa do acréscimo).
    """
    banco = n_linha - len(SLOTS_LINHA)
    if banco <= 0:
        return []
    passo = duracao * banco / n_linha
    cortes = set()
    for k in range(1, n_linha):
        t = (k * passo) % duracao
        corte = math.ceil(t - 1e-9)
        if 0 < corte < duracao:
            cortes.add(corte)
    return sorted(cortes)


def _quantos_de_linha(jogadores: list[dict], goleiro_id: str) -> int:
    return sum(
        1
        for j in jogadores
        if str(j["id"]) != str(goleiro_id)
        and [f for f in funcoes_do_jogador(j.get("posicoes", [])) if f != "GOL"]
    )


def _escolher_fixos(
    jogadores: list[dict],
    goleiro_id: str,
    quantos: int,
    regras: dict[str, dict],
    qualidade: Optional[dict[str, dict[str, float]]],
    perfis: Optional[dict[str, dict]],
) -> list[str]:
    """
    Quem fica o jogo todo para as trocas ficarem mais simples. Prefere os de
    maior qualidade (se há tática/atributos); sem isso, os que cobrem posições
    escassas no elenco. Só escolhe quem não tem regra própria.
    """
    if quantos <= 0:
        return []
    linha = [
        _Jogador(j, regras.get(str(j["id"]), {}), None, (perfis or {}).get(str(j["id"])))
        for j in jogadores
        if str(j["id"]) != str(goleiro_id)
    ]
    linha = [j for j in linha if j.funcoes]
    oferta = {f: sum(1 for j in linha if f in j.funcoes) or 1 for f in FUNCOES_LINHA}

    def pontos(j: _Jogador) -> float:
        if qualidade and qualidade.get(j.id):
            return 100 * max(qualidade[j.id].values())
        return sum(1 / oferta[f] for f in j.funcoes)

    livres = [
        j
        for j in linha
        if not any(
            regras.get(j.id, {}).get(k)
            for k in ("minutos_max", "so_segundo_tempo", "comeca", "funcao", "grupo_fixo", "nao_sai")
        )
    ]
    livres.sort(key=lambda j: -pontos(j))
    return [j.id for j in livres[:quantos]]


def _gerar_automatico_base(
    jogadores: list[dict],
    goleiro_id: str,
    duracao: int = DURACAO_PADRAO,
    regras: Optional[dict[str, dict]] = None,
    restricoes: Optional[list[dict]] = None,
    semente: int = 0,
    qualidade: Optional[dict[str, dict[str, float]]] = None,
    estrategia: str = "uniforme",
    forca: int = 50,
    formacao: str = "4-4-2",
    mudancas_formacao: Optional[list[dict]] = None,
    perfis: Optional[dict[str, dict]] = None,
    composicao: Optional[list[dict]] = None,
    intervalo_minimo: int = 10,
    tolerancia: int = 5,
    max_momentos: Optional[int] = None,
    max_trocas: Optional[int] = None,
    quantos_fixos: int = 0,
) -> dict[str, Any]:
    """
    Como `gerar_escalacao`, mas sem o usuário dizer quantas substituições nem
    quantos trocam por vez: testa vários jeitos e escolhe, nesta ordem:
    1. tempo parecido: diferença de minutos até `tolerancia`;
    2. poucos momentos de troca (cada troca fica a pelo menos `intervalo_minimo`
       minutos da outra, e há no máximo `max_momentos`);
    3. qualidade (se há tática), poucas mudanças de posição e poucas trocas.

    `quantos_fixos`: o sistema escolhe tantos jogadores para ficarem o jogo
    todo (trocas mais simples). O resultado ganha `plano`:
    {"n_substituicoes", "trocas_por_vez", "cortes", "fixos"}.
    """
    goleiro_id = str(goleiro_id)
    regras = {k: dict(v) for k, v in (regras or {}).items()}
    fixos = _escolher_fixos(
        jogadores, goleiro_id, quantos_fixos, aplicar_restricoes(regras, restricoes), qualidade, perfis
    )
    for jid in fixos:
        regras.setdefault(jid, {})["grupo_fixo"] = True

    n_linha = _quantos_de_linha(jogadores, goleiro_id)
    banco = max(n_linha - len(SLOTS_LINHA), 0)
    mud_minutos = {m["minuto"] for m in (mudancas_formacao or [])}
    if banco == 0:
        candidatos_cortes: list[list[int]] = [[]]
    else:
        n_rodando = n_linha - len(fixos)
        opcoes = [_cortes_ciclicos(n_rodando, duracao)] if n_rodando > len(SLOTS_LINHA) - len(fixos) else []
        opcoes += [_cortes_uniformes(duracao, w) for w in range(2, 13)]
        candidatos_cortes = []
        vistos = set()
        for cortes in opcoes:
            efetivos = sorted(set(cortes) | (mud_minutos if not cortes else set()))
            lacunas = [y - x for x, y in zip([0] + cortes, cortes + [duracao])]
            if not cortes or tuple(cortes) in vistos:
                continue
            if min(lacunas) < intervalo_minimo:
                continue
            if max_momentos is not None and len(efetivos) > max_momentos:
                continue
            vistos.add(tuple(cortes))
            candidatos_cortes.append(cortes)
        if not candidatos_cortes:
            # Nenhum jeito respeita os limites: tenta o mais simples possível.
            candidatos_cortes = [_cortes_uniformes(duracao, 2), _cortes_uniformes(duracao, 3)]
    maximos = [max_trocas] if max_trocas else list(range(1, min(max(banco, 1), 4) + 1))
    comuns_base = dict(
        qualidade=qualidade,
        estrategia=estrategia,
        forca=forca,
        formacao=formacao,
        perfis=perfis,
        composicao=composicao,
    )

    def comuns_de(cortes: list[int]) -> dict:
        return dict(comuns_base, mudancas_formacao=_encaixar_mudancas(mudancas_formacao, cortes))

    def chave(res: dict) -> tuple:
        diferenca = _diferenca_minutos(res, regras, restricoes)
        momentos = len(res["janelas"]) - 1
        valor = 0.0
        if qualidade:
            pesos = pesos_das_janelas(len(res["janelas"]), estrategia)
            for peso, jan in zip(pesos, res["janelas"]):
                for lugar, jid in jan["lugares"].items():
                    valor += (jan["fim"] - jan["inicio"]) * peso * qualidade.get(jid, {}).get(lugar[:3], 0.5)
        return (
            max(diferenca - tolerancia, 0),
            momentos,
            -round(valor / 5),
            len(res["ajustes_de_posicao"]),
            res.get("_desvio_troca", 0),
            len(res["trocas"]),
            diferenca,
        )

    # 1) Triagem rápida: uma tentativa de cada combinação.
    triagem = []
    ultimo_erro: Optional[EscalacaoInviavel] = None
    for cortes in candidatos_cortes:
        for maximo in maximos:
            try:
                res = _gerar_uma(
                    jogadores, goleiro_id, duracao, len(cortes), maximo, regras, restricoes,
                    None, cortes=cortes, tentativas_busca=300, **comuns_de(cortes),
                )
            except EscalacaoInviavel as erro:
                ultimo_erro = erro
                continue
            triagem.append((chave(res), cortes, maximo))
    if not triagem:
        raise ultimo_erro or EscalacaoInviavel("Não foi possível montar a escalação.")
    triagem.sort(key=lambda x: (x[0], len(x[1]), x[2]))

    # 2) As melhores passam pelo gerador completo (várias tentativas).
    melhor = None
    melhor_chave = None
    for _, cortes, maximo in triagem[:3]:
        try:
            res = gerar_escalacao(
                jogadores, goleiro_id, duracao, len(cortes), maximo, regras, restricoes,
                semente, cortes=cortes, **comuns_de(cortes),
            )
        except EscalacaoInviavel:
            continue
        k = chave(res)
        if melhor_chave is None or k < melhor_chave:
            melhor, melhor_chave = res, k
            melhor["plano"] = {
                "n_substituicoes": len(res["janelas"]) - 1,
                "trocas_por_vez": maximo,
                "cortes": [j["inicio"] for j in res["janelas"][1:]],
                "fixos": fixos,
            }
    if melhor is None:
        raise ultimo_erro or EscalacaoInviavel("Não foi possível montar a escalação.")
    return melhor


def gerar_automatico(
    jogadores: list[dict],
    goleiro_id: str,
    duracao: int = DURACAO_PADRAO,
    **opcoes: Any,
) -> dict[str, Any]:
    """
    Gera a escalação automática. O tempo igual vem PRIMEIRO: se a tática ou as
    regras de composição impedirem que todo mundo jogue quase o mesmo tempo, o
    sistema refaz sem elas e avisa (`plano["aviso"]`).
    """
    res = _gerar_automatico_base(jogadores, goleiro_id, duracao, **opcoes)
    tolerancia = opcoes.get("tolerancia", 5)

    def dif(r: dict) -> int:
        com_fixos = {k: dict(v) for k, v in (opcoes.get("regras") or {}).items()}
        for jid in (r.get("plano") or {}).get("fixos", []):
            com_fixos.setdefault(jid, {})["grupo_fixo"] = True
        return _diferenca_minutos(r, com_fixos, opcoes.get("restricoes"))

    if dif(res) <= tolerancia or not (opcoes.get("qualidade") or opcoes.get("composicao")):
        return res
    simples = dict(opcoes, qualidade=None, composicao=None)
    try:
        alt = _gerar_automatico_base(jogadores, goleiro_id, duracao, **simples)
    except EscalacaoInviavel:
        return res
    if dif(alt) < dif(res):
        alt["plano"]["aviso"] = (
            "Para todo mundo jogar o mesmo tempo, a tática e as regras de composição "
            "foram deixadas de lado nesta opção."
        )
        return alt
    return res


def avisos_de_igualdade(
    jogadores: list[dict],
    goleiro_id: str,
    duracao: int,
    regras: Optional[dict[str, dict]] = None,
    restricoes: Optional[list[dict]] = None,
    formacao: str = "4-4-2",
    mudancas_formacao: Optional[list[dict]] = None,
    fixos_em: Optional[dict[str, str]] = None,
) -> list[str]:
    """
    Avisos (em português) quando é IMPOSSÍVEL todo mundo jogar o mesmo tempo
    por causa das posições, ex.: 3 atacantes que só jogam de atacante para
    2 vagas. Diz quem é afetado e como resolver.
    """
    regras_finais = aplicar_restricoes(regras, restricoes)
    jogs = [
        _Jogador(j, regras_finais.get(str(j["id"]), {}))
        for j in jogadores
        if str(j["id"]) != str(goleiro_id)
    ]
    # `fixos_em` = {id: função}: jogadores que (hipoteticamente) ficam o jogo todo.
    fixos_em = fixos_em or {}
    linha = [j for j in jogs if j.funcoes and not j.grupo_fixo and j.id not in fixos_em]
    fixos = [j for j in jogs if j.funcoes and (j.grupo_fixo or j.id in fixos_em)]
    if len(linha) + len(fixos) <= len(SLOTS_LINHA):
        return []
    # Minutos de vaga de cada função durante o jogo (leva em conta mudanças de formação).
    pontos = sorted({0, *(m["minuto"] for m in (mudancas_formacao or [])), duracao})
    capacidade_por_funcao = {f: 0 for f in FUNCOES_LINHA}
    for ini, fim in zip(pontos[:-1], pontos[1:]):
        atual = formacao
        for m in sorted(mudancas_formacao or [], key=lambda m: m["minuto"]):
            if m["minuto"] <= ini:
                atual = m["formacao"]
        for f in FUNCOES_LINHA:
            capacidade_por_funcao[f] += (fim - ini) * FORMACOES[atual][f]
    for f in FUNCOES_LINHA:  # quem fica o jogo todo já ocupa parte das vagas
        capacidade_por_funcao[f] -= sum(
            duracao for j in fixos if fixos_em.get(j.id, j.funcoes[0] if len(j.funcoes) == 1 else None) == f
        )
    if any(c < 0 for c in capacidade_por_funcao.values()):
        return ["Não há vaga para todos os fixos."]
    vagas_totais = sum(capacidade_por_funcao.values())
    alvo = vagas_totais / max(len(linha), 1)  # minutos de cada um se fosse igual
    avisos: list[str] = []
    achados: list[set[str]] = []
    for tamanho in range(1, len(FUNCOES_LINHA) + 1):
        for conjunto in combinations(FUNCOES_LINHA, tamanho):
            funcoes = set(conjunto)
            presos = [j for j in linha if set(j.funcoes) <= funcoes]
            capacidade = sum(capacidade_por_funcao[f] for f in funcoes)
            if not presos or len(presos) * alvo <= capacidade + 1e-9:
                continue
            ids = {j.id for j in presos}
            if any(antigo <= ids for antigo in achados):
                continue  # já avisado por um grupo menor
            achados.append(ids)
            nomes = ", ".join(j.nome for j in presos)
            onde = " / ".join(NOMES_FUNCAO[f] for f in FUNCOES_LINHA if f in funcoes)
            vagas = round(capacidade / duracao)
            avisos.append(
                f"{nomes} só jogam de {onde}: são {len(presos)} jogadores para {vagas} vaga(s), "
                f"então cada um joga no máximo {int(capacidade // len(presos))} min (os outros jogam "
                "mais). Veja as opções abaixo (mudar de formação ou deixar alguém jogar o "
                "jogo todo) ou deixe um deles jogar em outra posição (regra \"Joga de...\")."
            )
    return avisos


def _funcoes_de_fixo(
    jogador: "_Jogador", formacao: str, mudancas_formacao: Optional[list[dict]]
) -> list[str]:
    """Funções em que o jogador cabe o jogo todo (a formação precisa ter vaga em todas as fases)."""
    formacoes = [formacao, *(m["formacao"] for m in (mudancas_formacao or []))]
    return [f for f in jogador.funcoes if all(FORMACOES[x][f] >= 1 for x in formacoes)]


def combinacoes_de_fixos(
    jogadores: list[dict],
    goleiro_id: str,
    quantos: int,
    duracao: int = DURACAO_PADRAO,
    regras: Optional[dict[str, dict]] = None,
    restricoes: Optional[list[dict]] = None,
    formacao: str = "4-4-2",
    mudancas_formacao: Optional[list[dict]] = None,
    **_: Any,
) -> list[list[str]]:
    """
    Todas as combinações de `quantos` jogadores que PODEM ficar o jogo todo sem
    atrapalhar o tempo igual dos outros (conta rápida por capacidade das vagas,
    sem gerar a escalação). Quem tem regra própria não entra.
    """
    regras_finais = aplicar_restricoes(regras, restricoes)
    jogs = [
        _Jogador(j, regras_finais.get(str(j["id"]), {}))
        for j in jogadores
        if str(j["id"]) != str(goleiro_id)
    ]
    jogs = [j for j in jogs if j.funcoes]
    base = len(avisos_de_igualdade(jogadores, goleiro_id, duracao, regras, restricoes, formacao, mudancas_formacao))
    livres = [
        j
        for j in jogs
        if not any(
            regras_finais.get(j.id, {}).get(k)
            for k in ("minutos_max", "so_segundo_tempo", "comeca", "funcao", "grupo_fixo", "nao_sai")
        )
    ]
    validas: list[list[str]] = []
    for grupo in combinations(livres, quantos):
        opcoes_funcao = [_funcoes_de_fixo(j, formacao, mudancas_formacao) for j in grupo]
        if not all(opcoes_funcao):
            continue
        funcionou = False
        for escolha in product(*opcoes_funcao):
            avisos = avisos_de_igualdade(
                jogadores, goleiro_id, duracao, regras, restricoes, formacao, mudancas_formacao,
                fixos_em={j.id: f for j, f in zip(grupo, escolha)},
            )
            if len(avisos) <= base:
                funcionou = True
                break
        if funcionou:
            validas.append([j.id for j in grupo])
    return validas


def sugerir_fixos(
    jogadores: list[dict],
    goleiro_id: str,
    atual: dict[str, Any],
    **opcoes: Any,
) -> Optional[dict[str, Any]]:
    """
    Se deixar 1 ou 2 jogadores o jogo todo deixa as trocas bem mais simples
    (menos momentos de troca ou tempo mais parecido), devolve a dica; senão None.
    `atual` é o resultado sem ninguém fixo; `opcoes` são os mesmos argumentos
    usados em `gerar_automatico`.
    """
    regras = opcoes.get("regras")
    restricoes = opcoes.get("restricoes")
    tolerancia = opcoes.get("tolerancia", 5)

    def resumo(res: dict) -> tuple[int, int]:
        # Quem joga o jogo todo de propósito não conta na diferença de tempo.
        com_fixos = {k: dict(v) for k, v in (regras or {}).items()}
        for jid in (res.get("plano") or {}).get("fixos", []):
            com_fixos.setdefault(jid, {})["grupo_fixo"] = True
        return len(res["janelas"]) - 1, _diferenca_minutos(res, com_fixos, restricoes)

    momentos, dif = resumo(atual)
    if momentos <= 3 and dif <= tolerancia:
        return None
    melhor = None
    for k in (1, 2):
        try:
            res = gerar_automatico(jogadores, goleiro_id, quantos_fixos=k, **opcoes)
        except EscalacaoInviavel:
            continue
        m2, d2 = resumo(res)
        # Só vale a dica se melhora de verdade e mantém o tempo dentro do aceito.
        if d2 <= tolerancia and (m2 <= momentos - 2 or (dif > tolerancia and m2 <= momentos)):
            if melhor is None or (m2, k) < (melhor[1], melhor[0]):
                melhor = (k, m2, res)
    if not melhor:
        return None
    k, m2, res = melhor
    nomes = [
        next((j.get("nome") for j in jogadores if str(j["id"]) == jid), jid)
        for jid in res["plano"]["fixos"]
    ]
    return {
        "quantos_fixos": k,
        "fixos": nomes,
        "momentos": m2,
        "texto": (
            f"Dica: deixando {', '.join(nomes)} jogar o jogo todo, as trocas caem de "
            f"{momentos} para {m2} momento(s) e ficam mais simples."
        ),
    }


def _gerar_ou_none(argumentos: tuple) -> Optional[dict]:
    """Roda `gerar_automatico` (usado em processos separados); None se for inviável."""
    jogadores, goleiro_id, kwargs = argumentos
    try:
        return gerar_automatico(jogadores, goleiro_id, **kwargs)
    except EscalacaoInviavel:
        return None


# ---------------------------------------------------------------------------
# Execução em paralelo (processos separados)
# ---------------------------------------------------------------------------
# Só muda COMO as gerações rodam, nunca o resultado: cada trabalho é o mesmo
# `gerar_automatico` com a mesma entrada (e semente), em série ou no pool.
logger = logging.getLogger(__name__)

PROCESSOS_PADRAO = 3
# Prazo do lote inteiro, não de cada trabalho. Antes eram 120 s por trabalho,
# esperados um depois do outro, sem limite total.
# 600 s = cerca de 2× o pior caso estimado em produção: "Quem joga o jogo
# todo" com 18 convocados gasta 40–47 s de CPU local × fator 4–6 da Render
# free = 162–279 s (o bench simula 186–274 s). Duas gerações ao mesmo tempo
# quase dobram isso, e o prazo não pode cortar geração normal.
# Limite da Render: a documentação (lida em 2026-12-10) não fixa duração
# máxima de requisição HTTP para web services. Nada sobre isso em
# https://render.com/docs/web-services, https://render.com/docs/free,
# https://render.com/docs/faq nem https://render.com/docs/troubleshooting-deploys.
# O único número de tempo é o do plano free: o serviço hiberna após 15 min
# SEM tráfego, o que não corta uma requisição em andamento [hipótese].
PRAZO_PADRAO_S = 600.0
MSG_DEMORADA = "A geração demorou demais. Tente de novo em instantes."

_PISCINA: Any = None
_PISCINA_PROCESSOS = 0
# Rotas `def` rodam em threads: duas gerações podem chegar juntas.
_PISCINA_LOCK = threading.Lock()


def _processos_do_pool() -> int:
    """Nº de processos (ESCALACAO_PROCESSOS). 0 ou 1 = sem pool, tudo em série."""
    valor = os.getenv("ESCALACAO_PROCESSOS", "").strip()
    if not valor:
        return PROCESSOS_PADRAO
    try:
        return max(0, int(valor))
    except ValueError:
        logger.warning("ESCALACAO_PROCESSOS inválido (%r): usando %d", valor, PROCESSOS_PADRAO)
        return PROCESSOS_PADRAO


def _prazo_do_lote() -> float:
    """Prazo, em segundos, para o lote inteiro terminar (ESCALACAO_PRAZO_S)."""
    valor = os.getenv("ESCALACAO_PRAZO_S", "").strip()
    if not valor:
        return PRAZO_PADRAO_S
    try:
        prazo = float(valor)
    except ValueError:
        prazo = 0
    if prazo <= 0:
        logger.warning("ESCALACAO_PRAZO_S inválido (%r): usando %g", valor, PRAZO_PADRAO_S)
        return PRAZO_PADRAO_S
    return prazo


def _contexto_mp():
    """
    Processos novos por "spawn" (igual em Windows, Linux e macOS). Com "fork",
    o filho seria cópia do processo web, que tem threads (Uvicorn, a
    threadpool das rotas `def`, o cliente HTTP): um lock preso no momento da
    cópia trava o filho. O custo do spawn (iniciar o Python e importar
    `escalacao`) é pago uma vez por processo, porque o pool é reaproveitado.
    """
    import multiprocessing

    return multiprocessing.get_context("spawn")


def _descartar_piscina(piscina: Any) -> None:
    """
    Fecha `piscina` sem esperar: cancela o que está na fila e encerra os
    filhos. Só tira o pool global se ainda for o mesmo (outra requisição pode
    já ter criado um novo).
    """
    global _PISCINA, _PISCINA_PROCESSOS
    if piscina is None:
        return
    with _PISCINA_LOCK:
        if _PISCINA is piscina:
            _PISCINA, _PISCINA_PROCESSOS = None, 0
    # Guarda os filhos antes do shutdown, que pode limpar a lista.
    filhos = list((getattr(piscina, "_processes", None) or {}).values())
    try:
        piscina.shutdown(wait=False, cancel_futures=True)
    except Exception:  # noqa: BLE001 — o pool já pode estar quebrado
        pass
    # Um trabalho em andamento não é cancelável: sem isto, o filho seguiria
    # gastando CPU numa geração que ninguém vai usar.
    for filho in filhos:
        try:
            if filho.is_alive():
                filho.terminate()
        except Exception:  # noqa: BLE001
            pass


def _piscina(processos: int):
    """O pool global, criado na 1ª vez (ou recriado se o nº de processos mudou)."""
    global _PISCINA, _PISCINA_PROCESSOS
    antigo = None
    with _PISCINA_LOCK:
        if _PISCINA is not None and _PISCINA_PROCESSOS != processos:
            antigo = _PISCINA
            _PISCINA, _PISCINA_PROCESSOS = None, 0
        if _PISCINA is None:
            from concurrent.futures import ProcessPoolExecutor

            _PISCINA = ProcessPoolExecutor(max_workers=processos, mp_context=_contexto_mp())
            _PISCINA_PROCESSOS = processos
        piscina = _PISCINA
    if antigo is not None:
        _descartar_piscina(antigo)
    return piscina


def _rodar_em_paralelo(trabalhos: list[tuple]) -> list[Optional[dict]]:
    """
    Roda as gerações ao mesmo tempo, em processos separados (cada uma usa um
    núcleo do computador). Sem pool (ESCALACAO_PROCESSOS 0 ou 1, um trabalho
    só, ou falha ao usar processos), roda uma por vez.

    Se o lote passar do prazo (ESCALACAO_PRAZO_S), descarta o pool e levanta
    EscalacaoDemorada, sem refazer em série (dobraria a espera).
    """
    from concurrent.futures import wait

    processos = _processos_do_pool()
    if len(trabalhos) > 1 and processos > 1:
        prazo = _prazo_do_lote()
        piscina = None
        try:
            piscina = _piscina(processos)
            futuros = [piscina.submit(_gerar_ou_none, t) for t in trabalhos]
            _, pendentes = wait(futuros, timeout=prazo)
        except Exception:  # noqa: BLE001 — não deu para usar processos: modo simples
            logger.warning("Pool da escalação falhou; rodando em série", exc_info=True)
            _descartar_piscina(piscina)
        else:
            if pendentes:
                logger.warning(
                    "Escalação passou do prazo de %g s (%d de %d trabalhos sem terminar)",
                    prazo, len(pendentes), len(futuros),
                )
                _descartar_piscina(piscina)
                raise EscalacaoDemorada(MSG_DEMORADA)
            try:
                return [f.result() for f in futuros]
            except Exception:  # noqa: BLE001 — filho morreu ou erro inesperado: modo simples
                logger.warning("Pool da escalação falhou; rodando em série", exc_info=True)
                _descartar_piscina(piscina)
    return [_gerar_ou_none(t) for t in trabalhos]


MAX_GRUPOS_AVALIADOS = 14
LIMITE_DIFERENCA = 5  # nenhuma opção "igual" pode passar disso (minutos entre quem mais e quem menos joga)


def avaliar_grupos_de_fixos(
    jogadores: list[dict], goleiro_id: str, quantos: int, **opcoes: Any
) -> list[dict[str, Any]]:
    """
    Para a pessoa decidir QUEM joga o jogo todo: devolve grupos de `quantos`
    jogadores que funcionam, cada um com a diferença de tempo que sobra no time.
    Escolhe grupos que cobrem o maior número de jogadores diferentes (no máximo
    MAX_GRUPOS_AVALIADOS) e gera todos ao mesmo tempo. Ordenados do melhor ao pior.
    """
    regras = opcoes.get("regras")
    restricoes = opcoes.get("restricoes")
    contexto = {
        "duracao": opcoes.get("duracao", DURACAO_PADRAO),
        "regras": regras,
        "restricoes": restricoes,
        "formacao": opcoes.get("formacao", "4-4-2"),
        "mudancas_formacao": opcoes.get("mudancas_formacao") or [],
    }
    combos = combinacoes_de_fixos(jogadores, goleiro_id, quantos, **contexto)
    # Escolhe grupos variados: primeiro os que trazem jogadores ainda não vistos; depois,
    # os que usam jogadores menos repetidos. Assim cada jogador aparece em algum grupo.
    uso: dict[str, int] = {}
    escolhidos: list[list[str]] = []
    restantes = list(combos)
    while restantes and len(escolhidos) < MAX_GRUPOS_AVALIADOS:
        melhor = min(restantes, key=lambda c: (sum(uso.get(i, 0) ** 2 for i in c), restantes.index(c)))
        restantes.remove(melhor)
        escolhidos.append(melhor)
        for i in melhor:
            uso[i] = uso.get(i, 0) + 1
    trabalhos = []
    for combo in escolhidos:
        regras_k = {a: dict(v) for a, v in (regras or {}).items()}
        for jid in combo:
            regras_k.setdefault(jid, {})["grupo_fixo"] = True
        trabalhos.append((jogadores, goleiro_id, {**opcoes, "regras": regras_k, "quantos_fixos": 0}))
    resultados = _rodar_em_paralelo(trabalhos) if trabalhos else []
    avaliados = []
    for combo, res in zip(escolhidos, resultados):
        if res is None:
            continue
        com_fixos = {a: dict(v) for a, v in (regras or {}).items()}
        for jid in combo:
            com_fixos.setdefault(jid, {})["grupo_fixo"] = True
        dif = _diferenca_minutos(res, com_fixos, restricoes)
        avaliados.append(
            {
                "fixos": list(combo),
                "diferenca_minutos": dif,
                "momentos": len(res["janelas"]) - 1,
                "trocas": len(res["trocas"]),
                "aceitavel": dif <= LIMITE_DIFERENCA,
            }
        )
    avaliados.sort(key=lambda g: (g["diferenca_minutos"], g["momentos"]))
    return avaliados




def opcoes_de_trocas(
    jogadores: list[dict], goleiro_id: str, **opcoes: Any
) -> list[dict[str, Any]]:
    """
    Dá VÁRIAS opções para o administrador decidir, cada uma com o resultado completo:
      - "igual": todo mundo joga quase o mesmo tempo (formação escolhida);
      - "fixos": 1 ou 2 jogadores jogam o jogo todo (menos trocas);
      - "formacao": muda de formação durante o jogo (iguala o tempo quando a formação
        escolhida não dá conta).
    Nenhuma opção passa de LIMITE_DIFERENCA minutos de diferença. Se nem a opção
    "igual" chega lá, ela vem marcada com `aceitavel=False` (melhor tentativa) e
    as outras opções vêm junto sempre que existirem.
    `opcoes` = argumentos de `gerar_automatico`.
    """
    regras = opcoes.get("regras")
    restricoes = opcoes.get("restricoes")
    duracao = opcoes.get("duracao", DURACAO_PADRAO)
    formacao = opcoes.get("formacao", "4-4-2")
    mudancas_usuario = opcoes.get("mudancas_formacao") or []
    contexto = {
        "duracao": duracao,
        "regras": regras,
        "restricoes": restricoes,
        "formacao": formacao,
        "mudancas_formacao": mudancas_usuario,
    }

    def montar(tipo: str, k: int, res: dict, combos: list[list[str]]) -> dict[str, Any]:
        fixos = list((res.get("plano") or {}).get("fixos", []))
        com_fixos = {a: dict(v) for a, v in (regras or {}).items()}
        for jid in fixos:
            com_fixos.setdefault(jid, {})["grupo_fixo"] = True
        dif = _diferenca_minutos(res, com_fixos, restricoes)
        return {
            "tipo": tipo,
            "quantos_fixos": k,
            "momentos": len(res["janelas"]) - 1,
            "trocas": len(res["trocas"]),
            "diferenca_minutos": dif,
            "aceitavel": dif <= LIMITE_DIFERENCA,
            "fixos": fixos,
            "combinacoes": combos,
            "mudancas_formacao": list(res.get("mudancas_formacao") or []),
            "resultado": res,
        }

    def com_fixos_na_regra(combo: list[str]) -> dict:
        regras_k = {a: dict(v) for a, v in (regras or {}).items()}
        for jid in combo:
            regras_k.setdefault(jid, {})["grupo_fixo"] = True
        return {**opcoes, "regras": regras_k, "quantos_fixos": 0}

    # Quais combinações de fixos funcionam (conta rápida) e qual o escalador prefere.
    combos_por_k: dict[int, list[list[str]]] = {}
    for k in (1, 2, 3):
        combos = combinacoes_de_fixos(jogadores, goleiro_id, k, **contexto)
        if not combos:
            continue
        preferidos = _escolher_fixos(
            jogadores, goleiro_id, k, aplicar_restricoes(regras, restricoes),
            opcoes.get("qualidade"), opcoes.get("perfis"),
        )
        combos.sort(key=lambda c: sorted(c) != sorted(preferidos))
        combos_por_k[k] = combos

    # Formações alternativas (só se a pessoa não escolheu mudanças de formação): a conta
    # rápida por capacidade das vagas diz quais têm chance de igualar o tempo.
    avisos_base = avisos_de_igualdade(
        jogadores, goleiro_id, duracao, regras, restricoes, formacao, mudancas_usuario
    )
    candidatas: list[tuple[str, int]] = []
    if not mudancas_usuario and duracao >= 20:
        minuto = round(duracao * 0.5)
        pontuadas = []
        for outra in FORMACOES:
            if outra == formacao:
                continue
            n = len(
                avisos_de_igualdade(
                    jogadores, goleiro_id, duracao, regras, restricoes, formacao,
                    [{"minuto": minuto, "formacao": outra}],
                )
            )
            if n < len(avisos_base) or (n == 0 and avisos_base):
                # prefere formações parecidas (mesmo número de zagueiros)
                parecida = FORMACOES[outra]["ZAG"] != FORMACOES[formacao]["ZAG"]
                pontuadas.append((n, parecida, outra))
        pontuadas.sort()
        candidatas = [(f, minuto) for _, _, f in pontuadas[:3]]

    # Gera tudo ao mesmo tempo: "igual" + melhor combinação de cada tamanho + formações.
    trabalhos = [(jogadores, goleiro_id, {**opcoes, "quantos_fixos": 0})]
    ks = list(combos_por_k)
    for k in ks:
        trabalhos.append((jogadores, goleiro_id, com_fixos_na_regra(combos_por_k[k][0])))
    for f, minuto in candidatas:
        trabalhos.append(
            (jogadores, goleiro_id,
             {**opcoes, "quantos_fixos": 0, "mudancas_formacao": [{"minuto": minuto, "formacao": f}]})
        )
    resultados = _rodar_em_paralelo(trabalhos)
    if resultados[0] is None:
        raise EscalacaoInviavel("Não foi possível montar a escalação.")

    base = montar("igual", 0, resultados[0], [])
    extras: list[dict[str, Any]] = []

    for k, res in zip(ks, resultados[1 : 1 + len(ks)]):
        if k == 2 and extras and extras[-1]["momentos"] <= 3:
            continue  # com 1 fixo já está simples: não precisa de mais
        combos = combos_por_k[k]
        tentativas = [(combos[0], res)] + [(c, None) for c in combos[1:2]]
        for combo, pronto in tentativas:
            if pronto is None:
                pronto = _gerar_ou_none((jogadores, goleiro_id, com_fixos_na_regra(combo)))
            if pronto is None:
                continue
            pronto.setdefault("plano", {})["fixos"] = list(combo)
            opc = montar("fixos", k, pronto, combos)
            melhora = opc["momentos"] < base["momentos"] or opc["diferenca_minutos"] < base["diferenca_minutos"]
            if opc["aceitavel"] and melhora:
                extras.append(opc)
                break

    por_formacao = []
    for res in resultados[1 + len(ks) :]:
        if res is None:
            continue
        opc = montar("formacao", 0, res, [])
        melhora = (
            opc["diferenca_minutos"] < base["diferenca_minutos"]
            or opc["momentos"] <= base["momentos"] - 2
        )
        if opc["aceitavel"] and melhora and opc["mudancas_formacao"]:
            por_formacao.append(opc)
    por_formacao.sort(key=lambda o: (o["diferenca_minutos"], o["momentos"]))
    extras.extend(por_formacao[:2])

    if base["aceitavel"]:
        return [base, *extras]
    # A opção "igual" estourou o limite: vai por último, avisando que é só a melhor tentativa.
    return [*extras, base] if extras else [base]
