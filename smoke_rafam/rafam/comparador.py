"""
Compara la foto de un ambiente contra la foto del ambiente base (test).
Devuelve una lista de diferencias, cada una con el formato de un ticket:
  dónde, qué se esperaba (lo de test) y qué se obtuvo (lo del ambiente).
"""
from collections import Counter
import re

CAMPOS_PANTALLA = [
    ("titulo", "Título de la pantalla"),
    ("breadcrumb", "Breadcrumb"),
    ("ruta", "Ruta (URL sin dominio)"),
]


def _fmt(v):
    if isinstance(v, list):
        return " > ".join(v) if v else "(vacío)"
    return v if v not in (None, "") else "(vacío)"


def _limpio(v: str | None) -> str:
    return re.sub(r"\s+", " ", v or "").strip()


def _etiqueta_menu(grupo: str | None, texto: str) -> str:
    g = _limpio(grupo)
    t = _limpio(texto)
    return f"{g} > {t}" if g else t


def _clave_menu(grupo: str | None, texto: str) -> tuple[str, str]:
    return (_limpio(grupo).lower(), _limpio(texto).lower())


def _extraer_items_menu(foto: dict) -> list[dict]:
    """Obtiene los ítems del menú (con grupo, texto y estado habilitado) de forma compatible."""
    menu_aside = foto.get("menu_aside") or {}
    items_ia = menu_aside.get("items") or []
    if items_ia:
        return [
            {
                "texto": _limpio(it.get("texto")),
                "grupo": _limpio(it.get("grupo")) or None,
                "ruta_menu": _etiqueta_menu(it.get("grupo"), it.get("texto")),
                "deshabilitado": not bool(it.get("habilitado", True)),
            }
            for it in items_ia
            if _limpio(it.get("texto"))
        ]

    opciones = foto.get("opciones") or []
    if opciones:
        return [
            {
                "texto": _limpio(op.get("texto")),
                "grupo": _limpio(op.get("grupo")) or None,
                "ruta_menu": op.get("ruta_menu") or _etiqueta_menu(op.get("grupo"), op.get("texto")),
                "deshabilitado": bool(op.get("deshabilitado", False)),
            }
            for op in opciones
            if _limpio(op.get("texto"))
        ]

    return [
        {
            "texto": _limpio(linea),
            "grupo": None,
            "ruta_menu": _limpio(linea),
            "deshabilitado": False,
        }
        for linea in (foto.get("estructura_menu") or [])
        if _limpio(linea)
    ]


def _total_links_menu(foto: dict, items_menu: list[dict]) -> int:
    menu_aside = foto.get("menu_aside") or {}
    if isinstance(menu_aside.get("total_links_detectados"), int) and menu_aside.get("items"):
        return menu_aside["total_links_detectados"]
    return len(items_menu)


class Comparacion:
    def __init__(self, base: dict, otro: dict):
        self.base, self.otro = base, otro
        self.diferencias = []

    def _agregar(self, tipo, donde, esperado, obtenido, captura=None):
        self.diferencias.append({
            "tipo": tipo,
            "donde": donde,
            "esperado": _fmt(esperado),
            "obtenido": _fmt(obtenido),
            "captura": captura,
        })

    def ejecutar(self) -> list:
        self._comparar_menu()
        self._comparar_opciones()
        return self.diferencias

    # 1) Total de links, grupos/links y estados habilitado/deshabilitado del aside
    def _comparar_menu(self):
        items_b = _extraer_items_menu(self.base)
        items_o = _extraer_items_menu(self.otro)

        total_b = _total_links_menu(self.base, items_b)
        total_o = _total_links_menu(self.otro, items_o)
        if total_b != total_o:
            self._agregar(
                "Menú: distinta cantidad total de links",
                "Aside",
                f"{total_b} links",
                f"{total_o} links",
            )

        conteo_b = Counter(_clave_menu(it["grupo"], it["texto"]) for it in items_b)
        conteo_o = Counter(_clave_menu(it["grupo"], it["texto"]) for it in items_o)

        etiquetas_b = {_clave_menu(it["grupo"], it["texto"]): it["ruta_menu"] for it in items_b}
        etiquetas_o = {_clave_menu(it["grupo"], it["texto"]): it["ruta_menu"] for it in items_o}

        for clave in (conteo_b - conteo_o).elements():
            self._agregar("Menú: falta opción/link", "Aside", etiquetas_b[clave], "No aparece")

        for clave in (conteo_o - conteo_b).elements():
            self._agregar("Menú: opción/link de más", "Aside", "No aparece en test", etiquetas_o[clave])

        # Comparar estado habilitado/deshabilitado por (grupo, texto)
        estado_b = {
            _clave_menu(it["grupo"], it["texto"]): bool(it["deshabilitado"])
            for it in items_b
        }
        estado_o = {
            _clave_menu(it["grupo"], it["texto"]): bool(it["deshabilitado"])
            for it in items_o
        }

        etiqueta_estado = lambda d: "Deshabilitada" if d else "Habilitada"
        for clave in set(estado_b) & set(estado_o):
            if estado_b[clave] != estado_o[clave]:
                donde = etiquetas_b.get(clave) or etiquetas_o.get(clave) or clave[1]
                self._agregar(
                    "Menú: cambio de estado habilitado/deshabilitado",
                    f"Aside > {donde}",
                    etiqueta_estado(estado_b[clave]),
                    etiqueta_estado(estado_o[clave]),
                )

    # 2) Cada opción del menú lleva a la misma pantalla y tiene las mismas cards
    def _comparar_opciones(self):
        b = {
            _clave_menu(op.get("grupo"), op.get("texto", "")): op
            for op in self.base.get("opciones", [])
        }
        o = {
            _clave_menu(op.get("grupo"), op.get("texto", "")): op
            for op in self.otro.get("opciones", [])
        }

        for clave, ob in b.items():
            donde = ob.get("ruta_menu") or _etiqueta_menu(ob.get("grupo"), ob.get("texto", ""))
            if clave not in o:
                ruta_esp = ob.get("ruta") or "(sin ruta)"
                self._agregar("Opción sin link", donde, f"Link a {ruta_esp}", "No existe")
                continue
            self._comparar_opcion(ob, o[clave])

        for clave, oo in o.items():
            if clave not in b:
                donde = oo.get("ruta_menu") or _etiqueta_menu(oo.get("grupo"), oo.get("texto", ""))
                ruta_obt = oo.get("ruta") or "(sin ruta)"
                self._agregar("Opción de más", donde, "No existe en test", f"Link a {ruta_obt}")

    def _comparar_opcion(self, ob, oo):
        donde = ob.get("ruta_menu") or _etiqueta_menu(ob.get("grupo"), ob.get("texto", ""))
        if bool(ob.get("deshabilitado")) != bool(oo.get("deshabilitado")):
            est = lambda d: "Deshabilitada" if d else "Habilitada"
            self._agregar(
                "Opción habilitada/deshabilitada",
                donde,
                est(bool(ob.get("deshabilitado"))),
                est(bool(oo.get("deshabilitado"))),
            )
        if oo.get("error_recorrido"):
            self._agregar("No se pudo recorrer", donde, "Se puede abrir", oo["error_recorrido"])
            return
        if ob.get("pantalla") and oo.get("pantalla"):
            self._comparar_pantalla(donde, ob["pantalla"], oo["pantalla"])
        self._comparar_cards(donde, ob.get("cards", []), oo.get("cards", []))

    def _comparar_pantalla(self, donde, pb, po):
        cap = po.get("captura")
        if po.get("estado") == "ERROR":
            self._agregar(
                "Pantalla con error",
                donde,
                "Carga sin errores",
                "; ".join(po.get("errores", [])),
                cap,
            )
            return
        for campo, nombre in CAMPOS_PANTALLA:
            if pb.get(campo) != po.get(campo):
                self._agregar(f"Distinto: {nombre}", donde, pb.get(campo), po.get(campo), cap)

    def _comparar_cards(self, donde, cb, co):
        b = {c["titulo"]: c for c in cb}
        o = {c["titulo"]: c for c in co}
        for titulo, card_b in b.items():
            lugar = f"{donde} > card '{titulo}'"
            if titulo not in o:
                self._agregar("Falta card", donde, titulo, "No aparece")
                continue
            card_o = o[titulo]
            if card_b.get("descripcion") != card_o.get("descripcion"):
                self._agregar(
                    "Distinto: descripción de card",
                    lugar,
                    card_b.get("descripcion"),
                    card_o.get("descripcion"),
                )
            if card_b.get("posicion") != card_o.get("posicion"):
                self._agregar(
                    "Distinto: orden de card",
                    lugar,
                    f"Posición {card_b.get('posicion')}",
                    f"Posición {card_o.get('posicion')}",
                )
            if card_b.get("destino") and card_o.get("destino"):
                self._comparar_pantalla(f"{lugar} (pantalla destino)", card_b["destino"], card_o["destino"])
        for titulo in o:
            if titulo not in b:
                self._agregar("Card de más", donde, "No existe en test", titulo)


def errores_propios(foto: dict) -> list:
    """Errores del ambiente base en sí mismo (para revisar test antes de usarlo de referencia)."""
    problemas = []
    for op in foto.get("opciones", []):
        donde = op.get("ruta_menu") or _etiqueta_menu(op.get("grupo"), op.get("texto", ""))
        if op.get("error_recorrido"):
            problemas.append({"donde": donde, "error": op["error_recorrido"]})
        if op.get("pantalla") and op["pantalla"].get("estado") == "ERROR":
            problemas.append({"donde": donde, "error": "; ".join(op["pantalla"].get("errores", []))})
        for c in op.get("cards", []):
            dest = c.get("destino")
            if dest and dest.get("estado") == "ERROR":
                problemas.append({
                    "donde": f"{donde} > card '{c['titulo']}'",
                    "error": "; ".join(dest.get("errores", [])),
                })
    return problemas