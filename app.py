"""
Visualización en tiempo real del modelo.

Ejecutar desde la raíz del proyecto:
    uv run solara run app.py

Pestaña 0 (Mercado):   precios y operaciones, volumen, coste del particular, creador de mercado
Pestaña 1 (Detalle):   últimas operaciones, flujo de mensajes, mensajes por step, posiciones
"""
import html

import solara
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from mesa.visualization import SolaraViz
from mesa.visualization.utils import update_counter

from pfof_sim.mensajes import AddOrder, EnterOrder, Executed, Lado, OrderExecuted, Rejected
from pfof_sim.modelo import ModeloPFOF

# ----------------------------------------------------------------------
# Estilo común
# ----------------------------------------------------------------------
COMPRA = "#1D9E75"     # verde
VENTA = "#D85A30"      # rojo coral
VALOR = "#2C2C2A"      # casi negro
BANDA = "#85B7EB"      # azul claro
OUCH = "#534AB7"       # morado
ITCH = "#BA7517"       # ámbar
GRIS = "#888780"

ULTIMOS_PASOS = 150    # ventana que se muestra en las gráficas de tiempo


def nueva_figura(alto=3.2):
    fig = Figure(figsize=(7, alto), layout="constrained")
    ax = fig.subplots()
    estilo(ax)
    return fig, ax


def estilo(ax):
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    ax.spines["left"].set_color("#B4B2A9")
    ax.spines["bottom"].set_color("#B4B2A9")
    ax.tick_params(colors="#5F5E5A", labelsize=9)
    ax.grid(axis="y", color="#E5E3DC", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))


def titulo(ax, texto):
    ax.set_title(texto, loc="left", fontsize=11, color="#2C2C2A", pad=8)


def leyenda(ax, ncol=4, handles=None, labels=None):
    """Leyenda debajo de la gráfica para que no tape los datos."""
    if handles is None:
        handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, -0.2),
              ncol=ncol, fontsize=8, frameon=False)


def verbo(lado: Lado) -> str:
    return "compra" if lado is Lado.COMPRA else "vende"


def ventana(df):
    return df.iloc[-ULTIMOS_PASOS:]


def mostrar(fig):
    solara.FigureMatplotlib(fig, format="svg")


# ----------------------------------------------------------------------
# Resumen (los sliders no muestran su valor: esta tarjeta sí)
# ----------------------------------------------------------------------
@solara.component
def Resumen(model):
    update_counter.get()
    p_operar = model.particulares[0].p_operar if len(model.particulares) else 0.0
    n_ops = len(model.bolsa.registro_operaciones)
    n_msgs = model.bolsa.n_mensajes_recibidos + model.bolsa.n_mensajes_enviados

    def tile(valor, etiqueta):
        return f'<div class="kpi"><div class="kv">{valor}</div><div class="ke">{etiqueta}</div></div>'

    params = " &nbsp;·&nbsp; ".join([
        f"{len(model.particulares)} particulares",
        f"prob. operar {p_operar:.2f}",
        f"margen {model.creador.margen:.2f} €",
        f"prob. salto {model.p_salto:.2f}",
        f"salto {model.tam_salto:.2f} €",
    ])
    solara.HTML(tag="div", unsafe_innerHTML=(
        CSS_TABLA
        + f'<div class="n" style="margin-bottom:6px">Parámetros en uso: {params}</div>'
        + '<div class="kgrid">'
        + tile(model.steps, "Step")
        + tile(f"{model.valor_real:.2f} €", "Valor real")
        + tile(f"{model.coste_medio_particulares():.3f} €", "Coste medio particular")
        + tile(f"{model.creador.beneficio:+.2f} €", "Beneficio creador")
        + tile(f"{model.creador.acciones:+d}", "Inventario creador")
        + tile(n_ops, "Operaciones")
        + tile(n_msgs, "Mensajes")
        + "</div>"
    ))


# ----------------------------------------------------------------------
# Pestaña 0: mercado
# ----------------------------------------------------------------------
@solara.component
def Precios(model):
    update_counter.get()
    df = ventana(model.datacollector.get_model_vars_dataframe())
    fig, ax = nueva_figura(3.6)
    titulo(ax, "Precios y operaciones")

    pasos = df.index
    ax.fill_between(pasos, df["Precio compra"].astype(float), df["Precio venta"].astype(float),
                    step="post", color=BANDA, alpha=0.35, linewidth=0, label="Margen del creador")
    ax.step(pasos, df["Valor real"], where="post", color=VALOR, linewidth=1.6, label="Valor real")

    desde = pasos.min()
    ops = [o for o in model.bolsa.registro_operaciones if o["paso"] >= desde]
    for lado, color, marca, nombre in ((Lado.COMPRA, COMPRA, "^", "Compra"),
                                       (Lado.VENTA, VENTA, "v", "Venta")):
        sel = [o for o in ops if o["lado"] is lado]
        if sel:
            ax.scatter([o["paso"] for o in sel], [o["precio"] for o in sel],
                       s=[8 + 4 * o["cantidad"] for o in sel], marker=marca,
                       color=color, alpha=0.55, linewidths=0, label=nombre)

    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    ax.set_ylabel("Precio (€)", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=4)
    mostrar(fig)


@solara.component
def Volumen(model):
    update_counter.get()
    df = ventana(model.datacollector.get_model_vars_dataframe())
    fig, ax = nueva_figura()
    titulo(ax, "Quién compra y quién vende (acciones por step)")
    ax.bar(df.index, df["Compras"], color=COMPRA, width=0.9, label="Compran los particulares")
    ax.bar(df.index, -df["Ventas"], color=VENTA, width=0.9, label="Venden los particulares")
    ax.axhline(0, color="#B4B2A9", linewidth=0.8)
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=2)
    mostrar(fig)


@solara.component
def Coste(model):
    update_counter.get()
    df = model.datacollector.get_model_vars_dataframe()
    fig, ax = nueva_figura()
    titulo(ax, "Sobrecoste medio del particular (€ por acción)")
    ax.plot(df.index, df["Coste medio particular"], color=VENTA, linewidth=1.8)
    ax.axhline(model.creador.margen, color=GRIS, linestyle="--", linewidth=1,
               label=f"Margen del creador ({model.creador.margen:.2f} €)")
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=1)
    mostrar(fig)


@solara.component
def Creador(model):
    update_counter.get()
    df = model.datacollector.get_model_vars_dataframe()
    fig, ax = nueva_figura()
    titulo(ax, "Creador de mercado")
    ax.plot(df.index, df["Beneficio creador"], color=OUCH, linewidth=1.8, label="Beneficio (€)")
    ax.set_ylabel("Beneficio (€)", fontsize=9, color=OUCH)

    ax2 = ax.twinx()
    ax2.fill_between(df.index, df["Inventario creador"], step="post", color=GRIS, alpha=0.25,
                     linewidth=0, label="Inventario (acciones)")
    ax2.axhline(0, color="#B4B2A9", linewidth=0.6)
    ax2.set_ylabel("Inventario (acciones)", fontsize=9, color="#5F5E5A")
    ax2.tick_params(colors="#5F5E5A", labelsize=9)
    for lado in ("top",):
        ax2.spines[lado].set_visible(False)

    lineas = ax.get_legend_handles_labels()
    lineas2 = ax2.get_legend_handles_labels()
    leyenda(ax, ncol=2, handles=lineas[0] + lineas2[0], labels=lineas[1] + lineas2[1])
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    mostrar(fig)


# ----------------------------------------------------------------------
# Pestaña 1: detalle de operaciones y mensajes
# ----------------------------------------------------------------------
CSS_TABLA = """
<style>
.kgrid {display:grid; grid-template-columns:repeat(auto-fit,minmax(118px,1fr)); gap:8px; font-family:sans-serif; margin-bottom:4px;}
.kpi {background:#F6F5F0; border:1px solid #E5E3DC; border-radius:8px; padding:8px 10px;}
.kv {font-size:17px; color:#2C2C2A;}
.ke {font-size:11px; color:#888780; margin-top:2px;}
.t {width:100%; border-collapse:collapse; font-size:13px; font-family:sans-serif;}
.t th {text-align:left; color:#5F5E5A; font-weight:500; padding:4px 8px; border-bottom:1px solid #D3D1C7;}
.t td {padding:3px 8px; border-bottom:1px solid #F1EFE8; color:#2C2C2A;}
.b {display:inline-block; padding:1px 8px; border-radius:10px; font-size:12px;}
.compra {background:#E1F5EE; color:#085041;}
.venta  {background:#FAECE7; color:#712B13;}
.ouch   {background:#EEEDFE; color:#3C3489;}
.itch   {background:#FAEEDA; color:#633806;}
.h {font-size:15px; font-weight:500; margin:4px 0 8px; font-family:sans-serif; color:#2C2C2A;}
.n {color:#888780; font-size:12px; font-family:sans-serif;}
</style>
"""


def badge(texto, clase):
    return f'<span class="b {clase}">{html.escape(texto)}</span>'


@solara.component
def UltimasOperaciones(model):
    update_counter.get()
    ops = model.bolsa.registro_operaciones[-15:][::-1]
    filas = "".join(
        f"<tr><td>{o['paso']}</td><td>{html.escape(model.nombre(o['agente']))}</td>"
        f"<td>{badge(verbo(o['lado']), o['lado'].value)}</td>"
        f"<td>{o['cantidad']}</td><td>{o['precio']:.2f} €</td>"
        f"<td>{html.escape(model.nombre(model.creador.unique_id))}</td></tr>"
        for o in ops
    )
    cuerpo = filas or '<tr><td colspan="6" class="n">Todavía no hay operaciones</td></tr>'
    solara.HTML(tag="div", unsafe_innerHTML=(
        CSS_TABLA + '<div class="h">Últimas operaciones</div>'
        '<table class="t"><tr><th>Step</th><th>Quién</th><th>Qué</th><th>Acciones</th>'
        f'<th>Precio</th><th>Contraparte</th></tr>{cuerpo}</table>'
    ))


def resumen(msg) -> str:
    """Texto corto con el contenido de cada mensaje."""
    if isinstance(msg, EnterOrder):
        return f"orden #{msg.id_orden}: {verbo(msg.lado)} {msg.cantidad}"
    if isinstance(msg, Executed):
        return f"orden #{msg.id_orden}: {verbo(msg.lado)} {msg.cantidad} a {msg.precio:.2f} €"
    if isinstance(msg, Rejected):
        return f"orden #{msg.id_orden}: {msg.motivo}"
    if isinstance(msg, AddOrder):
        return f"compra {msg.precio_compra:.2f} € / venta {msg.precio_venta:.2f} €"
    if isinstance(msg, OrderExecuted):
        return f"alguien {verbo(msg.lado)} {msg.cantidad} a {msg.precio:.2f} €"
    return ""


@solara.component
def FlujoMensajes(model):
    update_counter.get()
    log = list(model.bolsa.log_mensajes)[-20:][::-1]
    filas = "".join(
        f"<tr><td>{e['paso']}</td>"
        f"<td>{badge(e['protocolo'], e['protocolo'].lower())}</td>"
        f"<td><code>{e['tipo']}</code></td>"
        f"<td>{html.escape(model.nombre(e['de']))} → {html.escape(model.nombre(e['para']))}</td>"
        f"<td class='n'>{html.escape(resumen(e['msg']))}</td></tr>"
        for e in log
    )
    cuerpo = filas or '<tr><td colspan="5" class="n">Todavía no hay mensajes</td></tr>'
    solara.HTML(tag="div", unsafe_innerHTML=(
        CSS_TABLA + '<div class="h">Flujo de mensajes (más reciente arriba)</div>'
        '<table class="t"><tr><th>Step</th><th>Protocolo</th><th>Mensaje</th>'
        f'<th>De → para</th><th>Contenido</th></tr>{cuerpo}</table>'
    ))


@solara.component
def MensajesPorStep(model):
    update_counter.get()
    df = ventana(model.datacollector.get_model_vars_dataframe())
    fig, ax = nueva_figura()
    titulo(ax, "Mensajes por step")
    ax.bar(df.index, df["Mensajes OUCH"], color=OUCH, width=0.9, label="OUCH (privados)")
    ax.bar(df.index, df["Mensajes ITCH"], bottom=df["Mensajes OUCH"], color=ITCH, width=0.9,
           label="ITCH (públicos)")
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=2)
    mostrar(fig)


@solara.component
def Posiciones(model):
    update_counter.get()
    datos = sorted(((a.unique_id, a.acciones) for a in model.particulares), key=lambda x: x[1])
    fig, ax = nueva_figura(3.4)
    titulo(ax, "Posición de cada particular (acciones netas)")
    colores = [COMPRA if v >= 0 else VENTA for _, v in datos]
    ax.bar(range(len(datos)), [v for _, v in datos], color=colores, width=0.85)
    ax.axhline(0, color="#B4B2A9", linewidth=0.8)
    ax.set_xticks([])
    ax.set_xlabel("Particulares (ordenados)", fontsize=9, color="#5F5E5A")
    ax.grid(axis="x", visible=False)
    mostrar(fig)


# ----------------------------------------------------------------------
# Parámetros y página
# ----------------------------------------------------------------------
model_params = {
    "rng": {"type": "InputText", "value": 42, "label": "Semilla"},
    "n_particulares": {
        "type": "SliderInt", "value": 50, "min": 1, "max": 200, "step": 1,
        "label": "Particulares",
    },
    "p_operar": {
        "type": "SliderFloat", "value": 0.1, "min": 0.01, "max": 1.0, "step": 0.01,
        "label": "Prob. de operar",
    },
    "margen": {
        "type": "SliderFloat", "value": 0.05, "min": 0.01, "max": 0.5, "step": 0.01,
        "label": "Margen / avaricia (€)",
    },
    "p_salto": {
        "type": "SliderFloat", "value": 0.02, "min": 0.0, "max": 0.2, "step": 0.01,
        "label": "Prob. de salto",
    },
    "tam_salto": {
        "type": "SliderFloat", "value": 0.5, "min": 0.1, "max": 2.0, "step": 0.1,
        "label": "Tamaño del salto (€)",
    },
}

modelo = ModeloPFOF()

page = SolaraViz(
    modelo,
    components=[
        (Resumen, 0), (Precios, 0), (Volumen, 0), (Coste, 0), (Creador, 0),
        (Resumen, 1), (UltimasOperaciones, 1), (FlujoMensajes, 1),
        (MensajesPorStep, 1), (Posiciones, 1),
    ],
    model_params=model_params,
    name="Simulación PFOF – MVP",
)
page  # noqa: B018
