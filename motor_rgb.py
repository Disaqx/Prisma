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
FPS = 30
FPS_RAM = 10             # la RAM va por SMBus, que es lento


def tipo(d):
    """Nombre del tipo. Ojo: str() de un IntEnum da "1", no "DRAM", desde Python 3.11."""
    return getattr(d.type, "name", str(d.type)).upper()


class MotorRGB:
    ESPERA, PAUSA = 40, 1.5

    def __init__(self, estado, leer_temp, demo=False):
        self.estado = estado          # dict compartido; se reemplaza entero al cambiar
        self.leer_temp = leer_temp
        self.demo = demo
        self.dib = Dibujante()
        self.proceso = None
        self.cliente = None
        self.equipos = []
        self.mensaje = "Iniciando luces..."
        self.listo = demo
        self.error = None
        self.parar = threading.Event()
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
        for d in cli.devices:
            for z in d.zones:
                if z.name.upper().startswith("D_LED") and len(z.leds) != LEDS_POR_CONECTOR:
                    try:
                        z.resize(LEDS_POR_CONECTOR)
                    except Exception as e:
                        log.warning("no pude ajustar %s: %s", z.name, e)
        time.sleep(0.5)
        cli.update()
        self.equipos = []
        for d in cli.devices:
            if tipo(d) not in ("DRAM", "MOTHERBOARD"):
                continue  # ratón, teclado, etc. se quedan como estén
            modos = [m.name.lower() for m in d.modes]
            self._modo_directo(d)
            self.equipos.append(d)
            log.info("luces: %s (%s) zonas=%s modos=%s", d.name, tipo(d),
                     [(z.name, len(z.leds)) for z in d.zones], modos)
        self.cliente = cli
        self.listo = True
        self.mensaje = ", ".join(d.name for d in self.equipos)

    @staticmethod
    def _modo_directo(d):
        modos = [m.name.lower() for m in d.modes]
        for m in ("direct", "custom", "static"):
            if m in modos:
                d.set_mode(m)
                return

    def _soltar(self):
        self.listo = False
        self.equipos = []
        if self.cliente:
            try:
                self.cliente.disconnect()
            except Exception:
                pass
            self.cliente = None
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
        ultimo, ram_t, repaso = {}, 0.0, 0.0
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
                continue
            ini = time.monotonic()
            t, est = ini - self.t0, self.estado()
            toca_ram = ini - ram_t >= 1.0 / FPS_RAM
            try:
                if ini >= repaso:
                    # Una orden perdida por SMBus dejaba un módulo de RAM con su color anterior
                    # (verde): se le repite el modo a los 3 s y luego cada minuto.
                    repaso = ini + 60
                    for i, d in enumerate(self.equipos):
                        if tipo(d) == "DRAM":
                            self._modo_directo(d)
                            ultimo.pop(i, None)
                for i, d in enumerate(self.equipos):
                    if tipo(d) == "DRAM":
                        if not toca_ram:
                            continue
                        partes = [self.dib.cuadro(len(d.leds), t, est, self.leer_temp(), i)]
                    else:
                        partes = [self.dib.cuadro(len(z.leds), t, est, self.leer_temp(), (i, j))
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
                self._soltar()
                self.parar.wait(3)
                continue
            self.parar.wait(max(0.002, 1.0 / FPS - (time.monotonic() - ini)))
        self._soltar()

    def muestra(self, n=26):
        """Cuadro para el dibujo de la ventana: el mismo cálculo que va al PC."""
        c = self.dib.cuadro(n, time.monotonic() - self.t0, self.estado(), self.leer_temp(), "ui")
        return ["#%02x%02x%02x" % tuple(int(v) for v in x) for x in c]
