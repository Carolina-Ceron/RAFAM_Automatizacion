"""
Recorre un ambiente entero y devuelve una "foto" (diccionario) de lo que encontró:

  menú (aside) -> cada opción -> su pantalla -> cada card -> la pantalla a la que lleva

No completa filtros, no descarga nada, no guarda nada: solo navega y mira.
"""
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from . import selectores as S
from .config import Ambiente, Configuracion
from .paginas.layout import Layout, ruta_relativa
from .paginas.login import PaginaLogin
from .paginas.pagina_cards import PaginaCards
from playwright.sync_api import Error as ErrorNavegador
from playwright.sync_api import TimeoutError as TardoDemasiado

from .seguridad import AccionProhibida, clave_de_excepcion, es_prohibido, ruta_prohibida

class SesionNoIniciada(Exception):
    pass


def _nombre_archivo(texto: str) -> str:
    return re.sub(r"[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ_-]+", "_", texto)[:80].strip("_")


# Si una pantalla no carga: cuánto esperar antes de cada nuevo intento (2 esperas = 3 intentos).
ESPERAS_SEGUNDOS = (10, 30)
FALLAS_SEGUIDAS_MAX = 3


class NoCargo(Exception):
    """La pantalla no se pudo ver, ni reintentando. No dice nada sobre lo que hay adentro."""


def _no_se_vio(e: Exception) -> dict:
    return {"ruta": "", "titulo": "", "breadcrumb": [], "estado": "ERROR", "errores": [str(e)],
            "advertencias": [], "captura": None, "no_se_vio": True}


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
        self._fallas_seguidas = 0

    # ---------- helpers ----------
    def _ir(self, url: str):
        """Carga una pantalla. Si no responde bien, espera y la vuelve a cargar (nunca repite un clic)."""
        if ruta_prohibida(url):
            raise AccionProhibida(f"Ruta prohibida: {url}")
        if self.candado:
            self.candado.revisar_freno()
        ruta = ruta_relativa(url, self.ambiente.url)
        # Con varias fallas seguidas el ambiente está caído: no se espera más en cada pantalla.
        caido = self._fallas_seguidas >= FALLAS_SEGUIDAS_MAX
        esperas = () if caido else ESPERAS_SEGUNDOS
        for intento in range(len(esperas) + 1):
            self.monitor.tomar()            # descarta errores de la pantalla (o del intento) anterior
            motivo = self._cargar(url, 5000 if caido else None)
            if motivo is None:
                self._fallas_seguidas = 0
                self.layout.esperar_carga()
                return
            if intento < len(esperas):
                self._log(f"   {ruta}: {motivo}. Se espera {esperas[intento]} s y se vuelve a cargar")
                self.page.wait_for_timeout(esperas[intento] * 1000)
        self._fallas_seguidas += 1
        self._log(f"   {ruta}: {motivo}. No se pudo ver")
        if self._fallas_seguidas == FALLAS_SEGUIDAS_MAX:
            self._log("   Varias fallas seguidas: no se espera más en cada una")
        raise NoCargo(f"No se pudo ver la pantalla {ruta}: {motivo}")

    def _cargar(self, url: str, limite_ms: int | None) -> str | None:
        """None si cargó bien; si no, el motivo. Deja la página en blanco para el próximo intento."""
        try:
            respuesta = self.page.goto(url, **({"timeout": limite_ms} if limite_ms else {}))
            if respuesta is None or not (respuesta.status == 404 or respuesta.status >= 500):
                return None
            motivo = f"el servidor respondió {respuesta.status}"
        except TardoDemasiado:
            motivo = "no cargó a tiempo"
        except ErrorNavegador as e:
            motivo = str(e).splitlines()[0][:120]
        try:
            self.page.goto("about:blank")
        except ErrorNavegador:
            pass
        return motivo

    def _recargar(self, url: str):
        """Vuelve a la pantalla de las cards después de un clic. Si no carga, la próxima card lo reintenta."""
        try:
            self._ir(url)
        except NoCargo:
            pass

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
        cartel = self.layout.cartel_de_error()
        textos = self.layout.textos_de_error_visibles()
        if cartel and not any(t in cartel.lower() for t in S.TEXTOS_DE_NO_EXISTE):
            # El cartel se guarda como resultado de la pantalla y no corta la corrida. Lo que lo causó
            # (ej. HTTP 500) queda como advertencia. Un 404 sigue siendo un error.
            advertencias += [e for e in errores if e.startswith("HTTP ") and not e.startswith("HTTP 404")]
            errores = [e for e in errores if not e.startswith("HTTP ") or e.startswith("HTTP 404")]
            textos = [t for t in textos if t not in cartel.lower()]
        elif cartel:
            errores.append(f"Cartel de error: {cartel}")
            cartel = ""
        errores += [f"Texto de error en pantalla: '{t}'" for t in textos]
        if not titulo:
            errores.append("La pantalla no muestra título")
        bloqueados = self.candado.tomar() if self.candado else []
        consultas = self.candado.tomar_consultas() if self.candado else []
        if self.candado:
            self.candado.revisar_freno()
        # Las estadísticas y el monitoreo se cortan siempre y no afectan lo que se ve.
        importan = [p for p in bloqueados if " analytics." not in p and " sentry." not in p]
        if importan and errores:
            errores.append("Puede ser por el candado de seguridad, no por RAFAM: se cortaron pedidos")
        foto = {
            "ruta": ruta_relativa(self.page.url, self.ambiente.url),
            "titulo": titulo,
            "breadcrumb": self.layout.breadcrumb(),
            "estado": "ERROR" if errores else "OK",
            "cartel": cartel,
            "cartel_por_candado": bool(cartel and importan),
            "errores": errores,
            "advertencias": advertencias,
            "pedidos_bloqueados": bloqueados,
            "_consultas": consultas,        # se saca al terminar (ver _preguntar_excepciones)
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
            "versiones": self.layout.versiones(),
            "estructura_menu": self.layout.estructura_menu(),
            "menu_aside": menu_aside,
            "opciones": [],
        }
        self._log(f"{len(links)} opciones en el menú")

        for n, link in enumerate(links, 1):
            etiqueta = link.get("ruta_menu") or link["texto"]
            self._log(f"({n}/{len(links)}) {etiqueta}")
            foto["opciones"].append(self._recorrer_opcion(link))
        self._ultima_pasada(foto["opciones"], links)
        foto["pedidos_permitidos"] = self._preguntar_excepciones(foto["opciones"], links)
        foto["pedidos_bloqueados"] = self.candado.todos
        self._log(f"Pedidos cortados por el candado: {sum(self.candado.todos.values())}")
        for pedido, veces in self.candado.todos.items():
            self._log(f"   {veces} x {pedido}")
        for url in foto["pedidos_permitidos"]:
            self._log(f"Permitido por consola en esta corrida: GET {url}")
        self.candado.revisar_freno()        # por si lo intentó la última pantalla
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
            try:
                self._ir(url)
            except NoCargo as e:
                opcion["pantalla"] = _no_se_vio(e)
                return opcion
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

                card["url_pantalla"] = url_pantalla
                opcion["cards"].append(card)
        except Exception as e:  # una pantalla rota no corta el recorrido
            opcion["error_recorrido"] = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
            self._log(f"   !! {opcion['error_recorrido']}")
        return opcion

    # ---------- última pasada ----------
    @staticmethod
    def _sin_ver(x: dict) -> bool:
        return bool((x.get("destino") or {}).get("no_se_vio"))

    def _ultima_pasada(self, opciones: list[dict], links: list[dict]):
        """Vuelve a lo que no se pudo ver. Solo hace los clics que no se habían llegado a hacer."""
        pendientes = []
        for i, op in enumerate(opciones):
            pantalla = op.get("pantalla") or {}
            fallo_servidor = any(e.startswith("HTTP 5") for e in pantalla.get("errores", []) + pantalla.get("advertencias", []))
            cosas = [x for c in op["cards"] for x in [c, *c["opciones"]] if self._sin_ver(x)]
            if pantalla.get("no_se_vio") or fallo_servidor or cosas:
                pendientes.append((i, fallo_servidor))
        if not pendientes:
            return
        self._log(f"Última pasada: {len(pendientes)} pantallas que no se habían podido ver")
        self._fallas_seguidas = 0
        for i, fallo_servidor in pendientes:
            op = opciones[i]
            self._log(f"   {op['ruta_menu']}")
            if not op["cards"]:                     # no se había visto nada: se recorre entera
                opciones[i] = self._recorrer_opcion(links[i])
                continue
            if fallo_servidor:                      # las cards ya se probaron: solo se relee la pantalla
                try:
                    self._ir(urljoin(self.ambiente.url, links[i]["href"]))
                    op["pantalla"] = self._foto_pantalla(op["texto"])
                except NoCargo:
                    pass
            for c in op["cards"]:
                if self._sin_ver(c):
                    c["destino"] = self._probar_card_sin_subopciones(
                        c["url_pantalla"], c["posicion"], c["titulo"], f"{op['texto']}_{c['titulo']}")
                for x in c["opciones"]:
                    if self._sin_ver(x):
                        x["destino"] = self._abrir_opcion_card(
                            c["url_pantalla"], c["posicion"], x["indice"], f"{op['texto']}_{c['titulo']}_{x['texto']}")

    # ---------- excepciones ----------
    def _preguntar_excepciones(self, opciones: list[dict], links: list[dict]) -> list[str]:
        """Pregunta por cada GET de datos que se cortó y vuelve a abrir solo las pantallas de los que se
        permitieron. Va al final para no dejar una pantalla esperando la respuesta."""
        permisos, permitidos = self.candado.permisos, []

        def lugares():
            for i, op in enumerate(opciones):
                yield op["ruta_menu"], op.get("pantalla"), i, None, None
                for c in op["cards"]:
                    yield f"{op['ruta_menu']} > {c['titulo']}", c.get("destino"), i, c, None
                    for x in c["opciones"]:
                        yield f"{op['ruta_menu']} > {c['titulo']} > {x['texto']}", x.get("destino"), i, c, x

        while True:
            pendientes: dict[tuple, tuple[str, list]] = {}
            for lugar in lugares():
                for url in (lugar[1] or {}).get("_consultas", []):
                    clave = clave_de_excepcion(url)
                    if clave not in permisos.respuestas:
                        pendientes.setdefault(clave, (url, []))[1].append(lugar)
            if not pendientes:
                break
            a_reabrir = {}
            for url, donde in pendientes.values():
                if permisos.preguntar(url, [d[0] for d in donde]):
                    permitidos.append(url)
                    a_reabrir.update({d[0]: d for d in donde})
            if a_reabrir and not self._reabrir(list(a_reabrir.values()), opciones, links):
                break
        for lugar in lugares():
            if lugar[1]:
                lugar[1].pop("_consultas", None)
        return permitidos

    def _reabrir(self, donde: list[tuple], opciones: list[dict], links: list[dict]) -> bool:
        """False si no se pudo (ej. la sesión venció mientras se esperaba la respuesta)."""
        try:
            self._ir(self.ambiente.url)
            sigue = self.layout.hay_menu()
        except NoCargo:
            sigue = False
        if not sigue:
            self._log("No se pudieron volver a abrir las pantallas: venció la sesión o el ambiente no responde. "
                      "Queda lo que se había visto, con el pedido cortado")
            return False
        self._log(f"Se vuelven a abrir {len(donde)} pantallas con lo que permitiste")
        enteras = {i for _, _, i, c, _ in donde if c is None}
        for i in enteras:                       # el corte fue en la pantalla de las cards: se recorre entera
            opciones[i] = self._recorrer_opcion(links[i])
        for lugar, _, i, c, x in donde:
            if i in enteras:
                continue
            self._log(f"   {lugar}")
            texto = opciones[i]["texto"]
            if x is None:
                c["destino"] = self._probar_card_sin_subopciones(
                    c["url_pantalla"], c["posicion"], c["titulo"], f"{texto}_{c['titulo']}")
            else:
                x["destino"] = self._abrir_opcion_card(
                    c["url_pantalla"], c["posicion"], x["indice"], f"{texto}_{c['titulo']}_{x['texto']}")
        return True

    def _salir_si_es_de_accion(self, url_pantalla: str):
        """Si un nombre inocente llevó a una pantalla de alta o edición, se va sin tocar nada."""
        if ruta_prohibida(self.page.url):
            ruta = ruta_relativa(self.page.url, self.ambiente.url)
            self._recargar(url_pantalla)
            raise AccionProhibida(f"Llevaba a una pantalla de acción ({ruta}); se salió sin tocar nada")

    def _abrir_opcion_card(self, url_pantalla: str, posicion_card: int, indice_opcion: int, nombre_base: str) -> dict:
        try:
            if self.page.url != url_pantalla:
                try:
                    self._ir(url_pantalla)
                except NoCargo as e:        # no se llegó a hacer clic: se puede probar en la última pasada
                    return _no_se_vio(e)
            self.monitor.tomar()
            self.cards.abrir_opcion_card(posicion_card, indice_opcion)
            self.layout.esperar_carga()
            self._salir_si_es_de_accion(url_pantalla)
            foto = self._foto_pantalla(nombre_base)
            if self.page.url == url_pantalla:
                if not foto["cartel"]:          # si mostró un cartel, ese es el resultado
                    foto["estado"] = "ERROR"
                    foto["errores"].append("Se hizo clic en la opción y no abrió otra pantalla")
                self._recargar(url_pantalla)  # por si quedó algo abierto encima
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
                try:
                    self._ir(url_pantalla)
                except NoCargo as e:        # no se llegó a hacer clic: se puede probar en la última pasada
                    return _no_se_vio(e)
            self.monitor.tomar()
            self.cards.abrir_card(posicion_card)
            self.layout.esperar_carga()
            self._salir_si_es_de_accion(url_pantalla)
            foto = self._foto_pantalla(nombre_base)
            if self.page.url == url_pantalla:
                if not foto["cartel"]:          # si mostró un cartel, ese es el resultado
                    foto["estado"] = "ERROR"
                    foto["errores"].append("Se hizo clic en la card y no abrió otra pantalla")
                self._recargar(url_pantalla)  # por si quedó algo abierto encima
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
