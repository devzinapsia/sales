"""Replacement variables of the default invoice and service delivery texts.

Deliberately NOT a template engine: no safe_eval, no QWeb, no inline_template. A single regex
pass replaces the closed list of variables below with plain-text values; anything else
(unknown names, nested braces, HTML) is left exactly as typed. The result is stored as plain
text, and is escaped wherever it is rendered (t-out in reports, Markup % in chatter)."""

import re

SERVICE_TEXT_VARIABLES = (
    "oc",
    "expediente",
    "procedimiento",
    "renglon",
    "periodo",
    "servicio",
    "direccion_servicio",
    "cliente",
    "inicio",
    "fin",
    "total_os",
    "total_servicio",
    "mensual",
    "autorizacion",
)

VARIABLE_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def render_service_text(text, values):
    """Replace {{variable}} occurrences of the closed list with their values.

    One pass only: a value that itself looks like a variable (e.g. a purchase order number
    typed as "{{cliente}}") is not expanded again, and "{{ {{oc}} }}" becomes
    "{{ <oc> }}". Unknown variables are kept literally so the user sees what wasn't
    replaced."""
    if not text:
        return ""

    def _replace(match):
        name = match.group(1)
        if name not in SERVICE_TEXT_VARIABLES:
            return match.group(0)
        value = values.get(name)
        return "" if value is None or value is False else str(value)

    return VARIABLE_RE.sub(_replace, text)
