"""Envía los efectos a todas las luces del PC mediante OpenRGB (servidor oculto).

Los Lian Li no se tocan aquí: siguen a la placa por su cable ARGB.
"""
import logging
import os
import subprocess
import threading
import time

import numpy as np

from efectos import Dibujante

log = logging.getLogger("rgb")

AQUI = os.path.dirname(os.path.abspath(__file__))
PUERTO = 6743            # distinto al 6742 que usa L-Connect, para no chocar
LEDS_POR_CONECTOR = 80   # con 20 solo encendía un Lian Li; con 80, los tres
LEDS_LIANLI = 26         # cada ventilador TL; en el cable van uno detrás de otro
FPS = 30
FPS_RAM = 10             # la RAM va por SMBus, que es lento
DORMIDO = 8              # segundos sin dar una vuelta: el PC estuvo suspendido


def tipo(d):
    """Nombre del tipo. Ojo: str() de un IntEnum da "1", no "DRAM", desde Python 3.11."""
    return getattr(d.type, "name", str(d.type)).upper()


def modulos_ram():
    """Cuántos módulos de RAM hay, si son todos iguales (o todos tienen luz o ninguno); si no, 0."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-CimInstance Win32_PhysicalMemory).PartNumber"], capture_output=True,
                           text=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=20).stdout.split("\n")
    except (OSError, subprocess.TimeoutExpired):
        return 0
    m = [x.strip() for x in r if x.strip()]
    return len(m) if len(set(m)) == 1 else 0


def sin_repetir(equipos):
    """OpenRGB a veces enseña dos veces el mismo módulo: se distinguen por su dirección."""
    vistos, unicos = set(), []
    for d in equipos:
        sitio = getattr(getattr(d, "metadata", None), "location", None)
        if tipo(d) == "DRAM" and sitio and sitio in vistos:
            continue
        vistos.add(sitio)
        unicos.append(d)
    return unicos


def apagar(c, aparato, zona, apagadas, conector="D_LED2"):
    """Pone a negro lo que el usuario ha apagado. Cambia c y lo devuelve."""
    if aparato == "DRAM":
        if "ram" in apagadas:
            c[:] = 0
    elif zona.upper().startswith("D_LED") and zona.upper() != conector:
        if "caja" in apagadas:      # el conector donde no están los Lian Li
            c[:] = 0
    elif zona.upper().startswith("D_LED"):
        for i in range(0, len(c), LEDS_LIANLI):
            if f"tl{i // LEDS_LIANLI + 1}" in apagadas:
                c[i:i + LEDS_LIANLI] = 0
    return c


class MotorRGB:
    ESPERA, PAUSA = 40, 1.5
    REINTENTOS_RAM = 2

    def __init__(self, estado, leer_temp, demo=False):
        self.estado = estado          # dict compartido; se reemplaza entero al cambiar
        self.leer_temp = leer_temp
        self.demo = demo
        self.dib = Dibujante()
        self.proceso = None
        self.cliente = None
        self._preparado = object()   # el motor cuyas luces ya están en modo directo
        self.equipos = []
        self.mensaje = "Iniciando luces..."
        self.listo = demo
        self.error = None
        self.aviso = None
        self._ram = None          # módulos que debería haber
        self._intentos_ram = 0
        self.parar = threading.Event()
        self.grabar = None           # color que se pide grabar en el hardware
        self.grabado = None          # cómo fue la última vez, para la ventana
        self.pausado = False
        self.t0 = time.monotonic()

    # ---- conexión -------------------------------------------------------
    def iniciar(self):
        if not self.demo:
            threading.Thread(target=self._bucle, daemon=True).start()

    def _arrancar_servidor(self):
        if self.proceso and self.proceso.poll() is None:
            return
        # Es OpenRGB con otro nombre: L-Connect vigila "OpenRGB.exe" y, al ver uno
        # ajeno, abre el suyo y pisa los colores.
        exe = os.path.join(AQUI, "motor", "PrismaLuces.exe")
        conf = os.path.join(AQUI, "motor-config")
        os.makedirs(conf, exist_ok=True)
        self.proceso = subprocess.Popen(
            [exe, "--server", "--server-host", "127.0.0.1", "--server-port", str(PUERTO),
             "--noautoconnect", "--config", conf],
            cwd=os.path.dirname(exe), creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _conectar(self):
        from openrgb import OpenRGBClient
        self._arrancar_servidor()
        limite = time.monotonic() + self.ESPERA
        while True:
            if self.parar.is_set() or self.pausado:
                return
            vistos = set()
            try:
                cli = OpenRGBClient("127.0.0.1", PUERTO, "Prisma")
                vistos = {tipo(d) for d in cli.devices}
                # La RAM aparece antes que la placa: hay que esperar a las dos
                if {"DRAM", "MOTHERBOARD"} <= vistos:
                    break
                if vistos & {"DRAM", "MOTHERBOARD"} and time.monotonic() > limite:
                    log.warning("solo aparecieron: %s", vistos)
                    break
                cli.disconnect()
            except Exception as e:  # el servidor tarda en detectar el hardware
                log.debug("esperando OpenRGB: %s", e)
            if time.monotonic() > limite:
                raise RuntimeError(f"no aparecieron la placa ni la RAM (vistos: {vistos or 'nada'})")
            time.sleep(self.PAUSA)
        # Al volver a un motor ya preparado no se toca el modo: hacerlo provoca un destello
        nuevo = self._preparado is not self.proceso
        for d in cli.devices if nuevo else ():
            for z in d.zones:
                if z.name.upper().startswith("D_LED") and len(z.leds) != LEDS_POR_CONECTOR:
                    try:
                        z.resize(LEDS_POR_CONECTOR)
                    except Exception as e:
                        log.warning("no pude ajustar %s: %s", z.name, e)
        time.sleep(0.5)
        cli.update()
        self.equipos = []
        for d in sin_repetir(cli.devices):
            if tipo(d) not in ("DRAM", "MOTHERBOARD"):
                continue  # ratón, teclado, etc. se quedan como estén
            modos = [m.name.lower() for m in d.modes]
            if nuevo:
                self._modo_directo(d)
            self.equipos.append(d)
            log.info("luces: %s (%s) en %s zonas=%s modos=%s", d.name, tipo(d),
                     getattr(getattr(d, "metadata", None), "location", "?"),
                     [(z.name, len(z.leds)) for z in d.zones], modos)
        self.cliente = cli
        self._preparado = self.proceso
        self.listo = True
        self.mensaje = ", ".join(d.name for d in self.equipos)
        self._revisar_ram()

    def _revisar_ram(self):
        """Si falta un módulo, vuelve a buscar un par de veces y, si sigue sin salir, lo dice."""
        if self._ram is None:
            self._ram = modulos_ram()
        hay = sum(tipo(d) == "DRAM" for d in self.equipos)
        self.aviso = None
        if not 0 < hay < self._ram:
            return
        log.warning("RAM: %s de %s módulos responden (intento %s)", hay, self._ram, self._intentos_ram)
        if self._intentos_ram < self.REINTENTOS_RAM:
            self._intentos_ram += 1
            self._soltar()
            self.mensaje = "Buscando el módulo de RAM que falta..."
            self.parar.wait(self.PAUSA)
        else:
            self.aviso = (f"Solo responden {hay} de {self._ram} módulos de RAM; el otro se queda con su color. "
                          "Apaga el PC, corta la corriente de la fuente un minuto y enciéndelo. Reiniciar no basta.")

    @staticmethod
    def _modo_directo(d):
        modos = [m.name.lower() for m in d.modes]
        for m in ("direct", "custom", "static"):
            if m in modos:
                d.set_mode(m)
                return

    @staticmethod
    def _repetir_modo(d):
        """Repite el modo sin esperar respuesta. set_mode() la espera y, si se pierde, la
        librería da la conexión por muerta."""
        from openrgb.utils import PacketType
        datos = d.modes[d.active_mode].pack(d.comms._protocol_version)
        d.comms.send_header(d.id, PacketType.RGBCONTROLLER_UPDATEMODE, len(datos))
        d.comms.send_data(datos)

    def _grabar_al_encender(self, color):
        """Graba un color fijo en la placa y la RAM, que lo muestran al encender (antes de
        Windows), y les devuelve el modo directo. Los Lian Li copian a la placa."""
        from openrgb.utils import ModeColors, RGBColor
        c = RGBColor(*(int(color[i:i + 2], 16) for i in (1, 3, 5)))
        bien, mal = [], []
        for d in self.equipos:
            try:
                modo = next(m for m in d.modes if m.name.lower() == "static")
                if modo.color_mode == ModeColors.MODE_SPECIFIC:
                    modo.colors = [c] * max(1, modo.colors_min or 1)
                if getattr(modo, "brightness_max", None) is not None:
                    modo.brightness = modo.brightness_max
                d.set_mode(modo, save=True)
                if modo.color_mode == ModeColors.PER_LED:
                    d.set_colors([c] * len(d.leds), fast=True)
                bien.append(d.name)
            except Exception as e:
                log.warning("no pude grabar %s: %r", d.name, e)
                mal.append(d.name)
        time.sleep(1.5)   # que el hardware termine de guardarlo
        for d in self.equipos:
            self._modo_directo(d)
        log.info("color al encender %s grabado en %s; fallaron %s", color, bien, mal)
        return bien, mal

    def _soltar(self, motor=True):
        """motor=False: solo suelta la conexión. Reiniciar el motor hace destellar todo el PC."""
        self.listo = False
        self.equipos = []
        if self.cliente:
            try:
                self.cliente.disconnect()
            except Exception:
                pass
            self.cliente = None
        if not motor:
            return
        if self.proceso and self.proceso.poll() is None:
            self.proceso.terminate()   # solo el OpenRGB que abrió Prisma
            try:
                self.proceso.wait(5)
            except subprocess.TimeoutExpired:
                self.proceso.kill()
        self.proceso = None

    def pausar(self, motivo):
        self.pausado, self.mensaje = True, motivo

    def reanudar(self):
        if self.pausado:
            self.error = None
            self.pausado, self.mensaje = False, "Conectando luces..."

    # ---- dibujo ---------------------------------------------------------
    def _bucle(self):
        from openrgb.utils import RGBColor
        ultimo, ram_t, repaso, corte = {}, 0.0, time.monotonic() + 3, -1e9
        reloj = None
        while not self.parar.is_set():
            if self.pausado:
                if self.cliente or self.proceso:
                    self._soltar()
                time.sleep(0.5)
                continue
            if not self.cliente:
                ultimo, repaso = {}, time.monotonic() + 3
                try:
                    self._conectar()
                    if self.cliente:
                        self.error = None
                except Exception as e:
                    log.exception("sin luces")
                    self.mensaje = self.error = f"Sin luces: {e}"
                    self._soltar()
                    self.parar.wait(8)
                reloj = time.time()      # conectar tarda: no cuenta como suspensión
                continue
            # Al despertar de la suspensión la placa y la RAM vuelven a su arcoíris de fábrica
            # y no aceptan colores: hay que empezar de cero, como al abrir Prisma
            antes, reloj = reloj, time.time()
            if antes is not None and reloj - antes > DORMIDO:
                log.info("el PC despertó tras %.0f s: vuelvo a preparar las luces", reloj - antes)
                self.mensaje = "Preparando las luces tras la suspensión..."
                self._soltar()
                continue
            if self.grabar:
                color, self.grabar = self.grabar, None
                try:
                    bien, mal = self._grabar_al_encender(color)
                    self.grabado = {"color": color, "bien": len(bien), "mal": mal}
                except Exception as e:
                    log.exception("grabando el color al encender")
                    self.grabado = {"color": color, "bien": 0, "mal": [str(e)]}
                    self._soltar(motor=False)
                    continue
                ultimo = {}
            ini = time.monotonic()
            t, est = ini - self.t0, self.estado()
            fuera = est.get("apagadas", ())
            toca_ram = ini - ram_t >= 1.0 / FPS_RAM
            try:
                if ini >= repaso:
                    # Una orden perdida por SMBus dejaba un módulo de RAM con su color anterior
                    # (verde): se le repite el modo a los 3 s y luego cada minuto.
                    repaso = ini + 60
                    for i, d in enumerate(self.equipos):
                        if tipo(d) == "DRAM":
                            self._repetir_modo(d)
                            ultimo.pop(i, None)
                for i, d in enumerate(self.equipos):
                    if tipo(d) == "DRAM":
                        if not toca_ram:
                            continue
                        partes = [apagar(self.dib.cuadro(len(d.leds), t, est, self.leer_temp(), i), "DRAM", "", fuera)]
                    else:
                        partes = [apagar(self.dib.cuadro(len(z.leds), t, est, self.leer_temp(), (i, j)), tipo(d), z.name, fuera,
                                         est["conector_lianli"])
                                  for j, z in enumerate(d.zones) if len(z.leds)]
                    if not partes:
                        continue
                    c = np.concatenate(partes)
                    previo = ultimo.get(i)
                    # Un color fijo no se repite 30 veces por segundo
                    if previo is not None and np.array_equal(previo[0], c) and ini - previo[1] < (2 if tipo(d) == "DRAM" else 5):
                        continue
                    d.set_colors([RGBColor(int(r), int(g), int(b)) for r, g, b in c], fast=True)
                    ultimo[i] = (c, ini)
                if toca_ram:
                    ram_t = ini
            except Exception as e:
                log.exception("se cortó la conexión con las luces")
                self.mensaje = f"Reconectando luces: {e}"
                # Primero solo se reconecta; si vuelve a fallar enseguida, se reinicia el motor
                seguidos, corte = time.monotonic() - corte < 60, time.monotonic()
                self._soltar(motor=seguidos)
                self.parar.wait(3 if seguidos else 0.2)
                continue
            self.parar.wait(max(0.002, 1.0 / FPS - (time.monotonic() - ini)))
        self._soltar()

    def muestra(self, n=26):
        """Cuadro para el dibujo de la ventana: el mismo cálculo que va al PC."""
        c = self.dib.cuadro(n, time.monotonic() - self.t0, self.estado(), self.leer_temp(), "ui")
        return ["#%02x%02x%02x" % tuple(int(v) for v in x) for x in c]
