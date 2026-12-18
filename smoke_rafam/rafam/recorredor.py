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
from .seguridad import AccionProhibida, es_prohibido, ruta_prohibida

class SesionNoIniciada(Exception):
    pass


def _nombre_archivo(texto: str) -> str:
    return re.sub(r"[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ_-]+", "_", texto)[:80].strip("_")


def _armar_opciones_menu(links: list[dict]) -> list[dict]:
    """Opciones del aside en orden. Antes de los links de cada grupo agrega el título del
    grupo (ej. 'Presupuesto'): no lleva a ninguna pantalla, pero su nombre también se controla."""
    ya_estan = {l["texto"].lower() for l in links if not l.get("grupo")}
    opciones = []
    for l in links:
        grupo = l.get("grupo")
        if grupo and grupo.lower() not in ya_estan:
            ya_estan.add(grupo.lower())
            opciones.append({"tipo": "grupo", "texto": grupo, "grupo": None,
                             "ruta_menu": grupo, "href": "", "deshabilitado": False})
        opciones.append({
            "tipo": "link" if l["href"] else "grupo",
            "texto": l["texto"],
            "grupo": grupo,
            "ruta_menu": f"{grupo} > {l['texto']}" if grupo else l["texto"],
            "href": l["href"],
            "deshabilitado": l["deshabilitado"],
        })
    return opciones


class Recorredor:
    def __init__(self, page, monitor, conf: Configuracion, ambiente: Ambiente,
                 carpeta_capturas: Path, carpeta_reporte: Path):
        self.page, self.monitor, self.conf, self.ambiente = page, monitor, conf, ambiente
        self.candado = monitor.candado
        self.layout = Layout(page, conf.timeout_ms, self.candado)
        self.cards = PaginaCards(page, self.candado)
        self.carpeta_capturas = carpeta_capturas
        self.carpeta_reporte = carpeta_reporte
        self.contador = 0

    # ---------- helpers ----------
    def _ir(self, url: str):
        if ruta_prohibida(url):
            raise AccionProhibida(f"Ruta prohibida: {url}")
        self.monitor.tomar()  # descarta errores de la pantalla anterior
        self.page.goto(url)
        self.layout.esperar_carga()

    def _esperar_titulo(self, maximo_ms: int = 6000, pausa_ms: int = 300, espera_parrafo_ms: int = 2400) -> str:
        """Algunas pantallas muestran el título un rato después de cargar. Un título de verdad
        (h1 a h4) siempre gana: un párrafo se acepta solo si en 2,4 segundos no apareció ninguno."""
        for pasado in range(0, maximo_ms, pausa_ms):
            titulo = self.layout.titulo_encabezado()
            if not titulo and pasado >= espera_parrafo_ms:
                titulo = self.layout.titulo()
            if titulo:
                return titulo
            self.page.wait_for_timeout(pausa_ms)
        return self.layout.titulo()

    def _foto_pantalla(self, nombre: str) -> dict:
        """Lo que se compara de cada pantalla."""
        titulo = self._esperar_titulo()
        errores, advertencias = self.monitor.tomar()
        errores += [f"Texto de error en pantalla: '{t}'" for t in self.layout.textos_de_error_visibles()]
        if not titulo:
            errores.append("La pantalla no muestra título")
        bloqueados = self.candado.tomar() if self.candado else []
        # Las estadísticas y el monitoreo se cortan siempre y no afectan lo que se ve.
        importan = [p for p in bloqueados if " analytics." not in p and " sentry." not in p]
        if importan and errores:
            errores.append("Puede ser por el candado de seguridad, no por RAFAM: se cortaron pedidos")
        foto = {
            "ruta": ruta_relativa(self.page.url, self.ambiente.url),
            "titulo": titulo,
            "breadcrumb": self.layout.breadcrumb(),
            "estado": "ERROR" if errores else "OK",
            "errores": errores,
            "advertencias": advertencias,
            "pedidos_bloqueados": bloqueados,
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
        """Lee el menú directo de la página (sin IA), para que dé siempre el mismo resultado."""
        if not self.layout.hay_menu():
            return {"total_links_detectados": 0, "capturas": [],
                    "observaciones": "Sin menú autenticado (posible pantalla de login)"}, []

        capturas = self.layout.capturar_aside(self.carpeta_capturas / "aside", prefijo="aside")
        opciones = _armar_opciones_menu(self.layout.links_menu())

        # Control: cada renglón que se ve en el aside tiene que estar en la lista.
        renglones = self.layout.estructura_menu()
        if len(renglones) != len(opciones):
            self._log(f"?? El aside muestra {len(renglones)} renglones y se leyeron {len(opciones)}: revisar a mano")
        return {
            "total_links_detectados": len(opciones),
            "observaciones": "Leído directo de la página",
            "capturas": [p.relative_to(self.carpeta_reporte).as_posix() for p in capturas],
        }, opciones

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
        self.candado.cerrar()               # desde acá solo se puede leer
        self._ir(self.ambiente.url)         # recarga, para que toda la página quede bajo el candado
        self._log("Candado cerrado: solo lectura")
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
        self._log(f"{len(links)} opciones en el menú")

        for n, link in enumerate(links, 1):
            etiqueta = link.get("ruta_menu") or link["texto"]
            self._log(f"({n}/{len(links)}) {etiqueta}")
            foto["opciones"].append(self._recorrer_opcion(link))
        foto["pedidos_bloqueados"] = self.candado.todos
        self._log(f"Pedidos cortados por el candado: {sum(self.candado.todos.values())}")
        for pedido, veces in self.candado.todos.items():
            self._log(f"   {veces} x {pedido}")
        return foto

    def _recorrer_opcion(self, link: dict) -> dict:
        href = (link.get("href") or "").strip()
        ruta = ruta_relativa(urljoin(self.ambiente.url, href), self.ambiente.url) if href else ""
        opcion = {
            "tipo": link.get("tipo", "link"),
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
        if es_prohibido(link["texto"]) or ruta_prohibida(href):
            opcion["no_se_abre"] = True
            self._log("   No se abre por seguridad")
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
                    if op_card["no_se_abre"]:
                        self._log(f"   No se abre por seguridad: {card['titulo']} > {op_card['texto']}")
                        item["destino"] = None
                    elif op_card["estado"] != "deshabilitada" and card["estado"] != "deshabilitada":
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
                if card["no_se_abre"] and not opciones_recorridas:
                    self._log(f"   No se abre por seguridad: {card['titulo']}")
                elif card["estado"] != "deshabilitada" and not opciones_recorridas:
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

    def _salir_si_es_de_accion(self, url_pantalla: str):
        """Si un nombre inocente llevó a una pantalla de alta o edición, se va sin tocar nada."""
        if ruta_prohibida(self.page.url):
            ruta = ruta_relativa(self.page.url, self.ambiente.url)
            self._ir(url_pantalla)
            raise AccionProhibida(f"Llevaba a una pantalla de acción ({ruta}); se salió sin tocar nada")

    def _abrir_opcion_card(self, url_pantalla: str, posicion_card: int, indice_opcion: int, nombre_base: str) -> dict:
        try:
            if self.page.url != url_pantalla:
                self._ir(url_pantalla)
            self.monitor.tomar()
            self.cards.abrir_opcion_card(posicion_card, indice_opcion)
            self.layout.esperar_carga()
            self._salir_si_es_de_accion(url_pantalla)
            foto = self._foto_pantalla(nombre_base)
            if self.page.url == url_pantalla:
                foto["estado"] = "ERROR"
                foto["errores"].append("Se hizo clic en la opción y no abrió otra pantalla")
                self._ir(url_pantalla)  # recarga, por si quedó algo abierto encima
            return foto
        except Exception as e:
            return {
                "estado": "ERROR",
                "errores": [f"No se pudo abrir la opción de card: {type(e).__name__}: {str(e).splitlines()[0][:150]}"],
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
            self._salir_si_es_de_accion(url_pantalla)
            foto = self._foto_pantalla(nombre_base)
            if self.page.url == url_pantalla:
                foto["estado"] = "ERROR"
                foto["errores"].append("Se hizo clic en la card y no abrió otra pantalla")
                self._ir(url_pantalla)  # recarga, por si quedó algo abierto encima
            return foto
        except Exception as e:
            return {
                "estado": "ERROR",
                "errores": [f"No se pudo abrir la card '{titulo_card}': {type(e).__name__}: {str(e).splitlines()[0][:150]}"],
                "ruta": "",
                "titulo": "",
                "breadcrumb": [],
                "advertencias": [],
            }
