"""
Agentes de la simulación.

El modelo (Mesa) debe ofrecer a los agentes:
    model.bolsa            -> la Bolsa
    model.valor_real       -> valor real oculto de la acción
    model.steps            -> paso actual (lo lleva Mesa automáticamente)
    model.nuevo_id_orden() -> id único para cada orden
    model.random           -> generador aleatorio de Mesa (reproducible con semilla)

Quién puede usar el valor real para DECIDIR:
    Particular      -> no (solo se usa para medir su coste)
    Informado       -> sí (es lo que le hace informado)
    CreadorMercado  -> solo si conoce_valor=True (MVP); si no, lo estima del feed ITCH
"""
import mesa

from pfof_sim.mensajes import AddOrder, EnterOrder, Executed, Lado, OrderExecuted, Rejected


class Inversor(mesa.Agent):
    """Base común de quien envía órdenes (particulares e informados).

    Ciclo en cada step:
      1. decidir() -> (lado, cantidad) o None. Lo define cada subclase.
      2. Si hay decisión, envía un EnterOrder a su destino.
      3. Lee su buzón y actualiza su cartera con lo ejecutado.

    El destino es la bolsa (OUCH) o, para los clientes de un bróker con PFOF
    (fase 3), el bróker (FIX). Ambos ofrecen recibir() y recoger_buzon().
    """

    def __init__(self, model):
        super().__init__(model)
        self.destino = model.bolsa
        # Cartera
        self.acciones = 0
        self.efectivo = 0.0

        # Métricas
        self.coste_total = 0.0          # cuánto ha pagado de más respecto al valor real
        self.acciones_operadas = 0
        self.n_ejecutadas = 0
        self.n_rechazadas = 0

        # Valor real en el momento de enviar cada orden (para medir el coste)
        self._pendientes: dict[int, float] = {}

    # ------------------------------------------------------------------
    def step(self) -> None:
        decision = self.decidir()
        if decision is not None:
            self.enviar_orden(*decision)
        self.leer_buzon()

    def decidir(self) -> tuple[Lado, int] | None:
        raise NotImplementedError

    # ------------------------------------------------------------------
    def enviar_orden(self, lado: Lado, cantidad: int) -> None:
        id_orden = self.model.nuevo_id_orden()
        self._pendientes[id_orden] = self.model.valor_real
        self.destino.recibir(EnterOrder(
            paso=self.model.steps, emisor=self.unique_id,
            id_orden=id_orden, lado=lado, cantidad=cantidad,
        ))

    def leer_buzon(self) -> None:
        for msg in self.destino.recoger_buzon(self.unique_id):
            if isinstance(msg, Executed):
                self._registrar_ejecucion(msg)
            elif isinstance(msg, Rejected):
                self.n_rechazadas += 1
                self._pendientes.pop(msg.id_orden, None)

    def _registrar_ejecucion(self, msg: Executed) -> None:
        valor_real = self._pendientes.pop(msg.id_orden)

        if msg.lado is Lado.COMPRA:
            self.acciones += msg.cantidad
            self.efectivo -= msg.precio * msg.cantidad
            coste = (msg.precio - valor_real) * msg.cantidad   # pagó de más
        else:
            self.acciones -= msg.cantidad
            self.efectivo += msg.precio * msg.cantidad
            coste = (valor_real - msg.precio) * msg.cantidad   # cobró de menos

        self.coste_total += coste
        self.acciones_operadas += msg.cantidad
        self.n_ejecutadas += 1

    # ------------------------------------------------------------------
    @property
    def coste_medio(self) -> float:
        """Sobrecoste medio por acción operada (negativo = ha ganado)."""
        if self.acciones_operadas == 0:
            return 0.0
        return self.coste_total / self.acciones_operadas


class Particular(Inversor):
    """Inversor particular (reactivo, sin información).

    Decide al azar si opera (probabilidad p_operar), el lado y la cantidad.
    No usa el valor real para decidir: el valor real solo se usa para MEDIR
    su coste de ejecución.
    """

    def __init__(self, model, p_operar: float = 0.1, cantidad_max: int = 10):
        super().__init__(model)
        self.p_operar = p_operar
        self.cantidad_max = cantidad_max

    def decidir(self) -> tuple[Lado, int] | None:
        if self.random.random() >= self.p_operar:
            return None
        lado = self.random.choice([Lado.COMPRA, Lado.VENTA])
        cantidad = self.random.randint(1, self.cantidad_max)
        return lado, cantidad


class Informado(Inversor):
    """Inversor informado (fase 2): conoce el valor real.

    Lee los precios vigentes en el feed público (ITCH AddOrder) y solo opera
    cuando el creador de mercado se ha equivocado lo bastante:
        valor real > precio de venta  -> compra (la acción está barata)
        valor real < precio de compra -> vende  (la acción está cara)
    Así gana a costa del creador de mercado: es la selección adversa.

    p_reaccion es la probabilidad de estar atento en cada step (latencia):
    con p_reaccion < 1 no reaccionan todos los informados en el mismo instante.
    """

    def __init__(self, model, p_reaccion: float = 0.3, cantidad: int = 10):
        super().__init__(model)
        self.p_reaccion = p_reaccion
        self.cantidad = cantidad

    def decidir(self) -> tuple[Lado, int] | None:
        if self.random.random() >= self.p_reaccion:
            return None
        cotizacion = self.ultima_cotizacion()
        if cotizacion is None:
            return None
        v = self.model.valor_real
        if v > cotizacion.precio_venta:
            return Lado.COMPRA, self.cantidad
        if v < cotizacion.precio_compra:
            return Lado.VENTA, self.cantidad
        return None

    def ultima_cotizacion(self) -> AddOrder | None:
        for msg in reversed(self.model.bolsa.leer_publicos()):
            if isinstance(msg, AddOrder):
                return msg
        return None


class CreadorMercado(mesa.Agent):
    """Creador de mercado de la bolsa.

    Ciclo en cada step:
      1. cotizar(): publica un AddOrder alrededor de su estimación del valor,
         separado por su margen actual.
      2. leer_buzon(): actualiza su inventario y efectivo con los Executed (OUCH).
      3. leer_mercado(): lee las operaciones públicas del step (ITCH) y con ellas
         actualiza su estimación del valor y, si es adaptativo, su margen.

    Modos:
      conoce_valor=True  (MVP)    -> cotiza alrededor del valor real.
      conoce_valor=False (fase 2) -> lo estima con el desequilibrio de órdenes:
            estimación += impacto * (acciones compradas - acciones vendidas)
         Si hay más compras que ventas, sospecha que el valor ha subido.

      adaptativo=False -> margen fijo = margen_base (su "avaricia").
      adaptativo=True  -> además cubre la pérdida esperada por acción:
            margen = margen_base + sensibilidad * impacto * media(D²) / media(volumen)
         Si en un step opera `volumen` acciones con desequilibrio D, su inventario
         cambia en -D y su estimación en impacto*D: espera perder impacto*D² en
         ese step, es decir impacto*D²/volumen por acción. Con flujo de ruido
         (D pequeño frente al volumen) la protección es pequeña; con flujo
         unilateral, típico de los informados, se acerca a impacto*volumen.
         Depende de la PROPORCIÓN de flujo informado, como en Glosten-Milgrom.
    """

    def __init__(
        self,
        model,
        margen: float = 0.05,
        cantidad: int = 10_000,
        conoce_valor: bool = True,
        impacto: float = 0.01,
        adaptativo: bool = False,
        sensibilidad: float = 1.0,
        suavizado: float = 0.1,
    ):
        super().__init__(model)
        self.margen_base = margen
        self.margen = margen
        self.cantidad = cantidad
        self.conoce_valor = conoce_valor
        self.impacto = impacto
        self.adaptativo = adaptativo
        self.sensibilidad = sensibilidad
        self.suavizado = suavizado

        # El valor inicial es público: todos empiezan sabiéndolo
        self.estimacion = model.valor_real
        self.desequilibrio = 0              # del último step (compras - ventas)
        self.volumen = 0                    # del último step (compras + ventas)
        # Medias móviles exponenciales para el margen adaptativo
        self.desequilibrio2_medio = 0.0     # media de D²
        self.volumen_medio = 0.0            # media del volumen

        self.acciones = 0        # inventario (negativo = ha vendido más de lo que ha comprado)
        self.efectivo = 0.0
        self.acciones_operadas = 0

    # ------------------------------------------------------------------
    def cotizar(self) -> None:
        centro = self.model.valor_real if self.conoce_valor else self.estimacion
        self.model.bolsa.recibir(AddOrder(
            paso=self.model.steps, emisor=self.unique_id,
            precio_compra=centro - self.margen,
            precio_venta=centro + self.margen,
            cantidad=self.cantidad,
        ))

    def leer_buzon(self) -> None:
        for msg in self.model.bolsa.recoger_buzon(self.unique_id):
            if isinstance(msg, Executed):
                if msg.lado is Lado.COMPRA:
                    self.acciones += msg.cantidad
                    self.efectivo -= msg.precio * msg.cantidad
                else:
                    self.acciones -= msg.cantidad
                    self.efectivo += msg.precio * msg.cantidad
                self.acciones_operadas += msg.cantidad

    def leer_mercado(self) -> None:
        """Actualiza estimación y margen con el feed ITCH del step."""
        operaciones = [m for m in self.model.bolsa.leer_publicos() if isinstance(m, OrderExecuted)]
        self.desequilibrio = sum(
            m.cantidad if m.lado is Lado.COMPRA else -m.cantidad for m in operaciones
        )
        self.volumen = sum(m.cantidad for m in operaciones)

        if self.conoce_valor:
            self.estimacion = self.model.valor_real
        else:
            self.estimacion += self.impacto * self.desequilibrio

        if self.adaptativo:
            a = self.suavizado
            self.desequilibrio2_medio = (1 - a) * self.desequilibrio2_medio + a * self.desequilibrio ** 2
            self.volumen_medio = (1 - a) * self.volumen_medio + a * self.volumen
            self.margen = self.margen_base + self.sensibilidad * self.proteccion

    @property
    def proteccion(self) -> float:
        """Pérdida esperada por acción frente al flujo informado (en €)."""
        if self.volumen_medio == 0:
            return 0.0
        return self.impacto * self.desequilibrio2_medio / self.volumen_medio

    # ------------------------------------------------------------------
    @property
    def beneficio(self) -> float:
        """Efectivo + inventario valorado al valor real."""
        return self.efectivo + self.acciones * self.model.valor_real
