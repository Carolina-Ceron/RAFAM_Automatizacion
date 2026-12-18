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
  python run.py reporte                    -> rehace el reporte unificado de la última corrida, sin recorrer nada
                                              (si en su carpeta hay un aclaraciones.json, lo agrega)
  python run.py reporte --corrida 2026-12-18_17-13   -> el de esa corrida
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
from rafam.reporte_unificado import generar_unificado, leer_aclaraciones
from rafam.seguridad import FrenoDeSeguridad, Permisos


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
        try:
            return rec.recorrer()
        finally:        # se guarda siempre, también si el recorrido se cortó
            if monitor.candado.cerrado:
                guardar_json(carpeta / ambiente.nombre / "pedidos_get.json", monitor.candado.lecturas())


def avisar_freno(ambiente, freno) -> str:
    aviso = f"FRENO DE SEGURIDAD: una pantalla intentó escribir en RAFAM y se detuvo todo. Pedido cortado: {freno}"
    print(f"\n!! [{ambiente.nombre}] {aviso}")
    print("!! No llegó a RAFAM. No vuelvas a correr hasta saber qué pantalla lo hizo (son los últimos renglones de arriba).")
    return aviso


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
    try:
        foto = recorrer_ambiente(conf, amb, carpeta)
    except FrenoDeSeguridad as e:
        avisar_freno(amb, e)
        raise SystemExit("No se guardó la foto ni se siguió con otros ambientes.")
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
        except FrenoDeSeguridad as e:
            resultados[nombre] = {"diferencias": [], "error": avisar_freno(amb, e)}
            break               # no se sigue con los demás ambientes
        except Exception as e:  # un ambiente caído no frena a los demás
            resultados[nombre] = {"diferencias": [], "error": str(e).splitlines()[0]}
            print(f"  -> NO SE PUDO RECORRER: {e}")
    guardar_json(carpeta / "diferencias.json", resultados)
    guardar_json(carpeta / "base.json", base)       # la referencia que se usó, para poder rehacer el reporte
    reporte = carpeta / "reporte.html"
    generar_reporte(reporte, conf.ambiente_base, resultados, errores_propios(base) + carteles(base))
    caidos = {n: r["error"] for n, r in resultados.items() if r["error"]}
    generar_foto(carpeta / "foto_ambientes.html", base, fotos, caidos)
    print(f"\nFoto de ambientes: {carpeta / 'foto_ambientes.html'}")
    print(f"Detalle de diferencias: {reporte}")
    print(f"REPORTE UNIFICADO: {armar_unificado(carpeta, base, fotos, resultados)}")


def armar_unificado(carpeta, base, fotos, resultados):
    salida = carpeta / "reporte_unificado.html"
    generar_unificado(salida, base, fotos, resultados, errores_propios(base) + carteles(base), leer_aclaraciones(carpeta))
    return salida


def base_de_la_corrida(conf, carpeta, fotos):
    """La referencia con la que se comparó. Las corridas viejas no la guardaban: se busca la foto de
    test más nueva que sea anterior a la corrida."""
    if (carpeta / "base.json").exists():
        return leer_json(carpeta / "base.json")
    candidatas = [leer_json(a) for a in (archivo_base(conf), archivo_base(conf).with_name(f"{conf.ambiente_base}_anterior.json")) if a.exists()]
    if not candidatas:
        raise SystemExit("Falta la foto del ambiente base:  python run.py base")
    inicio = min(f["fecha"] for f in fotos.values())
    previas = [b for b in candidatas if b["fecha"] <= inicio]
    if not previas:
        print("ATENCIÓN: la foto de test es posterior a esa corrida; las diferencias pueden no ser las mismas que se vieron ese día.")
    return max(previas or candidatas, key=lambda b: b["fecha"])


def cmd_reporte(conf, args):
    """Rehace el reporte unificado con lo que ya está guardado. No abre el navegador."""
    corridas = sorted({a.parent.parent for a in CARPETA_RESULTADOS.glob("[0-9]*/*/foto.json")})
    if args.corrida:
        corridas = [c for c in corridas if c.name == args.corrida]
    if not corridas:
        raise SystemExit(f"No hay ninguna corrida terminada{' con el nombre ' + args.corrida if args.corrida else ''} en {CARPETA_RESULTADOS}")
    carpeta = corridas[-1]
    fotos = {a.parent.name: leer_json(a) for a in sorted(carpeta.glob("*/foto.json"))}
    base = base_de_la_corrida(conf, carpeta, fotos)
    resultados = {n: {"diferencias": Comparacion(base, f).ejecutar(), "error": None} for n, f in fotos.items()}
    if (carpeta / "diferencias.json").exists():
        for n, r in leer_json(carpeta / "diferencias.json").items():
            if n not in fotos:              # los que no se pudieron recorrer
                resultados[n] = {"diferencias": [], "error": r.get("error") or "No se guardó su foto"}
    salida = armar_unificado(carpeta, base, fotos, resultados)
    print("Con aclaraciones" if (carpeta / "aclaraciones.json").exists() else "Sin aclaraciones (no hay aclaraciones.json)")
    print(f"REPORTE UNIFICADO: {salida}")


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
    sub.add_parser("reporte").add_argument("--corrida", help="carpeta de resultados, ej. 2026-12-18_17-13 (si no, la última)")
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
    {"sesion": cmd_sesion, "base": cmd_base, "comparar": cmd_comparar, "foto": cmd_foto, "reporte": cmd_reporte, "todo": cmd_todo}[args.comando](conf, args)


if __name__ == "__main__":
    main()
