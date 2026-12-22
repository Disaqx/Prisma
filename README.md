# Prisma

**Luces, temperaturas y ventiladores de todo el PC en un icono junto al reloj. Sin L-Connect ni GIGABYTE Control Center.**

*English: a small Windows tray app that syncs Lian Li UNI FAN TL fans with your motherboard and RAM lighting and controls their speed over USB, so you don't need L-Connect 3 running. The interface is in Spanish.*

| Un clic en el icono | Abrir en grande |
|---|---|
| ![Ventana pequeña](capturas/ventanita.png) | ![Luces](capturas/luces.png) |

## El problema que resuelve

Con ventiladores **Lian Li UNI FAN TL** en una placa **Gigabyte** pasa esto:

- Los Lian Li van por un lado y la placa y la RAM por otro. Cambiar de color obliga a entrar en dos programas.
- L-Connect 3 trae su propio OpenRGB. Cuando ve otro `OpenRGB.exe` abre el suyo encima y pisa los colores. En las pruebas llegó a dejar 18 copias abiertas.
- L-Connect y GIGABYTE Control Center se estorban por las luces de la placa.
- Si cierras L-Connect, te quedas sin control de la velocidad de los Lian Li.

Prisma lo lleva todo: las luces salen por la placa y los Lian Li las siguen por su cable ARGB, y la velocidad se la manda al hub por USB.

## Qué hace

- **Luces:** 10 animaciones (degradado, cometa, arcoíris, fuego, psycho...), cada una con sus propias combinaciones, y hasta 6 colores a tu gusto.
- **Color al encender:** se graba en la placa y la RAM, y se ve desde el botón de encendido hasta que arranca Prisma.
- **Apagar por partes:** la RAM, cada Lian Li y los demás ventiladores de la caja. Estos últimos necesitan su propio conector `D_LED`: con un divisor en el de los Lian Li, copian al primero.
- **Temperatura, consumo y uso** de CPU y gráfica.
- **Ventiladores:** automático, silencio, normal, turbo, máximo, o **tu propia curva** arrastrando los puntos de un gráfico.
- La ventana se cierra sola cuando no la usas; de fondo solo queda el motor.

![Curva de ventiladores](capturas/ventiladores.png)

## Antes de instalar: el cable y un ajuste

1. Conecta el cable **ARGB de 3 pines (5 V)** del hub Lian Li a `D_LED1` o `D_LED2` de la placa. **No uses el conector de 4 pines de 12 V** (`LED_C1`, `LED_C2`): puede quemar los LED.
2. Conecta el hub por USB, como siempre.
3. Abre L-Connect 3 una última vez y activa **MB Lighting Sync** (sincronizar con la placa) en los TL. El hub guarda ese ajuste.

¿Los Lian Li se quedaron clavados en un color tras actualizar su firmware? Apaga el PC, corta la corriente de la fuente un minuto y vuelve a encender. Reiniciar no basta.

Lo mismo puede pasarle a un módulo de RAM si varios programas de luces le escriben a la vez: deja de responder y se queda con un color fijo. Prisma lo detecta y te avisa; se arregla igual, cortando la corriente.

## Instalar

1. [Descarga el ZIP](../../archive/refs/heads/main.zip) y descomprímelo donde se vaya a quedar.
2. Doble clic en `Instalar.bat`. Baja lo que falta de los sitios oficiales y comprueba cada archivo.
3. Abre **Prisma** desde el escritorio o búscalo en el menú Inicio y acepta el permiso de administrador: hace falta para leer sensores y para las luces de la RAM.
4. Si sale un aviso amarillo, pulsa **Cerrar y usar Prisma**. Cierra L-Connect y GIGABYTE Control Center hasta el próximo reinicio.
5. En **Abrir en grande > Ajustes** puedes hacer que Prisma arranque con Windows y que los otros dos no.

Para probarlo sin tocar el hardware: `.venv\Scripts\pythonw.exe prisma.py --demo`

## Probado con

| Pieza | Luces | Velocidad |
|---|---|---|
| 3 × Lian Li UNI FAN TL, hub `0416:7372`, firmware 0.62 | Sí, por el cable ARGB | Sí, por USB |
| Gigabyte X670 AORUS ELITE AX | Sí | Sí, los *System Fan* |
| RAM RGB (ENE DRAM, 2 módulos) | Sí | |
| Radeon RX 9070 XT, Ryzen 7 9800X3D | | Temperatura, consumo y uso |

En otros equipos puede funcionar, pero nadie lo ha comprobado. En **Ventiladores > Probar ventiladores** ves en medio minuto cuáles hacen caso en el tuyo. Si lo pruebas, cuéntalo en *Issues* y adjunta `prisma.log`.

## Si algo no va

| Qué pasa | Qué hacer |
|---|---|
| Las luces no cambian y sale un aviso amarillo | L-Connect o GIGABYTE Control Center están abiertos: pulsa **Cerrar y usar Prisma** |
| La placa o la RAM cambian de color y los Lian Li no | Falta activar **MB Lighting Sync** en L-Connect, o el cable ARGB no está puesto |
| Los botones de Lian Li no apagan nada | **Ajustes > Conector de los Lian Li > Cambiar** |
| Al apagar el Lian Li 1 se apagan otros ventiladores | Comparten conector con un divisor y reciben la misma señal. Pasa los otros al `D_LED` libre y activa su interruptor en **Ajustes** |
| Un módulo de RAM o los Lian Li se quedan con un color fijo | Corta la corriente de la fuente un minuto |
| No aparecen las temperaturas | Repite `Instalar.bat` y comprueba que PawnIO está instalado |

## Desinstalar

1. En **Ajustes**, apaga *Abrir Prisma al iniciar Windows*. Si vuelves a L-Connect, activa también su arranque y pulsa **Devolver**.
2. Clic derecho en el icono > **Salir**.
3. Borra la carpeta y los accesos de Prisma del escritorio y del menú Inicio. PawnIO se quita aparte, desde las aplicaciones de Windows.

## Seguridad

- Nunca baja del 30 %. A partir de 85°, o si se pierde la temperatura de la CPU, todo va al 100 %.
- Solo toca los conectores que se llaman *System Fan*. Los de CPU y bomba siguen con la BIOS.
- Al salir, la placa recupera su control y los Lian Li quedan al 60 %.
- Funciona como administrador desde la carpeta donde lo pongas: no la dejes en un sitio donde escriban otros usuarios.
- **Epilepsia fotosensible:** Psycho parpadea rápido, sobre todo con la combinación Estrobo.
- Algunos antitrampas (Vanguard, por ejemplo) pueden bloquear la lectura de sensores. Si un juego protesta, cierra Prisma antes de jugar.

Es un proyecto personal, sin relación con Lian Li, GIGABYTE ni AMD. Úsalo bajo tu responsabilidad.

## Cómo está hecho

| Archivo | Qué hace |
|---|---|
| `prisma.py` | Icono, ajustes y arranque con Windows |
| `ventana.py`, `ui/` | Las dos ventanas, en un proceso aparte |
| `efectos.py` | Animaciones y combinaciones. Para añadir una, basta una línea |
| `motor_rgb.py` | Envía los colores a OpenRGB |
| `equipo.py` | Sensores, curvas y protocolo USB del hub TL |
| `adlx.py` | Datos de la gráfica AMD |
| `pruebas.py` | Pruebas sin hardware |

Licencia MIT. Programas y documentación de otros en [NOTICE.md](NOTICE.md).
