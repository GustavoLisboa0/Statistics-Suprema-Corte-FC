from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from cors import origens_do_ambiente
from medicao import MedicaoMiddleware
from routers import (
    atributos,
    auth,
    escalacao,
    estatisticas,
    jogadores,
    lesoes,
    partidas,
    presenca,
    punicoes,
)

app = FastAPI(
    title="Statistics Suprema Corte FC",
    description="API para registro de estatísticas do Suprema Corte FC",
    version="0.1.0",
)

# Origens liberadas no CORS, vindas do ambiente (formato em env.example):
# - CORS_ORIGINS: lista separada por vírgula, ex. o domínio de produção do
#   front e http://localhost:3000;
# - CORS_ORIGIN_REGEX (opcional): só os previews do NOSSO projeto na Vercel.
# Sem nenhuma das duas, fica "*" como sempre foi, para não quebrar o deploy.
# A medição usa as mesmas origens no Timing-Allow-Origin.
ORIGENS_CORS, REGEX_CORS = origens_do_ambiente()
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENS_CORS,
    allow_origin_regex=REGEX_CORS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Comprime respostas JSON maiores que 1 KB (listas de jogadores, partidas,
# estatísticas, escalação salva). O JSON comprime ~5-10x, e na rede/CPU do
# plano gratuito isso pesa mais que o custo de comprimir. Adicionado DEPOIS do
# CORS de propósito: o último middleware adicionado fica por fora.
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Duração de cada rota no log e no cabeçalho Server-Timing (ver medicao.py).
# Adicionado POR ÚLTIMO de propósito: fica por fora de CORS e GZip e mede o
# app inteiro. Desliga com MEDICAO_ATIVA=0.
app.add_middleware(MedicaoMiddleware, origens_timing=ORIGENS_CORS, regex_timing=REGEX_CORS)

app.include_router(auth.router)
app.include_router(jogadores.router)
# Precisam vir depois de `jogadores`: também usam o prefixo /jogadores, com
# subrotas de punições (admin-only) e lesões (autoatendimento).
app.include_router(punicoes.router)
app.include_router(lesoes.router)
app.include_router(lesoes.router_ativas)
app.include_router(partidas.router)
# Precisa vir depois de `partidas`: também usa o prefixo /partidas, com as
# subrotas de presença e estatísticas da partida.
app.include_router(presenca.router)
app.include_router(escalacao.router)
app.include_router(atributos.router)
app.include_router(estatisticas.router)


@app.get("/")
def raiz():
    return {"status": "ok", "mensagem": "API Suprema Corte FC no ar"}
