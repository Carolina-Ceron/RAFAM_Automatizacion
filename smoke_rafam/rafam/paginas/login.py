"""Login automático (opcional). Solo se usa si el ambiente tiene usuario y clave en .env."""
from playwright.sync_api import Page

from .. import selectores as S


class PaginaLogin:
    def __init__(self, page: Page):
        self.page = page

    def ingresar(self, usuario: str, clave: str):
        print(f"Ingresando con usuario {usuario} y clave {'*' * len(clave)}")
        self.page.locator(S.LOGIN_USUARIO).first.fill(usuario)
        self.page.locator(S.LOGIN_CLAVE).first.fill(clave)
        self.page.locator(S.LOGIN_BOTON).first.click()
        self.page.locator(S.ASIDE).first.wait_for()

    def esperar_login_manual(self):
        input(
            "\nRealizá el login manualmente en la ventana del navegador.\n"
            "Cuando aparezca el menú de RAFAM, presioná Enter aquí..."
        )
        self.page.locator(S.ASIDE).first.wait_for()
