<!-- Datos ilustrativos del taller ficticio. No son datos oficiales del fabricante. -->
# Yamaha MT-07

## Datos generales
- Cilindrada: 689 cm3
- Transmision: cadena
- Aceite de motor: 3,6 L con cambio de filtro
- Refrigerante: 2,1 L

## Mantenimiento por kilometraje
Cada revision se asigna al intervalo con el kilometraje mayor que no supera el kilometraje real. Por ejemplo, una revision de 20000 km usa el intervalo de 18000 km (aplica de 18000 a 23999 km). Los intervalos no se suman: cada uno lista lo que corresponde a esa revision.

### 1000 km
Aplica de 1000 a 5999 km.

Operaciones:
- revision general de 1000 km
- cambio de aceite y filtro
- ajuste y engrase de cadena
- revision de frenos

No hace falta:
- cambio de bujias: hasta 12000 km no hace falta
- cambio de filtro de aire: hasta 12000 km no hace falta
- cambio de liquido de frenos: hasta 24000 km no hace falta
- cambio de liquido refrigerante: hasta 24000 km no hace falta
- cambio de kit de cadena: solo si el desgaste lo exige

### 6000 km
Aplica de 6000 a 11999 km.

Operaciones:
- cambio de aceite y filtro
- ajuste y engrase de cadena
- revision de frenos
- revision de neumaticos
- revision de bateria

No hace falta:
- cambio de bujias: hasta 12000 km no hace falta
- cambio de liquido de frenos: hasta 24000 km no hace falta
- cambio de liquido refrigerante: hasta 24000 km no hace falta
- cambio de kit de cadena: solo si el desgaste lo exige

### 12000 km
Aplica de 12000 a 17999 km.

Operaciones:
- cambio de aceite y filtro
- ajuste y engrase de cadena
- revision de frenos
- cambio de bujias
- cambio de filtro de aire
- revision de neumaticos
- revision de suspension

No hace falta:
- cambio de liquido de frenos: hasta 24000 km no hace falta
- cambio de liquido refrigerante: hasta 24000 km no hace falta
- cambio de kit de cadena: solo si el desgaste lo exige

Pastillas delanteras: solo se cambian si el espesor esta por debajo del limite del fabricante.

### 18000 km
Aplica de 18000 a 23999 km.

Operaciones:
- cambio de aceite y filtro
- ajuste y engrase de cadena
- revision de frenos
- revision de bateria
- revision de suspension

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
- revision de valvulas
- ajuste y engrase de cadena
- revision de frenos

No hace falta:
- cambio de kit de cadena: solo si el desgaste lo exige
- cambio de pastillas traseras: solo si estan por debajo del limite del fabricante

## Sintomas frecuentes
Para cada sintoma se indica que revisar, las posibles piezas (referencias de catalogo.csv) y la operacion de referencia (tiempos.csv). El diagnostico definitivo es siempre presencial; ver guia_sintomas.md.

### Frenos que chirrian
Revisar:
- espesor de pastillas y discos frente al limite del fabricante
- pastillas contaminadas (grasa o liquido) o disco con brillo anormal
- deslizamiento de las pinzas y estado del liquido de frenos (mas de 2 anos sin cambiar)
Posibles piezas:
- FRE-PAS-001 Pastillas delanteras sinterizadas
- FRE-PAS-005 Pastillas traseras para MT-07 y CB500F
- FRE-DIS-001 Disco delantero para MT-07
- FRE-LIQ-001 Liquido de frenos DOT 4 500 ml
Operacion de referencia: revision de frenos; si hay que sustituir pastillas, cambio de pastillas delanteras o cambio de pastillas traseras.

### Ralenti inestable
Revisar:
- bujias (electrodos y estado)
- entradas de aire falsas en manguitos de admision
- filtro de aire obstruido
- tension de la bateria baja al arrancar
Posibles piezas:
- ENC-BUJ-001 Bujia para MT-07 y Z650
- FIL-AIR-001 Filtro de aire para MT-07
Operacion de referencia: diagnostico de ralenti; si el diagnostico lo confirma, sincronizacion de cuerpos de mariposa.

### Cadena o transmision con ruido
Revisar:
- tension de la cadena (holgura segun el manual) y lubricacion
- desgaste de pinon y corona (dientes en forma de gancho)
- guias y patines de la cadena
Posibles piezas:
- TRA-KIT-001 Kit de cadena para MT-07 cadena pinon y corona
Operacion de referencia: diagnostico de ruido de transmision; cambio de kit de cadena.

### La moto no arranca
Revisar:
- tension de la bateria en reposo y al accionar el arranque
- bornes y masas
- bujia (humedad o electrodo sucio)
- interruptor de caballete y de embrague si el arranque se bloquea
- sistema de carga si la bateria se descarga en marcha
Posibles piezas:
- ELE-BAT-001 Bateria 12 V 8 Ah para MT-07 y Z650
- ENC-BUJ-001 Bujia para MT-07 y Z650
Operacion de referencia: diagnostico de arranque; revision de bateria; revision de sistema de carga.

### Vibraciones
Revisar:
- presion y desgaste de los neumaticos, deformaciones
- equilibrado de las ruedas y disco alabeado
- tornilleria del manillar, estribos y soportes del motor
Posibles piezas:
- NEU-DEL-001 Neumatico delantero 120/70 ZR17 para MT-07
- NEU-TRA-001 Neumatico trasero 180/55 ZR17 para MT-07
- FRE-DIS-001 Disco delantero para MT-07
Operacion de referencia: diagnostico de vibraciones; revision de neumaticos.

### Perdida de potencia
Revisar:
- filtro de aire obstruido
- bujias gastadas
- aceite de motor bajo de nivel o viejo
- arrastre de la transmision (cadena o correa tensa, rodillos gastados)
- fugas de admision
Posibles piezas:
- FIL-AIR-001 Filtro de aire para MT-07
- ENC-BUJ-001 Bujia para MT-07 y Z650
Operacion de referencia: diagnostico de perdida de potencia; cambio de filtro de aire.
