import os
import time
from pathlib import Path
from typing import Literal
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field
import random

load_dotenv()

MODELO_DEFAULT = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


# --- Esquemas estructurados (Salida JSON controlada) ---

class OpcionCardIA(BaseModel):
    texto: str
    estado: Literal["habilitada", "deshabilitada", "en_desarrollo", "desconocido"] = "desconocido"
    tiene_icono_info: bool = False


class CardDetectadaIA(BaseModel):
    titulo: str
    descripcion: str = ""
    estado: Literal["habilitada", "deshabilitada", "en_desarrollo", "desconocido"] = "desconocido"
    tiene_icono_info: bool = False
    opciones: list[OpcionCardIA] = Field(default_factory=list)


class AnalisisCardsPantalla(BaseModel):
    titulo_pantalla: str = ""
    breadcrumb: str = ""
    cantidad_cards_detectadas: int = 0
    cantidad_cards_dom_referencia: int | None = None
    posible_card_cortada: bool = False
    cards: list[CardDetectadaIA] = Field(default_factory=list)
    observaciones: str = ""


class BotonAccionIA(BaseModel):
    texto: str
    habilitado: bool = True


class AnalisisFuncionalidadPantalla(BaseModel):
    titulo_pantalla: str = ""
    breadcrumb: str = ""
    botones_accion: list[BotonAccionIA] = Field(default_factory=list)
    filtros_visibles: list[str] = Field(default_factory=list)
    tiene_tabla: bool = False
    columnas_tabla: list[str] = Field(default_factory=list)
    estado_datos: Literal["con_registros", "sin_datos", "error_visible", "sin_tabla"] = "sin_tabla"
    mensajes_alerta_o_error: list[str] = Field(default_factory=list)
    observaciones: str = ""


class DiferenciaVisualIA(BaseModel):
    tipo: Literal[
        "card_faltante",
        "card_extra",
        "cambio_estado",
        "opcion_faltante",
        "componente_faltante",
        "layout_o_texto",
        "otro",
    ]
    severidad: Literal["alta", "media", "baja"] = "media"
    elemento: str
    detalle: str


class ComparacionVisualIA(BaseModel):
    son_equivalentes: bool = False
    resumen: str = ""
    diferencias: list[DiferenciaVisualIA] = Field(default_factory=list)


# --- Cliente y funciones ---

class ItemMenuIA(BaseModel):
    texto: str
    grupo: str | None = None
    habilitado: bool = True


class AnalisisMenuAside(BaseModel):
    total_links_detectados: int = 0
    items: list[ItemMenuIA] = Field(default_factory=list)
    observaciones: str = ""


class AnalizadorRAFAMIA:
    def __init__(self, api_key: str | None = None, modelo: str = MODELO_DEFAULT):
        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise ValueError("Falta GEMINI_API_KEY en el entorno o archivo .env")
        self.client = genai.Client(api_key=key)
        self.modelo = modelo

    def analizar_menu_aside(self, rutas_imagenes: list[str | Path]) -> dict:
        """Extrae links, pertenencia a grupo, estado habilitado/deshabilitado y conteo."""
        prompt = """
Sos un asistente de QA analizando la captura del menú lateral (aside) de RAFAM2.
Si hay varias capturas por scroll vertical del menú, consolida todos los ítems/links sin duplicar.

Para cada ítem/link visible indicá:
- texto: texto exacto del link o ítem (ej. 'Inicio', 'Reportes', 'Proveedores', 'Bienes Físicos')
- grupo: nombre del grupo desplegable padre si está dentro de uno (ej. 'Planificación', 'Presupuesto', 'Contrataciones', 'Contabilidad'), o null si es un link directo de primer nivel
- habilitado: true si se ve activo/seleccionable, false si se ve atenuado/gris/deshabilitado (por ejemplo en gris apagado sin acción).

No incluyas como ítem los encabezados de grupo que solo despliegan submenús si no son links en sí mismos.
Indicá en 'total_links_detectados' la cantidad total de elementos en 'items'.
""".strip()

        contenidos = [*self._cargar_imagenes(rutas_imagenes), prompt]
        respuesta = self._generar_con_reintentos(
            contents=contenidos,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AnalisisMenuAside,
                temperature=0.0,
            ),
        )
        datos = AnalisisMenuAside.model_validate_json(respuesta.text or "{}").model_dump()
        datos["total_links_detectados"] = len(datos.get("items", []))
        return datos

    def _generar_con_reintentos(
        self,
        contents: list,
        config: types.GenerateContentConfig,
        intentos: int = 5,
        espera_inicial: float = 3.0,
    ):
        espera = espera_inicial
        for intento in range(1, intentos + 1):
            try:
                return self.client.models.generate_content(
                    model=self.modelo,
                    contents=contents,
                    config=config,
                )
            except errors.APIError as exc:
                codigo = getattr(exc, "code", None)
                es_temporal = codigo in {429, 500, 502, 503, 504} or "UNAVAILABLE" in str(exc)
                if not es_temporal or intento == intentos:
                    raise
                pausa = espera + random.uniform(0.2, 1.0)
                print(
                    f"[IA] {codigo or '503'} temporal en intento {intento}/{intentos}; "
                    f"reintentando en {pausa:.1f}s..."
                )
                time.sleep(pausa)
                espera *= 2

    def _cargar_imagenes(self, rutas_imagenes: list[str | Path]) -> list[types.Part]:
        partes: list[types.Part] = []
        for ruta in rutas_imagenes:
            p = Path(ruta)
            suffix = p.suffix.lower()
            mime = "image/jpeg" if suffix in {".jpg", ".jpeg"} else "image/png"
            partes.append(
                types.Part.from_bytes(data=p.read_bytes(), mime_type=mime)
            )
        return partes

    def analizar_pantalla_cards(
        self,
        rutas_imagenes: list[str | Path],
        total_cards_dom: int | None = None,
    ) -> dict:
        """Prompt 1: Extrae cards, estados, íconos (i) y todas las opciones internas."""
        if total_cards_dom is not None:
            regla_conteo = (
                f"REFERENCIA OBLIGATORIA DEL DOM: en esta vista existen exactamente {total_cards_dom} cards (.MuiCard-root). "
                f"La lista 'cards' DEBE contener {total_cards_dom} elementos (salvo que en la captura falte scroll y quede alguna fuera de cuadro, en cuyo caso indicá 'posible_card_cortada': true). "
                "Revisá especialmente la última fila y la columna derecha para no omitir ninguna card."
            )
        else:
            regla_conteo = (
                "Contá con cuidado TODAS las cards visibles en la pantalla (revisando ambas columnas y la fila inferior) "
                "y asegurate de incluir cada una en la lista 'cards'."
            )

        prompt = f"""
Sos un asistente de QA analizando capturas de una pantalla de módulos/cards de RAFAM2 (Material UI).
{regla_conteo}

Si hay varias imágenes de la misma pantalla (por scroll), consolidá todas las cards en orden sin duplicar cards repetidas por solapamiento.

Para cada card indicá:
- titulo: título exacto visible
- descripcion: texto descriptivo debajo del título si tiene
- estado:
  - 'habilitada' si la card se ve activa/normal
  - 'deshabilitada' si la card completa se ve atenuada/gris sin acción activa
  - 'en_desarrollo' si muestra aviso de desarrollo/restricción
- tiene_icono_info: true ÚNICAMENTE si hay un ícono circular pequeño con la letra 'i' adentro cerca del título o encabezado de esa card. Si no ves un círculo con 'i', poné false.
- opciones: lista de TODOS los ítems/botones/links listados debajo de la descripción dentro de la card (tanto los que están en negrita como 'Por Estado' o 'Estado de Ejecución', como los que están en texto normal o gris). Para cada opción indicá:
  - texto: texto exacto de la opción
  - estado: 'habilitada' si se ve activa/negrita, 'deshabilitada' si se ve gris/atenuada, 'en_desarrollo' si es claro que está en desarrollo/restringida
  - tiene_icono_info: true ÚNICAMENTE si hay un ícono circular pequeño con la letra 'i' adentro justo a la derecha de ESA opción. Si no lo ves, poné false.

Indicá también en 'posible_card_cortada' si alguna card queda cortada en el borde de la captura.
""".strip()

        contenidos = [*self._cargar_imagenes(rutas_imagenes), prompt]
        respuesta = self._generar_con_reintentos(
            contents=contenidos,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AnalisisCardsPantalla,
                temperature=0.0,
            ),
        )
        datos = AnalisisCardsPantalla.model_validate_json(respuesta.text or "{}").model_dump()
        datos["cantidad_cards_detectadas"] = len(datos.get("cards", []))
        if total_cards_dom is not None:
            datos["cantidad_cards_dom_referencia"] = total_cards_dom
        return datos

    def analizar_pantalla_funcionalidad(
        self,
        rutas_imagenes: list[str | Path],
    ) -> dict:
        """Prompt 2: Analiza título, botones, filtros, tabla/columnas y alertas de una pantalla operativa."""
        prompt = """
Sos un asistente de QA analizando una pantalla de funcionalidad de RAFAM2.
Extraé de la(s) captura(s):
- titulo_pantalla y breadcrumb si se ven
- botones_accion: botones principales de la pantalla (por ejemplo: Nuevo, Buscar, Filtrar, Descargar listado, Exportar, Guardar, Volver) indicando si se ven habilitados o deshabilitados
- filtros_visibles: nombres/etiquetas de campos de filtro o búsqueda
- tiene_tabla y columnas_tabla: encabezados de columnas si hay grilla/tabla
- estado_datos: 'con_registros', 'sin_datos', 'error_visible' o 'sin_tabla'
- mensajes_alerta_o_error: cualquier cartel de error, advertencia o mensaje de validación visible.
""".strip()

        contenidos = [*self._cargar_imagenes(rutas_imagenes), prompt]
        respuesta = self._generar_con_reintentos(
            contents=contenidos,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AnalisisFuncionalidadPantalla,
                temperature=0.1,
            ),
        )
        return AnalisisFuncionalidadPantalla.model_validate_json(respuesta.text or "{}").model_dump()

    def comparar_capturas_visualmente(
        self,
        imagenes_base: list[str | Path],
        imagenes_objetivo: list[str | Path],
        nombre_base: str = "test",
        nombre_objetivo: str = "otro_ambiente",
        contexto_extra: str = "",
    ) -> dict:
        """Prompt 3: Compara capturas de referencia (base) vs otro ambiente y lista diferencias."""
        extra = f"\nContexto adicional: {contexto_extra}" if contexto_extra else ""
        prompt = f"""
Sos un analista de QA comparando una pantalla de RAFAM2 entre dos ambientes.
Primero te paso la(s) captura(s) de referencia ({nombre_base}) y luego la(s) captura(s) del ambiente a verificar ({nombre_objetivo}).
Identificá diferencias relevantes para testing funcional/visual:
- cards que están en {nombre_base} y faltan en {nombre_objetivo} (indicando su título exacto) o cards extra
- opciones internas o botones que faltan o cambiaron de estado (habilitado/deshabilitado)
- cambios en títulos, columnas, alertas o layout roto.
- Ignorá diferencias normales de datos de prueba, fecha/hora o el badge/indicador de nombre de ambiente (como TST/TEST vs DEV) si no afectan la estructura ni los componentes.{extra}
""".strip()

        contenidos = [
            f"Capturas de referencia ({nombre_base}):",
            *self._cargar_imagenes(imagenes_base),
            f"Capturas a comparar ({nombre_objetivo}):",
            *self._cargar_imagenes(imagenes_objetivo),
            prompt,
        ]
        respuesta = self._generar_con_reintentos(
            contents=contenidos,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ComparacionVisualIA,
                temperature=0.1,
            ),
        )
        return ComparacionVisualIA.model_validate_json(respuesta.text or "{}").model_dump()