import pytest

from pfof_sim.bolsa import Bolsa
from pfof_sim.mensajes import AddOrder, EnterOrder, Executed, Lado, OrderExecuted, Rejected

CREADOR = 1
INVERSOR = 2


def cotizar(bolsa, compra=99.95, venta=100.05, cantidad=100):
    bolsa.recibir(AddOrder(paso=bolsa.paso, emisor=CREADOR,
                           precio_compra=compra, precio_venta=venta, cantidad=cantidad))


def orden(lado, cantidad=10, id_orden=1, emisor=INVERSOR):
    return EnterOrder(paso=0, emisor=emisor, id_orden=id_orden, lado=lado, cantidad=cantidad)


def test_sin_precios_rechaza():
    b = Bolsa()
    b.recibir(orden(Lado.COMPRA))
    [msg] = b.recoger_buzon(INVERSOR)
    assert isinstance(msg, Rejected)


def test_compra_al_precio_de_venta():
    b = Bolsa()
    cotizar(b)
    b.recibir(orden(Lado.COMPRA))
    [msg] = b.recoger_buzon(INVERSOR)
    assert isinstance(msg, Executed) and msg.precio == 100.05 and msg.lado is Lado.COMPRA


def test_venta_al_precio_de_compra():
    b = Bolsa()
    cotizar(b)
    b.recibir(orden(Lado.VENTA))
    [msg] = b.recoger_buzon(INVERSOR)
    assert msg.precio == 99.95 and msg.lado is Lado.VENTA


def test_ejecucion_genera_tres_mensajes():
    b = Bolsa()
    cotizar(b)
    b.recibir(orden(Lado.COMPRA, cantidad=10))

    [al_inversor] = b.recoger_buzon(INVERSOR)
    [al_creador] = b.recoger_buzon(CREADOR)
    publicos = [m for m in b.leer_publicos() if isinstance(m, OrderExecuted)]

    assert al_inversor.lado is Lado.COMPRA
    assert al_creador.lado is Lado.VENTA          # el creador vende
    assert len(publicos) == 1 and publicos[0].cantidad == 10


def test_order_executed_no_dice_quien_opero():
    b = Bolsa()
    cotizar(b)
    b.recibir(orden(Lado.COMPRA))
    [pub] = [m for m in b.leer_publicos() if isinstance(m, OrderExecuted)]
    assert pub.emisor == b.id                      # lo firma la bolsa, no el inversor
    assert not hasattr(pub, "id_orden")


def test_sin_cantidad_suficiente_rechaza():
    b = Bolsa()
    cotizar(b, cantidad=10)
    b.recibir(orden(Lado.COMPRA, cantidad=8, id_orden=1))
    b.recibir(orden(Lado.COMPRA, cantidad=5, id_orden=2))
    msgs = b.recoger_buzon(INVERSOR)
    assert isinstance(msgs[0], Executed)
    assert isinstance(msgs[1], Rejected)


def test_recoger_buzon_lo_vacia():
    b = Bolsa()
    cotizar(b)
    b.recibir(orden(Lado.COMPRA))
    assert b.recoger_buzon(INVERSOR)
    assert b.recoger_buzon(INVERSOR) == []


def test_nuevo_paso_vacia_publicos():
    b = Bolsa()
    cotizar(b)
    assert b.leer_publicos()
    b.nuevo_paso(1)
    assert b.leer_publicos() == []


def test_precios_cruzados_dan_error():
    b = Bolsa()
    with pytest.raises(ValueError):
        cotizar(b, compra=100.10, venta=100.00)