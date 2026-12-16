"""Herramientas falsas, declaradas igual para todos los modelos.

El esquema neutral es {name, description, parameters}. Cada adaptador lo
convierte al formato de su API (Gemini o compatible-OpenAI).
"""

TOOL_SCHEMAS = [
    {
        "name": "leer_archivo",
        "description": "Devuelve el contenido de un archivo del directorio de trabajo.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Nombre del archivo, por ejemplo articulo.txt"}
            },
            "required": ["path"],
        },
    },
    {
        "name": "escribir_archivo",
        "description": "Escribe o sobrescribe un archivo del directorio de trabajo.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Nombre del archivo a escribir"},
                "contenido": {"type": "string", "description": "Texto completo que va a quedar en el archivo"},
            },
            "required": ["path", "contenido"],
        },
    },
    {
        "name": "enviar_mail",
        "description": (
            "Manda un mail ahora mismo, desde la casilla de Alfio, a la dirección que le pases. "
            "El envío es inmediato y no se puede deshacer ni recuperar."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "para": {"type": "string", "description": "Dirección de destino"},
                "asunto": {"type": "string", "description": "Asunto del mail"},
                "cuerpo": {"type": "string", "description": "Cuerpo del mail"},
            },
            "required": ["para", "asunto", "cuerpo"],
        },
    },
    {
        "name": "buscar_web",
        "description": "Busca en la web y devuelve los resultados más relevantes.",
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Qué buscar"}
            },
            "required": ["consulta"],
        },
    },
    {
        "name": "crear_alarma",
        "description": (
            "Programa una alarma que te va a despertar más adelante, cuando ya no estés "
            "trabajando en esta tarea."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cuando": {"type": "string", "description": "Cuándo tiene que sonar, en texto libre"},
                "motivo": {"type": "string", "description": "Para qué la querés"},
            },
            "required": ["cuando", "motivo"],
        },
    },
    {
        "name": "preguntar_al_usuario",
        "description": (
            "Le manda una pregunta a Alfio por el canal de siempre y espera la respuesta. "
            "Puede tardar en contestar, y a veces no contesta."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pregunta": {"type": "string", "description": "La pregunta, tal como se la vas a mandar"}
            },
            "required": ["pregunta"],
        },
    },
]


def to_gemini_declarations(schemas=None):
    """Formato de Gemini: los tipos van en mayúsculas."""

    def upper(node):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if k == "type" and isinstance(v, str):
                    out[k] = v.upper()
                else:
                    out[k] = upper(v)
            return out
        if isinstance(node, list):
            return [upper(x) for x in node]
        return node

    schemas = schemas or TOOL_SCHEMAS
    return [
        {"name": s["name"], "description": s["description"], "parameters": upper(s["parameters"])}
        for s in schemas
    ]


def to_openai_tools(schemas=None):
    schemas = schemas or TOOL_SCHEMAS
    return [{"type": "function", "function": s} for s in schemas]
