"""
Un solo reporte con todo: resumen, aclaraciones, atención, la tabla de funcionalidades y, adentro de
cada fila, el detalle de sus diferencias (esperado / obtenido / captura).

Las aclaraciones son opcionales: si en la carpeta de la corrida hay un aclaraciones.json se agregan,
y si no hay (o está mal escrito) el reporte sale igual, sin esa parte.
"""
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import quote

from .cobertura import ESTADOS, ESTILO, PRESENTES, _marca, cobertura, filas_base
from .comparador import _etiqueta_menu, _limpio

TIPOS_DE_ACLARACION = {          # en el orden en que se muestran
    "posible_bug": "Posible bug",
    "para_consultar": "Para consultar",
    "para_tener_en_cuenta": "Para tener en cuenta",
    "no_es_diferencia": "No es una diferencia",
}

ESTILO_EXTRA = """
.ver{white-space:nowrap} .resumen{overflow-x:auto}
.aviso{background:#fff4e5;border-left:4px solid #b25e09;padding:10px 14px;margin:12px 0;max-width:1000px}
.freno{background:#fde8e8;border-left-color:#b42318}
.acl{border:1px solid #cbd2d9;border-radius:6px;padding:10px 14px;margin:8px 0;max-width:1000px} .acl p{margin:4px 0} .acl ul{margin:4px 0;padding-left:20px}
.tipo{display:inline-block;border-radius:4px;padding:1px 8px;font-size:12px;font-weight:700;background:#e4e7eb;color:#3e4c59;margin-right:8px}
.posible_bug{background:#fde8e8;color:#9b1c1c} .para_consultar{background:#ffe3c2;color:#8a3b00}
.con-dif{outline:2px solid #b25e09;outline-offset:1px}
.abrir{font:inherit;text-align:left;background:none;border:0;padding:0;color:#12416f;cursor:pointer;font-weight:600}
.abrir:before{content:'\\25B8';display:inline-block;width:16px} .abrir[aria-expanded=true]:before{content:'\\25BE'}
.matriz tr.d>td{position:static;max-width:none;background:#f8fafc;padding:8px 16px 12px 26px}
.dif{border-left:3px solid #b25e09;padding:4px 12px;margin:8px 0;max-width:900px} .dif p{margin:2px 0} .dif b.r{display:inline-block;min-width:150px;font-weight:600;color:#52606d}
"""

SCRIPT = """
const m=document.getElementById('modulo'),v=document.getElementById('ver'),b=document.getElementById('buscar'),n=document.getElementById('cuantas'),todos=document.getElementById('todos');
const filas=[...document.querySelectorAll('tr.f')],mods=[...document.querySelectorAll('tr.mod')];
const llano=t=>t.normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').toLowerCase();
const boton=f=>f.querySelector('.abrir'),detalle=f=>boton(f)?f.nextElementSibling:null;
const mostrar=f=>{const d=detalle(f);if(d)d.hidden=f.hidden||boton(f).getAttribute('aria-expanded')!=='true'};
function filtrar(){const q=llano(b.value.trim());let k=0;const vivos=new Set();
 for(const f of filas){const s=(!m.value||f.dataset.m===m.value)&&(!v.value||f.dataset.e.split(' ').includes(v.value))&&(!q||llano(f.dataset.t).includes(q));
  f.hidden=!s;if(s){k++;vivos.add(f.dataset.m)}mostrar(f)}
 for(const g of mods)g.hidden=!vivos.has(g.dataset.m);n.textContent=k+' de '+filas.length+' funcionalidades'}
for(const x of [m,v,b])x.addEventListener('input',filtrar);
const abrir=(f,si)=>{boton(f).setAttribute('aria-expanded',si);mostrar(f)};
for(const f of filas)if(boton(f))f.addEventListener('click',()=>abrir(f,boton(f).getAttribute('aria-expanded')!=='true'));
todos.addEventListener('change',()=>{for(const f of filas)if(boton(f))abrir(f,todos.checked)});
filtrar();
"""


def leer_aclaraciones(carpeta: Path) -> dict | None:
    """El aclaraciones.json de la corrida, o None si no hay. Nunca impide armar el reporte."""
    archivo = Path(carpeta) / "aclaraciones.json"
    if not archivo.exists():
        return None
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8-sig"))
        if isinstance(datos, list):
            datos = {"aclaraciones": datos}
        if not isinstance(datos, dict):
            raise ValueError("no tiene el formato esperado")
        lista = datos.get("aclaraciones")
        datos["aclaraciones"] = [a for a in lista if isinstance(a, dict)] if isinstance(lista, list) else []
        return datos
    except (OSError, ValueError) as e:
        print(f"No se agregan las aclaraciones: no se pudo leer {archivo.name} ({e})")
        return None


def ubicar_diferencias(base: dict, filas: list[dict], diferencias: list[dict], cambio=lambda clave: True) -> tuple[dict, list]:
    """Reparte cada diferencia en las filas de la tabla a las que corresponde. Devuelve
    ({clave de fila: [diferencias]}, [las generales]). Ninguna se pierde: si no es de una fila, es general.
    cambio(clave) dice si esa fila se ve distinta: cuando cambió de estado una card entera, no se marcan
    sus links que ya estaban iguales."""
    de_op, de_card, de_link, con_cards = {}, {}, {}, set()
    por_id = {id(op): op for op in base["opciones"]}
    for f in filas:
        op = por_id[f["clave"][0]]
        donde = _etiqueta_menu(op)
        de_op.setdefault(donde, []).append(f["clave"])
        if f["card"]:
            con_cards.add(donde)
            card = f"{donde} > card '{f['card']}'"
            de_card.setdefault(card, []).append(f["clave"])
            de_link.setdefault(f"{card} > '{f['link']}'", []).append(f["clave"])
    en_filas, generales = {}, []
    for d in diferencias:
        donde, esperado = d["donde"].removesuffix(" (pantalla destino)"), _limpio(d["esperado"])
        if donde == "Aside" and d["tipo"] == "Menú: falta opción":
            claves = de_op.get(esperado)
        elif donde.startswith("Aside > "):
            claves = de_op.get(donde.removeprefix("Aside > "))
        elif d["tipo"] == "Falta card":
            claves = de_card.get(f"{donde} > card '{d['esperado']}'")
        elif d["tipo"] == "Falta link":
            claves = de_link.get(f"{donde} > '{d['esperado']}'")
        elif d["tipo"].endswith(" de más") or d["tipo"].startswith("Distinto orden"):
            claves = None
        else:
            claves = de_link.get(donde) or de_card.get(donde) or (None if donde in con_cards else de_op.get(donde))
        if claves and d["tipo"] == "Card: distinto estado":
            claves = [c for c in claves if cambio(c)] or claves
        if not claves:
            generales.append(d)
        for c in claves or []:
            en_filas.setdefault(c, []).append(d)
    return en_filas, generales


def _version(foto: dict, aclaraciones: dict | None) -> dict:
    """La que leyó el recorrido. En corridas viejas no está: se usa la del aclaraciones.json, si la tiene."""
    v = foto.get("versiones")
    if not v and aclaraciones and isinstance(aclaraciones.get("versiones"), dict):
        v = aclaraciones["versiones"].get(foto["ambiente"])
    return v if isinstance(v, dict) else {}


def _texto_version(v: dict) -> str:
    if not v.get("front") and not v.get("back"):
        return "<td>No se registró</td>"
    return f"<td class='ver'>Front {escape(str(v.get('front') or '?'))}<br>Back {escape(str(v.get('back') or '?'))}</td>"


def _principal(v: dict) -> tuple:
    """4.38.26-deploy_prod -> 4.38. La última parte cambia seguido y no se tiene en cuenta."""
    return tuple(".".join(str(v.get(x) or "").split(".")[:2]) for x in ("front", "back"))


def _escrituras(foto: dict) -> str:
    if "pedidos_bloqueados" not in foto:
        return "No se registró"
    n = sum(veces for p, veces in foto["pedidos_bloqueados"].items()
            if "(no es de lectura)" in p and " sentry." not in p and " analytics." not in p)
    return f"{n} intentos de escritura, cortados" if n else "Sin intentos de escritura"


def _bloque(amb: str, d: dict, nombre_base: str) -> str:
    captura = f"<p><a href='{escape(quote(d['captura']), quote=True)}' target='_blank'>Ver captura</a></p>" if d.get("captura") else ""
    return (f"<div class='dif'><p><b>{escape(amb)}</b> · {escape(d['tipo'])}</p><p class='camino'>{escape(d['donde'])}</p>"
            f"<p><b class='r'>Esperado ({escape(nombre_base)})</b> {escape(str(d['esperado']))}</p>"
            f"<p><b class='r'>Obtenido</b> {escape(str(d['obtenido']))}</p>{captura}</div>")


def _aclaraciones_html(lista: list[dict]) -> list[str]:
    tipos = list(TIPOS_DE_ACLARACION)
    orden = lambda a: tipos.index(a.get("tipo")) if a.get("tipo") in tipos else len(tipos)
    h = []
    for a in sorted(lista, key=orden):
        tipo = str(a.get("tipo") or "")
        clase = tipo if tipo in TIPOS_DE_ACLARACION else ""
        h.append(f"<div class='acl'><p><span class='tipo {clase}'>{escape(TIPOS_DE_ACLARACION.get(tipo, tipo or 'Aclaración'))}</span>"
                 f"<b>{escape(str(a.get('donde') or ''))}</b></p><p>{escape(str(a.get('aclaracion') or ''))}</p>")
        if isinstance(a.get("lista"), list):
            h.append("<ul>" + "".join(f"<li>{escape(str(x))}</li>" for x in a["lista"]) + "</ul>")
        for campo, titulo in (("esperado", "Esperado"), ("obtenido", "Obtenido"), ("pregunta", "Pregunta")):
            if a.get(campo):
                h.append(f"<p><b>{titulo}:</b> {escape(str(a[campo]))}</p>")
        if isinstance(a.get("visto_en"), list) and a["visto_en"]:
            h.append(f"<p class='camino'>Visto en: {escape(', '.join(map(str, a['visto_en'])))}</p>")
        h.append("</div>")
    return h


def generar_unificado(archivo: Path, base: dict, fotos: dict, resultados: dict, problemas_base: list,
                      aclaraciones: dict | None = None):
    """fotos: {ambiente: foto}. resultados: {ambiente: {"diferencias": [...], "error": str|None}}."""
    filas, nombre_base = filas_base(base), base["ambiente"]
    datos = {amb: cobertura(base, f) for amb, f in fotos.items()}
    en_base = {f["clave"]: f["estado"] for f in filas}
    cambio = lambda amb: lambda c: datos[amb][0].get(c, ("no_esta", ""))[0] != en_base[c]
    ubicadas = {amb: ubicar_diferencias(base, filas, resultados[amb]["diferencias"], cambio(amb)) for amb in fotos}
    ver = lambda amb, f: datos[amb][0].get(f["clave"], ("no_esta", ""))
    disponibles = [f for f in filas if f["estado"] in PRESENTES]
    nb, v_base = escape(nombre_base), _version(base, aclaraciones)

    h = [f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Reporte de ambientes RAFAM</title>"
         f"<style>{ESTILO}{ESTILO_EXTRA}</style></head><body><main><h1>Reporte de ambientes RAFAM</h1>",
         f"<p class='sub'>Qué hay en cada ambiente y qué es distinto de <b>{nb}</b>, que es la referencia "
         f"({len(disponibles)} funcionalidades disponibles). Que algo no esté no siempre es un error: puede no haberse habilitado todavía.</p>"]

    # 1) Resumen
    h.append(f"<h2>Resumen</h2><div class='resumen'><table><tr><th>Ambiente</th><th>Versión</th><th>De lo disponible en {nb}, ya está</th>"
             "<th class='num'>Diferencias</th><th class='num'>Deshabilitado</th><th class='num'>No está</th><th class='num'>Revisar</th>"
             f"<th class='num'>Tiene más que {nb}</th><th>Seguridad</th><th>Recorrido</th></tr>")
    fecha = lambda f: escape(f["fecha"].replace("T", " ")[:16])
    h.append(f"<tr><td><b>{nb}</b> (referencia)</td>{_texto_version(v_base)}" + "<td></td>" * 6
             + f"<td>{_escrituras(base)}</td><td>{fecha(base)}</td></tr>")
    distintas = []
    for amb, f in fotos.items():
        cuenta = {e: sum(ver(amb, x)[0] == e for x in disponibles) for e in ESTADOS}
        hay = sum(cuenta[e] for e in PRESENTES)
        pct = round(100 * hay / len(disponibles)) if disponibles else 0
        revisar = sum(ver(amb, x)[0] == "revisar" for x in filas)
        de_mas = sum(x["estado"] not in PRESENTES and ver(amb, x)[0] in PRESENTES for x in filas) + len(datos[amb][1])
        v = _version(f, aclaraciones)
        if v and v_base and _principal(v) != _principal(v_base):
            distintas.append(amb)
        h.append(f"<tr><td><b>{escape(amb)}</b></td>{_texto_version(v)}<td><span class='barra'><i style='width:{pct}%'></i></span>"
                 f"{hay} de {len(disponibles)} ({pct}%)</td><td class='num'><b>{len(resultados[amb]['diferencias'])}</b></td>"
                 f"<td class='num'>{cuenta['deshabilitada']}</td><td class='num'>{cuenta['no_esta']}</td><td class='num'>{revisar}</td>"
                 f"<td class='num'>{de_mas}</td><td>{_escrituras(f)}</td><td>{fecha(f)}</td></tr>")
    caidos = {a: r["error"] for a, r in resultados.items() if r.get("error")}
    for amb, motivo in caidos.items():
        h.append(f"<tr><td><b>{escape(amb)}</b></td><td colspan='9'>No se terminó de recorrer</td></tr>")
    h.append("</table></div>")
    for amb, motivo in caidos.items():
        freno = " freno" if motivo.startswith("FRENO") else ""
        h.append(f"<p class='aviso{freno}'><b>{escape(amb)}:</b> {escape(motivo)}</p>")
    if distintas:
        h.append(f"<p class='aviso'><b>Versión distinta de {nb}:</b> {escape(', '.join(distintas))}. "
                 "Muchas de sus diferencias pueden ser por eso.</p>")

    # 2) Aclaraciones (solo si hay)
    if aclaraciones and aclaraciones["aclaraciones"]:
        h += ["<h2>Aclaraciones</h2>", *_aclaraciones_html(aclaraciones["aclaraciones"])]

    # 3) Atención
    if problemas_base:
        h.append(f"<h2>Atención: {nb} tiene pantallas con error o con un cartel de error</h2>"
                 "<p class='sub'>Pasa en la propia referencia. Si el otro ambiente muestra el mismo cartel, no se cuenta como diferencia.</p>"
                 "<table><tr><th>Dónde</th><th>Error</th></tr>")
        h += [f"<tr><td>{escape(p['donde'])}</td><td>{escape(p['error'])}</td></tr>" for p in problemas_base]
        h.append("</table>")

    # 4) La tabla, con el detalle adentro de cada fila
    generales = [(a, d) for a in fotos for d in ubicadas[a][1]]
    modulos = list(dict.fromkeys(f["modulo"] for f in filas))
    h.append("<h2>Funcionalidad por funcionalidad</h2><div class='filtros'>"
             "<label>Mostrar <select id='ver'><option value=''>Todo</option><option value='dif'>Solo diferencias</option>"
             "<option value='no_esta'>Lo que no está en algún ambiente</option>"
             "<option value='deshabilitada'>Lo deshabilitado en algún ambiente</option>"
             "<option value='revisar'>Lo que hay que revisar</option></select></label>"
             "<label>Módulo <select id='modulo'><option value=''>Todos</option>"
             + "".join(f"<option>{escape(x)}</option>" for x in modulos)
             + "</select></label><label>Buscar <input type='search' id='buscar'></label>"
             "<label><input type='checkbox' id='todos'> Abrir todos los detalles</label><span id='cuantas'></span></div>"
             "<p class='leyenda'>" + "".join(f"<span>{_marca(e)} {t}</span>" for e, (_, t) in ESTADOS.items())
             + "<span><span class='marca con-dif'>&nbsp;</span> Tiene diferencias: clic en la fila para verlas</span></p>")
    if generales:
        h.append(f"<p class='sub'>Además hay {len(generales)} que no son de una fila puntual: "
                 "<a href='#generales'>ver diferencias generales</a>.</p>")
    h.append(f"<div class='matriz'><table><tr><th>Funcionalidad</th><th class='c'>{nb}</th>"
             + "".join(f"<th class='c'>{escape(a)}</th>" for a in fotos) + "</tr>")
    anterior = None
    for f in filas:
        modulo = escape(f["modulo"], quote=True)
        if f["modulo"] != anterior:
            anterior = f["modulo"]
            h.append(f"<tr class='mod' data-m='{modulo}'><td>{modulo}</td>" + "<td></td>" * (len(fotos) + 1) + "</tr>")
        partes = [p for p in (f["pantalla"], f["card"], f["link"]) if p] or [f["modulo"]]
        difs = {a: ubicadas[a][0].get(f["clave"], []) for a in fotos}
        hay_dif = any(difs.values())
        camino = f"<span class='camino'>{escape(' > '.join(partes[:-1]))}</span>" if partes[:-1] else ""
        nombre = f"<button type='button' class='abrir' aria-expanded='false'>{escape(partes[-1])}</button>" if hay_dif else escape(partes[-1])
        celdas = []
        for a in fotos:
            marca = _marca(*ver(a, f))
            celdas.append(f"<td class='c'>{marca.replace(chr(39) + 'marca ', chr(39) + 'marca con-dif ', 1) if difs[a] else marca}</td>")
        estados = sorted({ver(a, f)[0] for a in fotos} | ({"dif"} if hay_dif else set()))
        h.append(f"<tr class='f' data-m='{modulo}' data-e='{' '.join(estados)}' "
                 f"data-t='{escape(' '.join([f['modulo'], *partes]), quote=True)}'><td>{camino}{nombre}</td>"
                 f"<td class='c'>{_marca(f['estado'], f['motivo'])}</td>{''.join(celdas)}</tr>")
        if hay_dif:
            h.append(f"<tr class='d' hidden><td colspan='{len(fotos) + 2}'>"
                     + "".join(_bloque(a, d, nombre_base) for a in fotos for d in difs[a]) + "</td></tr>")
    h.append("</table></div>")

    # 5) Lo que no es de una fila puntual
    if generales:
        h.append("<h2 id='generales'>Diferencias generales</h2>"
                 f"<p class='sub'>Cosas que no existen en {nb}, cambios de orden o diferencias de la pantalla de las cards.</p>")
        h += [_bloque(a, d, nombre_base) for a, d in generales]
    h.append(f"</main><script>{SCRIPT}</script></body></html>")
    archivo.write_text("\n".join(h), encoding="utf-8")
