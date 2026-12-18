"""
BLINDAJE: el recorrido solo puede MIRAR. Todo lo que no está permitido, se bloquea.

Hay 4 barreras independientes; si una falla, quedan las otras:
  1. Textos: no se hace clic en nada que diga agregar, eliminar, guardar, etc.
  2. Zonas: solo se puede hacer clic en el menú lateral y en las cards. El resto de la
     página (incluidas las "Herramientas de testeo") no recibe clics.
  3. Candado de red: solo salen pedidos de lectura (GET). Los que agregan, modifican o borran
     (POST, PUT, PATCH, DELETE) se cortan en el navegador y NO llegan a RAFAM.
  4. Sin candado no hay clics: si el candado no está cerrado, clic_seguro() se niega.

Además hay un FRENO: si una pantalla intenta mandarle a RAFAM un pedido que no es de lectura, ese pedido
se corta (no llega) y se detiene todo el recorrido.

Excepciones: no se escriben acá. Si se cortó un pedido de datos (GET) por una palabra prohibida,
al final del recorrido se pregunta por consola. La respuesta vale solo para esa corrida.
Los POST, PUT, PATCH y DELETE se cortan siempre: por esos nunca se pregunta.

REGLA: en el proyecto nadie hace clic directamente; se usa clic_seguro().
Se comprueba con:  python probar_seguridad.py   (no usa ningún ambiente de RAFAM)
"""
import re
import unicodedata
from urllib.parse import unquote_plus, urlparse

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


# Servicios que no son RAFAM (monitoreo y estadísticas). Sus POST se cortan igual, pero no activan el freno.
SERVICIOS_DE_FONDO = ("sentry.", "analytics.")


class FrenoDeSeguridad(BaseException):
    """Una pantalla intentó escribir en RAFAM. Es BaseException a propósito: los "except Exception"
    que evitan que una pantalla rota corte el recorrido no tienen que poder taparlo."""


class AccionProhibida(Exception):
    """El código intentó algo que no está permitido. No se llegó a hacer."""


def _palabras(texto: str) -> list[str]:
    texto = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", texto or "")       # agregarCuenta -> agregar Cuenta
    texto = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z]+", texto)


def que_prohibe(texto: str) -> str:
    """La palabra o frase prohibida que encontró, o "" si no hay ninguna."""
    palabras = _palabras(texto)
    return (next((p for p in palabras if p in PALABRAS_PROHIBIDAS), "")
            or next((f for f in FRASES_PROHIBIDAS if f in " ".join(palabras)), ""))


def es_prohibido(texto: str) -> bool:
    """Sirve para textos ('Agregar COMR') y para rutas ('/egresos/comr/agregar')."""
    return bool(que_prohibe(texto))


def _texto_de_url(url: str) -> str:
    """Lo que se revisa de una dirección: la ruta, lo que va después del ? y lo que va después del #."""
    u = urlparse(url or "")
    return unquote_plus(" ".join((u.path, u.query, u.fragment)))


def ruta_prohibida(url: str) -> bool:
    return es_prohibido(_texto_de_url(url))


def clave_de_excepcion(url: str) -> tuple:
    """Qué se está permitiendo exactamente: esa ruta y esos filtros con palabra prohibida.
    Otra ruta, u otro filtro prohibido en la misma ruta, es otra clave (se corta y se pregunta)."""
    u = urlparse(url or "")
    filtros = [f for f in u.query.split("&") if es_prohibido(unquote_plus(f))]
    if not filtros and not es_prohibido(unquote_plus(u.path)):
        filtros = [u.query]             # la frase prohibida se arma entre varias partes: vale la dirección entera
    return (u.path, *sorted(set(filtros)))


class Permisos:
    """Lo que se respondió por consola. Vive solo mientras dura la corrida: no se guarda en ningún archivo."""

    def __init__(self, leer=input):
        self._leer = leer
        self.respuestas: dict[tuple, bool] = {}

    def permitido(self, url: str) -> bool:
        return self.respuestas.get(clave_de_excepcion(url), False)

    def preguntar(self, url: str, pantallas: list[str]) -> bool:
        """Solo "s" o "si" permite. Cualquier otra cosa (o Enter) lo deja cortado."""
        clave = clave_de_excepcion(url)
        if clave not in self.respuestas:
            print("\nSe cortó este pedido de datos (GET):")
            print(f"  {url}")
            print(f"  Palabra prohibida: '{que_prohibe(_texto_de_url(url))}'")
            print("  Pantallas: " + (", ".join(pantallas) if pantallas else "(ninguna en particular)"))
            try:
                r = self._leer("¿Lo permitimos en esta corrida? (s/n, Enter = n): ")
            except EOFError:
                r = ""
            self.respuestas[clave] = r.strip().lower() in ("s", "si", "sí")
        return self.respuestas[clave]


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


def _sin_numeros(ruta: str) -> str:
    """/api/cuentas/123/ -> /api/cuentas/{id}/  (junta los repetidos y no guarda datos)."""
    partes = [("{id}" if re.search(r"\d{2,}|^\d+$", p) and not re.fullmatch(r"v\d+", p) else p) for p in ruta.split("/")]
    return "/".join(partes)


class Candado:
    """Se cierra después del login y no se vuelve a abrir en toda la corrida."""

    def __init__(self, contexto, permisos: Permisos | None = None):
        self._contexto = contexto
        self.permisos = permisos or Permisos()
        self._consultas: dict[tuple, str] = {}      # GET cortados por los que se puede preguntar
        self.cerrado = False
        self._nuevos: list[str] = []
        self.todos: dict[str, int] = {}
        self.frena = True                           # solo lo apaga probar_seguridad.py, con su página falsa
        self.intento_de_escritura = ""
        self._leidos: dict[tuple, dict] = {}        # GET de datos que sí salieron, para que los revise desarrollo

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
            # Solo se puede exceptuar un GET de datos. Una pantalla (document) prohibida no se abre nunca.
            if pedido.method == "GET" and pedido.resource_type != "document":
                if self.permisos.permitido(pedido.url):
                    return None
                self._consultas.setdefault(clave_de_excepcion(pedido.url), pedido.url)
            # Se anota solo la palabra, no los datos que van después del ?
            return f"ruta prohibida: '{que_prohibe(_texto_de_url(pedido.url))}'"
        return None

    def _revisar(self, route):
        pedido = route.request
        try:
            motivo = self._motivo(pedido)
        except Exception:
            motivo = "no se pudo revisar"          # ante la duda, se corta
        if motivo is None:
            self._anotar_lectura(pedido)
            route.continue_()
            return
        texto = f"{pedido.method} {urlparse(pedido.url).netloc}{urlparse(pedido.url).path} ({motivo})"
        servidor = urlparse(pedido.url).hostname or ""
        if pedido.method not in METODOS_PERMITIDOS and not servidor.startswith(SERVICIOS_DE_FONDO):
            self.intento_de_escritura = self.intento_de_escritura or texto
        self._nuevos.append(texto)
        self.todos[texto] = self.todos.get(texto, 0) + 1
        route.abort("blockedbyclient")

    def _anotar_lectura(self, pedido):
        """Guarda la ruta y los NOMBRES de los filtros. Los valores no, porque pueden ser datos reales."""
        try:
            if pedido.method != "GET" or pedido.resource_type not in ("xhr", "fetch"):
                return
            u = urlparse(pedido.url)
            filtros = sorted({unquote_plus(f.split("=")[0]) for f in u.query.split("&") if f})
            clave = (u.netloc, _sin_numeros(u.path), *filtros)
            if clave not in self._leidos:
                self._leidos[clave] = {"metodo": "GET", "servidor": u.netloc, "ruta": clave[1], "filtros": filtros,
                                       "veces": 0, "primera_pantalla": _sin_numeros(urlparse(pedido.frame.url).path)}
            self._leidos[clave]["veces"] += 1
        except Exception:
            pass            # es solo un registro: si falla, no cambia lo que se deja pasar

    def lecturas(self) -> list[dict]:
        return sorted(self._leidos.values(), key=lambda x: (x["servidor"], x["ruta"], x["filtros"]))

    def revisar_freno(self):
        if self.frena and self.intento_de_escritura:
            raise FrenoDeSeguridad(self.intento_de_escritura)

    def tomar(self) -> list[str]:
        """Lo bloqueado desde la última vez que se preguntó."""
        nuevos, self._nuevos = self._nuevos, []
        return list(dict.fromkeys(nuevos))

    def tomar_consultas(self) -> list[str]:
        """Direcciones de los GET cortados desde la última vez, para preguntar por ellas."""
        urls, self._consultas = list(self._consultas.values()), {}
        return urls


def clic_seguro(elemento, zona: str, candado: Candado | None, texto: str = "", **opciones):
    """El ÚNICO lugar del recorrido que hace clic. Ante cualquier duda, no lo hace."""
    if candado is None or not candado.cerrado:
        raise AccionProhibida("El candado no está cerrado: no se permite ningún clic")
    candado.revisar_freno()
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
