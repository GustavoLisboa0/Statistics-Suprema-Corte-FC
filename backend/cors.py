"""
Origens do CORS vindas do ambiente (usado por main.py, para o CORS e para o
Timing-Allow-Origin da medição).

- CORS_ORIGINS: lista separada por vírgula, ex.
  "https://<seu-front>.vercel.app,http://localhost:3000".
- CORS_ORIGIN_REGEX (opcional): só os previews do NOSSO projeto na Vercel,
  ancorado, ex. "^https://<projeto>-[a-z0-9-]+-<escopo>\\.vercel\\.app$".

Sem nenhuma das duas, devolve ["*"] (o comportamento de sempre).

O regex é conferido contra origens que nunca podem passar (apps de outras
pessoas na Vercel, outros domínios). Um regex largo como ".*\\.vercel\\.app"
aceita o app de qualquer um e equivale a "*": nesse caso ele é ignorado, com
erro no log. Se não sobrar origem nenhuma, nada de fora é liberado (falha
fechada), em vez de cair no "*".
"""

from __future__ import annotations

import logging
import os
import re

logger = logging.getLogger(__name__)

# Origens que um regex de preview do nosso projeto nunca deve aceitar.
ORIGENS_PROIBIDAS = (
    "https://a.vercel.app",
    "https://outro-projeto-abc123-outro-time.vercel.app",
    "https://exemplo.com",
    "https://vercel.app.exemplo.com",
    "http://localhost:3000",
)


def regex_seguro(regex: str) -> bool:
    """O regex é válido, ancorado (^...$) e não aceita nenhuma origem proibida?"""
    if not (regex.startswith("^") and regex.endswith("$")):
        return False
    try:
        padrao = re.compile(regex)
    except re.error:
        return False
    return not any(padrao.fullmatch(o) for o in ORIGENS_PROIBIDAS)


def origens_do_ambiente() -> tuple[list[str], str | None]:
    """(lista de origens, regex ou None) a partir de CORS_ORIGINS / CORS_ORIGIN_REGEX."""
    bruto = os.getenv("CORS_ORIGINS", "")
    origens = [o.strip().rstrip("/") for o in bruto.split(",") if o.strip()]
    regex = os.getenv("CORS_ORIGIN_REGEX", "").strip() or None

    if not origens and regex is None:
        return ["*"], None

    if regex is not None and not regex_seguro(regex):
        logger.error(
            "CORS_ORIGIN_REGEX ignorado: precisa ser ancorado (^...$) e aceitar só os "
            "previews do nosso projeto na Vercel (ver backend/env.example)."
        )
        regex = None
    if not origens and regex is None:
        logger.error("Nenhuma origem de CORS válida: requisições de outra origem serão recusadas.")
    return origens, regex
