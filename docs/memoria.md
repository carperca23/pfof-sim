# Memoria del proyecto: simulación del pago por flujo de órdenes (PFOF)

## Índice

1. [Introducción y objetivo](#1-introducción-y-objetivo)
2. [Contexto: margen, selección adversa y PFOF](#2-contexto-margen-selección-adversa-y-pfof)
3. [Arquitectura del simulador](#3-arquitectura-del-simulador)
4. [Agentes y centros de ejecución](#4-agentes-y-centros-de-ejecución)
5. [Fases de cada step](#5-fases-de-cada-step)
6. [Comunicación: protocolos OUCH, ITCH y FIX](#6-comunicación-protocolos-ouch-itch-y-fix)
7. [Métricas](#7-métricas)
8. [Visualización y experimentos](#8-visualización-y-experimentos)
9. [Resultados de la fase 1 (MVP)](#9-resultados-de-la-fase-1-mvp)
10. [Resultados de la fase 2 (información y selección adversa)](#10-resultados-de-la-fase-2-información-y-selección-adversa)
11. [Resultados de la fase 3 (PFOF)](#11-resultados-de-la-fase-3-pfof)
12. [Validación (tests)](#12-validación-tests)
13. [Conclusiones, limitaciones y trabajo futuro](#13-conclusiones-limitaciones-y-trabajo-futuro)

---

## 1. Introducción y objetivo

Este proyecto construye una **simulación basada en agentes** (ABM, *agent-based model*) de un
mercado de acciones simplificado. El objetivo es estudiar **cuánto le cuesta a un inversor
particular ejecutar sus órdenes** y cómo cambia ese coste cuando sus órdenes no van directas a
la bolsa, sino que su bróker las vende a un tercero: el **pago por flujo de órdenes** (PFOF).

El proyecto se ha hecho por fases, cada una construida sobre la anterior:

| Fase | Contenido                                                                                  |
|------|--------------------------------------------------------------------------------------------|
| 1    | **MVP**: particulares y un creador de mercado que conoce el valor real                    |
| 2    | **Información**: inversores informados, un creador que *estima* el valor a partir del feed público y un margen adaptativo |
| 3    | **PFOF**: un bróker minorista que vende el flujo de sus clientes a un internalizador, que los ejecuta fuera de la bolsa |

Todo el modelo se configura con parámetros. Con los valores por defecto se obtiene exactamente
el MVP, y cada fase se activa así:

- **Fase 2**: `n_informados > 0` y `creador_conoce_valor=False`, y opcionalmente
  `margen_adaptativo=True`.
- **Fase 3**: `cuota_pfof > 0`, la proporción de particulares que son clientes del bróker.

Lo que incluye el simulador:

- Agentes con información asimétrica:
  - los particulares no conocen el valor real de la acción;
  - los informados sí lo conocen;
  - el creador de mercado lo deduce de lo que ve.
- Dos centros de ejecución: la **bolsa**, con feed público, y un **internalizador** que opera
  fuera de bolsa con el flujo que le vende el bróker.
- Comunicación únicamente por mensajes, inspirados en los protocolos reales:
  - OUCH e ITCH de Nasdaq, en la bolsa;
  - FIX, fuera de bolsa.
- Métricas del coste de ejecución por canal, del reparto de ganancias, de la calidad de la
  estimación del precio y del tráfico de mensajes.
- Una visualización interactiva en el navegador y un script de experimentos por lotes.

Herramientas: **Python 3.12**, **Mesa 3.5** (framework de ABM), **Solara** (interfaz web),
**Matplotlib** (gráficas), **pandas** (análisis) y **pytest** (tests). Las dependencias se
gestionan con **uv**.

## 2. Contexto: margen, selección adversa y PFOF

En un mercado con **creador de mercado** (*market maker*), este publica dos precios:

- **Precio de compra** (*bid*): el precio al que está dispuesto a comprar.
- **Precio de venta** (*ask*): el precio al que está dispuesto a vender.

La diferencia entre ambos es el **margen** (*spread*). Quien quiere comprar ya paga el precio
de venta, y quien quiere vender ya cobra el precio de compra. Ese margen es el coste implícito
de operar y la fuente de ingresos del creador de mercado.

**Selección adversa.** El creador de mercado no sabe quién está al otro lado. Si una parte de
las órdenes viene de inversores **informados**, que saben que el precio está mal, esas
operaciones le hacen perder dinero: los informados solo compran cuando el precio está barato
y solo venden cuando está caro. Para no arruinarse, el creador ensancha el margen, y ese margen
más ancho lo pagan **también los particulares**, que no tienen ninguna información. Es el
resultado clásico del modelo de Glosten y Milgrom (1985): el margen depende de **qué proporción
del flujo es informada**.

**PFOF.** En el pago por flujo de órdenes, el bróker del particular no envía sus órdenes a la
bolsa. Las envía a un creador de mercado mayorista (**internalizador**) que le **paga** por
recibirlas y que las ejecuta fuera de bolsa, normalmente con una pequeña **mejora de precio**
sobre la cotización de la bolsa. El internalizador paga porque las órdenes de los particulares
no son informadas, así que operar contra ellas es rentable.

El debate sobre el PFOF tiene dos posturas:

- **A favor**: el particular recibe mejor precio que en la bolsa (y, en la práctica,
  comisiones cero).
- **En contra**: al llevarse el flujo no informado, en la bolsa queda una proporción mayor de
  flujo informado, el margen de la bolsa se ensancha y la mejora de precio se mide contra una
  referencia que el propio PFOF ha empeorado.

El simulador permite medir las dos cosas a la vez.

## 3. Arquitectura del simulador

```mermaid
flowchart LR
    subgraph pfof_sim["Paquete pfof_sim"]
        MEN["mensajes.py<br/>Mensajes OUCH / ITCH / FIX"]
        BOL["bolsa.py<br/>Bolsa"]
        AGE["agentes.py<br/>Particular, Informado,<br/>CreadorMercado"]
        PF["pfof.py<br/>Broker, Internalizador"]
        MOD["modelo.py<br/>ModeloPFOF"]
    end
    APP["app.py<br/>Visualización Solara"]
    EXP["experimentos.py<br/>Barridos por lotes"]
    CLI["pfof-sim<br/>(terminal)"]
    TST["tests/"]

    MEN --> BOL
    MEN --> AGE
    MEN --> PF
    BOL --> MOD
    AGE --> MOD
    PF --> MOD
    MOD --> APP
    MOD --> EXP
    MOD --> CLI
    MOD --> TST
```

| Módulo            | Responsabilidad                                                            |
|-------------------|----------------------------------------------------------------------------|
| `mensajes.py`     | Tipos de mensaje (dataclasses inmutables) y el enum `Lado` (compra o venta) |
| `bolsa.py`        | Recibe mensajes, valida, ejecuta y reparte las respuestas (OUCH/ITCH)      |
| `agentes.py`      | Particulares, informados y creador de mercado de la bolsa                  |
| `pfof.py`         | Bróker minorista con PFOF e internalizador (fase 3)                        |
| `modelo.py`       | Crea el mundo, fija el orden de cada step y recoge métricas                |
| `app.py`          | Interfaz web en tiempo real                                                |
| `experimentos.py` | Ejecuta muchas simulaciones y resume los resultados                        |

### Decisiones de diseño

- **La bolsa no es un agente.** No toma decisiones: solo aplica reglas. Por eso es una clase
  normal, no un `mesa.Agent`. El bróker y el internalizador sí son agentes, porque son actores
  económicos con su propia cuenta de resultados. Ninguno de ellos se activa al azar: el modelo
  los llama en su fase.
- **Los agentes solo se comunican por mensajes.** Ningún agente toca la cartera de otro. Todo
  pasa por `recibir(...)`, los buzones y el feed público, lo que hace explícito qué sabe cada
  agente y cuándo lo sabe.
- **El destino de las órdenes es intercambiable.** Un inversor envía sus órdenes a
  `self.destino`, que puede ser la bolsa o el bróker. Los dos ofrecen la misma interfaz
  (`recibir()` y `recoger_buzon()`), así que el particular no cambia nada por ser cliente de un
  bróker con PFOF: no sabe ni le importa dónde se ejecuta su orden.
- **Lo que pasa fuera de bolsa no se ve en la bolsa.** Las operaciones del internalizador no
  aparecen en el feed ITCH. El creador de mercado de la bolsa no sabe cuánto flujo no informado
  se ha perdido; solo lo nota en sus resultados y en su desequilibrio.
- **Los mensajes son inmutables** (`@dataclass(frozen=True)`). Una vez enviados no se pueden
  modificar, como en un sistema real.
- **El valor real está oculto.** Solo lo usan para decidir los informados y, en el modo MVP, el
  creador de mercado. A los demás solo se les asocia para *medir* su coste o su beneficio.
- **Reproducibilidad.** Toda la aleatoriedad usa `model.random`, el generador de Mesa con
  semilla, así que con la misma semilla se obtiene exactamente la misma simulación. Los
  parámetros por defecto reproducen el MVP número por número.
- **Auditoría separada.** La bolsa guarda quién ha operado (`registro_operaciones`) y el modelo
  guarda lo mismo para las operaciones fuera de bolsa (`operaciones_fuera`). También hay un log
  común con los últimos 500 mensajes de todos los centros (`log_mensajes`). Los agentes no lo
  ven: solo sirve para medir y visualizar.

## 4. Agentes y centros de ejecución

```mermaid
classDiagram
    class ModeloPFOF {
        valor_real: float
        bolsa: Bolsa
        creador: CreadorMercado
        broker: Broker
        internalizador: Internalizador
        particulares: AgentSet
        informados: AgentSet
        clientes_pfof: AgentSet
        clientes_bolsa: AgentSet
        step()
        registrar(protocolo, msg, de, para)
        coste_medio(grupo) float
    }
    class Bolsa {
        id = 0
        cotizacion: AddOrder
        recibir(msg)
        leer_publicos() list
        recoger_buzon(id) list
        nuevo_paso(paso)
    }
    class Inversor {
        <<base>>
        destino: Bolsa o Broker
        acciones: int
        efectivo: float
        coste_total: float
        step()
        decidir()
        enviar_orden(lado, cantidad)
        leer_buzon()
    }
    class Particular {
        p_operar: float
        decidir() al azar
    }
    class Informado {
        p_reaccion: float
        decidir() según valor real
    }
    class CreadorMercado {
        margen_base: float
        margen: float
        estimacion: float
        conoce_valor: bool
        adaptativo: bool
        cotizar()
        leer_buzon()
        leer_mercado()
        beneficio() float
    }
    class Broker {
        pendientes: list
        ingresos_pfof: float
        recibir(msg)
        recoger_buzon(id) list
        enrutar()
    }
    class Internalizador {
        mejora_precio: float
        pago_flujo: float
        pagos_totales: float
        recibir(msg)
        ejecutar()
        beneficio() float
    }
    Inversor <|-- Particular
    Inversor <|-- Informado
    ModeloPFOF *-- Bolsa
    ModeloPFOF *-- CreadorMercado
    ModeloPFOF *-- Broker
    ModeloPFOF *-- Internalizador
    ModeloPFOF *-- Particular
    ModeloPFOF *-- Informado
    Inversor ..> Bolsa : EnterOrder (OUCH)
    Particular ..> Broker : EnterOrder (FIX)
    Broker ..> Internalizador : EnterOrder (FIX)
    Internalizador ..> Broker : Executed, PagoFlujo (FIX)
    CreadorMercado ..> Bolsa : AddOrder
```

### 4.1 Inversor (base común)

En cada step, un inversor:

1. Llama a `decidir()`, que devuelve `(lado, cantidad)` o `None` si no quiere operar.
2. Si hay decisión, envía un `EnterOrder` a su **destino** (la bolsa o el bróker). En ese
   momento guarda el valor real vigente, solo para poder medir después su coste.
3. Lee su buzón. Si recibe `Executed`, actualiza su cartera (acciones y efectivo) y su coste;
   si recibe `Rejected`, lo cuenta como rechazada.

### 4.2 Particular (inversor minorista, sin información)

`decidir()`: con probabilidad `p_operar` decide operar. Si opera, elige al azar entre **comprar
o vender** (50 % cada uno) y una **cantidad** entera entre 1 y `cantidad_max` (10). No mira
ningún precio: es el flujo "ruidoso" o no informado.

Una proporción `cuota_pfof` de los particulares son **clientes del bróker con PFOF**
(`clientes_pfof`) y el resto envían directamente a la bolsa (`clientes_bolsa`). Se comportan
igual; solo cambia su destino.

### 4.3 Informado (fase 2)

Conoce el valor real `V`. En cada step:

1. Con probabilidad `p_reaccion` está atento. Esto modela la latencia: no todos los
   informados reaccionan en el mismo instante.
2. Lee los precios vigentes en el **feed público ITCH** (el último `AddOrder`).
3. Si `V` está por encima del precio de venta, la acción está barata y **compra** `cantidad`
   (10) acciones. Si está por debajo del precio de compra, está cara y **vende**. Si está
   dentro del margen, no hace nada.

Los informados siempre operan en la bolsa: un bróker con PFOF los filtraría, porque al
internalizador no le interesa su flujo.

### 4.4 Creador de mercado (de la bolsa)

Es el proveedor de liquidez de la bolsa. Cada step hace tres cosas:

- **`cotizar()`**: publica un `AddOrder` con `precio_compra = centro − margen` y
  `precio_venta = centro + margen`, ofreciendo 10 000 acciones en cada lado. El `centro` es el
  valor real si `conoce_valor=True` (MVP), o su **estimación** si es `False` (fases 2 y 3).
- **`leer_buzon()`**: con cada `Executed` (OUCH) actualiza su inventario y su efectivo.
- **`leer_mercado()`**: lee las operaciones públicas del step (`OrderExecuted`, ITCH) y calcula
  el **desequilibrio** `D` (acciones compradas − vendidas) y el **volumen** (compradas +
  vendidas). Con ellos actualiza:
  - **La estimación**, si no conoce el valor: `estimación ← estimación + impacto · D`. Si hay
    más compras que ventas, sospecha que el valor ha subido. Es la idea del *impacto en
    precio* del modelo de Kyle (1985).
  - **El margen**, si es adaptativo:

    ```
    margen = margen_base + sensibilidad · impacto · media(D²) / media(volumen)
    ```

    Las medias son móviles exponenciales (suavizado 0,1). La justificación es la siguiente:
    en un step con desequilibrio `D`, su inventario cambia en −`D` y su estimación en
    `impacto · D`, así que espera perder `impacto · D²` en ese step, es decir,
    `impacto · D² / volumen` **por acción**. El margen añade esa pérdida esperada al beneficio
    que quiere ganar (`margen_base`).

    El término `D² / volumen` mide lo unilateral que es el flujo:
    - Con 20 compras y 20 ventas (ruido) vale 0.
    - Con 40 compras y ninguna venta (típico de informados) vale 40.

    El margen depende así de la **proporción** de flujo informado, como en Glosten y Milgrom.

Su **`beneficio`** es efectivo + inventario × valor real, es decir, su resultado valorado al
precio justo. `margen_base` representa su **avaricia** (lo que quiere ganar por acción); el
resto del margen es la protección frente a la selección adversa.

| Modo                                          | Centro de la cotización | Margen                       |
|-----------------------------------------------|-------------------------|------------------------------|
| MVP (`conoce_valor=True`, `adaptativo=False`) | Valor real              | Fijo = `margen_base`         |
| Estimación, margen fijo                       | Estimación              | Fijo = `margen_base`         |
| Estimación, margen adaptativo                 | Estimación              | `margen_base` + protección   |

### 4.5 Bolsa

Es una bolsa simplificada **sin libro de órdenes**: guarda la última cotización del creador y
ejecuta cada orden al momento contra ella.

```mermaid
flowchart TD
    A([EnterOrder recibido]) --> B{"¿cantidad mayor que 0?"}
    B -- No --> R1[Rejected:<br/>cantidad no válida]
    B -- Sí --> C{¿hay cotización<br/>publicada?}
    C -- No --> R2[Rejected:<br/>no hay precios publicados]
    C -- Sí --> D{¿queda cantidad<br/>en ese lado?}
    D -- No --> R3[Rejected:<br/>no hay cantidad suficiente]
    D -- Sí --> E{Lado de la orden}
    E -- Compra --> F[precio = precio_venta<br/>del creador]
    E -- Venta --> G[precio = precio_compra<br/>del creador]
    F --> H[Restar cantidad disponible<br/>y anotar en el registro]
    G --> H
    H --> I["Executed → emisor (OUCH)"]
    H --> J["Executed lado contrario → creador (OUCH)"]
    H --> K["OrderExecuted → todos (ITCH)"]
```

También valida los `AddOrder`: el precio de compra debe ser menor que el de venta y la
cantidad debe ser positiva. Si no, lanza un error, porque es un fallo de programación, no
una situación de mercado.

### 4.6 Bróker minorista con PFOF (fase 3)

Para sus clientes, el bróker **hace el papel de la bolsa**: recibe sus órdenes con `recibir()`
y les deja las respuestas en su buzón. No decide nada sobre las órdenes:

- **Fase 3 del step**: acumula las órdenes de sus clientes (`pendientes`) y apunta de quién es
  cada una.
- **Fase 4 (`enrutar()`)**: envía todas las órdenes acumuladas al internalizador, **en su
  propio nombre** (el internalizador no sabe qué cliente hay detrás).
- **Fase 5**: reenvía a cada cliente su `Executed` o `Rejected`, firmado por el bróker, y cobra
  el `PagoFlujo` del internalizador (`ingresos_pfof`).

### 4.7 Internalizador (fase 3)

Es un creador de mercado mayorista que compra el flujo del bróker. **No conoce el valor real**:
usa la cotización de la bolsa como referencia. En la fase 5 (`ejecutar()`):

1. Lee en el feed ITCH la cotización vigente de la bolsa. Si no hay, rechaza las órdenes.
2. Ejecuta cada orden **mejorando** ese precio en `mejora_precio`:
   - si el cliente compra, el precio es `precio_venta de la bolsa − mejora`;
   - si vende, `precio_compra de la bolsa + mejora`.
3. Paga al bróker `pago_flujo` € por cada acción ejecutada, con un único `PagoFlujo` por step.

Su beneficio por acción es aproximadamente `margen de la bolsa − mejora − pago`, más el
resultado de su inventario. No sufre selección adversa porque su flujo es solo de particulares.

```mermaid
flowchart TD
    A([Fase 5: órdenes del bróker]) --> B{"¿Hay AddOrder de la<br/>bolsa en el feed ITCH?"}
    B -- No --> R["Rejected → bróker → cliente"]
    B -- Sí --> C{Lado del cliente}
    C -- Compra --> D["precio = venta bolsa − mejora"]
    C -- Venta --> E["precio = compra bolsa + mejora"]
    D --> F["Executed → bróker → cliente (FIX)"]
    E --> F
    F --> G["Al final: PagoFlujo = pago · acciones → bróker"]
    F -. "no se publica" .-> H[["Feed ITCH de la bolsa (sin cambios)"]]
```

## 5. Fases de cada step

Un *step* de Mesa representa un instante del mercado. El método `ModeloPFOF.step()` ejecuta
siempre las mismas siete fases, en este orden:

```mermaid
flowchart TD
    S([Inicio del step t]) --> F1

    F1{"1. ¿Salta el valor real?<br/>(prob. p_salto)"}
    F1 -- Sí --> F1a["V ← V ± tam_salto<br/>(50 % arriba, 50 % abajo)"]
    F1 -- No --> F1b[V se mantiene]
    F1a --> F0
    F1b --> F0

    F0["Bolsa.nuevo_paso(t)<br/>vacía el feed ITCH y los contadores"]
    F0 --> F2["2. El creador de mercado cotiza<br/>AddOrder: centro ± margen"]
    F2 --> F3

    subgraph F3["3. Inversores (particulares + informados, orden aleatorio)"]
        direction TB
        P0{¿Tipo?}
        P0 -- Particular --> P1{"¿Opera?<br/>(prob. p_operar)"}
        P1 -- Sí --> P2[Lado y cantidad al azar]
        P0 -- Informado --> Q1{"¿Atento?<br/>(prob. p_reaccion)"}
        Q1 -- Sí --> Q2{"Lee AddOrder (ITCH)<br/>¿V fuera del margen?"}
        Q2 -- "Sí" --> Q3[Compra o vende]
        P2 --> X{¿Destino?}
        Q3 --> X
        X -- "Bolsa (OUCH)" --> XB["La bolsa ejecuta al momento<br/>Executed / Rejected"]
        X -- "Bróker (FIX)" --> XP["El bróker acumula la orden"]
        XB --> Y[Lee su buzón]
        XP --> Y
        P1 -- No --> Y
        Q1 -- No --> Y
        Q2 -- "No" --> Y
    end

    F3 --> F4["4. El bróker enruta las órdenes<br/>acumuladas al internalizador"]
    F4 --> F5["5. El internalizador ejecuta con mejora de precio,<br/>paga al bróker; los clientes leen su buzón"]
    F5 --> F6["6. El creador lee su buzón (OUCH)<br/>y el feed de operaciones (ITCH):<br/>inventario, estimación y margen"]
    F6 --> F7["7. DataCollector recoge las métricas"]
    F7 --> E([Fin del step t])
```

| Fase | Quién                     | Qué ocurre                                                              |
|------|---------------------------|-------------------------------------------------------------------------|
| 1    | Modelo                    | El valor real `V` puede dar un salto de ± `tam_salto` (prob. `p_salto`) |
| —    | Bolsa                     | `nuevo_paso`: empieza un feed ITCH nuevo y se reinician los contadores  |
| 2    | Creador de mercado        | Publica sus precios con un `AddOrder` (la bolsa lo difunde por ITCH)    |
| 3    | Particulares e informados | En orden aleatorio deciden y envían su orden: a la bolsa, que la ejecuta al momento, o al bróker, que la acumula |
| 4    | Bróker                    | `enrutar()`: reenvía al internalizador las órdenes de sus clientes      |
| 5    | Internalizador y clientes | `ejecutar()` fuera de bolsa, `PagoFlujo` al bróker; los clientes del bróker leen sus confirmaciones |
| 6    | Creador de mercado        | `leer_buzon()` (inventario) y `leer_mercado()` (estimación y margen)    |
| 7    | Modelo                    | Se guardan las métricas del step en el `DataCollector`                  |

Si no hay PFOF (`cuota_pfof = 0`), las fases 4 y 5 no hacen nada.

**Orden de los acontecimientos.**

- El salto del valor real ocurre *antes* de que el creador cotice. En modo MVP, el creador
  siempre cotiza alrededor del valor actualizado. Cuando estima el valor, cotiza con la
  estimación del step anterior, así que justo después de un salto sus precios están
  desfasados y los informados lo aprovechan en ese mismo step.
- El internalizador ejecuta en la fase 5 contra la cotización que la bolsa publicó en la fase
  2. Es la misma con la que han operado los clientes de la bolsa en ese step, así que la
  comparación de costes entre canales es justa.
- El creador actualiza su estimación y su margen en la fase 6 solo con lo que ha pasado
  **en la bolsa**.

**Orden aleatorio.** Particulares e informados se activan mezclados con
`inversores.shuffle_do("step")`, así que ningún tipo de agente tiene una ventaja sistemática
por ir primero.

## 6. Comunicación: protocolos OUCH, ITCH y FIX

La comunicación se inspira en protocolos reales:

- **OUCH** (Nasdaq): protocolo **privado** entre un participante y la bolsa. Sirve para enviar
  órdenes y recibir sus confirmaciones.
- **ITCH** (Nasdaq): feed **público** de datos de mercado. La bolsa lo difunde a todos y
  describe lo que pasa **sin revelar quién opera**.
- **FIX** (*Financial Information eXchange*): el estándar con el que los brókers envían
  órdenes a otros intermediarios. Aquí agrupa toda la comunicación **privada fuera de bolsa**:
  cliente ↔ bróker ↔ internalizador. Reutiliza los tipos `EnterOrder`, `Executed` y
  `Rejected`, y añade `PagoFlujo`.

La implementación es una versión mínima: sin formato binario, sin latencia y con mensajes
como objetos de Python.

### 6.1 Tipos de mensaje

```mermaid
classDiagram
    class Mensaje {
        <<frozen>>
        paso: int
        emisor: int
    }
    class EnterOrder {
        <<OUCH o FIX>>
        id_orden: int
        lado: Lado
        cantidad: int
    }
    class Executed {
        <<OUCH o FIX>>
        id_orden: int
        precio: float
        lado: Lado
        cantidad: int
    }
    class Rejected {
        <<OUCH o FIX>>
        id_orden: int
        motivo: str
    }
    class AddOrder {
        <<ITCH>>
        precio_compra: float
        precio_venta: float
        cantidad: int
    }
    class OrderExecuted {
        <<ITCH>>
        precio: float
        cantidad: int
        lado: Lado
    }
    class PagoFlujo {
        <<FIX>>
        acciones: int
        importe: float
    }
    Mensaje <|-- EnterOrder
    Mensaje <|-- Executed
    Mensaje <|-- Rejected
    Mensaje <|-- AddOrder
    Mensaje <|-- OrderExecuted
    Mensaje <|-- PagoFlujo
```

| Mensaje         | Protocolo | De → para                          | Contenido                                  | Quién lo usa para decidir |
|-----------------|-----------|------------------------------------|--------------------------------------------|---------------------------|
| `EnterOrder`    | OUCH      | Inversor → bolsa                   | Quiero comprar/vender *n* acciones         | La bolsa                  |
| `Executed`      | OUCH      | Bolsa → inversor                   | Tu orden se ejecutó a este precio          | Inversor (cartera)        |
| `Executed`      | OUCH      | Bolsa → creador                    | Has operado (lado contrario) a este precio | Creador (inventario)      |
| `Rejected`      | OUCH      | Bolsa → inversor                   | Tu orden no se ejecutó, y el motivo        | Inversor                  |
| `AddOrder`      | OUCH→ITCH | Creador → bolsa → todos            | Precios de compra/venta y cantidad         | Informados e internalizador |
| `OrderExecuted` | ITCH      | Bolsa → todos                      | Alguien compró/vendió *n* a este precio    | Creador (estimación y margen) |
| `EnterOrder`    | FIX       | Cliente → bróker → internalizador  | Orden del cliente (luego, a nombre del bróker) | Bróker e internalizador |
| `Executed` / `Rejected` | FIX | Internalizador → bróker → cliente | Resultado de la orden                    | Cliente (cartera)         |
| `PagoFlujo`     | FIX       | Internalizador → bróker            | Pago por las acciones del step             | Bróker (ingresos)         |

Todos los mensajes llevan `paso` (step en que se envían) y `emisor` (id de quien los envía).
Los ids son, en orden:

1. Bolsa: `0`.
2. Creador de mercado: `1`.
3. Particulares.
4. Informados.
5. Bróker.
6. Internalizador.

El `AddOrder` lo envía el creador a la bolsa por el canal privado, y la bolsa lo **republica**
en el feed ITCH para que todos vean los precios vigentes. Por eso en el log aparece dos veces.

### 6.2 Canales: buzones privados y feed público

```mermaid
flowchart LR
    PB[Particular<br/>cliente de bolsa] -- "EnterOrder (OUCH)" --> R
    IN[Informado] -- "EnterOrder (OUCH)" --> R
    CM[Creador de mercado] -- "AddOrder (OUCH)" --> R
    subgraph B[Bolsa]
        R["recibir(msg)"]
        BZ[("buzones[id]<br/>OUCH privados")]
        PUB[("publicos<br/>feed ITCH")]
        R --> BZ
        R --> PUB
    end
    BZ -- "recoger_buzon(id)" --> PB
    BZ -- "recoger_buzon(id)" --> IN
    BZ -- "recoger_buzon(id)" --> CM
    PUB -. "AddOrder" .-> IN
    PUB -. "OrderExecuted" .-> CM

    PP[Particular<br/>cliente PFOF] -- "EnterOrder (FIX)" --> BR
    subgraph FB[Fuera de bolsa]
        BR["Bróker<br/>recibir / buzones"]
        INT[Internalizador]
        BR -- "EnterOrder (FIX)" --> INT
        INT -- "Executed, PagoFlujo (FIX)" --> BR
    end
    BR -- "recoger_buzon(id)" --> PP
    PUB -. "AddOrder<br/>(precio de referencia)" .-> INT
```

- **Entrada única por centro**: todo entra por `recibir(msg)` de la bolsa, del bróker o del
  internalizador. Cada uno decide qué hacer según el tipo, y si no lo reconoce lanza
  `TypeError`.
- **Buzones privados**: la bolsa y el bróker tienen un buzón por destinatario. El modelo es de
  tipo *pull*: el agente recoge sus mensajes con `recoger_buzon(id)`, y al recogerlos se
  borran, así que cada mensaje se lee una sola vez.
- **Feed público** (`publicos`, solo de la bolsa): cualquiera puede leerlo con
  `leer_publicos()`. No se borra al leerlo, pero se vacía al empezar cada step. Lo usan:
  - los **informados**, para saber si los precios están mal (`AddOrder`);
  - el **internalizador**, para fijar su precio de referencia (`AddOrder`);
  - el **creador**, para deducir si el valor ha cambiado (`OrderExecuted`).
- **Lo que no se publica**: el internalizador no escribe en el feed ITCH. Para la bolsa, las
  operaciones fuera de bolsa no existen.

### 6.3 El bucle de descubrimiento de precios (fase 2)

La comunicación forma un bucle por el que la información del valor real, que solo tienen los
informados, acaba llegando a los precios sin que nadie la revele directamente:

```mermaid
flowchart LR
    V(("Valor real V<br/>(oculto)")) -. "solo lo ven" .-> INF[Informados]
    CM[Creador de mercado] -- "AddOrder<br/>estimación ± margen" --> ITCH1[["ITCH: precios"]]
    ITCH1 --> INF
    INF -- "EnterOrder<br/>(si V está fuera del margen)" --> BOL[Bolsa]
    PART[Particulares de la bolsa] -- "EnterOrder<br/>(al azar: ruido)" --> BOL
    BOL --> ITCH2[["ITCH: OrderExecuted<br/>(anónimo)"]]
    ITCH2 -- "desequilibrio D y volumen" --> CM
    CM -- "estimación y margen" --> CM
```

El creador no sabe qué operaciones son de informados y cuáles de particulares: solo ve el
desequilibrio total y el volumen. El ruido de los particulares mueve su estimación en
direcciones al azar, pero diluye el desequilibrio. Los informados devuelven la estimación al
valor real cada vez que se aleja más que el margen. En la fase 3, el PFOF **saca a los
particulares de este bucle**.

### 6.4 Secuencia de mensajes en un step

```mermaid
sequenceDiagram
    autonumber
    participant M as Modelo
    participant CM as Creador (id 1)
    participant B as Bolsa (id 0)
    participant I as Inversor de bolsa
    participant C as Cliente PFOF
    participant BR as Bróker
    participant IN as Internalizador
    participant F as Feed ITCH

    M->>B: nuevo_paso(t)
    M->>CM: cotizar()
    CM->>B: AddOrder(centro − margen, centro + margen)
    B-->>F: AddOrder

    Note over M,F: Fase 3: inversores en orden aleatorio
    I->>B: EnterOrder (OUCH)
    B->>I: Executed (OUCH)
    B->>CM: Executed lado contrario (OUCH)
    B-->>F: OrderExecuted (anónimo)
    C->>BR: EnterOrder (FIX), se acumula

    Note over M,F: Fase 4: enrutamiento
    M->>BR: enrutar()
    BR->>IN: EnterOrder a nombre del bróker (FIX)

    Note over M,F: Fase 5: ejecución fuera de bolsa
    M->>IN: ejecutar()
    IN->>F: leer_publicos() → AddOrder de la bolsa
    IN->>BR: Executed (precio con mejora)
    BR->>C: Executed (firmado por el bróker)
    IN->>BR: PagoFlujo(acciones, importe)
    M->>C: leer_buzon()

    Note over M,F: Fase 6: el creador solo ve la bolsa
    M->>CM: leer_buzon() y leer_mercado()
    CM->>F: leer_publicos() → OrderExecuted
    M->>M: datacollector.collect()
```

### 6.5 Traza real

Esta es la salida real del log en el primer step, con 3 particulares que operan siempre
(`p_operar=1`, semilla 1). Uno de ellos, el particular 2, es cliente del bróker
(`cuota_pfof=0.34`):

```
paso  protocolo  mensaje        de -> para
1     OUCH       AddOrder       Creador de mercado -> Bolsa
1     ITCH       AddOrder       Bolsa -> Todos
1     OUCH       EnterOrder     Particular 4 -> Bolsa
1     OUCH       Executed       Bolsa -> Particular 4
1     OUCH       Executed       Bolsa -> Creador de mercado
1     ITCH       OrderExecuted  Bolsa -> Todos
1     OUCH       EnterOrder     Particular 3 -> Bolsa
1     OUCH       Executed       Bolsa -> Particular 3
1     OUCH       Executed       Bolsa -> Creador de mercado
1     ITCH       OrderExecuted  Bolsa -> Todos
1     FIX        EnterOrder     Particular 2 -> Bróker          (fase 3)
1     FIX        EnterOrder     Bróker -> Internalizador        (fase 4)
1     FIX        Executed       Internalizador -> Bróker        (fase 5)
1     FIX        Executed       Bróker -> Particular 2
1     FIX        PagoFlujo      Internalizador -> Bróker
```

Se ve el orden aleatorio de los particulares, que el `OrderExecuted` lo firma la bolsa
(`emisor = 0`) y no quien operó, y que la orden del particular 2 **no deja rastro en el feed
ITCH**.

### 6.6 Coste en mensajes

| Evento                                    | Mensajes                                                 |
|-------------------------------------------|----------------------------------------------------------|
| Cada step (cotización)                    | 2: `AddOrder` recibido y difundido                       |
| Orden ejecutada en bolsa                  | 4: `EnterOrder`, 2 × `Executed` y `OrderExecuted`        |
| Orden rechazada en bolsa                  | 2: `EnterOrder` y `Rejected`                             |
| Orden ejecutada fuera de bolsa            | 4 FIX: 2 × `EnterOrder` y 2 × `Executed` (ida y vuelta por el bróker) |
| Step con órdenes internalizadas           | +1 FIX: `PagoFlujo`                                      |

Por ejemplo, el MVP con 200 steps y 966 órdenes ejecutadas da 200 · 2 + 966 · 4 =
**4 264 mensajes**, que es exactamente lo que cuenta el simulador. Las lecturas del feed
(`leer_publicos`) no cuentan como mensajes: son consultas a un canal de difusión.

Una orden cuesta los mismos 4 mensajes en los dos canales, pero se reparten de forma distinta:
en bolsa uno de ellos es **público**, y fuera de bolsa los cuatro son privados. El PFOF no
añade carga de comunicación; lo que cambia es **cuánta información se hace pública**.

### 6.7 Ejemplo numérico

Con valor real `V = 100 €` y `margen = 0,05 €`, el creador publica una compra a 99,95 € y una
venta a 100,05 €.

| Situación                                     | Precio    | Coste o ganancia                                        |
|-----------------------------------------------|-----------|---------------------------------------------------------|
| Particular de bolsa compra 3                  | 100,05 €  | Paga (100,05 − 100) · 3 = 0,15 €, que gana el creador   |
| Cliente PFOF compra 3 (mejora 0,01, pago 0,01) | 100,04 € | Paga 0,12 €. El internalizador gana 0,12 − 0,03 de pago = 0,09 €, y el bróker 0,03 € |
| `V` salta a 100,50 € y un informado compra 10 | 100,05 €  | Gana 4,50 € y el creador los pierde; su estimación sube 0,10 € |

## 7. Métricas

| Métrica                         | Definición                                                                 |
|---------------------------------|----------------------------------------------------------------------------|
| **Coste de un inversor**        | Compra: (precio − V) · cantidad. Venta: (V − precio) · cantidad. V es el valor real cuando envió la orden. Negativo si gana |
| **Coste medio** por grupo       | Coste total / acciones operadas: todos los particulares, clientes PFOF o clientes de bolsa |
| **Ganancia de los informados**  | −(coste total de los informados)                                           |
| **Beneficio del creador**       | Efectivo + inventario · V                                                  |
| **Beneficio del internalizador** | Efectivo (ya descontados los pagos) + inventario · V                      |
| **Ingresos del bróker**         | Suma de los `PagoFlujo` cobrados                                           |
| **Estimación, error y margen**  | Estimación del creador, distancia al valor real y margen vigente de la bolsa |
| **Volumen**                     | Compras y ventas en bolsa y acciones internalizadas, por step              |
| **Mensajes**                    | Total acumulado y desglose OUCH/ITCH/FIX por step                          |

Todo el dinero sale y entra del mismo sitio. Si el valor real no se mueve (`p_salto = 0`), el
mercado es un **juego de suma cero** respecto al valor real:

```
beneficio creador + beneficio internalizador + ingresos bróker
        = coste de los particulares − ganancia de los informados
```

El pago por flujo es una transferencia interna entre internalizador y bróker: no crea ni
destruye dinero. Con saltos del valor real se añade la revalorización de los inventarios.
Tres tests comprueban esta identidad: sin informados, con informados y con PFOF.

## 8. Visualización y experimentos

### 8.1 Interfaz interactiva (`app.py`)

Es una página de Solara que se lanza con `uv run solara run app.py`. Reutiliza el
controlador de Mesa (`ModelController`: botones Reset, Play/Pause y Step), pero la página y el
panel de parámetros son propios. El panel por defecto de `SolaraViz` ponía la etiqueta y el
slider en la misma línea: con etiquetas largas el slider se quedaba en unos pocos píxeles, y
además no mostraba el valor elegido.

![Interfaz de la simulación: barra lateral con controles y parámetros, y pestaña Mercado tras 200 steps con los valores por defecto](img/interfaz.png)

*Figura 1. Interfaz completa con los valores por defecto (semilla 42) tras 200 steps.*

**Barra lateral:**

- **Simulación**: Reset, Play/Pause y Step; pausa entre steps y cuántos steps se avanzan en
  cada refresco (con 50, cada clic en Step avanza 50 steps).
- **Parámetros**, agrupados por fase: *Mercado*, *Información asimétrica (fase 2)* y *Pago por
  flujo de órdenes (fase 3)*.
  - Cada slider ocupa todo el ancho, con la etiqueta encima y el valor actual a la derecha en
    su unidad (€, €/acción o %).
  - Debajo de cada parámetro hay una línea que explica qué hace.
  - Los cambios no se aplican hasta pulsar **Reset**, que crea un modelo nuevo. Mientras haya
    cambios sin aplicar, aparece un aviso al final del panel.
  - Cada sesión del navegador tiene su propio modelo: dos pestañas abiertas no se interfieren.

**Área principal:**

- **Tarjeta de resumen** (en las dos pestañas): parámetros del modelo en marcha y valores
  actuales. Con PFOF añade el coste de cada canal, el beneficio del internalizador y los
  ingresos del bróker.
- **Pestaña Mercado**:
  - Precios: valor real, estimación del creador, banda de margen de la bolsa y operaciones
    (▲ compra y ▼ venta en bolsa, ◇ informados, ○ internalizadas).
  - Volumen: compras y ventas en bolsa, y acciones internalizadas.
  - Sobrecoste medio del particular: total, por canal y comparado con el margen de la bolsa.
  - Quién gana y quién pierde: particulares, informados, creador, internalizador y bróker.
  - Beneficio e inventario del creador de mercado.
- **Pestaña Mensajes y detalle**:
  - Últimas operaciones, indicando si fueron en bolsa o fuera.
  - Flujo de mensajes en vivo (OUCH, ITCH y FIX), con origen → destino y contenido.
  - Mensajes por step y por protocolo.
  - Posición neta de cada inversor.

Las gráficas de precios, volumen y mensajes muestran los últimos 150 steps; las de coste,
reparto y creador, toda la simulación.

**Capturas de esta memoria.** Las figuras de las secciones 9 a 11 son capturas reales de la
interfaz. Todas usan la semilla 42 y se regeneran con `scripts/capturas.py`, que abre la app en
Chrome, ajusta los parámetros y avanza la simulación. Cada captura es **una sola simulación**,
así que sirve para ver la dinámica; las cifras de referencia son las medias de las tablas,
calculadas con 5 semillas y 500 steps.

### 8.2 Experimentos por lotes (`experimentos.py`)

Hay un barrido por fase. Cada combinación se repite con varias semillas y se calcula la media
de las métricas finales. Con `--csv` se guarda cada simulación para analizarla aparte.

| Fase | Variables barridas                                                     | Fijo                         |
|------|------------------------------------------------------------------------|------------------------------|
| 1    | margen ∈ {0,01; 0,05; 0,10; 0,20} × p_salto ∈ {0; 0,02; 0,10}          | El creador conoce el valor   |
| 2    | informados ∈ {0, 1, 5, 10, 20} × margen {fijo, adaptativo}             | El creador estima el valor; margen base 0,05 |
| 3    | cuota PFOF ∈ {0; 0,25; 0,5; 0,75; 1} × mejora de precio ∈ {0,01; 0,10} | 10 informados, creador que estima, margen adaptativo, pago 0,01 €/acción |

## 9. Resultados de la fase 1 (MVP)

Salida de `uv run python experimentos.py --fase 1` (5 semillas × 500 steps, 50 particulares,
`p_operar = 0,1`, `tam_salto = 0,5 €`):

| margen | p_salto | coste medio (€/acción) | beneficio medio (€) | desv. beneficio (€) | parte del inventario (€) | \|inventario\| medio |
|-------:|--------:|-----------------------:|--------------------:|--------------------:|-------------------------:|---------------------:|
| 0,01   | 0,00    | 0,01 | 137,5   | 1,3   | 0,0    | 129,4 |
| 0,01   | 0,02    | 0,01 | 153,6   | 210,7 | 16,3   | 137,6 |
| 0,01   | 0,10    | 0,01 | −150,8  | 686,4 | −288,8 | 180,0 |
| 0,05   | 0,00    | 0,05 | 687,4   | 6,6   | 0,0    | 129,4 |
| 0,05   | 0,02    | 0,05 | 702,8   | 208,7 | 16,3   | 137,6 |
| 0,05   | 0,10    | 0,05 | 401,2   | 688,0 | −288,8 | 180,0 |
| 0,10   | 0,00    | 0,10 | 1 374,8 | 13,2  | 0,0    | 129,4 |
| 0,10   | 0,02    | 0,10 | 1 389,3 | 206,4 | 16,3   | 137,6 |
| 0,10   | 0,10    | 0,10 | 1 091,2 | 690,5 | −288,8 | 180,0 |
| 0,20   | 0,00    | 0,20 | 2 749,6 | 26,5  | 0,0    | 129,4 |
| 0,20   | 0,02    | 0,20 | 2 762,4 | 202,7 | 16,3   | 137,6 |
| 0,20   | 0,10    | 0,20 | 2 471,1 | 696,5 | −288,8 | 180,0 |

**Lectura de los resultados:**

1. **El coste del particular es exactamente el margen** y no depende de los saltos del valor
   real. El creador cotiza *después* de cada salto y la orden se ejecuta en el mismo step, así
   que el particular siempre paga `V ± margen` con el `V` vigente.
2. **El beneficio del creador crece linealmente con el margen**: unas 13 750 acciones
   operadas × margen. Sin saltos su resultado es casi determinista. La pequeña desviación se
   debe a que cada semilla da un volumen distinto.
3. **Los saltos del valor real introducen riesgo de inventario.** La desviación del beneficio
   pasa de ≈ 0 a ≈ 200 € con `p_salto = 0,02` y a ≈ 690 € con `p_salto = 0,10`. Ese riesgo no
   depende del margen. Con márgenes pequeños, el creador puede perder dinero en una
   simulación concreta (margen 0,01 y p_salto 0,10).
4. **La parte del inventario es ruido de media cero.** Los saltos son simétricos y no
   dependen del inventario, así que en esperanza esa parte no gana ni pierde. El −288,8 € es
   la media de solo 5 semillas: con 60 semillas (margen 0,05; p_salto 0,10) la media baja a
   −0,4 €, con un error estándar de ≈ 126 €.
5. **El inventario y la parte del inventario son idénticos para todos los márgenes con la
   misma semilla.** Los particulares no reaccionan al precio: deciden igual con cualquier
   margen, así que con la misma semilla hacen exactamente las mismas operaciones. Esto
   confirma la reproducibilidad, pero también muestra una limitación del modelo.

**En la interfaz.** La figura 2 es la pestaña Mercado con los valores por defecto (50
particulares, margen 0,05 €, sin informados ni PFOF) tras 200 steps.

![Fase 1 en la interfaz: precios, volumen, coste, reparto y creador de mercado tras 200 steps](img/fase1_mercado.png)

*Figura 2. Fase 1 (valores por defecto, semilla 42, 200 steps).*

- **Precios.** El valor real salta tres veces (steps 19, 92 y 115) y acaba en 99,50 €. En el
  mismo step de cada salto, el creador vuelve a cotizar a `V ± 0,05`. Por eso las compras (▲)
  van siempre pegadas al borde superior de la banda y las ventas (▼) al inferior: nadie opera
  nunca a un precio "viejo".
- **Volumen.** Compras y ventas son simétricas y sin tendencia: los particulares deciden al
  azar, sin mirar el precio.
- **Sobrecoste del particular.** Es una línea plana en exactamente 0,050 €, que coincide con el
  margen: es el resultado 1 de la tabla, visto en directo.
- **Quién gana y quién pierde.** Los particulares pierden a ritmo constante: 267 € en 200
  steps, es decir, 0,05 € × 5 340 acciones. El creador gana el margen de forma igual de
  regular, pero sufre dos escalones hacia abajo en los steps 92 y 115.
- **Creador de mercado.** La gráfica explica esos escalones. En esos steps el creador tenía
  inventario positivo (zona gris por encima de cero) y el valor cayó 0,50 €: pierde
  `inventario × 0,50`. Acaba con +162,50 €, que son los 267 € del margen menos 104,50 € de
  revalorización del inventario. Esa segunda parte es el riesgo de inventario de la tabla:
  en otra semilla podría haber sido una ganancia.

En la pestaña de detalle se cuentan 966 operaciones y 4 264 mensajes: unos 4,4 mensajes por
operación, entre órdenes y confirmaciones privadas (OUCH) y difusiones públicas (ITCH).

**Conclusión de la fase 1:** en un mercado donde nadie tiene información privada, el margen es
una transferencia pura del particular al creador, y el único riesgo del creador es el
inventario. No hay **selección adversa**, que es precisamente lo que justifica económicamente
el margen y el PFOF. Por eso es lo que se añade en la fase 2.

## 10. Resultados de la fase 2 (información y selección adversa)

Salida de `uv run python experimentos.py --fase 2` (5 semillas × 500 steps, 50 particulares,
`p_operar = 0,1`, `p_salto = 0,02`, `tam_salto = 0,5 €`, `margen_base = 0,05 €`,
`impacto = 0,01`, `p_reaccion = 0,3`, creador que estima el valor, sin PFOF):

| informados | margen     | coste medio particular (€/acción) | margen medio (€) | pérdida particulares (€) | ganancia informados (€) | beneficio creador (€) | error de estimación (€) |
|-----------:|------------|------:|------:|--------:|--------:|---------:|------:|
| 0          | fijo       | 0,028 | 0,050 | 387,1   | 0,0     | 403,4    | 1,659 |
| 0          | adaptativo | 0,098 | 0,120 | 1 340,4 | 0,0     | 1 356,7  | 1,659 |
| 1          | fijo       | 0,041 | 0,050 | 562,2   | 452,8   | 129,5    | 0,354 |
| 1          | adaptativo | 0,114 | 0,123 | 1 577,1 | 384,7   | 1 215,4  | 0,367 |
| 5          | fijo       | 0,047 | 0,050 | 647,8   | 963,7   | −270,7   | 0,163 |
| 5          | adaptativo | 0,152 | 0,155 | 2 096,7 | 444,9   | 1 685,9  | 0,162 |
| 10         | fijo       | 0,046 | 0,050 | 631,7   | 2 352,8 | −1 844,9 | 0,196 |
| 10         | adaptativo | 0,199 | 0,202 | 2 732,9 | 574,8   | 2 023,4  | 0,159 |
| 20         | fijo       | 0,050 | 0,050 | 684,3   | 8 413,7 | −7 644,1 | 0,324 |
| 20         | adaptativo | 0,304 | 0,303 | 4 182,7 | 808,2   | 3 417,8  | 0,199 |

**Lectura de los resultados:**

1. **Sin informados no hay descubrimiento de precios.** Si el creador no conoce el valor, su
   estimación se mueve al azar con el desequilibrio de los particulares y se aleja del valor
   real (error medio 1,66 €). En ese caso, el "coste" del particular medido contra el valor
   real (0,028 €) es poco significativo: es el margen más un error aleatorio.
2. **Los informados llevan la información a los precios.** Con un solo informado el error baja
   a 0,35 €, y con 5 a 0,16 €, del orden del margen más el ruido. Es el bucle de la
   [sección 6.3](#63-el-bucle-de-descubrimiento-de-precios-fase-2): los informados corrigen
   cualquier desviación mayor que el margen.
3. **Con margen fijo, el creador paga la selección adversa.** Su beneficio cae a medida que
   hay más informados (130 € → −271 € → −1 845 € → −7 644 €), y lo que pierde es casi
   exactamente lo que ganan ellos. Los particulares no lo notan: siguen pagando ≈ 0,05 €.
   Este escenario no es sostenible, porque un creador así acabaría saliendo del mercado.
4. **Con margen adaptativo, el creador se protege y la factura pasa a los particulares.**
   - El creador vuelve a ganar (1 200–3 400 €), y la ganancia de los informados se reduce
     mucho (de 8 414 € a 808 € con 20 informados).
   - El coste del particular sube de 0,05 € a entre 0,11 € y 0,30 € por acción: de **2 a 6
     veces el margen base**, y crece con la proporción de informados.
   - Es el resultado de Glosten y Milgrom: el flujo no informado subvenciona el riesgo que
     crea el informado.
5. **El precio de la desconfianza.** Incluso sin ningún informado, el creador adaptativo
   ensancha el margen a 0,12 €, porque el desequilibrio aleatorio de los particulares también
   mueve su estimación y no puede distinguirlo del de un informado.
6. **Demasiada reacción provoca oscilaciones.** Con 20 informados y margen fijo, el error de
   estimación vuelve a subir (0,32 € frente a 0,16 € con 5). Si muchos informados operan en el
   mismo step, el desequilibrio por `impacto` mueve la estimación más allá del valor real; en
   el step siguiente operan en sentido contrario, y así sucesivamente. Con `p_reaccion = 1` y
   10 informados el efecto es extremo (en una prueba, el creador perdió más de 40 000 € en
   1 000 steps). Por eso el modelo usa `p_reaccion = 0,3` por defecto. El margen adaptativo
   también amortigua estas oscilaciones.

**En la interfaz.** La figura 3 es el escenario de la fila "10 informados, adaptativo": se
desmarca *El creador conoce el valor real*, se marca *Margen adaptativo* y se ponen 10
informados. Captura tras 300 steps.

![Fase 2 en la interfaz: 10 informados, creador que estima el valor y margen adaptativo](img/fase2_mercado.png)

*Figura 3. Fase 2 (10 informados, creador que estima, margen adaptativo; semilla 42, 300 steps).*

- **Precios.** En la ventana visible, el valor real salta en los steps 184, 239, 256 y 273. La
  estimación del creador (línea discontinua) ya no salta con él: va detrás, a escalones de
  `impacto · D`. Los rombos de los informados se concentran en los steps siguientes a cada
  salto. En los steps 239 y 256 el valor baja y todas sus operaciones son ventas; en el 273
  sube y la mayoría son compras. Lo que siguen es la diferencia entre el valor y la
  estimación, no el salto en sí. En el 184, el valor baja a 98,50 € y venden; la estimación
  cae por debajo del valor (98,12 € en el step 187), y entonces compran para devolverla
  arriba. Es la oscilación del punto 6, en pequeño. En unos pocos steps, la estimación queda
  dentro del margen alrededor del valor y los informados dejan de operar. Al final, la
  estimación es 97,95 € frente a un valor de 98,00 €, y el error medio de toda la simulación
  es 0,15 €.
- **Margen.** La banda es mucho más ancha que en la fase 1. El margen se mueve entre 0,10 € y
  0,35 €: sube con cada racha de flujo unilateral y baja poco a poco cuando el flujo se
  equilibra. Su media en esta simulación es 0,187 €, casi cuatro veces el margen base.
- **Sobrecoste del particular.** Tras un arranque brusco se estabiliza en torno a 0,18 €
  (0,183 € al final), mientras el margen de la bolsa oscila alrededor. Los particulares
  pagan el margen ensanchado aunque ellos no hayan causado el ensanchamiento.
- **Quién gana y quién pierde.** Los particulares pierden 1 522,50 €. El creador gana
  1 075,40 € y los informados 319,60 €: el creador adaptativo se queda la mayor parte y deja a
  los informados una ganancia pequeña. Con margen fijo sería al revés: la tabla muestra que,
  con 10 informados, el creador perdería unos 1 800 €.
- **Creador de mercado.** Su beneficio crece de forma bastante regular, pero acumula
  inventario (+205 acciones al final). El valor ha caído de 100 € a 98 €, y en cada caída los
  informados le venden antes de que él ajuste la cotización.

**Conclusión de la fase 2:** cuando hay información asimétrica, el margen deja de ser una
transferencia pura y pasa a ser un **seguro contra la selección adversa**, que pagan sobre todo
los particulares. Esto es exactamente lo que da valor a su flujo de órdenes: si alguien
consigue operar *solo* contra particulares, puede ofrecerles un margen menor y aun así ganar
dinero.

## 11. Resultados de la fase 3 (PFOF)

Salida de `uv run python experimentos.py --fase 3`. Se parte del escenario de la fase 2 con
10 informados, creador que estima el valor y margen adaptativo (5 semillas × 500 steps,
pago por flujo 0,01 €/acción), y se varía qué proporción de particulares son clientes del
bróker con PFOF y cuánto mejora el internalizador el precio de la bolsa.

**Mejora de precio 0,01 € (internalizador poco competitivo):**

| cuota PFOF | coste medio particular | coste cliente PFOF | coste cliente bolsa | margen bolsa | ganancia informados | beneficio creador | beneficio internalizador | ingresos bróker |
|-----------:|------:|------:|------:|------:|------:|--------:|--------:|------:|
| 0 %        | 0,199 | —     | 0,199 | 0,202 | 574,8 | 2 023,4 | 0       | 0     |
| 25 %       | 0,201 | 0,192 | 0,204 | 0,206 | 445,9 | 1 531,8 | 764,0   | 33,6  |
| 50 %       | 0,214 | 0,206 | 0,223 | 0,222 | 325,8 | 1 067,4 | 1 548,1 | 68,8  |
| 75 %       | 0,219 | 0,216 | 0,229 | 0,229 | 216,6 | 413,4   | 2 247,9 | 104,4 |
| 100 %      | 0,430 | 0,430 | —     | 0,443 | 93,1  | −208,1  | 5 981,7 | 137,3 |

**Mejora de precio 0,10 € (internalizador competitivo):**

| cuota PFOF | coste medio particular | coste cliente PFOF | coste cliente bolsa | margen bolsa | beneficio internalizador |
|-----------:|------:|------:|------:|------:|--------:|
| 0 %        | 0,199 | —     | 0,199 | 0,202 | 0       |
| 25 %       | 0,179 | 0,102 | 0,204 | 0,206 | 461,4   |
| 50 %       | 0,169 | 0,116 | 0,223 | 0,222 | 928,8   |
| 75 %       | 0,151 | 0,126 | 0,229 | 0,229 | 1 308,0 |
| 100 %      | 0,340 | 0,340 | —     | 0,443 | 4 746,3 |

La mejora de precio no cambia nada en la bolsa (margen, informados y creador son idénticos en
las dos tablas). Solo cambia cómo se reparte el excedente entre clientes e internalizador.

**Lectura de los resultados:**

1. **El PFOF ensancha el margen de la bolsa.** Al sacar a los particulares, en la bolsa queda
   una proporción mayor de flujo informado, el desequilibrio es más unilateral y el creador
   adaptativo se protege más. El margen pasa de 0,202 € a 0,229 € con un 75 % de PFOF y a
   0,443 € con el 100 %.
2. **Cada cliente PFOF paga menos que un cliente de la bolsa en el mismo momento**, porque
   recibe la mejora de precio: 0,192 € frente a 0,204 € con mejora 0,01 y 25 % de cuota. Es el
   argumento a favor del PFOF, y es cierto *comparando en el mismo mercado*.
3. **Pero el PFOF tiene una externalidad.** Los particulares que siguen en la bolsa pagan cada
   vez más (de 0,199 € a 0,229 €) por una decisión que no han tomado ellos. Y el precio de
   referencia de la mejora es un margen que el propio PFOF ha empeorado.
4. **Con poca competencia, el PFOF perjudica a los particulares en conjunto.** Con mejora de
   0,01 €, el coste medio de todos los particulares sube con la cuota (0,199 → 0,219 → 0,430 €).
   El excedente se lo queda sobre todo el internalizador: 2 248 € con un 75 % de cuota, frente
   a 104 € del bróker.
5. **Con competencia, el PFOF puede beneficiarles… hasta cierto punto.** Con mejora de 0,10 €,
   el coste medio baja a 0,151 € con un 75 % de cuota. Con el 100 %, la bolsa se queda solo con
   informados, su margen se dispara y todos pagan más que sin PFOF (0,340 € frente a 0,199 €).
6. **La bolsa deja de ser sostenible.** El beneficio del creador cae con la cuota (2 023 € →
   413 € → −208 €). Sin flujo no informado del que compensarse, ningún margen le permite ganar
   dinero frente a los informados, que es el colapso del mercado que predice Glosten y Milgrom.
   Como el internalizador fija sus precios con la cotización de la bolsa, también depende de
   que esta siga funcionando.
7. **Los informados también pierden con el PFOF** (575 € → 93 €), porque el margen más ancho
   les deja menos oportunidades. El precio sigue estimándose bien (error ≈ 0,12–0,17 €).

**En la interfaz: 50 % de clientes del bróker.** La figura 4 parte exactamente del escenario
de la figura 3 (misma semilla, mismos saltos del valor real), con la *Cuota de clientes del
bróker* al 50 %, mejora de 0,01 € y pago de 0,01 €/acción. Captura tras 300 steps.

![Fase 3 en la interfaz: 50 % de los particulares son clientes del bróker con PFOF](img/fase3_mercado.png)

*Figura 4. Fase 3 con un 50 % de cuota PFOF (mismo escenario que la figura 3; semilla 42,
300 steps).*

- **Precios.** Aparecen los círculos magenta de las operaciones internalizadas. Están justo
  dentro de los bordes de la banda, un céntimo mejor que la cotización de la bolsa. Son 766
  operaciones fuera de bolsa frente a 952 en bolsa.
- **Volumen.** La línea magenta son las acciones internalizadas en cada step. Las barras de la
  bolsa son más bajas que en la figura 3, porque la mitad de los particulares ya no pasa por
  ella.
- **Sobrecoste del particular.** Las líneas de los clientes del bróker y de la bolsa van casi
  superpuestas y acaban en el mismo valor, 0,213 €. En una sola simulación, la mejora de
  0,01 € queda tapada por el ruido: el coste se mide contra el valor real, y depende sobre
  todo de quién opera justo después de un salto, cuando la cotización todavía está mal. La
  diferencia aparece al promediar semillas (0,206 € frente a 0,223 € en la tabla). Lo que sí
  se ve claro es la comparación con la figura 3: el coste medio de todos los particulares
  sube de 0,183 € a 0,213 € (+16 %), y el margen medio de la bolsa de 0,187 € a 0,214 €.
- **Quién gana y quién pierde.** Ahora el mayor ganador es el internalizador (+946,08 €),
  aunque solo trata con la mitad del flujo minorista. El creador cae de 1 075 € a 560 € y los
  informados de 320 € a 175 €. El bróker cobra 42,78 €: con un pago de 0,01 €/acción se queda
  una parte mínima de lo que gana el internalizador.

La figura 5 es la pestaña *Mensajes y detalle* de la misma simulación, y muestra la
comunicación de la [sección 6](#6-comunicación-protocolos-ouch-itch-y-fix) en funcionamiento.

![Fase 3, pestaña Mensajes y detalle: últimas operaciones, flujo de mensajes FIX, mensajes por step y posiciones](img/fase3_detalle.png)

*Figura 5. Pestaña Mensajes y detalle de la simulación de la figura 4, en el step 300.*

- **Últimas operaciones.** En el step 300 se ve la mejora de precio con la misma cotización:
  - En bolsa, los particulares 30 y 34 compran a 98,06 € y los 48, 49 y 51 venden a 97,72 €.
  - Los clientes del bróker compran al internalizador a 98,05 € y le venden a 97,73 €:
    exactamente un céntimo mejor en cada lado.
- **Flujo de mensajes.** Se lee de abajo arriba y es la ruta FIX del diagrama de secuencia:
  1. El bróker reenvía al internalizador las órdenes de sus clientes (`EnterOrder`, órdenes
     #1708 a #1717).
  2. El internalizador confirma cada una al bróker (`Executed`), y el bróker la reenvía al
     cliente firmada con su propio nombre.
  3. El último mensaje es `PagoFlujo`: 0,34 € por las 34 acciones del step (8 + 6 + 7 + 3 +
     9 + 1), es decir, 0,01 €/acción.
  
  Ninguno de estos mensajes llega a la bolsa ni al feed ITCH: el creador no ve ese flujo.
- **Mensajes por step.** La parte verde (FIX) ya supone el 43 % del total: 3 340 de 7 748
  mensajes. Por la bolsa pasan muchos menos mensajes que en la figura 3: 4 408 entre OUCH e
  ITCH, frente a 7 740.
- **Posiciones.** Los informados (azul petróleo) están en el lado vendedor: el valor ha caído
  de 100 € a 98 € y su información les ha llevado a vender.

**En la interfaz: todos los particulares son clientes del bróker.** La figura 6 es el mismo
escenario con la cuota al 100 %.

![Fase 3 con el 100 % de los particulares en PFOF: en la bolsa solo quedan los informados](img/fase3_total.png)

*Figura 6. Fase 3 con un 100 % de cuota PFOF (semilla 42, 300 steps).*

- **Hasta el primer salto (step 65), todo parece ir bien.** Sin saltos los informados no
  operan, a la bolsa no llega ninguna orden, el margen se queda en el base (0,05 €) y los
  particulares pagan 0,04 € (margen − mejora). Es el escenario que se usa para defender el
  PFOF.
- **Con el primer salto, el margen se dispara.** Todo el flujo que recibe la bolsa es
  informado: el creador solo opera 25 veces en toda la simulación, y siempre contra un
  informado, y en los pocos steps que siguen a cada salto. Su desequilibrio es totalmente
  unilateral, así que el margen sube a 0,45 € en el mismo step 65. A partir de ahí ya no
  vuelve al margen base: oscila entre 0,15 € y 0,45 €, con un pico en cada salto.
- **Los precios dejan de seguir al valor.** La estimación solo se mueve cuando operan los
  informados, y estos solo operan si la diferencia supera el margen. Con un margen tan ancho,
  la estimación se queda lejos del valor durante muchos steps: entre los steps 195 y 225
  cotiza alrededor de 98,70 € con un valor de 98,50 €. El internalizador copia esas
  cotizaciones, y los particulares compran caro y venden barato respecto al valor real.
- **Sobrecoste.** Sube de 0,04 € a 0,22 €, más que en la figura 4, aunque ahora *todas* las
  órdenes tienen mejora de precio.
- **Quién gana y quién pierde.** El internalizador gana 1 633,86 € y el bróker 83,13 €. El
  creador pierde 173,26 €: su gráfica es casi una escalera hacia abajo, porque casi cada
  racha de operaciones con los informados le cuesta dinero. Solo recupera algo cuando un
  salto posterior revaloriza el inventario que le han dejado.

Es la fila del 100 % de la tabla, vista en una sola simulación: la bolsa deja de funcionar
como mecanismo de descubrimiento de precios, y el internalizador sigue cobrando sobre unos
precios de referencia cada vez peores.

**Las cuatro capturas juntas.** Semilla 42. La fase 1 se capturó con 200 steps y las demás con
300. Las de las fases 2 y 3 comparten los saltos del valor real (steps 65, 95, 184, 239, 256 y
273).

| Captura | Coste medio particular | Margen medio bolsa | Pérdida particulares | Informados | Creador | Internalizador | Bróker | Mensajes (OUCH / ITCH / FIX) |
|---------|------:|------:|---------:|------:|--------:|---------:|------:|----------------------|
| Fig. 2: fase 1             | 0,050 | 0,050 | 267,00   | —      | 162,50   | —        | —     | 3 098 / 1 166 / 0     |
| Fig. 3: fase 2             | 0,183 | 0,187 | 1 522,50 | 319,60 | 1 075,40 | —        | —     | 5 655 / 2 085 / 0     |
| Fig. 4: fase 3, 50 % PFOF  | 0,213 | 0,214 | 1 771,32 | 174,76 | 560,20   | 946,08   | 42,78 | 3 156 / 1 252 / 3 340 |
| Fig. 6: fase 3, 100 % PFOF | 0,220 | 0,229 | 1 829,49 | 63,26  | −173,26  | 1 633,86 | 83,13 | 375 / 325 / 6 376     |

Las cuatro capturas cuentan la historia del proyecto en orden:

1. Sin información privada, el margen es una transferencia fija del particular al creador.
2. Con informados, el margen se convierte en un seguro que pagan los particulares.
3. Con PFOF, ese seguro lo cobra cada vez más el internalizador, y no el creador, mientras el
   coste del particular sigue subiendo.
4. Si todo el flujo minorista sale de la bolsa, el creador pierde dinero y los precios de
   referencia se degradan.

**Conclusión de la fase 3:** el efecto del PFOF sobre los particulares no tiene un signo fijo.
Depende de dos cosas:

- **Cuánto flujo no informado se va de la bolsa**, que empeora el margen de referencia para
  todos.
- **Cuánto de su ventaja traslada el internalizador al cliente**, que es la mejora de precio.

Con poca competencia entre internalizadores, o cuando casi todo el flujo minorista se
internaliza, el particular sale perdiendo aunque cada una de sus órdenes "mejore" el precio de
la bolsa.

## 12. Validación (tests)

`uv run pytest` ejecuta 42 tests, todos superados:

| Archivo              | Qué comprueba                                                                        |
|----------------------|--------------------------------------------------------------------------------------|
| `test_bolsa.py`      | Rechazo sin precios o sin cantidad. Compra al precio de venta y venta al de compra. Cada ejecución genera exactamente 3 mensajes y el creador recibe el lado contrario. `OrderExecuted` no revela quién operó. Los buzones se vacían al leerlos y el feed al cambiar de step. Precios cruzados dan error |
| `test_particular.py` | Con `p_operar = 1` siempre opera y con 0 nunca. El coste medio es igual al margen. La cartera cuadra (efectivo + acciones · V = −coste). Hay rechazo sin precios |
| `test_modelo.py`     | El modelo corre 200 steps y el coste medio es igual al margen. Sin saltos, beneficio del creador = coste de los particulares. Misma semilla, mismo resultado |
| `test_fase2.py`      | Decisiones del informado (compra, vende, no opera, sin precios). La estimación se mueve `impacto · D`. El creador que conoce el valor ignora el flujo. Fórmula del margen adaptativo, y el flujo equilibrado protege menos que el unilateral. Suma cero con informados. Los informados reducen el error de estimación. El margen adaptativo protege al creador y lo pagan los particulares. Los valores por defecto reproducen el MVP |
| `test_fase3.py`      | Reparto de clientes según la cuota. Sin PFOF, bróker e internalizador no hacen nada. El cliente paga exactamente margen − mejora. Precios del internalizador. Pago por acción al bróker. La bolsa no ve lo internalizado. Ruta exacta de mensajes FIX. Rechazo sin precio de referencia. Mensajes desconocidos dan error. El dinero se conserva con PFOF. El PFOF ensancha el margen de la bolsa y reduce el beneficio del creador. El bróker firma las confirmaciones |

## 13. Conclusiones, limitaciones y trabajo futuro

### Conclusiones

1. **Sin información asimétrica** (fase 1), el margen es una transferencia pura del particular
   al creador de mercado.
2. **Con informados** (fase 2), el margen pasa a ser un seguro contra la selección adversa que
   pagan sobre todo los particulares. El flujo no informado es valioso precisamente porque no
   genera esas pérdidas.
3. **El PFOF** (fase 3) monetiza ese valor. Cada cliente obtiene un precio mejor que la bolsa
   en ese momento, pero la bolsa empeora para todos. El saldo neto para el particular depende
   de la cuota de flujo internalizado y de la competencia entre internalizadores. La comparación
   relevante no es "precio del internalizador frente a la bolsa con PFOF", sino "coste con PFOF
   frente a coste en un mercado sin PFOF".
4. **La comunicación importa.** El PFOF no añade mensajes, pero convierte en privada una
   información (las operaciones minoristas) que antes era pública y diluía el desequilibrio que
   ve el creador de mercado.

### Limitaciones

- **Los particulares no reaccionan al precio**: su demanda es la misma con cualquier margen, y
  no eligen bróker según el coste.
- **El informado es perfecto**: conoce el valor real exacto. Sería más realista que recibiera
  una señal con ruido. Además, nunca usa el bróker con PFOF.
- **La regla del creador es sencilla**: impacto constante y sin gestión del inventario.
  Tampoco puede retirarse del mercado cuando pierde dinero.
- **Un solo creador de mercado, un solo bróker y un solo internalizador**, sin libro de
  órdenes ni competencia entre ellos.
- **No hay comisiones.** En la práctica, el PFOF financia las comisiones cero, y ese ahorro
  habría que sumarlo al coste del canal sin PFOF.
- **Las operaciones fuera de bolsa no se publican.** En la realidad se comunican con retraso a
  un registro público (TRF en EE. UU.), aunque no se puede saber qué parte es flujo minorista.
- **No hay latencia en los mensajes**: llegan y se ejecutan al instante, dentro del mismo step.

### Trabajo futuro

- **Varios internalizadores que compitan** por el flujo del bróker (con subasta de la mejora
  de precio o del pago), para ver si la competencia traslada el excedente al cliente.
- **Comisiones** en el bróker sin PFOF, para comparar el coste total (margen + comisión).
- **Publicación con retraso** de las operaciones fuera de bolsa (TRF), para medir cuánto
  ayudaría al creador de la bolsa.
- **Particulares que eligen canal** según su coste histórico, para estudiar si el mercado
  converge a una cuota de PFOF estable.
- **Informados con señal ruidosa** y un creador que pueda retirarse del mercado.
