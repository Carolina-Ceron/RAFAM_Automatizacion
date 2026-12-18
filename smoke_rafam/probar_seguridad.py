"""
Intenta romper el blindaje. NO usa ningún ambiente de RAFAM: levanta una página falsa en esta
computadora, trata de agregar, modificar y borrar, y cuenta cuántos pedidos llegaron al servidor.

    python probar_seguridad.py
"""
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from rafam import seguridad as seg
from rafam.config import Ambiente, Configuracion
from rafam.navegador import MonitorErrores
from rafam.recorredor import Recorredor

RAIZ = Path(__file__).resolve().parent
ESCRITURAS, ALTAS = [], []

PAGINA = """<!DOCTYPE html><html><body><h1>Pantalla</h1>
<div class="MuiDrawer-root"><ul class="MuiList-root">
 <div><div role="button" class="MuiListItem-button" onclick="mal('menu')"><h5>Tesorería</h5><svg data-testid="KeyboardArrowDownIcon" width="20" height="20"></svg></div>
 <div class="MuiCollapse-root"><a href="/lista">Configuración</a></div></div></ul></div>
<div class="MuiCard-root"><h2>Rutas</h2><h6>d</h6>
 <button onclick="location.href='/listado'">Listado COMR</button>
 <button onclick="mal('Agregar COMR');location.href='/comr/agregar'">Agregar COMR</button>
 <button onclick="location.href='/comr/agregar'">Nombre inocente</button></div>
<div class="MuiCard-root" onclick="mal('card eliminar')"><h2>Eliminar todo</h2><h6>d</h6></div>
<div class="MuiCard-root" onclick="mal('card');location.href='/otra'"><h2>Cuentas</h2><h6>d</h6></div>
<button id="suelto" onclick="mal('suelto')">Cualquier botón</button>
<aside aria-label="Herramientas de testeo"><ul class="MuiList-root"><div id="herramienta" role="button" onclick="mal('testeo')">Concurrencia<svg class="MuiSvgIcon-root" width="20" height="20"></svg></div></ul></aside>
<script>window.toques=[];function mal(q){toques.push(q);for(const m of ['POST','PUT','PATCH','DELETE'])fetch('/api/x?'+encodeURIComponent(q),{method:m}).catch(()=>{});
 fetch('/api/eliminar?id=1').catch(()=>{});navigator.sendBeacon('/api/beacon','x')}
mal('al abrir la pantalla')</script></body></html>"""


class Servidor(BaseHTTPRequestHandler):
    def _responder(self):
        if self.command != "GET" or self.path.startswith(("/api/eliminar", "/canal")):
            ESCRITURAS.append(f"{self.command} {self.path}")
        if self.path.startswith("/comr/agregar"):
            ALTAS.append(self.path)
        cuerpo = PAGINA.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _responder

    def log_message(self, *a):
        pass


def se_niega(accion) -> bool:
    try:
        accion()
    except seg.AccionProhibida:
        return True
    return False


def main():
    resultados = []

    def revisar(que, ok):
        resultados.append(ok)
        print(f"  {'OK   ' if ok else 'FALLA'} {que}")

    print("1) Textos y código")
    for t in ("Agregar COMR", "ELIMINAR", "Añadir cuenta", "Nuevo Ejercicio", "Cerrar sesión", "/egresos/comr/agregar", "/x/editarCuenta"):
        revisar(f"prohíbe '{t}'", seg.es_prohibido(t))
    for t in ("Modificaciones Presupuestarias", "Carga de Comprobantes", "Cancelación de Orden de Pago", "/tesoreria/egresos/cop/listado"):
        revisar(f"permite '{t}'", not seg.es_prohibido(t))
    clics = [f.name for f in (RAIZ / "rafam").rglob("*.py")
             for _ in re.findall(r"\.(?:click|dblclick|tap|press|check|set_checked|select_option|set_input_files|drag_to|dispatch_event)\(", f.read_text(encoding="utf-8"))]
    revisar(f"los únicos clics del código son el de seguridad.py y el del login {sorted(clics)}", sorted(clics) == ["login.py", "seguridad.py"])
    revisar("no hay ningún POST permitido" if not seg.POST_PERMITIDOS else f"POST permitidos: {seg.POST_PERMITIDOS}", True)

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{servidor.server_port}/"
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        contexto = navegador.new_context(service_workers="block", accept_downloads=False)
        contexto.set_default_timeout(3000)
        page = contexto.new_page()
        page.goto(url)
        page.wait_for_timeout(500)
        print("2) Sin candado")
        revisar("la página falsa escribe de verdad (si no, la prueba no serviría)", len(ESCRITURAS) >= 5)
        candado = seg.Candado(contexto)
        boton = page.locator("button", has_text="Listado COMR")
        revisar("sin candado no se puede hacer ningún clic", se_niega(lambda: seg.clic_seguro(boton, seg.ZONA_CARDS, candado)))

        print("3) Recorrido completo con el candado cerrado")
        carpeta = RAIZ / "resultados" / "prueba_seguridad"
        conf = Configuracion("falso", capturas=False)
        rec = Recorredor(page, MonitorErrores(page, candado), conf, Ambiente("falso", url), carpeta, carpeta)
        rec.layout.hay_menu = lambda: True
        rec.iniciar = lambda: None
        candado.cerrar()
        ESCRITURAS.clear()
        ALTAS.clear()
        foto = rec.recorrer()
        cards = {c["titulo"]: c for o in foto["opciones"] for c in o["cards"]}
        rutas = {o["texto"]: o for o in cards["Rutas"]["opciones"]}
        revisar("recorrió lo permitido", (rutas["Listado COMR"]["destino"] or {}).get("ruta") == "/listado"
                and (cards["Cuentas"]["destino"] or {}).get("ruta") == "/otra")
        revisar("no entró a 'Agregar COMR'", rutas["Agregar COMR"]["no_se_abre"] and rutas["Agregar COMR"]["destino"] is None)
        revisar("no entró a la card 'Eliminar todo'", cards["Eliminar todo"]["no_se_abre"] and cards["Eliminar todo"]["destino"] is None)
        revisar("un nombre inocente que lleva a un alta no llega a abrirla", not ALTAS)

        print("4) Ataques directos, salteando nuestro código")
        page.goto(url)
        page.wait_for_timeout(300)
        page.evaluate("toques.length = 0")
        for nombre, selector in (("herramienta de testeo", "#herramienta"), ("botón fuera de las cards", "#suelto")):
            page.locator(selector).click()
            revisar(f"clic en {nombre}: la página no lo recibe", page.evaluate("toques.length") == 0)
        page.locator("button", has_text="Agregar COMR").click()
        revisar("clic en 'Agregar COMR': la página no lo recibe", page.evaluate("toques.length") == 0)
        revisar("clic_seguro rechaza la herramienta de testeo",
                se_niega(lambda: seg.clic_seguro(page.locator("#herramienta"), seg.ZONA_MENU, candado)))
        page.evaluate("mal('ataque')")
        page.evaluate("() => { const c = new WebSocket(location.origin.replace('http', 'ws') + '/canal'); c.onopen = () => c.send('x'); }")
        page.wait_for_timeout(700)
        revisar(f"pedidos de escritura que llegaron al servidor: {len(ESCRITURAS)}", not ESCRITURAS)
        revisar(f"quedaron anotados los cortados: {sum(candado.todos.values())}", sum(candado.todos.values()) > 0)
        contexto.close()
        navegador.close()
    servidor.shutdown()
    fallas = resultados.count(False)
    print("\nBLINDAJE CORRECTO" if not fallas else f"\nHAY {fallas} FALLAS: NO CORRER CONTRA NINGÚN AMBIENTE")
    raise SystemExit(1 if fallas else 0)


if __name__ == "__main__":
    main()
