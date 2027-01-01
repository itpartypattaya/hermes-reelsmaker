"""Pictures that behave like filmed ones: soft light that falls off, things whose colour varies,
blur, the noise of a sensor. Flat drawings are too easy for the measuring of the light.

    haze(), sky_in_the_window(), talk(), quay(), concert(), evening(), day()

Each gives 96 x 96 pixels of RGB, 0 to 255; `under` puts one of them under a light.
"""

from __future__ import annotations

import numpy as np

SIDE = 96
Y, X = np.mgrid[0:SIDE, 0:SIDE] / SIDE


def _soft(field, times: int):
    for _ in range(times):
        for axis in (0, 1):
            edge = np.concatenate([field.take([0], axis), field, field.take([-1], axis)], axis)
            n = field.shape[axis]
            field = sum(edge.take(range(i, i + n), axis) for i in range(3)) / 3
    return field


class Scene:
    def __init__(self, back, seed: int, by: float = 0.06):
        self.dice = np.random.default_rng(seed)
        self.light = np.ones((SIDE, SIDE, 3)) * np.array(back, float)
        self._vary(np.ones((SIDE, SIDE), bool), by)

    def _vary(self, where, by: float) -> None:
        """Nothing has one colour: spots of more or less light, and of a little other hue."""
        spots = _soft(self.dice.normal(0, 1, (SIDE, SIDE, 1)), 12)
        hues = _soft(self.dice.normal(0, 1, (SIDE, SIDE, 3)), 6)
        change = 1 + by * spots / spots.std() + 0.4 * by * hues / hues.std()
        self.light[where] = (self.light * change)[where]

    def add(self, where, colour, by: float = 0.12) -> Scene:
        self.light[where] = np.array(colour, float)
        self._vary(where, by)
        return self

    def person(self, x: float, y: float, size: float, shirt, skin=(204, 152, 126)) -> Scene:
        body = (abs(X - x) < size * (0.9 + 0.5 * (Y - y))) & (Y > y + size)
        self.add(body, shirt)
        face = ((X - x) / size) ** 2 + ((Y - y) / (1.3 * size)) ** 2 < 1
        self.add(face, skin, 0.1)
        # One cheek is in the light: paler there, and more of its own colour in the shadow.
        self.light[face] *= (1.18 - 0.5 * np.clip((X - x) / size, -0.5, 0.8))[face][:, None]
        hair = face & (Y < y - 0.7 * size)
        return self.add(hair, (52, 40, 34))

    def shot(self, falls: float = 0.25, noise: float = 4.0, veil: float = 0.0):
        """`falls`: how much darker the far corner is. `veil`: haze, 0 to 1."""
        out = self.light * (1.08 - falls * np.hypot(X - 0.3, Y - 0.3))[..., None]
        out = _soft(out, 1) * (1 - veil) + 176 * veil
        out = out + self.dice.normal(0, noise, (SIDE, SIDE, 3))
        return np.clip(out, 0, 255)


def under(picture, light, dim: float = 1.0):
    return np.clip(picture * np.array(light) * dim, 0, 255)


def haze(seed: int = 1):
    """The sea, boats and a far shore through the damp air of a day."""
    scene = Scene((150, 178, 196), seed)
    scene.add(Y > 0.5, (92, 128, 140)).add((Y > 0.42) & (Y < 0.5), (96, 112, 104))
    scene.add((abs(X - 0.35) < 0.13) & (abs(Y - 0.6) < 0.06), (236, 236, 232))
    scene.add((abs(X - 0.75) < 0.09) & (abs(Y - 0.7) < 0.05), (70, 74, 84))
    return scene.shot(falls=0.1, noise=2.5, veil=0.55)


def day(seed: int = 1):
    """A street in the sun, all in order with it."""
    scene = Scene((104, 158, 224), seed)
    scene.add(Y > 0.45, (142, 138, 130)).add((X < 0.35) & (Y > 0.15), (214, 190, 156))
    scene.add((X > 0.7) & (Y > 0.2) & (Y < 0.75), (58, 96, 40), 0.35)
    scene.add((abs(X - 0.5) < 0.08) & (Y > 0.5) & (Y < 0.8), (190, 48, 44))
    return scene.add((X < 0.35) & (Y > 0.5) & (Y < 0.8), (28, 26, 26)).shot(falls=0.1)


def sky_in_the_window(seed: int = 1):
    """Somebody at a table before a window as large as the wall: the sky goes from light to dark."""
    scene = Scene((166, 194, 222), seed, 0.02).add(Y > 0.84, (118, 92, 70), 0.2)
    scene.add((X < 0.05) | (X > 0.95), (88, 86, 84))
    return scene.person(0.6, 0.5, 0.08, (62, 60, 66)).shot(falls=0.75)


def talk(seed: int = 1, light=(1.03, 1.0, 0.93)):
    """Somebody in a white shirt who talks to the camera; walls painted a little warm."""
    scene = Scene((196, 190, 178), seed).add(X > 0.8, (120, 112, 102), 0.15)
    scene.add((X < 0.18) & (Y > 0.4), (74, 66, 60), 0.2)
    return under(scene.person(0.48, 0.4, 0.17, (214, 212, 208)).shot(), light)


def quay(seed: int = 1):
    """Stone, water and a grey sky that the camera has made green."""
    scene = Scene((178, 180, 182), seed).add(Y > 0.4, (112, 112, 112), 0.15)
    scene.add((Y > 0.4) & (X > 0.6), (78, 84, 84)).add(
        (abs(X - 0.25) < 0.05) & (Y > 0.3), (44, 44, 46)
    )
    return under(scene.shot(), (0.91, 1.0, 0.99), 0.55)


def concert(seed: int = 1):
    """A dark hall, a stage in blue light."""
    scene = Scene((26, 30, 58), seed).add(
        (Y > 0.3) & (Y < 0.62) & (X > 0.2) & (X < 0.8), (60, 80, 190), 0.3
    )
    for x in (0.25, 0.4, 0.55, 0.7):
        scene.add((X - x) ** 2 + (Y - 0.22) ** 2 < 0.0025, (225, 235, 255))
    return scene.add(Y > 0.72, (12, 12, 18), 0.3).shot(noise=5)


def evening(seed: int = 1, light=(1.1, 1.0, 0.74), dim: float = 0.48):
    """A room under a yellow lamp, filmed too dark."""
    scene = Scene((190, 188, 184), seed).add(Y > 0.7, (112, 104, 98), 0.2)
    scene.add((X > 0.7) & (Y > 0.25), (66, 66, 70), 0.2)
    scene.add((X < 0.25) & (Y > 0.45) & (Y < 0.7), (60, 88, 124), 0.2)
    return under(scene.person(0.45, 0.42, 0.11, (90, 90, 96)).shot(falls=0.5), light, dim)
