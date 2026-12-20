"""
Bolsa simplificada (sin libro de órdenes).

- El creador de mercado publica sus precios con un AddOrder.
- Cada EnterOrder se ejecuta al momento contra esos precios:
    compra -> al precio_venta del creador de mercado
    venta  -> al precio_compra del creador de mercado
- Si no hay precios o no queda cantidad suficiente, se responde Rejected.

Por cada ejecución se emiten tres mensajes:
    Executed      -> a quien envió la orden          (OUCH, privado)
    Executed      -> al creador de mercado           (OUCH, privado)
    OrderExecuted -> a todos, sin decir quién operó  (ITCH, público)

La bolsa no es un agente de Mesa: no decide nada, solo aplica reglas.
"""
from collections import Counter, defaultdict, deque

from pfof_sim.mensajes import (
    AddOrder,
    EnterOrder,
    Executed,
    Lado,
    Mensaje,
    OrderExecuted,
    Rejected,
)


def lado_contrario(lado: Lado) -> Lado:
    return Lado.VENTA if lado is Lado.COMPRA else Lado.COMPRA


class Bolsa:
    def __init__(self, id_bolsa: int = 0, log: deque | None = None):
        self.id = id_bolsa
        self.paso = 0

        # Precios vigentes del creador de mercado (último AddOrder recibido)
        self.cotizacion: AddOrder | None = None
        # Acciones que quedan disponibles a esos precios en cada lado
        self.disponible: dict[Lado, int] = {Lado.COMPRA: 0, Lado.VENTA: 0}

        # Mensajes de salida
        self.publicos: list[Mensaje] = []                   # ITCH del step
        self.buzones: dict[int, list[Mensaje]] = defaultdict(list)  # OUCH por agente

        # Contador de mensajes (para las métricas)
        self.n_mensajes_recibidos = 0
        self.n_mensajes_enviados = 0

        # Registro de auditoría: la bolsa sí sabe quién ha operado.
        # Solo se usa para medir y visualizar; los agentes no lo ven.
        self.registro_operaciones: list[dict] = []
        # Últimos mensajes. El modelo puede pasar un log compartido con otros centros (fase 3)
        self.log_mensajes: deque[dict] = log if log is not None else deque(maxlen=500)
        self.conteo_paso: Counter = Counter()                 # contadores del step actual

    # ------------------------------------------------------------------
    # Ciclo de cada step
    # ------------------------------------------------------------------
    def nuevo_paso(self, paso: int) -> None:
        """Al empezar cada step: actualiza el paso y vacía el feed público."""
        self.paso = paso
        self.publicos.clear()
        self.conteo_paso = Counter()

    # ------------------------------------------------------------------
    # Entrada de mensajes
    # ------------------------------------------------------------------
    def recibir(self, msg: Mensaje) -> None:
        """Punto de entrada único: los agentes envían aquí sus mensajes."""
        self.n_mensajes_recibidos += 1
        self._log("OUCH", msg, de=msg.emisor, para=self.id)
        if isinstance(msg, AddOrder):
            self._publicar_precios(msg)
        elif isinstance(msg, EnterOrder):
            self._procesar_orden(msg)
        else:
            raise TypeError(f"La bolsa no sabe procesar {type(msg).__name__}")

    # ------------------------------------------------------------------
    # Salida de mensajes
    # ------------------------------------------------------------------
    def leer_publicos(self) -> list[Mensaje]:
        """Feed ITCH del step. Cualquier agente puede leerlo (no se borra)."""
        return list(self.publicos)

    def recoger_buzon(self, id_agente: int) -> list[Mensaje]:
        """Mensajes OUCH privados de un agente. Se borran al recogerlos."""
        return self.buzones.pop(id_agente, [])

    # ------------------------------------------------------------------
    # Lógica interna
    # ------------------------------------------------------------------
    def _publicar_precios(self, add: AddOrder) -> None:
        if add.precio_compra >= add.precio_venta:
            raise ValueError("El precio de compra debe ser menor que el de venta")
        if add.cantidad <= 0:
            raise ValueError("La cantidad publicada debe ser positiva")

        self.cotizacion = add
        self.disponible = {Lado.COMPRA: add.cantidad, Lado.VENTA: add.cantidad}
        self._publicar(add)

    def _procesar_orden(self, orden: EnterOrder) -> None:
        if orden.cantidad <= 0:
            self._rechazar(orden, "cantidad no válida")
            return
        if self.cotizacion is None:
            self._rechazar(orden, "no hay precios publicados")
            return
        if orden.cantidad > self.disponible[orden.lado]:
            self._rechazar(orden, "no hay cantidad suficiente")
            return

        # Quien compra paga el precio de venta del creador; quien vende cobra el de compra
        if orden.lado is Lado.COMPRA:
            precio = self.cotizacion.precio_venta
        else:
            precio = self.cotizacion.precio_compra

        self.disponible[orden.lado] -= orden.cantidad
        creador = self.cotizacion.emisor

        self.registro_operaciones.append({
            "paso": self.paso, "agente": orden.emisor, "lado": orden.lado,
            "cantidad": orden.cantidad, "precio": precio,
        })
        self.conteo_paso[orden.lado.value] += orden.cantidad

        # OUCH: confirmación a quien envió la orden
        self._enviar(orden.emisor, Executed(
            paso=self.paso, emisor=self.id, id_orden=orden.id_orden,
            lado=orden.lado, precio=precio, cantidad=orden.cantidad,
        ))
        # OUCH: confirmación al creador de mercado (lado contrario)
        self._enviar(creador, Executed(
            paso=self.paso, emisor=self.id, id_orden=orden.id_orden,
            lado=lado_contrario(orden.lado), precio=precio, cantidad=orden.cantidad,
        ))
        # ITCH: aviso público, sin decir quién operó
        self._publicar(OrderExecuted(
            paso=self.paso, emisor=self.id,
            precio=precio, cantidad=orden.cantidad, lado=orden.lado,
        ))

    def _rechazar(self, orden: EnterOrder, motivo: str) -> None:
        self._enviar(orden.emisor, Rejected(
            paso=self.paso, emisor=self.id, id_orden=orden.id_orden, motivo=motivo,
        ))

    def _enviar(self, destinatario: int, msg: Mensaje) -> None:
        self.buzones[destinatario].append(msg)
        self.n_mensajes_enviados += 1
        self._log("OUCH", msg, de=self.id, para=destinatario)

    def _publicar(self, msg: Mensaje) -> None:
        self.publicos.append(msg)
        self.n_mensajes_enviados += 1
        self._log("ITCH", msg, de=self.id, para=None)   # None = todos

    def _log(self, protocolo: str, msg: Mensaje, de: int, para: int | None) -> None:
        """Guarda el mensaje en el log (solo para visualizar el flujo)."""
        self.log_mensajes.append({
            "paso": self.paso, "protocolo": protocolo, "tipo": type(msg).__name__,
            "de": de, "para": para, "msg": msg,
        })
        self.conteo_paso[protocolo] += 1