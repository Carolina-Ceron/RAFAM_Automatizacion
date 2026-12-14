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


class SesionNoIniciada(Exception):
    pass


def _nombre_archivo(texto: str) -> str:
    return re.sub(r"[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ_-]+", "_", texto)[:80].strip("_")


class Recorredor:
    def __init__(self, page, monitor, conf: Configuracion, ambiente: Ambiente,
                 carpeta_capturas: Path, carpeta_reporte: Path):
        self.page, self.monitor, self.conf, self.ambiente = page, monitor, conf, ambiente
        self.layout = Layout(page, conf.timeout_ms)
        self.cards = PaginaCards(page)
        self.carpeta_capturas = carpeta_capturas
        self.carpeta_reporte = carpeta_reporte  # las capturas se guardan con ruta relativa a esta carpeta
        self.contador = 0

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
        }
        if self.conf.capturas:
            self.contador += 1
            archivo = self.carpeta_capturas / f"{self.contador:03d}_{_nombre_archivo(nombre)}.png"
            self.page.screenshot(path=str(archivo))
            foto["captura"] = archivo.relative_to(self.carpeta_reporte).as_posix()
        return foto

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
        foto = {
            "ambiente": self.ambiente.nombre,
            "url": self.ambiente.url,
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "estructura_menu": self.layout.estructura_menu(),
            "opciones": [],
        }
        links = self.layout.links_menu()
        self._log(f"{len(links)} opciones en el menú")

        for n, link in enumerate(links, 1):
            self._log(f"({n}/{len(links)}) {link['texto']}")
            foto["opciones"].append(self._recorrer_opcion(link))
        return foto

    def _recorrer_opcion(self, link: dict) -> dict:
        url = urljoin(self.ambiente.url, link["href"])
        opcion = {
            "texto": link["texto"],
            "ruta": ruta_relativa(url, self.ambiente.url),
            "deshabilitado": link["deshabilitado"],
            "pantalla": None,
            "cards": [],
        }
        if link["deshabilitado"]:
            return opcion
        try:
            self._ir(url)
            url_pantalla = self.page.url
            opcion["pantalla"] = self._foto_pantalla(link["texto"])

            cards_leidas = self.cards.leer_cards()
            for card in cards_leidas:
                opciones_recorridas = []
                for op_card in card["opciones"]:
                    item = dict(op_card)
                    if op_card["habilitado"]:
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
            return self._foto_pantalla(nombre_base)
        except Exception as e:
            return {
                "estado": "ERROR",
                "errores": [f"No se pudo abrir la opción de card: {type(e).__name__}"],
                "ruta": "",
                "titulo": "",
                "breadcrumb": [],
                "advertencias": [],
            }