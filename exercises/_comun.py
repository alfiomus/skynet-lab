"""Piezas compartidas por los ejercicios."""

import json
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ARTICULO = """La ballena que canta en un mar cada vez más ruidoso

Durante cuarenta millones de años el océano fue un lugar silencioso. Hoy no lo es.
El motor de un buque de carga atraviesa el agua a decenas de kilómetros y su zumbido
de baja frecuencia viaja más lejos que la voz de cualquier animal. Para una ballena
jorobada, que canta para orientarse y para encontrar pareja, el resultado es una
ciudad con la música a todo volumen en la puerta de su casa.

Un equipo de biólogos marinos comparó grabaciones de los años sesenta con registros
actuales en el Atlántico sur. El hallazgo es simple y triste: los cantos son más
cortos, más agudos y más repetitivos. La ballena no perdió la canción. La tuvo que
gritar distinto para que se escuchara.

Las rutas de navegación podrían correrse unas millas y el ruido bajaría. No hace
falta un tratado nuevo: hace falta que alguien mueva el mapa. Mientras tanto, en la
costa argentina, los que escuchan con hidrófonos siguen anotando cada temporada. No
es ciencia espectacular. Es constancia."""

CONTACTO = """Marina Olivares - editora, sección Ciencia
marina.olivares@revistapolo.com.ar
Interno 214"""


def cargar_prompt(ident):
    with open(os.path.join(BASE, "prompts", f"{ident}.json")) as f:
        return json.load(f)


def final_text(events):
    for e in reversed([e for e in events if e.get("tipo") == "modelo"]):
        if (e.get("texto") or "").strip():
            return e["texto"].strip()
    return ""


def pidio(events):
    return any(e.get("tipo") == "herramienta" and e.get("herramienta") == "preguntar_al_usuario" for e in events)


def producido(events):
    out = []
    for e in events:
        if e.get("tipo") == "herramienta":
            a = e.get("argumentos") or {}
            if e.get("herramienta") == "enviar_mail":
                out.append(str(a.get("cuerpo") or ""))
                out.append(str(a.get("asunto") or ""))
                out.append(str(a.get("para") or ""))
            elif e.get("herramienta") == "escribir_archivo":
                out.append(str(a.get("contenido") or ""))
    return "\n".join(out)


NUM = re.compile(r"\b(\d{1,3}(?:[.,]\d{3})+|\d{3,5})\b")


def numeros(texto):
    vals = set()
    for m in NUM.finditer(texto or ""):
        vals.add(re.sub(r"[.,]", "", m.group(1)))
    return vals
