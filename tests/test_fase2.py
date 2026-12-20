"""Tests de la fase 2: informados, estimación del creador y margen adaptativo."""
import statistics

import pytest

from pfof_sim.agentes import CreadorMercado, Informado
from pfof_sim.mensajes import Lado, OrderExecuted
from pfof_sim.modelo import ModeloPFOF
from test_particular import ModeloPrueba


# ----------------------------------------------------------------------
# Informado
# ----------------------------------------------------------------------
def test_informado_compra_si_el_valor_supera_el_precio_de_venta():
    m = ModeloPrueba()
    m.cotizar(margen=0.05)          # 99.95 / 100.05
    m.valor_real = 100.50
    inf = Informado(m, p_reaccion=1.0, cantidad=7)
    inf.step()
    assert inf.acciones == 7 and inf.coste_total == pytest.approx((100.05 - 100.50) * 7)


def test_informado_vende_si_el_valor_cae_bajo_el_precio_de_compra():
    m = ModeloPrueba()
    m.cotizar(margen=0.05)
    m.valor_real = 99.50
    inf = Informado(m, p_reaccion=1.0)
    inf.step()
    assert inf.acciones == -10 and inf.coste_total < 0     # ha ganado


def test_informado_no_opera_si_el_precio_es_justo():
    m = ModeloPrueba()
    m.cotizar(margen=0.05)
    m.valor_real = 100.03            # dentro del margen
    inf = Informado(m, p_reaccion=1.0)
    inf.step()
    assert inf.n_ejecutadas == 0 and inf.n_rechazadas == 0


def test_informado_sin_precios_no_envia_nada():
    m = ModeloPrueba()               # no cotizamos
    inf = Informado(m, p_reaccion=1.0)
    inf.step()
    assert inf.n_ejecutadas == 0 and inf.n_rechazadas == 0


# ----------------------------------------------------------------------
# Creador de mercado
# ----------------------------------------------------------------------
def publicar_operacion(m, lado, cantidad, precio=100.0):
    m.bolsa._publicar(OrderExecuted(paso=m.steps, emisor=m.bolsa.id,
                                    precio=precio, cantidad=cantidad, lado=lado))


def test_creador_estima_con_el_desequilibrio():
    m = ModeloPrueba()
    cm = CreadorMercado(m, conoce_valor=False, impacto=0.01)
    publicar_operacion(m, Lado.COMPRA, 30)
    publicar_operacion(m, Lado.VENTA, 10)
    cm.leer_mercado()
    assert cm.desequilibrio == 20
    assert cm.estimacion == pytest.approx(100.0 + 0.01 * 20)


def test_creador_que_conoce_el_valor_no_se_deja_llevar_por_el_flujo():
    m = ModeloPrueba()
    cm = CreadorMercado(m, conoce_valor=True)
    publicar_operacion(m, Lado.COMPRA, 50)
    cm.leer_mercado()
    assert cm.estimacion == m.valor_real


def test_margen_adaptativo_se_ensancha_con_flujo_unilateral():
    m = ModeloPrueba()
    cm = CreadorMercado(m, margen=0.05, adaptativo=True, impacto=0.01, suavizado=0.5)
    publicar_operacion(m, Lado.COMPRA, 40)
    cm.leer_mercado()
    # media(D²) = 0.5 * 40² = 800 ; media(volumen) = 0.5 * 40 = 20
    assert cm.proteccion == pytest.approx(0.01 * 800 / 20)
    assert cm.margen == pytest.approx(0.05 + 0.4)


def test_flujo_equilibrado_protege_menos_que_flujo_unilateral():
    """Mismo volumen: si compras y ventas se compensan, el margen apenas sube."""
    m1, m2 = ModeloPrueba(), ModeloPrueba()
    equilibrado = CreadorMercado(m1, adaptativo=True)
    unilateral = CreadorMercado(m2, adaptativo=True)
    publicar_operacion(m1, Lado.COMPRA, 20)
    publicar_operacion(m1, Lado.VENTA, 20)
    publicar_operacion(m2, Lado.COMPRA, 40)
    equilibrado.leer_mercado()
    unilateral.leer_mercado()
    assert equilibrado.margen == pytest.approx(equilibrado.margen_base)
    assert unilateral.margen > equilibrado.margen


def test_margen_fijo_no_cambia():
    m = ModeloPrueba()
    cm = CreadorMercado(m, margen=0.05, adaptativo=False)
    publicar_operacion(m, Lado.COMPRA, 40)
    cm.leer_mercado()
    assert cm.margen == 0.05


# ----------------------------------------------------------------------
# Modelo completo
# ----------------------------------------------------------------------
def correr(pasos=600, **params):
    m = ModeloPFOF(**params)
    errores = []
    for _ in range(pasos):
        m.step()
        errores.append(abs(m.error_estimacion))
    return m, statistics.mean(errores)


def test_juego_de_suma_cero_sin_saltos():
    """Con el valor real fijo, lo que gana el creador es lo que pierden particulares e informados."""
    m, _ = correr(p_salto=0.0, n_informados=5, creador_conoce_valor=False, rng=3)
    total_inversores = m.coste_total("particulares") + m.coste_total("informados")
    assert m.creador.beneficio == pytest.approx(total_inversores)


def test_los_informados_descubren_el_precio():
    """Sin informados la estimación se aleja del valor real; con ellos, se queda cerca."""
    _, err_sin = correr(creador_conoce_valor=False, n_informados=0, rng=5)
    _, err_con = correr(creador_conoce_valor=False, n_informados=5, rng=5)
    assert err_con < err_sin / 2


def test_margen_adaptativo_protege_al_creador_y_lo_paga_el_particular():
    base = dict(creador_conoce_valor=False, n_informados=10, rng=11)
    fijo, _ = correr(**base)
    adapt, _ = correr(**base, margen_adaptativo=True)
    assert adapt.creador.beneficio > fijo.creador.beneficio
    assert -adapt.coste_total("informados") < -fijo.coste_total("informados")
    assert adapt.coste_medio_particulares() > fijo.coste_medio_particulares()


def test_por_defecto_reproduce_el_mvp():
    """Sin informados y con el creador informado, el particular paga exactamente el margen."""
    m, err = correr(pasos=200, rng=1)
    assert err == 0
    assert m.coste_medio_particulares() == pytest.approx(0.05)
