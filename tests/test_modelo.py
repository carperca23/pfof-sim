import pytest

from pfof_sim.modelo import ModeloPFOF


def test_modelo_corre_y_coste_igual_al_margen():
    m = ModeloPFOF(n_particulares=50, margen=0.05, rng=1)
    for _ in range(200):
        m.step()
    df = m.datacollector.get_model_vars_dataframe()
    assert len(df) == 201
    assert m.coste_medio_particulares() == pytest.approx(0.05)


def test_beneficio_creador_es_coste_particulares_sin_saltos():
    """Sin saltos del valor real, lo que gana el creador es lo que pagan de más los particulares."""
    m = ModeloPFOF(p_salto=0.0, rng=2)
    for _ in range(100):
        m.step()
    coste_total = sum(m.particulares.get("coste_total"))
    assert m.creador.beneficio == pytest.approx(coste_total)


def test_misma_semilla_mismo_resultado():
    a, b = ModeloPFOF(rng=7), ModeloPFOF(rng=7)
    for _ in range(100):
        a.step(); b.step()
    assert a.valor_real == b.valor_real
    assert a.creador.beneficio == pytest.approx(b.creador.beneficio)