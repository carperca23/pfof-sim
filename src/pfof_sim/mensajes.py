"""
Mensajes entre agentes, inspirados en los protocolos de Nasdaq.
 
- OUCH (privados, agente <-> bolsa): EnterOrder, Executed, Rejected
- ITCH (públicos, bolsa -> todos):   AddOrder, OrderExecuted
- FIX  (privados, fuera de bolsa, fase 3): particular <-> bróker <-> internalizador.
  Reutiliza EnterOrder, Executed y Rejected, y añade PagoFlujo.
 
Versión mínima: sin formato binario y sin latencia.
Los mensajes son inmutables (frozen): una vez enviados no se modifican.
"""
from dataclasses import dataclass
from enum import Enum
 
 
class Lado(Enum):
    COMPRA = "compra"
    VENTA = "venta"
 
 
@dataclass(frozen=True, kw_only=True)
class Mensaje:
    """Base de todos los mensajes."""
    paso: int      # step de Mesa en que se envía
    emisor: int    # id del agente que lo envía (la bolsa también tiene id)
 
 
# ---------- OUCH: privados, agente <-> bolsa ----------
 
@dataclass(frozen=True, kw_only=True)
class EnterOrder(Mensaje):
    """Agente -> bolsa: quiero comprar o vender."""
    id_orden: int
    lado: Lado
    cantidad: int
 
 
@dataclass(frozen=True, kw_only=True)
class Executed(Mensaje):
    """Bolsa -> agente: tu orden se ha ejecutado."""
    id_orden: int
    precio: float
    lado: Lado
    cantidad: int
 
 
@dataclass(frozen=True, kw_only=True)
class Rejected(Mensaje):
    """Bolsa -> agente: no se ha podido ejecutar tu orden."""
    id_orden: int
    motivo: str
 
 
# ---------- ITCH: públicos, bolsa -> todos ----------
 
@dataclass(frozen=True, kw_only=True)
class AddOrder(Mensaje):
    """Precios publicados por el creador de mercado."""
    precio_compra: float   # a cuánto compra el creador de mercado
    precio_venta: float    # a cuánto vende el creador de mercado
    cantidad: int          # acciones disponibles a esos precios
 
 
@dataclass(frozen=True, kw_only=True)
class OrderExecuted(Mensaje):
    """Aviso público de una operación, sin decir quién la hizo."""
    precio: float
    cantidad: int
    lado: Lado   # lado de quien llegó (compraba o vendía)


# ---------- FIX: privados, fuera de bolsa (fase 3, PFOF) ----------

@dataclass(frozen=True, kw_only=True)
class PagoFlujo(Mensaje):
    """Internalizador -> bróker: pago por el flujo de órdenes recibido en el step."""
    acciones: int    # acciones ejecutadas que se pagan
    importe: float   # total pagado (€)