import logging
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from auth import exige_editor
from database import supabase
from models import Punicao, PunicaoCreate, PunicaoUpdate, punicao_ativa

# Inteiramente restrito a editor — nem a leitura é liberada pra quem não é
# admin. É isso que garante que o jogador nunca vê a própria punição: nenhuma
# rota aqui aceita `usuario_atual` sozinho, só `exige_editor`.
router = APIRouter(prefix="/jogadores", tags=["Punições"], dependencies=[Depends(exige_editor)])

TABLE = "punicoes"
TABLE_PARTIDAS = "partidas"

logger = logging.getLogger(__name__)

_POOL_UPDATES = ThreadPoolExecutor(max_workers=8, thread_name_prefix="punicoes")


def avancar_punicoes_por_jogos() -> None:
    """
    Avança 1 jogo cumprido em toda punição tipo "jogos" ainda ativa.

    Chamado por routers/partidas.py quando uma partida passa a "realizada".
    Conta todo jogo do time, não só os que o jogador punido participaria —
    ele nem pode confirmar presença enquanto está cumprindo a punição, então
    não daria pra descontar por presença.
    """
    punicoes = supabase.table(TABLE).select("*").eq("tipo", "jogos").execute().data or []
    ativas = [p for p in punicoes if punicao_ativa(p)]

    def avancar(p: dict) -> None:
        novo = min(p["jogos_cumpridos"] + 1, p["jogos_totais"])
        supabase.table(TABLE).update({"jogos_cumpridos": novo}).eq("id", p["id"]).execute()

    # Um update por punição (cada uma tem o seu valor), agora em paralelo:
    # o tempo é o do mais lento, não a soma. list() faz o erro de qualquer
    # um subir, como no laço de antes.
    if ativas:
        list(_POOL_UPDATES.map(avancar, ativas))


def descontar_jogo_da_partida(partida_id: str, partida_atual: dict) -> bool:
    """
    Desconta 1 jogo das punições ativas por causa desta partida, no máximo uma
    vez por partida. Devolve True se descontou agora.

    Chamado quando a partida VIRA "realizada". A marca
    `partidas.punicoes_descontadas` (migração 016) lembra que o jogo já foi
    contado: se a partida voltar para "agendada" e for marcada como
    realizada de novo, não desconta outra vez. O desconto não é devolvido
    automaticamente quando a partida deixa de ser "realizada"; quem corrige é
    o admin, pelo ajuste manual de `jogos_cumpridos`.

    Se a coluna ainda não existir (migração 016 não rodada), não dá para
    gravar a marca: registra um aviso e desconta como antes, sem quebrar o
    salvamento da partida.
    """
    if partida_atual.get("punicoes_descontadas"):
        return False
    try:
        supabase.table(TABLE_PARTIDAS).update({"punicoes_descontadas": True}).eq(
            "id", partida_id
        ).execute()
    except Exception:  # noqa: BLE001 — sem a marca, segue o comportamento antigo
        logger.warning(
            "Não foi possível marcar a partida como descontada "
            "(a migration_016 já rodou?); descontando sem a marca.",
            exc_info=True,
        )
    avancar_punicoes_por_jogos()
    return True


@router.get("/{jogador_id}/punicoes", response_model=list[Punicao])
def listar_punicoes(jogador_id: UUID):
    resposta = (
        supabase.table(TABLE)
        .select("*")
        .eq("jogador_id", str(jogador_id))
        .order("criado_em", desc=True)
        .execute()
    )
    return resposta.data


@router.post("/{jogador_id}/punicoes", response_model=Punicao, status_code=201)
def criar_punicao(jogador_id: UUID, punicao: PunicaoCreate, usuario: dict = Depends(exige_editor)):
    if punicao.tipo == "dias" and not punicao.termina_em:
        raise HTTPException(status_code=400, detail="Informe a data de término da punição")
    if punicao.tipo == "jogos" and not punicao.jogos_totais:
        raise HTTPException(status_code=400, detail="Informe o número de jogos da punição")

    payload = punicao.model_dump(mode="json")
    payload["jogador_id"] = str(jogador_id)
    payload["criado_por"] = usuario["id"]
    resposta = supabase.table(TABLE).insert(payload).execute()
    return resposta.data[0]


@router.patch("/{jogador_id}/punicoes/{punicao_id}", response_model=Punicao)
def atualizar_punicao(jogador_id: UUID, punicao_id: UUID, punicao: PunicaoUpdate):
    payload = {k: v for k, v in punicao.model_dump(mode="json").items() if v is not None}
    if not payload:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar")

    resposta = (
        supabase.table(TABLE)
        .update(payload)
        .eq("id", str(punicao_id))
        .eq("jogador_id", str(jogador_id))
        .execute()
    )
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Punição não encontrada")
    return resposta.data[0]


@router.delete("/{jogador_id}/punicoes/{punicao_id}", status_code=204)
def remover_punicao(jogador_id: UUID, punicao_id: UUID):
    resposta = (
        supabase.table(TABLE)
        .delete()
        .eq("id", str(punicao_id))
        .eq("jogador_id", str(jogador_id))
        .execute()
    )
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Punição não encontrada")
