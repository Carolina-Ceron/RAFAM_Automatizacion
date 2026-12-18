"""
"Foto" de qué hay en cada ambiente comparado con test.

Que algo no esté NO es un error: los ambientes habilitan funcionalidades de a poco.
Cada funcionalidad de test queda, en cada ambiente, en uno de estos estados:
  disponible     se ve habilitada y abre su pantalla
  deshabilitada  se ve, pero en gris
  no_esta        no aparece
  revisar        se ve habilitada pero no abre bien
  sin_abrir      se ve habilitada, pero por seguridad no se entra (ej. "Agregar ...")
"""
from html import escape
from pathlib import Path

from .comparador import Comparacion, _emparejar, _etiqueta_menu, _limpio, _ruta_destino, _texto_cartel

ESTADOS = {
    "disponible": ("✓", "Disponible"),
    "deshabilitada": ("–", "Deshabilitada"),
    "no_esta": ("", "No está"),
    "revisar": ("!", "Revisar"),
    "sin_abrir": ("✓*", "Disponible, no se abrió por seguridad"),
}
PRESENTES = ("disponible", "sin_abrir")


def _estado(x: dict, pantalla: dict | None) -> tuple[str, str]:
    """(estado, motivo) de una card directa, un link de card o una opción del menú."""
    if x.get("deshabilitado") or x.get("estado") == "deshabilitada":
        return "deshabilitada", ""
    if x.get("estado") == "dudosa" and not x.get("tiene_info"):
        return "deshabilitada", ""          # gris, pero sin el ícono (i)
    if x.get("no_se_abre") or any("AccionProhibida" in e for e in (pantalla or {}).get("errores", [])):
        return "sin_abrir", ""
    if x.get("error_recorrido"):
        return "revisar", x["error_recorrido"]
    if pantalla and pantalla.get("estado") == "ERROR":
        return "revisar", "; ".join(pantalla.get("errores", []))
    if pantalla and pantalla.get("cartel"):
        return "revisar", _texto_cartel(pantalla)
    return "disponible", ""


def _hojas(op: dict) -> list[dict]:
    """Funcionalidades de una opción del menú: sus cards directas y los links de las demás.
    Si la pantalla no tiene cards, la funcionalidad es la opción misma."""
    if op.get("tipo") == "grupo" and not op.get("deshabilitado"):
        return []
    if not op.get("cards"):
        if not op.get("ruta") and not op.get("deshabilitado"):
            return []                        # título de grupo
        estado, motivo = _estado(op, op.get("pantalla"))
        return [{"card": "", "link": "", "estado": estado, "motivo": motivo}]
    hojas = []
    for c in op["cards"]:
        if not c.get("opciones"):
            estado, motivo = _estado(c, c.get("destino"))
            hojas.append({"card": c["titulo"], "link": "", "estado": estado, "motivo": motivo})
        for l in c.get("opciones", []):
            estado, motivo = _estado(l, l.get("destino"))
            hojas.append({"card": c["titulo"], "link": l["texto"], "estado": estado, "motivo": motivo})
    return hojas


def filas_base(base: dict) -> list[dict]:
    filas = []
    for op in base["opciones"]:
        for h in _hojas(op):
            filas.append({**h, "modulo": _limpio(op.get("grupo")) or _limpio(op["texto"]),
                          "pantalla": _limpio(op["texto"]) if op.get("grupo") else "",
                          "clave": (id(op), h["card"], h["link"])})
    return filas


def cobertura(base: dict, foto: dict) -> tuple[dict, list[str]]:
    """Devuelve ({clave de fila: (estado, motivo)}, [lo que está acá y no en test])."""
    ops_b, ops_o = base["opciones"], foto["opciones"]
    nuevos = Comparacion(base, foto)._grupos_renombrados(ops_b, ops_o)
    nombre = lambda t: nuevos.get(_limpio(t), _limpio(t))

    def por_nombre(op):
        g, t = _limpio(op.get("grupo")), _limpio(op["texto"])
        return (nombre(g), t) if g else ("", nombre(t))

    estados, de_mas = {}, []
    pares, _, sobran = _emparejar(ops_b, ops_o, por_nombre, lambda o: o.get("ruta"))
    de_mas += [_etiqueta_menu(o) for o in sobran]
    for b, o in pares:
        donde = _etiqueta_menu(b)
        if b.get("cards") and (o.get("pantalla") or {}).get("estado") == "ERROR":
            # La pantalla falló: lo que no se vea adentro es "Revisar", nunca "No está".
            motivo = "No se pudo ver: " + "; ".join(o["pantalla"].get("errores", []))
            for hb in _hojas(b):
                estados[(id(b), hb["card"], hb["link"])] = ("revisar", motivo)
        if not b.get("cards") or not o.get("cards"):
            for hb in _hojas(b):
                if not b.get("cards"):
                    ho = {"estado": _estado(o, o.get("pantalla"))}
                    estados[(id(b), "", "")] = ho["estado"]
                elif o.get("deshabilitado"):
                    estados[(id(b), hb["card"], hb["link"])] = ("deshabilitada", "")
                elif o.get("error_recorrido"):
                    estados[(id(b), hb["card"], hb["link"])] = ("revisar", o["error_recorrido"])
            de_mas += [f"{donde} > {c['titulo']}" for c in o.get("cards", [])]
            continue
        cards, _, cards_de_mas = _emparejar(
            b["cards"], o["cards"], lambda c: c["titulo"], _ruta_destino, lambda c: c.get("descripcion"))
        de_mas += [f"{donde} > {c['titulo']}" for c in cards_de_mas]
        for cb, co in cards:
            if not cb.get("opciones"):
                estados[(id(b), cb["titulo"], "")] = _estado(co, co.get("destino"))
            links, _, links_de_mas = _emparejar(
                cb.get("opciones", []), co.get("opciones", []), lambda l: l["texto"], _ruta_destino)
            de_mas += [f"{donde} > {cb['titulo']} > {l['texto']}" for l in links_de_mas]
            for lb, lo in links:
                estados[(id(b), cb["titulo"], lb["texto"])] = _estado(lo, lo.get("destino"))
    return estados, de_mas


ESTILO = """
*{box-sizing:border-box} body{font:14px/1.45 'Segoe UI',Arial,sans-serif;margin:0;color:#1f2933;background:#fff}
main{padding:24px} h1{font-size:24px;margin:0} h2{font-size:18px;margin:32px 0 8px} .sub{color:#52606d;margin:4px 0 16px}
table{border-collapse:separate;border-spacing:0} th,td{padding:6px 10px;border-bottom:1px solid #e4e7eb;text-align:left;vertical-align:top}
th{background:#12416f;color:#fff;font-weight:600} .num{text-align:right;font-variant-numeric:tabular-nums}
.barra{width:140px;height:8px;background:#e4e7eb;border-radius:4px;overflow:hidden;display:inline-block;vertical-align:middle;margin-right:8px}
.barra i{display:block;height:100%;background:#2f855a}
.filtros{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin:8px 0 12px}
select,input[type=search]{font:inherit;padding:6px 8px;border:1px solid #9aa5b1;border-radius:6px;background:#fff}
.leyenda span{margin-right:14px;white-space:nowrap} .marca{display:inline-block;min-width:22px;text-align:center;border-radius:4px;font-weight:700}
.disponible,.sin_abrir{background:#d5f0e0;color:#1c5b3c} .deshabilitada{background:#e4e7eb;color:#52606d} .revisar{background:#ffe3c2;color:#8a3b00}
.no_esta{background:#fff;color:#52606d;box-shadow:inset 0 0 0 1px #cbd2d9}
.matriz{overflow:auto;max-height:80vh;border:1px solid #cbd2d9;border-radius:6px} .matriz th{position:sticky;top:0;z-index:2}
.matriz td:first-child,.matriz th:first-child{position:sticky;left:0;min-width:340px;max-width:460px} .matriz td:first-child{background:#fff;z-index:1}
.matriz th:first-child{z-index:3} .matriz .c{text-align:center;min-width:72px} .matriz tr.mod td{background:#e8eef4;font-weight:700}
.camino{color:#52606d;font-size:12px;display:block} [hidden]{display:none}
"""

SCRIPT = """
const m=document.getElementById('modulo'),v=document.getElementById('ver'),b=document.getElementById('buscar'),n=document.getElementById('cuantas');
const filas=[...document.querySelectorAll('tr.f')],mods=[...document.querySelectorAll('tr.mod')];
const llano=t=>t.normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').toLowerCase();
function filtrar(){const q=llano(b.value.trim());let k=0;const vivos=new Set();
 for(const f of filas){const s=(!m.value||f.dataset.m===m.value)&&(!v.value||f.dataset.e.split(' ').includes(v.value))&&(!q||llano(f.dataset.t).includes(q));
  f.hidden=!s;if(s){k++;vivos.add(f.dataset.m)}}
 for(const g of mods)g.hidden=!vivos.has(g.dataset.m);n.textContent=k+' de '+filas.length+' funcionalidades'}
for(const x of [m,v,b])x.addEventListener('input',filtrar);filtrar();
"""


def _marca(estado, motivo=""):
    simbolo, texto = ESTADOS[estado]
    ayuda = f"{texto}: {motivo}" if motivo else texto
    return f"<span class='marca {estado}' title='{escape(ayuda, quote=True)}' aria-label='{texto}'>{simbolo or '&nbsp;'}</span>"


def generar_foto(archivo: Path, base: dict, fotos: dict, caidos: dict | None = None):
    """fotos: {ambiente: foto}. caidos: {ambiente: motivo} de los que no se pudieron recorrer."""
    filas = filas_base(base)
    datos = {amb: cobertura(base, f) for amb, f in fotos.items()}
    nombre_base = base["ambiente"]
    disponibles = [f for f in filas if f["estado"] in PRESENTES]
    ver = lambda amb, f: datos[amb][0].get(f["clave"], ("no_esta", ""))

    h = [f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Foto de ambientes RAFAM</title><style>{ESTILO}</style></head><body><main>",
         "<h1>Foto de ambientes RAFAM</h1>",
         f"<p class='sub'>Qué hay en cada ambiente comparado con <b>{escape(nombre_base)}</b> "
         f"({len(disponibles)} funcionalidades disponibles, recorrido del {escape(base['fecha'].replace('T', ' ')[:16])}). "
         "Que algo no esté no es un error: puede no haberse habilitado todavía.</p>"]

    h.append("<h2>Resumen</h2><table><tr><th>Ambiente</th><th>De lo disponible en "
             f"{escape(nombre_base)}, ya está</th><th class='num'>Deshabilitado</th><th class='num'>No está</th>"
             "<th class='num'>Revisar</th><th class='num'>Tiene más que "
             f"{escape(nombre_base)}</th><th>Recorrido</th></tr>")
    for amb, f in fotos.items():
        cuenta = {e: sum(ver(amb, x)[0] == e for x in disponibles) for e in ESTADOS}
        hay = sum(cuenta[e] for e in PRESENTES)
        pct = round(100 * hay / len(disponibles)) if disponibles else 0
        revisar = sum(ver(amb, x)[0] == "revisar" for x in filas)
        adelantado = sum(x["estado"] not in PRESENTES and ver(amb, x)[0] in PRESENTES for x in filas) + len(datos[amb][1])
        h.append(f"<tr><td><b>{escape(amb)}</b></td><td><span class='barra'><i style='width:{pct}%'></i></span>"
                 f"{hay} de {len(disponibles)} ({pct}%)</td><td class='num'>{cuenta['deshabilitada']}</td>"
                 f"<td class='num'>{cuenta['no_esta']}</td><td class='num'>{revisar}</td><td class='num'>{adelantado}</td>"
                 f"<td>{escape(f['fecha'].replace('T', ' ')[:16])}</td></tr>")
    for amb, motivo in (caidos or {}).items():
        h.append(f"<tr><td><b>{escape(amb)}</b></td><td colspan='6'>No se pudo recorrer: {escape(motivo)}</td></tr>")
    h.append("</table>")

    modulos = list(dict.fromkeys(f["modulo"] for f in filas))
    h.append("<h2>Funcionalidad por funcionalidad</h2><div class='filtros'>"
             "<label>Módulo <select id='modulo'><option value=''>Todos</option>"
             + "".join(f"<option>{escape(m)}</option>" for m in modulos)
             + "</select></label><label>Mostrar <select id='ver'><option value=''>Todo</option>"
             "<option value='no_esta'>Lo que no está en algún ambiente</option>"
             "<option value='deshabilitada'>Lo deshabilitado en algún ambiente</option>"
             "<option value='revisar'>Lo que hay que revisar</option></select></label>"
             "<label>Buscar <input type='search' id='buscar'></label><span id='cuantas'></span></div>"
             "<p class='leyenda'>" + "".join(f"<span>{_marca(e)} {t}</span>" for e, (_, t) in ESTADOS.items()) + "</p>")
    h.append("<div class='matriz'><table><tr><th>Funcionalidad</th>"
             f"<th class='c'>{escape(nombre_base)}</th>" + "".join(f"<th class='c'>{escape(a)}</th>" for a in fotos) + "</tr>")
    anterior = None
    for f in filas:
        if f["modulo"] != anterior:
            anterior = f["modulo"]
            h.append(f"<tr class='mod' data-m='{escape(anterior, quote=True)}'><td>{escape(anterior)}</td>"
                     + "<td></td>" * (len(fotos) + 1) + "</tr>")
        partes = [p for p in (f["pantalla"], f["card"], f["link"]) if p] or [f["modulo"]]
        celdas = [ver(a, f) for a in fotos]
        camino = f"<span class='camino'>{escape(' > '.join(partes[:-1]))}</span>" if partes[:-1] else ""
        h.append(f"<tr class='f' data-m='{escape(f['modulo'], quote=True)}' data-e='{' '.join({c[0] for c in celdas})}' "
                 f"data-t='{escape(' '.join([f['modulo'], *partes]), quote=True)}'><td>{camino}{escape(partes[-1])}</td>"
                 f"<td class='c'>{_marca(f['estado'], f['motivo'])}</td>"
                 + "".join(f"<td class='c'>{_marca(*c)}</td>" for c in celdas) + "</tr>")
    h.append("</table></div>")

    a_revisar = [(a, f, ver(a, f)[1]) for a in fotos for f in filas if ver(a, f)[0] == "revisar"]
    if a_revisar:
        h.append("<h2>Para revisar</h2><p class='sub'>Se ven habilitadas, pero no abrieron bien.</p>"
                 "<table><tr><th>Ambiente</th><th>Funcionalidad</th><th>Qué pasó</th></tr>")
        for a, f, motivo in a_revisar:
            camino = " > ".join(p for p in (f["modulo"], f["pantalla"], f["card"], f["link"]) if p)
            h.append(f"<tr><td>{escape(a)}</td><td>{escape(camino)}</td><td>{escape(motivo)}</td></tr>")
        h.append("</table>")
    extras = [(a, x) for a in fotos for x in datos[a][1]]
    if extras:
        h.append(f"<h2>Está en el ambiente y no existe en {escape(nombre_base)}</h2><table><tr><th>Ambiente</th><th>Qué es</th></tr>")
        h += [f"<tr><td>{escape(a)}</td><td>{escape(x)}</td></tr>" for a, x in extras]
        h.append("</table>")
    h.append(f"</main><script>{SCRIPT}</script></body></html>")
    archivo.write_text("\n".join(h), encoding="utf-8")
