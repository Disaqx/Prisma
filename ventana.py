"""Las ventanas de Prisma: la pequeña junto al reloj y la completa.

La abre prisma.py; sola no hace nada. Si pasan 2 minutos sin ventanas a la vista, se
cierra y libera toda su memoria: las luces y los ventiladores los lleva el otro proceso.
"""
import ctypes
import os
import threading
import time
from ctypes import wintypes as w
from multiprocessing.connection import Client

import webview

AQUI = os.path.dirname(os.path.abspath(__file__))
OCIO = 120
ANCHO, ALTO = 372, 732
u32 = ctypes.WinDLL("user32")      # copia propia: windll.user32 la comparte pywebview
u32.MonitorFromPoint.restype = ctypes.c_void_p
u32.MonitorFromPoint.argtypes = [w.POINT, ctypes.c_uint32]
u32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
u32.SetWindowPos.argtypes = [w.HWND, w.HWND, *[ctypes.c_int] * 4, ctypes.c_uint]
u32.FindWindowW.restype = w.HWND


def conectar():
    return Client(os.environ["PRISMA_TUBERIA"], "AF_PIPE", authkey=bytes.fromhex(os.environ["PRISMA_CLAVE"]))


class Puente:
    """Pasa al motor lo que piden los botones."""

    def __init__(self):
        self._c = conectar()
        self._l = threading.Lock()
        self._v = None

    def _pedir(self, metodo, *args):
        with self._l:
            self._c.send((metodo, args))
            bien, r = self._c.recv()
        if not bien:
            raise RuntimeError(r)
        return r

    def _largo(self, metodo, *args):
        # Con conexión propia: puede tardar y no debe congelar la ventana
        with conectar() as c:
            c.send((metodo, args))
            return c.recv()[1]

    def catalogo(self): return self._pedir("catalogo")
    def estado(self): return self._pedir("estado")
    def muestra(self): return self._pedir("muestra")
    def cambiar(self, cambio): return self._pedir("cambiar", cambio)
    def probar_ventiladores(self): return self._pedir("probar_ventiladores")
    def grabar_al_encender(self, color): return self._pedir("grabar_al_encender", color)
    def usar_prisma(self): return self._largo("usar_prisma")
    def devolver_lianli(self): return self._largo("devolver_lianli")
    def arranque(self, si): return self._largo("arranque", si)
    def arranque_otros(self, si): return self._largo("arranque_otros", si)
    def abrir_grande(self): self._v.grande_()
    def cerrar_mini(self): self._v.ocultar()


class Rect(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]


class Monitor(ctypes.Structure):
    _fields_ = [("tam", ctypes.c_uint32), ("todo", Rect), ("util", Rect), ("marcas", ctypes.c_uint32)]


def sitio(icono, ancho, alto):
    """Esquina de la ventanita: encima del icono, o a su izquierda si encima no cabe."""
    barra = Rect()
    h = u32.FindWindowW("Shell_TrayWnd", None)
    u32.GetWindowRect(w.HWND(h), ctypes.byref(barra))
    l, t, r, b = icono or (barra.r - 60, barra.t, barra.r - 10, barra.b)
    m = Monitor()
    m.tam = ctypes.sizeof(m)
    u32.GetMonitorInfoW(u32.MonitorFromPoint(w.POINT((l + r) // 2, (t + b) // 2), 2), ctypes.byref(m))
    return encajar((l, t, r, b), (m.util.l, m.util.t, m.util.r, m.util.b), ancho, alto)


def encajar(icono, zona, ancho, alto, aire=10):
    l, t, r, _ = icono
    x = max(zona[0] + aire, min((l + r) // 2 - ancho // 2, zona[2] - ancho - aire))
    y = min(t, zona[3]) - aire - alto
    if y < zona[1] + aire:
        y = zona[1] + aire
        x = max(zona[0] + aire, l - ancho - aire)
    return x, y


class Ventanas:
    def __init__(self, puente):
        self.p = puente
        puente._v = self
        self.visible = False
        self.puesta = None
        self.oculta_en = self.ultimo_uso = time.monotonic()
        self.cargada = threading.Event()
        self.mini = webview.create_window(
            "Prisma mini", os.path.join(AQUI, "ui", "mini.html"), js_api=puente, width=ANCHO, height=ALTO,
            frameless=True, easy_drag=False, on_top=True, hidden=True, resizable=False, background_color="#12151b")
        self.mini.events.loaded += self._preparar
        self.grande = None

    def _preparar(self, *_):
        self.h = self.mini.native.Handle.ToInt64()
        estilo = u32.GetWindowLongW(w.HWND(self.h), -20)
        u32.SetWindowLongW(w.HWND(self.h), -20, (estilo | 0x80) & ~0x40000)      # sin botón en la barra
        ctypes.windll.dwmapi.DwmSetWindowAttribute(w.HWND(self.h), 33, ctypes.byref(ctypes.c_int(2)), 4)
        self.mini.native.Deactivate += lambda *_: self._clic_fuera()
        self.cargada.set()

    def mostrar(self, icono):
        if not self.cargada.wait(15):
            return
        # Al pulsar el icono con ella abierta, el clic ya la ha cerrado: no reabrirla
        if self.visible or time.monotonic() - self.oculta_en < 0.35:
            self.ocultar()
            return
        r, h = Rect(), w.HWND(self.h)
        u32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        u32.GetWindowRect(h, ctypes.byref(r))
        u32.SetWindowPos(h, None, *sitio(icono, r.r - r.l, r.b - r.t), 0, 0, 0x1 | 0x4 | 0x10)
        self.puesta = self._esquina()
        self.visible = True
        self.mini.show()
        u32.SetForegroundWindow(h)
        self.mini.evaluate_js("verse(true)")

    def _esquina(self):
        r = Rect()
        u32.GetWindowRect(w.HWND(self.h), ctypes.byref(r))
        return r.l, r.t

    def _clic_fuera(self):
        # Si se ha arrastrado a otro sitio es para tenerla a la vista: se queda
        if self._esquina() == self.puesta:
            self.ocultar()

    def ocultar(self):
        if not self.visible:
            return
        self.visible = False
        self.oculta_en = self.ultimo_uso = time.monotonic()
        self.mini.hide()
        threading.Thread(target=lambda: self.mini.evaluate_js("verse(false)"), daemon=True).start()

    def grande_(self):
        self.ocultar()
        if self.grande:
            self.grande.restore()
            u32.SetForegroundWindow(w.HWND(self.grande.native.Handle.ToInt64()))
            return
        self.grande = webview.create_window(
            "Prisma", os.path.join(AQUI, "ui", "index.html"), js_api=self.p, width=1140,
            height=min(890, webview.screens[0].height - 80), min_size=(900, 640), background_color="#0e1014")

        def cerrada(*_):
            self.grande, self.ultimo_uso = None, time.monotonic()
        self.grande.events.closed += cerrada

        def con_icono(*_):
            from System import Action
            from System.Drawing import Icon
            f = self.grande and self.grande.native
            if f:
                # Desde el hilo de la ventana: ponerlo desde otro la dejaba colgada, porque
                # pythonnet no suelta Python mientras asigna una propiedad
                f.BeginInvoke(Action(lambda: setattr(f, "Icon", Icon(os.path.join(AQUI, "prisma.ico")))))
        self.grande.events.loaded += con_icono

    def escuchar(self):
        try:
            with conectar() as c:
                while True:
                    c.send(("esperar_orden", ()))
                    orden = c.recv()[1]
                    if orden:
                        self.ultimo_uso = time.monotonic()
                        if orden[0] == "salir":
                            break
                        self.mostrar(orden[1]) if orden[0] == "mini" else self.grande_()
                    elif not self.visible and not self.grande and time.monotonic() - self.ultimo_uso > OCIO:
                        break
        except (EOFError, OSError):
            pass               # el motor se cerró
        for v in list(webview.windows):
            v.destroy()


def main():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Prisma.App")
    v = Ventanas(Puente())
    webview.start(v.escuchar, icon=os.path.join(AQUI, "prisma.ico"))


if __name__ == "__main__":
    main()
