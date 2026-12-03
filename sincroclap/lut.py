"""LUTs para el monitor de previsualización.

- Conversiones técnicas log -> Rec.709 generadas a partir de las curvas y gamas que publica cada
  fabricante (ARRI, Sony, Canon, Panasonic, Blackmagic, RED, Fujifilm, Nikon, DJI). Son una
  aproximación para monitorear: para el LUT oficial exacto, cargar el .cube del fabricante.
- Carga de archivos .cube (3D y 1D), técnicos o creativos.

Para aplicar en tiempo real, cada LUT se convierte en una tabla de 128³ entradas que se consulta
con un índice por píxel (rápido con numpy).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

import numpy as np

N = 128                      # resolución de la tabla de consulta (cada canal de 8 bits >> 1)

# ----------------------------------------------------------------------------- color
D65 = (0.3127, 0.3290)
PRIMARIES = {
    "rec709": ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060)),
    "rec2020": ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046)),
    "awg3": ((0.6840, 0.3130), (0.2210, 0.8480), (0.0861, -0.1020)),
    "awg4": ((0.7347, 0.2653), (0.1424, 0.8576), (0.0991, -0.0308)),
    "sgamut3cine": ((0.766, 0.275), (0.225, 0.800), (0.089, -0.087)),
    "cinemagamut": ((0.740, 0.270), (0.170, 1.140), (0.080, -0.100)),
    "vgamut": ((0.730, 0.280), (0.165, 0.840), (0.100, -0.030)),
    "bmdwg5": ((0.7177215, 0.3171181), (0.2280410, 0.8615690), (0.1005841, -0.0820452)),
    "rwg": ((0.780308, 0.304253), (0.121595, 1.493994), (0.095612, -0.084589)),
    "dgamut": ((0.71, 0.31), (0.21, 0.88), (0.09, -0.08)),
}


def _rgb_to_xyz(prim, white=D65) -> np.ndarray:
    def xyz(xy):
        x, y = xy
        return np.array([x / y, 1.0, (1 - x - y) / y])
    P = np.stack([xyz(p) for p in prim], axis=1)
    S = np.linalg.solve(P, xyz(white))
    return P * S


def gamut_matrix(src: str, dst: str = "rec709") -> np.ndarray:
    return np.linalg.inv(_rgb_to_xyz(PRIMARIES[dst])) @ _rgb_to_xyz(PRIMARIES[src])


# ----------------------------------------------------------------------------- curvas log -> lineal
# p = valor del píxel decodificado (0-1, rango "legal" ya expandido por el decodificador)
def _cv(p):                       # p -> valor de código normalizado a 10 bits completos (CV / 1023)
    return (p * 876 + 64) / 1023


def logc3(p):
    t = _cv(p)
    cut, a, b, c, d, e, f = 0.010591, 5.555556, 0.052272, 0.247190, 0.385537, 5.367655, 0.092809
    return np.where(t > e * cut + f, (10 ** ((t - d) / c) - b) / a, (t - f) / e)


def logc4(p):
    t = _cv(p)
    a = (2 ** 18 - 16) / 117.45
    b = (1023 - 95) / 1023
    c = 95 / 1023
    s = (7 * np.log(2) * 2 ** (7 - 14 * c / b)) / (a * b)
    tt = (2 ** (14 * (-c / b) + 6) - 64) / a
    return np.where(t >= 0, (2 ** (14 * (t - c) / b + 6) - 64) / a, t * s + tt)


def slog3(p):
    cv = p * 876 + 64
    return np.where(cv >= 171.2102946929, 10 ** ((cv - 420) / 261.5) * 0.19 - 0.01,
                    (cv - 95) * 0.01125 / (171.2102946929 - 95))


def clog3(p):
    x = p
    lin = np.where(x < 0.097465473, -(10 ** ((0.12783901 - x) / 0.36726845) - 1) / 14.98325,
                   np.where(x <= 0.15277891, (x - 0.12512219) / 1.9754798,
                            (10 ** ((x - 0.12240537) / 0.36726845) - 1) / 14.98325))
    return lin * 0.9


def clog2(p):
    x = p
    lin = np.where(x < 0.092864125, -(10 ** ((0.092864125 - x) / 0.24136077) - 1) / 87.09937546,
                   (10 ** ((x - 0.092864125) / 0.24136077) - 1) / 87.09937546)
    return lin * 0.9


def vlog(p):
    x = _cv(p)
    b, c, d = 0.00873, 0.241514, 0.598206
    return np.where(x < 0.181, (x - 0.125) / 5.6, 10 ** ((x - d) / c) - b)


def bmdfilm5(p):
    A, B, C, D, E = 0.08692876065491224, 0.005494072432257808, 0.5300133392291939, 8.283605932402494, 0.09246575342465753
    cut = D * 0.005 + E
    return np.where(p < cut, (p - E) / D, np.exp((p - C) / A) - B)


def log3g10(p):
    a, b, c, g = 0.224282, 155.975327, 0.01, 15.1927
    x = np.where(p < 0, p / g, (10 ** (p / a) - 1) / b)
    return x - c


def flog(p):
    t = _cv(p)
    a, b, c, d, e, f, cut2 = 0.555556, 0.009468, 0.344676, 0.790453, 8.735631, 0.092864, 0.100537775223865
    return np.where(t >= cut2, (10 ** ((t - d) / c) - b) / a, (t - f) / e)


def flog2(p):
    t = _cv(p)
    a, b, c, d, e, f, cut2 = 5.555556, 0.064829, 0.245281, 0.384316, 8.799461, 0.092864, 0.100686685370811
    return np.where(t >= cut2, (10 ** ((t - d) / c) - b) / a, (t - f) / e)


def nlog(p):
    y = _cv(p) * 1023
    return np.where(y < 452, (np.maximum(y, 0) / 650) ** 3 - 0.0075, np.exp((y - 619) / 150))


def dlog(p):
    x = _cv(p)
    return np.where(x <= 0.14, (x - 0.0929) / 6.025, (10 ** (3.89616 * x - 2.27752) - 0.0108) / 0.9892)


# (nombre, curva, gama)
TECHNICAL: list[tuple[str, Callable, str]] = [
    ("ARRI LogC3 (AWG3) → Rec.709", logc3, "awg3"),
    ("ARRI LogC4 (AWG4) → Rec.709", logc4, "awg4"),
    ("Sony S-Log3 / S-Gamut3.Cine → Rec.709", slog3, "sgamut3cine"),
    ("Canon Log 3 (Cinema Gamut) → Rec.709", clog3, "cinemagamut"),
    ("Canon Log 2 (Cinema Gamut) → Rec.709", clog2, "cinemagamut"),
    ("Panasonic V-Log / V-Gamut → Rec.709", vlog, "vgamut"),
    ("Blackmagic Film Gen 5 → Rec.709", bmdfilm5, "bmdwg5"),
    ("RED Log3G10 / RWG → Rec.709", log3g10, "rwg"),
    ("Fujifilm F-Log → Rec.709", flog, "rec2020"),
    ("Fujifilm F-Log2 → Rec.709", flog2, "rec2020"),
    ("Nikon N-Log → Rec.709", nlog, "rec2020"),
    ("DJI D-Log / D-Gamut → Rec.709", dlog, "dgamut"),
]


def _display(lin709: np.ndarray) -> np.ndarray:
    """Lineal de escena (Rec.709) -> señal de video Rec.709, con hombro suave en las altas luces.
    El gris 18 % queda cerca del 44 %, como en las conversiones técnicas habituales."""
    x = np.maximum(lin709, 0) * 0.6
    y = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)
    return np.clip(y, 0, 1) ** (1 / 2.4)


def _grid() -> np.ndarray:
    v = (np.arange(N) * 2 + 1) / 255.0           # centro de cada escalón de 8 bits >> 1
    r, g, b = np.meshgrid(v, v, v, indexing="ij")
    return np.stack([r, g, b], axis=-1).reshape(-1, 3)


def technical_table(index: int) -> np.ndarray:
    name, curve, gamut = TECHNICAL[index]
    rgb = _grid()
    lin = curve(rgb)
    lin709 = lin @ gamut_matrix(gamut).T
    out = _display(lin709)
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)       # (N³, 3)


# ----------------------------------------------------------------------------- archivos .cube
def read_cube(path: Path) -> np.ndarray:
    size3 = size1 = None
    dmin, dmax = np.zeros(3), np.ones(3)
    data: list[list[float]] = []
    for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        k = line.split()
        key = k[0].upper()
        if key == "LUT_3D_SIZE":
            size3 = int(k[1])
        elif key == "LUT_1D_SIZE":
            size1 = int(k[1])
        elif key == "DOMAIN_MIN":
            dmin = np.array([float(x) for x in k[1:4]])
        elif key == "DOMAIN_MAX":
            dmax = np.array([float(x) for x in k[1:4]])
        elif key in ("TITLE", "LUT_3D_INPUT_RANGE", "LUT_1D_INPUT_RANGE"):
            if key.endswith("INPUT_RANGE"):
                dmin[:] = float(k[1]); dmax[:] = float(k[2])
        elif re.match(r"^[-+0-9.eE]+$", k[0]) and len(k) >= 3:
            data.append([float(k[0]), float(k[1]), float(k[2])])
    arr = np.array(data, dtype=np.float64)
    rgb = (_grid() - dmin) / (dmax - dmin)
    if size3:
        if arr.shape[0] < size3 ** 3:
            raise ValueError("El archivo .cube está incompleto.")
        # en .cube el rojo varía más rápido: índice = r + g*S + b*S²
        lut = arr[: size3 ** 3].reshape(size3, size3, size3, 3)      # [b, g, r]
        out = _trilinear(lut, rgb, size3)
    elif size1:
        lut1 = arr[:size1]
        pos = np.clip(rgb, 0, 1) * (size1 - 1)
        out = np.empty_like(rgb)
        for ch in range(3):
            out[:, ch] = np.interp(pos[:, ch], np.arange(size1), lut1[:, ch])
    else:
        raise ValueError("No es un archivo .cube válido (falta LUT_3D_SIZE o LUT_1D_SIZE).")
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def _trilinear(lut: np.ndarray, rgb: np.ndarray, S: int) -> np.ndarray:
    p = np.clip(rgb, 0, 1) * (S - 1)
    i0 = np.floor(p).astype(int)
    i0 = np.minimum(i0, S - 2)
    f = p - i0
    r0, g0, b0 = i0[:, 0], i0[:, 1], i0[:, 2]
    fr, fg, fb = f[:, 0:1], f[:, 1:2], f[:, 2:3]
    out = 0
    for db in (0, 1):
        wb = fb if db else 1 - fb
        for dg in (0, 1):
            wg = fg if dg else 1 - fg
            for dr in (0, 1):
                wr = fr if dr else 1 - fr
                out = out + lut[b0 + db, g0 + dg, r0 + dr] * (wr * wg * wb)
    return out


# ----------------------------------------------------------------------------- aplicación
class LutApplier:
    def __init__(self, table: Optional[np.ndarray] = None):
        self.table = table               # (N³, 3) uint8 o None

    def apply(self, rgb: np.ndarray) -> np.ndarray:
        """rgb: (H, W, 3) uint8 -> (H, W, 3) uint8."""
        if self.table is None:
            return rgb
        q = rgb >> 1
        idx = (q[..., 0].astype(np.int32) * (N * N) + q[..., 1].astype(np.int32) * N + q[..., 2])
        return self.table[idx]
