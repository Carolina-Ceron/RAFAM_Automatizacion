"""
Recorre un ambiente entero y devuelve una "foto" (diccionario) de lo que encontró:

  menú (aside) -> cada opción -> su pantalla -> cada card -> la pantalla a la que lleva

No completa filtros, no descarga nada, no guarda nada: solo navega y mira.
"""
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from .config import Ambiente, Configuracion
from .paginas.layout import Layout, ruta_relativa
from .paginas.login import PaginaLogin
from .paginas.pagina_cards import PaginaCards
from . import selectores as S
from .analizador_ia import AnalizadorRAFAMIA

class SesionNoIniciada(Exception):
    pass


def _nombre_archivo(texto: str) -> str:
    return re.sub(r"[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ_-]+", "_", texto)[:80].strip("_")

def _clave_menu(grupo: str | None, texto: str) -> tuple[str, str]:
    return ((grupo or "").strip().lower(), (texto or "").strip().lower())


def _enlazar_menu_ia_con_dom(items_ia: list[dict], links_dom: list[dict], textos_prohibidos: list[str]) -> list[dict]:
    """Combina los ítems de la IA con los href del DOM priorizando (grupo, texto)."""
    mapa_exacto: dict[tuple[str, str], dict] = {}
    mapa_por_texto: dict[str, list[dict]] = {}

    for l in links_dom:
        clave = _clave_menu(l.get("grupo"), l.get("texto", ""))
        mapa_exacto.setdefault(clave, l)
        mapa_por_texto.setdefault(clave[1], []).append(l)

    usados_por_texto: dict[str, int] = {}
    resultado: list[dict] = []

    for item in items_ia:
        texto = re.sub(r"\s+", " ", item.get("texto") or "").strip()
        grupo = re.sub(r"\s+", " ", item.get("grupo") or "").strip() or None
        if not texto:
            continue
        if any(p in texto.lower() for p in textos_prohibidos):
            continue

        clave = _clave_menu(grupo, texto)
        match_dom = mapa_exacto.get(clave)

        if not match_dom and clave[1] in mapa_por_texto:
            candidatos = mapa_por_texto[clave[1]]
            idx = usados_por_texto.get(clave[1], 0)
            if idx < len(candidatos):
                match_dom = candidatos[idx]
                usados_por_texto[clave[1]] = idx + 1

        href = (match_dom or {}).get("href", "")
        deshabilitado_dom = bool((match_dom or {}).get("deshabilitado", False))
        deshabilitado_ia = not bool(item.get("habilitado", True))
        deshabilitado_final = deshabilitado_ia or deshabilitado_dom
        item["habilitado"] = not deshabilitado_final
        ruta_menu = f"{grupo} > {texto}" if grupo else texto

        resultado.append({
            "texto": texto,
            "grupo": grupo,
            "ruta_menu": ruta_menu,
            "href": href,
            "deshabilitado": deshabilitado_final,
        })

    # --- CAMBIO 1: rescatar ítems del DOM que la IA haya omitido ---
    claves_incluidas = {_clave_menu(r["grupo"], r["texto"]) for r in resultado}
    for l in links_dom:
        texto = re.sub(r"\s+", " ", l.get("texto") or "").strip()
        grupo = re.sub(r"\s+", " ", l.get("grupo") or "").strip() or None
        if not texto:
            continue
        if any(p in texto.lower() for p in textos_prohibidos):
            continue
        clave = _clave_menu(grupo, texto)
        href = (l.get("href") or "").strip()
        deshabilitado = bool(l.get("deshabilitado", False))
        if clave not in claves_incluidas:
            if href and not deshabilitado:
                claves_incluidas.add(clave)
                resultado.append({
                    "texto": texto,
                    "grupo": grupo,
                    "ruta_menu": f"{grupo} > {texto}" if grupo else texto,
                    "href": href,
                    "deshabilitado": False,
                })
            elif deshabilitado:
                claves_incluidas.add(clave)
                resultado.append({
                    "texto": texto,
                    "grupo": grupo,
                    "ruta_menu": f"{grupo} > {texto}" if grupo else texto,
                    "href": "",
                    "deshabilitado": True,
                })
    return resultado

class Recorredor:
    def __init__(self, page, monitor, conf: Configuracion, ambiente: Ambiente,
                 carpeta_capturas: Path, carpeta_reporte: Path,
                 ia: AnalizadorRAFAMIA | None = None):
        self.page, self.monitor, self.conf, self.ambiente = page, monitor, conf, ambiente
        self.layout = Layout(page, conf.timeout_ms)
        self.cards = PaginaCards(page)
        self.carpeta_capturas = carpeta_capturas
        self.carpeta_reporte = carpeta_reporte
        self.contador = 0
        if ia is not None:
            self.ia = ia
        else:
            try:
                self.ia = AnalizadorRAFAMIA()
            except Exception as exc:
                self._log(f"IA no inicializada ({exc}); se usa solo DOM")
                self.ia = None

    # ---------- helpers ----------
    def _ir(self, url: str):
        self.monitor.tomar()  # descarta errores de la pantalla anterior
        self.page.goto(url)
        self.layout.esperar_carga()

    def _foto_pantalla(self, nombre: str) -> dict:
        """Lo que se compara de cada pantalla."""
        errores, advertencias = self.monitor.tomar()
        errores += [f"Texto de error en pantalla: '{t}'" for t in self.layout.textos_de_error_visibles()]
        titulo = self.layout.titulo()
        if not titulo:
            errores.append("La pantalla no muestra título")
        foto = {
            "ruta": ruta_relativa(self.page.url, self.ambiente.url),
            "titulo": titulo,
            "breadcrumb": self.layout.breadcrumb(),
            "estado": "ERROR" if errores else "OK",
            "errores": errores,
            "advertencias": advertencias,
            "captura": None,
        }
        if self.conf.capturas:
            self.contador += 1
            self.page.evaluate("window.scrollTo(0, 0)")
            self.page.wait_for_timeout(150)
            archivo = self.carpeta_capturas / f"{self.contador:03d}_{_nombre_archivo(nombre)}.png"
            for intento in range(3):
                try:
                    self.page.screenshot(path=str(archivo))
                    foto["captura"] = archivo.relative_to(self.carpeta_reporte).as_posix()
                    break
                except OSError:
                    if intento == 2:
                        raise
                    self.page.wait_for_timeout(250)
        return foto


    def _obtener_menu_aside(self) -> tuple[dict, list[dict]]:
        if not self.layout.hay_menu():
            vacio = {
                "total_links_detectados": 0,
                "items": [],
                "observaciones": "Sin menú autenticado (posible pantalla de login)",
                "capturas": [],
            }
            return vacio, []

        capturas = self.layout.capturar_aside(self.carpeta_capturas / "aside", prefijo="aside")
        links_dom = self.layout.links_menu()

        analisis_ia = None
        if self.ia and capturas:
            try:
                analisis_ia = self.ia.analizar_menu_aside(capturas)
                analisis_ia["capturas"] = [
                    p.relative_to(self.carpeta_reporte).as_posix() for p in capturas
                ]
            except Exception as exc:
                self._log(f"Aviso analizando menú con IA: {exc}")

        if analisis_ia and analisis_ia.get("items"):
            opciones = _enlazar_menu_ia_con_dom(
                analisis_ia["items"],
                links_dom,
                S.TEXTOS_PROHIBIDOS,
            )
            return analisis_ia, opciones

        respaldo_menu = {
            "total_links_detectados": len(links_dom),
            "items": [],
            "observaciones": "Obtenido desde DOM sin análisis IA",
            "capturas": [p.relative_to(self.carpeta_reporte).as_posix() for p in capturas],
        }
        opciones_dom = [
            {
                "texto": l["texto"],
                "grupo": l.get("grupo"),
                "ruta_menu": f"{l['grupo']} > {l['texto']}" if l.get("grupo") else l["texto"],
                "href": l["href"],
                "deshabilitado": l["deshabilitado"],
            }
            for l in links_dom
        ]
        return respaldo_menu, opciones_dom
    
    
    def _log(self, msg):
        print(f"  [{self.ambiente.nombre}] {msg}", flush=True)

    # ---------- pasos ----------
    def iniciar(self):
        self._ir(self.ambiente.url)
        print(self.ambiente)
        # if not self.layout.hay_menu() and self.ambiente.usuario:
        if self.ambiente.usuario:
            self._log("Iniciando sesión con usuario de .env")
            PaginaLogin(self.page).ingresar(self.ambiente.usuario, self.ambiente.clave)
            self.layout.esperar_carga()
        if not self.layout.hay_menu():
            self._log("Esperando login manual")
            PaginaLogin(self.page).esperar_login_manual()
            self.layout.esperar_carga()

    def recorrer(self) -> dict:
        self.carpeta_capturas.mkdir(parents=True, exist_ok=True)
        self.iniciar()
        self.layout.expandir_menu()
        menu_aside, links = self._obtener_menu_aside()
        foto = {
            "ambiente": self.ambiente.nombre,
            "url": self.ambiente.url,
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "estructura_menu": self.layout.estructura_menu(),
            "menu_aside": menu_aside,
            "opciones": [],
        }
        self._log(f"{len(links)} opciones en el menú (total IA: {menu_aside.get('total_links_detectados', len(links))})")

        for n, link in enumerate(links, 1):
            etiqueta = link.get("ruta_menu") or link["texto"]
            self._log(f"({n}/{len(links)}) {etiqueta}")
            foto["opciones"].append(self._recorrer_opcion(link))
        return foto

    def _recorrer_opcion(self, link: dict) -> dict:
        href = (link.get("href") or "").strip()
        ruta = ruta_relativa(urljoin(self.ambiente.url, href), self.ambiente.url) if href else ""
        opcion = {
            "texto": link["texto"],
            "grupo": link.get("grupo"),
            "ruta_menu": link.get("ruta_menu") or link["texto"],
            "ruta": ruta,
            "deshabilitado": bool(link.get("deshabilitado")),
            "pantalla": None,
            "cards": [],
        }
        if opcion["deshabilitado"] or not href:
            return opcion

        url = urljoin(self.ambiente.url, href)
        try:
            self._ir(url)
            url_pantalla = self.page.url
            opcion["pantalla"] = self._foto_pantalla(link["texto"])

            cards_leidas = self.cards.leer_cards()
            for card in cards_leidas:
                if card["estado"] == "dudosa":
                    self._log(f"   ?? Revisar a mano el estado de la card '{card['titulo']}'")
                opciones_recorridas = []
                for op_card in card["opciones"]:
                    item = dict(op_card)
                    if op_card["estado"] != "deshabilitada" and card["estado"] != "deshabilitada":
                        item["destino"] = self._abrir_opcion_card(
                            url_pantalla=url_pantalla,
                            posicion_card=card["posicion"],
                            indice_opcion=op_card["indice"],
                            nombre_base=f"{link['texto']}_{card['titulo']}_{op_card['texto']}",
                        )
                    else:
                        item["destino"] = None
                    opciones_recorridas.append(item)

                card["opciones"] = opciones_recorridas
                card["destino"] = None

                # --- CAMBIO 2: probar clic en cards habilitadas sin subopciones ---
                if card["estado"] != "deshabilitada" and not opciones_recorridas:
                    card["destino"] = self._probar_card_sin_subopciones(
                        url_pantalla=url_pantalla,
                        posicion_card=card["posicion"],
                        titulo_card=card["titulo"],
                        nombre_base=f"{link['texto']}_{card['titulo']}",
                    )

                opcion["cards"].append(card)
        except Exception as e:  # una pantalla rota no corta el recorrido
            opcion["error_recorrido"] = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
            self._log(f"   !! {opcion['error_recorrido']}")
        return opcion

    def _abrir_opcion_card(self, url_pantalla: str, posicion_card: int, indice_opcion: int, nombre_base: str) -> dict:
        try:
            if self.page.url != url_pantalla:
                self._ir(url_pantalla)
            self.monitor.tomar()
            self.cards.abrir_opcion_card(posicion_card, indice_opcion)
            self.layout.esperar_carga()
            foto = self._foto_pantalla(nombre_base)
            if self.page.url == url_pantalla:
                foto["estado"] = "ERROR"
                foto["errores"].append("Se hizo clic en la opción y no abrió otra pantalla")
                self._ir(url_pantalla)  # recarga, por si quedó algo abierto encima
            return foto
        except Exception as e:
            return {
                "estado": "ERROR",
                "errores": [f"No se pudo abrir la opción de card: {type(e).__name__}"],
                "ruta": "",
                "titulo": "",
                "breadcrumb": [],
                "advertencias": [],
            }
            

    def _probar_card_sin_subopciones(self, url_pantalla: str, posicion_card: int, titulo_card: str, nombre_base: str) -> dict:
        """Entra a una card que es un link en sí misma. Si no abre nada, queda anotado como error."""
        try:
            if self.page.url != url_pantalla:
                self._ir(url_pantalla)
            self.monitor.tomar()
            self.cards.abrir_card(posicion_card)
            self.layout.esperar_carga()
            foto = self._foto_pantalla(nombre_base)
            if self.page.url == url_pantalla:
                foto["estado"] = "ERROR"
                foto["errores"].append("Se hizo clic en la card y no abrió otra pantalla")
                self._ir(url_pantalla)  # recarga, por si quedó algo abierto encima
            return foto
        except Exception as e:
            return {
                "estado": "ERROR",
                "errores": [f"No se pudo abrir la card '{titulo_card}': {type(e).__name__}"],
                "ruta": "",
                "titulo": "",
                "breadcrumb": [],
                "advertencias": [],
            }
