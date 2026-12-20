"""Temperatura, consumo y uso de la gráfica AMD mediante ADLX, la librería que instala Adrenalin.

Solo lectura. Las Radeon recientes (RX 9000) ya no responden a la API antigua (ADL),
que es la que usa LibreHardwareMonitor. Los números son la posición de cada función en
las cabeceras C del SDK: github.com/GPUOpen-LibrariesAndSDKs/ADLX

Si en System32 hay librerías de otro driver distinto del activo (pasa al volver a una
versión anterior), no ven la tarjeta: por eso se cargan desde la carpeta del activo.
"""
import ctypes as C
import logging
import os
import winreg

log = logging.getLogger("adlx")

SOLTAR = 1                                             # común a todas las interfaces
SIS_GPUS, SIS_RENDIMIENTO = 1, 9                       # IADLXSystem
LISTA_TAM, LISTA_EN = 3, 11                            # IADLXGPUList
GPU_TIPO, GPU_NOMBRE = 5, 7                            # IADLXGPU
REND_AHORA = 18                                        # IADLXPerformanceMonitoringServices
USO, TEMP, PUNTO_CALIENTE, POTENCIA, POTENCIA_PLACA = 4, 7, 8, 9, 10   # IADLXGPUMetrics
DEDICADA = 2


def _llamar(obj, pos, *args, tipos=(), ret=C.c_int):
    tabla = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    return C.WINFUNCTYPE(ret, C.c_void_p, *tipos)(tabla[pos])(obj, *args)


def _pedir(obj, pos, tipo, *previos, tipos=()):
    """Llama a una función que devuelve su resultado por puntero. None si falla."""
    v = tipo()
    r = _llamar(obj, pos, *previos, C.byref(v), tipos=(*tipos, C.c_void_p))
    return v.value if r in (0, 1, 2) else None         # OK, ya activado, ya iniciado


def carpeta_driver():
    """Carpeta del driver AMD en uso, la dedicada primero; None si no hay."""
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    vistas = []
    for i in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{base}\\{i:04}") as k:
                nombre = winreg.QueryValueEx(k, "DriverDesc")[0]
                ruta = winreg.QueryValueEx(k, "UserModeDriverName")[0]
        except OSError:
            continue
        d = os.path.dirname(ruta[0] if isinstance(ruta, list) else ruta)
        if "amd" in nombre.lower() and all(
                os.path.exists(os.path.join(d, f)) for f in ("atiadlxx.dll", "amdadlx64.dll")):
            vistas.append((" RX " not in f" {nombre} ", i, d))
    return min(vistas)[2] if vistas else None


class GraficaAMD:
    def __init__(self):
        d = carpeta_driver()
        if d:
            C.WinDLL(os.path.join(d, "atiadlxx.dll"))   # ADLX la busca por nombre: gana la ya cargada
        dll = C.CDLL(os.path.join(d, "amdadlx64.dll") if d else "amdadlx64.dll")
        version, sistema = C.c_uint64(), C.c_void_p()
        dll.ADLXQueryFullVersion(C.byref(version))
        dll.ADLXInitialize.argtypes = [C.c_uint64, C.c_void_p]
        r = dll.ADLXInitialize(version, C.byref(sistema))
        if r not in (0, 1, 2) or not sistema.value:
            raise OSError(f"ADLXInitialize = {r}")
        self.rend = _pedir(sistema.value, SIS_RENDIMIENTO, C.c_void_p)
        lista = _pedir(sistema.value, SIS_GPUS, C.c_void_p)
        if not self.rend or not lista:
            raise OSError("ADLX no da acceso a la gráfica")
        gpus = []
        for i in range(_llamar(lista, LISTA_TAM, ret=C.c_uint)):
            g = _pedir(lista, LISTA_EN, C.c_void_p, i, tipos=(C.c_uint,))
            if g:
                nombre = (_pedir(g, GPU_NOMBRE, C.c_char_p) or b"").decode(errors="replace")
                gpus.append((_pedir(g, GPU_TIPO, C.c_int), nombre, g))
        _llamar(lista, SOLTAR, ret=C.c_long)
        log.info("gráficas: %s", [(t, n) for t, n, _ in gpus])
        if not gpus:
            raise OSError("ADLX no ve ninguna gráfica")
        # La dedicada antes que la integrada del Ryzen
        _, self.nombre, self.gpu = max(gpus, key=lambda g: g[0] == DEDICADA)

    def leer(self):
        m = _pedir(self.rend, REND_AHORA, C.c_void_p, self.gpu, tipos=(C.c_void_p,))
        if not m:
            return {}
        try:
            v = {k: _pedir(m, k, C.c_double) for k in (USO, TEMP, PUNTO_CALIENTE, POTENCIA, POTENCIA_PLACA)}
        finally:
            _llamar(m, SOLTAR, ret=C.c_long)
        return {"nombre": self.nombre, **self.traducir(v)}

    @staticmethod
    def traducir(v):
        t = v.get(TEMP) or v.get(PUNTO_CALIENTE)
        return {"temp": t if t and 0 < t < 130 else None,
                "watts": v.get(POTENCIA_PLACA) or v.get(POTENCIA), "carga": v.get(USO)}
