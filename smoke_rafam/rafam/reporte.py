"""Arma un reporte HTML para abrir en el navegador: un resumen por ambiente y
una tabla de diferencias con Esperado (test) / Obtenido (ambiente)."""
from html import escape
from pathlib import Path

ESTILO = """
body{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#222}
h1{margin-bottom:4px} .sub{color:#666;margin-top:0}
table{border-collapse:collapse;width:100%;margin:8px 0 28px;font-size:14px}
th,td{border:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#0d3b66;color:#fff} tr:nth-child(even){background:#f6f8fa}
.ok{color:#1a7f37;font-weight:600} .mal{color:#cf222e;font-weight:600}
.resumen td:nth-child(2){text-align:center}
"""


def _fila(*celdas, th=False):
    tag = "th" if th else "td"
    return "<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in celdas) + "</tr>"


def generar_reporte(archivo: Path, nombre_base: str, resultados: dict, problemas_base: list):
    """resultados: {nombre_ambiente: {"diferencias": [...], "error": str|None, "fecha": str}}"""
    h = [f"<html><head><meta charset='utf-8'><title>Smoke RAFAM</title><style>{ESTILO}</style></head><body>",
         "<h1>Recorrido de ambientes RAFAM</h1>",
         f"<p class='sub'>Referencia: <b>{escape(nombre_base)}</b></p>"]

    # Resumen
    h.append("<h2>Resumen</h2><table class='resumen'>")
    h.append(_fila("Ambiente", "Diferencias", "Resultado", th=True))
    for amb, r in resultados.items():
        if r.get("error"):
            h.append(_fila(escape(amb), "-", f"<span class='mal'>NO SE PUDO RECORRER</span>: {escape(r['error'])}"))
        else:
            n = len(r["diferencias"])
            res = "<span class='ok'>COINCIDE CON TEST</span>" if n == 0 else "<span class='mal'>CON DIFERENCIAS</span>"
            h.append(_fila(escape(amb), n, res))
    h.append("</table>")

    if problemas_base:
        h.append(f"<h2>Atención: {escape(nombre_base)} tiene pantallas con error o con un cartel de error</h2>"
                 "<p>Pasa en la propia referencia. Si el otro ambiente muestra el mismo cartel, no se cuenta como diferencia.</p><table>")
        h.append(_fila("Dónde", "Error", th=True))
        for p in problemas_base:
            h.append(_fila(escape(p["donde"]), escape(p["error"])))
        h.append("</table>")

    # Detalle por ambiente
    for amb, r in resultados.items():
        if r.get("error") or not r["diferencias"]:
            continue
        h.append(f"<h2>{escape(amb)}</h2><table>")
        h.append(_fila("#", "Tipo", "Dónde", f"Resultado esperado ({escape(nombre_base)})",
                       f"Resultado obtenido ({escape(amb)})", "Captura", th=True))
        for i, d in enumerate(r["diferencias"], 1):
            cap = f"<a href='{escape(d['captura'])}'>ver</a>" if d.get("captura") else ""
            h.append(_fila(i, escape(d["tipo"]), escape(d["donde"]), escape(str(d["esperado"])),
                           escape(str(d["obtenido"])), cap))
        h.append("</table>")

    h.append("</body></html>")
    archivo.write_text("\n".join(h), encoding="utf-8")
