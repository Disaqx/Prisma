"""Efectos de luz y sus combinaciones. Solo calcula colores: no sabe nada del hardware.

Cada efecto pinta con una paleta de 1 a 6 colores, y tiene sus propias combinaciones.
"""
import math
import random

import numpy as np

MAX_COLORES = 6
_ARCO = ["#ff0000", "#ffff00", "#00ff00", "#00ffff", "#0000ff", "#ff00ff"]

# efecto: (nombre, qué significa cada color, combinaciones). La primera es la de fábrica.
CATALOGO = {
    "apagado": ("Apagado", [], []),
    "fijo": ("Fijo", ["Color"], [
        ("Blanco", ["#ffffff"]), ("Hielo", ["#8fdcff"]), ("Mitad nieve", ["#ffffff", "#0050ff"]),
        ("Mitad rosa", ["#ff2f86", "#ffffff"]), ("Tricolor", ["#ffd000", "#0030ff", "#ff0000"]),
        ("Neón", ["#ff00a0", "#00d0ff", "#8000ff"]), ("Bosque", ["#00c853", "#5f6b00", "#8cff00"]),
        ("Atardecer", ["#ff5a00", "#ff2f86", "#8000ff"])]),
    "pulso": ("Pulso", ["Color"], [
        ("Blanco", ["#ffffff"]), ("Corazón", ["#ff0000"]), ("Sirena", ["#ff0000", "#0000ff"]),
        ("Nieve", ["#ffffff", "#0050ff"]), ("Galaxia", ["#3a00ff", "#8000ff", "#ff00d4"]),
        ("Selva", ["#00ff00", "#00c853", "#8cff00"]), ("Brasa", ["#ff5a00", "#ff0000"]),
        ("Dulce", ["#ff2f86", "#00e5ff", "#ffe000"])]),
    "duo": ("Degradado", ["Color"], [
        ("Nieve", ["#ffffff", "#0050ff"]), ("Synthwave", ["#ff00a0", "#00d0ff"]),
        ("Atardecer", ["#ff5a00", "#8000ff"]), ("Veneno", ["#8cff00", "#6a00ff"]),
        ("Lava", ["#ff0000", "#ffae00"]), ("Océano", ["#0030ff", "#00ffc8"]),
        ("Sakura", ["#ff2f86", "#ffffff"]), ("Oro negro", ["#a87400", "#ffe9b0"])]),
    "cometa": ("Cometa", ["Fondo", "Cometa"], [
        ("Nieve", ["#ffffff", "#0050ff"]), ("Espacio", ["#05001a", "#ffffff"]),
        ("Meteorito", ["#1a0000", "#ff5a00"]), ("Matrix", ["#001a05", "#00ff00"]),
        ("Láser", ["#12001f", "#ff00d4"]), ("Profundo", ["#000a33", "#00ffc8"]),
        ("Dúo neón", ["#0a0014", "#ff00a0", "#00d0ff"]), ("Oro", ["#1a0f00", "#ffe000"])]),
    "arcoiris": ("Arcoíris", ["Color"], [
        ("Completo", _ARCO), ("Pastel", ["#ff8fa8", "#ffe08a", "#9dffb0", "#8fdcff", "#c4a0ff"]),
        ("Aurora", ["#00ff9d", "#00c8ff", "#5a00ff", "#00ffc8"]),
        ("Frío", ["#0000ff", "#00a0ff", "#00ffe0", "#6a00ff"]),
        ("Cálido", ["#ff0000", "#ff5a00", "#ffc400", "#ff2f86"]),
        ("Tropical", ["#ff2f86", "#ff9a00", "#00ffc8", "#0090ff"]),
        ("Vaporwave", ["#ff71ce", "#01cdfe", "#05ffa1", "#b967ff"]),
        ("Caramelo", ["#ff0055", "#ffffff", "#00d0ff", "#ffffff"])]),
    "ciclo": ("Ciclo", ["Color"], [
        ("Completo", _ARCO), ("Frío", ["#0000ff", "#00e5ff", "#8000ff"]),
        ("Cálido", ["#ff0000", "#ff9a00", "#ff2f86"]), ("Nieve", ["#ffffff", "#0050ff"]),
        ("Aurora", ["#00ff9d", "#00c8ff", "#5a00ff"]), ("Pastel", ["#ff8fa8", "#ffe08a", "#9dffb0", "#8fdcff"]),
        ("Océano", ["#0030ff", "#00ffc8"]), ("Noche", ["#3a00ff", "#6e0028", "#005a6e"])]),
    "estrellas": ("Estrellas", ["Cielo", "Estrella"], [
        ("Noche", ["#000a40", "#ffffff"]), ("Nieve", ["#0050ff", "#ffffff"]),
        ("Galaxia", ["#1a0033", "#ff00d4", "#00d0ff"]), ("Luciérnagas", ["#001a05", "#d4ff00"]),
        ("Chispas", ["#260000", "#ffae00"]), ("Navidad", ["#002b0a", "#ff0000", "#ffe000"]),
        ("Confeti", ["#0a0a14", "#ff2f86", "#ffe000", "#00e5ff", "#8cff00"]),
        ("Diamante", ["#202838", "#8fdcff", "#ffffff"])]),
    "fuego": ("Fuego", ["Base", "Llama", "Punta"], [
        ("Natural", ["#730000", "#ff4a00", "#ffc020"]), ("Azul", ["#00104d", "#0050ff", "#8fe8ff"]),
        ("Veneno", ["#0a2600", "#39d100", "#e0ff5a"]), ("Brujo", ["#1f0040", "#8000ff", "#ff8cf5"]),
        ("Hielo", ["#002a4d", "#4fc3ff", "#ffffff"]), ("Dragón", ["#4d0011", "#ff0033", "#ff9ad5"]),
        ("Infierno", ["#260000", "#b30000", "#ff5a00"]), ("Esmeralda", ["#00261a", "#00c878", "#b8ffe0"])]),
    "psycho": ("Psycho", ["Color"], [
        ("Todo", _ARCO), ("Neón", ["#ff00a0", "#00d0ff", "#39ff14", "#ffee00"]),
        ("Policía", ["#ff0000", "#0000ff", "#ffffff"]), ("Tóxico", ["#8cff00", "#6a00ff", "#000000"]),
        ("Estrobo", ["#ffffff", "#000000"]), ("Glitch", ["#ff0040", "#00ffe0", "#ffffff", "#000000"]),
        ("Rabia", ["#ff0000", "#ff5a00", "#300000"]), ("Fiesta", ["#ff2f86", "#ffe000", "#00ffc8", "#8000ff"])]),
    "temperatura": ("Temperatura", ["Frío", "Medio", "Caliente"], [
        ("Clásico", ["#0050ff", "#00ff60", "#ffe000", "#ff0000"]), ("Hielo y lava", ["#8fdcff", "#ff5a00", "#ff0000"]),
        ("Suave", ["#ffffff", "#ffc98a", "#ff5a00"]), ("Neón", ["#00e5ff", "#8000ff", "#ff00a0"]),
        ("Verde a rojo", ["#00ff00", "#ffe000", "#ff0000"]), ("Morado", ["#3a00ff", "#b000ff", "#ff0040"])]),
}
EFECTOS = tuple(CATALOGO)
DE_FABRICA = {k: list(v[2][0][1]) for k, v in CATALOGO.items() if v[2]}


def hex_a_rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], dtype=float)


def mezcla(colores, x, cerrado=True, suave=False):
    """Colores de una paleta en las posiciones x. cerrado: el último enlaza con el primero."""
    c = np.array([hex_a_rgb(h) for h in colores])
    n = len(c)
    x = np.mod(x, 1.0) * n if cerrado else np.clip(x, 0, 1) * (n - 1)
    i = np.minimum(x.astype(int), n - 1)
    f = x - i
    if suave:
        f = f * f * (3 - 2 * f)
    j = (i + 1) % n if cerrado else np.minimum(i + 1, n - 1)
    return c[i] * (1 - f[:, None]) + c[j] * f[:, None]


class Dibujante:
    def __init__(self):
        self._estrellas = {}
        self._psycho = {}

    def cuadro(self, n, t, est, temp=None, clave="x"):
        ef = est["efecto"]
        pal = est["paletas"].get(ef) or DE_FABRICA.get(ef) or ["#000000"]
        vel = 0.15 + est["velocidad"] / 100.0 * 1.6
        # Una vuelta de efecto cada 26 LEDs (un ventilador); la RAM usa su largo
        pos = np.arange(n) / float(26 if n > 26 else max(n, 1))

        if ef == "apagado":
            out = np.zeros((n, 3))
        elif ef == "pulso":
            fase = t * vel * 0.38
            color = hex_a_rgb(pal[int(fase) % len(pal)])     # cambia de color con la luz al mínimo
            out = np.tile(color * (0.04 + 0.96 * (0.5 - 0.5 * math.cos(2 * math.pi * fase))), (n, 1))
        elif ef == "duo":
            out = mezcla(pal, pos - t * vel * 0.6, suave=True)
        elif ef == "arcoiris":
            out = mezcla(pal, pos - t * vel * 0.5)
        elif ef == "ciclo":
            out = mezcla(pal, np.full(n, t * vel * 0.12))
        elif ef == "cometa":
            giro = t * vel * 0.9
            d = np.mod(giro - pos, 1.0)
            cometas = pal[1:] or pal
            color = np.array([hex_a_rgb(h) for h in cometas])[
                np.mod(np.floor(giro - pos).astype(int), len(cometas))]
            m = np.clip(1 - d / 0.45, 0, 1)[:, None] ** 1.6
            out = hex_a_rgb(pal[0]) * (1 - m) + color * m
        elif ef == "estrellas":
            b, cual = self._estrellas.get(clave, (None, None))
            if b is None or len(b) != n:
                b, cual = np.zeros(n), np.zeros(n, dtype=int)
            b = b * 0.90
            nuevas = np.random.random(n) < 0.012 + 0.03 * vel
            estrellas = np.array([hex_a_rgb(h) for h in (pal[1:] or pal)])
            cual = np.where(nuevas, np.random.randint(0, len(estrellas), n), cual) % len(estrellas)
            b[nuevas] = 1.0
            self._estrellas[clave] = (b, cual)
            out = hex_a_rgb(pal[0]) * (1 - b[:, None]) + estrellas[cual] * b[:, None]
        elif ef == "fuego":
            r = (np.sin(pos * 11 + t * vel * 7) + np.sin(pos * 23 - t * vel * 11)
                 + np.sin(pos * 5 + t * vel * 17)) / 6 + 0.5
            out = mezcla(pal, r, cerrado=False) * (0.45 + 0.55 * r[:, None])
        elif ef == "psycho":
            ahora = (int(t * (2 + vel * 5)), len(pal))
            antes, tonos = self._psycho.get(clave, (None, None))
            if antes != ahora:
                tonos = [random.randrange(len(pal)) for _ in range(8)]
                self._psycho[clave] = (ahora, tonos)
            bloque = (np.arange(n) * 8 // max(n, 1)) if n <= 26 else (np.arange(n) // 7) % 8
            out = np.array([hex_a_rgb(h) for h in pal])[np.array(tonos)[bloque]]
        elif ef == "temperatura":
            f = 0.0 if temp is None else min(max((temp - 40) / 45.0, 0), 1)   # 40 a 85 grados
            out = mezcla(pal, np.full(n, f), cerrado=False)
        else:  # fijo: un color, o la vuelta repartida en franjas
            franja = np.floor(np.mod(pos, 1.0) * len(pal)).astype(int)
            out = np.array([hex_a_rgb(h) for h in pal])[franja]
        return np.clip(out * (est["brillo"] / 100.0), 0, 255).astype(int)
