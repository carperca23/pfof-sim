"""
Modelo Mesa del MVP: particulares + creador de mercado + bolsa (sin PFOF).

Orden de cada step (ver diagrama de flujo):
  1. Actualizar el valor real (a veces da un salto).
  2. El creador de mercado publica sus precios (ITCH AddOrder).
  3. Los particulares deciden y envían sus órdenes (OUCH EnterOrder).
  6. La bolsa ejecuta al momento (dentro de bolsa.recibir).
     El creador de mercado lee sus Executed.
  7. Se registran las métricas.
"""
import itertools

import mesa

from pfof_sim.agentes import CreadorMercado, Particular
from pfof_sim.bolsa import Bolsa


class ModeloPFOF(mesa.Model):
    def __init__(
        self,
        n_particulares: int = 50,
        p_operar: float = 0.1,
        margen: float = 0.05,
        p_salto: float = 0.02,
        tam_salto: float = 0.5,
        valor_inicial: float = 100.0,
        rng=None,
    ):
        # La semilla llega como texto desde la interfaz (campo "Semilla")
        if isinstance(rng, str):
            rng = int(rng.strip()) if rng.strip() else None
        super().__init__(rng=rng)
        self.p_salto = p_salto
        self.tam_salto = tam_salto
        self.valor_real = valor_inicial

        self.bolsa = Bolsa(id_bolsa=0)
        self._ids_orden = itertools.count(1)

        self.creador = CreadorMercado(self, margen=margen)
        self.particulares = Particular.create_agents(self, n_particulares, p_operar=p_operar)

        self.datacollector = mesa.DataCollector(model_reporters={
            "Valor real": "valor_real",
            "Precio compra": lambda m: m._precio("precio_compra"),
            "Precio venta": lambda m: m._precio("precio_venta"),
            "Coste medio particular": lambda m: m.coste_medio_particulares(),
            "Beneficio creador": lambda m: m.creador.beneficio,
            "Inventario creador": lambda m: m.creador.acciones,
            "Mensajes": lambda m: m.bolsa.n_mensajes_recibidos + m.bolsa.n_mensajes_enviados,
            # Contadores del step (para las gráficas de volumen y de mensajes)
            "Compras": lambda m: m.bolsa.conteo_paso["compra"],
            "Ventas": lambda m: m.bolsa.conteo_paso["venta"],
            "Mensajes OUCH": lambda m: m.bolsa.conteo_paso["OUCH"],
            "Mensajes ITCH": lambda m: m.bolsa.conteo_paso["ITCH"],
        })
        self.datacollector.collect(self)

    # ------------------------------------------------------------------
    def nombre(self, id_agente: int | None) -> str:
        """Nombre legible de un agente (para la visualización)."""
        if id_agente is None:
            return "Todos"
        if id_agente == self.bolsa.id:
            return "Bolsa"
        if id_agente == self.creador.unique_id:
            return "Creador de mercado"
        return f"Particular {id_agente}"

    def nuevo_id_orden(self) -> int:
        return next(self._ids_orden)

    def step(self) -> None:
        # 1. Valor real
        if self.random.random() < self.p_salto:
            self.valor_real += self.random.choice([-1, 1]) * self.tam_salto

        self.bolsa.nuevo_paso(self.steps)

        # 2. Creador de mercado cotiza
        self.creador.cotizar()

        # 3. Particulares deciden (en orden aleatorio); la bolsa ejecuta al momento
        self.particulares.shuffle_do("step")

        # 6. El creador de mercado se entera de lo que ha hecho
        self.creador.leer_buzon()

        # 7. Métricas
        self.datacollector.collect(self)

    # ------------------------------------------------------------------
    def coste_medio_particulares(self) -> float:
        coste = sum(self.particulares.get("coste_total"))
        acciones = sum(self.particulares.get("acciones_operadas"))
        return coste / acciones if acciones else 0.0

    def _precio(self, campo: str) -> float | None:
        cot = self.bolsa.cotizacion
        return getattr(cot, campo) if cot else None
