from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

Posicao = Literal[
    "goleiro",
    "lateral_direito",
    "lateral_esquerdo",
    "zagueiro",
    "volante",
    "meia",
    "meia_esquerda",
    "meia_direita",
    "meia_atacante",
    "atacante",
    "ponta_esquerda",
    "ponta_direita",
    "centro_avante",
]
Local = Literal["trieste", "iguacu", "outro"]
Mando = Literal["mandante", "visitante"]
StatusPartida = Literal["agendada", "realizada", "cancelada"]
StatusPresenca = Literal["confirmado", "espera", "ausente"]
StatusPagamento = Literal["pendente", "pago"]

TELEFONE_REGEX = r"^\(\d{2}\) \d{5}-\d{4}$"
# Validação simples e sem dependência extra (`EmailStr` exigiria o pacote
# email-validator, que teria de entrar também no deploy).
EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

# Vagas de linha por partida: o time joga com no mínimo 10 e no máximo 20.
MIN_VAGAS_LINHA = 10
MAX_VAGAS_LINHA = 20


# ---------------------------------------------------------------------------
# Jogadores
# ---------------------------------------------------------------------------
class JogadorBase(BaseModel):
    nome: str
    apelido: Optional[str] = None
    email: Optional[str] = Field(default=None, pattern=EMAIL_REGEX)
    posicoes: list[Posicao] = Field(min_length=1)
    numero_camisa: Optional[int] = None
    data_nascimento: Optional[date] = None
    ativo: bool = True


class JogadorCreate(JogadorBase):
    telefone: str = Field(pattern=TELEFONE_REGEX)


class JogadorUpdate(BaseModel):
    nome: Optional[str] = None
    apelido: Optional[str] = None
    email: Optional[str] = Field(default=None, pattern=EMAIL_REGEX)
    telefone: Optional[str] = Field(default=None, pattern=TELEFONE_REGEX)
    posicoes: Optional[list[Posicao]] = None
    numero_camisa: Optional[int] = None
    data_nascimento: Optional[date] = None
    ativo: Optional[bool] = None


class Jogador(JogadorBase):
    id: UUID
    # Opcional aqui (diferente de JogadorCreate) para não quebrar a leitura
    # de jogadores cadastrados antes deste campo existir, que ficam com
    # telefone nulo no banco até serem editados.
    telefone: Optional[str] = None
    # Conta de login amarrada a este jogador (null enquanto ninguém reivindicou).
    perfil_id: Optional[UUID] = None


def numero_camisa_disponivel(
    jogadores: list[dict], numero_camisa: Optional[int], jogador_id: Optional[str] = None
) -> bool:
    """
    Verifica se `numero_camisa` está livre entre os jogadores ativos.

    Sem número (`None`) está sempre disponível — nem todo jogador precisa ter
    um. Jogador inativo nunca disputa o número com ninguém: ele perde o
    próprio número ao ser desativado (ver `atualizar_jogador` no router), então
    só jogadores ativos entram na checagem. `jogador_id` exclui o próprio
    jogador da comparação, pra não bloquear a edição de quem já tem o número.
    """
    if numero_camisa is None:
        return True
    return not any(
        j.get("numero_camisa") == numero_camisa
        and j.get("ativo", True)
        and j.get("id") != jogador_id
        for j in jogadores
    )


def _recusar_nulo_em_obrigatorio(modelo: BaseModel, obrigatorios: tuple[str, ...]):
    """
    Nos modelos de PATCH, "campo não enviado" não muda nada e "campo enviado
    como null" limpa o valor. Mas os campos que não podem ser nulos no banco
    (nem no modelo de leitura, ver 4.1 do CLAUDE.md) não podem ser limpos:
    null explícito neles vira 422.
    """
    nulos = [c for c in obrigatorios if c in modelo.model_fields_set and getattr(modelo, c) is None]
    if nulos:
        raise ValueError(f"Campo obrigatório não pode ser nulo: {', '.join(nulos)}")
    return modelo


# ---------------------------------------------------------------------------
# Partidas
# ---------------------------------------------------------------------------
class PartidaBase(BaseModel):
    data: date
    adversario: str
    local: Local
    local_detalhe: Optional[str] = None
    mando: Mando = "mandante"
    status: StatusPartida = "agendada"
    placar_suprema: int = 0
    placar_adversario: int = 0
    campeonato_ou_amistoso: Optional[str] = None
    observacoes: Optional[str] = None
    # Quantas vagas de linha a partida tem. Goleiros ficam fora dessa conta.
    # Null = sem limite (partidas antigas continuam assim).
    vagas_linha: Optional[int] = Field(default=None, ge=MIN_VAGAS_LINHA, le=MAX_VAGAS_LINHA)
    # Custo do jogo, valores cheios como são cobrados no local.
    # Quadra e arbitragem são rachadas com o time adversário; o goleiro é só
    # nosso. Ver `custo_do_time()` para o rateio.
    valor_quadra: Optional[Decimal] = Field(default=None, ge=0)
    valor_arbitragem: Optional[Decimal] = Field(default=None, ge=0)
    valor_goleiro: Optional[Decimal] = Field(default=None, ge=0)


class PartidaCreate(PartidaBase):
    # Obrigatório só na criação (partidas antigas não têm) — mesmo padrão do
    # telefone em JogadorCreate. É o que permite buscar o clima pro horário
    # exato do jogo.
    horario: time


class PartidaUpdate(BaseModel):
    data: Optional[date] = None
    adversario: Optional[str] = None
    local: Optional[Local] = None
    local_detalhe: Optional[str] = None
    mando: Optional[Mando] = None
    status: Optional[StatusPartida] = None
    placar_suprema: Optional[int] = None
    placar_adversario: Optional[int] = None
    campeonato_ou_amistoso: Optional[str] = None
    observacoes: Optional[str] = None
    vagas_linha: Optional[int] = Field(default=None, ge=MIN_VAGAS_LINHA, le=MAX_VAGAS_LINHA)
    valor_quadra: Optional[Decimal] = Field(default=None, ge=0)
    valor_arbitragem: Optional[Decimal] = Field(default=None, ge=0)
    valor_goleiro: Optional[Decimal] = Field(default=None, ge=0)
    horario: Optional[time] = None

    @model_validator(mode="after")
    def _obrigatorios_nao_nulos(self):
        return _recusar_nulo_em_obrigatorio(
            self,
            ("data", "adversario", "local", "mando", "status", "placar_suprema", "placar_adversario"),
        )


class Clima(BaseModel):
    """
    Clima de Curitiba no horário do jogo — ver backend/clima.py.

    `fonte` diz se é previsão (jogo no futuro, `chance_chuva` em %) ou o
    clima que realmente ocorreu (jogo no passado, `chuva_mm` medidos) —
    só um dos dois vem preenchido, dependendo da fonte.
    """

    temperatura: float
    condicao: str
    chance_chuva: Optional[int] = None
    chuva_mm: Optional[float] = None
    vento: Optional[float] = None
    atualizado_em: datetime
    fonte: Literal["previsao", "historico"] = "previsao"


class Partida(PartidaBase):
    id: UUID
    horario: Optional[time] = None
    # Best-effort: null enquanto não buscou, partida fora da janela de
    # previsão (~16 dias) ou a chamada externa falhou.
    clima: Optional[Clima] = None


def custo_do_time(partida: "PartidaBase | dict") -> Decimal:
    """
    Quanto o Suprema Corte paga pela partida.

    Quadra e arbitragem são rachadas com o time adversário; o goleiro é
    despesa só nossa. O valor por jogador é esse total dividido pelas vagas
    de linha (o goleiro não paga).
    """
    dados = partida if isinstance(partida, dict) else partida.model_dump()
    valor = lambda campo: Decimal(str(dados.get(campo) or 0))  # noqa: E731
    return valor("valor_quadra") / 2 + valor("valor_arbitragem") / 2 + valor("valor_goleiro")


# ---------------------------------------------------------------------------
# Estatísticas por partida
# ---------------------------------------------------------------------------
class EstatisticaBase(BaseModel):
    jogador_id: UUID
    partida_id: UUID
    # Posição em que o jogador atuou nesta partida. Opcional: lançamentos
    # antigos não têm o dado, e o front assume a posição principal dele.
    posicao: Optional[Posicao] = None
    gols: int = 0
    assistencias: int = 0
    cartoes_amarelos: int = 0
    cartoes_vermelhos: int = 0
    minutos_jogados: int = 0
    titular: bool = False
    defesas: Optional[int] = None
    gols_sofridos: Optional[int] = None


class EstatisticaCreate(EstatisticaBase):
    pass


class EstatisticaUpdate(BaseModel):
    posicao: Optional[Posicao] = None
    gols: Optional[int] = None
    assistencias: Optional[int] = None
    cartoes_amarelos: Optional[int] = None
    cartoes_vermelhos: Optional[int] = None
    minutos_jogados: Optional[int] = None
    titular: Optional[bool] = None
    defesas: Optional[int] = None
    gols_sofridos: Optional[int] = None

    @model_validator(mode="after")
    def _obrigatorios_nao_nulos(self):
        return _recusar_nulo_em_obrigatorio(
            self,
            ("gols", "assistencias", "cartoes_amarelos", "cartoes_vermelhos", "minutos_jogados", "titular"),
        )


class Estatistica(EstatisticaBase):
    id: UUID


# ---------------------------------------------------------------------------
# Presença e pagamento
# ---------------------------------------------------------------------------
class PresencaCreate(BaseModel):
    """
    O que o jogador envia ao confirmar (ou desmarcar) presença.

    Não recebe `jogador_id`: quem está confirmando é sempre a conta logada, e
    o backend resolve o jogador a partir dela. Isso evita alguém confirmar
    presença no lugar de outro.
    """

    status: StatusPresenca
    posicao: Optional[Posicao] = None
    termos_aceitos: bool = False


class PresencaConfirmarEditor(BaseModel):
    """
    Usado pelo editor pra confirmar presença em nome de um jogador que avisou
    por fora (ligação, WhatsApp) e não usa o app, ou não tem conta ainda.

    Sempre confirma (respeitando a fila de espera se lotar); termos_aceitos
    fica implícito — o editor está assumindo a responsabilidade por essa
    entrada, não faz sentido pedir pro jogador clicar num checkbox que ele
    nem vai ver.
    """

    posicao: Posicao


def status_com_vagas(
    status: str, posicao: Optional[str], vagas: Optional[int], confirmados_de_linha: int
) -> str:
    """
    Status final de uma presença, respeitando `partidas.vagas_linha`.

    Quem confirma com as vagas de linha lotadas vai para a lista de espera.
    Goleiro não ocupa vaga, e vagas nula ou 0 quer dizer sem limite.
    `confirmados_de_linha` não deve contar o próprio jogador.
    A mesma regra está na função `gravar_presenca` do banco (migração 017).
    """
    if status == "confirmado" and posicao != "goleiro" and vagas and confirmados_de_linha >= vagas:
        return "espera"
    return status


class PresencaUpdatePagamento(BaseModel):
    status_pagamento: StatusPagamento


class PresencaUpdateStatus(BaseModel):
    """
    Usado pelo editor pra promover alguém da espera, ou cancelar a presença
    de alguém (status "ausente") em nome do jogador.
    """

    status: StatusPresenca


class PresencaUpdatePosicao(BaseModel):
    """Usado pelo editor pra corrigir a posição que o jogador escolheu."""

    posicao: Posicao


class Presenca(BaseModel):
    id: UUID
    partida_id: UUID
    jogador_id: UUID
    status: StatusPresenca
    posicao: Optional[Posicao] = None
    termos_aceitos: bool = False
    status_pagamento: StatusPagamento = "pendente"


# ---------------------------------------------------------------------------
# Punições — admin-only, ver routers/punicoes.py
# ---------------------------------------------------------------------------
TipoPunicao = Literal["dias", "jogos"]


class PunicaoCreate(BaseModel):
    motivo: str = Field(min_length=1, max_length=300)
    tipo: TipoPunicao
    # Exatamente um dos dois é obrigatório, dependendo de `tipo` — checado no
    # router (mesmo padrão de custo_do_time/posição por partida: regra de
    # negócio fica na rota, não em validador cruzado do Pydantic).
    termina_em: Optional[date] = None
    jogos_totais: Optional[int] = Field(default=None, ge=1)


class PunicaoUpdate(BaseModel):
    motivo: Optional[str] = Field(default=None, min_length=1, max_length=300)
    termina_em: Optional[date] = None
    jogos_totais: Optional[int] = Field(default=None, ge=1)
    jogos_cumpridos: Optional[int] = Field(default=None, ge=0)


class Punicao(BaseModel):
    id: UUID
    jogador_id: UUID
    motivo: str
    tipo: TipoPunicao
    termina_em: Optional[date] = None
    jogos_totais: Optional[int] = None
    jogos_cumpridos: int = 0
    criado_por: Optional[UUID] = None
    criado_em: datetime


def punicao_ativa(punicao: dict) -> bool:
    """
    Diz se uma punição ainda está valendo.

    Tipo `dias`: vale até `termina_em` (inclusive — o dia final ainda conta).
    Tipo `jogos`: vale enquanto `jogos_cumpridos` não alcançar `jogos_totais`.
    O desconto de jogos é feito em `partidas.py` toda vez que uma partida
    passa a "realizada" (ver `avancar_punicoes_por_jogos` em
    routers/punicoes.py); aqui só se lê o estado já gravado.
    """
    if punicao.get("tipo") == "dias":
        termina_em = punicao.get("termina_em")
        if not termina_em:
            return False
        if isinstance(termina_em, str):
            termina_em = date.fromisoformat(termina_em)
        return termina_em >= date.today()

    jogos_totais = punicao.get("jogos_totais") or 0
    jogos_cumpridos = punicao.get("jogos_cumpridos") or 0
    return jogos_cumpridos < jogos_totais


# ---------------------------------------------------------------------------
# Lesões — autoatendimento, visível pra todo mundo (ver routers/lesoes.py)
# ---------------------------------------------------------------------------
TipoLesao = Literal["proximo_jogo", "data"]


class LesaoCreate(BaseModel):
    motivo: str = Field(min_length=1, max_length=300)
    tipo: TipoLesao
    # Só usado (e obrigatório) quando tipo = "data" — checado no router. Pro
    # tipo "proximo_jogo" o backend resolve sozinho qual é a próxima partida
    # agendada; o cliente não escolhe.
    termina_em: Optional[date] = None


class LesaoUpdate(BaseModel):
    motivo: Optional[str] = Field(default=None, min_length=1, max_length=300)
    termina_em: Optional[date] = None


class Lesao(BaseModel):
    id: UUID
    jogador_id: UUID
    motivo: str
    tipo: TipoLesao
    termina_em: Optional[date] = None
    # Travada no momento do registro (tipo "proximo_jogo"); null pro tipo "data".
    partida_id: Optional[UUID] = None
    criado_em: datetime


def lesao_ativa(lesao: dict, status_partida_travada: Optional[str] = None) -> bool:
    """
    Diz se uma lesão ainda está valendo.

    Tipo `data`: vale até `termina_em` (inclusive).
    Tipo `proximo_jogo`: vale enquanto a partida travada no registro ainda
    não tiver acontecido nem sido cancelada — por isso quem chama precisa
    passar o status atual dela (`status_partida_travada`); esta função não
    consulta o banco sozinha, pra continuar pura e fácil de testar.
    """
    if lesao.get("tipo") == "data":
        termina_em = lesao.get("termina_em")
        if not termina_em:
            return False
        if isinstance(termina_em, str):
            termina_em = date.fromisoformat(termina_em)
        return termina_em >= date.today()

    return status_partida_travada == "agendada"


# ---------------------------------------------------------------------------
# Bloqueio para jogar uma partida (punição ou lesão)
# ---------------------------------------------------------------------------
# Regra única, usada pela confirmação de presença (routers/presenca.py) e pela
# lista de convocados da escalação (routers/escalacao.py). Funções puras:
# quem chama busca os dados (presença por jogador, escalação o elenco todo de
# uma vez) e passa as listas já carregadas.
def punicao_que_bloqueia(jogador_id: str, punicoes: list[dict]) -> Optional[dict]:
    """
    Primeira punição ativa do jogador, ou None.

    Punição vale para qualquer partida enquanto estiver ativa (ver
    `punicao_ativa`), sem olhar a data do jogo.
    """
    return next(
        (p for p in punicoes if str(p["jogador_id"]) == str(jogador_id) and punicao_ativa(p)),
        None,
    )


def lesao_que_bloqueia(jogador_id: str, partida: dict, lesoes: list[dict]) -> Optional[dict]:
    """
    Primeira lesão do jogador que o impede de jogar ESTA partida, ou None.

    Tipo "proximo_jogo" só bloqueia a partida exata travada no registro,
    enquanto ela ainda estiver "agendada"; não trava jogos futuros além dele.
    Tipo "data" bloqueia qualquer partida cuja data caia dentro do prazo da
    lesão, já que "machucado até dia X" vale para qualquer jogo nesse meio tempo.
    """
    for lesao in lesoes:
        if str(lesao["jogador_id"]) != str(jogador_id):
            continue
        if lesao["tipo"] == "proximo_jogo":
            if str(lesao.get("partida_id")) == str(partida["id"]) and lesao_ativa(
                lesao, partida.get("status")
            ):
                return lesao
        elif lesao_ativa(lesao) and str(lesao["termina_em"]) >= str(partida.get("data") or ""):
            return lesao
    return None
