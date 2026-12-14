import json
from pathlib import Path
from rafam.analizador_ia import AnalizadorRAFAMIA

EXTENSIONES_IMG = {".png", ".jpg", ".jpeg", ".webp"}


def listar_imagenes(carpeta: Path) -> list[str]:
    if not carpeta.exists():
        return []
    return sorted(
        str(p) for p in carpeta.iterdir()
        if p.is_file() and p.suffix.lower() in EXTENSIONES_IMG
    )


def main() -> None:
    ia = AnalizadorRAFAMIA()
    base_capturas = Path("capturas")
    salida = Path("resultados/ia_pruebas")
    salida.mkdir(parents=True, exist_ok=True)

    # Detecta automáticamente prueba001, prueba002, etc. (y si querés incluir la raíz, agregala acá)
    carpetas_prueba = sorted(
        p for p in base_capturas.iterdir()
        if p.is_dir() and p.name.startswith("prueba")
    )

    for carpeta in carpetas_prueba:
        imgs_padre = listar_imagenes(carpeta / "ambiente_padre")
        imgs_hijo = listar_imagenes(carpeta / "ambiente_hijo01")

        if not imgs_padre:
            print(f"[{carpeta.name}] Sin imágenes en ambiente_padre, se omite.")
            continue

        res_cards = ia.analizar_pantalla_cards(imgs_padre)
        res_comp = (
            ia.comparar_capturas_visualmente(
                imagenes_base=imgs_padre,
                imagenes_objetivo=imgs_hijo,
                nombre_base=f"{carpeta.name}/ambiente_padre",
                nombre_objetivo=f"{carpeta.name}/ambiente_hijo01",
            )
            if imgs_hijo
            else None
        )

        reporte = {
            "prueba": carpeta.name,
            "imagenes_padre": imgs_padre,
            "imagenes_hijo01": imgs_hijo,
            "analisis_padre": res_cards,
            "comparacion_hijo01": res_comp,
        }

        ruta_json = salida / f"{carpeta.name}.json"
        ruta_json.write_text(json.dumps(reporte, indent=2, ensure_ascii=False), encoding="utf-8")

        print(f"\n=== {carpeta.name} -> {ruta_json} ===")
        print(
            f"Padre -> Pantalla: '{res_cards['titulo_pantalla']}' | "
            f"Cards: {res_cards['cantidad_cards_detectadas']} | "
            f"Cortada: {res_cards['posible_card_cortada']}"
        )
        for idx, c in enumerate(res_cards["cards"], 1):
            flag_info = " (i)" if c["tiene_icono_info"] else ""
            print(f"  [{idx}] {c['titulo']} [{c['estado']}]{flag_info} - {len(c['opciones'])} opciones")
            for op in c["opciones"]:
                op_info = " (i)" if op["tiene_icono_info"] else ""
                print(f"       · {op['texto']} [{op['estado']}]{op_info}")

        if res_comp:
            print(
                f"Comparación -> Equivalentes: {res_comp['son_equivalentes']} | "
                f"Diferencias: {len(res_comp['diferencias'])}"
            )
            for d in res_comp["diferencias"]:
                print(f"  - ({d['severidad']}) [{d['tipo']}] {d['elemento']}: {d['detalle']}")


if __name__ == "__main__":
    main()