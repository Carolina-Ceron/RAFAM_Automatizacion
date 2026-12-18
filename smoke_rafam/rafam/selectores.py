"""
TODOS los selectores CSS del proyecto están acá, en un solo lugar.

Son una primera aproximación: hay que confirmarlos inspeccionando RAFAM
(clic derecho sobre el elemento > Inspeccionar, o F12). Si RAFAM cambia
el HTML, se corrige solamente este archivo.

Tip: en la consola del navegador (F12 > Console) podés probar un selector con
    document.querySelectorAll('aside a[href]')
y ver si trae lo que esperás.
"""

# ---------- Menú lateral (aside) ----------
# Solo el menú de la izquierda. El panel "Herramientas de testeo" queda afuera.
ASIDE = ".MuiDrawer-root ul.MuiList-root"
# Grupos del menú que están cerrados (Presupuesto, Contabilidad, etc.).
# Muchas apps marcan el estado con aria-expanded; si RAFAM no lo usa, ajustar.
ASIDE_GRUPO_CERRADO = f'{ASIDE} [role="button"] [data-testid="KeyboardArrowDownIcon"]'
# Opciones del menú que llevan a una pantalla
# ASIDE_LINKS = "ul a[href]"
ASIDE_LINKS = (
    f"{ASIDE} a[href], "
    f"{ASIDE} .MuiListItem-button, "
    f'{ASIDE} [role="button"]'
)

VERSIONES = ".MuiDrawer-root p"      # ej: "Versión Front: 4.38.25-deploy_test"

# ---------- Encabezado de cada pantalla ----------
# Encabezado de cada pantalla
TITULO_PANTALLA = "h1, h2, h3, h4"
# En algunas pantallas el título es un párrafo común (<p>), ej. "Clasificador no Presupuestario - AXT".
# Se busca por su lugar: en el contenido, debajo del breadcrumb. NO usar clases "jss...": RAFAM las
# genera solo y cambian entre ambientes y versiones.
CONTENIDO = 'header.MuiAppBar-root ~ div:not(:has(nav[aria-label="breadcrumb"]))'

BREADCRUMB_ITEMS = 'nav[aria-label="breadcrumb"] li'          # ej: Presupuesto > Formulación Presupuestaria

# ---------- Cards de una pantalla de módulo ----------
CARD = ".MuiCard-root"
CARD_TITULO = "h2"
CARD_DESCRIPCION = "h6"
CARD_OPCIONES = "button"
CARD_ICONO_INFO = '[data-testid="InfoOutlinedIcon"]'

# ---------- Carga ----------
SPINNER = '#spinner-container, [class*="spinner"], [class*="loading"], .MuiCircularProgress-root, .MuiLinearProgress-root'

# ---------- Login (solo si se usa login automático con .env) ----------
LOGIN_USUARIO = 'input[name="username"], input[type="email"], #username-field'
LOGIN_CLAVE = 'input[type="password"], #password-field'
LOGIN_BOTON = 'button[type="submit"]'
# LOGIN_USUARIO = 'input[name="username"], input[type="email"], #username'
# LOGIN_CLAVE = 'input[type="password"]'
# LOGIN_BOTON = 'button[type="submit"]'

# Las palabras prohibidas y todo el blindaje están en rafam/seguridad.py

# Textos que, si aparecen en pantalla, indican que la pantalla no cargó bien.
TEXTOS_DE_ERROR = ["página no encontrada", "not found", "error inesperado",
                   "acceso denegado", "no tiene permisos", "internal server error"]
# Estos significan que la pantalla no existe (404): cortan aunque aparezcan dentro de un cartel.
TEXTOS_DE_NO_EXISTE = ["página no encontrada", "not found", "404"]

# ---------- Cartel de error de RAFAM (la ventanita con "Aceptar") ----------
CARTEL = '[role="dialog"], .MuiDialog-root, .MuiModal-root'
# Una ventana abierta es un cartel de error si su texto tiene alguna de estas palabras.
TEXTOS_DE_CARTEL = ["error", "se ha producido un problema"]
