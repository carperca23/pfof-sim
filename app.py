"""
Visualización en tiempo real del modelo.

Ejecutar desde la raíz del proyecto:
    uv run solara run app.py

Barra lateral:              controles (reset, play, step) y parámetros agrupados por fase
Pestaña Mercado:            precios y operaciones, volumen, coste del particular (por canal),
                            quién gana y quién pierde, creador de mercado
Pestaña Mensajes y detalle: últimas operaciones, flujo de mensajes, mensajes por step, posiciones
"""
import html

import solara
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from mesa.visualization.solara_viz import ModelController
from mesa.visualization.utils import update_counter

from pfof_sim.mensajes import (
    AddOrder,
    EnterOrder,
    Executed,
    Lado,
    OrderExecuted,
    PagoFlujo,
    Rejected,
)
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
INFORMADO = "#0F6E8C"  # azul petróleo
INTERNALIZADOR = "#A32D6E"  # magenta
BROKER = "#5F5E5A"     # gris oscuro
FIX = "#3B7A57"        # verde oscuro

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
    for ax in fig.axes:
        izq, der = ax.get_xlim()
        if der - izq < 1.5:          # al principio solo hay un step: eje razonable
            ax.set_xlim(-0.5, 10)
    solara.FigureMatplotlib(fig, format="svg")


# ----------------------------------------------------------------------
# Resumen: parámetros del modelo en marcha y cifras clave
# ----------------------------------------------------------------------
@solara.component
def Resumen(model):
    update_counter.get()
    p_operar = model.particulares[0].p_operar if len(model.particulares) else 0.0
    n_ops = len(model.bolsa.registro_operaciones) + len(model.operaciones_fuera)
    n_msgs = model.n_mensajes
    hay_pfof = len(model.clientes_pfof) > 0

    def tile(valor, etiqueta):
        return f'<div class="kpi"><div class="kv">{valor}</div><div class="ke">{etiqueta}</div></div>'

    cm = model.creador
    params = " &nbsp;·&nbsp; ".join([
        f"{len(model.particulares)} particulares",
        f"prob. operar {p_operar:.2f}",
        f"{len(model.informados)} informados",
        f"margen base {cm.margen_base:.2f} €" + (" (adaptativo)" if cm.adaptativo else " (fijo)"),
        "creador conoce el valor" if cm.conoce_valor else f"creador estima (impacto {cm.impacto:.3f})",
        f"prob. salto {model.p_salto:.2f}",
        f"salto {model.tam_salto:.2f} €",
        (f"PFOF: {len(model.clientes_pfof)} clientes del bróker, "
         f"mejora {model.internalizador.mejora_precio:.2f} €, "
         f"pago {model.internalizador.pago_flujo:.3f} €/acción") if hay_pfof else "sin PFOF",
    ])
    tiles_pfof = (
        tile(f"{model.coste_medio('clientes_pfof'):.3f} €", "Coste cliente PFOF")
        + tile(f"{model.coste_medio('clientes_bolsa'):.3f} €", "Coste cliente bolsa")
        + tile(f"{model.internalizador.beneficio:+.2f} €", "Beneficio internalizador")
        + tile(f"{model.broker.ingresos_pfof:+.2f} €", "Ingresos bróker")
    ) if hay_pfof else ""
    solara.HTML(tag="div", unsafe_innerHTML=(
        CSS_TABLA
        + f'<div class="n" style="margin-bottom:6px">Parámetros en uso: {params}</div>'
        + '<div class="kgrid">'
        + tile(model.steps, "Step")
        + tile(f"{model.valor_real:.2f} €", "Valor real")
        + tile(f"{cm.estimacion:.2f} €", "Estimación creador")
        + tile(f"{cm.margen:.3f} €", "Margen actual")
        + tile(f"{model.coste_medio_particulares():.3f} €", "Coste medio particular")
        + tile(f"{-model.coste_total('informados'):+.2f} €", "Ganancia informados")
        + tile(f"{model.creador.beneficio:+.2f} €", "Beneficio creador")
        + tile(f"{model.creador.acciones:+d}", "Inventario creador")
        + tiles_pfof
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
    if not model.creador.conoce_valor:
        ax.step(pasos, df["Estimación creador"], where="post", color=BANDA, linewidth=1.2,
                linestyle="--", label="Estimación del creador")

    desde = pasos.min()
    ops = [o for o in model.bolsa.registro_operaciones if o["paso"] >= desde]
    informados = {a.unique_id for a in model.informados}
    for lado, color, marca, nombre in ((Lado.COMPRA, COMPRA, "^", "Compra"),
                                       (Lado.VENTA, VENTA, "v", "Venta")):
        sel = [o for o in ops if o["lado"] is lado and o["agente"] not in informados]
        if sel:
            ax.scatter([o["paso"] for o in sel], [o["precio"] for o in sel],
                       s=[8 + 4 * o["cantidad"] for o in sel], marker=marca,
                       color=color, alpha=0.55, linewidths=0, label=nombre)
    sel = [o for o in ops if o["agente"] in informados]
    if sel:
        ax.scatter([o["paso"] for o in sel], [o["precio"] for o in sel],
                   s=[8 + 4 * o["cantidad"] for o in sel],
                   marker="D", facecolors="none", edgecolors=INFORMADO, linewidths=1.1,
                   label="Informado")
    fuera = [o for o in model.operaciones_fuera if o["paso"] >= desde]
    if fuera:
        ax.scatter([o["paso"] for o in fuera], [o["precio"] for o in fuera],
                   s=[8 + 4 * o["cantidad"] for o in fuera],
                   marker="o", facecolors="none", edgecolors=INTERNALIZADOR, linewidths=0.9,
                   alpha=0.7, label="Internalizada (PFOF)")

    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    ax.set_ylabel("Precio (€)", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=3)
    mostrar(fig)


@solara.component
def Volumen(model):
    update_counter.get()
    df = ventana(model.datacollector.get_model_vars_dataframe())
    fig, ax = nueva_figura()
    titulo(ax, "Volumen por step (acciones)")
    ax.bar(df.index, df["Compras"], color=COMPRA, width=0.9, label="Compras en bolsa")
    ax.bar(df.index, -df["Ventas"], color=VENTA, width=0.9, label="Ventas en bolsa")
    if len(model.clientes_pfof):
        ax.step(df.index, df["Internalizadas"], where="mid", color=INTERNALIZADOR,
                linewidth=1.2, label="Internalizadas (fuera de bolsa)")
    ax.axhline(0, color="#B4B2A9", linewidth=0.8)
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=3)
    mostrar(fig)


@solara.component
def Coste(model):
    update_counter.get()
    df = model.datacollector.get_model_vars_dataframe()
    fig, ax = nueva_figura()
    titulo(ax, "Sobrecoste medio del particular (€ por acción)")
    ax.plot(df.index, df["Coste medio particular"], color=VENTA, linewidth=1.8,
            label="Todos los particulares")
    if len(model.clientes_pfof):
        ax.plot(df.index, df["Coste medio cliente PFOF"], color=INTERNALIZADOR, linewidth=1.2,
                label="Clientes del bróker (PFOF)")
        if len(model.clientes_bolsa):
            ax.plot(df.index, df["Coste medio cliente bolsa"], color=VALOR, linewidth=1.2,
                    label="Clientes de la bolsa")
    ax.step(df.index, df["Margen creador"], where="post", color=GRIS, linestyle="--",
            linewidth=1, label="Margen de la bolsa")
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=2)
    mostrar(fig)


@solara.component
def Reparto(model):
    """Quién gana y quién pierde respecto al valor real (acumulado)."""
    update_counter.get()
    df = model.datacollector.get_model_vars_dataframe()
    fig, ax = nueva_figura()
    titulo(ax, "Quién gana y quién pierde (€ acumulados)")
    ax.plot(df.index, -df["Coste particulares"], color=VENTA, linewidth=1.8, label="Particulares")
    ax.plot(df.index, df["Ganancia informados"], color=INFORMADO, linewidth=1.8,
            label="Informados")
    ax.plot(df.index, df["Beneficio creador"], color=OUCH, linewidth=1.8,
            label="Creador de mercado")
    if len(model.clientes_pfof):
        ax.plot(df.index, df["Beneficio internalizador"], color=INTERNALIZADOR, linewidth=1.8,
                label="Internalizador")
        ax.plot(df.index, df["Ingresos bróker"], color=BROKER, linewidth=1.4, linestyle="--",
                label="Bróker")
    ax.axhline(0, color="#B4B2A9", linewidth=0.8)
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=3)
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
.fix    {background:#E3F1E8; color:#1F4D33;}
.h {font-size:15px; font-weight:500; margin:4px 0 8px; font-family:sans-serif; color:#2C2C2A;}
.n {color:#888780; font-size:12px; font-family:sans-serif;}
</style>
"""


def badge(texto, clase):
    return f'<span class="b {clase}">{html.escape(texto)}</span>'


@solara.component
def UltimasOperaciones(model):
    update_counter.get()
    en_bolsa = [{**o, "centro": "bolsa"} for o in model.bolsa.registro_operaciones[-15:]]
    ops = sorted(en_bolsa + model.operaciones_fuera[-15:], key=lambda o: o["paso"])[-15:][::-1]
    contraparte = {"bolsa": model.nombre(model.creador.unique_id), "internalizador": "Internalizador"}
    filas = "".join(
        f"<tr><td>{o['paso']}</td><td>{html.escape(model.nombre(o['agente']))}</td>"
        f"<td>{badge(verbo(o['lado']), o['lado'].value)}</td>"
        f"<td>{o['cantidad']}</td><td>{o['precio']:.2f} €</td>"
        f"<td>{html.escape(contraparte[o['centro']])}</td>"
        f"<td>{'Bolsa' if o['centro'] == 'bolsa' else 'Fuera de bolsa'}</td></tr>"
        for o in ops
    )
    cuerpo = filas or '<tr><td colspan="7" class="n">Todavía no hay operaciones</td></tr>'
    solara.HTML(tag="div", unsafe_innerHTML=(
        CSS_TABLA + '<div class="h">Últimas operaciones</div>'
        '<table class="t"><tr><th>Step</th><th>Quién</th><th>Qué</th><th>Acciones</th>'
        f'<th>Precio</th><th>Contraparte</th><th>Dónde</th></tr>{cuerpo}</table>'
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
    if isinstance(msg, PagoFlujo):
        return f"paga {msg.importe:.2f} € por {msg.acciones} acciones"
    return ""


@solara.component
def FlujoMensajes(model):
    update_counter.get()
    log = list(model.log_mensajes)[-20:][::-1]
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
    ax.bar(df.index, df["Mensajes FIX"], bottom=df["Mensajes OUCH"] + df["Mensajes ITCH"],
           color=FIX, width=0.9, label="FIX (fuera de bolsa)")
    ax.set_xlabel("Step", fontsize=9, color="#5F5E5A")
    leyenda(ax, ncol=3)
    mostrar(fig)


@solara.component
def Posiciones(model):
    update_counter.get()
    datos = sorted(((a, a.acciones) for a in model.inversores), key=lambda x: x[1])
    fig, ax = nueva_figura(3.4)
    titulo(ax, "Posición de cada inversor (acciones netas)")
    colores = [INFORMADO if a in model.informados else (COMPRA if v >= 0 else VENTA)
               for a, v in datos]
    ax.bar(range(len(datos)), [v for _, v in datos], color=colores, width=0.85)
    ax.axhline(0, color="#B4B2A9", linewidth=0.8)
    ax.set_xticks([])
    ax.set_xlabel("Inversores ordenados (azul petróleo = informados)", fontsize=9,
                  color="#5F5E5A")
    ax.grid(axis="x", visible=False)
    mostrar(fig)


# ----------------------------------------------------------------------
# Parámetros
# ----------------------------------------------------------------------
# (nombre, etiqueta, mínimo, máximo, paso, valor por defecto, formato, ayuda)
GRUPOS = [
    ("Mercado", [
        ("n_particulares", "Particulares", 1, 200, 1, 50, "{:d}",
         "Inversores minoristas que operan al azar."),
        ("p_operar", "Probabilidad de operar", 0.01, 1.0, 0.01, 0.1, "{:.2f}",
         "Probabilidad de que cada particular envíe una orden en un step."),
        ("margen", "Margen base del creador", 0.01, 0.5, 0.01, 0.05, "{:.2f} €",
         "Distancia entre el valor estimado y cada precio cotizado."),
        ("p_salto", "Probabilidad de salto", 0.0, 0.2, 0.01, 0.02, "{:.2f}",
         "Probabilidad de que el valor real cambie en un step."),
        ("tam_salto", "Tamaño del salto", 0.1, 2.0, 0.1, 0.5, "{:.1f} €",
         "Cuánto sube o baja el valor real cuando hay salto."),
    ]),
    ("Información asimétrica (fase 2)", [
        ("n_informados", "Inversores informados", 0, 30, 1, 0, "{:d}",
         "Conocen el valor real y solo operan cuando el precio está mal."),
        ("p_reaccion", "Probabilidad de reacción", 0.05, 1.0, 0.05, 0.3, "{:.2f}",
         "Probabilidad de que un informado actúe en un step."),
        ("creador_conoce_valor", "El creador conoce el valor real", None, None, None, True,
         None, "Desactívalo para que lo estime a partir del flujo de órdenes."),
        ("impacto", "Impacto en la estimación", 0.001, 0.05, 0.001, 0.01, "{:.3f} €/acción",
         "Cuánto mueve el creador su estimación por cada acción de desequilibrio."),
        ("margen_adaptativo", "Margen adaptativo", None, None, None, False, None,
         "El creador ensancha el margen cuando detecta flujo informado."),
    ]),
    ("Pago por flujo de órdenes (fase 3)", [
        ("cuota_pfof", "Cuota de clientes del bróker", 0.0, 1.0, 0.05, 0.0, "{:.0%}",
         "Parte de los particulares que envían sus órdenes al bróker con PFOF."),
        ("mejora_precio", "Mejora de precio", 0.0, 0.3, 0.01, 0.01, "{:.2f} €",
         "Cuánto mejora el internalizador el precio de la bolsa."),
        ("pago_flujo", "Pago por flujo", 0.0, 0.1, 0.005, 0.01, "{:.3f} €/acción",
         "Lo que el internalizador paga al bróker por cada acción."),
    ]),
]

SEMILLA = 42
DEFECTO = {"rng": SEMILLA} | {nombre: defecto for _, params in GRUPOS
                              for nombre, _, _, _, _, defecto, _, _ in params}

CSS_PANEL = """
<style>
.param {margin: 2px 0 10px;}
.param-cab {display:flex; justify-content:space-between; align-items:baseline;
            font-family:sans-serif; font-size:14px; color:#2C2C2A;}
.param-valor {font-weight:600; color:#534AB7; font-variant-numeric:tabular-nums;}
.param-ayuda {font-family:sans-serif; font-size:11.5px; color:#888780; line-height:1.3;}
.grupo {font-family:sans-serif; font-size:12px; font-weight:600; letter-spacing:.04em;
        text-transform:uppercase; color:#5F5E5A; margin:14px 0 6px;
        border-bottom:1px solid #E5E3DC; padding-bottom:3px;}
.param .v-input__details {display:none;}
.param .v-checkbox .v-selection-control {min-height:36px; height:36px;}
.param .v-checkbox .v-label {font-size:14px; color:#2C2C2A; opacity:1;}
.controles {margin-top:14px;}
</style>
"""


@solara.component
def Deslizador(etiqueta, valor, on_valor, minimo, maximo, paso, formato, ayuda=""):
    """Slider a todo el ancho con la etiqueta encima y el valor visible."""
    with solara.Column(gap="0px", classes=["param"]):
        solara.HTML(tag="div", unsafe_innerHTML=(
            f'<div class="param-cab"><span>{html.escape(etiqueta)}</span>'
            f'<span class="param-valor">{html.escape(formato.format(valor))}</span></div>'
        ))
        clase = solara.SliderInt if isinstance(paso, int) else solara.SliderFloat
        clase("", value=valor, on_value=on_valor, min=minimo, max=maximo, step=paso,
              thumb_label=False)
        if ayuda:
            solara.HTML(tag="div", unsafe_innerHTML=f'<div class="param-ayuda">{html.escape(ayuda)}</div>')


@solara.component
def PanelParametros(valores, aplicados):
    def cambiar(nombre, valor):
        valores.set({**valores.value, nombre: valor})

    def cambiar_semilla(texto):
        try:
            cambiar("rng", int(texto))
        except ValueError:
            cambiar("rng", None)

    solara.HTML(tag="div", unsafe_innerHTML=CSS_PANEL)
    solara.InputText("Semilla (vacío = aleatoria)", value=str(valores.value["rng"] or ""),
                     on_value=cambiar_semilla, continuous_update=False)
    for grupo, params in GRUPOS:
        solara.HTML(tag="div", unsafe_innerHTML=f'<div class="grupo">{html.escape(grupo)}</div>')
        for nombre, etiqueta, minimo, maximo, paso, _, formato, ayuda in params:
            valor = valores.value[nombre]
            if isinstance(valor, bool):
                with solara.Column(gap="0px", classes=["param"]):
                    solara.Checkbox(label=etiqueta, value=valor,
                                    on_value=lambda v, n=nombre: cambiar(n, v))
                    solara.HTML(tag="div",
                                unsafe_innerHTML=f'<div class="param-ayuda">{html.escape(ayuda)}</div>')
            else:
                Deslizador(etiqueta, valor, lambda v, n=nombre: cambiar(n, v),
                           minimo, maximo, paso, formato, ayuda)
    if valores.value != aplicados.value:
        solara.Warning("Hay cambios sin aplicar: pulsa RESET para reiniciar con estos parámetros.",
                       dense=True)


# ----------------------------------------------------------------------
# Página
# ----------------------------------------------------------------------
@solara.component
def Page():
    inicial = solara.use_memo(lambda: ModeloPFOF(**DEFECTO), [])   # un modelo por sesión
    model = solara.use_reactive(inicial)
    valores = solara.use_reactive(dict(DEFECTO))
    aplicados = solara.use_reactive(dict(DEFECTO))
    pausa = solara.use_reactive(100)
    refresco = solara.use_reactive(1)
    hilos = solara.use_reactive(False)
    pestana = solara.use_reactive(0)

    # Cada RESET crea un modelo nuevo con los valores del panel
    solara.use_effect(lambda: aplicados.set(dict(valores.value)), [model.value])

    solara.Title("Simulación PFOF")
    with solara.AppBar():
        solara.AppBarTitle("Simulación PFOF")

    with solara.Sidebar(), solara.Column():
        with solara.Card("Simulación"):
            ModelController(model, model_parameters=valores, play_interval=pausa,
                            render_interval=refresco, use_threads=hilos)
            solara.HTML(tag="div", unsafe_innerHTML=CSS_PANEL + '<div class="controles"></div>')
            Deslizador("Pausa entre steps", pausa.value, pausa.set, 1, 500, 10, "{:d} ms")
            Deslizador("Steps por refresco", refresco.value, refresco.set, 1, 50, 1, "{:d}",
                       "Súbelo para avanzar más rápido redibujando menos.")
        with solara.Card("Parámetros"):
            PanelParametros(valores, aplicados)

    m = model.value
    with solara.v.Tabs(v_model=pestana.value, on_v_model=pestana.set):
        solara.v.Tab(children=["Mercado"])
        solara.v.Tab(children=["Mensajes y detalle"])

    Resumen(m)
    if pestana.value == 0:
        with solara.Columns([1, 1]):
            Precios(m)
            Volumen(m)
        with solara.Columns([1, 1]):
            Coste(m)
            Reparto(m)
        with solara.Columns([1, 1]):
            Creador(m)
            solara.Div()
    else:
        with solara.Columns([1, 1]):
            UltimasOperaciones(m)
            FlujoMensajes(m)
        with solara.Columns([1, 1]):
            MensajesPorStep(m)
            Posiciones(m)
