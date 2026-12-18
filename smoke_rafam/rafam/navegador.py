"""Abre el navegador (Playwright) con la sesión del ambiente y junta errores técnicos."""
from contextlib import contextmanager
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from .config import Ambiente, Configuracion
from .seguridad import Candado, Permisos


class MonitorErrores:
    """Escucha al navegador y anota errores HTTP (4xx/5xx) y errores de JavaScript.

    Se 'vacía' con tomar() antes de cada pantalla, así cada pantalla
    queda con sus propios errores.
    """

    def __init__(self, page, candado: Candado | None = None):
        self.candado = candado
        self.errores, self.advertencias = [], []
        page.on("response", self._respuesta)
        page.on("pageerror", lambda exc: self.errores.append(f"Error de JavaScript: {str(exc)[:200]}"))
        page.on("console", self._consola)

    def _respuesta(self, resp):
        tipo = resp.request.resource_type
        if resp.status >= 400 and tipo in ("document", "xhr", "fetch"):
            ruta = urlparse(resp.url).path
            self.errores.append(f"HTTP {resp.status} en {resp.request.method} {ruta}")

    def _consola(self, msg):
        if msg.type == "error":
            self.advertencias.append(f"Consola: {msg.text[:200]}")

    def tomar(self):
        e, a = self.errores, self.advertencias
        self.errores, self.advertencias = [], []
        return e, a


@contextmanager
def abrir_pagina(conf: Configuracion, ambiente: Ambiente, headless=None, permisos: Permisos | None = None):
    """Uso:
        with abrir_pagina(conf, ambiente) as (page, monitor):
            page.goto(...)
    """
    with sync_playwright() as p:
        navegador = p.chromium.launch(headless=conf.headless if headless is None else headless)
        opciones = dict(viewport={"width": 1600, "height": 900},
                        ignore_https_errors=conf.ignorar_https_en(ambiente), locale="es-AR",
                        accept_downloads=False, service_workers="block")
        if ambiente.archivo_sesion.exists():
            opciones["storage_state"] = str(ambiente.archivo_sesion)
        contexto = navegador.new_context(**opciones)
        contexto.set_default_timeout(conf.timeout_ms)
        page = contexto.new_page()
        try:
            yield page, MonitorErrores(page, Candado(contexto, permisos))
        finally:
            contexto.close()
            navegador.close()
