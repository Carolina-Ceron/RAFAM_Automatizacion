# Smoke test de ambientes RAFAM

Recorre el ambiente **test** completo (todo el aside → cada pantalla → cada card → la pantalla
a la que lleva), guarda una "foto" de lo que encontró y después recorre los otros ambientes
comparándolos contra esa foto. Al final arma un reporte HTML con una fila por diferencia:
**Dónde / Resultado esperado (test) / Resultado obtenido (ambiente)**, igual que en un ticket.

Es una pasada por arriba: **no completa filtros, no descarga nada, no guarda nada**.
Solo hace clic en opciones del menú y en cards.

---

## 1. Instalación (una sola vez)

Hace falta Python 3.10 o más nuevo.

```bash
cd smoke_rafam
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

## 2. Configurar

1. Abrir `config/ambientes.yaml` y poner la URL de inicio de cada ambiente.
2. Login, dos opciones:
   - **Recomendada:** guardar la sesión a mano, una vez por ambiente:
     `python run.py sesion --ambiente test` → se abre el navegador, te logueás, volvés a la
     consola y apretás Enter. La sesión queda en `sesiones/test.json`. Si vence, se repite.
     Así las claves no quedan escritas en ningún archivo.
   - Automática: copiar `.env.example` como `.env` y completar usuario/clave.
     Hay que confirmar los selectores de login en `rafam/selectores.py`.
3. **Ajustar los selectores** en `rafam/selectores.py` (ver punto 5). Es lo primero que
   seguramente haya que tocar.

## 3. Usar

```bash
python run.py base                         # recorre test y guarda resultados/base/test.json
python run.py comparar                     # recorre los otros y compara (menos los reales)
python run.py comparar --ambientes real    # un ambiente real: hay que nombrarlo y confirmar
python run.py comparar --ambientes ambiente3 ambiente5   # solo algunos
python run.py todo                         # las dos cosas seguidas
python run.py comparar --headless          # sin mostrar el navegador (más rápido)
```

Resultados en `resultados/<fecha_hora>/`:
- `reporte.html` → abrir con el navegador. Tiene el resumen y el detalle por ambiente, con link a la captura.
- `<ambiente>/foto.json` → todo lo que se vio en ese ambiente.
- `<ambiente>/capturas/` → una imagen por pantalla visitada (sirve como evidencia para el ticket).

> **Importante:** antes de comparar, revisar a mano la foto de test (el JSON y algunas
> capturas). Todo se compara contra ella: si test tiene algo mal, los demás van a "fallar"
> o "pasar" por el motivo equivocado. Si test tiene pantallas con error, el comando `base`
> lo avisa y el reporte también.

### El reporte

`reporte_unificado.html` junta todo: resumen con versiones, la tabla de funcionalidades y, al hacer clic en una fila,
sus diferencias con la captura. Con el filtro **Solo diferencias** queda a la vista únicamente lo distinto.

Si en la carpeta de la corrida hay un `aclaraciones.json`, se agrega. Es opcional: si no está, se ignora.
Como se escribe después de correr, hay que rehacer el reporte (tarda segundos y no recorre nada):

```bash
python run.py reporte                              # la última corrida
python run.py reporte --corrida 2026-12-18_17-13   # una en particular
```

### Si se corta un pedido de datos (GET)

El candado corta también los GET que tienen una palabra prohibida en la dirección (ej. `?permite_agregar=true`).
Al final de cada ambiente se pregunta por consola si se permite; con `s` se vuelven a abrir solo esas pantallas.
La respuesta vale para esa corrida y después se olvida. En un ambiente real se pregunta siempre de nuevo.
Por los POST, PUT, PATCH y DELETE **nunca se pregunta: están prohibidos**.

### Freno de seguridad

Si una pantalla intenta mandarle a RAFAM un POST, PUT, PATCH o DELETE, el pedido se corta y **se detiene todo**,
también los ambientes que faltaban. Los de sentry y analytics se cortan pero no frenan: no son de RAFAM.

### Lista de GET para desarrollo

En la carpeta de cada ambiente queda `pedidos_get.json`: las rutas que se consultaron, con los nombres de los
filtros (sin sus valores) y cuántas veces. Sirve para que desarrollo confirme que ninguna modifica datos.

### Carteles de error

Si una pantalla muestra un cartel de error, se toma como su resultado y la corrida sigue. Si los dos ambientes
muestran el mismo cartel no es una diferencia: sale en "Atención". Un 404 sí impide usar la foto como referencia.

## 4. Qué compara

| Qué | Cómo se detecta |
|---|---|
| El aside tiene las mismas opciones | Texto de cada renglón del menú, con todos los grupos abiertos |
| Cada opción lleva a la misma pantalla | Ruta de la URL (sin el dominio), título y breadcrumb |
| Las mismas cards, mismo texto y orden | Título, descripción y posición de cada card |
| Cada card lleva a su pantalla de inicio | Ruta, título y breadcrumb de la pantalla destino |
| La pantalla carga bien | Sin errores HTTP 4xx/5xx, sin errores de JavaScript, sin textos tipo "no encontrado", y con título |

No compara (porque cambia entre ambientes a propósito): nombre del municipio, etiqueta TEST,
ejercicio, datos de las grillas.

## 5. Selectores: cómo ajustarlos

Un **selector** es la "dirección" de un elemento dentro de la página. Están todos en
`rafam/selectores.py`. Los que puse son una suposición; hay que confirmarlos en RAFAM:

1. En RAFAM, clic derecho sobre el elemento (ej. el título "Formulación") → **Inspeccionar**.
2. Mirar la etiqueta y sus atributos (ej. `<h1 class="page-title">`).
3. En la pestaña **Console** probar: `document.querySelectorAll('main h1')` y ver si trae ese elemento (y solo ese).
4. Cambiar el valor en `selectores.py`.

Los más importantes: `ASIDE_GRUPO_CERRADO` (para abrir Presupuesto, Contabilidad, etc.),
`ASIDE_LINKS`, `TITULO_PANTALLA`, `BREADCRUMB_ITEMS` y `CARD`.

Si hay algún selector que no encuentren, pasen el HTML del aside o de una card (clic derecho → Copy → Copy outerHTML) y se ajusta.

## 6. Cómo está armado (para crecer después)

```
config/ambientes.yaml      URLs y opciones
rafam/config.py            lee la configuración
rafam/selectores.py        TODOS los selectores (si RAFAM cambia el HTML, se toca solo esto)
rafam/navegador.py         abre el navegador con la sesión y junta errores HTTP/JS
rafam/paginas/             "Page Objects": una clase por tipo de pantalla
    layout.py              aside, título, breadcrumb (común a todas)
    pagina_cards.py        pantallas con cards
    login.py
rafam/recorredor.py        el recorrido completo de un ambiente
rafam/comparador.py        compara dos fotos y devuelve las diferencias
rafam/reporte.py           arma el HTML
run.py                     los comandos
ejemplo_maqueta/           una maqueta de RAFAM para practicar sin tocar los ambientes reales
```

La idea del patrón **Page Object**: cada pantalla es una clase con métodos como
`leer_cards()` o `abrir_card(3)`. Los tests no saben de selectores, solo llaman métodos.
Cuando haya que testear en profundidad (ej. LENPG: completar filtros y descargar), se agrega
`rafam/paginas/lenpg.py` con métodos como `completar_filtros(...)` y `descargar()`, y se
escribe el test usando eso y lo que ya existe (login, aside, etc.).

## 7. Practicar con la maqueta

```bash
cd ejemplo_maqueta && python generar.py && cd sitio && python -m http.server 8765
```
y en `config/ambientes.yaml` (en otra copia) poner
`test: {url: "http://localhost:8765/test/index.html"}` y `amb2: {url: "http://localhost:8765/amb2/index.html"}`.
amb2 tiene 4 diferencias a propósito (una card que falta, una descripción distinta, una opción de
más en el menú y LENPG que da 404); el reporte las tiene que mostrar.
