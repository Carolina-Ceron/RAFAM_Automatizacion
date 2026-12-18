"""Lee config/ambientes.yaml y el .env, y los deja listos para usar."""
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yaml
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_RESULTADOS = RAIZ / "resultados"
CARPETA_SESIONES = RAIZ / "sesiones"

load_dotenv(RAIZ / ".env")


@dataclass
class Ambiente:
    nombre: str
    url: str
    real: bool = True      # ante la duda, se lo trata como real

    @property
    def usuario(self):
        return os.getenv(f"RAFAM_{self.nombre.upper()}_USUARIO") or None

    @property
    def clave(self):
        return os.getenv(f"RAFAM_{self.nombre.upper()}_CLAVE") or None

    @property
    def archivo_sesion(self) -> Path:
        return CARPETA_SESIONES / f"{self.nombre}.json"


@dataclass
class Configuracion:
    ambiente_base: str
    ambientes: dict = field(default_factory=dict)   # nombre -> Ambiente
    headless: bool = False
    timeout_ms: int = 20000
    capturas: bool = True
    ignorar_https: bool = True

    def ambiente(self, nombre: str) -> Ambiente:
        if nombre not in self.ambientes:
            disponibles = ", ".join(self.ambientes)
            raise SystemExit(f"No existe el ambiente '{nombre}'. Disponibles: {disponibles}")
        return self.ambientes[nombre]

    def ambientes_a_comparar(self):
        """Los que se recorren si no se nombra ninguno. Los reales nunca entran solos."""
        return [a for n, a in self.ambientes.items() if n != self.ambiente_base and not a.real]

    def ignorar_https_en(self, ambiente: Ambiente) -> bool:
        """En un ambiente real el certificado se controla siempre, diga lo que diga ignorar_https."""
        return self.ignorar_https and not ambiente.real


def es_real(url: str, marca=None) -> bool:
    """Manda lo que diga "real:" en ambientes.yaml. Si no dice nada, solo se toma como ambiente
    de prueba si la dirección tiene .test. o .dev., o si es de esta misma computadora."""
    if marca is not None:
        if not isinstance(marca, bool):
            raise SystemExit(f"En ambientes.yaml, 'real' tiene que ser true o false (dice: {marca})")
        return marca
    servidor = (urlparse(url).hostname or "").lower()
    return servidor not in ("localhost", "127.0.0.1") and not {"test", "dev"} & set(servidor.split("."))


def cargar_configuracion(archivo: Path = RAIZ / "config" / "ambientes.yaml") -> Configuracion:
    datos = yaml.safe_load(archivo.read_text(encoding="utf-8"))
    opciones = datos.get("opciones", {}) or {}
    ambientes = {
        nombre: Ambiente(nombre=nombre, url=valores["url"], real=es_real(valores["url"], valores.get("real")))
        for nombre, valores in (datos.get("ambientes") or {}).items()
    }
    return Configuracion(
        ambiente_base=datos["ambiente_base"],
        ambientes=ambientes,
        headless=opciones.get("headless", False),
        timeout_ms=opciones.get("timeout_ms", 20000),
        capturas=opciones.get("capturas", True),
        ignorar_https=opciones.get("ignorar_https", True),
    )
