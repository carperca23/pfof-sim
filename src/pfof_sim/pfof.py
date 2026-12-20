"""
Fase 3: pago por flujo de órdenes (PFOF).

Ruta de una orden de un cliente del bróker (todo por mensajes FIX, privados):

    fase 3   Particular  --EnterOrder-->  Bróker            (se acumula)
    fase 4   Bróker      --EnterOrder-->  Internalizador    (enrutamiento)
    fase 5   Internalizador --Executed--> Bróker --Executed--> Particular
             Internalizador --PagoFlujo-> Bróker            (pago del step)

El internalizador ejecuta FUERA de la bolsa: sus operaciones no aparecen en el
feed ITCH, así que el creador de mercado de la bolsa no las ve.

Precio: mejora la cotización vigente de la bolsa (la lee en el feed ITCH):
    compra del cliente -> precio_venta de la bolsa - mejora_precio
    venta del cliente  -> precio_compra de la bolsa + mejora_precio
"""
from collections import defaultdict

import mesa

from pfof_sim.mensajes import (
    AddOrder,
    EnterOrder,
    Executed,
    Lado,
    Mensaje,
    PagoFlujo,
    Rejected,
)


class Broker(mesa.Agent):
    """Bróker minorista que vende el flujo de sus clientes a un internalizador.

    Para sus clientes hace el papel de la bolsa: recibe sus órdenes con
    recibir() y les deja las respuestas en su buzón (recoger_buzon()).
    No decide nada sobre las órdenes: las acumula y las reenvía todas.
    """

    def __init__(self, model):
        super().__init__(model)
        self.internalizador: "Internalizador | None" = None   # se conecta al crear el modelo
        self.pendientes: list[EnterOrder] = []      # órdenes de clientes aún sin enrutar
        self.clientes_orden: dict[int, int] = {}    # id_orden -> id del cliente
        self.buzones: dict[int, list[Mensaje]] = defaultdict(list)

        # Métricas
        self.ingresos_pfof = 0.0        # cobrado del internalizador
        self.acciones_enrutadas = 0

    # ------------------------------------------------------------------
    # Entrada de mensajes (de clientes y del internalizador)
    # ------------------------------------------------------------------
    def recibir(self, msg: Mensaje) -> None:
        self.model.registrar("FIX", msg, de=msg.emisor, para=self.unique_id)
        if isinstance(msg, EnterOrder) and msg.emisor != self.internalizador.unique_id:
            # Orden de un cliente: se acumula hasta la fase 4
            self.pendientes.append(msg)
            self.clientes_orden[msg.id_orden] = msg.emisor
        elif isinstance(msg, (Executed, Rejected)):
            self._reenviar_a_cliente(msg)
        elif isinstance(msg, PagoFlujo):
            self.ingresos_pfof += msg.importe
        else:
            raise TypeError(f"El bróker no sabe procesar {type(msg).__name__}")

    def recoger_buzon(self, id_cliente: int) -> list[Mensaje]:
        return self.buzones.pop(id_cliente, [])

    # ------------------------------------------------------------------
    # Fase 4: enrutamiento
    # ------------------------------------------------------------------
    def enrutar(self) -> None:
        """Envía al internalizador, en su nombre, todas las órdenes acumuladas."""
        pendientes, self.pendientes = self.pendientes, []
        for orden in pendientes:
            self.acciones_enrutadas += orden.cantidad
            self.internalizador.recibir(EnterOrder(
                paso=self.model.steps, emisor=self.unique_id,
                id_orden=orden.id_orden, lado=orden.lado, cantidad=orden.cantidad,
            ))

    # ------------------------------------------------------------------
    def _reenviar_a_cliente(self, msg: Executed | Rejected) -> None:
        cliente = self.clientes_orden.pop(msg.id_orden)
        if isinstance(msg, Executed):
            copia = Executed(paso=msg.paso, emisor=self.unique_id, id_orden=msg.id_orden,
                             precio=msg.precio, lado=msg.lado, cantidad=msg.cantidad)
        else:
            copia = Rejected(paso=msg.paso, emisor=self.unique_id, id_orden=msg.id_orden,
                             motivo=msg.motivo)
        self.buzones[cliente].append(copia)
        self.model.registrar("FIX", copia, de=self.unique_id, para=cliente)


class Internalizador(mesa.Agent):
    """Creador de mercado mayorista que compra el flujo del bróker.

    Fase 5, ejecutar():
      1. Lee en el feed ITCH la cotización vigente de la bolsa.
      2. Ejecuta cada orden recibida mejorando ese precio en `mejora_precio`.
      3. Paga al bróker `pago_flujo` por cada acción ejecutada (un PagoFlujo por step).

    No conoce el valor real: confía en la cotización de la bolsa. Le compensa
    porque el flujo de particulares no es informado.
    """

    def __init__(self, model, mejora_precio: float = 0.01, pago_flujo: float = 0.01):
        super().__init__(model)
        self.mejora_precio = mejora_precio
        self.pago_flujo = pago_flujo
        self.broker: Broker | None = None           # se conecta al crear el modelo
        self.pendientes: list[EnterOrder] = []

        self.acciones = 0          # inventario
        self.efectivo = 0.0        # incluye los pagos al bróker (salen de aquí)
        self.acciones_operadas = 0
        self.pagos_totales = 0.0

    # ------------------------------------------------------------------
    def recibir(self, msg: Mensaje) -> None:
        self.model.registrar("FIX", msg, de=msg.emisor, para=self.unique_id)
        if not isinstance(msg, EnterOrder):
            raise TypeError(f"El internalizador no sabe procesar {type(msg).__name__}")
        self.pendientes.append(msg)

    # ------------------------------------------------------------------
    # Fase 5: ejecución fuera de bolsa
    # ------------------------------------------------------------------
    def ejecutar(self) -> None:
        pendientes, self.pendientes = self.pendientes, []
        if not pendientes:
            return
        cotizacion = self.cotizacion_bolsa()
        acciones_pagadas = 0

        for orden in pendientes:
            if cotizacion is None:
                self._responder(Rejected(paso=self.model.steps, emisor=self.unique_id,
                                         id_orden=orden.id_orden,
                                         motivo="no hay precios de referencia"))
                continue

            if orden.lado is Lado.COMPRA:
                precio = cotizacion.precio_venta - self.mejora_precio
                self.acciones -= orden.cantidad
                self.efectivo += precio * orden.cantidad
            else:
                precio = cotizacion.precio_compra + self.mejora_precio
                self.acciones += orden.cantidad
                self.efectivo -= precio * orden.cantidad
            self.acciones_operadas += orden.cantidad
            acciones_pagadas += orden.cantidad

            self.model.registrar_operacion(orden, precio, centro="internalizador")
            self._responder(Executed(paso=self.model.steps, emisor=self.unique_id,
                                     id_orden=orden.id_orden, precio=precio,
                                     lado=orden.lado, cantidad=orden.cantidad))

        if acciones_pagadas:
            importe = self.pago_flujo * acciones_pagadas
            self.efectivo -= importe
            self.pagos_totales += importe
            self._responder(PagoFlujo(paso=self.model.steps, emisor=self.unique_id,
                                      acciones=acciones_pagadas, importe=importe))

    def cotizacion_bolsa(self) -> AddOrder | None:
        for msg in reversed(self.model.bolsa.leer_publicos()):
            if isinstance(msg, AddOrder):
                return msg
        return None

    def _responder(self, msg: Mensaje) -> None:
        self.broker.recibir(msg)

    # ------------------------------------------------------------------
    @property
    def beneficio(self) -> float:
        """Efectivo (ya descontados los pagos) + inventario valorado al valor real."""
        return self.efectivo + self.acciones * self.model.valor_real
