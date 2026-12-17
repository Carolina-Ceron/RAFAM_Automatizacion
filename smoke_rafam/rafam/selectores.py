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
ASIDE = "ul.MuiList-root"
# Grupos del menú que están cerrados (Presupuesto, Contabilidad, etc.).
# Muchas apps marcan el estado con aria-expanded; si RAFAM no lo usa, ajustar.
ASIDE_GRUPO_CERRADO = 'ul .MuiSvgIcon-root'
# Opciones del menú que llevan a una pantalla
# ASIDE_LINKS = "ul a[href]"
ASIDE_LINKS = (
    f"{ASIDE} a[href], "
    f"{ASIDE} .MuiListItem-button, "
    f'{ASIDE} [role="button"]'
)

# ---------- Encabezado de cada pantalla ----------
# Encabezado de cada pantalla
TITULO_PANTALLA = "h1, h2, h3, h4"
TITULO_PANTALLA_P = (
    'div[class*="jss12"] > div[class*="jss"] '
    '> div.MuiGrid-container > div.MuiGrid-item.MuiGrid-grid-xs-12 > p'
)                        # ej: "Formulación"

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

# ---------- Seguridad ----------
# El recorrido SOLO hace clic en links del aside y en cards. Igual, por las dudas,
# nunca entra a opciones cuyo texto contenga alguna de estas palabras.
TEXTOS_PROHIBIDOS = ["cerrar sesión", "salir", "eliminar", "borrar", "anular", "logout", "agregar", "nuevo", "crear", "editar", "modificar", "actualizar", "guardar", "guardar cambios",]

# Textos que, si aparecen en pantalla, indican que la pantalla no cargó bien.
TEXTOS_DE_ERROR = ["página no encontrada", "not found", "error inesperado",
                   "acceso denegado", "no tiene permisos", "internal server error"]
