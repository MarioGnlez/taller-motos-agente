<!-- Datos ilustrativos del taller ficticio. No son datos oficiales del fabricante. -->
# BMW R 1250 GS

## Datos generales
- Cilindrada: 1254 cm3
- Transmision: cardan (sin cadena)
- Aceite de motor: 4,0 L con cambio de filtro
- Aceite de transmision final: 0,2 L
- Refrigerante: 2,9 L

## Mantenimiento por kilometraje
Cada revision se asigna al intervalo con el kilometraje mayor que no supera el kilometraje real. Por ejemplo, una revision de 20000 km usa el intervalo de 18000 km (aplica de 18000 a 23999 km). Los intervalos no se suman: cada uno lista lo que corresponde a esa revision.

### 1000 km
Aplica de 1000 a 5999 km.

Operaciones:
- revision general de 1000 km
- cambio de aceite y filtro
- revision de frenos
- revision de suspension

No hace falta:
- cambio de bujias: hasta 12000 km no hace falta
- cambio de aceite de transmision final: hasta 12000 km no hace falta
- cambio de liquido de frenos: hasta 24000 km no hace falta
- cambio de liquido de horquilla: hasta 40000 km no hace falta

### 6000 km
Aplica de 6000 a 11999 km.

Operaciones:
- cambio de aceite y filtro
- revision de frenos
- revision de neumaticos
- revision de bateria

No hace falta:
- cambio de bujias: hasta 12000 km no hace falta
- cambio de aceite de transmision final: hasta 12000 km no hace falta

### 12000 km
Aplica de 12000 a 17999 km.

Operaciones:
- cambio de aceite y filtro
- cambio de bujias
- cambio de filtro de aire
- cambio de aceite de transmision final
- revision de frenos
- revision de neumaticos
- revision de suspension

No hace falta:
- cambio de liquido de frenos: hasta 24000 km no hace falta
- cambio de liquido refrigerante: hasta 24000 km no hace falta

Pastillas delanteras y traseras: solo se cambian si estan por debajo del limite del fabricante.

### 18000 km
Aplica de 18000 a 23999 km.

Operaciones:
- cambio de aceite y filtro
- revision de frenos
- revision de bateria
- revision de sistema de carga

No hace falta:
- cambio de bujias: se hace en 12000 y 24000 km
- cambio de aceite de transmision final: se hace en 12000 y 24000 km

### 24000 km
Aplica de 24000 a 39999 km.

Operaciones:
- cambio de aceite y filtro
- cambio de bujias
- cambio de filtro de aire
- cambio de liquido de frenos
- cambio de liquido refrigerante
- cambio de aceite de transmision final
- revision de neumaticos

No hace falta:
- revision de valvulas: hasta 40000 km no hace falta
- cambio de liquido de horquilla: hasta 40000 km no hace falta

### 40000 km
Aplica desde 40000 km en adelante.

Operaciones:
- revision de valvulas
- cambio de liquido de horquilla
- revision de frenos

No hace falta:
- cambio de aceite de transmision final: se hace en 12000 y 24000 km

## Sintomas frecuentes
Para cada sintoma se indica que revisar, las posibles piezas (referencias de catalogo.csv) y la operacion de referencia (tiempos.csv). El diagnostico definitivo es siempre presencial; ver guia_sintomas.md.

### Frenos que chirrian
Revisar:
- espesor de pastillas y discos frente al limite del fabricante
- pastillas contaminadas (grasa o liquido) o disco con brillo anormal
- deslizamiento de las pinzas y estado del liquido de frenos (mas de 2 anos sin cambiar)
Posibles piezas:
- FRE-PAS-003 Pastillas delanteras para R 1250 GS
- FRE-PAS-007 Pastillas traseras para R 1250 GS
- FRE-DIS-004 Disco delantero para R 1250 GS
- FRE-LIQ-001 Liquido de frenos DOT 4 500 ml
Operacion de referencia: revision de frenos; si hay que sustituir pastillas, cambio de pastillas delanteras o cambio de pastillas traseras.

### Ralenti inestable
Revisar:
- bujias (electrodos y estado)
- entradas de aire falsas en manguitos de admision
- filtro de aire obstruido
- tension de la bateria baja al arrancar
Posibles piezas:
- ENC-BUJ-005 Bujia de iridio para R 1250 GS
- FIL-AIR-006 Filtro de aire para R 1250 GS
Operacion de referencia: diagnostico de ralenti; si el diagnostico lo confirma, sincronizacion de cuerpos de mariposa.

### Cadena o transmision con ruido
Revisar:
- nivel y estado del aceite de transmision final
- holgura del cardan y de la junta
- rodamientos de la salida final
Posibles piezas:
- ACE-TRF-001 Aceite de transmision final 80W-90 250 ml
Operacion de referencia: diagnostico de ruido de transmision; cambio de aceite de transmision final.

### La moto no arranca
Revisar:
- tension de la bateria en reposo y al accionar el arranque
- bornes y masas
- bujia (humedad o electrodo sucio)
- interruptor de caballete y de embrague si el arranque se bloquea
- sistema de carga si la bateria se descarga en marcha
Posibles piezas:
- ELE-BAT-005 Bateria 12 V 12 Ah para R 1250 GS
- ENC-BUJ-005 Bujia de iridio para R 1250 GS
Operacion de referencia: diagnostico de arranque; revision de bateria; revision de sistema de carga.

### Vibraciones
Revisar:
- presion y desgaste de los neumaticos, deformaciones
- equilibrado de las ruedas y disco alabeado
- tornilleria del manillar, estribos y soportes del motor
Posibles piezas:
- NEU-DEL-005 Neumatico delantero 120/70 ZR19 para R 1250 GS
- NEU-TRA-005 Neumatico trasero 170/60 ZR17 para R 1250 GS
- FRE-DIS-004 Disco delantero para R 1250 GS
Operacion de referencia: diagnostico de vibraciones; revision de neumaticos.

### Perdida de potencia
Revisar:
- filtro de aire obstruido
- bujias gastadas
- aceite de motor bajo de nivel o viejo
- arrastre de la transmision (cadena o correa tensa, rodillos gastados)
- fugas de admision
Posibles piezas:
- FIL-AIR-006 Filtro de aire para R 1250 GS
- ENC-BUJ-005 Bujia de iridio para R 1250 GS
Operacion de referencia: diagnostico de perdida de potencia; cambio de filtro de aire.
