<!-- Datos ilustrativos del taller ficticio. No son datos oficiales del fabricante. -->
# Honda PCX 125

## Datos generales
- Cilindrada: 124 cm3
- Transmision: correa en variador CVT (sin cadena)
- Aceite de motor: 0,9 L con cambio de filtro
- Refrigerante: 0,6 L

## Mantenimiento por kilometraje
Cada revision se asigna al intervalo con el kilometraje mayor que no supera el kilometraje real. Por ejemplo, una revision de 20000 km usa el intervalo de 18000 km (aplica de 18000 a 23999 km). Los intervalos no se suman: cada uno lista lo que corresponde a esa revision.

### 1000 km
Aplica de 1000 a 5999 km.

Operaciones:
- revision general de 1000 km
- cambio de aceite y filtro
- revision de frenos

No hace falta:
- cambio de bujias: hasta 12000 km no hace falta
- cambio de correa de transmision: hasta 24000 km no hace falta
- cambio de rodillos del variador: hasta 24000 km no hace falta
- cambio de liquido de frenos: hasta 24000 km no hace falta

### 6000 km
Aplica de 6000 a 11999 km.

Operaciones:
- cambio de aceite y filtro
- revision de frenos
- revision de neumaticos
- revision de bateria

No hace falta:
- cambio de bujias: hasta 12000 km no hace falta
- cambio de correa de transmision: hasta 24000 km no hace falta
- cambio de liquido de frenos: hasta 24000 km no hace falta

### 12000 km
Aplica de 12000 a 17999 km.

Operaciones:
- cambio de aceite y filtro
- cambio de bujias
- cambio de filtro de aire
- revision de frenos
- revision de neumaticos
- revision de sistema de carga

No hace falta:
- cambio de correa de transmision: hasta 24000 km no hace falta
- cambio de liquido refrigerante: hasta 24000 km no hace falta

### 18000 km
Aplica de 18000 a 23999 km.

Operaciones:
- cambio de aceite y filtro
- revision de frenos
- revision de suspension
- revision de bateria

No hace falta:
- cambio de bujias: se hace en 12000 y 24000 km
- cambio de filtro de aire: se hace en 12000 y 24000 km
- cambio de liquido de frenos: hasta 24000 km no hace falta

Pastillas delanteras y traseras: solo se cambian si estan por debajo del limite del fabricante.

### 24000 km
Aplica desde 24000 km en adelante.

Operaciones:
- cambio de aceite y filtro
- cambio de bujias
- cambio de filtro de aire
- cambio de liquido de frenos
- cambio de liquido refrigerante
- cambio de correa de transmision
- cambio de rodillos del variador

No hace falta:
- revision de bateria: se hace en 6000 y 18000 km

La correa y los rodillos del variador se cambian en este intervalo o antes si el desgaste lo exige.

## Sintomas frecuentes
Para cada sintoma se indica que revisar, las posibles piezas (referencias de catalogo.csv) y la operacion de referencia (tiempos.csv). El diagnostico definitivo es siempre presencial; ver guia_sintomas.md.

### Frenos que chirrian
Revisar:
- espesor de pastillas y discos frente al limite del fabricante
- pastillas contaminadas (grasa o liquido) o disco con brillo anormal
- deslizamiento de las pinzas y estado del liquido de frenos (mas de 2 anos sin cambiar)
Posibles piezas:
- FRE-PAS-004 Pastillas delanteras para PCX 125
- FRE-PAS-009 Pastillas traseras para PCX 125
- FRE-LIQ-001 Liquido de frenos DOT 4 500 ml
Operacion de referencia: revision de frenos; si hay que sustituir pastillas, cambio de pastillas delanteras o cambio de pastillas traseras.

### Ralenti inestable
Revisar:
- bujias (electrodos y estado)
- entradas de aire falsas en manguitos de admision
- filtro de aire obstruido
- tension de la bateria baja al arrancar
Posibles piezas:
- ENC-BUJ-003 Bujia para KTM 390 Duke y PCX 125
- FIL-AIR-004 Filtro de aire para PCX 125
Operacion de referencia: diagnostico de ralenti; si el diagnostico lo confirma, sincronizacion de cuerpos de mariposa.

### Cadena o transmision con ruido
Revisar:
- estado de la correa (grietas, deshilachado, anchura)
- rodillos del variador (desgaste y peso) y rodamientos
- poleas y tapa del variador (restos de suciedad)
Posibles piezas:
- TRA-COR-002 Correa de transmision para PCX 125
- TRA-ROD-001 Juego de rodillos del variador para PCX 125
Operacion de referencia: diagnostico de ruido de transmision; cambio de correa de transmision; cambio de rodillos del variador.

### La moto no arranca
Revisar:
- tension de la bateria en reposo y al accionar el arranque
- bornes y masas
- bujia (humedad o electrodo sucio)
- interruptor de caballete y de embrague si el arranque se bloquea
- sistema de carga si la bateria se descarga en marcha
Posibles piezas:
- ELE-BAT-003 Bateria 12 V 7 Ah para PCX 125
- ENC-BUJ-003 Bujia para KTM 390 Duke y PCX 125
Operacion de referencia: diagnostico de arranque; revision de bateria; revision de sistema de carga.

### Vibraciones
Revisar:
- presion y desgaste de los neumaticos, deformaciones
- equilibrado de las ruedas y disco alabeado
- tornilleria del manillar, estribos y soportes del motor
Posibles piezas:
- NEU-DEL-004 Neumatico delantero 90/90-14 para PCX 125
- NEU-TRA-004 Neumatico trasero 100/80-14 para PCX 125
Operacion de referencia: diagnostico de vibraciones; revision de neumaticos.

### Perdida de potencia
Revisar:
- filtro de aire obstruido
- bujias gastadas
- aceite de motor bajo de nivel o viejo
- arrastre de la transmision (cadena o correa tensa, rodillos gastados)
- fugas de admision
Posibles piezas:
- FIL-AIR-004 Filtro de aire para PCX 125
- ENC-BUJ-003 Bujia para KTM 390 Duke y PCX 125
Operacion de referencia: diagnostico de perdida de potencia; cambio de filtro de aire.
