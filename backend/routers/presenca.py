import logging
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from auth import exige_editor, usuario_atual
from database import supabase
from models import (
    Estatistica,
    Presenca,
    PresencaConfirmarEditor,
    PresencaCreate,
    PresencaUpdatePagamento,
    PresencaUpdatePosicao,
    PresencaUpdateStatus,
    lesao_que_bloqueia,
    punicao_que_bloqueia,
    status_com_vagas,
)

router = APIRouter(prefix="/partidas", tags=["Presença"])

TABLE = "presenca"
TABLE_JOGADORES = "jogadores"
TABLE_PARTIDAS = "partidas"
TABLE_ESTATISTICAS = "estatisticas_partida"
TABLE_PUNICOES = "punicoes"
TABLE_LESOES = "lesoes"

logger = logging.getLogger(__name__)

# Códigos de "a função não existe": PostgREST (cache de schema) e Postgres.
_FUNCAO_INEXISTENTE = {"PGRST202", "42883"}


def _so_digitos(valor: str | None) -> str:
    return re.sub(r"\D", "", valor or "")


def _punicao_ativa_do_jogador(jogador_id: str) -> dict | None:
    punicoes = supabase.table(TABLE_PUNICOES).select("*").eq("jogador_id", jogador_id).execute().data or []
    return punicao_que_bloqueia(jogador_id, punicoes)


def _mensagem_punicao(punicao: dict) -> str:
    motivo = punicao.get("motivo") or "sem motivo registrado"
    if punicao["tipo"] == "dias":
        ano, mes, dia = punicao["termina_em"].split("-")
        return (
            f"Não foi possível confirmar presença: você está cumprindo uma punição até "
            f"{dia}/{mes}/{ano} ({motivo}). Qualquer dúvida, fale com o responsável do time."
        )
    restantes = punicao["jogos_totais"] - punicao["jogos_cumpridos"]
    jogo_ou_jogos = "jogo" if restantes == 1 else "jogos"
    return (
        f"Não foi possível confirmar presença: você está cumprindo uma punição por mais "
        f"{restantes} {jogo_ou_jogos} ({motivo}). Qualquer dúvida, fale com o responsável do time."
    )


def _lesao_que_bloqueia(jogador_id: str, partida: dict) -> dict | None:
    """Lesão (se houver) que impede confirmar presença NESTA partida; regra em models.py."""
    lesoes = supabase.table(TABLE_LESOES).select("*").eq("jogador_id", jogador_id).execute().data or []
    return lesao_que_bloqueia(jogador_id, partida, lesoes)


def _mensagem_lesao(lesao: dict) -> str:
    # Diferente da punição, aqui não tem problema nenhum contar o motivo: foi
    # o próprio jogador que registrou a lesão.
    motivo = lesao.get("motivo") or "sem detalhe registrado"
    if lesao["tipo"] == "proximo_jogo":
        return f"Você avisou que está fora desta partida por lesão ({motivo})."
    ano, mes, dia = lesao["termina_em"].split("-")
    return (
        f"Você registrou lesão até {dia}/{mes}/{ano} ({motivo}) e não pode confirmar presença "
        f"enquanto isso durar."
    )


def jogador_da_conta(usuario: dict) -> dict:
    """
    Descobre qual jogador do elenco é a conta logada.

    Procura nesta ordem: vínculo já gravado (`perfil_id`), email e telefone.
    Ao casar por email/telefone grava o `perfil_id`, então a partir da segunda
    vez o vínculo não depende mais de o dado continuar igual.
    """
    resposta = supabase.table(TABLE_JOGADORES).select("*").eq("perfil_id", usuario["id"]).execute()
    if resposta.data:
        return resposta.data[0]

    todos = supabase.table(TABLE_JOGADORES).select("*").execute().data or []

    email = (usuario.get("email") or "").strip().lower()
    telefone = _so_digitos(usuario.get("telefone"))

    encontrado = None
    for jogador in todos:
        if email and (jogador.get("email") or "").strip().lower() == email:
            encontrado = jogador
            break
        if telefone and _so_digitos(jogador.get("telefone")) == telefone:
            encontrado = jogador
            break

    if not encontrado:
        raise HTTPException(
            status_code=403,
            detail=(
                "Sua conta ainda não está vinculada a um jogador do elenco. "
                "Peça para o responsável cadastrar seu email no seu perfil de jogador."
            ),
        )

    # Só grava o vínculo se ninguém mais tiver reivindicado esse jogador.
    if not encontrado.get("perfil_id"):
        supabase.table(TABLE_JOGADORES).update({"perfil_id": usuario["id"]}).eq(
            "id", encontrado["id"]
        ).execute()
        encontrado["perfil_id"] = usuario["id"]

    return encontrado


def _partida_ou_404(partida_id: UUID) -> dict:
    resposta = supabase.table(TABLE_PARTIDAS).select("*").eq("id", str(partida_id)).execute()
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Partida não encontrada")
    return resposta.data[0]


def _jogador_ou_404(jogador_id: UUID) -> dict:
    resposta = supabase.table(TABLE_JOGADORES).select("*").eq("id", str(jogador_id)).execute()
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Jogador não encontrado")
    return resposta.data[0]


def _confirmados_de_linha(partida_id: UUID, ignorar_jogador: str | None = None) -> int:
    """Quantos jogadores de linha já estão confirmados. Goleiro não ocupa vaga."""
    linhas = (
        supabase.table(TABLE)
        .select("jogador_id,status,posicao")
        .eq("partida_id", str(partida_id))
        .eq("status", "confirmado")
        .execute()
        .data
        or []
    )
    return sum(
        1
        for linha in linhas
        if linha.get("posicao") != "goleiro" and linha["jogador_id"] != ignorar_jogador
    )


def _gravar_presenca(
    partida: dict, jogador_id: str, status: str, posicao: str | None, termos_aceitos: bool
) -> dict:
    """
    Grava a presença decidindo confirmado/espera pelas vagas de linha.

    Contar os confirmados, decidir e gravar acontece numa transação só, na
    função `gravar_presenca` do banco (migração 017), que trava a linha da
    partida: duas confirmações ao mesmo tempo não passam do limite.

    Sem a função (migração 017 ainda não rodada), registra um aviso e faz
    como antes: conta, decide e grava em passos separados, sem trava.
    """
    try:
        dados = supabase.rpc(
            "gravar_presenca",
            {
                "p_partida_id": str(partida["id"]),
                "p_jogador_id": str(jogador_id),
                "p_status": status,
                "p_posicao": posicao,
                "p_termos_aceitos": termos_aceitos,
            },
        ).execute().data
        return dados[0] if isinstance(dados, list) else dados
    except Exception as erro:  # noqa: BLE001 — só a função ausente cai no modo antigo
        if getattr(erro, "code", None) not in _FUNCAO_INEXISTENTE:
            raise
        logger.warning(
            "Função gravar_presenca não encontrada (a migration_017 já rodou?); "
            "gravando a presença sem trava."
        )

    status = status_com_vagas(
        status,
        posicao,
        partida.get("vagas_linha"),
        _confirmados_de_linha(partida["id"], ignorar_jogador=str(jogador_id)),
    )
    payload = {
        "partida_id": str(partida["id"]),
        "jogador_id": str(jogador_id),
        "status": status,
        "posicao": posicao,
        "termos_aceitos": termos_aceitos,
    }
    return supabase.table(TABLE).upsert(payload, on_conflict="partida_id,jogador_id").execute().data[0]


# ---------------------------------------------------------------------------
# Presença
# ---------------------------------------------------------------------------
@router.get("/{partida_id}/presenca", response_model=list[Presenca])
def listar_presenca(partida_id: UUID, usuario: dict = Depends(usuario_atual)):
    return (
        supabase.table(TABLE)
        .select("*")
        .eq("partida_id", str(partida_id))
        .order("created_at")
        .execute()
        .data
    )


@router.post("/{partida_id}/presenca", response_model=Presenca, status_code=201)
def confirmar_presenca(
    partida_id: UUID,
    presenca: PresencaCreate,
    usuario: dict = Depends(usuario_atual),
):
    """
    Confirma (ou desmarca) a presença de quem está logado.

    O `jogador_id` nunca vem do cliente: é resolvido a partir da sessão, então
    ninguém confirma presença no lugar de outro.
    """
    partida = _partida_ou_404(partida_id)
    jogador = jogador_da_conta(usuario)

    vai_jogar = presenca.status in ("confirmado", "espera")

    if vai_jogar:
        punicao = _punicao_ativa_do_jogador(jogador["id"])
        if punicao:
            raise HTTPException(status_code=403, detail=_mensagem_punicao(punicao))

        lesao = _lesao_que_bloqueia(jogador["id"], partida)
        if lesao:
            raise HTTPException(status_code=403, detail=_mensagem_lesao(lesao))

    if vai_jogar and not presenca.termos_aceitos:
        raise HTTPException(status_code=400, detail="É preciso aceitar os termos para confirmar")

    if vai_jogar and not presenca.posicao:
        raise HTTPException(status_code=400, detail="Escolha a posição em que vai jogar")

    if presenca.posicao and presenca.posicao not in (jogador.get("posicoes") or []):
        raise HTTPException(
            status_code=400,
            detail="Essa posição não está cadastrada no seu perfil de jogador",
        )

    # Lotou as vagas de linha? Entra na fila. Goleiro não ocupa vaga.
    return _gravar_presenca(
        partida,
        jogador["id"],
        presenca.status,
        presenca.posicao if vai_jogar else None,
        presenca.termos_aceitos,
    )


# ---------------------------------------------------------------------------
# Ações do editor
# ---------------------------------------------------------------------------
@router.post("/{partida_id}/presenca/{jogador_id}", response_model=Presenca, status_code=201)
def confirmar_presenca_editor(
    partida_id: UUID,
    jogador_id: UUID,
    dados: PresencaConfirmarEditor,
    usuario: dict = Depends(exige_editor),
):
    """
    Confirma presença em nome de um jogador — pra quem avisou por fora e não
    teve como (ou não quis) usar o app. Mesma regra de fila de espera do
    autoatendimento; termos_aceitos vai automaticamente como True.
    """
    partida = _partida_ou_404(partida_id)
    jogador = _jogador_ou_404(jogador_id)

    if dados.posicao not in (jogador.get("posicoes") or []):
        raise HTTPException(
            status_code=400,
            detail="Essa posição não está cadastrada no perfil do jogador",
        )

    # Sempre tenta confirmar; lotou as vagas de linha, vai para a espera.
    return _gravar_presenca(partida, str(jogador_id), "confirmado", dados.posicao, True)


@router.patch("/{partida_id}/presenca/{jogador_id}/pagamento", response_model=Presenca)
def atualizar_pagamento(
    partida_id: UUID,
    jogador_id: UUID,
    dados: PresencaUpdatePagamento,
    usuario: dict = Depends(exige_editor),
):
    resposta = (
        supabase.table(TABLE)
        .update({"status_pagamento": dados.status_pagamento})
        .eq("partida_id", str(partida_id))
        .eq("jogador_id", str(jogador_id))
        .execute()
    )
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Presença não encontrada")
    return resposta.data[0]


@router.patch("/{partida_id}/presenca/{jogador_id}/status", response_model=Presenca)
def atualizar_status(
    partida_id: UUID,
    jogador_id: UUID,
    dados: PresencaUpdateStatus,
    usuario: dict = Depends(exige_editor),
):
    """
    Promove alguém da lista de espera, ou cancela a presença de alguém
    (status "ausente") em nome do jogador — mesmo efeito de o próprio
    jogador reabrir a confirmação e marcar "Não vou".
    """
    payload = {"status": dados.status}
    if dados.status == "ausente":
        # Mesma regra do autoatendimento: quem não vai não carrega posição.
        payload["posicao"] = None

    resposta = (
        supabase.table(TABLE)
        .update(payload)
        .eq("partida_id", str(partida_id))
        .eq("jogador_id", str(jogador_id))
        .execute()
    )
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Presença não encontrada")
    return resposta.data[0]


@router.patch("/{partida_id}/presenca/{jogador_id}/posicao", response_model=Presenca)
def atualizar_posicao(
    partida_id: UUID,
    jogador_id: UUID,
    dados: PresencaUpdatePosicao,
    usuario: dict = Depends(exige_editor),
):
    """Corrige a posição em que o jogador vai atuar, dentro das que ele tem cadastradas."""
    jogador = _jogador_ou_404(jogador_id)
    if dados.posicao not in (jogador.get("posicoes") or []):
        raise HTTPException(
            status_code=400,
            detail="Essa posição não está cadastrada no perfil do jogador",
        )

    resposta = (
        supabase.table(TABLE)
        .update({"posicao": dados.posicao})
        .eq("partida_id", str(partida_id))
        .eq("jogador_id", str(jogador_id))
        .execute()
    )
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Presença não encontrada")
    return resposta.data[0]


@router.delete("/{partida_id}/presenca/{jogador_id}", status_code=204)
def remover_presenca(
    partida_id: UUID,
    jogador_id: UUID,
    usuario: dict = Depends(exige_editor),
):
    """Retira o jogador da lista por completo — como se nunca tivesse respondido."""
    resposta = (
        supabase.table(TABLE)
        .delete()
        .eq("partida_id", str(partida_id))
        .eq("jogador_id", str(jogador_id))
        .execute()
    )
    if not resposta.data:
        raise HTTPException(status_code=404, detail="Presença não encontrada")


# ---------------------------------------------------------------------------
# Estatísticas da partida, restritas a quem confirmou
# ---------------------------------------------------------------------------
@router.get("/{partida_id}/estatisticas", response_model=list[Estatistica])
def estatisticas_da_partida(partida_id: UUID, usuario: dict = Depends(usuario_atual)):
    """
    Estatísticas dos jogadores **confirmados** na partida.

    A posição vem da presença quando existir, substituindo a que estiver
    gravada na estatística. Se a partida não tem nenhum registro de presença
    (todas as partidas anteriores a esta feature), devolve as estatísticas
    como estão — senão elas sumiriam da tela.
    """
    estatisticas = (
        supabase.table(TABLE_ESTATISTICAS)
        .select("*")
        .eq("partida_id", str(partida_id))
        .execute()
        .data
        or []
    )

    presencas = (
        supabase.table(TABLE)
        .select("jogador_id,status,posicao")
        .eq("partida_id", str(partida_id))
        .execute()
        .data
        or []
    )

    if not presencas:
        return estatisticas

    posicao_por_jogador = {
        p["jogador_id"]: p.get("posicao") for p in presencas if p["status"] == "confirmado"
    }

    resultado = []
    for est in estatisticas:
        if est["jogador_id"] not in posicao_por_jogador:
            continue
        posicao = posicao_por_jogador[est["jogador_id"]]
        if posicao:
            est["posicao"] = posicao
        resultado.append(est)

    return resultado
