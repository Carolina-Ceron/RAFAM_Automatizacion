"""Partes que comparten todas las pantallas de RAFAM: aside, título, breadcrumb."""
from pathlib import Path
import re
from urllib.parse import urlparse

from playwright.sync_api import Page, TimeoutError as PWTimeout

from .. import selectores as S
from ..seguridad import ZONA_MENU, clic_seguro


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
    def __init__(self, page: Page, timeout_ms: int = 20000, candado=None):
        self.page = page
        self.candado = candado      # sin candado solo se puede leer, no hacer clic
        self.timeout_ms = timeout_ms

    # ---------- esperas ----------
    def esperar_carga(self, timeout_spinner: int = 10000):
        self.page.wait_for_timeout(200)
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=5000)
        except PWTimeout:
            pass

        # Espera hasta que no quede ningún spinner visible
        try:
            spinners = self.page.locator(S.SPINNER)
            total = spinners.count()
            for i in range(total):
                sp = spinners.nth(i)
                try:
                    if sp.is_visible():
                        sp.wait_for(state="hidden", timeout=timeout_spinner)
                except PWTimeout:
                    pass
                except Exception:
                    pass
        except Exception:
            pass

        try:
            self.page.wait_for_load_state("networkidle", timeout=3000)
        except PWTimeout:
            pass

        self.page.wait_for_timeout(250)

    def hay_menu(self) -> bool:
        tiene_aside = self.page.locator(S.ASIDE).count() > 0
        if not tiene_aside:
            print("Hay menu? False")
            return False

        # Evita confundir la pantalla de login con el menú autenticado
        hay_login_password = self.page.locator("input[type='password']").count() > 0
        if hay_login_password:
            print("Hay menu? False (pantalla de login)")
            return False

        print("Hay menu? True")
        return True

    # ---------- aside ----------
    def capturar_aside(self, carpeta_destino: Path, prefijo: str = "aside") -> list[Path]:
        """Captura el menú lateral completo (con scroll si supera el alto visible)."""
        carpeta_destino = Path(carpeta_destino)
        carpeta_destino.mkdir(parents=True, exist_ok=True)
        loc = self.page.locator(S.ASIDE).first
        if loc.count() == 0:
            return []

        self.page.evaluate("window.scrollTo(0, 0)")
        self.page.wait_for_timeout(150)

        # Busca el contenedor scrolleable real (en ancestros como .MuiDrawer-paper o descendientes)
        # y devuelve además su rectángulo visible en el viewport para recortar sin franjas blancas.
        def _preparar_y_medir(top_objetivo: int | None) -> dict:
            return loc.evaluate("""(el, topObj) => {
                const ancestros = [];
                let curr = el.parentElement;
                while (curr && curr !== document.body && curr !== document.documentElement) {
                    ancestros.push(curr);
                    curr = curr.parentElement;
                }
                const todos = [...ancestros.reverse(), el, ...el.querySelectorAll('*')];

                let scroller = null;
                let maxDiff = 0;
                for (const c of todos) {
                    const diff = c.scrollHeight - c.clientHeight;
                    const style = window.getComputedStyle(c);
                    const overflowOk = ['auto', 'scroll', 'overlay'].includes(style.overflowY);
                    if (c.clientHeight > 0 && diff > 2 && (overflowOk || c.classList.contains('MuiDrawer-paper') || c.classList.contains('MuiPaper-root'))) {
                        if (diff >= maxDiff) {
                            maxDiff = diff;
                            scroller = c;
                        }
                    }
                }

                // Si no hay un hijo/ancestro con diff claro, usar el paper/drawer si existe, o el propio el
                const marco =
                    ancestros.find(a => a.classList && a.classList.contains('MuiDrawer-paper')) ||
                    ancestros.find(a => a.classList && a.classList.contains('MuiPaper-root')) ||
                    el;

                if (!scroller) {
                    scroller = marco;
                }

                if (topObj === null) {
                    // Resetear todos los scrolls para partir limpio desde arriba
                    for (const c of todos) {
                        c.scrollTop = 0;
                    }
                    scroller.scrollTop = 0;
                } else {
                    scroller.scrollTop = topObj;
                }

                const rect = marco.getBoundingClientRect();
                return {
                    scrollHeight: scroller.scrollHeight,
                    clientHeight: scroller.clientHeight,
                    scrollTop: scroller.scrollTop,
                    clip: {
                        x: Math.max(0, rect.x),
                        y: Math.max(0, rect.y),
                        width: Math.max(1, rect.width),
                        height: Math.max(1, rect.height),
                    }
                };
            }""", top_objetivo)

        info = _preparar_y_medir(None)
        self.page.wait_for_timeout(200)

        scroll_h = info.get("scrollHeight", 0)
        client_h = info.get("clientHeight", 0)
        clip = info.get("clip") or {}

        rutas: list[Path] = []

        if client_h <= 0 or scroll_h <= client_h + 2:
            ruta = carpeta_destino / f"{prefijo}_01.png"
            try:
                self.page.screenshot(path=str(ruta), clip=clip)
            except Exception:
                loc.screenshot(path=str(ruta))
            rutas.append(ruta)
            return rutas

        paso = max(int(client_h * 0.85), 100)
        max_top = max(scroll_h - client_h, 0)
        top_actual = 0
        idx = 1

        while top_actual <= max_top:
            estado = _preparar_y_medir(top_actual)
            self.page.wait_for_timeout(200)
            clip_actual = estado.get("clip") or clip

            ruta = carpeta_destino / f"{prefijo}_{idx:02d}.png"
            try:
                self.page.screenshot(path=str(ruta), clip=clip_actual)
            except Exception:
                loc.screenshot(path=str(ruta))
            rutas.append(ruta)

            if top_actual >= max_top:
                break
            top_actual = min(top_actual + paso, max_top)
            idx += 1

        # Dejar todo arriba al finalizar
        _preparar_y_medir(0)
        return rutas

    def expandir_menu(self, max_clics: int = 30):
        """Abre cada grupo cerrado del menú una sola vez sin alternar abrir/cerrar."""
        ya_cliqueados: set[str] = set()
        for _ in range(max_clics):
            cerrados = self.page.locator(S.ASIDE_GRUPO_CERRADO)
            total = cerrados.count()
            if total == 0:
                return

            hizo_clic = False
            for i in range(total):
                item = cerrados.nth(i)
                try:
                    raw = item.evaluate("""el => {
                        const btn = el.closest('[role="button"]') || el.parentElement || el;
                        return (btn.innerText || btn.textContent || '');
                    }""")
                    primera_linea = (raw or "").splitlines()[0] if raw else ""
                    etiqueta = _texto_limpio(primera_linea).lower()
                except Exception:
                    etiqueta = ""

                if not etiqueta or etiqueta in ya_cliqueados:
                    continue

                try:
                    item.scroll_into_view_if_needed(timeout=2000)
                    clic_seguro(item, ZONA_MENU, self.candado, etiqueta, timeout=3000)
                    ya_cliqueados.add(etiqueta)
                    self.page.wait_for_timeout(200)
                    hizo_clic = True
                    break
                except PWTimeout:
                    ya_cliqueados.add(etiqueta)

            if not hizo_clic:
                return

    def estructura_menu(self) -> list:
        """Todo el texto visible del aside, renglón por renglón (incluye grupos y
        opciones deshabilitadas como 'Bienes Físicos')."""
        texto = self.page.locator(S.ASIDE).first.inner_text()
        return [_texto_limpio(l) for l in texto.splitlines() if _texto_limpio(l)]

    def links_menu(self) -> list:
        """Opciones del aside con su grupo padre, texto, href y estado en DOM."""
        crudos = self.page.eval_on_selector_all(S.ASIDE_LINKS, """els => els.map(e => {
            let grupo = null;
            const collapse = e.closest('.MuiCollapse-root');
            if (collapse && collapse.previousElementSibling) {
                const rawGrupo = (collapse.previousElementSibling.innerText || collapse.previousElementSibling.textContent || '').trim();
                const primeraLinea = rawGrupo.split('\\n').map(s => s.trim()).filter(Boolean)[0];
                if (primeraLinea) grupo = primeraLinea;
            }

            const h5 = e.querySelector('h5');
            const textoCrudo = (
                (h5 && (h5.innerText || h5.textContent)) ||
                (e.innerText || e.textContent || '')
            ).trim().split('\\n')[0] || '';

            const itemBtn = e.closest('.MuiListItem-button, [role="button"]') || e;
            const deshabilitado = (
                e.getAttribute('aria-disabled') === 'true' ||
                itemBtn.getAttribute('aria-disabled') === 'true' ||
                e.hasAttribute('disabled') ||
                itemBtn.hasAttribute('disabled') ||
                e.classList.contains('disabled') ||
                e.classList.contains('Mui-disabled') ||
                itemBtn.classList.contains('disabled') ||
                itemBtn.classList.contains('Mui-disabled')
            );

            return {
                texto: textoCrudo,
                grupo,
                href: e.getAttribute('href') || '',
                deshabilitado
            };
        })""")
        vistos, links = set(), []
        for l in crudos:
            texto = _texto_limpio(l["texto"])
            grupo = _texto_limpio(l.get("grupo") or "") or None
            href = (l["href"] or "").strip()
            if not texto:
                continue
            deshabilitado = bool(l["deshabilitado"])
            if not deshabilitado and (not href or href in ("#", "javascript:void(0)")):
                continue
            clave = (href, (grupo or "").lower(), texto.lower())
            if clave in vistos:
                continue
            vistos.add(clave)
            links.append({
                "texto": texto,
                "grupo": grupo,
                "href": href,
                "deshabilitado": bool(l["deshabilitado"]),
            })
        return links

    # ---------- encabezado de la pantalla actual ----------

    def breadcrumb(self) -> list:
        items = self.page.locator(S.BREADCRUMB_ITEMS).all_inner_texts()
        return [_texto_limpio(i) for i in items if _texto_limpio(i)]

    def versiones(self) -> dict:
        """Versión de Front y Back, del pie del menú. Si no las encuentra, devuelve {}."""
        renglones = self.page.locator(S.VERSIONES).all_text_contents()
        encontradas = {}
        for r in renglones:
            m = re.search(r"Versi[oó]n (Front|Back):\s*(\S+)", r)
            if m:
                encontradas[m.group(1).lower()] = m.group(2)
        return encontradas

    def textos_de_error_visibles(self) -> list:
        cuerpo = self.page.locator("body").inner_text().lower()
        return [t for t in S.TEXTOS_DE_ERROR if t in cuerpo]
    
    def cartel_de_error(self) -> str:
        """Texto del cartel de error que está abierto (sin sus botones), o "" si no hay ninguno."""
        texto = self.page.evaluate("""([selector, palabras]) => {
            const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
            for (const ventana of document.querySelectorAll(selector)) {
                if (!visible(ventana)) continue;
                const botones = new Set([...ventana.querySelectorAll('button')].map(b => b.innerText.trim()));
                const renglones = ventana.innerText.split('\\n').map(r => r.trim()).filter(r => r && !botones.has(r));
                const texto = renglones.join(' - ');
                if (palabras.some(p => texto.toLowerCase().includes(p))) return texto;
            }
            return '';
        }""", [S.CARTEL, S.TEXTOS_DE_CARTEL])
        return _texto_limpio(texto)

    def _primer_texto_visible(self, selector: str) -> str:
        loc = self.page.locator(selector)
        total = loc.count()
        for i in range(total):
            item = loc.nth(i)
            try:
                if item.is_visible():
                    texto = _texto_limpio(item.inner_text())
                    if texto:
                        return texto
            except Exception:
                continue
        return ""

    def titulo_encabezado(self) -> str:
        return self._primer_texto_visible(S.TITULO_PANTALLA)

    def titulo(self) -> str:
        """El párrafo se mira solo si no hay ningún h1, h2, h3 ni h4 visible."""
        return self.titulo_encabezado() or self._titulo_en_parrafo()

    def _titulo_en_parrafo(self) -> str:
        """Primer párrafo visible del contenido, solo si está arriba de todo: antes de cualquier
        campo, botón, tabla o card. Así no se confunde un texto cualquiera con el título."""
        return _texto_limpio(self.page.evaluate("""contenido => {
            const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
            for (const zona of document.querySelectorAll(contenido)) {
                for (const el of zona.querySelectorAll('p, input, textarea, select, button, table, .MuiCard-root')) {
                    if (!visible(el)) continue;
                    if (el.tagName !== 'P') break;
                    if (el.innerText.trim()) return el.innerText;
                }
            }
            return '';
        }""", S.CONTENIDO))
