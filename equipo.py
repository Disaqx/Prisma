"""Temperaturas, watts y velocidad de todos los ventiladores.

Seguros de la velocidad:
  * nunca por debajo de MINIMO %
  * a partir de TEMP_MAXIMA, o si se pierde la temperatura, todo al 100 %
  * al cerrar, la placa recupera su control y los Lian Li quedan en un % seguro
  * solo se tocan los "System Fan"; CPU_FAN, CPU_OPT y bombas siguen con la BIOS
"""
import ctypes
import logging
import math
import os
import subprocess
import sys
import threading
import time

log = logging.getLogger("equipo")

AQUI = os.path.dirname(os.path.abspath(__file__))
MINIMO = 30
SEGURO = 60
TEMP_MAXIMA = 85
NO_TOCAR = ("cpu", "pump", "opt", "aio")


def es_de_caja(nombre):
    """Solo lo que se llama claramente "System Fan"; un "Fan #1" a secas podría ser la CPU."""
    n = nombre.lower()
    return "system" in n and not any(p in n for p in NO_TOCAR)


# Curva del modo manual: un % para cada una de estas temperaturas, y 100 % en TEMP_MAXIMA
TEMPS_MANUAL = (30, 40, 50, 60, 70, 80)

# temperatura -> % (entre puntos va en línea recta)
CURVAS = {
    "silencio": [(0, 30), (50, 30), (65, 45), (75, 65), (85, 100)],
    "normal": [(0, 35), (45, 40), (60, 55), (72, 75), (82, 100)],
    "turbo": [(0, 55), (45, 60), (60, 80), (72, 100)],
}


def segun_curva(curva, t):
    for (t0, v0), (t1, v1) in zip(curva, curva[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * max(0, t - t0) / (t1 - t0)
    return curva[-1][1]


def curva_manual(valores):
    return [*zip(TEMPS_MANUAL, valores), (TEMP_MAXIMA, 100)]


def objetivo(modo, manual, temp):
    """% que toca ahora. Sin temperatura fiable: al máximo."""
    if temp is None or temp >= TEMP_MAXIMA:
        return 100
    if modo == "maximo":
        return 100
    if modo == "manual":
        curva = curva_manual(manual)
    else:
        curva = CURVAS.get(modo, CURVAS["normal"])
    return int(round(min(100, max(MINIMO, segun_curva(curva, temp)))))


def memoria_pc():
    """RAM en uso. Se pide a Windows: LibreHardwareMonitor leería los módulos por SMBus,
    el mismo cable por el que van las luces de la RAM, y se estorban."""
    class E(ctypes.Structure):
        _fields_ = [("tam", ctypes.c_uint32), ("carga", ctypes.c_uint32)] + [
            (x, ctypes.c_uint64) for x in ("total", "libre", "c", "d", "e", "f", "g")]
    e = E()
    e.tam = ctypes.sizeof(e)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
    return {"carga": e.carga, "usada": (e.total - e.libre) / 2**30}


def memoria_mb():
    """Memoria que ocupa Prisma, para vigilarla en el registro."""
    class M(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("fallos", ctypes.c_uint32)] + [
            (x, ctypes.c_size_t) for x in ("pico", "uso", "a", "b", "c", "d", "e", "f")]
    k, m = ctypes.WinDLL("kernel32"), M()
    m.cb = ctypes.sizeof(m)
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
    k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(m), m.cb)
    return round(m.uso / 1e6)


def proceso_vivo(*nombres):
    try:
        s = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=10).stdout.lower()
    except Exception:
        return False
    return any(f'"{n.lower()}"' in s for n in nombres)


class HubTL:
    """Hub Lian Li TL (USB 0416:7372). Paquete: 01, orden, 0, 0, 0, largo, datos..."""
    LEER, VELOCIDAD, SEGUIR_PLACA = 0xA1, 0xAA, 0xB1

    def __init__(self):
        self.dev = None
        self.vent = []   # (puerto, ventilador, rpm)

    @staticmethod
    def paquete(orden, datos=()):
        return bytes([1, orden, 0, 0, 0, len(datos), *datos]).ljust(64, b"\0")

    @staticmethod
    def interpretar(r):
        if len(r) < 6 or r[0] != 1 or r[1] != HubTL.LEER:
            return None
        out = []
        for o in range(6, min(6 + (r[5] // 3) * 3, len(r) - 2), 3):
            if r[o] & 0x80:
                out.append(((r[o] >> 4) & 3, r[o] & 15, r[o + 1] << 8 | r[o + 2]))
        return out

    def abrir(self):
        import hid
        for d in hid.enumerate(0x0416, 0x7372):
            # la de control es la FF1B; otra interfaz se presenta como teclado
            if d["usage_page"] != 0xFF1B and d["interface_number"] != 2:
                continue
            dev = hid.device()
            dev.open_path(d["path"])
            self.dev = dev
            return True
        return False

    def cerrar(self):
        if self.dev:
            try:
                self.dev.close()
            except Exception:
                pass
        self.dev = None

    def _vaciar(self):
        for _ in range(16):
            if not self.dev.read(64, 1):
                return

    def leer(self):
        self._vaciar()
        self.dev.write(self.paquete(self.LEER))
        for _ in range(8):
            r = self.dev.read(64, 120)
            if not r:
                break
            v = self.interpretar(r)
            if v is not None:
                self.vent = v
                return v
        return None

    def velocidad(self, pct):
        for p, f, _ in self.vent:
            self.dev.write(self.paquete(self.VELOCIDAD, [p << 4 | f, int(pct)]))
            self.dev.read(64, 100)

    def soltar_de_placa(self):
        for p, f, _ in self.vent:
            self.dev.write(self.paquete(self.SEGUIR_PLACA, [p << 4 | f]))
            self.dev.read(64, 100)


class Equipo:
    def __init__(self, estado, demo=False):
        self.estado = estado
        self.demo = demo
        self.parar = threading.Event()
        self.terminado = threading.Event()
        self.pc = None
        self.hub = HubTL()
        self.datos = {"cpu": {}, "gpu": {}, "ram": {}, "ventiladores": [], "objetivo": None,
                      "lconnect": False, "gcc": False, "openrgb": False, "error": None, "aviso": None, "prueba": None}
        self._tomados = {}
        self._amd = None
        self._suave = None
        self._prueba = None
        self._obedece = {}
        self._hub_nuestro = False
        self._ult_pct, self._ult_envio = None, 0
        self._temp, self._temp_t = None, 0

    def temp(self):
        """Temperatura más alta de CPU/GPU; None si tiene más de 10 s."""
        return self._temp if time.monotonic() - self._temp_t < 10 else None

    def temp_suave(self):
        """Sube enseguida y baja despacio, para que los ventiladores no vayan a tirones."""
        t = self.temp()
        if t is None or t >= TEMP_MAXIMA or self._suave is None:
            self._suave = t
        else:
            self._suave += (t - self._suave) * (0.35 if t > self._suave else 0.06)
        return self._suave

    # ---- prueba de ventiladores -----------------------------------------
    FASES = ((100, 14), (35, 14))   # %, segundos

    def probar(self):
        if not self._prueba:
            self._obedece = {}
            self._prueba = {"fase": 0, "desde": time.monotonic(), "rpm": []}

    def _paso_prueba(self, vent):
        """% que pide la prueba en curso; None si no hay. Compara las RPM arriba y abajo."""
        p = self._prueba
        if not p:
            return None
        t = self.temp()
        if t is None or t >= TEMP_MAXIMA - 5:
            self._prueba = None
            self.datos = {**self.datos, "prueba": {"texto": "Prueba cancelada: temperatura alta o sin lectura"}}
            return None
        pct, dura = self.FASES[p["fase"]]
        if time.monotonic() - p["desde"] >= dura:
            p["rpm"].append({v["nombre"]: v["rpm"] for v in vent if v["rpm"]})
            p["fase"] += 1
            p["desde"] = time.monotonic()
            if p["fase"] == len(self.FASES):
                alto, bajo = p["rpm"]
                self._obedece = {n: (alto[n] - bajo.get(n, 0)) / alto[n] > 0.12 for n in alto}
                log.info("prueba de ventiladores: alto=%s bajo=%s obedece=%s", alto, bajo, self._obedece)
                self._prueba = None
                self.datos = {**self.datos, "prueba": {"texto": None, "alto": alto, "bajo": bajo,
                                                       "obedece": self._obedece}}
                return None
            pct = self.FASES[p["fase"]][0]
        self.datos = {**self.datos, "prueba": {"texto": f"Probando al {pct} %..."}}
        return pct

    def iniciar(self):
        threading.Thread(target=self._demo if self.demo else self._bucle, daemon=True).start()

    # ---- sensores -------------------------------------------------------
    def _abrir_sensores(self):
        try:
            # Antes que LibreHardwareMonitor, para que se cargue la librería de AMD correcta
            from adlx import GraficaAMD
            self._amd = GraficaAMD()
        except Exception as e:
            log.info("sin ADLX (%s): la gráfica la lee LibreHardwareMonitor", e)
        carpeta = os.path.join(AQUI, "lhm")
        sys.path.append(carpeta)
        import clr
        clr.AddReference(os.path.join(carpeta, "LibreHardwareMonitorLib.dll"))
        from LibreHardwareMonitor.Hardware import Computer
        c = Computer()
        c.IsCpuEnabled = c.IsMotherboardEnabled = True
        c.IsGpuEnabled = self._amd is None
        c.Open()
        self.pc = c

    @staticmethod
    def _elegir(sens, tipo, *nombres):
        cand = [(n, v) for t, n, v in sens if t == tipo and v is not None]
        for busco in nombres:
            for n, v in cand:
                if busco in n.lower():
                    return v
        return None

    def _leer_sensores(self):
        cpu, gpus, placa = {}, [], []
        for h in self.pc.Hardware:
            h.Update()
            tipo, sens = str(h.HardwareType), []
            for s in h.Sensors:
                v = s.Value
                v = None if v is None else float(v)
                if v is not None and not math.isfinite(v):
                    v = None
                sens.append((str(s.SensorType), str(s.Name), v))
            if tipo == "Cpu":
                t = self._elegir(sens, "Temperature", "tctl", "package", "core", "ccd")
                cpu = {"nombre": str(h.Name), "temp": t if t and t > 0 else None,
                       "carga": self._elegir(sens, "Load", "total"),
                       "watts": self._elegir(sens, "Power", "package")}
            elif tipo.startswith("Gpu"):
                gpus.append({"nombre": str(h.Name),
                             "temp": self._elegir(sens, "Temperature", "core", "hot spot"),
                             "carga": self._elegir(sens, "Load", "core", "d3d 3d"),
                             "watts": self._elegir(sens, "Power", "package", "board", "total", "core")})
            elif tipo == "Motherboard":
                for sub in h.SubHardware:
                    sub.Update()
                    placa.append(sub)
        # La dedicada antes que la integrada del Ryzen
        gpus.sort(key=lambda g: ("rx" in g["nombre"].lower() or "geforce" in g["nombre"].lower(),
                                 g["watts"] or 0), reverse=True)
        gpu = self._amd.leer() if self._amd else (gpus[0] if gpus else {})
        return cpu, gpu, memoria_pc(), placa

    def _volcar(self, chips):
        """Una vez, todo lo que se ve: para poder arreglar lo que falte."""
        for h in [*self.pc.Hardware, *chips]:
            log.info("sensores de %s (%s): %s", h.Name, h.HardwareType,
                     [(str(s.SensorType), str(s.Name), None if s.Value is None else round(float(s.Value), 1),
                       "control" if s.Control is not None else "") for s in h.Sensors])

    # ---- velocidad ------------------------------------------------------
    def _placa(self, chips, pct):
        lista = []
        for ch in chips:
            rpm, ctl = {}, {}
            for s in ch.Sensors:
                if str(s.SensorType) == "Fan":
                    rpm[int(s.Index)] = (str(s.Name), s.Value)
                elif str(s.SensorType) == "Control" and s.Control is not None:
                    ctl[str(s.Name)] = s.Control
            for i, (nombre, v) in sorted(rpm.items()):
                if not v:
                    continue   # conector vacío
                clave = f"{ch.Identifier}/{i}"
                control = ctl.get(nombre)   # por nombre: los índices no siempre casan
                if control is not None and es_de_caja(nombre):
                    if pct is None:
                        if clave in self._tomados:
                            control.SetDefault()
                            del self._tomados[clave]
                    else:
                        control.SetSoftware(float(pct))
                        self._tomados[clave] = control
                lista.append({"nombre": nombre, "rpm": int(v),
                              "quien": "Prisma" if clave in self._tomados else "BIOS"})
        return lista

    def _lianli(self, pct):
        """Solo manda en el hub si L-Connect no está: dos a la vez se pelean."""
        if self.datos["lconnect"]:
            self.hub.cerrar()
            self._hub_nuestro = False
            return [{"nombre": "Lian Li TL", "rpm": None, "quien": "L-Connect"}]
        if not self.hub.dev and not self.hub.abrir():
            return []
        vent = self.hub.leer()
        if vent is None:
            vent = self.hub.vent
        if not vent:
            return []
        # Sin L-Connect alguien tiene que mandar: en automático usamos "normal"
        p = pct if pct is not None else objetivo("normal", None, self._suave)
        if not self._hub_nuestro:
            self.hub.soltar_de_placa()
            self._hub_nuestro, self._ult_pct = True, None
        if p != self._ult_pct or time.monotonic() - self._ult_envio > 15:
            self.hub.velocidad(p)
            self._ult_pct, self._ult_envio = p, time.monotonic()
        return [{"nombre": f"Lian Li {i + 1}", "rpm": r, "quien": "Prisma"}
                for i, (_, _, r) in enumerate(vent)]

    def _bucle(self):
        try:
            self._abrir_sensores()
        except Exception as e:
            log.exception("sensores")
            self.datos = {**self.datos, "error": f"No pude abrir los sensores: {e}"}
        vuelta, volcado, pedido = 0, False, None
        while not self.parar.is_set():
            ini, nuevo = time.monotonic(), dict(self.datos)
            chips = []
            if vuelta % 4 == 0:
                nuevo["lconnect"] = proceso_vivo("L-Connect-Service.exe")
                nuevo["gcc"] = proceso_vivo("GCC.exe")
                nuevo["openrgb"] = proceso_vivo("OpenRGB.exe")   # el de L-Connect; el nuestro tiene otro nombre
                self.datos = {**self.datos, **{k: nuevo[k] for k in ("lconnect", "gcc", "openrgb")}}
            vuelta += 1
            if self.pc:
                try:
                    nuevo["cpu"], nuevo["gpu"], nuevo["ram"], chips = self._leer_sensores()
                    # Sin la CPU no damos la temperatura por buena, aunque esté la GPU
                    if nuevo["cpu"].get("temp") is not None:
                        self._temp = max(nuevo["cpu"]["temp"], nuevo["gpu"].get("temp") or 0)
                        self._temp_t = time.monotonic()
                except Exception:
                    log.exception("leyendo sensores")
            est = self.estado()
            modo = est["modo_vent"]
            temp = self.temp_suave()
            prueba = self._paso_prueba(nuevo["ventiladores"])
            pct = (prueba if prueba is not None else
                   None if modo == "auto" else objetivo(modo, est["curva"], temp))
            vent = []
            for nombre, f in (("placa", lambda: self._placa(chips, pct)),
                              ("hub", lambda: self._lianli(pct))):
                try:
                    vent += f()
                except Exception:
                    log.exception("ventiladores: %s", nombre)
                    if nombre == "hub":
                        self.hub.cerrar()
                        self._hub_nuestro = False
            for v in vent:
                if v["quien"] == "Prisma" and self._obedece.get(v["nombre"]) is False:
                    v["quien"] = "no responde"
            nuevo["ventiladores"], nuevo["objetivo"], nuevo["prueba"] = vent, pct, self.datos["prueba"]
            nuevo["aviso"] = ("Sin temperatura de la CPU: por seguridad, al 100 %"
                              if self.temp() is None and vuelta > 5
                              and (pct is not None or self._hub_nuestro) else None)
            self.datos = nuevo
            if not volcado and vuelta == 5:
                volcado = True
                log.info("primera lectura: %s", nuevo)
                if self.pc:
                    try:
                        self._volcar(chips)
                    except Exception:
                        log.exception("volcado")
            # Al cambiar de velocidad y cada 15 s: qué se pidió y qué hacen los ventiladores
            if (modo, pct) != pedido or vuelta % 15 == 0:
                pedido = (modo, pct)
                log.info("modo=%s pct=%s cpu=%s gpu=%s ram=%sMB | %s", modo, pct,
                         nuevo["cpu"].get("temp"), nuevo["gpu"].get("temp"), memoria_mb(),
                         ", ".join(f"{v['nombre']}={v['rpm']}({v['quien']})" for v in vent))
            self.parar.wait(max(0.1, 1.0 - (time.monotonic() - ini)))
        self._devolver()
        self.terminado.set()

    def _devolver(self):
        for c in self._tomados.values():
            try:
                c.SetDefault()
            except Exception:
                log.exception("devolviendo la placa a la BIOS")
        if self._hub_nuestro and self.hub.dev:
            try:
                self.hub.velocidad(SEGURO)
            except Exception:
                log.exception("dejando los Lian Li en un % seguro")
        self.hub.cerrar()
        if self.pc:
            self.pc.Close()

    def _demo(self):
        while not self.parar.is_set():
            t = time.monotonic()
            cpu, gpu = 52 + 9 * math.sin(t / 5), 47 + 12 * math.sin(t / 8)
            self._temp, self._temp_t = max(cpu, gpu), t
            e = self.estado()
            prueba = self._paso_prueba(self.datos["ventiladores"])
            p = prueba if prueba is not None else None if e["modo_vent"] == "auto" else objetivo(e["modo_vent"], e["curva"], self.temp_suave())
            self.datos = {**self.datos,
                          "cpu": {"nombre": "Demo CPU", "temp": cpu, "carga": 23, "watts": 61},
                          "gpu": {"nombre": "Demo GPU", "temp": gpu, "carga": 38, "watts": 112},
                          "ram": {"carga": 41, "usada": 12.9}, "objetivo": p,
                          "ventiladores": [{"nombre": f"Lian Li {i}", "rpm": int(26 * (p or 45)),
                                            "quien": "Prisma"} for i in (1, 2, 3)]}
            self.parar.wait(1)
        self.terminado.set()
