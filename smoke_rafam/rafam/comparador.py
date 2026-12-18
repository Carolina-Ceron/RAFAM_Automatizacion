"""
Compara la foto de un ambiente contra la foto del ambiente base (test).
Devuelve una lista de diferencias, cada una con el formato de un ticket:
  dónde, qué se esperaba (lo de test) y qué se obtuvo (lo del ambiente).

Cada problema se informa una sola vez. Si algo cambió de nombre pero lleva a la misma
pantalla, se informa como "nombre distinto" y no como "falta una" + "sobra otra".
"""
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


def _texto_cartel(pantalla: dict) -> str:
    if not pantalla.get("cartel"):
        return "Sin cartel de error"
    aviso = " (puede ser por un pedido que cortó el candado, no por RAFAM)" if pantalla.get("cartel_por_candado") else ""
    return f"Cartel: {pantalla['cartel']}{aviso}"


def _valor(pantalla: dict, campo: str):
    """Lo que se compara. El saludo de Inicio ("Hola, usuario") cambia según quién entró: no es una diferencia."""
    v = pantalla.get(campo)
    if campo == "titulo" and pantalla.get("ruta") == "/" and re.match(r"Hola,\s*\S", v or ""):
        return "Hola, (usuario)"
    return v


def _etiqueta_menu(op: dict) -> str:
    g, t = _limpio(op.get("grupo")), _limpio(op.get("texto"))
    return f"{g} > {t}" if g else t


def _estado_menu(op: dict) -> str:
    return "Deshabilitada" if op.get("deshabilitado") else "Habilitada"


def _ruta_destino(x: dict) -> str:
    return (x.get("destino") or {}).get("ruta") or ""


def _estado_visto(x: dict) -> str:
    """Estado de una card o link. Aclara si se ve habilitado pero al hacer clic no abre bien."""
    destino = x.get("destino") or {}
    if destino.get("estado") == "ERROR":
        return f"{x.get('estado')}, pero no abre bien: {'; '.join(destino.get('errores', []))}"
    return x.get("estado") or ""


def _emparejar(base: list, otro: list, *claves) -> tuple[list, list, list]:
    """Une cada elemento de base con el suyo en otro. Prueba las claves en orden: primero
    el nombre y, con los que quedan sueltos, las siguientes (ej. a qué pantalla llevan).
    Devuelve (pares, faltan, sobran). Soporta nombres repetidos."""
    faltan, sobran, pares = list(base), list(otro), []
    for clave in claves:
        for b in list(faltan):
            valor = clave(b)
            if not valor:
                continue
            o = next((x for x in sobran if clave(x) == valor), None)
            if o is not None:
                pares.append((b, o))
                faltan = [x for x in faltan if x is not b]
                sobran = [x for x in sobran if x is not o]
    orden = {id(x): i for i, x in enumerate(base)}
    pares.sort(key=lambda p: orden[id(p[0])])
    return pares, faltan, sobran


def _mismo_orden(pares: list, otro: list) -> bool:
    lugar = {id(x): i for i, x in enumerate(otro)}
    posiciones = [lugar[id(o)] for _, o in pares]
    return posiciones == sorted(posiciones)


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
        return self.diferencias

    # ---------- 1) aside: nombres, grupos, estados y orden ----------
    def _grupos_renombrados(self, ops_b: list, ops_o: list) -> dict:
        """{nombre del grupo en otro: nombre en base} para los grupos que cambiaron de nombre.
        Se reconocen porque adentro tienen al menos la mitad de los mismos links."""
        def links_por_grupo(ops):
            grupos = {}
            for op in ops:
                if op.get("grupo"):
                    grupos.setdefault(_limpio(op["grupo"]), set()).add(op.get("ruta") or _limpio(op["texto"]))
            return grupos

        gb, go = links_por_grupo(ops_b), links_por_grupo(ops_o)
        nuevos = {}
        for nombre_b in [g for g in gb if g not in go]:
            for nombre_o in [g for g in go if g not in gb and g not in nuevos]:
                if len(gb[nombre_b] & go[nombre_o]) * 2 >= len(gb[nombre_b]):
                    nuevos[nombre_o] = nombre_b
                    break
        return nuevos

    def _comparar_menu(self):
        ops_b = [o for o in self.base.get("opciones", []) if _limpio(o.get("texto"))]
        ops_o = [o for o in self.otro.get("opciones", []) if _limpio(o.get("texto"))]
        renombrados = self._grupos_renombrados(ops_b, ops_o)
        nombre_base = lambda t: renombrados.get(_limpio(t), _limpio(t))

        def por_nombre(op):
            grupo, texto = _limpio(op.get("grupo")), _limpio(op["texto"])
            return (nombre_base(grupo), texto) if grupo else ("", nombre_base(texto))

        pares, faltan, sobran = _emparejar(ops_b, ops_o, por_nombre, lambda op: op.get("ruta"))
        cantidades = f"{len(ops_o)} opciones en total; test tiene {len(ops_b)}"
        for op in faltan:
            self._agregar("Menú: falta opción", "Aside", _etiqueta_menu(op), f"No aparece ({cantidades})")
        for op in sobran:
            self._agregar("Menú: opción de más", "Aside", "No existe en test", f"{_etiqueta_menu(op)} ({cantidades})")
        if not _mismo_orden(pares, ops_o):
            en_otro = {id(b): o for b, o in pares}
            lugar = {id(o): i for i, o in enumerate(ops_o)}
            por_orden = sorted((b for b, _ in pares), key=lambda b: lugar[id(en_otro[id(b)])])
            self._agregar("Menú: distinto orden", "Aside",
                          ", ".join(_etiqueta_menu(b) for b, _ in pares),
                          ", ".join(_etiqueta_menu(b) for b in por_orden))
        for b, o in pares:
            self._comparar_opcion(b, o, nombre_base)

    def _comparar_opcion(self, ob, oo, nombre_base):
        donde = _etiqueta_menu(ob)
        if _limpio(ob["texto"]) != _limpio(oo["texto"]):
            self._agregar("Menú: nombre distinto", f"Aside > {donde}", ob["texto"], oo["texto"])
        if _limpio(ob.get("grupo")) != nombre_base(oo.get("grupo")):
            self._agregar("Menú: está en otro grupo", f"Aside > {donde}", ob.get("grupo"), oo.get("grupo"))
        if _estado_menu(ob) != _estado_menu(oo):
            self._agregar("Menú: distinto estado", f"Aside > {donde}", _estado_menu(ob), _estado_menu(oo))
            return
        if oo.get("error_recorrido"):
            self._agregar("No se pudo recorrer", donde, "Se puede abrir", oo["error_recorrido"])
            return
        if bool(ob.get("ruta")) != bool(oo.get("ruta")):
            self._agregar("Menú: distinto link", f"Aside > {donde}", ob.get("ruta") or "Sin link",
                          oo.get("ruta") or "Sin link")
            return
        if ob.get("pantalla") and oo.get("pantalla"):
            self._comparar_pantalla(donde, ob["pantalla"], oo["pantalla"])
        fallo = lambda op: (op.get("pantalla") or {}).get("estado") == "ERROR" and not op.get("cards")
        if fallo(ob) or fallo(oo):
            return      # la pantalla no se pudo ver: no se puede decir que falten o sobren cards
        captura = (oo.get("pantalla") or {}).get("captura")
        self._comparar_cards(donde, ob.get("cards", []), oo.get("cards", []), captura)

    # ---------- 2) pantallas ----------
    def _comparar_pantalla(self, donde, pb, po):
        cap = po.get("captura")
        if po.get("estado") == "ERROR":
            self._agregar("Pantalla con error", donde, "Carga sin errores", "; ".join(po.get("errores", [])), cap)
            return
        # Un cartel de error es el resultado de esa pantalla: si test muestra el mismo, no es una diferencia.
        if (pb.get("cartel") or "") != (po.get("cartel") or ""):
            self._agregar("Distinto: Cartel de error", donde, _texto_cartel(pb), _texto_cartel(po), cap)
        for campo, nombre in CAMPOS_PANTALLA:
            if _valor(pb, campo) != _valor(po, campo):
                self._agregar(f"Distinto: {nombre}", donde, pb.get(campo), po.get(campo), cap)

    # ---------- 3) cards y sus links ----------
    def _comparar_cards(self, donde, cb, co, captura):
        pares, faltan, sobran = _emparejar(
            cb, co, lambda c: c["titulo"], _ruta_destino, lambda c: c.get("descripcion"))
        self._faltan_y_sobran("card", donde, "titulo", cb, co, pares, faltan, sobran, captura)
        for b, o in pares:
            lugar = f"{donde} > card '{b['titulo']}'"
            if b["titulo"] != o["titulo"]:
                self._agregar("Card: título distinto", lugar, b["titulo"], o["titulo"], captura)
            if b.get("descripcion") != o.get("descripcion"):
                self._agregar("Card: descripción distinta", lugar, b.get("descripcion"), o.get("descripcion"), captura)
            if b.get("estado") != o.get("estado"):
                self._agregar("Card: distinto estado", lugar, _estado_visto(b), _estado_visto(o), captura)
            elif b.get("estado") == "deshabilitada" and b.get("tiene_info") != o.get("tiene_info"):
                ver = lambda c: "Con ícono (i)" if c.get("tiene_info") else "Sin ícono (i)"
                self._agregar("Card deshabilitada: distinto ícono", lugar, ver(b), ver(o), captura)
            if b.get("destino") and o.get("destino"):
                self._comparar_pantalla(f"{lugar} (pantalla destino)", b["destino"], o["destino"])
            # Si la card cambió de estado, sus links cambian con ella: ya quedó informado.
            mismo_estado = b.get("estado") == o.get("estado")
            self._comparar_links(lugar, b.get("opciones", []), o.get("opciones", []), captura, mismo_estado)

    def _comparar_links(self, lugar_card, lb, lo, captura, comparar_estado):
        pares, faltan, sobran = _emparejar(lb, lo, lambda x: x["texto"], _ruta_destino)
        self._faltan_y_sobran("link", lugar_card, "texto", lb, lo, pares, faltan, sobran, captura)
        for b, o in pares:
            lugar = f"{lugar_card} > '{b['texto']}'"
            if b["texto"] != o["texto"]:
                self._agregar("Link de card: nombre distinto", lugar, b["texto"], o["texto"], captura)
            if comparar_estado and b.get("estado") != o.get("estado"):
                self._agregar("Link de card: distinto estado", lugar, _estado_visto(b), _estado_visto(o), captura)
            if b.get("destino") and o.get("destino"):
                self._comparar_pantalla(f"{lugar} (pantalla destino)", b["destino"], o["destino"])

    def _faltan_y_sobran(self, que, donde, nombre, base, otro, pares, faltan, sobran, captura):
        cantidades = f"{len(otro)} en total; test tiene {len(base)}"
        for x in faltan:
            self._agregar(f"Falta {que}", donde, x[nombre], f"No aparece ({cantidades})", captura)
        for x in sobran:
            self._agregar(f"{que.capitalize()} de más", donde, "No existe en test", f"{x[nombre]} ({cantidades})", captura)
        if not _mismo_orden(pares, otro):
            lugar = {id(o): i for i, o in enumerate(otro)}
            por_orden = sorted(pares, key=lambda p: lugar[id(p[1])])
            self._agregar(f"Distinto orden ({que}s)", donde, ", ".join(b[nombre] for b, _ in pares),
                          ", ".join(o[nombre] for _, o in por_orden), captura)


def carteles(foto: dict) -> list:
    """Pantallas que muestran un cartel de error. No impiden usar la foto como referencia."""
    encontrados = []
    for op in foto.get("opciones", []):
        donde = _etiqueta_menu(op)
        vistas = [(donde, op.get("pantalla"))]
        for c in op.get("cards", []):
            lugar = f"{donde} > card '{c['titulo']}'"
            vistas.append((lugar, c.get("destino")))
            vistas += [(f"{lugar} > '{x['texto']}'", x.get("destino")) for x in c.get("opciones", [])]
        encontrados += [{"donde": d, "error": _texto_cartel(p)} for d, p in vistas if p and p.get("cartel")]
    return encontrados


def errores_propios(foto: dict) -> list:
    """Errores del ambiente base en sí mismo (para revisar test antes de usarlo de referencia)."""
    problemas = []

    def revisar(donde, pantalla):
        if pantalla and pantalla.get("estado") == "ERROR":
            problemas.append({"donde": donde, "error": "; ".join(pantalla.get("errores", []))})

    for op in foto.get("opciones", []):
        donde = _etiqueta_menu(op)
        if op.get("error_recorrido"):
            problemas.append({"donde": donde, "error": op["error_recorrido"]})
        revisar(donde, op.get("pantalla"))
        for c in op.get("cards", []):
            lugar = f"{donde} > card '{c['titulo']}'"
            if c.get("estado") == "dudosa":
                problemas.append({"donde": lugar, "error": "Estado dudoso: revisar a mano"})
            revisar(lugar, c.get("destino"))
            for link in c.get("opciones", []):
                revisar(f"{lugar} > '{link['texto']}'", link.get("destino"))
    return problemas
