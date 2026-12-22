"""Prisma: luces, temperaturas y ventiladores de todo el PC, desde el icono junto al reloj.

    prisma.py            abre la ventanita (Windows pide permiso de administrador)
    prisma.py --oculto   solo el icono; así arranca con Windows
    prisma.py --demo     datos inventados, no toca el hardware

Este proceso es el motor y no tiene ventana. Las ventanas (ventana.py) son otro proceso
que nace al hacer clic en el icono y se cierra solo, para no gastar memoria de fondo.
"""
import ctypes
import json
import logging
import logging.handlers
import os
import queue
import secrets
import subprocess
import sys
import threading
from multiprocessing.connection import Listener

from efectos import CATALOGO, DE_FABRICA, EFECTOS, MAX_COLORES

AQUI = os.path.dirname(os.path.abspath(__file__))
DEMO = "--demo" in sys.argv
AJUSTES = os.path.join(AQUI, "ajustes-demo.json" if DEMO else "ajustes.json")
NOMBRE = "Prisma-demo" if DEMO else "Prisma-app"
TAREA = "Prisma"

INICIAL = {"efecto": "duo", "paletas": DE_FABRICA, "brillo": 100, "velocidad": 45,
           "apagadas": [], "conector_lianli": "D_LED2", "caja_aparte": False, "color_encendido": "#ffffff", "modo_vent": "auto", "curva": [35, 40, 45, 55, 75, 95]}
MODOS = ("auto", "silencio", "normal", "turbo", "maximo", "manual")

# Lo que se puede apagar por separado. Los Lian Li, hasta tres: es lo que alcanza el conector.
PARTES = {"ram": "RAM", "caja": "Caja", "tl1": "Lian Li 1", "tl2": "Lian Li 2", "tl3": "Lian Li 3"}

log = logging.getLogger("prisma")


def es_color(v):
    try:
        return isinstance(v, str) and len(v) == 7 and v[0] == "#" and int(v[1:], 16) >= 0
    except ValueError:
        return False


def es_numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validar(cambio):
    """Solo deja pasar valores conocidos y dentro de rango."""
    from equipo import MINIMO, TEMPS_MANUAL
    ok = {}
    for k, v in cambio.items():
        if k == "efecto" and v in EFECTOS:
            ok[k] = v
        elif k == "paletas" and isinstance(v, dict):
            ok[k] = {ef: [c.lower() for c in p] for ef, p in v.items()
                     if ef in DE_FABRICA and isinstance(p, list) and 1 <= len(p) <= MAX_COLORES
                     and all(es_color(c) for c in p)}
        elif k in ("brillo", "velocidad") and es_numero(v):
            ok[k] = int(min(100, max({"brillo": 5, "velocidad": 0}[k], v)))
        elif k == "apagadas" and isinstance(v, list):
            ok[k] = [p for p in PARTES if p in v]
        elif k == "color_encendido" and es_color(v):
            ok[k] = v.lower()
        elif k == "caja_aparte" and isinstance(v, bool):
            ok[k] = v
        elif k == "conector_lianli" and v in ("D_LED1", "D_LED2"):
            ok[k] = v
        elif k == "modo_vent" and v in MODOS:
            ok[k] = v
        elif k == "curva" and isinstance(v, list) and len(v) == len(TEMPS_MANUAL) and all(map(es_numero, v)):
            # Con más calor nunca puede ir más despacio
            curva, previo = [], MINIMO
            for x in v:
                previo = int(min(100, max(previo, x)))
                curva.append(previo)
            ok[k] = curva
    return ok


def cargar():
    estado = dict(INICIAL)
    try:
        with open(AJUSTES, encoding="utf-8") as f:
            d = json.load(f)
        if "color1" in d:      # ajustes de la primera versión: solo había dos colores
            d["paletas"] = {"fijo": [d["color1"]], "duo": [d["color1"], d.get("color2", "#0050ff")]}
        nuevo = validar(d)
        nuevo["paletas"] = {**DE_FABRICA, **nuevo.get("paletas", {})}
        estado.update(nuevo)
    except (OSError, ValueError, AttributeError):
        pass
    return estado


class Api:
    """Lo que las ventanas pueden pedir."""
    PUBLICO = ("catalogo", "estado", "muestra", "cambiar", "grabar_al_encender", "usar_prisma", "devolver_lianli",
               "probar_ventiladores", "arranque", "arranque_otros")

    def __init__(self):
        from equipo import Equipo
        from motor_rgb import MotorRGB
        self._estado = cargar()
        self._guardar_t = None
        self._fallo = None
        self._arranque = {"prisma": False, "otros": None}
        self._equipo = Equipo(lambda: self._estado, DEMO)
        self._rgb = MotorRGB(lambda: self._estado, self._equipo.temp, DEMO)

    def _iniciar(self):
        self._equipo.iniciar()
        if not DEMO:
            from equipo import proceso_vivo
            if proceso_vivo("GCC.exe", "OpenRGB.exe"):
                self._rgb.pausar("En pausa: otro programa está usando las luces")
            threading.Thread(target=self._leer_arranque, daemon=True).start()
        self._rgb.iniciar()

    def _guardar(self):
        tmp = AJUSTES + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._estado, f, indent=2)
        os.replace(tmp, AJUSTES)

    def catalogo(self):
        from equipo import CURVAS, MINIMO, TEMP_MAXIMA, TEMPS_MANUAL
        return {"efectos": [{"id": k, "nombre": n, "papeles": p, "combos": c} for k, (n, p, c) in CATALOGO.items()],
                "curvas": CURVAS, "temps": TEMPS_MANUAL, "temp_maxima": TEMP_MAXIMA, "minimo": MINIMO,
                "max_colores": MAX_COLORES, "partes": list(PARTES.items())}

    def estado(self):
        d = self._equipo.datos
        if not DEMO:
            if d["gcc"] or d["openrgb"]:
                self._rgb.pausar("En pausa: otro programa está usando las luces")
            else:
                self._rgb.reanudar()
        return {**d, "ajustes": self._estado, "demo": DEMO, "arranque": self._arranque,
                "luces": {"listo": self._rgb.listo, "mensaje": self._rgb.mensaje, "error": self._rgb.error,
                          "aviso": self._rgb.aviso, "grabado": self._rgb.grabado},
                "fallo": self._fallo}

    def muestra(self):
        return self._rgb.muestra()

    def cambiar(self, cambio):
        c = validar(cambio)
        if "paletas" in c:
            c["paletas"] = {**self._estado["paletas"], **c["paletas"]}
        self._estado = {**self._estado, **c}
        if self._guardar_t:
            self._guardar_t.cancel()
        self._guardar_t = threading.Timer(0.8, self._guardar)
        self._guardar_t.daemon = True
        self._guardar_t.start()
        return self._estado

    def grabar_al_encender(self, color):
        """Botón: el color con el que se encienden las luces antes de que arranque Prisma."""
        if not es_color(color):
            raise ValueError("color no válido")
        self._rgb.grabado = None
        self._rgb.grabar = color.lower()
        self._estado = {**self._estado, "color_encendido": color.lower()}
        self._guardar()

    def probar_ventiladores(self):
        """Botón: sube y baja los ventiladores medio minuto y mira cuáles hacen caso."""
        self._equipo.probar()

    # ---- cosas de Windows -----------------------------------------------
    def _ps(self, cmd):
        """Ejecuta un botón; si falla, la ventana enseña el motivo."""
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", "$ErrorActionPreference='Stop'; " + cmd],
                               capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=90)
            self._fallo = r.stderr.strip()[:300] if r.returncode else None
            return r.stdout.strip()
        except subprocess.TimeoutExpired:
            self._fallo = "tardó demasiado"
        finally:
            if self._fallo:
                log.warning("botón: %s", self._fallo)
        return ""

    _SERVICIOS = "$s=@(Get-Service LConnectServiceWatcher,LConnectService -ErrorAction SilentlyContinue); "
    _TAREAS = ("$t=@(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { "
               "($_.TaskPath -eq '\\LianLi\\' -and $_.TaskName -eq 'L-Connect 3') -or "
               "($_.TaskPath -eq '\\' -and $_.TaskName -eq 'GCC') }); ")

    def usar_prisma(self):
        """Botón: cierra GIGABYTE Control Center y L-Connect, solo por ahora.

        También las copias de OpenRGB que L-Connect deja abiertas (solo las suyas).
        """
        return DEMO or self._ps(
            "Stop-Process -Name GCC,GBT_DL_LIB -Force -ErrorAction SilentlyContinue; "
            + self._SERVICIOS + "$s | Where-Object Status -ne 'Stopped' | Stop-Service -Force; "
            "Stop-Process -Name 'L-Connect 3' -Force -ErrorAction SilentlyContinue; "
            "Get-CimInstance Win32_Process -Filter \"Name='OpenRGB.exe'\" | "
            "Where-Object { $_.ExecutablePath -like '*\\Lian-Li\\*' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; exit 0")

    def devolver_lianli(self):
        """Botón: vuelve a poner L-Connect a llevar la velocidad."""
        return DEMO or self._ps(
            self._SERVICIOS + "$s | Where-Object StartType -eq 'Disabled' | Set-Service -StartupType Manual; "
            "Start-Service LConnectService; Start-Service LConnectServiceWatcher; exit 0")

    def _leer_arranque(self):
        r = self._ps(self._SERVICIOS + self._TAREAS +
                     "$p=[bool](Get-ScheduledTask -TaskName '" + TAREA + "' -TaskPath '\\' -ErrorAction SilentlyContinue); "
                     "$o=if($s.Count+$t.Count -eq 0){$null}else{[bool](@($s | Where-Object StartType -eq 'Automatic').Count + "
                     "@($t | Where-Object State -ne 'Disabled').Count)}; "
                     "@{prisma=$p;otros=$o} | ConvertTo-Json -Compress; exit 0")
        try:
            self._arranque = json.loads(r)
        except ValueError:
            log.warning("no pude leer el arranque: %r", r)

    def arranque(self, si):
        """Interruptor: abrir Prisma con Windows. Una tarea programada evita el permiso en cada inicio."""
        if DEMO:
            self._arranque = {**self._arranque, "prisma": bool(si)}
            return
        if si:
            exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe").replace("'", "''")
            py = os.path.abspath(__file__).replace("'", "''")
            self._ps(f"$a=New-ScheduledTaskAction -Execute '{exe}' -Argument '\"{py}\" --oculto'; "
                     "$u=[Security.Principal.WindowsIdentity]::GetCurrent().Name; "
                     "$g=New-ScheduledTaskTrigger -AtLogOn -User $u; "
                     "$p=New-ScheduledTaskPrincipal -UserId $u -LogonType Interactive -RunLevel Highest; "
                     "$c=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
                     "-ExecutionTimeLimit ([TimeSpan]::Zero); "
                     f"Register-ScheduledTask -TaskName '{TAREA}' -Action $a -Trigger $g -Principal $p -Settings $c "
                     "-Force | Out-Null; exit 0")
        else:
            self._ps(f"Unregister-ScheduledTask -TaskName '{TAREA}' -TaskPath '\\' -Confirm:$false; exit 0")
        fallo = self._fallo
        self._leer_arranque()
        self._fallo = fallo

    def arranque_otros(self, si):
        """Interruptor: que L-Connect y GIGABYTE Control Center arranquen o no con Windows."""
        if DEMO:
            return
        tipo, tarea = ("Automatic", "Enable") if si else ("Disabled", "Disable")
        self._ps(self._SERVICIOS + self._TAREAS + f"$s | Set-Service -StartupType {tipo}; "
                 f"$t | {tarea}-ScheduledTask | Out-Null; exit 0")
        fallo = self._fallo
        self._leer_arranque()
        self._fallo = fallo

    def _cerrar(self):
        if self._guardar_t:
            self._guardar_t.cancel()
        self._guardar()
        self._rgb.parar.set()
        self._equipo.parar.set()
        self._equipo.terminado.wait(6)
        if not DEMO:
            self._rgb._soltar()


class IdIcono(ctypes.Structure):
    _fields_ = [("tam", ctypes.c_uint32), ("ventana", ctypes.c_void_p), ("id", ctypes.c_uint32),
                ("guid", ctypes.c_byte * 16)]


def sitio_icono(bandeja):
    """Rectángulo (izquierda, arriba, derecha, abajo) del icono, o de la flechita si está guardado."""
    r = (ctypes.c_long * 4)()
    i = IdIcono(ctypes.sizeof(IdIcono), getattr(bandeja, "_hwnd", None), 0)   # pystray usa el 0
    if ctypes.windll.shell32.Shell_NotifyIconGetRect(ctypes.byref(i), ctypes.byref(r)) == 0:
        return tuple(r)
    log.info("Windows no dice dónde está el icono")
    return None


class Ventanas:
    """Abre ventana.py cuando hace falta y atiende lo que pide, por una tubería con clave."""

    def __init__(self, api):
        self.api = api
        self.clave = secrets.token_bytes(32)
        self.tuberia = rf"\\.\pipe\prisma-{secrets.token_hex(8)}"
        self.ordenes = queue.Queue()
        self.proceso = None
        self.bandeja = None
        self.cerrojo = threading.Lock()
        self.oyente = Listener(self.tuberia, "AF_PIPE", authkey=self.clave)
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                c = self.oyente.accept()
            except OSError:
                return
            except Exception as e:      # clave equivocada o conexión a medias
                log.warning("conexión rechazada: %r", e)
                continue
            threading.Thread(target=self._atender, args=(c,), daemon=True).start()

    def _atender(self, c):
        try:
            while True:
                metodo, args = c.recv()
                if metodo == "esperar_orden":
                    try:
                        c.send((True, self.ordenes.get(timeout=20)))
                    except queue.Empty:
                        c.send((True, None))
                elif metodo in Api.PUBLICO:
                    try:
                        c.send((True, getattr(self.api, metodo)(*args)))
                    except Exception as e:
                        log.exception("pidiendo %s", metodo)
                        c.send((False, str(e)))
                else:
                    c.send((False, "no existe"))
        except (EOFError, OSError):
            pass
        finally:
            c.close()

    def abrir(self, cual):
        donde = sitio_icono(self.bandeja)
        with self.cerrojo:
            if not self.proceso or self.proceso.poll() is not None:
                self.ordenes = queue.Queue()
                entorno = {**os.environ, "PRISMA_TUBERIA": self.tuberia, "PRISMA_CLAVE": self.clave.hex()}
                self.proceso = subprocess.Popen([sys.executable, os.path.join(AQUI, "ventana.py")],
                                                env=entorno, cwd=AQUI)
            # Windows solo deja pasar delante a quien el usuario acaba de tocar: se lo cedemos
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
            self.ordenes.put((cual, donde))

    def cerrar(self):
        if self.proceso and self.proceso.poll() is None:
            self.ordenes.put(("salir", None))
            try:
                self.proceso.wait(4)
            except subprocess.TimeoutExpired:
                self.proceso.kill()
        self.oyente.close()


def icono():
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, c in enumerate(("#ff4d6d", "#ffb703", "#3ddc97", "#22b8ff", "#5b5bff", "#c04dff")):
        d.arc((6, 6, 58, 58), i * 60 - 90, i * 60 - 32, fill=c, width=11)
    return im


def main():
    if not DEMO and not ctypes.windll.shell32.IsUserAnAdmin():
        # Los sensores y la RAM necesitan administrador: Windows lo pregunta a la vista
        args = " ".join([f'"{os.path.abspath(__file__)}"', *sys.argv[1:]])
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, AQUI, 1)
        return
    # Coordenadas reales de la pantalla, no las reducidas por la escala de Windows
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateEventW.restype = k32.CreateMutexW.restype = ctypes.c_void_p
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.SetEvent.argtypes = [ctypes.c_void_p]
    aviso = k32.CreateEventW(None, False, False, NOMBRE + "-mostrar")
    k32.CreateMutexW(None, False, NOMBRE)
    if ctypes.get_last_error() == 183:   # ya está abierta: que enseñe su ventanita
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        k32.SetEvent(aviso)
        return

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        handlers=[logging.handlers.RotatingFileHandler(
                            os.path.join(AQUI, "prisma-demo.log" if DEMO else "prisma.log"),
                            maxBytes=500_000, backupCount=1, encoding="utf-8")])
    import pystray
    api = Api()
    ventanas = Ventanas(api)

    def escuchar():
        while True:
            if k32.WaitForSingleObject(aviso, 0xFFFFFFFF) == 0:
                ventanas.abrir("mini")

    def empezar(icon):
        icon.visible = True
        api._iniciar()
        threading.Thread(target=escuchar, daemon=True).start()
        if "--oculto" not in sys.argv:
            ventanas.abrir("mini")

    bandeja = pystray.Icon("Prisma", icono(), "Prisma", pystray.Menu(
        pystray.MenuItem("Abrir", lambda *_: ventanas.abrir("mini"), default=True),
        pystray.MenuItem("Abrir en grande", lambda *_: ventanas.abrir("grande")),
        pystray.MenuItem("Apagar luces", lambda *_: api.cambiar({"efecto": "apagado"})),
        pystray.MenuItem("Salir", lambda icon, _: icon.stop())))
    ventanas.bandeja = bandeja
    try:
        bandeja.run(empezar)
    finally:
        ventanas.cerrar()
        api._cerrar()


if __name__ == "__main__":
    main()
