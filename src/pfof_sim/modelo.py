"""
Modelo Mesa: particulares + informados + creador de mercado + bolsa
               (+ bróker e internalizador con PFOF).

Con los valores por defecto reproduce el MVP (fase 1): sin informados, con un
creador de mercado que conoce el valor real y sin PFOF.
  Fase 2: n_informados > 0, creador_conoce_valor=False y, opcionalmente, margen_adaptativo.
  Fase 3: cuota_pfof > 0 (proporción de particulares que son clientes del bróker con PFOF).

Orden de cada step (ver diagramas en docs/memoria.md):
  1. Actualizar el valor real (a veces da un salto).
  2. El creador de mercado publica sus precios (ITCH AddOrder).
  3. Particulares e informados, en orden aleatorio, deciden y envían sus
     órdenes: a la bolsa (OUCH, se ejecutan al momento) o, los clientes del
     bróker, al bróker (FIX, se acumulan).
  4. El bróker enruta las órdenes acumuladas al internalizador.
  5. El internalizador las ejecuta mejorando el precio de la bolsa, paga al
     bróker por el flujo y los clientes leen sus confirmaciones.
  6. El creador de mercado lee sus Executed (OUCH) y las operaciones públicas
     (ITCH OrderExecuted); actualiza estimación y margen.
  7. Se registran las métricas.
"""
import itertools
from collections import Counter, deque

import mesa
from mesa.agentset import AgentSet

from pfof_sim.agentes import CreadorMercado, Informado, Particular
from pfof_sim.bolsa import Bolsa
from pfof_sim.mensajes import EnterOrder, Mensaje
from pfof_sim.pfof import Broker, Internalizador


class ModeloPFOF(mesa.Model):
    def __init__(
        self,
        n_particulares: int = 50,
        p_operar: float = 0.1,
        margen: float = 0.05,
        p_salto: float = 0.02,
        tam_salto: float = 0.5,
        valor_inicial: float = 100.0,
        # Fase 2
        n_informados: int = 0,
        p_reaccion: float = 0.3,
        creador_conoce_valor: bool = True,
        impacto: float = 0.01,
        margen_adaptativo: bool = False,
        sensibilidad: float = 1.0,
        # Fase 3
        cuota_pfof: float = 0.0,
        mejora_precio: float = 0.01,
        pago_flujo: float = 0.01,
        rng=None,
    ):
        # La semilla llega como texto desde la interfaz (campo "Semilla")
        if isinstance(rng, str):
            rng = int(rng.strip()) if rng.strip() else None
        super().__init__(rng=rng)
        self.p_salto = p_salto
        self.tam_salto = tam_salto
        self.valor_real = valor_inicial

        # Log de mensajes compartido por todos los centros (solo para visualizar)
        self.log_mensajes: deque[dict] = deque(maxlen=500)
        self.conteo_fix: Counter = Counter()       # mensajes FIX y acciones internalizadas del step
        self.n_mensajes_fix = 0
        self.operaciones_fuera: list[dict] = []    # registro de auditoría del internalizador

        self.bolsa = Bolsa(id_bolsa=0, log=self.log_mensajes)
        self._ids_orden = itertools.count(1)

        self.creador = CreadorMercado(
            self, margen=margen, conoce_valor=creador_conoce_valor, impacto=impacto,
            adaptativo=margen_adaptativo, sensibilidad=sensibilidad,
        )
        self.particulares = Particular.create_agents(self, n_particulares, p_operar=p_operar)
        self.informados = Informado.create_agents(self, n_informados, p_reaccion=p_reaccion)
        # Todos los que envían órdenes, para activarlos mezclados en orden aleatorio
        self.inversores = AgentSet([*self.particulares, *self.informados], random=self.random)

        # Fase 3: bróker con PFOF e internalizador
        self.broker = Broker(self)
        self.internalizador = Internalizador(self, mejora_precio=mejora_precio,
                                             pago_flujo=pago_flujo)
        self.broker.internalizador = self.internalizador
        self.internalizador.broker = self.broker

        n_clientes = round(cuota_pfof * n_particulares)
        lista = list(self.particulares)
        self.clientes_pfof = AgentSet(lista[:n_clientes], random=self.random)
        self.clientes_bolsa = AgentSet(lista[n_clientes:], random=self.random)
        for cliente in self.clientes_pfof:
            cliente.destino = self.broker

        self.datacollector = mesa.DataCollector(model_reporters={
            "Valor real": "valor_real",
            "Estimación creador": lambda m: m.creador.estimacion,
            "Margen creador": lambda m: m.creador.margen,
            "Precio compra": lambda m: m._precio("precio_compra"),
            "Precio venta": lambda m: m._precio("precio_venta"),
            "Coste medio particular": lambda m: m.coste_medio_particulares(),
            "Coste medio cliente PFOF": lambda m: m.coste_medio("clientes_pfof"),
            "Coste medio cliente bolsa": lambda m: m.coste_medio("clientes_bolsa"),
            "Coste particulares": lambda m: m.coste_total("particulares"),
            "Ganancia informados": lambda m: -m.coste_total("informados"),
            "Beneficio creador": lambda m: m.creador.beneficio,
            "Inventario creador": lambda m: m.creador.acciones,
            "Beneficio internalizador": lambda m: m.internalizador.beneficio,
            "Ingresos bróker": lambda m: m.broker.ingresos_pfof,
            "Mensajes": lambda m: m.n_mensajes,
            # Contadores del step (para las gráficas de volumen y de mensajes)
            "Compras": lambda m: m.bolsa.conteo_paso["compra"],
            "Ventas": lambda m: m.bolsa.conteo_paso["venta"],
            "Internalizadas": lambda m: m.conteo_fix["acciones"],
            "Mensajes OUCH": lambda m: m.bolsa.conteo_paso["OUCH"],
            "Mensajes ITCH": lambda m: m.bolsa.conteo_paso["ITCH"],
            "Mensajes FIX": lambda m: m.conteo_fix["FIX"],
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
        if id_agente == self.broker.unique_id:
            return "Bróker"
        if id_agente == self.internalizador.unique_id:
            return "Internalizador"
        if any(a.unique_id == id_agente for a in self.informados):
            return f"Informado {id_agente}"
        return f"Particular {id_agente}"

    def nuevo_id_orden(self) -> int:
        return next(self._ids_orden)

    def step(self) -> None:
        # 1. Valor real
        if self.random.random() < self.p_salto:
            self.valor_real += self.random.choice([-1, 1]) * self.tam_salto

        self.bolsa.nuevo_paso(self.steps)
        self.conteo_fix = Counter()

        # 2. Creador de mercado cotiza
        self.creador.cotizar()

        # 3. Particulares e informados deciden (en orden aleatorio).
        #    La bolsa ejecuta al momento; el bróker acumula las órdenes de sus clientes.
        self.inversores.shuffle_do("step")

        # 4. El bróker enruta el flujo de sus clientes al internalizador
        self.broker.enrutar()

        # 5. El internalizador ejecuta fuera de bolsa y paga al bróker; los clientes leen
        self.internalizador.ejecutar()
        self.clientes_pfof.do("leer_buzon")

        # 6. El creador de mercado se entera de lo que ha hecho y de lo que ha pasado en la bolsa
        self.creador.leer_buzon()
        self.creador.leer_mercado()

        # 7. Métricas
        self.datacollector.collect(self)

    # ------------------------------------------------------------------
    # Comunicación fuera de bolsa (fase 3)
    # ------------------------------------------------------------------
    def registrar(self, protocolo: str, msg: Mensaje, de: int, para: int | None) -> None:
        """Anota un mensaje FIX en el log compartido (solo para medir y visualizar)."""
        self.log_mensajes.append({
            "paso": self.steps, "protocolo": protocolo, "tipo": type(msg).__name__,
            "de": de, "para": para, "msg": msg,
        })
        self.conteo_fix[protocolo] += 1
        self.n_mensajes_fix += 1

    def registrar_operacion(self, orden: EnterOrder, precio: float, centro: str) -> None:
        """Auditoría de una operación fuera de bolsa (el auditor sí sabe quién es el cliente)."""
        cliente = self.broker.clientes_orden.get(orden.id_orden, orden.emisor)
        self.operaciones_fuera.append({
            "paso": self.steps, "agente": cliente, "lado": orden.lado,
            "cantidad": orden.cantidad, "precio": precio, "centro": centro,
        })
        self.conteo_fix["acciones"] += orden.cantidad

    # ------------------------------------------------------------------
    # Métricas
    # ------------------------------------------------------------------
    @property
    def n_mensajes(self) -> int:
        return self.bolsa.n_mensajes_recibidos + self.bolsa.n_mensajes_enviados + self.n_mensajes_fix

    def coste_total(self, grupo: str = "particulares") -> float:
        """Sobrecoste total de un grupo respecto al valor real (negativo = ha ganado)."""
        return sum(getattr(self, grupo).get("coste_total"))

    def coste_medio(self, grupo: str = "particulares") -> float:
        """Sobrecoste medio por acción de un grupo (€ por acción)."""
        agentes = getattr(self, grupo)
        acciones = sum(agentes.get("acciones_operadas")) if len(agentes) else 0
        return self.coste_total(grupo) / acciones if acciones else 0.0

    def coste_medio_particulares(self) -> float:
        return self.coste_medio("particulares")

    @property
    def error_estimacion(self) -> float:
        """Distancia entre lo que cree el creador y el valor real."""
        return self.creador.estimacion - self.valor_real

    def _precio(self, campo: str) -> float | None:
        cot = self.bolsa.cotizacion
        return getattr(cot, campo) if cot else None
