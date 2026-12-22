"""Pruebas sin hardware: python pruebas.py"""
import unittest

import numpy as np

from efectos import CATALOGO, EFECTOS, Dibujante
from equipo import MINIMO, Equipo, HubTL, objetivo
from prisma import INICIAL, validar


CURVA = INICIAL["curva"]


class Velocidad(unittest.TestCase):
    def test_sin_temperatura_al_maximo(self):
        for m in ("silencio", "normal", "turbo", "manual", "maximo"):
            self.assertEqual(objetivo(m, CURVA, None), 100)

    def test_caliente_al_maximo(self):
        for m in ("silencio", "normal", "turbo", "manual"):
            self.assertEqual(objetivo(m, CURVA, 90), 100)

    def test_nunca_bajo_el_minimo_ni_decrece(self):
        for m in ("silencio", "normal", "turbo", "manual"):
            v = [objetivo(m, CURVA, t) for t in range(0, 100)]
            self.assertGreaterEqual(min(v), MINIMO)
            self.assertEqual(v, sorted(v))

    def test_curva_manual(self):
        self.assertEqual([objetivo("manual", CURVA, t) for t in (20, 30, 50, 55, 80)], [35, 35, 45, 50, 95])

    def test_sube_rapido_y_baja_despacio(self):
        eq = Equipo(lambda: INICIAL, demo=True)
        temps = iter([50, 70, 50, None, 90])
        eq.temp = lambda: next(temps)
        v = [eq.temp_suave() for _ in range(5)]
        self.assertEqual(v[0], 50)
        self.assertGreater(v[1] - v[0], v[1] - v[2])
        self.assertEqual(v[3:], [None, 90])      # sin lectura o muy caliente: sin suavizar


class PruebaDeVentiladores(unittest.TestCase):
    def test_distingue_al_que_no_hace_caso(self):
        eq = Equipo(lambda: INICIAL, demo=True)
        eq.temp = lambda: 50
        eq.FASES = ((100, 0), (35, 0))
        eq.probar()
        eq._paso_prueba([{"nombre": "A", "rpm": 2000}, {"nombre": "B", "rpm": 1040}])
        eq._paso_prueba([{"nombre": "A", "rpm": 900}, {"nombre": "B", "rpm": 1035}])
        self.assertEqual(eq.datos["prueba"]["obedece"], {"A": True, "B": False})
        self.assertIsNone(eq._paso_prueba([]))

    def test_se_cancela_si_se_calienta(self):
        eq = Equipo(lambda: INICIAL, demo=True)
        eq.temp = lambda: 82
        eq.probar()
        self.assertIsNone(eq._paso_prueba([]))


class Hub(unittest.TestCase):
    def test_paquete_de_velocidad(self):
        p = HubTL.paquete(0xAA, [1 << 4 | 2, 55])
        self.assertEqual(len(p), 64)
        self.assertEqual(p[:8], bytes([1, 0xAA, 0, 0, 0, 2, 0x12, 55]))

    def test_interpretar(self):
        r = [1, 0xA1, 0, 0, 0, 9, 0x90, 4, 0xB0, 0x91, 4, 0xEC, 0x12, 0, 0] + [0] * 49
        self.assertEqual(HubTL.interpretar(r), [(1, 0, 1200), (1, 1, 1260)])
        self.assertIsNone(HubTL.interpretar([1, 0xAA] + [0] * 62))


class Colores(unittest.TestCase):
    def test_todos_los_efectos(self):
        d = Dibujante()
        for ef in EFECTOS:
            for n in (1, 8, 26, 80):
                for nombre, paleta in CATALOGO[ef][2] or [("", [])]:
                    for t in (0, 0.3, 7.7):
                        c = d.cuadro(n, t, {**INICIAL, "efecto": ef, "paletas": {ef: paleta}}, 60, n)
                        self.assertEqual(c.shape, (n, 3), (ef, nombre))
                        self.assertTrue((c >= 0).all() and (c <= 255).all(), (ef, nombre))

    def test_fijo_exacto_y_apagado(self):
        d = Dibujante()
        c = d.cuadro(5, 1, {**INICIAL, "efecto": "fijo", "paletas": {"fijo": ["#0050ff"]}})
        np.testing.assert_array_equal(c[0], [0, 80, 255])
        self.assertEqual(d.cuadro(5, 1, {**INICIAL, "efecto": "apagado"}).sum(), 0)

    def test_arcoiris_tiene_los_tres_primarios(self):
        c = Dibujante().cuadro(26, 0, {**INICIAL, "efecto": "arcoiris"})
        np.testing.assert_array_equal(c[0], [255, 0, 0])
        self.assertTrue((c.max(axis=0) > 240).all())


class Ajustes(unittest.TestCase):
    def test_descarta_basura(self):
        self.assertEqual(validar({"efecto": "x", "modo_vent": 3, "otro": 1, "curva": [1, 2]}), {})
        self.assertEqual(validar({"paletas": {"duo": ["#zzzzzz"], "x": ["#ffffff"], "fijo": ["#FFFFFF"]}}),
                         {"paletas": {"fijo": ["#ffffff"]}})
        self.assertEqual(validar({"brillo": 900}), {"brillo": 100})

    def test_la_curva_nunca_baja_ni_pasa_del_minimo(self):
        self.assertEqual(validar({"curva": [0, 50, 40, 60, 200, 10]}), {"curva": [30, 50, 50, 60, 100, 100]})

    def test_combinaciones_validas(self):
        for ef, (_, _, combos) in CATALOGO.items():
            for nombre, p in combos:
                self.assertEqual(validar({"paletas": {ef: p}}), {"paletas": {ef: p}}, (ef, nombre))


class Placa(unittest.TestCase):
    """Con una placa de mentira: qué ventiladores se tocan y cuáles no."""

    def setUp(self):
        from types import SimpleNamespace as N
        self.ordenes = []

        def control(n):
            return N(SetSoftware=lambda v: self.ordenes.append((n, v)),
                     SetDefault=lambda: self.ordenes.append((n, "bios")))
        nombres = ["CPU Fan", "System Fan #1", "System Fan #2", "System Fan #5 / Pump", "Fan #6"]
        sens = [N(SensorType="Fan", Index=i, Name=n, Value=900) for i, n in enumerate(nombres)]
        # los controles, en otro orden a propósito
        sens += [N(SensorType="Control", Index=i, Name=n, Control=control(n))
                 for i, n in enumerate(reversed(nombres))]
        self.chip = N(Sensors=sens, Identifier="/lpc/x")
        self.eq = Equipo(lambda: INICIAL, demo=True)

    def test_solo_toca_los_de_caja_y_los_devuelve(self):
        self.eq._placa([self.chip], 55)
        self.assertEqual(self.ordenes, [("System Fan #1", 55.0), ("System Fan #2", 55.0)])
        self.ordenes.clear()
        self.eq._placa([self.chip], None)
        self.assertEqual(self.ordenes, [("System Fan #1", "bios"), ("System Fan #2", "bios")])
        self.assertEqual(self.eq._tomados, {})

    def test_en_auto_no_toca_nada(self):
        self.eq._placa([self.chip], None)
        self.assertEqual(self.ordenes, [])


class Conexion(unittest.TestCase):
    """Con un OpenRGB de mentira pero con los tipos de verdad de la librería."""

    def test_espera_a_la_placa_y_envia_a_las_dos(self):
        from types import SimpleNamespace as N
        from unittest import mock
        import openrgb
        from openrgb.utils import DeviceType as T
        from motor_rgb import MotorRGB
        enviados, vuelta = {}, []

        def equipo(nombre, t, zonas):
            zs = []
            for z, n in zonas:
                zo = N(name=z, leds=[0] * n)
                zo.resize = lambda k, zo=zo: zo.leds.extend([0] * (k - len(zo.leds)))
                zs.append(zo)
            return N(name=nombre, type=t, zones=zs, modes=[N(name="Direct")], set_mode=lambda m: None,
                     leds=[0] * sum(n for _, n in zonas),
                     set_colors=lambda c, fast: enviados.__setitem__(nombre, c))
        ram = equipo("RAM", T.DRAM, [("DRAM", 8)])
        placa = equipo("PLACA", T.MOTHERBOARD, [("D_LED1", 20), ("D_LED2", 20), ("LED_C1", 1)])
        raton = equipo("RATON", T.MOUSE, [("x", 2)])

        def cliente(*a):
            vuelta.append(1)
            return N(devices=[[], [ram], [ram, placa, raton]][min(len(vuelta), 3) - 1],
                     disconnect=lambda: None, update=lambda: None)
        m = MotorRGB(lambda: {**INICIAL, "efecto": "fijo", "paletas": {"fijo": ["#ff0000"]}}, lambda: 50)
        m.PAUSA, m._arrancar_servidor, m._ram = 0, lambda: None, 1
        with mock.patch.object(openrgb, "OpenRGBClient", cliente):
            m._conectar()
            self.assertEqual([d.name for d in m.equipos], ["RAM", "PLACA"])
            m.iniciar()
            import time
            time.sleep(0.5)
            m.parar.set()
        self.assertEqual(len(enviados["RAM"]), 8)
        self.assertEqual(len(enviados["PLACA"]), 161)   # 80 + 80 + 1
        self.assertNotIn("RATON", enviados)
        self.assertEqual((enviados["PLACA"][0].red, enviados["PLACA"][0].green), (255, 0))


class Cortes(unittest.TestCase):
    def test_un_corte_reconecta_sin_reiniciar_el_motor(self):
        import time
        from types import SimpleNamespace as N
        from unittest import mock
        import logging
        import openrgb
        from openrgb.utils import DeviceType as T
        from motor_rgb import MotorRGB
        modos, envios, conexiones = [], [], []

        def colores(c, fast):
            envios.append(1)
            if len(envios) == 3:
                raise OSError("corte de mentira")

        def equipo(t, zona, n):
            z = N(name=zona, leds=[0] * n)
            return N(name=zona, type=t, zones=[z], leds=z.leds, modes=[N(name="Direct")],
                     set_mode=modos.append, set_colors=colores)

        def cliente(*a):
            conexiones.append(1)
            return N(devices=[equipo(T.DRAM, "DRAM", 8), equipo(T.MOTHERBOARD, "D_LED2", 80)],
                     disconnect=lambda: None, update=lambda: None)
        motor = mock.Mock(poll=lambda: None)
        m = MotorRGB(lambda: {**INICIAL, "efecto": "arcoiris"}, lambda: 50)
        m.PAUSA, m._arrancar_servidor, m._ram, m.proceso = 0, lambda: None, 1, motor
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        with mock.patch.object(openrgb, "OpenRGBClient", cliente):
            m.iniciar()
            time.sleep(2)
            self.assertEqual(len(conexiones), 2)        # se cortó y volvió
            motor.terminate.assert_not_called()         # sin reiniciar el motor
            self.assertEqual(len(modos), 2)             # ni volver a tocar los modos
            self.assertGreater(len(envios), 10)
            m.parar.set()
            time.sleep(0.3)


class Suspension(unittest.TestCase):
    def test_al_despertar_reinicia_el_motor(self):
        import time
        from types import SimpleNamespace as N
        from unittest import mock
        import logging
        import openrgb
        from openrgb.utils import DeviceType as T
        import motor_rgb
        conexiones, modos, reloj = [], [], [1000.0]

        def equipo(t, zona, n):
            z = N(name=zona, leds=[0] * n)
            return N(name=zona, type=t, zones=[z], leds=z.leds, modes=[N(name="Direct")],
                     set_mode=modos.append, set_colors=lambda c, fast: None)

        def cliente(*a):
            conexiones.append(1)
            reloj[0] += 11                         # detectar el hardware tarda
            return N(devices=[equipo(T.DRAM, "DRAM", 8), equipo(T.MOTHERBOARD, "D_LED2", 80)],
                     disconnect=lambda: None, update=lambda: None)

        def ahora():
            reloj[0] += 0.03
            return reloj[0]
        m = motor_rgb.MotorRGB(lambda: INICIAL, lambda: 50)
        m.PAUSA, m._ram = 0, 1
        m._arrancar_servidor = lambda: setattr(m, "proceso", m.proceso or mock.Mock(poll=lambda: None))
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        with mock.patch.object(openrgb, "OpenRGBClient", cliente), \
                mock.patch.object(motor_rgb.time, "time", ahora):
            m.iniciar()
            time.sleep(1.2)
            self.assertEqual((len(conexiones), len(modos)), (1, 2))
            reloj[0] += 2400                       # 40 minutos suspendido
            time.sleep(1.5)
            m.parar.set()
            time.sleep(0.3)
        self.assertEqual(len(conexiones), 2)
        self.assertEqual(len(modos), 4)            # placa y RAM, otra vez en modo directo


class GrabarAlEncender(unittest.TestCase):
    def test_graba_fijo_y_vuelve_a_directo(self):
        from types import SimpleNamespace as N
        from openrgb.utils import ModeColors as MC
        from motor_rgb import MotorRGB
        hechos = []

        def equipo(nombre, cm):
            modos = [N(name="Direct", color_mode=MC.PER_LED, colors_min=None),
                     N(name="Static", color_mode=cm, colors_min=1 if cm == MC.MODE_SPECIFIC else None,
                       brightness_max=100, brightness=0, colors=[])]
            return N(name=nombre, modes=modos, leds=[0] * 8,
                     set_mode=lambda m, save=False: hechos.append((nombre, m if isinstance(m, str) else m.name, save)),
                     set_colors=lambda c, fast: hechos.append((nombre, "colores", c[0].red)))
        m = MotorRGB(lambda: INICIAL, lambda: 50)
        m.equipos = [equipo("RAM", MC.PER_LED), equipo("PLACA", MC.MODE_SPECIFIC)]
        bien, mal = m._grabar_al_encender("#ff0000")
        self.assertEqual((bien, mal), (["RAM", "PLACA"], []))
        self.assertEqual(hechos, [("RAM", "Static", True), ("RAM", "colores", 255), ("PLACA", "Static", True),
                                  ("RAM", "direct", False), ("PLACA", "direct", False)])
        placa = m.equipos[1].modes[1]
        self.assertEqual((placa.colors[0].red, placa.brightness), (255, 100))

    def test_validar(self):
        self.assertEqual(validar({"color_encendido": "#FFFFFF"}), {"color_encendido": "#ffffff"})
        self.assertEqual(validar({"color_encendido": "blanco"}), {})


class ApagarPorPartes(unittest.TestCase):
    def test_solo_se_apaga_lo_elegido(self):
        from motor_rgb import apagar
        lleno = lambda n: np.full((n, 3), 200)
        self.assertEqual(apagar(lleno(8), "DRAM", "", ["ram"]).sum(), 0)
        self.assertEqual(apagar(lleno(8), "DRAM", "", ["caja", "tl1"]).min(), 200)
        for lianli, otro in (("D_LED1", "D_LED2"), ("D_LED2", "D_LED1")):
            c = apagar(lleno(80), "MOTHERBOARD", lianli, ["tl2", "ram", "caja"], lianli)
            self.assertEqual((c[:26].min(), c[26:52].max(), c[52:].min()), (200, 0, 200))
            self.assertEqual(apagar(lleno(80), "MOTHERBOARD", otro, ["tl1", "tl2"], lianli).min(), 200)
            self.assertEqual(apagar(lleno(80), "MOTHERBOARD", otro, ["caja"], lianli).sum(), 0)

    def test_validar(self):
        self.assertEqual(validar({"apagadas": ["tl2", "x", 3, "ram", "ram"]}), {"apagadas": ["ram", "tl2"]})
        self.assertEqual(validar({"apagadas": "ram"}), {})


class ModulosDeRam(unittest.TestCase):
    def motor(self, sitios):
        from types import SimpleNamespace as N
        from unittest import mock
        import motor_rgb as m
        eq = [N(name="ENE", type=N(name="DRAM"), metadata=N(location=s)) for s in sitios]
        r = m.MotorRGB(lambda: INICIAL, lambda: 50)
        r.PAUSA, r.equipos = 0, m.sin_repetir(eq)
        with mock.patch.object(m, "modulos_ram", lambda: 2):
            for _ in range(3):
                r.equipos = m.sin_repetir(eq)
                r._revisar_ram()
        return r

    def test_avisa_si_falta_uno_aunque_salga_repetido(self):
        for sitios in (["0x70"], ["0x70", "0x70"]):
            r = self.motor(sitios)
            self.assertEqual(r._intentos_ram, 2)
            self.assertIn("1 de 2", r.aviso)

    def test_con_los_dos_no_dice_nada(self):
        r = self.motor(["0x70", "0x71"])
        self.assertEqual((r._intentos_ram, r.aviso), (0, None))


class Ventanita(unittest.TestCase):
    def test_junto_al_icono_y_dentro_de_la_pantalla(self):
        from ventana import encajar
        zona = (0, 0, 2560, 1380)
        self.assertEqual(encajar((2300, 1390, 2330, 1430), zona, 465, 835), (2083, 535))     # en la barra
        self.assertEqual(encajar((2500, 1300, 2540, 1340), zona, 465, 835), (2085, 455))     # en la flechita
        self.assertEqual(encajar((2300, 700, 2340, 740), zona, 465, 835), (1825, 10))        # sin sitio encima


class Grafica(unittest.TestCase):
    def test_traducir(self):
        from adlx import GraficaAMD as G
        self.assertEqual(G.traducir({4: 30, 7: 48, 8: 60, 9: 40, 10: 61}), {"temp": 48, "watts": 61, "carga": 30})
        self.assertIsNone(G.traducir({7: 0})["temp"])


if __name__ == "__main__":
    unittest.main()
