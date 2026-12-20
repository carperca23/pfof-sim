"""Simulación basada en agentes del pago por flujo de órdenes (PFOF)."""


def main() -> None:
    """Comando `pfof-sim`: corre una simulación corta y muestra un resumen."""
    import argparse

    from pfof_sim.modelo import ModeloPFOF

    parser = argparse.ArgumentParser(description="Simulación PFOF (MVP) en modo texto")
    parser.add_argument("--pasos", type=int, default=200)
    parser.add_argument("--semilla", type=int, default=42)
    parser.add_argument("--particulares", type=int, default=50)
    parser.add_argument("--margen", type=float, default=0.05)
    parser.add_argument("--informados", type=int, default=0, help="número de informados (fase 2)")
    parser.add_argument("--estima", action="store_true",
                        help="el creador no conoce el valor real: lo estima (fase 2)")
    parser.add_argument("--adaptativo", action="store_true", help="margen adaptativo (fase 2)")
    parser.add_argument("--pfof", type=float, default=0.0,
                        help="proporción de particulares clientes del bróker con PFOF (fase 3)")
    parser.add_argument("--mejora", type=float, default=0.01,
                        help="mejora de precio del internalizador en € (fase 3)")
    parser.add_argument("--pago", type=float, default=0.01,
                        help="pago por flujo en € por acción (fase 3)")
    args = parser.parse_args()

    m = ModeloPFOF(
        n_particulares=args.particulares, margen=args.margen, n_informados=args.informados,
        creador_conoce_valor=not args.estima, margen_adaptativo=args.adaptativo,
        cuota_pfof=args.pfof, mejora_precio=args.mejora, pago_flujo=args.pago,
        rng=args.semilla,
    )
    for _ in range(args.pasos):
        m.step()

    b = m.bolsa
    print(f"Steps simulados:          {m.steps}")
    print(f"Valor real final:         {m.valor_real:.2f} €")
    print(f"Operaciones en bolsa:     {len(b.registro_operaciones)}")
    print(f"Operaciones fuera:        {len(m.operaciones_fuera)}")
    print(f"Mensajes (OUCH+ITCH+FIX): {m.n_mensajes}")
    print(f"Estimación del creador:   {m.creador.estimacion:.2f} €")
    print(f"Margen final del creador: {m.creador.margen:.3f} €")
    print(f"Coste medio particular:   {m.coste_medio_particulares():.4f} € por acción")
    print(f"Ganancia informados:      {-m.coste_total('informados'):+.2f} €")
    if len(m.clientes_pfof):
        print(f"Coste cliente PFOF:       {m.coste_medio('clientes_pfof'):.4f} € por acción")
        print(f"Coste cliente bolsa:      {m.coste_medio('clientes_bolsa'):.4f} € por acción")
        print(f"Beneficio internalizador: {m.internalizador.beneficio:+.2f} €")
        print(f"Ingresos bróker:          {m.broker.ingresos_pfof:+.2f} €")
    print(f"Beneficio creador:        {m.creador.beneficio:+.2f} €")
    print(f"Inventario creador:       {m.creador.acciones:+d} acciones")
