"""Pantallas de módulo que muestran cards y botones/opciones internas."""
import re

from playwright.sync_api import Locator, Page

from .. import selectores as S
from ..seguridad import ZONA_CARDS, clic_seguro, es_prohibido


def _limpio(t: str | None) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


class PaginaCards:
    def __init__(self, page: Page, candado=None):
        self.page = page
        self.candado = candado      # sin candado solo se puede leer, no hacer clic

    def _cards(self) -> Locator:
        return self.page.locator(S.CARD)

    def _leer_crudo(self) -> list[dict]:
        """Lee del DOM, de una sola vez, los datos de todas las cards (sin interpretarlos)."""
        return self._cards().evaluate_all("""(cards, sel) => {
            const texto = el => el ? (el.innerText || el.textContent || '') : '';

            // Opacidad final del elemento: multiplica la suya por la de sus contenedores,
            // hasta la card. Las cards deshabilitadas se ven atenuadas (opacity 0.5).
            const opacidad = (el, card) => {
                let total = 1;
                for (let n = el; n; n = n.parentElement) {
                    total *= parseFloat(getComputedStyle(n).opacity);
                    if (n === card) break;
                }
                return total;
            };

            // Ícono (i) que pertenece a ESTE botón: se sube por los contenedores mientras
            // adentro haya un solo botón y no esté el título. Así no se toma el de un vecino.
            const iconoDelBoton = (boton, card) => {
                let zona = boton;
                while (zona.parentElement && zona.parentElement !== card
                       && zona.parentElement.querySelectorAll(sel.opciones).length === 1
                       && !zona.parentElement.querySelector(sel.titulo)) {
                    zona = zona.parentElement;
                }
                return !!zona.querySelector(sel.icono);
            };

            return cards.map(card => {
                const titulo = card.querySelector(sel.titulo);
                const botones = [...card.querySelectorAll(sel.opciones)];
                const opciones = botones.map(b => ({
                    texto: texto(b),
                    deshabilitado: b.disabled
                        || b.getAttribute('aria-disabled') === 'true'
                        || b.classList.contains('Mui-disabled'),
                    tiene_info: iconoDelBoton(b, card),
                }));
                // Ícono (i) de la card: el que está junto al título, no el de las opciones.
                const iconos = card.querySelectorAll(sel.icono).length;
                const iconosOpciones = opciones.filter(o => o.tiene_info).length;
                return {
                    titulo: texto(titulo),
                    texto_completo: texto(card),
                    descripcion: texto(card.querySelector(sel.descripcion)),
                    atenuada: opacidad(titulo || card, card) < 0.9,
                    tiene_info: iconos > iconosOpciones,
                    opciones,
                };
            });
        }""", {
            "titulo": S.CARD_TITULO,
            "descripcion": S.CARD_DESCRIPCION,
            "opciones": S.CARD_OPCIONES,
            "icono": S.CARD_ICONO_INFO,
        })

    def _leer_estable(self, intentos: int = 12, pausa_ms: int = 400) -> list[dict]:
        """Lee hasta obtener dos lecturas seguidas iguales, por si las cards
        todavía se están terminando de dibujar."""
        anterior = self._leer_crudo()
        for _ in range(intentos):
            self.page.wait_for_timeout(pausa_ms)
            actual = self._leer_crudo()
            if actual == anterior:
                return actual
            anterior = actual
        return anterior

    @staticmethod
    def _estado(se_ve_deshabilitada: bool, tiene_info: bool) -> str:
        """Cruza las dos señales. Si se contradicen no adivina: 'dudosa' = revisar a mano."""
        if se_ve_deshabilitada:
            return "deshabilitada"
        return "dudosa" if tiene_info else "habilitada"

    def leer_cards(self) -> list[dict]:
        """Devuelve la estructura de cada card y sus opciones internas en orden."""
        resultado = []
        for i, c in enumerate(self._leer_estable()):
            titulo = _limpio(c["titulo"])
            if not titulo:
                lineas = [_limpio(l) for l in c["texto_completo"].splitlines() if _limpio(l)]
                titulo = lineas[0] if lineas else f"Card {i + 1}"

            opciones = []
            for j, op in enumerate(c["opciones"]):
                estado = self._estado(op["deshabilitado"], op["tiene_info"])
                opciones.append({
                    "indice": j,
                    "texto": _limpio(op["texto"]),
                    "habilitado": estado == "habilitada",
                    "estado": estado,
                    "tiene_info": op["tiene_info"],
                    "no_se_abre": es_prohibido(op["texto"]) or es_prohibido(titulo),
                })

            # Gris = deshabilitada. Si le falta el ícono (i), lo informa el comparador.
            estado_card = self._estado(c["atenuada"], c["tiene_info"])

            resultado.append({
                "posicion": i + 1,
                "titulo": titulo,
                "descripcion": _limpio(c["descripcion"]),
                "habilitada": estado_card == "habilitada",
                "estado": estado_card,
                "tiene_info": c["tiene_info"],
                # "directa": la card entera es el link. "con_opciones": tiene links adentro.
                "tipo": "con_opciones" if opciones else "directa",
                "cantidad_opciones": len(opciones),
                "no_se_abre": es_prohibido(titulo),     # por seguridad: se anota, pero no se entra
                "opciones": opciones,
            })
        return resultado

    def abrir_opcion_card(self, posicion_card: int, indice_opcion: int):
        """Hace clic en el botón/opción 'indice_opcion' dentro de la card 'posicion_card' (1-based)."""
        card = self._cards().nth(posicion_card - 1)
        clic_seguro(card.locator(S.CARD_OPCIONES).nth(indice_opcion), ZONA_CARDS, self.candado)

    def abrir_card(self, posicion_card: int):
        """Hace clic en el título de la card 'posicion_card' (1-based) cuando no tiene opciones internas."""
        card = self._cards().nth(posicion_card - 1)
        clic_seguro(card.locator(S.CARD_TITULO).first, ZONA_CARDS, self.candado)
