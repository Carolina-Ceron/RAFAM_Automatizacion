"""
Compara la foto de un ambiente contra la foto del ambiente base (test).
Devuelve una lista de diferencias, cada una con el formato de un ticket:
  dónde, qué se esperaba (lo de test) y qué se obtuvo (lo del ambiente).
"""
from collections import Counter

CAMPOS_PANTALLA = [("titulo", "Título de la pantalla"),
                   ("breadcrumb", "Breadcrumb"),
                   ("ruta", "Ruta (URL sin dominio)")]


def _fmt(v):
    if isinstance(v, list):
        return " > ".join(v) if v else "(vacío)"
    return v if v not in (None, "") else "(vacío)"


class Comparacion:
    def __init__(self, base: dict, otro: dict):
        self.base, self.otro = base, otro
        self.diferencias = []

    def _agregar(self, tipo, donde, esperado, obtenido, captura=None):
        self.diferencias.append({"tipo": tipo, "donde": donde, "esperado": _fmt(esperado),
                                 "obtenido": _fmt(obtenido), "captura": captura})

    def ejecutar(self) -> list:
        self._comparar_menu()
        self._comparar_opciones()
        return self.diferencias

    # 1) El aside tiene los mismos renglones (grupos y opciones)
    def _comparar_menu(self):
        b, o = Counter(self.base["estructura_menu"]), Counter(self.otro["estructura_menu"])
        for texto in (b - o).elements():
            self._agregar("Menú: falta opción", "Aside", texto, "No aparece")
        for texto in (o - b).elements():
            self._agregar("Menú: opción de más", "Aside", "No aparece en test", texto)

    # 2) Cada opción del menú lleva a la misma pantalla y tiene las mismas cards
    def _comparar_opciones(self):
        b = {op["ruta"]: op for op in self.base["opciones"]}
        o = {op["ruta"]: op for op in self.otro["opciones"]}
        for ruta, ob in b.items():
            if ruta not in o:
                self._agregar("Opción sin link", ob["texto"], f"Link a {ruta}", "No existe")
                continue
            self._comparar_opcion(ob, o[ruta])
        for ruta, oo in o.items():
            if ruta not in b:
                self._agregar("Opción de más", oo["texto"], "No existe en test", f"Link a {ruta}")

    def _comparar_opcion(self, ob, oo):
        donde = ob["texto"]
        if ob["deshabilitado"] != oo["deshabilitado"]:
            est = lambda d: "Deshabilitada" if d else "Habilitada"
            self._agregar("Opción habilitada/deshabilitada", donde, est(ob["deshabilitado"]), est(oo["deshabilitado"]))
        if oo.get("error_recorrido"):
            self._agregar("No se pudo recorrer", donde, "Se puede abrir", oo["error_recorrido"])
            return
        if ob["pantalla"] and oo["pantalla"]:
            self._comparar_pantalla(donde, ob["pantalla"], oo["pantalla"])
        self._comparar_cards(donde, ob["cards"], oo["cards"])

    def _comparar_pantalla(self, donde, pb, po):
        cap = po.get("captura")
        if po["estado"] == "ERROR":
            self._agregar("Pantalla con error", donde, "Carga sin errores", "; ".join(po["errores"]), cap)
            return  # si no cargó, el resto de las diferencias son consecuencia de lo mismo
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
            if card_b["descripcion"] != card_o["descripcion"]:
                self._agregar("Distinto: descripción de card", lugar, card_b["descripcion"], card_o["descripcion"])
            if card_b["posicion"] != card_o["posicion"]:
                self._agregar("Distinto: orden de card", lugar, f"Posición {card_b['posicion']}", f"Posición {card_o['posicion']}")
            self._comparar_pantalla(f"{lugar} (pantalla destino)", card_b["destino"], card_o["destino"])
        for titulo in o:
            if titulo not in b:
                self._agregar("Card de más", donde, "No existe en test", titulo)


def errores_propios(foto: dict) -> list:
    """Errores del ambiente base en sí mismo (para revisar test antes de usarlo de referencia)."""
    problemas = []
    for op in foto["opciones"]:
        if op.get("error_recorrido"):
            problemas.append({"donde": op["texto"], "error": op["error_recorrido"]})
        if op["pantalla"] and op["pantalla"]["estado"] == "ERROR":
            problemas.append({"donde": op["texto"], "error": "; ".join(op["pantalla"]["errores"])})
        for c in op["cards"]:
            if c["destino"]["estado"] == "ERROR":
                problemas.append({"donde": f"{op['texto']} > card '{c['titulo']}'",
                                  "error": "; ".join(c["destino"]["errores"])})
    return problemas
