"""Tests de la fase 3: bróker con PFOF e internalizador."""
import pytest

from pfof_sim.mensajes import EnterOrder, Executed, Lado, OrderExecuted, PagoFlujo, Rejected
from pfof_sim.modelo import ModeloPFOF


def modelo_pfof(**params):
    """Todos los particulares son clientes del bróker y operan en cada step; valor real fijo."""
    base = dict(n_particulares=4, p_operar=1.0, p_salto=0.0, margen=0.05,
                cuota_pfof=1.0, mejora_precio=0.01, pago_flujo=0.002, rng=1)
    return ModeloPFOF(**{**base, **params})


def test_cuota_reparte_clientes():
    m = ModeloPFOF(n_particulares=10, cuota_pfof=0.3)
    assert len(m.clientes_pfof) == 3 and len(m.clientes_bolsa) == 7
    assert all(c.destino is m.broker for c in m.clientes_pfof)
    assert all(c.destino is m.bolsa for c in m.clientes_bolsa)


def test_sin_pfof_broker_e_internalizador_no_hacen_nada():
    m = ModeloPFOF(n_informados=5, creador_conoce_valor=False, rng=2)
    for _ in range(100):
        m.step()
    assert m.broker.acciones_enrutadas == 0
    assert m.internalizador.acciones_operadas == 0
    assert m.n_mensajes_fix == 0


def test_el_cliente_cobra_la_mejora_de_precio():
    """Con el valor real fijo, el cliente paga exactamente margen - mejora."""
    m = modelo_pfof()
    for _ in range(50):
        m.step()
    assert m.coste_medio("clientes_pfof") == pytest.approx(0.05 - 0.01)


def test_precios_del_internalizador():
    m = modelo_pfof()
    m.step()
    for op in m.operaciones_fuera:
        if op["lado"] is Lado.COMPRA:
            assert op["precio"] == pytest.approx(100.05 - 0.01)
        else:
            assert op["precio"] == pytest.approx(99.95 + 0.01)


def test_el_internalizador_paga_al_broker_por_accion():
    m = modelo_pfof()
    for _ in range(30):
        m.step()
    acciones = m.internalizador.acciones_operadas
    assert acciones > 0
    assert m.broker.ingresos_pfof == pytest.approx(0.002 * acciones)
    assert m.internalizador.pagos_totales == pytest.approx(m.broker.ingresos_pfof)


def test_la_bolsa_no_ve_lo_internalizado():
    m = modelo_pfof()
    for _ in range(20):
        m.step()
        assert not any(isinstance(x, OrderExecuted) for x in m.bolsa.leer_publicos())
    assert m.bolsa.registro_operaciones == []
    assert m.internalizador.acciones_operadas > 0


def test_ruta_de_mensajes_fix():
    """Cliente -> bróker -> internalizador -> bróker -> cliente, más un PagoFlujo por step."""
    m = modelo_pfof(n_particulares=1)
    m.step()
    fix = [(e["tipo"], m.nombre(e["de"]), m.nombre(e["para"]))
           for e in m.log_mensajes if e["protocolo"] == "FIX"]
    cliente = m.nombre(next(iter(m.clientes_pfof)).unique_id)
    assert fix == [
        ("EnterOrder", cliente, "Bróker"),
        ("EnterOrder", "Bróker", "Internalizador"),
        ("Executed", "Internalizador", "Bróker"),
        ("Executed", "Bróker", cliente),
        ("PagoFlujo", "Internalizador", "Bróker"),
    ]


def test_sin_precios_de_referencia_rechaza():
    m = modelo_pfof(n_particulares=1)
    cliente = next(iter(m.clientes_pfof))
    m.broker.recibir(EnterOrder(paso=0, emisor=cliente.unique_id, id_orden=999,
                                lado=Lado.COMPRA, cantidad=5))
    m.broker.enrutar()
    m.internalizador.ejecutar()            # la bolsa aún no ha publicado precios
    [msg] = m.broker.recoger_buzon(cliente.unique_id)
    assert isinstance(msg, Rejected) and m.broker.ingresos_pfof == 0


def test_internalizador_rechaza_mensajes_desconocidos():
    m = modelo_pfof()
    with pytest.raises(TypeError):
        m.internalizador.recibir(PagoFlujo(paso=0, emisor=0, acciones=1, importe=1.0))


def test_el_dinero_se_conserva():
    """Valor real fijo: lo que ganan creador, internalizador y bróker es lo que pierden los inversores."""
    m = ModeloPFOF(p_salto=0.0, n_informados=5, creador_conoce_valor=False,
                   margen_adaptativo=True, cuota_pfof=0.5, rng=4)
    for _ in range(300):
        m.step()
    ganan = m.creador.beneficio + m.internalizador.beneficio + m.broker.ingresos_pfof
    pierden = m.coste_total("particulares") + m.coste_total("informados")
    assert ganan == pytest.approx(pierden)


def test_el_pfof_ensancha_el_margen_de_la_bolsa():
    """Sin el flujo de particulares, en la bolsa domina el informado y el creador se protege más."""
    def margen_medio(cuota):
        m = ModeloPFOF(n_informados=10, creador_conoce_valor=False, margen_adaptativo=True,
                       cuota_pfof=cuota, rng=6)
        margenes = []
        for _ in range(500):
            m.step()
            margenes.append(m.creador.margen)
        return sum(margenes) / len(margenes), m

    sin, m_sin = margen_medio(0.0)
    con, m_con = margen_medio(1.0)
    assert con > sin
    assert m_con.creador.beneficio < m_sin.creador.beneficio


def test_executed_del_cliente_lo_firma_el_broker():
    m = modelo_pfof(n_particulares=1)
    cliente = next(iter(m.clientes_pfof))
    cliente.leer_buzon = lambda: None      # que no lo recoja el modelo
    m.step()
    [msg] = m.broker.recoger_buzon(cliente.unique_id)
    assert isinstance(msg, Executed) and msg.emisor == m.broker.unique_id
