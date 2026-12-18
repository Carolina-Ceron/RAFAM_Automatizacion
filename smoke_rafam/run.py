"""
Punto de entrada. Comandos:

  python run.py sesion  --ambiente test    -> abre el navegador para loguearte a mano y guarda la sesión
  python run.py base                       -> recorre el ambiente base (test) y guarda su "foto"
                                              (si tuvo errores, la guarda aparte y conserva la anterior)
  python run.py base --aceptar-errores     -> usa igual esa foto con errores, sin volver a recorrer
  python run.py comparar                   -> recorre los demás ambientes y los compara contra la foto de test
                                              (los reales no: hay que nombrarlos con --ambientes y confirmar)
  python run.py comparar --ambientes ambiente2 ambiente5   -> solo esos
  python run.py foto                       -> rehace la "foto" con lo último de cada ambiente, sin recorrer nada
  python run.py todo                       -> base + comparar, en una sola corrida
"""
import argparse
import json
from datetime import datetime

from rafam.cobertura import generar_foto
from rafam.comparador import Comparacion, carteles, errores_propios
from rafam.config import CARPETA_RESULTADOS, CARPETA_SESIONES, cargar_configuracion
from rafam.navegador import abrir_pagina
from rafam.recorredor import Recorredor
from rafam.reporte import generar_reporte
from rafam.seguridad import Permisos


def guardar_json(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def archivo_base(conf):
    return CARPETA_RESULTADOS / "base" / f"{conf.ambiente_base}.json"


# Lo que se responde por consola vale para toda esta corrida (test y los demás) y se olvida al terminar.
PERMISOS = Permisos()


def recorrer_ambiente(conf, ambiente, carpeta):
    # En un ambiente real no valen las respuestas dadas para los de prueba: se pregunta de nuevo.
    permisos = Permisos() if ambiente.real else PERMISOS
    with abrir_pagina(conf, ambiente, permisos=permisos) as (page, monitor):
        rec = Recorredor(page, monitor, conf, ambiente,
                         carpeta_capturas=carpeta / ambiente.nombre / "capturas",
                         carpeta_reporte=carpeta)
        return rec.recorrer()


# ------------------------- ambientes reales -------------------------
def elegir_ambientes(conf, args):
    """Decide qué se recorre ANTES de abrir el navegador. Un ambiente real solo se recorre
    si se lo nombró y además se escribe su nombre para confirmar."""
    a_recorrer = [] if args.comando == "comparar" else [conf.ambiente(conf.ambiente_base)]
    if args.comando in ("comparar", "todo"):
        if args.ambientes:
            elegidos = [conf.ambiente(n) for n in dict.fromkeys(args.ambientes)]
        else:
            elegidos = conf.ambientes_a_comparar()
            salteados = [n for n, a in conf.ambientes.items() if a.real and n != conf.ambiente_base]
            if salteados:
                print(f"No se recorren por ser ambientes reales: {', '.join(salteados)}. "
                      "Para incluirlos hay que nombrarlos con --ambientes.")
        if not elegidos:
            raise SystemExit("No hay ningún ambiente para comparar.")
        args.ambientes = [a.nombre for a in elegidos]
        a_recorrer += elegidos
    for amb in a_recorrer:
        if amb.real:
            print(f"\nATENCIÓN: '{amb.nombre}' es un ambiente REAL: {amb.url}")
            if input(f"Para recorrerlo escribí su nombre ({amb.nombre}) y apretá Enter: ").strip() != amb.nombre:
                raise SystemExit("No se confirmó. No se recorrió ningún ambiente.")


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


def leer_json(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def archivo_con_errores(conf):
    return CARPETA_RESULTADOS / "base" / f"{conf.ambiente_base}_con_errores.json"


def usar_como_base(conf, foto):
    """Guarda la foto como referencia. La anterior se conserva solo si estaba sana."""
    actual = archivo_base(conf)
    if actual.exists() and not errores_propios(leer_json(actual)):
        actual.replace(actual.with_name(f"{conf.ambiente_base}_anterior.json"))
    guardar_json(actual, foto)


def cmd_base(conf, args) -> bool:
    """Devuelve False si la foto tuvo errores y por eso no reemplazó a la referencia."""
    if getattr(args, "aceptar_errores", False):
        if not archivo_con_errores(conf).exists():
            raise SystemExit("No hay ninguna foto con errores guardada.")
        usar_como_base(conf, leer_json(archivo_con_errores(conf)))
        archivo_con_errores(conf).unlink()
        print(f"Se usa como referencia la foto con errores: {archivo_base(conf)}")
        return True
    amb = conf.ambiente(conf.ambiente_base)
    print(f"Recorriendo ambiente base: {amb.nombre}")
    carpeta = CARPETA_RESULTADOS / "base"
    foto = recorrer_ambiente(conf, amb, carpeta)
    problemas = errores_propios(foto)
    destino = archivo_con_errores(conf) if problemas else archivo_base(conf)
    if problemas:
        guardar_json(destino, foto)
    else:
        usar_como_base(conf, foto)
    total_cards = sum(len(o["cards"]) for o in foto["opciones"])
    print(f"\nListo: {len(foto['opciones'])} opciones de menú y {total_cards} cards. Guardado en {destino}")
    if problemas:
        print(f"ATENCIÓN: {len(problemas)} pantallas con error en {amb.nombre}:")
        for p in problemas:
            print(f"  - {p['donde']}: {p['error']}")
        print("Esta foto NO se usa como referencia." + (" Se conserva la anterior." if archivo_base(conf).exists() else ""))
        print("  Si fue un corte momentáneo:  python run.py base")
        print("  Si esos errores son reales:  python run.py base --aceptar-errores")
        return False
    con_cartel = carteles(foto)
    if con_cartel:
        print(f"{len(con_cartel)} pantallas muestran un cartel de error. Se toma como resultado esperado:")
        for p in con_cartel:
            print(f"  - {p['donde']}: {p['error']}")
    print("Revisá a mano el JSON y algunas capturas: TODO se va a comparar contra esto.")
    return True


def cmd_comparar(conf, args):
    if not archivo_base(conf).exists():
        raise SystemExit("Primero hay que recorrer el ambiente base:  python run.py base")
    base = json.loads(archivo_base(conf).read_text(encoding="utf-8"))
    if errores_propios(base):
        print(f"ATENCIÓN: la foto de {conf.ambiente_base} tiene pantallas con error; la comparación puede ser engañosa.")
    nombres = args.ambientes or [a.nombre for a in conf.ambientes_a_comparar()]
    carpeta = CARPETA_RESULTADOS / datetime.now().strftime("%Y-%m-%d_%H-%M")
    resultados, fotos = {}, {}
    for nombre in nombres:
        amb = conf.ambiente(nombre)
        print(f"\nRecorriendo {nombre}...")
        try:
            foto = recorrer_ambiente(conf, amb, carpeta)
            guardar_json(carpeta / nombre / "foto.json", foto)
            difs = Comparacion(base, foto).ejecutar()
            resultados[nombre] = {"diferencias": difs, "error": None}
            fotos[nombre] = foto
            print(f"  -> {len(difs)} diferencias")
        except Exception as e:  # un ambiente caído no frena a los demás
            resultados[nombre] = {"diferencias": [], "error": str(e).splitlines()[0]}
            print(f"  -> NO SE PUDO RECORRER: {e}")
    guardar_json(carpeta / "diferencias.json", resultados)
    reporte = carpeta / "reporte.html"
    generar_reporte(reporte, conf.ambiente_base, resultados, errores_propios(base) + carteles(base))
    caidos = {n: r["error"] for n, r in resultados.items() if r["error"]}
    generar_foto(carpeta / "foto_ambientes.html", base, fotos, caidos)
    print(f"\nFoto de ambientes: {carpeta / 'foto_ambientes.html'}")
    print(f"Detalle de diferencias: {reporte}")


def cmd_foto(conf, args):
    """Junta la última foto de cada ambiente, aunque se hayan recorrido en días distintos."""
    if not archivo_base(conf).exists():
        raise SystemExit("Primero hay que recorrer el ambiente base:  python run.py base")
    ultimas = {}
    for archivo in sorted(CARPETA_RESULTADOS.glob("[0-9]*/*/foto.json")):    # carpetas por fecha, en orden
        ultimas[archivo.parent.name] = archivo
    if not ultimas:
        raise SystemExit("Todavía no hay ambientes recorridos:  python run.py comparar")
    base = json.loads(archivo_base(conf).read_text(encoding="utf-8"))
    fotos = {n: json.loads(ultimas[n].read_text(encoding="utf-8")) for n in sorted(ultimas)}
    salida = CARPETA_RESULTADOS / "foto_ambientes.html"
    generar_foto(salida, base, fotos)
    print(f"Foto de ambientes: {salida}")


def cmd_todo(conf, args):
    if not cmd_base(conf, args):
        raise SystemExit("No se siguió con la comparación.")
    cmd_comparar(conf, args)


def main():
    p = argparse.ArgumentParser(description="Recorrido y comparación de ambientes RAFAM")
    sub = p.add_subparsers(dest="comando", required=True)
    s = sub.add_parser("sesion"); s.add_argument("--ambiente", required=True)
    sub.add_parser("base").add_argument("--aceptar-errores", action="store_true",
                                        help="usar como referencia la última foto que tuvo errores")
    sub.add_parser("foto")
    for nombre in ("comparar", "todo"):
        c = sub.add_parser(nombre); c.add_argument("--ambientes", nargs="*")
    for s_ in sub.choices.values():
        s_.add_argument("--headless", action="store_true", help="no mostrar el navegador")
    args = p.parse_args()
    conf = cargar_configuracion()
    if args.headless:
        conf.headless = True
    if args.comando in ("comparar", "todo") or (args.comando == "base" and not args.aceptar_errores):
        elegir_ambientes(conf, args)
    {"sesion": cmd_sesion, "base": cmd_base, "comparar": cmd_comparar, "foto": cmd_foto, "todo": cmd_todo}[args.comando](conf, args)


if __name__ == "__main__":
    main()
