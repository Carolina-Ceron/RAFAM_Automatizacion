"""Pantallas de módulo que muestran cards y botones/opciones internas."""
import re

from playwright.sync_api import Locator, Page

from .. import selectores as S


def _limpio(t: str | None) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


class PaginaCards:
    def __init__(self, page: Page):
        self.page = page

    def _cards(self) -> Locator:
        return self.page.locator(S.CARD)

    def _tiene_info_cerca(self, loc: Locator) -> bool:
        if loc.locator(S.CARD_ICONO_INFO).count() > 0:
            return True
        padre = loc.locator("xpath=..")
        if padre.count() and padre.first.locator(S.CARD_ICONO_INFO).count() > 0:
            return True
        abuelo = loc.locator("xpath=../..")
        if abuelo.count() and abuelo.first.locator(S.CARD_ICONO_INFO).count() > 0:
            return True
        return False

    def _leer_opcion_boton(self, boton: Locator, indice: int, card_habilitada: bool) -> dict:
        texto = _limpio(boton.inner_text())
        tiene_info = self._tiene_info_cerca(boton)
        esta_deshabilitado_dom = (
            boton.is_disabled()
            or boton.get_attribute("aria-disabled") == "true"
            or "Mui-disabled" in (boton.get_attribute("class") or "")
        )

        if not card_habilitada or esta_deshabilitado_dom:
            estado = "deshabilitada_o_en_desarrollo" if tiene_info else "deshabilitada"
        elif tiene_info:
            estado = "en_desarrollo_o_aviso"
        else:
            estado = "habilitada"

        return {
            "indice": indice,
            "texto": texto,
            "habilitado": estado == "habilitada",
            "estado": estado,
            "tiene_info": tiene_info,
        }

    def leer_cards(self) -> list[dict]:
        """Devuelve la estructura de cada card y sus opciones internas en orden."""
        resultado = []
        loc = self._cards()

        for i in range(loc.count()):
            card = loc.nth(i)
            tit = card.locator(S.CARD_TITULO)
            desc = card.locator(S.CARD_DESCRIPCION)

            if tit.count():
                titulo = _limpio(tit.first.inner_text())
                card_habilitada = True
            else:
                # Cards atenuadas (ej. Comprobantes por Proveedor) pueden no tener h2 normal
                lineas = [_limpio(l) for l in card.inner_text().splitlines() if _limpio(l)]
                titulo = lineas[0] if lineas else f"Card {i + 1}"
                card_habilitada = False

            descripcion = _limpio(desc.first.inner_text()) if desc.count() else ""

            botones = card.locator(S.CARD_OPCIONES)
            opciones = [
                self._leer_opcion_boton(botones.nth(j), j, card_habilitada)
                for j in range(botones.count())
            ]

            resultado.append({
                "posicion": i + 1,
                "titulo": titulo,
                "descripcion": descripcion,
                "habilitada": card_habilitada,
                "opciones": opciones,
            })

        return resultado

    def abrir_opcion_card(self, posicion_card: int, indice_opcion: int):
        """Hace clic en el botón/opción 'indice_opcion' dentro de la card 'posicion_card' (1-based)."""
        card = self._cards().nth(posicion_card - 1)
        card.locator(S.CARD_OPCIONES).nth(indice_opcion).click()
        
    def abrir_card(self, posicion_card: int):
        """Hace clic en la card 'posicion_card' (1-based) cuando no tiene opciones internas."""
        card = self._cards().nth(posicion_card - 1)
        tit = card.locator(S.CARD_TITULO)
        if tit.count():
            tit.first.click()
        else:
            card.click()