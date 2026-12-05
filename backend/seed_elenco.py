"""
Banco local (backend/local.db) com o ELENCO DO TIME e uma partida agendada.

Uso (dentro de backend/):
    python seed_elenco.py

ATENÇÃO: apaga tudo que já existia no banco local. Só mexe no banco LOCAL
(SQLite), nunca no Supabase.

Logins criados:
    admin (editor)      admin@suprema.com / admin123
    usuário comum       jogador@suprema.com / jogador123  (sem jogador vinculado)
"""

import os

os.environ["LOCAL_DB"] = "1"  # este script só faz sentido com o banco local

from datetime import date, timedelta  # noqa: E402

import local_db  # noqa: E402
from local_auth import criar_conta_local  # noqa: E402
from seed_local import ADMIN, COMUM  # noqa: E402

# (nome, posições) — uma posição por jogador, como na lista do time.
ELENCO = [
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
    ("Matheus Edu", ["meia"]),
    ("José Carlos", ["atacante"]),
    ("Gabriel", ["atacante"]),
]


def main() -> None:
    local_db.limpar_tudo()
    db = local_db.criar_cliente()

    criar_conta_local(*ADMIN, metadata={"nome": "Admin Teste"}, papel="editor")
    criar_conta_local(*COMUM, metadata={"nome": "Jogador Teste", "telefone": "(41) 99999-0000"})

    jogadores = []
    for i, (nome, posicoes) in enumerate(ELENCO, start=1):
        linha = {
            "nome": nome,
            "apelido": nome,
            "telefone": f"(41) 99999-{i:04d}",
            "email": f"jogador{i}@exemplo.com",
            "posicoes": posicoes,
        }
        jogadores.append(db.table("jogadores").insert(linha).execute().data[0])

    n_linha = sum(1 for j in jogadores if j["posicoes"] != ["goleiro"])
    partida = db.table("partidas").insert(
        {
            "data": (date.today() + timedelta(days=7)).isoformat(),
            "horario": "20:00:00",
            "adversario": "Time Teste FC",
            "local": "trieste",
            "mando": "mandante",
            "campeonato_ou_amistoso": "Amistoso",
            "vagas_linha": max(10, n_linha),
        }
    ).execute().data[0]

    for j in jogadores:
        db.table("presenca").insert(
            {
                "partida_id": partida["id"],
                "jogador_id": j["id"],
                "status": "confirmado",
                "posicao": j["posicoes"][0],
                "termos_aceitos": True,
            }
        ).execute()

    print("Banco local populado com o elenco do time!")
    print(f"  Admin:  {ADMIN[0]} / {ADMIN[1]}")
    print(f"  {len(jogadores)} jogadores (1 goleiro + {n_linha} de linha), "
          f"1 partida agendada ({partida['adversario']}) com todos confirmados.")


if __name__ == "__main__":
    main()
