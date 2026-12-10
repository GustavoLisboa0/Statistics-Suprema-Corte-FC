"""
Escalador automático (4-4-2) — rotas.

Toda a lógica de montar o time está em `escalacao.py` (funções puras). Aqui
só buscamos os dados (presença, jogadores, punições, lesões), chamamos o
escalador e guardamos/devolvemos o resultado.

Quem gera e salva é só o editor (admin); qualquer usuário logado pode ver a
escalação já salva.
"""

from concurrent.futures import ThreadPoolExecutor
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import exige_editor, usuario_atual
from database import escapar_like, supabase
from escalacao import (
    DURACAO_PADRAO,
    SUBSTITUICOES_PADRAO,
    TROCAS_POR_VEZ_PADRAO,
    EscalacaoDemorada,
    EscalacaoInviavel,
    FORMACOES,
    avisos_de_igualdade,
    _diferenca_minutos,
    avaliar_grupos_de_fixos,
    opcoes_de_trocas,
    gerar_automatico,
    gerar_escalacao,
    sugerir_fixos,
    trocar_posicoes,
)
from medicao import cronometrado
from models import lesao_que_bloqueia, punicao_que_bloqueia
import tatica as tt
from routers.atributos import achar_adversario, carregar_atributos, resolver_tatica

# Fase "solver" do log/Server-Timing (medicao.py): cada chamada destas soma no
# solver da requisição. Só mede; a rota `gerar` (única que as chama) não muda.
avaliar_grupos_de_fixos = cronometrado("solver")(avaliar_grupos_de_fixos)
opcoes_de_trocas = cronometrado("solver")(opcoes_de_trocas)
gerar_automatico = cronometrado("solver")(gerar_automatico)
gerar_escalacao = cronometrado("solver")(gerar_escalacao)
sugerir_fixos = cronometrado("solver")(sugerir_fixos)

router = APIRouter(prefix="/partidas", tags=["Escalação"])

TABLE = "escalacoes"

FuncaoLinha = Literal["ZAG", "LAT", "VOL", "MEI", "ATA"]


class RegraJogador(BaseModel):
    """Regras opcionais de um jogador na escalação."""

    minutos_max: Optional[int] = Field(default=None, ge=1, le=120)  # "só X minutos"
    so_segundo_tempo: bool = False  # "entra só no 2º tempo"
    comeca: Optional[Literal["titular", "reserva"]] = None
    nao_sai: bool = False  # "não sai" depois que entra
    grupo_fixo: bool = False  # grupo que não roda: começa e fica o jogo todo
    funcao: Optional[FuncaoLinha] = None
    # Preferência (não obrigação) de quando ele é substituído; não muda o tempo de ninguém.
    # "nenhuma" cancela, nesta partida, a preferência guardada no cadastro do jogador.
    troca_pref: Optional[
        Literal[
            "comeca_fora", "primeira", "antes_intervalo", "intervalo", "depois_intervalo",
            "ultima", "nenhuma",
        ]
    ] = None


class Restricao(BaseModel):
    """Ajuste feito na prévia: 'X começa dentro/fora', 'Y joga na função Z'."""

    jogador_id: UUID
    tipo: Literal["comeca_dentro", "comeca_fora", "funcao"]
    funcao: Optional[FuncaoLinha] = None


class MudancaFormacao(BaseModel):
    """Troca de formação durante o jogo (ex.: aos 60 min vai para o 4-5-1)."""

    minuto: int = Field(ge=1, le=119)
    formacao: str


class RegraComposicao(BaseModel):
    """
    Regra de composição do administrador. Ex.: nos volantes, um rápido e um
    lento -> {funcao: "VOL", tipo: "atributo", chave: "pace", modo: "misto"}.
    """

    funcao: FuncaoLinha
    tipo: Literal["atributo", "carac"] = "atributo"
    chave: str
    modo: str


class GerarPayload(BaseModel):
    goleiro_id: UUID
    # Ajustes manuais sobre a lista padrão (confirmados sem punição/lesão).
    incluir: list[UUID] = []
    remover: list[UUID] = []
    duracao: int = Field(default=DURACAO_PADRAO, ge=10, le=120)
    # Automático (padrão): o computador escolhe quando trocar e quantos trocam
    # por vez, para todo mundo jogar o mesmo tempo. Desligado: vale o que veio abaixo.
    automatico: bool = True
    n_substituicoes: int = Field(default=SUBSTITUICOES_PADRAO, ge=0, le=20)
    trocas_por_vez: int = Field(default=TROCAS_POR_VEZ_PADRAO, ge=1, le=10)
    # Quanto o computador pode mexer nas trocas (modo automático).
    intervalo_minimo: int = Field(default=3, ge=3, le=45)  # minutos entre uma troca e outra
    tolerancia_minutos: int = Field(default=1, ge=0, le=30)  # diferença de tempo aceita
    max_momentos: Optional[int] = Field(default=None, ge=0, le=20)
    max_trocas_por_vez: Optional[int] = Field(default=None, ge=1, le=10)
    # Compara "todo mundo igual" com "1 ou 2 jogadores o jogo todo" (resposta traz `opcoes`).
    comparar_opcoes: bool = False
    quantos_fixos: int = Field(default=0, ge=0, le=5)  # jogadores que ficam o jogo todo
    # >0: em vez de gerar, devolve os grupos desse tamanho que podem jogar o jogo todo, com a diferença de tempo de cada um.
    avaliar_fixos: int = Field(default=0, ge=0, le=3)
    # Formação (4-4-2 por padrão) e mudanças durante o jogo.
    formacao: str = "4-4-2"
    mudancas_formacao: list[MudancaFormacao] = []
    # Regras de composição (ex.: 2 volantes, 1 rápido e 1 lento) — só admin.
    composicao: list[RegraComposicao] = []
    # V2 (só admin): tática e estratégia mudam quem joga mais e onde.
    tatica: Optional[str] = None
    estrategia: str = "uniforme"
    forca_tatica: int = Field(default=100, ge=10, le=100)  # a tática vale sempre que possível
    regras: dict[UUID, RegraJogador] = {}
    restricoes: list[Restricao] = []
    # Muda a semente para pedir "outra opção" igualmente válida.
    semente: int = 0


class SalvarPayload(BaseModel):
    config: dict
    resultado: dict


class TrocarPosicoesPayload(BaseModel):
    """Ajuste manual: dois jogadores em campo numa janela trocam de lugar entre si."""

    resultado: dict
    janela: int = Field(ge=0)
    jogador_a: str
    jogador_b: str


# ---------------------------------------------------------------------------
# Convocados
# ---------------------------------------------------------------------------
def _partida_ou_404(partida_id: UUID) -> dict:
    resposta = supabase.table("partidas").select("*").eq("id", str(partida_id)).execute()
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Partida não encontrada")
    return resposta.data[0]


def _motivo_bloqueio(jogador_id: str, partida: dict, punicoes: list, lesoes: list) -> str | None:
    """Mesma regra da confirmação de presença (models.py), com dados já carregados."""
    if punicao_que_bloqueia(jogador_id, punicoes):
        return "punição ativa"
    if lesao_que_bloqueia(jogador_id, partida, lesoes):
        return "lesão"
    return None


def _resumo(jogador: dict, presenca: dict | None = None) -> dict:
    posicoes = list(jogador.get("posicoes") or [])
    # A posição que a pessoa escolheu ao confirmar presença vem primeiro.
    escolhida = (presenca or {}).get("posicao")
    if escolhida:
        posicoes = [escolhida] + [p for p in posicoes if p != escolhida]
    return {
        "id": jogador["id"],
        "nome": jogador.get("apelido") or jogador["nome"],
        "nome_completo": jogador["nome"],
        "numero_camisa": jogador.get("numero_camisa"),
        "posicoes": posicoes,
    }


# Cada `.execute()` do Supabase é uma viagem de rede. Estas consultas não
# dependem umas das outras, então rodam juntas: o tempo total é o da mais
# lenta, não a soma (no plano gratuito cada uma custa ~0,1-0,4 s).
_POOL_CONSULTAS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="consulta")


def _buscar_tudo(*consultas):
    """Roda funções sem argumento em paralelo e devolve os resultados na mesma ordem."""
    futuros = [_POOL_CONSULTAS.submit(c) for c in consultas]
    return [f.result() for f in futuros]


def _consultas_da_partida(partida_id: str):
    """As 4 consultas que o passo 'convocados' precisa, na ordem: jogadores, presenças, punições, lesões."""
    return (
        lambda: supabase.table("jogadores").select("*").order("nome").execute().data or [],
        lambda: supabase.table("presenca").select("*").eq("partida_id", partida_id).execute().data
        or [],
        lambda: supabase.table("punicoes").select("*").execute().data or [],
        lambda: supabase.table("lesoes").select("*").execute().data or [],
    )


@cronometrado("dados")  # fase "dados" do log/Server-Timing (medicao.py)
def _carregar_partida_e_convocados(partida_id: UUID) -> tuple[dict, dict]:
    """
    Partida + convocados com as 5 consultas em paralelo (a partida também: o
    id vem da rota, não precisa esperar a partida chegar para filtrar a presença).
    """
    pid = str(partida_id)
    partida_res, jogadores, presencas, punicoes, lesoes = _buscar_tudo(
        lambda: supabase.table("partidas").select("*").eq("id", pid).execute(),
        *_consultas_da_partida(pid),
    )
    if not partida_res.data:
        raise HTTPException(status_code=404, detail="Partida não encontrada")
    partida = partida_res.data[0]
    return partida, _montar_convocados(partida, jogadores, presencas, punicoes, lesoes)


def _carregar_convocados(partida: dict) -> dict:
    jogadores, presencas, punicoes, lesoes = _buscar_tudo(*_consultas_da_partida(str(partida["id"])))
    return _montar_convocados(partida, jogadores, presencas, punicoes, lesoes)


def _montar_convocados(
    partida: dict, jogadores: list, presencas: list, punicoes: list, lesoes: list
) -> dict:
    por_id = {j["id"]: j for j in jogadores}

    convocados, bloqueados = [], []
    ids_confirmados = set()
    for p in presencas:
        j = por_id.get(p["jogador_id"])
        if p["status"] != "confirmado" or not j:
            continue
        ids_confirmados.add(j["id"])
        motivo = _motivo_bloqueio(j["id"], partida, punicoes, lesoes)
        if not j.get("ativo", True):
            motivo = "jogador inativo"
        if motivo:
            bloqueados.append({**_resumo(j, p), "motivo": motivo})
        else:
            convocados.append(_resumo(j, p))

    outros = [
        _resumo(j) for j in jogadores if j.get("ativo", True) and j["id"] not in ids_confirmados
    ]
    return {"convocados": convocados, "bloqueados": bloqueados, "outros_ativos": outros}


@router.get("/{partida_id}/escalacao/convocados")
def listar_convocados(partida_id: UUID, usuario: dict = Depends(exige_editor)):
    """Ponto de partida do passo 'convocados': presença confirmada, já filtrada."""
    return _carregar_partida_e_convocados(partida_id)[1]


# ---------------------------------------------------------------------------
# Gerar (prévia, não salva)
# ---------------------------------------------------------------------------
@router.post("/{partida_id}/escalacao/gerar")
def gerar(partida_id: UUID, payload: GerarPayload, usuario: dict = Depends(exige_editor)):
    partida, dados = _carregar_partida_e_convocados(partida_id)

    todos ={j["id"]: j for j in dados["convocados"] + dados["bloqueados"] + dados["outros_ativos"]}
    ids = [j["id"] for j in dados["convocados"]]
    for jid in map(str, payload.incluir):
        if jid not in todos:
            raise HTTPException(status_code=404, detail="Jogador a incluir não encontrado (ou inativo)")
        if jid not in ids:
            ids.append(jid)
    remover = {str(j) for j in payload.remover}
    ids = [i for i in ids if i not in remover]

    goleiro_id = str(payload.goleiro_id)
    if goleiro_id not in ids:
        raise HTTPException(status_code=422, detail="O goleiro escolhido não está entre os convocados")

    convocados = [todos[i] for i in ids]

    tatica_resolvida = resolver_tatica(payload.tatica) if payload.tatica else None
    if payload.tatica and not tatica_resolvida:
        raise HTTPException(status_code=422, detail="Tática desconhecida")
    if payload.estrategia not in tt.ESTRATEGIAS:
        raise HTTPException(status_code=422, detail="Estratégia desconhecida")
    if payload.formacao not in FORMACOES or any(
        m.formacao not in FORMACOES for m in payload.mudancas_formacao
    ):
        raise HTTPException(status_code=422, detail="Formação desconhecida")
    for r in payload.composicao:
        modos = tt.MODOS_ATRIBUTO if r.tipo == "atributo" else tt.MODOS_CARACTERISTICA
        chaves = tt.ATRIBUTOS if r.tipo == "atributo" else tt.CARACTERISTICAS
        if r.modo not in modos or r.chave not in chaves:
            raise HTTPException(status_code=422, detail="Regra de composição inválida")
    # Sempre carrega: a prioridade por posição (1–5) vale em qualquer escalação.
    atributos = carregar_atributos()
    qualidade = None
    if payload.tatica:
        qualidade = {
            j["id"]: {
                f: tt.qualidade(
                    atributos.get(j["id"]),
                    f,
                    tatica_resolvida["config"],
                    (atributos.get(j["id"]) or {}).get("caracteristicas"),
                )
                / 100
                for f in tt.PESOS_FUNCAO
                if f != "GOL"
            }
            for j in convocados
        }
    perfis = {
        j["id"]: {
            "attr": {k: (atributos.get(j["id"]) or {}).get(k) for k in tt.ATRIBUTOS},
            "carac": (atributos.get(j["id"]) or {}).get("caracteristicas") or [],
            "prioridades": (atributos.get(j["id"]) or {}).get("prioridades") or {},
            "troca_pref": (atributos.get(j["id"]) or {}).get("troca_pref"),
            "peso_pref": (atributos.get(j["id"]) or {}).get("peso_pref"),
        }
        for j in convocados
    }

    comuns = dict(
        duracao=payload.duracao,
        regras={str(k): v.model_dump(exclude_none=True) for k, v in payload.regras.items()},
        restricoes=[r.model_dump(mode="json", exclude_none=True) for r in payload.restricoes],
        semente=payload.semente,
        qualidade=qualidade,
        estrategia=payload.estrategia,
        forca=payload.forca_tatica,
        formacao=payload.formacao,
        mudancas_formacao=[m.model_dump() for m in payload.mudancas_formacao],
        perfis=perfis,
        composicao=[r.model_dump() for r in payload.composicao],
    )
    automaticas = dict(
        intervalo_minimo=payload.intervalo_minimo,
        tolerancia=payload.tolerancia_minutos,
        max_momentos=payload.max_momentos,
        max_trocas=payload.max_trocas_por_vez,
    )
    if payload.avaliar_fixos:
        try:
            grupos = avaliar_grupos_de_fixos(
                convocados, goleiro_id, payload.avaliar_fixos, **comuns, **automaticas
            )
        except EscalacaoInviavel as erro:
            raise HTTPException(status_code=422, detail=str(erro))
        except EscalacaoDemorada as erro:
            raise HTTPException(status_code=503, detail=str(erro))
        return {"grupos": grupos}
    opcoes = None
    try:
        if payload.automatico and payload.comparar_opcoes:
            opcoes = opcoes_de_trocas(convocados, goleiro_id, **comuns, **automaticas)
            resultado = opcoes[0]["resultado"]
        elif payload.automatico:
            resultado = gerar_automatico(
                convocados, goleiro_id, quantos_fixos=payload.quantos_fixos, **comuns, **automaticas
            )
        else:
            resultado = gerar_escalacao(
                convocados,
                goleiro_id,
                n_substituicoes=payload.n_substituicoes,
                trocas_por_vez=payload.trocas_por_vez,
                **comuns,
            )
    except EscalacaoInviavel as erro:
        raise HTTPException(status_code=422, detail=str(erro))
    except EscalacaoDemorada as erro:
        raise HTTPException(status_code=503, detail=str(erro))

    # Dados públicos de cada convocado (nome, camisa, posições) vão junto no
    # resultado: assim a tela e o PDF mostram a escalação salva sem buscar
    # mais nada — e quem só visualiza não depende de outras rotas.
    jogadores_publicos = {
        j["id"]: {
            "nome": j["nome"],
            "nome_completo": j["nome_completo"],
            "numero_camisa": j["numero_camisa"],
            "posicoes": j["posicoes"],
        }
        for j in convocados
    }

    # Informações do plano de jogo que VÃO para o PDF (só nomes e ideias, sem
    # notas de atributos nem a análise interna).
    plano_de_jogo = {
        "tatica": tatica_resolvida["nome"] if tatica_resolvida else None,
        "tatica_descricao": (tatica_resolvida["descricao"] or None) if tatica_resolvida else None,
        "estrategia": None,
        "estrategia_descricao": None,
        "regras": [_texto_regra(r) for r in payload.composicao],
    }
    for alvo in [resultado, *[o["resultado"] for o in (opcoes or [])]]:
        alvo.pop("_desvio_troca", None)  # uso interno do solver
        alvo["jogadores"] = jogadores_publicos
        alvo["plano_de_jogo"] = plano_de_jogo
    resposta = {
        "partida_id": str(partida_id),
        "convocados": convocados,
        "config": payload.model_dump(mode="json"),
        "resultado": resultado,
    }
    if opcoes is not None:
        resposta["opcoes"] = [
            {
                **{k: v for k, v in o.items() if k != "resultado"},
                "fixos_nomes": [jogadores_publicos[f]["nome"] for f in o["fixos"]],
                "resultado": o["resultado"],
            }
            for o in opcoes
        ]
    resposta["diferenca_minutos"] = _diferenca_minutos(
        resultado, comuns["regras"], comuns["restricoes"]
    )
    resposta["avisos"] = avisos_de_igualdade(
        convocados,
        goleiro_id,
        payload.duracao,
        comuns["regras"],
        comuns["restricoes"],
        payload.formacao,
        comuns["mudancas_formacao"],
    )
    if payload.automatico and payload.quantos_fixos == 0 and opcoes is None:
        try:
            dica = sugerir_fixos(convocados, goleiro_id, resultado, **comuns, **automaticas)
        except EscalacaoInviavel:
            dica = None
        resposta["dica_fixos"] = dica
    if payload.tatica:
        # Análise interna: só vai nesta resposta do admin; nunca é salva no
        # resultado nem vai para o PDF.
        resposta["analise"] = tt.analisar(
            resultado,
            {jid: atributos.get(jid) or {} for jid in resultado["jogadores"]},
            tatica_resolvida["config"],
        )
    return resposta


def _texto_regra(r: RegraComposicao) -> str:
    """Frase simples para uma regra de composição (vai no plano de jogo)."""
    funcao = {"ZAG": "Zagueiros", "LAT": "Laterais", "VOL": "Volantes", "MEI": "Meias", "ATA": "Atacantes"}[
        r.funcao
    ]
    if r.tipo == "atributo":
        nome = tt.ATRIBUTO_NOMES[r.chave].lower()
        frase = {
            "pelo_menos_um": f"pelo menos um com bastante {nome}",
            "misto": f"um com mais {nome} e outro com menos",
            "altos": f"todos com muita {nome}",
            "baixos": f"todos com {nome} mais baixa",
        }[r.modo]
        return f"{funcao}: {frase}."
    nome = tt.CARACTERISTICAS[r.chave].lower()
    frase = {
        "pelo_menos_um": f"pelo menos um que seja {nome}",
        "todos": f"todos com a característica \"{nome}\"",
        "nenhum": f"ninguém com a característica \"{nome}\"",
    }[r.modo]
    return f"{funcao}: {frase}."


# ---------------------------------------------------------------------------
# Contra-estratégia (só admin)
# ---------------------------------------------------------------------------
@router.get("/{partida_id}/escalacao/contra-estrategia")
def contra_estrategia(partida_id: UUID, usuario: dict = Depends(exige_editor)):
    """Sugere tática e estratégia segundo o perfil e o histórico do adversário."""
    partida = _partida_ou_404(partida_id)
    nome = partida.get("adversario") or ""
    perfil = achar_adversario(nome)
    # Filtro largo no banco (ilike), comparação exata aqui, igual a antes.
    alvo = nome.strip().lower()
    candidatas = (
        supabase.table("partidas")
        .select("*")
        .ilike("adversario", f"%{escapar_like(alvo)}%")
        .execute()
        .data
        or []
    )
    anteriores = [
        p
        for p in candidatas
        if p["id"] != partida["id"] and (p.get("adversario") or "").strip().lower() == alvo
    ]
    historico = tt.resumir_historico(anteriores)
    if not perfil and not historico["jogos"]:
        return {
            "adversario": nome,
            "perfil": None,
            "historico": historico,
            "sugestao": None,
            "aviso": "Ainda não há dados deste adversário. Cadastre o perfil dele para receber uma sugestão.",
        }
    sugestao = tt.sugerir_contra_estrategia(perfil or {}, historico)
    sugestao["tatica_nome"] = tt.TATICAS[sugestao["tatica"]]["nome"]
    sugestao["estrategia_nome"] = tt.ESTRATEGIAS[sugestao["estrategia"]]["nome"]
    sugestao["formacoes"] = tt.sugerir_formacoes(sugestao["tatica"])
    return {
        "adversario": nome,
        "perfil": perfil,
        "historico": historico,
        "sugestao": sugestao,
        "aviso": None,
    }


# ---------------------------------------------------------------------------
# Salvar / ler
# ---------------------------------------------------------------------------
def _salva_ou_none(partida_id: UUID) -> dict | None:
    achadas = supabase.table(TABLE).select("*").eq("partida_id", str(partida_id)).execute().data
    return achadas[0] if achadas else None


def _checar_resultado(corpo: SalvarPayload) -> None:
    resultado = corpo.resultado
    if not isinstance(resultado.get("titulares"), list) or not isinstance(
        resultado.get("janelas"), list
    ):
        raise HTTPException(status_code=422, detail="Resultado de escalação inválido")


@router.post("/{partida_id}/escalacao/trocar-posicoes")
def trocar_posicoes_na_janela(
    partida_id: UUID, corpo: TrocarPosicoesPayload, usuario: dict = Depends(exige_editor)
):
    """Prévia do ajuste (não grava): devolve o resultado com as duas posições trocadas."""
    _partida_ou_404(partida_id)
    if not isinstance(corpo.resultado.get("janelas"), list):
        raise HTTPException(status_code=422, detail="Resultado de escalação inválido")
    try:
        return {"resultado": trocar_posicoes(corpo.resultado, corpo.janela, corpo.jogador_a, corpo.jogador_b)}
    except EscalacaoInviavel as erro:
        raise HTTPException(status_code=422, detail=str(erro))


@router.post("/{partida_id}/escalacao", status_code=201)
def salvar(partida_id: UUID, corpo: SalvarPayload, usuario: dict = Depends(exige_editor)):
    _partida_ou_404(partida_id)
    _checar_resultado(corpo)
    if _salva_ou_none(partida_id):
        raise HTTPException(
            status_code=409, detail="Esta partida já tem escalação salva; use PUT para atualizar"
        )
    linha = {
        "partida_id": str(partida_id),
        "formacao": corpo.resultado.get("formacao", "4-4-2"),
        "config": corpo.config,
        "resultado": corpo.resultado,
        "criado_por": usuario["id"],
    }
    return supabase.table(TABLE).insert(linha).execute().data[0]


@router.put("/{partida_id}/escalacao")
def atualizar(partida_id: UUID, corpo: SalvarPayload, usuario: dict = Depends(exige_editor)):
    _partida_ou_404(partida_id)
    _checar_resultado(corpo)
    existente = _salva_ou_none(partida_id)
    if not existente:
        raise HTTPException(status_code=404, detail="Esta partida ainda não tem escalação salva")
    mudancas = {
        "formacao": corpo.resultado.get("formacao", "4-4-2"),
        "config": corpo.config,
        "resultado": corpo.resultado,
    }
    return supabase.table(TABLE).update(mudancas).eq("id", existente["id"]).execute().data[0]


@router.get("/{partida_id}/escalacao")
def obter(partida_id: UUID, usuario: dict = Depends(usuario_atual)):
    salva = _salva_ou_none(partida_id)
    if not salva:
        raise HTTPException(status_code=404, detail="Esta partida ainda não tem escalação salva")
    if usuario.get("papel") != "editor":
        # Quem só visualiza não recebe tática/estratégia usadas na geração.
        salva = {**salva, "config": {}}
    return salva
