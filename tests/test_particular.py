import itertools

import mesa
import pytest

from pfof_sim.agentes import Particular
from pfof_sim.bolsa import Bolsa
from pfof_sim.mensajes import AddOrder

CREADOR = 999   # id ficticio: en estos tests los precios los publicamos a mano


class ModeloPrueba(mesa.Model):
    """Modelo mínimo para probar al particular sin el resto de agentes."""

    def __init__(self, seed=42):
        super().__init__(rng=seed)
        self.bolsa = Bolsa()
        self.valor_real = 100.0
        self._ids = itertools.count(1)

    def nuevo_id_orden(self):
        return next(self._ids)

    def cotizar(self, margen=0.05, cantidad=1000):
        self.bolsa.recibir(AddOrder(
            paso=self.steps, emisor=CREADOR,
            precio_compra=self.valor_real - margen,
            precio_venta=self.valor_real + margen,
            cantidad=cantidad,
        ))


def test_siempre_opera_con_p_1():
    m = ModeloPrueba()
    m.cotizar()
    p = Particular(m, p_operar=1.0)
    for _ in range(20):
        p.step()
    assert p.n_ejecutadas == 20


def test_nunca_opera_con_p_0():
    m = ModeloPrueba()
    m.cotizar()
    p = Particular(m, p_operar=0.0)
    for _ in range(20):
        p.step()
    assert p.n_ejecutadas == 0 and p.n_rechazadas == 0


def test_coste_medio_igual_al_margen():
    """Con el valor real fijo, el particular paga exactamente el margen."""
    m = ModeloPrueba()
    m.cotizar(margen=0.05)
    p = Particular(m, p_operar=1.0)
    for _ in range(50):
        p.step()
    assert p.coste_medio == pytest.approx(0.05)


def test_cartera_cuadra():
    """Acciones y efectivo coherentes: efectivo = -sum(precio * acciones netas)."""
    m = ModeloPrueba()
    m.cotizar(margen=0.05)
    p = Particular(m, p_operar=1.0)
    for _ in range(50):
        p.step()
    valor_cartera = p.efectivo + p.acciones * m.valor_real
    assert valor_cartera == pytest.approx(-p.coste_total)


def test_sin_precios_rechaza():
    m = ModeloPrueba()          # no cotizamos
    p = Particular(m, p_operar=1.0)
    p.step()
    assert p.n_rechazadas == 1 and p.n_ejecutadas == 0