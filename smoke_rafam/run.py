"""
Punto de entrada. Comandos:

  python run.py sesion  --ambiente test    -> abre el navegador para loguearte a mano y guarda la sesión
  python run.py base                       -> recorre el ambiente base (test) y guarda su "foto"
  python run.py comparar                   -> recorre los demás ambientes y los compara contra la foto de test
  python run.py comparar --ambientes ambiente2 ambiente5   -> solo esos
  python run.py todo                       -> base + comparar, en una sola corrida
"""
import argparse
import json
from datetime import datetime

from rafam.comparador import Comparacion, errores_propios
from rafam.config import CARPETA_RESULTADOS, CARPETA_SESIONES, cargar_configuracion
from rafam.navegador import abrir_pagina
from rafam.recorredor import Recorredor
from rafam.reporte import generar_reporte


def guardar_json(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def archivo_base(conf):
    return CARPETA_RESULTADOS / "base" / f"{conf.ambiente_base}.json"


def recorrer_ambiente(conf, ambiente, carpeta):
    with abrir_pagina(conf, ambiente) as (page, monitor):
        rec = Recorredor(page, monitor, conf, ambiente,
                         carpeta_capturas=carpeta / ambiente.nombre / "capturas",
                         carpeta_reporte=carpeta)
        return rec.recorrer()


# ------------------------- comandos -------------------------
def cmd_sesion(conf, args):
    amb = conf.ambiente(args.ambiente)
    CARPETA_SESIONES.mkdir(exist_ok=True)
    with abrir_pagina(conf, amb, headless=False) as (page, _):
        page.goto(amb.url)
        input(f"\nLogueate en '{amb.nombre}' en la ventana que se abrió.\n"
              "Cuando veas el menú de RAFAM, volvé acá y apretá Enter... ")
        page.context.storage_state(path=str(amb.archivo_sesion))
    print(f"Sesión guardada en {amb.archivo_sesion}")


def cmd_base(conf, args):
    amb = conf.ambiente(conf.ambiente_base)
    print(f"Recorriendo ambiente base: {amb.nombre}")
    carpeta = CARPETA_RESULTADOS / "base"
    foto = recorrer_ambiente(conf, amb, carpeta)
    guardar_json(archivo_base(conf), foto)
    problemas = errores_propios(foto)
    total_cards = sum(len(o["cards"]) for o in foto["opciones"])
    print(f"\nListo: {len(foto['opciones'])} opciones de menú y {total_cards} cards. Guardado en {archivo_base(conf)}")
    if problemas:
        print(f"ATENCIÓN: {len(problemas)} pantallas con error en {amb.nombre} (ver el reporte al comparar):")
        for p in problemas:
            print(f"  - {p['donde']}: {p['error']}")
    print("Revisá a mano el JSON y algunas capturas: TODO se va a comparar contra esto.")


def cmd_comparar(conf, args):
    if not archivo_base(conf).exists():
        raise SystemExit("Primero hay que recorrer el ambiente base:  python run.py base")
    base = json.loads(archivo_base(conf).read_text(encoding="utf-8"))
    nombres = args.ambientes or [a.nombre for a in conf.ambientes_a_comparar()]
    carpeta = CARPETA_RESULTADOS / datetime.now().strftime("%Y-%m-%d_%H-%M")
    resultados = {}
    for nombre in nombres:
        amb = conf.ambiente(nombre)
        print(f"\nRecorriendo {nombre}...")
        try:
            foto = recorrer_ambiente(conf, amb, carpeta)
            guardar_json(carpeta / nombre / "foto.json", foto)
            difs = Comparacion(base, foto).ejecutar()
            resultados[nombre] = {"diferencias": difs, "error": None}
            print(f"  -> {len(difs)} diferencias")
        except Exception as e:  # un ambiente caído no frena a los demás
            resultados[nombre] = {"diferencias": [], "error": str(e).splitlines()[0]}
            print(f"  -> NO SE PUDO RECORRER: {e}")
    guardar_json(carpeta / "diferencias.json", resultados)
    reporte = carpeta / "reporte.html"
    generar_reporte(reporte, conf.ambiente_base, resultados, errores_propios(base))
    print(f"\nReporte: {reporte}")


def cmd_todo(conf, args):
    cmd_base(conf, args)
    cmd_comparar(conf, args)


def main():
    p = argparse.ArgumentParser(description="Recorrido y comparación de ambientes RAFAM")
    sub = p.add_subparsers(dest="comando", required=True)
    s = sub.add_parser("sesion"); s.add_argument("--ambiente", required=True)
    sub.add_parser("base")
    for nombre in ("comparar", "todo"):
        c = sub.add_parser(nombre); c.add_argument("--ambientes", nargs="*")
    for s_ in sub.choices.values():
        s_.add_argument("--headless", action="store_true", help="no mostrar el navegador")
    args = p.parse_args()
    conf = cargar_configuracion()
    if args.headless:
        conf.headless = True
    {"sesion": cmd_sesion, "base": cmd_base, "comparar": cmd_comparar, "todo": cmd_todo}[args.comando](conf, args)


if __name__ == "__main__":
    main()
