"""Partes que comparten todas las pantallas de RAFAM: aside, título, breadcrumb."""
import re
from urllib.parse import urlparse

from playwright.sync_api import Page, TimeoutError as PWTimeout

from .. import selectores as S


def ruta_relativa(url: str, url_base: str) -> str:
    """Saca el dominio (y la carpeta base del ambiente) para poder comparar
    pantallas de distintos ambientes. Ej: https://test.x/rafam/presupuesto -> /presupuesto
    Si la app usa rutas con # (ej: /#/presupuesto) también las conserva."""
    u, b = urlparse(url), urlparse(url_base)
    ruta = u.path
    # carpeta base del ambiente: si la URL termina en un archivo (ej. /rafam/index.html) se toma /rafam
    base = b.path if b.path.endswith("/") else b.path.rsplit("/", 1)[0] + "/"
    base = base.rstrip("/")
    if base and ruta.startswith(base):
        ruta = ruta[len(base):] or "/"
    if u.fragment:
        ruta += "#" + u.fragment
    return ruta or "/"


def _texto_limpio(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


class Layout:
    def __init__(self, page: Page, timeout_ms: int = 20000):
        self.page = page
        self.timeout_ms = timeout_ms

    # ---------- esperas ----------
    def esperar_carga(self):
        """Espera a que la pantalla termine de cargar (sin pedidos pendientes y sin spinner)."""
        try:
            self.page.wait_for_load_state("networkidle", timeout=self.timeout_ms)
        except PWTimeout:
            pass  # algunas pantallas hacen pedidos constantes; seguimos igual
        try:
            self.page.locator(S.SPINNER).first.wait_for(state="hidden", timeout=self.timeout_ms)
        except PWTimeout:
            pass

    def hay_menu(self) -> bool:
        print(f"Hay menu? {self.page.locator(S.ASIDE).count() > 0}")
        return self.page.locator(S.ASIDE).count() > 0

    # ---------- aside ----------
    def expandir_menu(self, max_clics: int = 60):
        """Abre todos los grupos del menú (Planificación, Presupuesto, Contabilidad...)."""
        for _ in range(max_clics):
            cerrados = self.page.locator(S.ASIDE_GRUPO_CERRADO)
            if cerrados.count() == 0:
                return
            try:
                cerrados.all()[_].click(timeout=3000)
            except PWTimeout:
                return
            self.page.wait_for_timeout(200)

    def estructura_menu(self) -> list:
        """Todo el texto visible del aside, renglón por renglón (incluye grupos y
        opciones deshabilitadas como 'Bienes Físicos')."""
        texto = self.page.locator(S.ASIDE).first.inner_text()
        return [_texto_limpio(l) for l in texto.splitlines() if _texto_limpio(l)]

    def links_menu(self) -> list:
        """Opciones del aside que llevan a una pantalla: texto, href y si están deshabilitadas."""
        crudos = self.page.eval_on_selector_all(S.ASIDE_LINKS, """els => els.map(e => ({
            texto: e.innerText,
            href: e.getAttribute('href'),
            deshabilitado: e.getAttribute('aria-disabled') === 'true' || e.classList.contains('disabled')
        }))""")
        vistos, links = set(), []
        for l in crudos:
            texto = _texto_limpio(l["texto"])
            href = l["href"]
            if not texto or not href or href in ("#", "javascript:void(0)") or href in vistos:
                continue
            if any(p in texto.lower() for p in S.TEXTOS_PROHIBIDOS):
                continue
            vistos.add(href)
            links.append({"texto": texto, "href": href, "deshabilitado": l["deshabilitado"]})
        return links

    # ---------- encabezado de la pantalla actual ----------
    def titulo(self) -> str:
        loc = self.page.locator(S.TITULO_PANTALLA)
        return _texto_limpio(loc.first.inner_text()) if loc.count() else ""

    def breadcrumb(self) -> list:
        items = self.page.locator(S.BREADCRUMB_ITEMS).all_inner_texts()
        return [_texto_limpio(i) for i in items if _texto_limpio(i)]

    def textos_de_error_visibles(self) -> list:
        cuerpo = self.page.locator("body").inner_text().lower()
        return [t for t in S.TEXTOS_DE_ERROR if t in cuerpo]
