"""
Experimentos por lotes (sin interfaz gráfica).

Ejecuta el modelo para varias combinaciones de parámetros y varias semillas,
y resume las métricas finales de cada combinación.

    Fase 1 (MVP): margen x probabilidad de salto, creador que conoce el valor real.
    Fase 2:       número de informados x margen fijo/adaptativo, creador que estima el valor.
    Fase 3:       cuota de PFOF x mejora de precio, con 10 informados y margen adaptativo.

Ejecutar desde la raíz del proyecto:
    uv run python experimentos.py                       # las tres fases
    uv run python experimentos.py --fase 2 --semillas 10
    uv run python experimentos.py --fase 1 --pasos 1000 --csv resultados.csv
"""
import argparse
import itertools
import statistics

import pandas as pd

from pfof_sim.modelo import ModeloPFOF

# Barrido de la fase 1
MARGENES = [0.01, 0.05, 0.10, 0.20]
PROB_SALTO = [0.0, 0.02, 0.10]

# Barrido de la fase 2
INFORMADOS = [0, 1, 5, 10, 20]
ADAPTATIVO = [False, True]

# Barrido de la fase 3 (sobre el escenario de la fase 2 con 10 informados y margen adaptativo)
CUOTAS_PFOF = [0.0, 0.25, 0.5, 0.75, 1.0]
MEJORAS = [0.01, 0.10]
ESCENARIO_FASE3 = dict(n_informados=10, creador_conoce_valor=False, margen_adaptativo=True)


def ejecutar(pasos: int, semilla: int, **params) -> dict:
    """Corre una simulación y devuelve sus métricas finales."""
    m = ModeloPFOF(rng=semilla, **params)
    errores, margenes = [], []
    for _ in range(pasos):
        m.step()
        errores.append(abs(m.error_estimacion))
        margenes.append(m.creador.margen)

    coste_part = m.coste_total("particulares")
    coste_inf = m.coste_total("informados")
    acciones = sum(m.particulares.get("acciones_operadas"))
    return {
        **params,
        "semilla": semilla,
        "acciones_operadas": acciones,
        "coste_medio_particular": coste_part / acciones if acciones else 0.0,
        "coste_medio_cliente_pfof": m.coste_medio("clientes_pfof"),
        "coste_medio_cliente_bolsa": m.coste_medio("clientes_bolsa"),
        "coste_total_particulares": coste_part,
        "ganancia_informados": -coste_inf,
        "beneficio_creador": m.creador.beneficio,
        "beneficio_internalizador": m.internalizador.beneficio,
        "ingresos_broker": m.broker.ingresos_pfof,
        "acciones_internalizadas": m.internalizador.acciones_operadas,
        # Parte del beneficio del creador que no viene de los inversores: revalorización del
        # inventario (solo tiene sentido sin PFOF; con PFOF parte del coste va al internalizador)
        "beneficio_inventario": m.creador.beneficio - coste_part - coste_inf,
        "inventario_final": m.creador.acciones,
        "error_estimacion_medio": statistics.mean(errores),
        "margen_medio": statistics.mean(margenes),
        "valor_real_final": m.valor_real,
        "mensajes": m.n_mensajes,
    }


# ----------------------------------------------------------------------
# Fase 1
# ----------------------------------------------------------------------
def barrido_fase1(pasos: int, semillas: int) -> pd.DataFrame:
    return pd.DataFrame([
        ejecutar(pasos, semilla, margen=margen, p_salto=p_salto)
        for margen, p_salto, semilla in itertools.product(MARGENES, PROB_SALTO, range(semillas))
    ])


def resumir_fase1(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby(["margen", "p_salto"])
        .agg(
            coste_medio=("coste_medio_particular", "mean"),
            beneficio_medio=("beneficio_creador", "mean"),
            beneficio_desv=("beneficio_creador", "std"),
            de_inventario=("beneficio_inventario", "mean"),
            inventario_abs=("inventario_final", lambda s: s.abs().mean()),
        )
        .round(3)
    )


# ----------------------------------------------------------------------
# Fase 2
# ----------------------------------------------------------------------
def barrido_fase2(pasos: int, semillas: int) -> pd.DataFrame:
    return pd.DataFrame([
        ejecutar(pasos, semilla, n_informados=n, margen_adaptativo=adaptativo,
                 creador_conoce_valor=False)
        for n, adaptativo, semilla in itertools.product(INFORMADOS, ADAPTATIVO, range(semillas))
    ])


def resumir_fase2(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby(["n_informados", "margen_adaptativo"])
        .agg(
            coste_medio=("coste_medio_particular", "mean"),
            margen_medio=("margen_medio", "mean"),
            perdida_particulares=("coste_total_particulares", "mean"),
            ganancia_informados=("ganancia_informados", "mean"),
            beneficio_creador=("beneficio_creador", "mean"),
            error_estimacion=("error_estimacion_medio", "mean"),
        )
        .round(3)
    )


# ----------------------------------------------------------------------
# Fase 3
# ----------------------------------------------------------------------
def barrido_fase3(pasos: int, semillas: int) -> pd.DataFrame:
    return pd.DataFrame([
        ejecutar(pasos, semilla, cuota_pfof=cuota, mejora_precio=mejora, **ESCENARIO_FASE3)
        for mejora, cuota, semilla in itertools.product(MEJORAS, CUOTAS_PFOF, range(semillas))
    ])


def resumir_fase3(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby(["mejora_precio", "cuota_pfof"])
        .agg(
            coste_particular=("coste_medio_particular", "mean"),
            coste_cliente_pfof=("coste_medio_cliente_pfof", "mean"),
            coste_cliente_bolsa=("coste_medio_cliente_bolsa", "mean"),
            margen_bolsa=("margen_medio", "mean"),
            ganancia_informados=("ganancia_informados", "mean"),
            beneficio_creador=("beneficio_creador", "mean"),
            beneficio_internalizador=("beneficio_internalizador", "mean"),
            ingresos_broker=("ingresos_broker", "mean"),
        )
        .round(3)
    )


FASES = {
    1: ("Fase 1 (MVP): creador que conoce el valor real", barrido_fase1, resumir_fase1),
    2: ("Fase 2: informados y creador que estima el valor", barrido_fase2, resumir_fase2),
    3: ("Fase 3: PFOF (10 informados, creador que estima, margen adaptativo)",
        barrido_fase3, resumir_fase3),
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Barrido de parámetros del modelo PFOF")
    parser.add_argument("--fase", type=int, choices=FASES, help="solo esta fase (por defecto, todas)")
    parser.add_argument("--pasos", type=int, default=500, help="steps por simulación")
    parser.add_argument("--semillas", type=int, default=5, help="repeticiones por combinación")
    parser.add_argument("--csv", help="guarda cada simulación en este CSV (con --fase N, sufijo _faseN)")
    args = parser.parse_args()

    for fase in [args.fase] if args.fase else FASES:
        titulo, barrido, resumir = FASES[fase]
        df = barrido(args.pasos, args.semillas)
        print(f"== {titulo} ==")
        print(f"{args.semillas} semillas x {args.pasos} steps por combinación\n")
        with pd.option_context("display.width", 200, "display.max_columns", None):
            print(resumir(df))
        print()
        if args.csv:
            ruta = args.csv.replace(".csv", f"_fase{fase}.csv")
            df.to_csv(ruta, index=False)
            print(f"Resultados guardados en {ruta}\n")


if __name__ == "__main__":
    main()
