import json
from rafam.config import cargar_configuracion
from rafam.navegador import abrir_pagina
from rafam.paginas.layout import Layout
from rafam.paginas.pagina_cards import PaginaCards


def main():
    conf = cargar_configuracion()
    amb = conf.ambiente(conf.ambiente_base)

    # Reemplazá por la URL exacta de Listados o Configuración en test
    url_objetivo = input("Pegá la URL de la pantalla con cards (o Enter para usar la URL base): ").strip()
    if not url_objetivo:
        url_objetivo = amb.url

    with abrir_pagina(conf, amb, headless=False) as (page, _):
        layout = Layout(page, conf.timeout_ms)
        cards_page = PaginaCards(page)

        page.goto(url_objetivo)
        layout.esperar_carga()

        # Si justo cae en login y tenés sesión guardada o login manual, podés loguearte antes de continuar
        if not layout.hay_menu():
            input("Si estás en login, iniciá sesión y cuando veas la pantalla con cards apretá Enter...")
            layout.esperar_carga()

        cards = cards_page.leer_cards()
        print("\n=== RESUMEN DE CARDS DETECTADAS ===")
        for c in cards:
            print(f"\n[{c['posicion']}] {c['titulo']} (habilitada={c['habilitada']})")
            if c["descripcion"]:
                print(f"    Desc: {c['descripcion']}")
            for op in c["opciones"]:
                print(
                    f"    - Op #{op['indice']}: '{op['texto']}' | "
                    f"estado={op['estado']} | habilitado={op['habilitado']} | tiene_info={op['tiene_info']}"
                )

        print("\n=== JSON COMPLETO ===")
        print(json.dumps(cards, ensure_ascii=False, indent=2))

        input("\nRevisá el navegador y la consola. Apretá Enter para cerrar...")


if __name__ == "__main__":
    main()