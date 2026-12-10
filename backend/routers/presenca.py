import logging
import re
from concurrent.futures import ThreadPoolExecutor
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


# Leituras independentes rodam juntas (mesmo padrão de routers/escalacao.py):
# o tempo de cada etapa passa a ser o da consulta mais lenta, não a soma.
# Dois pools porque `_achar_jogador_da_conta` roda dentro do primeiro e
# dispara consultas no segundo; no mesmo pool, um pool cheio esperaria a si
# mesmo.
_POOL_CONSULTAS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="presenca")
_POOL_CANDIDATOS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="presenca-conta")


def _buscar_tudo(*consultas, pool: ThreadPoolExecutor = _POOL_CONSULTAS):
    """
    Roda funções sem argumento em paralelo e devolve os resultados na mesma
    ordem. Se mais de uma falhar, sobe o erro da primeira da lista, como se
    tivessem rodado uma depois da outra.
    """
    futuros = [pool.submit(c) for c in consultas]
    return [f.result() for f in futuros]


def _escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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


def _candidatos_por_email_ou_telefone(email: str, telefone: str) -> list[dict]:
    """
    Jogadores que podem ter o email ou o telefone da conta, filtrados no banco
    (antes baixava o elenco inteiro). O filtro é largo de propósito e a
    comparação exata fica em Python, igual a antes:
    - email: `ilike` com % dos dois lados (sem diferenciar maiúsculas e
      aceitando espaço em volta, como o `.strip().lower()`);
    - telefone: os dígitos em ordem com % entre eles, então casa com qualquer
      formatação, como "(41) 99999-0000".
    A ordem é a do cadastro (created_at): sem ORDER BY, a consulta antiga
    também não tinha ordem garantida.
    """
    consultas = []
    if email:
        consultas.append(
            lambda: supabase.table(TABLE_JOGADORES)
            .select("*")
            .ilike("email", f"%{_escapar_like(email)}%")
            .execute()
            .data
            or []
        )
    if telefone:
        consultas.append(
            lambda: supabase.table(TABLE_JOGADORES)
            .select("*")
            .ilike("telefone", "%" + "%".join(telefone) + "%")
            .execute()
            .data
            or []
        )
    vistos: set[str] = set()
    candidatos = []
    for lista in _buscar_tudo(*consultas, pool=_POOL_CANDIDATOS):
        for jogador in lista:
            if str(jogador["id"]) not in vistos:
                vistos.add(str(jogador["id"]))
                candidatos.append(jogador)
    candidatos.sort(key=lambda j: (str(j.get("created_at") or ""), str(j["id"])))
    return candidatos


def _achar_jogador_da_conta(usuario: dict) -> dict:
    """Só leitura: o jogador da conta (perfil_id, depois email e telefone) ou 403."""
    resposta = supabase.table(TABLE_JOGADORES).select("*").eq("perfil_id", usuario["id"]).execute()
    if resposta.data:
        return resposta.data[0]

    email = (usuario.get("email") or "").strip().lower()
    telefone = _so_digitos(usuario.get("telefone"))

    encontrado = None
    for jogador in _candidatos_por_email_ou_telefone(email, telefone):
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
    return encontrado


def _vincular_conta(jogador: dict, usuario: dict) -> None:
    """Grava o perfil_id se ninguém mais tiver reivindicado esse jogador."""
    if not jogador.get("perfil_id"):
        supabase.table(TABLE_JOGADORES).update({"perfil_id": usuario["id"]}).eq(
            "id", jogador["id"]
        ).execute()
        jogador["perfil_id"] = usuario["id"]


def jogador_da_conta(usuario: dict) -> dict:
    """
    Descobre qual jogador do elenco é a conta logada.

    Procura nesta ordem: vínculo já gravado (`perfil_id`), email e telefone.
    Ao casar por email/telefone grava o `perfil_id`, então a partir da segunda
    vez o vínculo não depende mais de o dado continuar igual.
    """
    encontrado = _achar_jogador_da_conta(usuario)
    _vincular_conta(encontrado, usuario)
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
    # Etapa 1: partida e jogador da conta juntos (só leitura). Se os dois
    # falharem, vale o 404 da partida, como quando eram em sequência.
    partida, jogador = _buscar_tudo(
        lambda: _partida_ou_404(partida_id),
        lambda: _achar_jogador_da_conta(usuario),
    )

    vai_jogar = presenca.status in ("confirmado", "espera")

    # Etapa 2: gravar o vínculo da conta e, se vai jogar, buscar punições e
    # lesões, tudo junto. O vínculo é gravado mesmo que a punição barre,
    # como antes.
    etapa = [lambda: _vincular_conta(jogador, usuario)]
    if vai_jogar:
        etapa += [
            lambda: _punicao_ativa_do_jogador(jogador["id"]),
            lambda: _lesao_que_bloqueia(jogador["id"], partida),
        ]
    _, *bloqueios = _buscar_tudo(*etapa)

    if vai_jogar:
        punicao, lesao = bloqueios
        if punicao:
            raise HTTPException(status_code=403, detail=_mensagem_punicao(punicao))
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
    partida, jogador = _buscar_tudo(
        lambda: _partida_ou_404(partida_id),
        lambda: _jogador_ou_404(jogador_id),
    )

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
