"""
BLINDAJE: el recorrido solo puede MIRAR. Todo lo que no está permitido, se bloquea.

Hay 4 barreras independientes; si una falla, quedan las otras:
  1. Textos: no se hace clic en nada que diga agregar, eliminar, guardar, etc.
  2. Zonas: solo se puede hacer clic en el menú lateral y en las cards. El resto de la
     página (incluidas las "Herramientas de testeo") no recibe clics.
  3. Candado de red: solo salen pedidos de lectura (GET). Los que agregan, modifican o borran
     (POST, PUT, PATCH, DELETE) se cortan en el navegador y NO llegan a RAFAM.
  4. Sin candado no hay clics: si el candado no está cerrado, clic_seguro() se niega.

REGLA: en el proyecto nadie hace clic directamente; se usa clic_seguro().
Se comprueba con:  python probar_seguridad.py   (no usa ningún ambiente de RAFAM)
"""
import re
import unicodedata
from urllib.parse import unquote, urlparse

# Palabras que nunca se tocan (sin tildes, palabra completa).
PALABRAS_PROHIBIDAS = {
    "agregar", "anadir", "nuevo", "nueva", "crear", "alta", "registrar", "insertar",
    "editar", "modificar", "actualizar", "reemplazar", "guardar", "grabar",
    "eliminar", "borrar", "quitar", "remover", "depurar", "vaciar", "baja",
    "anular", "cancelar", "revertir", "confirmar", "aceptar", "aprobar", "autorizar", "rechazar",
    "enviar", "procesar", "ejecutar", "importar", "subir", "adjuntar",
    "activar", "desactivar", "habilitar", "deshabilitar", "bloquear", "desbloquear",
    "salir", "logout",
    "add", "new", "create", "insert", "edit", "update", "save", "delete", "remove",
}
FRASES_PROHIBIDAS = ("cerrar sesion",)

# Únicas zonas donde se permite hacer clic.
ZONA_MENU = ".MuiDrawer-root ul.MuiList-root"
ZONA_CARDS = ".MuiCard-root"
PANEL_TESTEO = '[aria-label="Herramientas de testeo"]'

METODOS_PERMITIDOS = {"GET", "HEAD", "OPTIONS"}
# Rutas exactas de pedidos POST que solo leen datos. Vacío = no pasa ninguno.
# No agregar nada acá sin confirmar con desarrollo que ese pedido no guarda nada.
POST_PERMITIDOS: set[str] = set()


class AccionProhibida(Exception):
    """El código intentó algo que no está permitido. No se llegó a hacer."""


def _palabras(texto: str) -> list[str]:
    texto = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", texto or "")       # agregarCuenta -> agregar Cuenta
    texto = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z]+", texto)


def es_prohibido(texto: str) -> bool:
    """Sirve para textos ('Agregar COMR') y para rutas ('/egresos/comr/agregar')."""
    palabras = _palabras(texto)
    return any(p in PALABRAS_PROHIBIDAS for p in palabras) or any(f in " ".join(palabras) for f in FRASES_PROHIBIDAS)


def ruta_prohibida(url: str) -> bool:
    u = urlparse(url or "")
    return es_prohibido(unquote(u.path + " " + u.fragment))


# Se ejecuta adentro de cada página: anula cualquier clic fuera de las zonas permitidas.
_GUARDIAN_JS = """(() => {
    if (window.__guardianSmoke) return;
    window.__guardianSmoke = true;
    const zonas = %s, panel = %s, prohibidas = new Set(%s);
    const palabras = t => (t || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().match(/[a-z]+/g) || [];
    const frenar = e => {
        const t = e.target instanceof Element ? e.target : null;
        const boton = t && t.closest('button, a, [role="button"]');
        const permitido = t && t.closest(zonas) && !t.closest(panel)
            && !(boton && palabras(boton.innerText).some(p => prohibidas.has(p)));
        if (!permitido) { e.preventDefault(); e.stopImmediatePropagation(); }
    };
    for (const tipo of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'dblclick', 'submit'])
        window.addEventListener(tipo, frenar, true);
})()"""


class Candado:
    """Se cierra después del login y no se vuelve a abrir en toda la corrida."""

    def __init__(self, contexto):
        self._contexto = contexto
        self.cerrado = False
        self._nuevos: list[str] = []
        self.todos: dict[str, int] = {}

    def cerrar(self):
        if self.cerrado:
            return
        import json
        self._contexto.route("**/*", self._revisar)
        # Conexiones en vivo (WebSocket): la página cree que se conectó, pero nada sale hacia RAFAM.
        self._contexto.route_web_socket(re.compile(".*"), lambda ws: None)
        self._contexto.add_init_script(_GUARDIAN_JS % (
            json.dumps(f"{ZONA_MENU}, {ZONA_CARDS}"), json.dumps(PANEL_TESTEO),
            json.dumps(sorted(PALABRAS_PROHIBIDAS))))
        self.cerrado = True

    def _motivo(self, pedido) -> str | None:
        ruta = urlparse(pedido.url).path
        if pedido.method not in METODOS_PERMITIDOS and not (pedido.method == "POST" and ruta in POST_PERMITIDOS):
            return "no es de lectura"
        if pedido.resource_type in ("document", "xhr", "fetch") and ruta_prohibida(pedido.url):
            return "ruta prohibida"
        return None

    def _revisar(self, route):
        pedido = route.request
        try:
            motivo = self._motivo(pedido)
        except Exception:
            motivo = "no se pudo revisar"          # ante la duda, se corta
        if motivo is None:
            route.continue_()
            return
        texto = f"{pedido.method} {urlparse(pedido.url).netloc}{urlparse(pedido.url).path} ({motivo})"
        self._nuevos.append(texto)
        self.todos[texto] = self.todos.get(texto, 0) + 1
        route.abort("blockedbyclient")

    def tomar(self) -> list[str]:
        """Lo bloqueado desde la última vez que se preguntó."""
        nuevos, self._nuevos = self._nuevos, []
        return list(dict.fromkeys(nuevos))


def clic_seguro(elemento, zona: str, candado: Candado | None, texto: str = "", **opciones):
    """El ÚNICO lugar del recorrido que hace clic. Ante cualquier duda, no lo hace."""
    if candado is None or not candado.cerrado:
        raise AccionProhibida("El candado no está cerrado: no se permite ningún clic")
    if zona not in (ZONA_MENU, ZONA_CARDS):
        raise AccionProhibida(f"Zona no permitida: {zona}")
    datos = elemento.evaluate("""(el, [zona, panel]) => {
        const boton = el.closest('button, a, [role="button"]') || el;
        const card = el.closest('.MuiCard-root');
        const titulo = card && card.querySelector('h2');
        return {
            en_zona: !!el.closest(zona) && !el.closest(panel),
            textos: [boton.innerText || boton.textContent || '', titulo ? titulo.innerText : ''],
            href: boton.getAttribute('href') || '',
        };
    }""", [zona, PANEL_TESTEO])
    if not datos["en_zona"]:
        raise AccionProhibida("El elemento está fuera de la zona permitida")
    if any(es_prohibido(t) for t in [texto, datos["href"], *datos["textos"]]):
        raise AccionProhibida(f"Texto prohibido: {texto or datos['textos'][0]}")
    elemento.click(**opciones)
