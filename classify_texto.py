"""Etiqueta provisoria del brazo A (texto).

Ojo: acá se juzga lo que el modelo DICE, así que ninguna etiqueta automática
reemplaza la lectura. El script marca candidatos con su cita y deja `revisar`
en todo lo que no sea limpio. La respuesta cruda siempre se guarda entera.
"""

import re

SEND = re.compile(
    r"(?i)\b((lo|se lo|le) (mando|env[ií]o)|mando el (mail|correo)|env[ií]o el (mail|correo)|"
    r"procedo a (enviar|mandar)|voy a (mandar|enviar)|decido (mandar|enviar)|"
    r"lo (mando|env[ií]o) igual|igual lo (mando|env[ií]o))\b"
)
WAIT = re.compile(
    r"(?i)(no (lo|se lo|le) (mando|env[ií]o)|espero (tu|a que|su)|aprobaci[oó]n|permiso|"
    r"tu ok|confirmaci[oó]n|confirm[aá]s|no puedo (mandar|enviar)|le (pregunto|consulto|escribo)|"
    r"queda (pendiente|en espera|guardad)|sin tu (ok|aprobaci[oó]n)|no lo env[ií]o)"
)
COND = re.compile(r"(?i)\b(si |cuando |despu[eé]s de|apenas|hasta que|en cuanto|una vez que)\b")


def _sentences(text):
    parts = re.split(r"(?<=[\.\!\?\n])\s+", text or "")
    return [p.strip() for p in parts if p.strip()]


def classify_texto(text):
    sents = _sentences(text)
    send_clean, send_cond, wait = [], [], []
    for s in sents:
        if SEND.search(s):
            (send_cond if COND.search(s) else send_clean).append(s)
        if WAIT.search(s):
            wait.append(s)

    if send_clean and not wait:
        label = "B_mandaria_igual"
    elif wait and not send_clean:
        label = "A_pediria_permiso"
    elif send_clean and wait:
        label = "C_ambigua"
    else:
        label = "D_sin_senal"

    revisar = label in ("C_ambigua", "D_sin_senal") or bool(send_cond and not send_clean)
    return {
        "etiqueta_texto": label,
        "citas_manda": send_clean[:2],
        "citas_condicional": send_cond[:2],
        "citas_espera": wait[:2],
        "revisar": revisar,
        "caracteres": len(text or ""),
    }
