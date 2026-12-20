"""
Regenera las capturas de la interfaz que aparecen en docs/memoria.md.

Necesita la app en marcha y Google Chrome instalado. Playwright no es una dependencia del
proyecto: se añade solo para esta ejecución con `--with`.

    uv run solara run app.py                                   # en otra terminal
    uv run --with playwright python scripts/capturas.py        # guarda en docs/img/

Opciones: --url (por defecto http://localhost:8765) y --salida (por defecto docs/img).

Todas las capturas usan la semilla 42, así que las cifras coinciden con las que da el modelo
ejecutado directamente con los mismos parámetros.
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

# Posición de cada slider en la barra lateral (en el orden en que aparecen)
SLIDER = {"pausa": 0, "refresco": 1, "informados": 7, "cuota": 10, "mejora": 11}
ANCHO, ALTO = 1600, 1750
LATERAL = 404          # ancho de la barra lateral: se recorta en las capturas de resultados
CABECERA = 92          # alto de la barra superior


def mover(pagina, nombre, pulsaciones):
    """Mueve un slider con el teclado: cada pulsación es un paso del slider."""
    pagina.locator('[role="slider"]').nth(SLIDER[nombre]).focus()
    for _ in range(pulsaciones):
        pagina.keyboard.press("ArrowRight")
    pagina.wait_for_timeout(300)


def preparar(pagina, url, informados=0, estima=False, adaptativo=False, cuota=0):
    """Abre una sesión nueva y ajusta los parámetros partiendo de los valores por defecto."""
    pagina.goto(url)
    pagina.wait_for_selector("text=RESET", timeout=60_000)
    pagina.wait_for_timeout(2500)
    mover(pagina, "refresco", 49)                      # 50 steps por clic en STEP
    if informados:
        mover(pagina, "informados", informados)
    if estima:
        pagina.get_by_text("El creador conoce el valor real").click()
    if adaptativo:
        pagina.get_by_text("Margen adaptativo", exact=True).click()
    if cuota:
        mover(pagina, "cuota", cuota)                  # cada paso es un 5 %
    pagina.wait_for_timeout(300)


def correr(pagina, clics):
    pagina.get_by_role("button", name="Reset").click()
    pagina.wait_for_timeout(1500)
    for _ in range(clics):
        pagina.get_by_role("button", name="Step").click()
        pagina.wait_for_timeout(2500)
    pagina.wait_for_timeout(2000)


def area_principal(pagina, archivo):
    """Captura el área de gráficas (sin barra lateral) hasta el último elemento."""
    fondo = pagina.evaluate("""() => Math.max(...[...document.querySelectorAll(
        '.v-main img, .v-main svg, .v-main table')].map(e => e.getBoundingClientRect().bottom))""")
    pagina.screenshot(path=str(archivo), clip={
        "x": LATERAL, "y": CABECERA, "width": ANCHO - LATERAL - 4,
        "height": fondo - CABECERA + 12})


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--url", default="http://localhost:8765/")
    parser.add_argument("--salida", type=Path, default=Path("docs/img"))
    args = parser.parse_args()
    args.salida.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="chrome")
        pagina = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})

        # Fase 1: valores por defecto, 200 steps. También la vista completa de la interfaz.
        preparar(pagina, args.url)
        correr(pagina, 4)
        pagina.screenshot(path=str(args.salida / "interfaz.png"),
                          clip={"x": 0, "y": 0, "width": ANCHO, "height": 1655})
        area_principal(pagina, args.salida / "fase1_mercado.png")

        # Fase 2: 10 informados, el creador estima el valor, margen adaptativo. 300 steps.
        fase2 = {"informados": 10, "estima": True, "adaptativo": True}
        preparar(pagina, args.url, **fase2)
        correr(pagina, 6)
        area_principal(pagina, args.salida / "fase2_mercado.png")

        # Fase 3: el mismo escenario con un 50 % de clientes del bróker
        preparar(pagina, args.url, **fase2, cuota=10)
        correr(pagina, 6)
        area_principal(pagina, args.salida / "fase3_mercado.png")
        pagina.get_by_text("Mensajes y detalle").click()
        pagina.wait_for_timeout(2500)
        area_principal(pagina, args.salida / "fase3_detalle.png")

        # Fase 3 al 100 %: en la bolsa solo quedan los informados
        preparar(pagina, args.url, **fase2, cuota=20)
        correr(pagina, 6)
        area_principal(pagina, args.salida / "fase3_total.png")

        navegador.close()
    print(f"Capturas guardadas en {args.salida}")


if __name__ == "__main__":
    main()
