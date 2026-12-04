"""Identificación de escena / plano / toma de cada clip.

Fuentes, en orden de preferencia:
  1. Claqueta: lectura del texto de la pizarra (OCR sin conexión, RapidOCR).
  2. Voz: el asistente que canta "escena tres, plano dos, toma uno" (reconocimiento sin
     conexión con Vosk, limitado al vocabulario de claqueta para ganar precisión).
  3. Metadatos del grabador (iXML / BEXT: SCENE, TAKE) y nombre del archivo.
Cuando claqueta y voz coinciden la confianza sube; si discrepan, el clip se marca para revisar.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import struct
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

FIELDS = ("scene", "shot", "take")
FIELD_LABEL = {"scene": "Esc", "shot": "Plano", "take": "Toma"}


# ----------------------------------------------------------------------------- resultado
@dataclass
class SlateInfo:
    scene: Optional[str] = None
    shot: Optional[str] = None
    take: Optional[str] = None
    source: str = ""                       # "claqueta", "voz", "claqueta + voz", "metadatos", "nombre", "manual"
    confidence: float = 0.0
    review: bool = False                   # fuentes en desacuerdo
    detail: dict = field(default_factory=dict)   # lo leído por cada fuente, para el informe

    @property
    def empty(self) -> bool:
        return not (self.scene or self.shot or self.take)

    def label(self) -> str:
        parts = [f"{FIELD_LABEL[f]} {getattr(self, f)}" for f in FIELDS if getattr(self, f)]
        return " · ".join(parts)

    def sort_key(self):
        def nat(v):
            # números y letras nunca se comparan entre sí: cada parte va como (tipo, valor)
            if not v:
                return (1, ())
            return (0, tuple((0, int(t), "") if t.isdigit() else (1, 0, t)
                             for t in re.findall(r"\d+|[A-Z]+", v.upper())))
        return (self.empty, nat(self.scene), nat(self.shot), nat(self.take))


def _clean_value(v: str) -> Optional[str]:
    v = v.upper().strip().strip(".:-_/ ")
    v = re.sub(r"\s+", "", v)
    if not v:
        return None
    # Confusiones típicas de OCR en contexto numérico
    if re.search(r"\d", v):
        head = re.match(r"^[0-9OILSZ]+", v)
        if head:
            fixed = head.group(0).translate(str.maketrans("OILSZ", "01152"))
            v = fixed + v[len(head.group(0)):]
    if re.fullmatch(r"\d{1,3}[A-Z]{0,2}|[A-Z]", v):
        return (v.lstrip("0") or "0") if v.isdigit() else v
    return None


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# ----------------------------------------------------------------------------- nombre de archivo
_FN = re.compile(
    r"(?:^|[_\-\s.])(?:e|esc|escena|s|sc|scene|sec|secuencia)[_\-\s.]?(\d{1,3}[a-z]?)"
    r"[_\-\s.]*(?:(?:p|pl|plano|sh|shot)[_\-\s.]?(\d{1,3}[a-z]?)[_\-\s.]*)?"
    r"(?:t|tk|toma|take)[_\-\s.]?(\d{1,3}[a-z]{0,2})(?=$|[_\-\s.])",
    re.IGNORECASE,
)


def _norm(v: Optional[str]) -> str:
    v = (v or "").upper().strip()
    return re.sub(r"^0+(?=\d)", "", v)


def pair_key(sl: Optional[SlateInfo]) -> Optional[tuple]:
    """Clave para emparejar: escena + plano + toma, sin ceros a la izquierda ('03A' = '3A', '01B' = '1B')."""
    if sl is None or not sl.scene or not sl.take:
        return None
    return (_norm(sl.scene), _norm(sl.shot), _norm(sl.take))


def from_filename(stem: str) -> Optional[SlateInfo]:
    m = _FN.search(stem)
    if not m:
        return None
    sc, sh, tk = (_clean_value(g) if g else None for g in m.groups())
    if not sc or not tk:
        return None
    return SlateInfo(scene=sc, shot=sh, take=tk, source="nombre", confidence=0.6)


# ----------------------------------------------------------------------------- metadatos del grabador
def _riff_chunks(path: Path, wanted=(b"iXML", b"bext"), limit: int = 2_000_000) -> dict[bytes, bytes]:
    out: dict[bytes, bytes] = {}
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64", b"BW64") or head[8:12] != b"WAVE":
                return out
            while True:
                h = f.read(8)
                if len(h) < 8:
                    break
                cid, size = h[:4], struct.unpack("<I", h[4:])[0]
                if cid in wanted and size <= limit:
                    out[cid] = f.read(size)
                else:
                    if cid == b"data" and size == 0xFFFFFFFF:
                        break
                    f.seek(size, 1)
                if size % 2:
                    f.seek(1, 1)
    except OSError:
        pass
    return out


def from_recorder_metadata(path: Path) -> Optional[SlateInfo]:
    ch = _riff_chunks(path)
    scene = take = None
    if b"iXML" in ch:
        x = ch[b"iXML"].decode("utf-8", "ignore")
        m = re.search(r"<SCENE>\s*([^<]*?)\s*</SCENE>", x, re.I)
        t = re.search(r"<TAKE>\s*([^<]*?)\s*</TAKE>", x, re.I)
        scene = m.group(1) if m and m.group(1) else None
        take = t.group(1) if t and t.group(1) else None
    if (not scene or not take) and b"bext" in ch:
        desc = ch[b"bext"][:256].decode("latin-1", "ignore")
        m = re.search(r"sSCENE=([^\r\n\x00]*)", desc)
        t = re.search(r"sTAKE=([^\r\n\x00]*)", desc)
        scene = scene or (m.group(1) if m else None)
        take = take or (t.group(1) if t else None)
    scene = _clean_value(scene) if scene else None
    take = _clean_value(take) if take else None
    if not scene and not take:
        return None
    shot = None
    # "12/3" o "12-3" en SCENE = escena/plano
    if scene and re.fullmatch(r"\d+[/-]\w+", scene or ""):
        scene, shot = re.split(r"[/-]", scene, 1)
    return SlateInfo(scene=scene, shot=shot, take=take, source="metadatos", confidence=0.7)


# ----------------------------------------------------------------------------- claqueta (OCR)
_LABELS = {
    "scene": ["ESCENA", "ESC", "SCENE", "SC", "SECUENCIA", "SEC"],
    "shot": ["PLANO", "PL", "SHOT"],
    "take": ["TOMA", "TK", "TAKE"],
}
_ALLOWED = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def _label_of(text: str) -> tuple[Optional[str], Optional[str]]:
    """('scene'|'shot'|'take'|None, valor en la misma caja o None)."""
    t = _strip_accents(text).upper().strip()
    m = re.match(r"^([A-Z]+)\.?\s*[:#Nº°.]*\s*(\S+)?$", t.replace("N°", ""))
    word, rest = (m.group(1), m.group(2)) if m else (re.sub(r"[^A-Z]", "", t), None)
    if not word:
        return None, None
    for fld, names in _LABELS.items():
        for n in names:
            if word == n or (len(n) >= 4 and difflib.SequenceMatcher(None, word, n).ratio() >= 0.8):
                return fld, _clean_value(rest) if rest else None
    # Etiqueta y número pegados: "TOMA2", "ESC12A"
    for fld, names in _LABELS.items():
        for n in names:
            if len(n) >= 3 and t.startswith(n) and len(t) > len(n):
                v = _clean_value(t[len(n):])
                if v:
                    return fld, v
    return None, None


class SlateOCR:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR  # import diferido: es pesado
        self.ocr = RapidOCR()
        rec = self.ocr.text_recognizer
        self._rec = rec
        chars = rec.postprocess_op.character
        self._chars = chars
        self._idx = [0] + [i for i, c in enumerate(chars) if c in _ALLOWED]

    # Decodificación restringida a letras y números (evita que lea "医" o "[21")
    def _rec_alnum(self, img_bgr: np.ndarray) -> tuple[str, float]:
        rec = self._rec
        norm = rec.resize_norm_img(img_bgr, img_bgr.shape[1] / img_bgr.shape[0])[np.newaxis].astype(np.float32)
        p = rec.session(norm)[0][0]
        sub = p[:, self._idx]
        sub = sub / np.maximum(sub.sum(axis=1, keepdims=True), 1e-9)
        best, conf = sub.argmax(axis=1), sub.max(axis=1)
        out, scores, prev = [], [], -1
        for b, c in zip(best, conf):
            if b != prev and b != 0:
                out.append(self._chars[self._idx[b]].upper())
                scores.append(float(c))
            prev = b
        return "".join(out), (float(np.mean(scores)) if scores else 0.0)

    @staticmethod
    def _ink_crop(region: np.ndarray) -> Optional[np.ndarray]:
        import cv2
        if region.size == 0 or min(region.shape[:2]) < 8:
            return None
        g = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        _, th = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        if (th > 0).mean() > 0.5:
            th = 255 - th
        n, lab, st, _ = cv2.connectedComponentsWithStats(th, 8)
        H, W = th.shape
        keep = np.zeros_like(th)
        for i in range(1, n):
            x, y, w, h, a = st[i]
            if a < H * W * 0.002:
                continue
            # líneas de la grilla de la claqueta: muy finas y largas (un "1" no llega a la mitad del recorte)
            if (h > 6 * w and h > 0.45 * H) or (w > 6 * h and w > 0.45 * W):
                continue
            if (w > 0.7 * W and h < 0.2 * H) or (h > 0.7 * H and w < 0.2 * W):
                continue
            if w > 0.95 * W or h > 0.95 * H:
                continue
            keep[lab == i] = 255
        ys, xs = np.where(keep > 0)
        if ys.size == 0:
            return None
        c = 255 - keep[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        c = cv2.copyMakeBorder(c, 8, 8, 8, 8, cv2.BORDER_CONSTANT, value=255)
        f = 48 / c.shape[0]
        c = cv2.resize(c, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(c, cv2.COLOR_GRAY2BGR)

    def read_frame(self, img_bgr: np.ndarray) -> dict[str, tuple[str, float]]:
        res, _ = self.ocr(img_bgr)
        if not res:
            return {}
        boxes = []
        for box, text, score in res:
            b = np.array(box, dtype=float)
            boxes.append({"x0": b[:, 0].min(), "x1": b[:, 0].max(), "y0": b[:, 1].min(), "y1": b[:, 1].max(),
                          "text": text, "score": float(score)})
        found: dict[str, tuple[str, float]] = {}
        H, W = img_bgr.shape[:2]
        for lb in boxes:
            fld, inline = _label_of(lb["text"])
            if not fld:
                continue
            if inline:
                found[fld] = max(found.get(fld, ("", 0.0)), (inline, lb["score"]), key=lambda x: x[1])
                continue
            lh, lw = lb["y1"] - lb["y0"], lb["x1"] - lb["x0"]
            cx, cy = (lb["x0"] + lb["x1"]) / 2, (lb["y0"] + lb["y1"]) / 2
            cw = max(lw * 1.5, lh * 4.5)
            # a) valor detectado por el OCR completo: debajo (celda) o a la derecha (misma fila)
            best = None
            for vb in boxes:
                if vb is lb:
                    continue
                v = _clean_value(_strip_accents(vb["text"]))
                if not v or _label_of(vb["text"])[0]:
                    continue
                vx, vy = (vb["x0"] + vb["x1"]) / 2, (vb["y0"] + vb["y1"]) / 2
                below = abs(vx - cx) < cw / 2 and lb["y1"] - lh * 0.2 < vy < lb["y1"] + lh * 8
                right = lb["x1"] - lh * 0.5 < vb["x0"] < lb["x1"] + lw * 3 and abs(vy - cy) < lh
                if below or right:
                    d = np.hypot(vx - cx, vy - cy)
                    if best is None or d < best[0]:
                        best = (d, v, vb["score"])
            if best:
                found[fld] = max(found.get(fld, ("", 0.0)), (best[1], best[2]), key=lambda x: x[1])
                continue
            # b) números grandes escritos a mano que el detector no encuadra: recorte de tinta
            y0, y1 = int(lb["y1"] + lh * 0.3), int(min(H, lb["y1"] + lh * 7))
            x0, x1 = int(max(0, cx - cw / 2)), int(min(W, cx + cw / 2))
            crop = self._ink_crop(img_bgr[y0:y1, x0:x1])
            if crop is not None:
                txt, sc = self._rec_alnum(crop)
                v = _clean_value(txt)
                if v and sc > 0.3:
                    found[fld] = max(found.get(fld, ("", 0.0)), (v, sc * 0.9), key=lambda x: x[1])
        return found

    def read(self, frames: list[np.ndarray]) -> Optional[SlateInfo]:
        votes: dict[str, dict[str, float]] = {f: defaultdict(float) for f in FIELDS}
        n_ok = 0
        for img in frames:
            r = self.read_frame(img)
            if r:
                n_ok += 1
            for fld, (v, sc) in r.items():
                votes[fld][v] += sc
        if not n_ok:
            return None
        out = SlateInfo(source="claqueta")
        confs = []
        for fld in FIELDS:
            if votes[fld]:
                v, s = max(votes[fld].items(), key=lambda kv: kv[1])
                total = sum(votes[fld].values())
                setattr(out, fld, v)
                confs.append(min(1.0, s / max(1, n_ok)) * (s / total))
        if out.empty:
            return None
        out.confidence = float(np.mean(confs))
        out.detail["claqueta"] = out.label()
        return out


# ----------------------------------------------------------------------------- voz
_UNITS = {"cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
          "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14,
          "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
          "veintiun": 21, "veintiuno": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24,
          "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29}
_TENS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}
_HUNDREDS = {"cien": 100, "ciento": 100, "doscientos": 200, "trescientos": 300, "cuatrocientos": 400,
             "quinientos": 500, "seiscientos": 600, "setecientos": 700, "ochocientos": 800, "novecientos": 900}
_LETTERS = {"a": "A", "be": "B", "ce": "C", "de": "D", "efe": "F", "ge": "G", "hache": "H", "jota": "J",
            "ka": "K", "ele": "L", "eme": "M", "ene": "N", "pe": "P", "cu": "Q", "erre": "R", "ese": "S",
            "te": "T", "uve": "V", "equis": "X", "zeta": "Z"}
_KEYWORDS = {"escena": "scene", "secuencia": "scene", "plano": "shot", "toma": "take"}


def _number(tokens: list[str], i: int) -> tuple[Optional[int], int]:
    total, seen = 0, False
    if i < len(tokens) and tokens[i].isdigit():
        return int(tokens[i]), i + 1
    if i < len(tokens) and tokens[i] in _HUNDREDS:
        total += _HUNDREDS[tokens[i]]; i += 1; seen = True
    if i < len(tokens) and tokens[i] in _TENS:
        total += _TENS[tokens[i]]; i += 1; seen = True
        if i + 1 < len(tokens) and tokens[i] == "y" and tokens[i + 1] in _UNITS and _UNITS[tokens[i + 1]] < 10:
            total += _UNITS[tokens[i + 1]]; i += 2
    elif i < len(tokens) and tokens[i] in _UNITS:
        total += _UNITS[tokens[i]]; i += 1; seen = True
    return (total if seen else None), i


def parse_spoken(text: str) -> dict[str, str]:
    tokens = [_strip_accents(t) for t in re.findall(r"[a-záéíóúñü0-9]+", text.lower())]
    out: dict[str, str] = {}
    i = 0
    while i < len(tokens):
        fld = _KEYWORDS.get(tokens[i])
        if fld:
            n, j = _number(tokens, i + 1)
            if n is not None:
                v = str(n)
                if fld != "take" and j < len(tokens) and tokens[j] in _LETTERS and tokens[j] != "y":
                    nxt = tokens[j + 1] if j + 1 < len(tokens) else ""
                    if nxt not in _UNITS and nxt not in _TENS:   # "escena tres a" sí; "a dos" no
                        v += _LETTERS[tokens[j]]; j += 1
                out.setdefault(fld, v)
                i = j
                continue
        i += 1
    return out


def _grammar() -> str:
    words = set(_KEYWORDS) | set(_UNITS) | set(_TENS) | set(_HUNDREDS) | set(_LETTERS) | {"y"}
    # Vosk necesita las formas con tilde tal como están en su vocabulario
    words |= {"dieciséis", "veintiún", "veintidós", "veintitrés", "veintiséis"}
    return json.dumps(sorted(words) + ["[unk]"], ensure_ascii=False)


def vosk_model_path() -> Optional[Path]:
    cands = []
    if os.environ.get("SINCROCLAP_VOSK_MODEL"):
        cands.append(Path(os.environ["SINCROCLAP_VOSK_MODEL"]))
    if getattr(sys, "_MEIPASS", None):
        cands.append(Path(sys._MEIPASS) / "vosk-es")
    here = Path(__file__).resolve().parent
    cands += [here / "vosk-es", here.parent / "modelos" / "vosk-es"]
    for c in cands:
        if (c / "am").exists() or (c / "conf").exists():
            return c
    return None


class SlateASR:
    SR = 16000

    def __init__(self, model_path: Optional[Path] = None):
        import vosk  # import diferido
        vosk.SetLogLevel(-1)
        p = model_path or vosk_model_path()
        if p is None:
            raise FileNotFoundError("No se encontró el modelo de voz en español.")
        self._vosk = vosk
        self.model = vosk.Model(str(p))
        self.grammar = _grammar()

    def transcribe(self, audio: np.ndarray) -> str:
        rec = self._vosk.KaldiRecognizer(self.model, self.SR, self.grammar)
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        texts = []
        step = self.SR * 2 // 2  # medio segundo
        for i in range(0, len(pcm), step):
            if rec.AcceptWaveform(pcm[i:i + step]):
                texts.append(json.loads(rec.Result()).get("text", ""))
        texts.append(json.loads(rec.FinalResult()).get("text", ""))
        return " ".join(t for t in texts if t and t != "[unk]").replace("[unk]", "").strip()

    def read(self, audio: np.ndarray) -> Optional[SlateInfo]:
        if audio.size < self.SR // 2:
            return None
        peak = float(np.max(np.abs(audio)))
        if peak > 0:
            audio = audio / peak * 0.8
        text = self.transcribe(audio)
        vals = parse_spoken(text)
        if not vals:
            return None
        out = SlateInfo(scene=vals.get("scene"), shot=vals.get("shot"), take=vals.get("take"), source="voz",
                        confidence=0.55 + 0.15 * len(vals))
        out.detail["voz"] = f"“{text}”"
        return out


# ----------------------------------------------------------------------------- combinación
def merge(ocr: Optional[SlateInfo], voice: Optional[SlateInfo], meta: Optional[SlateInfo],
          name: Optional[SlateInfo]) -> Optional[SlateInfo]:
    """Cada campo se toma de la fuente más confiable que lo tenga (claqueta, voz, metadatos, nombre)."""
    srcs = [s for s in (ocr, voice, meta, name) if s is not None and not s.empty]
    if not srcs:
        return None
    out = SlateInfo()
    used: list[str] = []
    confs = []
    for fld in FIELDS:
        cand = [(s, getattr(s, fld)) for s in srcs if getattr(s, fld)]
        if not cand:
            continue
        # la claqueta va primero salvo que su lectura sea muy dudosa y la voz diga otra cosa
        ordered = sorted(cand, key=lambda sv: ({"claqueta": 0, "voz": 1, "metadatos": 2, "nombre": 3}[sv[0].source]
                                               + (1.5 if sv[0].source == "claqueta" and sv[0].confidence < 0.35 else 0)))
        s, v = ordered[0]
        setattr(out, fld, v)
        agree = [x for x, vv in cand if vv == v and x is not s]
        c = s.confidence + 0.3 * len(agree)
        if any(vv != v for _, vv in cand if _.source in ("claqueta", "voz")):
            out.review = True
            c *= 0.6
        confs.append(min(1.0, c))
        for x in [s] + agree:
            if x.source not in used:
                used.append(x.source)
    for s in srcs:
        out.detail.update(s.detail)
        if s.source in ("metadatos", "nombre"):
            out.detail.setdefault(s.source, s.label())
    out.source = " + ".join(used)
    out.confidence = float(np.mean(confs)) if confs else 0.0
    return out
