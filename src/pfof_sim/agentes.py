"""
Agentes de la simulación.

El modelo (Mesa) debe ofrecer a los agentes:
    model.bolsa            -> la Bolsa
    model.valor_real       -> valor real oculto de la acción (solo para medir)
    model.steps            -> paso actual (lo lleva Mesa automáticamente)
    model.nuevo_id_orden() -> id único para cada orden
    model.random           -> generador aleatorio de Mesa (reproducible con semilla)
"""
import mesa

from pfof_sim.mensajes import AddOrder, EnterOrder, Executed, Lado, Rejected


class Particular(mesa.Agent):
    """Inversor particular (reactivo).

    Ciclo en cada step:
      1. Decide al azar si opera (probabilidad p_operar).
      2. Si opera, elige al azar comprar o vender y una cantidad.
      3. Envía un EnterOrder a la bolsa (OUCH).
      4. Lee su buzón y actualiza su cartera con lo ejecutado.

    No usa el valor real para decidir: no tiene información.
    El valor real solo se usa para MEDIR su coste de ejecución.
    """

    def __init__(self, model, p_operar: float = 0.1, cantidad_max: int = 10):
        super().__init__(model)
        self.p_operar = p_operar
        self.cantidad_max = cantidad_max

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
        if self.random.random() < self.p_operar:
            self.enviar_orden()
        self.leer_buzon()

    # ------------------------------------------------------------------
    def enviar_orden(self) -> None:
        lado = self.random.choice([Lado.COMPRA, Lado.VENTA])
        cantidad = self.random.randint(1, self.cantidad_max)
        id_orden = self.model.nuevo_id_orden()

        self._pendientes[id_orden] = self.model.valor_real
        self.model.bolsa.recibir(EnterOrder(
            paso=self.model.steps, emisor=self.unique_id,
            id_orden=id_orden, lado=lado, cantidad=cantidad,
        ))

    def leer_buzon(self) -> None:
        for msg in self.model.bolsa.recoger_buzon(self.unique_id):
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
        """Sobrecoste medio por acción operada."""
        if self.acciones_operadas == 0:
            return 0.0
        return self.coste_total / self.acciones_operadas


class CreadorMercado(mesa.Agent):
    """Creador de mercado de la bolsa (versión MVP: reactivo, avaricia fija).

    Ciclo en cada step:
      1. cotizar(): publica un AddOrder con precios alrededor del valor real,
         separados por un margen fijo (su "avaricia").
      2. leer_buzon(): actualiza su inventario y efectivo con los Executed.

    Simplificación del MVP: conoce el valor real. En la fase 2 lo tendrá que
    estimar y ajustará el margen según los informados que perciba.
    """

    def __init__(self, model, margen: float = 0.05, cantidad: int = 10_000):
        super().__init__(model)
        self.margen = margen
        self.cantidad = cantidad

        self.acciones = 0        # inventario (negativo = ha vendido más de lo que ha comprado)
        self.efectivo = 0.0
        self.acciones_operadas = 0

    def cotizar(self) -> None:
        v = self.model.valor_real
        self.model.bolsa.recibir(AddOrder(
            paso=self.model.steps, emisor=self.unique_id,
            precio_compra=v - self.margen,
            precio_venta=v + self.margen,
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

    @property
    def beneficio(self) -> float:
        """Efectivo + inventario valorado al valor real."""
        return self.efectivo + self.acciones * self.model.valor_real