# pfof-sim

Simulación basada en agentes (con [Mesa](https://mesa.readthedocs.io/)) para estudiar el
**pago por flujo de órdenes** (*payment for order flow*, PFOF) y cuánto le cuesta a un
inversor particular ejecutar sus órdenes.

El modelo se ha construido en tres fases, que se activan con parámetros:

- **Fase 1 (MVP)**: inversores particulares que operan contra un único creador de mercado a
  través de una bolsa simplificada.
- **Fase 2**: inversores **informados**, un creador de mercado que **estima** el valor real a
  partir de las operaciones públicas y un **margen adaptativo** que se protege de la selección
  adversa.
- **Fase 3 (PFOF)**: un **bróker** minorista vende el flujo de sus clientes a un
  **internalizador**, que lo ejecuta fuera de bolsa mejorando el precio de la bolsa y le paga
  por cada acción.

Los agentes se comunican solo con mensajes, inspirados en protocolos reales:

- **OUCH** (privados) e **ITCH** (públicos) de Nasdaq, en la bolsa.
- **FIX**, fuera de bolsa.

La explicación completa del modelo, las fases de cada step, el protocolo de mensajes y los
resultados está en la memoria: **[docs/memoria.md](docs/memoria.md)**.

---

## Requisitos

- **Python 3.12** o superior.
- **[uv](https://docs.astral.sh/uv/)**, el gestor de proyectos recomendado. Si no tienes
  Python 3.12, uv lo descarga por ti.
- Git, para clonar el repositorio.

## Instalación

### 1. Instalar uv (solo la primera vez)

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

macOS / Linux:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Cierra y vuelve a abrir la terminal, y comprueba que funciona con `uv --version`.

### 2. Clonar el proyecto e instalar las dependencias

```bash
git clone <url-del-repositorio> pfof-sim
cd pfof-sim
uv sync
```

`uv sync` crea el entorno virtual `.venv/` con la versión de Python de `.python-version` e
instala las versiones exactas fijadas en `uv.lock`. Instala Mesa con sus extras recomendados
(Solara, Matplotlib, pandas…) y pytest.

<details>
<summary>Alternativa sin uv (pip + venv)</summary>

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -e .
pip install pytest
```

Con esta opción, quita el prefijo `uv run` de todos los comandos siguientes.
</details>

## Ejecución

Todos los comandos se ejecutan desde la raíz del proyecto.

### Visualización interactiva (navegador)

```bash
uv run solara run app.py
```

Abre <http://localhost:8765> (se abre solo en la mayoría de sistemas).

![Interfaz de la simulación](docs/img/interfaz.png)

En la página puedes:

- Ajustar los parámetros en la barra lateral. Están agrupados por fase, cada slider muestra su
  valor y tiene debajo una línea que explica qué hace. Los cambios se aplican al pulsar
  **Reset**; hasta entonces aparece un aviso de cambios sin aplicar.
  - **Mercado**: semilla, número de particulares y probabilidad de operar, margen base del
    creador de mercado, y probabilidad y tamaño de los saltos del valor real.
  - **Información asimétrica (fase 2)**: número de informados y su probabilidad de reacción,
    si el creador conoce el valor real, impacto y margen adaptativo.
  - **Pago por flujo de órdenes (fase 3)**: cuota de clientes del bróker, mejora de precio del
    internalizador y pago por flujo.
- Avanzar paso a paso (**Step**) o en continuo (**Play** / **Pause**). *Steps por refresco*
  indica cuántos steps avanza cada clic o cada refresco: súbelo para ir más rápido.
- Cambiar de pestaña:
  - **Mercado**: precios y operaciones (con la estimación del creador y las operaciones
    internalizadas), volumen en bolsa y fuera, sobrecoste del particular por canal, quién gana
    y quién pierde, y beneficio e inventario del creador de mercado.
  - **Mensajes y detalle**: últimas operaciones (en bolsa o fuera), flujo de mensajes
    OUCH/ITCH/FIX, mensajes por step y posición de cada inversor.

Para usar otro puerto: `uv run solara run app.py --port 8800`.

**Para ver la selección adversa:** pon unos 10 informados, desmarca *El creador conoce el
valor real*, pulsa **Reset** y luego **Play**. Después repite con *Margen adaptativo* marcado y
compara la gráfica de quién gana y quién pierde.

**Para ver el efecto del PFOF:** con la misma configuración y el margen adaptativo marcado,
sube la *Cuota de clientes del bróker* al 50 % y pulsa **Reset**. Compara el coste de los
clientes del bróker con el de los clientes de la bolsa, y luego mira qué pasa con el margen de
la bolsa con una cuota del 100 %.

La memoria explica con capturas lo que se ve en cada uno de estos escenarios (secciones 9 a
11). Para regenerar las capturas, con la app en marcha:
`uv run --with playwright python scripts/capturas.py` (necesita Google Chrome).

### Simulación rápida en la terminal

```bash
uv run pfof-sim
uv run pfof-sim --pasos 1000 --semilla 7 --particulares 100 --margen 0.10
uv run pfof-sim --informados 10 --estima --adaptativo      # fase 2
uv run pfof-sim --informados 10 --estima --adaptativo --pfof 0.5 --mejora 0.1   # fase 3
```

Corre una simulación sin interfaz y muestra un resumen: operaciones, mensajes, estimación y
margen del creador, coste medio del particular, ganancia de los informados, y beneficio e
inventario del creador, y con PFOF el coste por canal y lo que ganan internalizador y bróker.

| Opción         | Qué hace                                                       |
|----------------|----------------------------------------------------------------|
| `--informados` | Número de inversores informados                                |
| `--estima`     | El creador no conoce el valor real y lo estima                 |
| `--adaptativo` | Activa el margen adaptativo                                    |
| `--pfof`       | Proporción de particulares que son clientes del bróker con PFOF |
| `--mejora`     | Mejora de precio del internalizador                            |
| `--pago`       | Pago por flujo                                                 |

### Experimentos por lotes

```bash
uv run python experimentos.py                      # las tres fases
uv run python experimentos.py --fase 3 --semillas 10
uv run python experimentos.py --pasos 1000 --csv resultados.csv
```

Repite cada combinación de parámetros con varias semillas e imprime la media de las métricas
finales:

- **Fase 1**: margen × probabilidad de salto, con un creador que conoce el valor.
- **Fase 2**: número de informados × margen fijo o adaptativo, con un creador que estima el
  valor.
- **Fase 3**: cuota de PFOF × mejora de precio, con 10 informados y margen adaptativo.

Con `--csv` guarda además cada simulación individual (`resultados_fase1.csv`,
`resultados_fase2.csv`, `resultados_fase3.csv`). Tarda un par de minutos con los valores por
defecto.

### Tests

```bash
uv run pytest
```

## Estructura del proyecto

```
pfof-sim/
├── src/pfof_sim/
│   ├── mensajes.py   # Mensajes OUCH/ITCH/FIX (dataclasses inmutables)
│   ├── bolsa.py      # Bolsa: recibe órdenes, ejecuta y reparte mensajes
│   ├── agentes.py    # Particular, Informado y CreadorMercado (agentes Mesa)
│   ├── pfof.py       # Broker e Internalizador (fase 3)
│   ├── modelo.py     # ModeloPFOF: orden de cada step y recogida de métricas
│   └── __init__.py   # Comando `pfof-sim` (simulación en terminal)
├── app.py            # Visualización interactiva con Solara
├── experimentos.py   # Barrido de parámetros por lotes
├── scripts/
│   └── capturas.py   # Regenera las capturas de la interfaz (docs/img)
├── tests/            # Tests de la bolsa, los agentes, el modelo y las fases 2 y 3
└── docs/
    ├── memoria.md    # Memoria del proyecto
    └── img/          # Capturas de la interfaz usadas en la memoria
```

## Parámetros del modelo

| Parámetro        | Por defecto | Significado                                                |
|------------------|-------------|------------------------------------------------------------|
| `n_particulares` | 50          | Número de inversores particulares                          |
| `p_operar`       | 0.10        | Probabilidad de que un particular opere en cada step       |
| `margen`         | 0.05 €      | Distancia de los precios del creador al valor real         |
| `p_salto`        | 0.02        | Probabilidad de que el valor real salte en un step         |
| `tam_salto`      | 0.50 €      | Tamaño del salto (hacia arriba o hacia abajo, al 50 %)     |
| `valor_inicial`  | 100 €       | Valor real de la acción al empezar                         |
| `rng`            | `None`      | Semilla. Con la misma semilla el resultado es idéntico     |

Parámetros de la fase 2. Con sus valores por defecto, el modelo es exactamente el MVP:

| Parámetro              | Por defecto | Significado                                                       |
|------------------------|-------------|-------------------------------------------------------------------|
| `n_informados`         | 0           | Inversores que conocen el valor real                              |
| `p_reaccion`           | 0.30        | Probabilidad de que un informado esté atento en cada step         |
| `creador_conoce_valor` | `True`      | Si es `False`, el creador estima el valor con el flujo de órdenes |
| `impacto`              | 0.01 €      | Cuánto mueve la estimación cada acción de desequilibrio           |
| `margen_adaptativo`    | `False`     | Si es `True`, el margen se ensancha con el flujo unilateral        |
| `sensibilidad`         | 1.0         | Cuánto reacciona el margen adaptativo                             |

Parámetros de la fase 3. Con `cuota_pfof = 0` no hay PFOF:

| Parámetro       | Por defecto | Significado                                                           |
|-----------------|-------------|-----------------------------------------------------------------------|
| `cuota_pfof`    | 0.0         | Proporción de particulares que son clientes del bróker con PFOF       |
| `mejora_precio` | 0.01 €      | Cuánto mejora el internalizador el precio de la bolsa                 |
| `pago_flujo`    | 0.01 €      | Lo que paga el internalizador al bróker por cada acción               |

Uso desde Python:

```python
from pfof_sim.modelo import ModeloPFOF

m = ModeloPFOF(n_informados=10, creador_conoce_valor=False, margen_adaptativo=True,
               cuota_pfof=0.5, mejora_precio=0.10, rng=1)
for _ in range(500):
    m.step()
print(m.coste_medio("clientes_pfof"), m.coste_medio("clientes_bolsa"))
print(m.creador.beneficio, m.internalizador.beneficio, m.broker.ingresos_pfof)
df = m.datacollector.get_model_vars_dataframe()   # series temporales de todas las métricas
```
