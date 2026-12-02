# ---------------------------------------------------------------------------
# DocSign Host Controller
#
# Extra packages (install once):
#     pip install customtkinter pygrabber comtypes cv2-enumerate-cameras
#   pygrabber / cv2-enumerate-cameras give the real camera names in the dropdown.
# ---------------------------------------------------------------------------
import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
import threading
import time
import math
import os
import sys
import queue
import datetime
import collections
import cv2
import numpy as np
import asyncio
import json
import base64
import websockets
import serial
import serial.tools.list_ports
import requests
import logging
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack, RTCConfiguration, RTCIceServer
from aiortc.sdp import candidate_from_sdp
from av import VideoFrame

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
try:
    import aiortc.codecs.vpx as vpx_codec
    vpx_codec.DEFAULT_BITRATE = 1500000
    vpx_codec.MIN_BITRATE = 500000
    vpx_codec.MAX_BITRATE = 3500000
except Exception:
    pass

try:
    import aiortc.codecs.h264 as h264_codec
    h264_codec.DEFAULT_BITRATE = 1500000
    h264_codec.MIN_BITRATE = 500000
    h264_codec.MAX_BITRATE = 3500000
except Exception:
    pass

logging.getLogger("aioice").setLevel(logging.CRITICAL)
logging.getLogger("asyncio").setLevel(logging.CRITICAL)

# UI Theme & Color Constants
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

C_BG       = ("#F2F4F8", "#0D0F14")
C_CARD     = ("#FFFFFF", "#161920")
C_BORDER   = ("#E1E5EC", "#252A35")
C_FIELD    = ("#EEF1F6", "#1E222B")
C_FIELD_HV = ("#E1E6EE", "#2A303C")
C_TEXT     = ("#0F172A", "#E8EBF2")
C_MUTED    = ("#64748B", "#8A93A6")
C_ACCENT   = ("#2563EB", "#4F8CFF")
C_ACCENT_H = ("#1D4ED8", "#3B76E8")
C_SUCCESS  = ("#059669", "#34D399")
C_WARN     = ("#B45309", "#FBBF24")
C_DANGER   = ("#DC2626", "#F87171")
C_DANGER_H = ("#FEE2E2", "#2A1A1D")
C_SEG      = ("#64748B", "#2A303C")
C_SEG_H    = ("#475569", "#363D4C")

STATUS_STYLES = {
    "disconnected": (C_DANGER,  "Disconnected"),
    "initializing": (C_WARN,    "Initializing…"),
    "connected":    (C_SUCCESS, "Machine ready"),
    "error":        (C_DANGER,  "Connection error"),
    "camera":       (C_WARN,    "Camera only  -  machine not connected"),
}

LOG_QUEUE = queue.Queue()

is_running = False
latest_frame = None
frame_lock = threading.Lock()
camera = None
active_serial = None
ser_lock = threading.Lock()
machine_connected = False        # True only while the plotter is initialised and ready (phone is told)
camera_ready = False             # True while the webcam delivers frames
plotter_thread = None

test_frame_requested = threading.Event()

crop_lock = threading.Lock()
crop_cache = {"corners": None, "detected": False, "thumb": None, "stamp": 0.0, "stable": False}
capture_lock = threading.Lock()

stream_frame = None
stream_lock = threading.Lock()

flicker_removal_enabled = True
FLICKER_BANDS_VERTICAL = True
open_camera_settings_requested = False

RENDER_URL = os.environ.get("DOCSIGN_BACKEND_URL", "http://localhost:3000").rstrip("/")
WS_URL = os.environ.get("DOCSIGN_WS_URL") or (
    RENDER_URL.replace("https://", "wss://", 1).replace("http://", "ws://", 1))

ROTATION_CHOICES = {
    "Counter-clockwise (new)": cv2.ROTATE_90_COUNTERCLOCKWISE,
    "Clockwise (old)": cv2.ROTATE_90_CLOCKWISE,
}
camera_rotation = cv2.ROTATE_90_COUNTERCLOCKWISE

X_OFFSET_MM = 0.0
Y_OFFSET_MM = 0.0
X_SCALE = 1.0
Y_SCALE = 1.0

PEN_DOWN_Z = 0.6
PEN_UP_Z = -5.0
FIXED_CALIBRATION_DOWN_MM = 5.0
PTS_TO_MM = 25.4 / 72.0

# Live-feed quality presets. The phone app picks one (Low / Medium / High); the PC host has no selector.
# "box" = the largest frame (portrait w x h, aspect ratio kept) that is sent; the camera frame is never upscaled.
# A document is static, so fewer frames per second = far more bits (sharpness) per frame.
# FPS is fixed at 5 for every preset; picture quality is raised through the encoder bitrate (a higher bitrate
# means a lower spatial quantization step, i.e. less blur) and grows with the preset. min/start/max_kbps feed
# the VP8/H.264 encoder limits - a static page still costs very few bits because of the noise gate below.
STREAM_QUALITY_PRESETS = {
    "Low (480p)":     {"w": 480,  "h": 854,  "fps": 5, "sharpen": 0.5, "min_kbps": 300, "start_kbps": 800,  "max_kbps": 2000},
    "Medium (1080p)": {"w": 1080, "h": 1920, "fps": 5, "sharpen": 0.5, "min_kbps": 500, "start_kbps": 1500, "max_kbps": 3500},
    "High (Max)":     {"w": 2160, "h": 3840, "fps": 5, "sharpen": 0.5, "min_kbps": 800, "start_kbps": 2500, "max_kbps": 6000},
}
DEFAULT_QUALITY = "Medium (1080p)"
CAPTURE_JPEG_QUALITY = 100       # scans are always saved at full quality, whatever the live-feed preset is
STREAM_NOISE_GATE = 8            # pixels that changed by less than this (camera noise) are frozen -> almost no bits spent
_stream_prev = [None]
quality_lock = threading.Lock()
current_quality = STREAM_QUALITY_PRESETS[DEFAULT_QUALITY]
video_stream_paused = False

# Zoom region ("ROI"): when the phone zooms in, only that part of the FULL-resolution camera frame is sent
# (same aspect ratio as the whole frame), so zoomed text is genuinely sharper without any extra bandwidth.
# (seq, x, y, s): x/y = top-left corner and s = side fraction, all relative to the whole rotated camera frame.
stream_roi = None
roi_published_seq = [0]        # seq of the ROI the newest published stream frame was cut with


def get_quality():
    with quality_lock:
        return current_quality


def apply_encoder_bitrate(preset):
    """Raise/lower the encoder bitrate limits for the selected quality (read by aiortc on every frame)."""
    for modname in ("aiortc.codecs.vpx", "aiortc.codecs.h264"):
        try:
            mod = __import__(modname, fromlist=["x"])
            mod.MIN_BITRATE = int(preset["min_kbps"]) * 1000
            mod.DEFAULT_BITRATE = int(preset["start_kbps"]) * 1000
            mod.MAX_BITRATE = int(preset["max_kbps"]) * 1000
        except Exception:
            pass


apply_encoder_bitrate(STREAM_QUALITY_PRESETS[DEFAULT_QUALITY])


DRAW_FEED_RATE = 2000
CORNER_FEED_RATE = 700
FEED_QUANTUM = 100
TRAVEL_FEED_RATE = 6000
PEN_MOVE_FEED_RATE = 1200
PEN_UP_FEED_RATE = 3000
PEN_SETTLE_SEC = 0.0

SMOOTH_SIGMA_MM = 0.30
RESAMPLE_STEP_MM = 0.10
FLATNESS_TOLERANCE_MM = 0.004
MAX_SEGMENT_MM = 1.5
MIN_SEGMENT_MM = 0.06
LATERAL_ACCEL_MM_S2 = 350.0
FEED_RAMP_MM_S2 = 500.0
CURVE_WINDOW_MM = 0.9

PYGRABBER_MISSING = False


def _camera_names_pygrabber():
    global PYGRABBER_MISSING
    try:
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass
        from pygrabber.dshow_graph import FilterGraph
        return list(FilterGraph().get_input_devices())
    except ImportError:
        PYGRABBER_MISSING = True
    except Exception as e:
        print(f"pygrabber camera listing failed: {e}")
    return []


def _camera_names_enumerate():
    """Second source: the cv2-enumerate-cameras package (DirectShow names + indices)."""
    try:
        from cv2_enumerate_cameras import enumerate_cameras
        found = sorted(enumerate_cameras(cv2.CAP_DSHOW), key=lambda c: c.index)
        return [(c.index, c.name) for c in found]
    except Exception:
        return []


def _camera_names_powershell():
    """Last resort: ask Windows (PnP) for camera device names."""
    try:
        import subprocess
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -in 'Camera','Image' } "
             "| Select-Object -ExpandProperty Name"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]
    except Exception:
        return []


def get_available_cameras():
    """Return [(opencv_index, friendly_name), ...] - real camera names, never bare indexes."""
    pairs = []
    names = _camera_names_pygrabber()
    if names:
        pairs = list(enumerate(names))
    if not pairs:
        pairs = _camera_names_enumerate()
    if not pairs:
        working = []
        for i in range(6):
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cap.isOpened():
                working.append(i)
            cap.release()
        ps_names = _camera_names_powershell()
        for n, i in enumerate(working):
            pairs.append((i, ps_names[n] if n < len(ps_names) else f"USB Video Device {n + 1}"))

    totals = collections.Counter(n for _, n in pairs)
    seen = collections.Counter()
    cams = []
    for i, name in pairs:
        seen[name] += 1
        label = name if totals[name] == 1 else f"{name} ({seen[name]})"
        cams.append((i, label))
    return cams


_MACHINE_HINTS = ("ch340", "ch341", "usb-serial", "usb serial", "arduino", "grbl", "cp210", "ftdi", "silicon labs")
_JUNK_HINTS = ("active management", "serial over lan", "(sol", "bluetooth", "modem")
_MACHINE_VIDS = {0x1A86, 0x2341, 0x2A03, 0x0403, 0x10C4}     # CH340/341, Arduino, FTDI, CP210x


def _port_score(p):
    text = f"{p.description or ''} {p.manufacturer or ''} {p.hwid or ''}".lower()
    score = 0
    if any(h in text for h in _MACHINE_HINTS):
        score += 10
    if p.vid in _MACHINE_VIDS:
        score += 10
    if any(h in text for h in _JUNK_HINTS):
        score -= 20
    if "usb" in text:
        score += 2
    return score


def get_available_ports():
    """Serial ports, most likely GRBL machine first (USB-serial chips); laptop-internal ports sink to the bottom."""
    scored = []
    for p in serial.tools.list_ports.comports():
        scored.append((_port_score(p), p))
    scored.sort(key=lambda sp: (-sp[0], sp[1].device))
    ports = []
    for i, (score, p) in enumerate(scored):
        desc = (p.description or "").strip()
        label = p.device if not desc or desc.lower() == "n/a" else f"{p.device}  ·  {desc}"
        if i == 0 and score > 0:
            label += "  [auto-detected]"
        ports.append((p.device, label))
    return ports


class FlickerFilter:
    MIN_PERIOD = 8.0
    MAX_PERIOD = 700.0
    MIN_AMPLITUDE = 0.004
    MAX_AMPLITUDE = 0.30
    PEAK_RATIO = 4.0

    def __init__(self, bands_vertical=True, announce=False):
        self.bands_vertical = bands_vertical
        self.announce = announce
        self.omega = None
        self.misses = 0

    def _line_derivative(self, gray):
        g32 = gray.astype(np.float32)
        if self.bands_vertical:
            small = cv2.resize(g32, (g32.shape[1], 64), interpolation=cv2.INTER_AREA).T
        else:
            small = cv2.resize(g32, (64, g32.shape[0]), interpolation=cv2.INTER_AREA)
        valid = (small > 10) & (small < 246)
        logv = np.log(small + 1.0)
        d = logv[1:] - logv[:-1]
        ok = valid[1:] & valid[:-1]
        d = np.where(ok, d, np.nan).astype(np.float32)
        enough = ok.sum(axis=1) >= 14
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=RuntimeWarning)
            med = np.nanmedian(d, axis=1)
        return np.where(enough, med, np.nan)

    @staticmethod
    def _basis(y, omega):
        cols = []
        for k in (1, 2, 3):
            w = k * omega
            cols.append(np.cos(w * (y + 1)) - np.cos(w * y))
            cols.append(np.sin(w * (y + 1)) - np.sin(w * y))
        cols.append(np.ones_like(y))
        return np.stack(cols, axis=1)

    def _fit(self, y, d, omega):
        a = self._basis(y, omega)
        coef, *_ = np.linalg.lstsq(a, d, rcond=None)
        res = d - a @ coef
        return coef, float(np.dot(res, res))

    def _find_omega(self, y, d):
        n = len(d)
        spec = np.abs(np.fft.rfft((d - np.mean(d)) * np.hanning(n)))
        freqs = np.fft.rfftfreq(n, 1.0)
        idx = np.where((freqs >= 1.0 / self.MAX_PERIOD) & (freqs <= 1.0 / self.MIN_PERIOD))[0]
        if len(idx) < 4:
            return None
        sb = spec[idx]
        k = int(np.argmax(sb))
        if sb[k] / (np.median(sb) + 1e-9) < self.PEAK_RATIO:
            return None
        f0 = freqs[idx[k]]
        best, best_res = None, None
        for base, bonus in ((f0, 1.0), (f0 / 2.0, 0.8)):
            for f in np.linspace(base * 0.93, base * 1.07, 29):
                _, r = self._fit(y, d, 2 * np.pi * f)
                r *= bonus
                if best_res is None or r < best_res:
                    best, best_res = 2 * np.pi * f, r
        return best

    def estimate(self, gray):
        med = self._line_derivative(gray)
        good = ~np.isnan(med)
        if good.sum() < max(60, 0.5 * len(med)):
            return None
        m0 = np.nanmedian(med)
        mad = np.nanmedian(np.abs(med[good] - m0)) + 1e-6
        use = good & (np.abs(med - m0) < 6.0 * mad + 0.003)
        if use.sum() < 60:
            return None
        y = np.arange(len(med), dtype=np.float64)[use]
        d = med[use].astype(np.float64)
        omega = None
        if self.omega is not None and self.misses == 0:
            best, best_res = None, None
            for f in np.linspace(self.omega * 0.96, self.omega * 1.04, 17):
                _, r = self._fit(y, d, f)
                if best_res is None or r < best_res:
                    best, best_res = f, r
            omega = best
        if omega is None:
            omega = self._find_omega(y, d)
        if omega is None:
            self.omega = None
            self.misses += 1
            return None
        coef, _ = self._fit(y, d, omega)
        amp = float(np.hypot(coef[0], coef[1]))
        if amp < self.MIN_AMPLITUDE or amp > self.MAX_AMPLITUDE:
            self.misses += 1
            return None
        if self.announce and (self.omega is None):
            print(f"Flicker stripes detected (period {2 * np.pi / omega:.0f} px, {amp * 100:.1f} %) - removing them.")
        self.omega, self.misses = omega, 0
        n_lines = len(med) + 1
        yy = np.arange(n_lines, dtype=np.float64)
        l = np.zeros(n_lines)
        for k in (1, 2, 3):
            l += coef[2 * k - 2] * np.cos(k * omega * yy) + coef[2 * k - 1] * np.sin(k * omega * yy)
        return l - l.mean()

    def apply(self, frame, l):
        gain = np.exp(-l).astype(np.float32)
        out = np.empty_like(frame)
        n = frame.shape[1] if self.bands_vertical else frame.shape[0]
        block = max(1, n // 540)
        for a in range(0, n, block):
            b = min(n, a + block)
            g = float(gain[a:b].mean())
            if self.bands_vertical:
                out[:, a:b] = cv2.convertScaleAbs(frame[:, a:b], alpha=g, beta=0)
            else:
                out[a:b] = cv2.convertScaleAbs(frame[a:b], alpha=g, beta=0)
        np.copyto(out, frame, where=frame >= 253)
        return out

    def process(self, frame, passes=1):
        out = frame
        try:
            for _ in range(max(1, passes)):
                l = self.estimate(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY))
                if l is None:
                    break
                out = self.apply(out, l)
        except Exception:
            return frame
        return out


def _quad_from_hull(hull, image_area):
    peri = cv2.arcLength(hull, True)
    if peri <= 0:
        return None
    for eps_frac in (0.01, 0.015, 0.02, 0.03, 0.045, 0.06):
        approx = cv2.approxPolyDP(hull, eps_frac * peri, True)
        if len(approx) == 4:
            quad = approx.reshape(4, 2)
            area = cv2.contourArea(quad.astype(np.float32))
            if area > image_area * 0.1 and cv2.isContourConvex(quad.astype(np.int32)):
                return quad
    return None


def _detect_corners_by_threshold(image):
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    _, s, v = cv2.split(hsv)
    s_blur = cv2.GaussianBlur(s, (5, 5), 0)
    v_blur = cv2.GaussianBlur(v, (5, 5), 0)
    _, s_thresh = cv2.threshold(s_blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    _, v_thresh = cv2.threshold(v_blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    combined = cv2.bitwise_and(s_thresh, v_thresh)
    closed = cv2.morphologyEx(
        cv2.morphologyEx(combined, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)),
        cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    largest = max(contours, key=cv2.contourArea)
    image_area = image.shape[0] * image.shape[1]
    if cv2.contourArea(largest) < image_area * 0.15:
        return None
    hull = cv2.convexHull(largest)
    quad = _quad_from_hull(hull, image_area)
    if quad is not None:
        return quad
    return cv2.boxPoints(cv2.minAreaRect(hull))


def _detect_corners_by_edges(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edged = cv2.dilate(cv2.Canny(blurred, 50, 150), None, iterations=2)
    contours, _ = cv2.findContours(edged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
    image_area = image.shape[0] * image.shape[1]
    for contour in contours:
        if cv2.contourArea(contour) < image_area * 0.15:
            continue
        hull = cv2.convexHull(contour)
        quad = _quad_from_hull(hull, image_area)
        if quad is not None:
            return quad
        return cv2.boxPoints(cv2.minAreaRect(hull))
    return None


def order_corners(pts):
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0], rect[2] = pts[np.argmin(s)], pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1], rect[3] = pts[np.argmin(diff)], pts[np.argmax(diff)]
    return rect


def refine_quad(gray, quad):
    h, w = gray.shape[:2]
    diag = math.hypot(w, h)
    band = int(max(6, round(0.012 * diag)))
    blur = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.2)
    centre = quad.mean(axis=0)
    lines = []
    for i in range(4):
        p0, p1 = quad[i].astype(np.float64), quad[(i + 1) % 4].astype(np.float64)
        edge = p1 - p0
        length = float(np.hypot(*edge))
        if length < 20:
            lines.append(None); continue
        u = edge / length
        n = np.array([-u[1], u[0]])
        if np.dot(centre - (p0 + p1) / 2, n) < 0:
            n = -n
        ts = np.linspace(0.12, 0.88, 48)
        offs = np.arange(-band, band + 1, dtype=np.float64)
        base = p0[None, :] + ts[:, None] * edge[None, :]
        pos = base[:, None, :] + offs[None, :, None] * n[None, None, :]
        mapx = pos[..., 0].astype(np.float32); mapy = pos[..., 1].astype(np.float32)
        prof = cv2.remap(blur, mapx, mapy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        grad = np.zeros_like(prof)
        grad[:, 1:-1] = (prof[:, 2:] - prof[:, :-2]) / 2.0
        sign = 1.0 if grad.sum() >= 0 else -1.0
        g = grad * sign
        k = np.argmax(g[:, 2:-2], axis=1) + 2
        peak = g[np.arange(len(ts)), k]
        gl, gc, gr = g[np.arange(len(ts)), k - 1], peak, g[np.arange(len(ts)), k + 1]
        denom = (gl - 2 * gc + gr)
        sub = np.where(np.abs(denom) > 1e-6, 0.5 * (gl - gr) / denom, 0.0)
        o = offs[k] + np.clip(sub, -0.5, 0.5)
        keep = peak > 3.0
        if keep.sum() < 12:
            lines.append(None); continue
        pts = (base + o[:, None] * n[None, :])[keep].astype(np.float32)
        ln = None
        for _ in range(2):
            vx, vy, x0, y0 = cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).flatten()
            d = np.abs((pts[:, 0] - x0) * vy - (pts[:, 1] - y0) * vx)
            inl = d <= max(1.5, 0.0015 * diag)
            if inl.sum() < max(10, 0.35 * len(ts)):
                ln = None; break
            ln = (vx, vy, x0, y0)
            pts = pts[inl]
        lines.append(ln)
    out = quad.astype(np.float64).copy()
    for i in range(4):
        a, b = lines[(i - 1) % 4], lines[i]
        if a is None or b is None:
            continue
        ax, ay, ax0, ay0 = a; bx, by, bx0, by0 = b
        det = ax * (-by) - ay * (-bx)
        if abs(det) < 1e-3:
            continue
        rx, ry = bx0 - ax0, by0 - ay0
        t = (rx * (-by) - ry * (-bx)) / det
        cand = np.array([ax0 + t * ax, ay0 + t * ay])
        if np.hypot(*(cand - quad[i])) <= 0.03 * diag:
            out[i] = cand
    return out.astype(np.float32)


def compute_corners(frame, flicker=None, work_width=1600, detect_width=700):
    h, w = frame.shape[:2]
    s_work = min(1.0, work_width / float(w))
    work = frame if s_work >= 0.999 else cv2.resize(frame, (0, 0), fx=s_work, fy=s_work, interpolation=cv2.INTER_AREA)
    if flicker is not None and flicker_removal_enabled:
        work = flicker.process(work)
    wh, ww = work.shape[:2]
    s_det = detect_width / float(ww)
    small = cv2.resize(work, (0, 0), fx=s_det, fy=s_det, interpolation=cv2.INTER_AREA)
    rough = _detect_corners_by_threshold(small)
    if rough is None:
        rough = _detect_corners_by_edges(small)
    if rough is None:
        mx, my = w * 0.1, h * 0.1
        return f"{mx:.1f},{my:.1f},{w-mx:.1f},{my:.1f},{w-mx:.1f},{h-my:.1f},{mx:.1f},{h-my:.1f}", False
    rough = order_corners((rough / s_det).astype("float32"))
    try:
        gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
        rough = refine_quad(gray, rough)
    except Exception:
        pass
    full = rough / s_work
    full[:, 0] = np.clip(full[:, 0], 0, w); full[:, 1] = np.clip(full[:, 1], 0, h)
    full = order_corners(full.astype(np.float32))
    return ",".join(f"{p[0]:.1f},{p[1]:.1f}" for p in full), True


SCENE_CHANGE_THRESHOLD = 4.0


def _thumb(frame):
    return cv2.cvtColor(cv2.resize(frame, (40, 56), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)


def _thumb_diff(a, b):
    return float(np.mean(np.abs(a - b)))


def _corner_array(corners_str):
    return np.array([float(v) for v in corners_str.split(",")], dtype=np.float64).reshape(4, 2)


def _reset_camera_state():
    global latest_frame, stream_frame
    with frame_lock:
        latest_frame = None
    with stream_lock:
        stream_frame = None
    with crop_lock:
        crop_cache.update({"corners": None, "detected": False, "thumb": None, "stamp": 0.0, "stable": False})


def background_crop_loop():
    flicker = FlickerFilter(FLICKER_BANDS_VERTICAL)
    history = collections.deque(maxlen=5)
    ref_thumb = None
    last_measure = 0.0
    while is_running:
        with frame_lock:
            frame = latest_frame
        if frame is None:
            time.sleep(0.1)
            continue
        try:
            thumb = _thumb(frame)
            moved = ref_thumb is None or _thumb_diff(thumb, ref_thumb) > SCENE_CHANGE_THRESHOLD
            now = time.time()
            if moved:
                history.clear()
            if moved or len(history) < 3 or now - last_measure > 2.0:
                corners, detected = compute_corners(frame, flicker)
                history.append((corners, detected))
                ref_thumb, last_measure = thumb, now
            h, w = frame.shape[:2]
            arrays = [_corner_array(c) for c, _ in history]
            spread = max(float(np.abs(a - arrays[-1]).max()) for a in arrays)
            stable = len(arrays) >= 3 and spread < 0.005 * math.hypot(w, h)
            if stable:
                med = np.median(np.stack(arrays), axis=0)
                corners_out = ",".join(f"{p[0]:.1f},{p[1]:.1f}" for p in med)
            else:
                corners_out = history[-1][0]
            with crop_lock:
                crop_cache.update({"corners": corners_out, "detected": history[-1][1], "thumb": ref_thumb,
                                   "stamp": now, "stable": stable})
        except Exception:
            pass
        time.sleep(0.15)


def build_capture_payload():
    with capture_lock:
        with frame_lock:
            frame = latest_frame
        if frame is None:
            return None
        with crop_lock:
            snap = dict(crop_cache)
        fresh = (snap["corners"] is not None and snap["thumb"] is not None
                 and time.time() - snap["stamp"] < 3.0
                 and _thumb_diff(_thumb(frame), snap["thumb"]) <= SCENE_CHANGE_THRESHOLD * 1.5)
        if fresh:
            corners_str, detected = snap["corners"], snap["detected"]
        else:
            corners_str, detected = compute_corners(frame, capture_flicker)
        still = capture_flicker.process(frame, passes=3) if flicker_removal_enabled else frame
        params = [int(cv2.IMWRITE_JPEG_QUALITY), CAPTURE_JPEG_QUALITY]
        if hasattr(cv2, "IMWRITE_JPEG_SAMPLING_FACTOR"):
            params += [int(cv2.IMWRITE_JPEG_SAMPLING_FACTOR), 0x111111]   # 4:4:4 - no colour smearing on ink
        ok, jpeg = cv2.imencode(".jpg", still, params)
        if not ok:
            return None
        return {
            "type": "capture_result",
            "image": base64.b64encode(jpeg.tobytes()).decode("utf-8"),
            "corners": corners_str,
            "detected": detected,
        }


capture_flicker = FlickerFilter(FLICKER_BANDS_VERTICAL)


class WebcamTrack(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.last_time = time.time()

    async def recv(self):
        now = time.time()
        duration = (1.0 / 2.0) if video_stream_paused else 1.0 / get_quality()["fps"]
        elapsed = now - self.last_time
        if elapsed < duration:
            await asyncio.sleep(duration - elapsed)
        self.last_time = time.time()

        pts, time_base = await self.next_timestamp()
        q = get_quality()
        target_w = q["w"]

        with stream_lock:
            frame = stream_frame
        if frame is None:
            with frame_lock:
                raw = latest_frame
            frame = raw if raw is not None else np.zeros((target_w * 9 // 16, target_w, 3), dtype=np.uint8)
            if frame.shape[1] > target_w:
                h, w = frame.shape[:2]
                frame = cv2.resize(frame, (target_w, int((target_w / w) * h)), interpolation=cv2.INTER_AREA)

        video_frame = VideoFrame.from_ndarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), format="rgb24")
        video_frame.pts = pts
        video_frame.time_base = time_base
        return video_frame


def _publish_stream_frame(frame, flicker):
    global stream_frame
    try:
        q = get_quality()
        roi = stream_roi
        if roi is not None:
            _seq, rx, ry, rs = roi
            fh, fw = frame.shape[:2]
            cw, ch = max(64, int(fw * rs) // 2 * 2), max(64, int(fh * rs) // 2 * 2)
            x0 = min(max(0, int(rx * fw)), max(0, fw - cw))
            y0 = min(max(0, int(ry * fh)), max(0, fh - ch))
            frame = frame[y0:y0 + ch, x0:x0 + cw]
        h, w = frame.shape[:2]
        scale = min(1.0, q["w"] / w, q["h"] / h)
        sf = frame
        if scale < 1.0:
            nw, nh = int(w * scale) // 2 * 2, int(h * scale) // 2 * 2      # encoders need even sizes
            sf = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
        if flicker_removal_enabled:
            sf = flicker.process(sf)
        amount = q["sharpen"]
        if amount > 0:
            blur = cv2.GaussianBlur(sf, (0, 0), 1.2)
            sf = cv2.addWeighted(sf, 1.0 + amount, blur, -amount, 0)
        # Freeze sensor noise: unchanged pixels are copied from the previous frame so the encoder sees a
        # truly static picture (tiny frames), while real changes (pen strokes, paper moving) pass through.
        prev = _stream_prev[0]
        if prev is not None and prev.shape == sf.shape:
            still = (cv2.absdiff(sf, prev).max(axis=2) <= STREAM_NOISE_GATE).astype(np.uint8) * 255
            sf = np.ascontiguousarray(sf)
            cv2.copyTo(prev, still, sf)
        _stream_prev[0] = sf.copy()
        with stream_lock:
            stream_frame = sf
        roi_published_seq[0] = roi[0] if roi is not None else 0
    except Exception:
        pass


def _open_camera(cam_idx):
    cap = cv2.VideoCapture(cam_idx, cv2.CAP_DSHOW)
    # MJPG lets the USB camera deliver its full resolution at a usable frame rate (the default YUY2
    # format is bandwidth-limited and makes the driver fall back to a small, blurry mode).
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 4000)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 3000)
    try:
        print(f"Camera mode: {int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}")
    except Exception:
        pass
    return cap


def camera_loop(cam_idx):
    global latest_frame, camera, is_running, open_camera_settings_requested, camera_ready
    camera = _open_camera(cam_idx)
    camera_ready = False

    time.sleep(1.0)
    stream_flicker = FlickerFilter(FLICKER_BANDS_VERTICAL, announce=True)
    last_ok = time.time()
    announced = False
    warned = False

    while is_running:
        cap = camera
        if cap is None:
            break
        try:
            if open_camera_settings_requested:
                open_camera_settings_requested = False
                cap.set(cv2.CAP_PROP_SETTINGS, 1)
            success, frame = cap.read()
        except Exception:
            success, frame = False, None
        if success:
            rotated = cv2.rotate(frame, camera_rotation)
            with frame_lock:
                latest_frame = rotated
            if not video_stream_paused:
                _publish_stream_frame(rotated, stream_flicker)
            last_ok = time.time()
            if not announced:
                announced = True
                camera_ready = True
                print("Camera connected - live feed is streaming to the phone app.")
            elif warned:
                warned = False
                camera_ready = True
                print("Camera recovered.")
        else:
            time.sleep(0.05)
            stalled = time.time() - last_ok
            opened = False
            try:
                opened = cap.isOpened()
            except Exception:
                pass
            if stalled > (6.0 if opened else 2.5):
                # USB glitch / camera unplugged and plugged back: open it again, keep trying forever.
                if not warned:
                    warned = True
                    camera_ready = False
                    print("Camera is not delivering frames - trying to re-open it...")
                try:
                    cap.release()
                except Exception:
                    pass
                time.sleep(1.0)
                if not is_running:
                    break
                camera = _open_camera(cam_idx)
                last_ok = time.time() - 3.0     # give the re-opened camera a few seconds before the next retry
        time.sleep(0.02)
    camera_ready = False
    if camera:
        try:
            camera.release()
        except Exception:
            pass
        camera = None


# ---------------------------------------------------------------------------
# ICE (STUN / TURN) PROFILES
# aiortc can use only ONE STUN server and ONE TURN server per connection (the first of each in the list),
# and a TURN server that is unreachable can block candidate gathering for ~30 s.  So the host owns
# several complete profiles and walks through them (fast ones first) until one really connects; the
# profile that worked is remembered and used first next time.  Each attempt is time-limited.
#   - UDP is fastest, TLS on port 443 passes almost every firewall / campus network,
#   - the last two profiles need no relay at all (same network, or a phone with a public address).
# ---------------------------------------------------------------------------
TURN_USER = os.environ.get("TURN_USER", "")
TURN_PASS = os.environ.get("TURN_PASS", "")
ICE_PROFILES = [
    ("STUN google + TURN udp/80",        "stun:stun.l.google.com:19302", "turn:standard.relay.metered.ca:80"),
    ("STUN cloudflare + TURN tls/443",   "stun:stun.cloudflare.com:3478", "turns:standard.relay.metered.ca:443?transport=tcp"),
    ("STUN metered + TURN tcp/443",      "stun:stun.relay.metered.ca:80", "turn:standard.relay.metered.ca:443?transport=tcp"),
    ("STUN metered + TURN tcp/80",       "stun:stun.relay.metered.ca:80", "turn:standard.relay.metered.ca:80?transport=tcp"),
    ("STUN only (no relay)",             "stun:stun.l.google.com:19302", None),
    ("direct only (no STUN / TURN)",     None, None),
]
GATHER_TIMEOUT_SEC = 6.0          # max time one profile may take to gather its network candidates
ICE_CONNECT_GRACE_SEC = 25.0      # a profile that has not connected after this long counts as failed


def _build_peer_connection(profile_idx):
    _label, stun, turn = ICE_PROFILES[profile_idx]
    servers = []
    if stun:
        servers.append(RTCIceServer(urls=[stun]))
    if turn and TURN_USER and TURN_PASS:
        servers.append(RTCIceServer(urls=[turn], username=TURN_USER, credential=TURN_PASS))
    return RTCPeerConnection(configuration=RTCConfiguration(iceServers=servers))


async def _ack_roi(websocket, seq, x, y, s):
    """Tell the phone once a stream frame cut with this zoom region has been published."""
    want = seq if s < 0.98 else 0
    for _ in range(40):                       # up to ~2 s
        if roi_published_seq[0] == want:
            break
        await asyncio.sleep(0.05)
    try:
        await websocket.send(json.dumps({"type": "roi_applied", "seq": seq, "x": x, "y": y, "s": s}))
    except Exception:
        pass


def _status_json(kind="host_status"):
    return json.dumps({"type": kind, "machine": bool(machine_connected), "camera": bool(camera_ready)})


class HostPeer:
    """The host's WebRTC side. Offers are handled in a background task, so the signalling loop never blocks
    (captures, quality changes and candidates are always answered at once, however slow STUN/TURN is)."""

    def __init__(self):
        self._send = None
        self.pc = None
        self.offer_sdp = None          # offer the current pc answers
        self.answer_json = None
        self.wanted_offer = None       # newest offer received (may still be building)
        self.worker = None
        self.pending_cands = []
        self.good_idx = None           # profile that last reached "connected"
        self.attempt_idx = None
        self.attempt_ok = True

    def bind(self, send):
        self._send = send

    async def _say(self, text):
        try:
            if self._send:
                await self._send(text)
        except Exception:
            pass

    async def close(self):
        if self.worker:
            self.worker.cancel()
        pc, self.pc = self.pc, None
        if pc:
            try:
                await pc.close()
            except Exception:
                pass

    def on_offer(self, sdp):
        global video_stream_paused, stream_roi
        video_stream_paused = False
        stream_roi = None
        pc = self.pc
        if (sdp == self.offer_sdp and self.answer_json and pc is not None
                and getattr(pc, "connectionState", "new") not in ("closed", "failed")):
            asyncio.ensure_future(self._say(self.answer_json))      # same offer again: just repeat the answer
            return
        if sdp == self.wanted_offer and self.worker is not None and not self.worker.done():
            return                                                  # already building the answer for it
        self.wanted_offer = sdp
        self.pending_cands = []
        if self.worker is not None and not self.worker.done():
            self.worker.cancel()
        self.worker = asyncio.ensure_future(self._build(sdp))

    async def on_candidate(self, data):
        if self.pc is not None and self.offer_sdp == self.wanted_offer and self.answer_json:
            await self._add_candidate(self.pc, data)
        elif len(self.pending_cands) < 300:
            self.pending_cands.append(data)

    @staticmethod
    async def _add_candidate(pc, data):
        try:
            candidate = candidate_from_sdp(data["candidate"])
            candidate.sdpMid, candidate.sdpMLineIndex = data["sdpMid"], data["sdpMLineIndex"]
            await pc.addIceCandidate(candidate)
        except Exception:
            pass

    def _order(self):
        n = len(ICE_PROFILES)
        if self.good_idx is not None:
            start = self.good_idx
        elif self.attempt_idx is not None and not self.attempt_ok:
            start = (self.attempt_idx + 1) % n       # the last profile never connected: try the next one
        else:
            start = 0
        return [(start + k) % n for k in range(n)]

    async def _build(self, sdp):
        old, self.pc, self.answer_json, self.offer_sdp = self.pc, None, None, None
        if old is not None:
            try:
                await old.close()
            except Exception:
                pass
        pc = None
        chosen = None
        for idx in self._order():
            label = ICE_PROFILES[idx][0]
            pc = _build_peer_connection(idx)
            try:
                pc.addTrack(WebcamTrack())
                await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="offer"))
                answer = await pc.createAnswer()
                await asyncio.wait_for(pc.setLocalDescription(answer), timeout=GATHER_TIMEOUT_SEC)
                chosen = idx
                break
            except asyncio.CancelledError:
                try:
                    await pc.close()
                except Exception:
                    pass
                raise
            except Exception as e:
                reason = "timed out" if isinstance(e, asyncio.TimeoutError) else str(e)[:90]
                print(f"Network profile '{label}' failed ({reason}); trying the next one...")
                self.attempt_idx, self.attempt_ok = idx, False     # a restarted build continues after this profile
                try:
                    await pc.close()
                except Exception:
                    pass
                pc = None
        if pc is None or chosen is None:
            print("No network profile could be prepared - waiting for the phone to retry.")
            return

        self.pc = pc
        self.attempt_idx, self.attempt_ok = chosen, False
        label = ICE_PROFILES[chosen][0]
        state = {"t0": time.time()}

        @pc.on("connectionstatechange")
        def _on_state():
            st = pc.connectionState
            if self.pc is not pc:
                return
            if st == "connected":
                self.attempt_ok = True
                self.good_idx = chosen
                print(f"Phone connected - live feed streaming  ({label}).")
            elif st == "failed":
                self.attempt_ok = False
                if self.good_idx == chosen:
                    self.good_idx = None
                print(f"Phone connection failed ({label}).")

        self.answer_json = json.dumps({"sdp": pc.localDescription.sdp, "type": pc.localDescription.type})
        self.offer_sdp = sdp
        await self._say(self.answer_json)
        await self._say(_status_json())
        queued, self.pending_cands = self.pending_cands, []
        for c in queued:
            await self._add_candidate(pc, c)


async def _status_pusher(websocket):
    """Tells the phone whether the camera / machine are ready, whenever it changes (and every 15 s)."""
    last, last_sent = None, 0.0
    while True:
        cur = (bool(machine_connected), bool(camera_ready))
        if cur != last or time.time() - last_sent > 15:
            try:
                await websocket.send(_status_json())
            except Exception:
                return
            last, last_sent = cur, time.time()
        await asyncio.sleep(1.0)


async def run_webrtc_signaling():
    global is_running, video_stream_paused, current_quality, stream_roi
    peer = HostPeer()
    backoff = 1.0
    was_up = False
    while is_running:
        pusher = None
        try:
            async with websockets.connect(WS_URL, ping_interval=20, ping_timeout=20, open_timeout=60,
                                          max_size=16 * 1024 * 1024) as websocket:
                backoff = 1.0
                if not was_up:
                    print("Connected to the relay server.")
                was_up = True
                peer.bind(websocket.send)
                # Tell any waiting phone "the host is online now" so it re-sends its offer at once.
                await websocket.send(_status_json("host_ready"))
                pusher = asyncio.ensure_future(_status_pusher(websocket))
                async for message in websocket:
                    if not is_running:
                        break
                    try:
                        data = json.loads(message)
                        msg_type = data.get("type")
                        if msg_type == "offer":
                            peer.on_offer(data["sdp"])
                            await websocket.send(_status_json())
                        elif msg_type == "candidate":
                            await peer.on_candidate(data)
                        elif msg_type == "stream_control":
                            video_stream_paused = bool(data.get("paused", False))
                            print(f"Stream {'paused' if video_stream_paused else 'resumed'} (from phone).")
                        elif msg_type == "roi":
                            seq = int(data.get("seq", 0))
                            rs = float(data.get("s", 1.0))
                            rx = float(data.get("x", 0.0))
                            ry = float(data.get("y", 0.0))
                            if rs >= 0.98:
                                stream_roi = None
                                rx = ry = 0.0
                                rs = 1.0
                            else:
                                rs = max(0.1, rs)
                                rx = min(max(0.0, rx), 1.0 - rs)
                                ry = min(max(0.0, ry), 1.0 - rs)
                                stream_roi = (seq, rx, ry, rs)
                            _stream_prev[0] = None          # never blend pixels of a different region
                            asyncio.ensure_future(_ack_roi(websocket, seq, rx, ry, rs))
                        elif msg_type == "quality":
                            preset = STREAM_QUALITY_PRESETS.get(data.get("level", ""))
                            if preset:
                                with quality_lock:
                                    current_quality = preset
                                apply_encoder_bitrate(preset)
                                print(f"Stream quality set to {data.get('level')} (from phone).")
                        elif msg_type == "capture":
                            payload = await asyncio.get_running_loop().run_in_executor(None, build_capture_payload)
                            if payload is not None:
                                await websocket.send(json.dumps(payload))
                    except Exception as e:
                        # one bad message must never drop the connection
                        print(f"Signalling message ignored ({type(e).__name__}: {str(e)[:80]})")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if was_up:
                print(f"Relay server connection lost ({type(e).__name__}); reconnecting...")
                was_up = False
        finally:
            if pusher is not None:
                pusher.cancel()
        if is_running:
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 5.0)
    await peer.close()


class JobControl:
    def __init__(self):
        self.lock = threading.Lock()
        self.paused = False
        self.pause_requested = False
        self.abort_requested = False


def check_job_status(session, document_id):
    resp = session.get(f"{RENDER_URL}/api/documents/{document_id}/cancel-status", timeout=4)
    resp.raise_for_status()
    data = resp.json()
    return data.get("cancelRequested", False), data.get("pauseRequested", False)


def _move_pen(streamer, lines, stop_requested, timeout=8.0):
    """Move the pen with plain ABSOLUTE G-code (no $J jogging, works on every GRBL
    version) and wait until the move has really finished. Retries once on a GRBL error."""
    for _attempt in range(2):
        errors_before = streamer.error_count
        if not streamer.send("G90", abort_check=stop_requested):
            return False
        for l in lines:
            if not streamer.send(l, abort_check=stop_requested):
                return False
        streamer.drain(abort_check=stop_requested, timeout=timeout)
        streamer.wait_idle(abort_check=stop_requested, timeout=timeout)
        if streamer.error_count == errors_before:
            return True
        time.sleep(0.2)
    return False


def _park_for_pause(streamer, control, stop_requested, pen_is_down):
    print("Pause requested - finishing active moves and lifting the pen in place...")
    streamer.drain(abort_check=stop_requested, timeout=10.0)
    streamer.wait_idle(abort_check=stop_requested, timeout=8.0)
    if pen_is_down and not stop_requested():
        _move_pen(streamer, pen_up_lines(), stop_requested)
    with control.lock:
        control.paused = True
    print("Job paused in place.")
    while control.pause_requested and not stop_requested():
        time.sleep(0.05)

    # RESUME: if the pen was down when we paused, ALWAYS send an explicit absolute
    # pen-down move (even if the lift seemed to fail), so the pen is guaranteed to be
    # back on the paper before drawing continues. Previously a relative $J jog was used
    # and a failed jog left the pen in the air while the plotter kept moving.
    if pen_is_down and not stop_requested():
        lowered = False
        for _ in range(3):
            if _move_pen(streamer, pen_down_lines(), stop_requested):
                lowered = True
                break
            time.sleep(0.3)
        if not lowered and not stop_requested():
            with control.lock:
                control.paused = False
            raise RuntimeError("Could not lower the pen after resume - stopping so nothing is drawn in the air")
        time.sleep(0.1)
    with control.lock:
        control.paused = False
    if not stop_requested():
        print("Job resumed - continuing drawing from current location.")


def start_status_watcher(ser, document_id, control: JobControl, stop_event: threading.Event, streamer):
    def watch():
        session = requests.Session()
        while not stop_event.is_set():
            try:
                aborted, paused = check_job_status(session, document_id)
                with control.lock:
                    if aborted:
                        control.abort_requested = True
                        control.pause_requested = False
                    else:
                        control.pause_requested = paused
            except Exception:
                pass
            time.sleep(0.15)
    threading.Thread(target=watch, daemon=True).start()


def send_line(ser, line, expect_ok=True):
    with ser_lock: ser.write((line + "\n").encode())
    if expect_ok:
        resp = ser.readline().decode(errors="replace").strip()
        if resp.lower().startswith("error"): raise RuntimeError(f"Error on '{line}': {resp}")
        return resp
    return None


def flush_serial(ser, quiet_period=0.15, max_wait=2.0):
    end_by, last_data_at = time.time() + max_wait, time.time()
    while time.time() < end_by:
        if ser.in_waiting:
            ser.read(ser.in_waiting)
            last_data_at = time.time()
        elif time.time() - last_data_at > quiet_period: return
        time.sleep(0.02)


class GrblStreamer:
    RX_BUFFER_SIZE = 120

    def __init__(self, ser):
        self.ser = ser
        self.pending = collections.deque()
        self.pending_bytes = 0
        self._rx = bytearray()
        self.last_status = ""
        self.error_count = 0

    def reset(self):
        self.pending.clear()
        self.pending_bytes = 0
        self._rx.clear()
        self.last_status = ""

    def _retire(self):
        if self.pending:
            size, text = self.pending.popleft()
            self.pending_bytes -= size
            return text
        return "?"

    def poll(self, wait=0.0):
        if wait and not self.ser.in_waiting:
            time.sleep(wait)
        n = self.ser.in_waiting
        if n:
            self._rx.extend(self.ser.read(n))
        while True:
            nl = self._rx.find(b"\n")
            if nl < 0:
                break
            resp = bytes(self._rx[:nl]).decode(errors="replace").strip()
            del self._rx[:nl + 1]
            low = resp.lower()
            if low.startswith("ok"):
                self._retire()
            elif low.startswith("error"):
                text = self._retire()
                self.error_count += 1
                print(f"G-CODE COMMAND FAILED: {text}  ->  {resp}")
            elif low.startswith("alarm"):
                raise RuntimeError(f"GRBL {resp}")
            elif resp.startswith("<"):
                self.last_status = resp

    def send(self, line, abort_check=None):
        data = (line + "\n").encode()
        size = len(data)
        while self.pending and self.pending_bytes + size > self.RX_BUFFER_SIZE:
            if abort_check and abort_check():
                return False
            self.poll(wait=0.002)
        with ser_lock:
            self.ser.write(data)
        self.pending.append((size, line))
        self.pending_bytes += size
        self.poll()
        return True

    def drain(self, abort_check=None, timeout=None):
        end = None if timeout is None else time.time() + timeout
        while self.pending:
            if abort_check and abort_check():
                return False
            if end is not None and time.time() > end:
                return False
            self.poll(wait=0.005)
        return True

    def wait_idle(self, abort_check=None, timeout=8.0):
        end = time.time() + timeout
        while time.time() < end:
            if abort_check and abort_check():
                return False
            self.last_status = ""
            with ser_lock:
                self.ser.write(b"?")
            t0 = time.time()
            while time.time() - t0 < 0.3 and not self.last_status:
                self.poll(wait=0.01)
            if self.last_status.startswith("<Idle"):
                return True
            time.sleep(0.05)
        return False


def pen_up_lines(): return [f"G1 Z{PEN_UP_Z:.2f} F{PEN_UP_FEED_RATE}"]
def pen_down_lines(): return [f"G1 Z{PEN_DOWN_Z:.2f} F{PEN_MOVE_FEED_RATE}"]


def _dedupe(points, tol):
    out = [points[0]]
    for p in points[1:]:
        if math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) >= tol:
            out.append(p)
    return out


def _light_smooth(points):
    if len(points) < 3:
        return list(points)
    out = [points[0]]
    for i in range(1, len(points) - 1):
        out.append((0.25 * points[i - 1][0] + 0.5 * points[i][0] + 0.25 * points[i + 1][0],
                    0.25 * points[i - 1][1] + 0.5 * points[i][1] + 0.25 * points[i + 1][1]))
    out.append(points[-1])
    return out


def simplify_points(points, tolerance):
    n = len(points)
    if n < 3:
        return list(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        s, e = stack.pop()
        sx, sy = points[s]
        dx, dy = points[e][0] - sx, points[e][1] - sy
        seg_len = math.hypot(dx, dy)
        max_d, idx = 0.0, -1
        for i in range(s + 1, e):
            px, py = points[i]
            d = math.hypot(px - sx, py - sy) if seg_len == 0 else abs(dy * (px - sx) - dx * (py - sy)) / seg_len
            if d > max_d:
                max_d, idx = d, i
        if idx != -1 and max_d > tolerance:
            keep[idx] = True
            stack.append((s, idx)); stack.append((idx, e))
    return [p for p, k in zip(points, keep) if k]


def _lerp(a, b, u):
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)


def _centripetal_segment(p0, p1, p2, p3, count):
    def knot(t, a, b):
        return t + max(math.hypot(b[0] - a[0], b[1] - a[1]), 1e-6) ** 0.5
    t0 = 0.0; t1 = knot(t0, p0, p1); t2 = knot(t1, p1, p2); t3 = knot(t2, p2, p3)
    out = []
    for k in range(1, count + 1):
        t = t1 + (t2 - t1) * k / count
        a1 = _lerp(p0, p1, (t - t0) / (t1 - t0)); a2 = _lerp(p1, p2, (t - t1) / (t2 - t1)); a3 = _lerp(p2, p3, (t - t2) / (t3 - t2))
        b1 = _lerp(a1, a2, (t - t0) / (t2 - t0)); b2 = _lerp(a2, a3, (t - t1) / (t3 - t1))
        out.append(_lerp(b1, b2, (t - t1) / (t2 - t1)))
    return out


def smooth_and_resample(points, spacing_mm):
    if len(points) < 3:
        return list(points)
    first = (2 * points[0][0] - points[1][0], 2 * points[0][1] - points[1][1])
    last = (2 * points[-1][0] - points[-2][0], 2 * points[-1][1] - points[-2][1])
    padded = [first] + list(points) + [last]
    res = [points[0]]
    for i in range(1, len(padded) - 2):
        p0, p1, p2, p3 = padded[i - 1], padded[i], padded[i + 1], padded[i + 2]
        steps = max(1, int(math.ceil(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / spacing_mm)))
        res.extend(_centripetal_segment(p0, p1, p2, p3, steps))
    return res


def _resample_uniform(arr, step):
    d = np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1]))
    s = np.concatenate([[0.0], np.cumsum(d)])
    total = s[-1]
    if total < step * 2:
        return arr
    n = int(round(total / step))
    t = np.linspace(0.0, total, n + 1)
    return np.stack([np.interp(t, s, arr[:, 0]), np.interp(t, s, arr[:, 1])], axis=1)


def _gaussian_smooth_path(arr, step, sigma):
    n = len(arr)
    r = int(math.ceil(3.0 * sigma / step))
    r = min(r, n - 1)
    if n < 3 or r < 1:
        return arr
    x = np.arange(-r, r + 1) * step / sigma
    k = np.exp(-0.5 * x * x); k /= k.sum()
    out = np.empty_like(arr)
    for c in range(2):
        v = arr[:, c]
        left = 2 * v[0] - v[1:r + 1][::-1]
        right = 2 * v[-1] - v[-r - 1:-1][::-1]
        out[:, c] = np.convolve(np.concatenate([left, v, right]), k, mode="valid")
    return out


def _limit_segment_length(points, max_len):
    out = [points[0]]
    for p in points[1:]:
        q = out[-1]
        d = math.hypot(p[0] - q[0], p[1] - q[1])
        if d > max_len:
            n = int(math.ceil(d / max_len))
            for j in range(1, n):
                out.append(_lerp(q, p, j / n))
        out.append(p)
    return out


def drop_tiny_segments(points, min_len):
    if len(points) < 3:
        return list(points)
    out = [points[0]]
    for p in points[1:-1]:
        if math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) >= min_len:
            out.append(p)
    last = points[-1]
    if len(out) > 1 and math.hypot(last[0] - out[-1][0], last[1] - out[-1][1]) < min_len:
        out[-1] = last
    else:
        out.append(last)
    return out


def prepare_stroke(points_mm):
    pts = _dedupe(points_mm, 0.02)
    if len(pts) < 2:
        return pts
    if len(pts) == 2:
        return _limit_segment_length(pts, MAX_SEGMENT_MM)
    pts = _light_smooth(pts)
    dense = np.asarray(smooth_and_resample(pts, RESAMPLE_STEP_MM), dtype=np.float64)
    dense = _resample_uniform(dense, RESAMPLE_STEP_MM)
    dense = _gaussian_smooth_path(dense, RESAMPLE_STEP_MM, SMOOTH_SIGMA_MM)
    out = [tuple(p) for p in dense]
    out = simplify_points(out, FLATNESS_TOLERANCE_MM)
    out = _limit_segment_length(out, MAX_SEGMENT_MM)
    return drop_tiny_segments(out, MIN_SEGMENT_MM)


def plan_feeds(pts):
    n = len(pts)
    feeds = [DRAW_FEED_RATE] * n
    if n < 3:
        return feeds
    P = np.asarray(pts, dtype=np.float64)
    seg = np.diff(P, axis=0)
    ln = np.hypot(seg[:, 0], seg[:, 1])
    s = np.concatenate([[0.0], np.cumsum(ln)])
    ang = np.arctan2(seg[:, 1], seg[:, 0])
    turn = np.zeros(n)
    d = np.diff(ang)
    d = (d + np.pi) % (2 * np.pi) - np.pi
    turn[1:-1] = np.abs(d)
    T = np.cumsum(turn)
    lo = np.searchsorted(s, s - CURVE_WINDOW_MM, side="left")
    hi = np.minimum(np.searchsorted(s, s + CURVE_WINDOW_MM, side="right"), n - 1)
    length = np.maximum(s[hi] - s[lo], 1e-3)
    kappa = np.maximum((T[hi] - T[lo]) / length, 1e-6)
    v = np.clip(np.sqrt(LATERAL_ACCEL_MM_S2 / kappa), CORNER_FEED_RATE / 60.0, DRAW_FEED_RATE / 60.0)
    v[0] = min(v[0], DRAW_FEED_RATE / 60.0); v[-1] = min(v[-1], DRAW_FEED_RATE / 60.0)
    for i in range(1, n):
        v[i] = min(v[i], math.sqrt(v[i - 1] ** 2 + 2 * FEED_RAMP_MM_S2 * ln[i - 1]))
    for i in range(n - 2, -1, -1):
        v[i] = min(v[i], math.sqrt(v[i + 1] ** 2 + 2 * FEED_RAMP_MM_S2 * ln[i]))
    for i in range(1, n):
        f = min(v[i - 1], v[i]) * 60.0
        f = max(CORNER_FEED_RATE, int(round(f / FEED_QUANTUM) * FEED_QUANTUM))
        feeds[i] = min(DRAW_FEED_RATE, f)
    return feeds


def strokes_to_gcode(strokes):
    lines = ["G21", "G90", "G94"] + pen_up_lines()
    for stroke in strokes:
        if not stroke: continue
        raw = []
        for p in stroke:
            x_mm = (p["x"] * PTS_TO_MM * X_SCALE) + X_OFFSET_MM
            y_mm = min(0.0, -(p["y"] * PTS_TO_MM * Y_SCALE) + Y_OFFSET_MM)
            raw.append((x_mm, y_mm))
        pts = prepare_stroke(raw)
        if not pts: continue

        lines.append(f"G1 X{pts[0][0]:.3f} Y{pts[0][1]:.3f} F{TRAVEL_FEED_RATE}")
        lines += pen_down_lines()
        if PEN_SETTLE_SEC > 0:
            lines.append(f"G4 P{PEN_SETTLE_SEC:.2f}")

        feeds = plan_feeds(pts)
        last_feed = None
        for i in range(1, len(pts)):
            f = feeds[i]
            suffix = f" F{f}" if f != last_feed else ""
            lines.append(f"G1 X{pts[i][0]:.3f} Y{pts[i][1]:.3f}{suffix}")
            last_feed = f
        lines += pen_up_lines()
    lines.append(f"G1 X0 Y0 F{TRAVEL_FEED_RATE}")
    return lines


def test_frame_strokes():
    def pt(x_mm, y_mm):
        return {"x": x_mm / PTS_TO_MM, "y": y_mm / PTS_TO_MM}
    L, T, R, B = 10.0, 10.0, 200.0, 287.0
    corners = [(L, T), (R, T), (R, B), (L, B)]
    strokes = []
    for (x, y), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        strokes.append([pt(x, y), pt(x2, y2)])
    for x, y in corners:
        strokes.append([pt(x - 4, y), pt(x + 4, y)])
        strokes.append([pt(x, y - 4), pt(x, y + 4)])
    return strokes


def run_test_frame(streamer):
    stop = lambda: not is_running
    for line in strokes_to_gcode(test_frame_strokes()):
        if not streamer.send(line, abort_check=stop):
            return
    streamer.drain(abort_check=stop)
    print("Test frame drawn.")


def abort_job(ser, streamer, session, doc_id):
    with ser_lock: ser.write(bytes([0x18]))
    flush_serial(ser)
    streamer.reset()
    send_line(ser, "$X", expect_ok=False)
    flush_serial(ser, quiet_period=0.1, max_wait=0.5)
    send_line(ser, "G90")
    for l in pen_up_lines(): send_line(ser, l)
    send_line(ser, f"G1 X0 Y0 F{TRAVEL_FEED_RATE}")
    send_line(ser, "G91")
    send_line(ser, f"G1 Z{FIXED_CALIBRATION_DOWN_MM} F{PEN_MOVE_FEED_RATE}")
    send_line(ser, "G90")
    send_line(ser, "G92 Z0", expect_ok=False)
    flush_serial(ser, quiet_period=0.1, max_wait=0.5)
    session.post(f"{RENDER_URL}/api/documents/{doc_id}/cancelled", timeout=5)


def plotter_loop(com_port, on_ready_callback, on_error_callback):
    global is_running, active_serial, machine_connected
    machine_connected = False
    try:
        if active_serial is not None and active_serial.is_open:
            try:
                active_serial.close()
            except Exception:
                pass
        ser = None
        for _attempt in range(4):          # Windows can take a moment to free a just-closed port
            try:
                ser = serial.Serial(com_port, 115200, timeout=5)
                break
            except serial.SerialException as open_err:
                if _attempt == 3:
                    raise Exception(f"{open_err}  -  close any other program using {com_port} "
                                    f"(Arduino IDE, serial monitor, a second copy of this app) and try again")
                time.sleep(1.0)
        active_serial = ser
        time.sleep(2)
        ser.read(500)
        ser.write(b"\r\n\r\n")
        time.sleep(0.5)
        ser.read(500)

        send_line(ser, "G92 X0 Y0", expect_ok=False)
        send_line(ser, "G91")
        send_line(ser, f"G1 Z{FIXED_CALIBRATION_DOWN_MM} F{PEN_MOVE_FEED_RATE}")
        send_line(ser, "G90")
        send_line(ser, "G92 Z0", expect_ok=False)
        # Keep stepper holding torque ON ($1=255) so the Z axis / spring-loaded pen
        # cannot drift while the job is paused.
        send_line(ser, "$1=255", expect_ok=False)
        flush_serial(ser, quiet_period=0.1, max_wait=0.5)

        print("Machine successfully initialized and calibrated.")
        machine_connected = True
        on_ready_callback()
    except Exception as e:
        print(f"CRITICAL SERIAL ERROR: Could not connect to {com_port}. Error: {e}")
        machine_connected = False
        on_error_callback(str(e))
        return

    session = requests.Session()
    streamer = GrblStreamer(ser)
    while is_running:
        try:
            if test_frame_requested.is_set():
                test_frame_requested.clear()
                run_test_frame(streamer)
            res = session.get(f"{RENDER_URL}/api/documents/pending", timeout=5)
            if res.status_code == 200 and res.json():
                job = res.json()[0]
                doc_id = job["documentId"]

                created_at_str = job.get("createdAt", "")
                is_stale = False
                if created_at_str:
                    try:
                        stamp = created_at_str.replace("Z", "+00:00")
                        created_dt = datetime.datetime.fromisoformat(stamp)
                        age_sec = (datetime.datetime.now(datetime.timezone.utc) - created_dt).total_seconds()
                        if age_sec > 60:
                            is_stale = True
                    except Exception:
                        pass

                if is_stale:
                    try:
                        session.post(f"{RENDER_URL}/api/documents/{doc_id}/ack", timeout=5)
                    except Exception:
                        pass
                    print(f"Stale job {doc_id} auto-discarded (>60s old).")
                    time.sleep(0.5)
                    continue

                session.post(f"{RENDER_URL}/api/documents/{doc_id}/ack", timeout=5)
                print(f"Job {doc_id} received. Translating to G-code...")
                gcode_lines = strokes_to_gcode(job["strokes"])
                print(f"G-code ready: {len(gcode_lines)} lines")
                flush_serial(ser, quiet_period=0.05, max_wait=0.2)
                streamer.reset()
                with ser_lock:
                    ser.write(b"~")

                control, stop_event = JobControl(), threading.Event()
                start_status_watcher(ser, doc_id, control, stop_event, streamer)
                stop_requested = lambda: control.abort_requested or not is_running

                failed = False
                try:
                    all_sent = True
                    pen_down_line, pen_up_line = pen_down_lines()[0], pen_up_lines()[0]
                    pen_is_down = False
                    for line in gcode_lines:
                        if control.pause_requested and not stop_requested():
                            _park_for_pause(streamer, control, stop_requested, pen_is_down)
                        if stop_requested():
                            all_sent = False
                            break
                        clean = line.split(";")[0].strip()
                        if not clean:
                            continue
                        if not streamer.send(clean, abort_check=stop_requested):
                            all_sent = False
                            break
                        if clean == pen_down_line:
                            pen_is_down = True
                        elif clean == pen_up_line:
                            pen_is_down = False
                    if all_sent:
                        streamer.drain(abort_check=stop_requested)
                except RuntimeError as e:
                    failed = True
                    print(f"PLOTTER STOPPED: {e}")
                finally:
                    stop_event.set()

                if control.abort_requested and is_running:
                    abort_job(ser, streamer, session, doc_id)
                elif is_running and not failed:
                    session.post(f"{RENDER_URL}/api/documents/{doc_id}/ack", timeout=5)
                    print(f"Job {doc_id} finished execution.")
        except requests.exceptions.RequestException:
            pass
        except Exception as e:
            print(f"UNEXPECTED PLOTTER ERROR: {e}")
            if isinstance(e, (serial.SerialException, OSError)):
                print("Serial link lost - trying to reconnect the machine...")
                machine_connected = False
                try:
                    ser.close()
                except Exception:
                    pass
                while is_running:
                    try:
                        ser = serial.Serial(com_port, 115200, timeout=5)
                        active_serial = ser
                        time.sleep(2)
                        ser.read(500)
                        ser.write(b"\r\n\r\n")
                        time.sleep(0.5)
                        ser.read(500)
                        send_line(ser, "$1=255", expect_ok=False)
                        streamer = GrblStreamer(ser)
                        print("Machine reconnected. If it was power-cycled, press Disconnect then Connect to reset the origin.")
                        machine_connected = True
                        break
                    except Exception as re_err:
                        print(f"Reconnect failed ({re_err}); retrying in 3 s...")
                        time.sleep(3.0)

        time.sleep(0.5)

    machine_connected = False
    with ser_lock:
        if active_serial:
            try:
                active_serial.close()
            except Exception:
                pass
            active_serial = None


class _QueueWriter:
    def __init__(self, q, original):
        self.q, self.original = q, original

    def write(self, text):
        if self.original is not None:
            try:
                self.original.write(text)
            except Exception:
                pass
        if text and text.strip():
            self.q.put(text.rstrip())

    def flush(self):
        if self.original is not None:
            try:
                self.original.flush()
            except Exception:
                pass


class Stepper(ctk.CTkFrame):
    def __init__(self, master, value, lo, hi, step, decimals, on_change):
        super().__init__(master, fg_color="transparent")
        self.lo, self.hi, self.step, self.decimals, self.on_change = lo, hi, step, decimals, on_change
        self.value = value
        self.var = tk.StringVar(value=self._fmt(value))

        btn = dict(width=34, height=34, corner_radius=8, fg_color=C_FIELD, hover_color=C_FIELD_HV,
                   text_color=C_TEXT, font=ctk.CTkFont(size=16, weight="bold"))
        self.minus = ctk.CTkButton(self, text="−", command=lambda: self.nudge(-1), **btn)
        self.plus = ctk.CTkButton(self, text="+", command=lambda: self.nudge(+1), **btn)
        self.entry = ctk.CTkEntry(self, textvariable=self.var, width=78, height=34, justify="center",
                                  corner_radius=8, border_width=0, fg_color=C_FIELD, text_color=C_TEXT,
                                  font=ctk.CTkFont(family="Consolas", size=13))
        self.minus.grid(row=0, column=0)
        self.entry.grid(row=0, column=1, padx=6)
        self.plus.grid(row=0, column=2)

        self.entry.bind("<Return>", self._commit)
        self.entry.bind("<FocusOut>", self._commit)

    def _fmt(self, v):
        return f"{v:.{self.decimals}f}"

    def get(self):
        return self.value

    def set(self, v):
        self.value = round(max(self.lo, min(self.hi, v)), 6)
        self.var.set(self._fmt(self.value))

    def nudge(self, direction):
        self.set(self.value + direction * self.step)
        self.on_change()

    def _commit(self, _event=None):
        try:
            self.set(float(self.var.get().replace(",", ".")))
        except ValueError:
            self.var.set(self._fmt(self.value))
        self.on_change()


class DocSignHostApp(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=C_BG)
        self.title("DocSign Host Controller")
        try:
            scale = self._get_window_scaling()
        except Exception:
            scale = 1.0
        height = int(min(760, (self.winfo_screenheight() - 90) / scale))
        self.geometry(f"1080x{max(560, height)}")
        self.minsize(960, 540)

        self.f_title = ctk.CTkFont(family="Segoe UI Semibold", size=22)
        self.f_h2 = ctk.CTkFont(family="Segoe UI Semibold", size=14)
        self.f_body = ctk.CTkFont(family="Segoe UI", size=13)
        self.f_small = ctk.CTkFont(family="Segoe UI", size=12)
        self.f_mono = ctk.CTkFont(family="Consolas", size=12)

        self.camera_map = {}
        self.port_map = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self.body = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self.body.grid(row=1, column=0, sticky="nsew")
        self.body.grid_columnconfigure((0, 1), weight=1, uniform="cols")
        self.body.grid_rowconfigure(1, weight=1)
        self._build_devices_card()
        self._build_tuning_card()
        self._build_actions_card()
        self._build_log_card()

        sys.stdout = _QueueWriter(LOG_QUEUE, sys.__stdout__)
        self.refresh_hardware(first_run=True)
        self.after(100, self._poll_log)
        self._center()

    def _center(self):
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        x = max(0, (self.winfo_screenwidth() - w) // 2)
        y = max(0, (self.winfo_screenheight() - h) // 3)
        self.geometry(f"+{x}+{y}")

    def _card(self, col, row, title, right_widget_factory=None, expand=False):
        card = ctk.CTkFrame(self.body, corner_radius=16, fg_color=C_CARD, border_width=1, border_color=C_BORDER)
        card.grid(row=row, column=col, sticky="nsew", padx=(20, 8) if col == 0 else (8, 20), pady=(0, 16))
        card.grid_columnconfigure(0, weight=1)
        head = ctk.CTkFrame(card, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(10, 2))
        head.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(head, text=title.upper(), font=ctk.CTkFont(family="Segoe UI Semibold", size=11),
                     text_color=C_MUTED).grid(row=0, column=0, sticky="w")
        if right_widget_factory:
            right_widget_factory(head).grid(row=0, column=1, sticky="e")
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 12))
        body.grid_columnconfigure(0, weight=1)
        if expand:
            card.grid_rowconfigure(1, weight=1)
        return body

    def _field_label(self, parent, text, row):
        ctk.CTkLabel(parent, text=text, font=self.f_small, text_color=C_MUTED, anchor="w").grid(
            row=row, column=0, sticky="w", pady=(6, 2))

    def _dropdown(self, parent, row, command=None):
        menu = ctk.CTkOptionMenu(
            parent, values=["—"], height=38, corner_radius=10, anchor="w", dynamic_resizing=False,
            fg_color=C_FIELD, button_color=C_FIELD_HV, button_hover_color=C_BORDER,
            text_color=C_TEXT, text_color_disabled=C_MUTED, font=self.f_body, dropdown_font=self.f_body,
            dropdown_fg_color=C_CARD, dropdown_hover_color=C_FIELD, dropdown_text_color=C_TEXT,
            command=command)
        menu.grid(row=row, column=0, sticky="ew")
        return menu

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=22, pady=(16, 12))
        header.grid_columnconfigure(1, weight=1)

        logo = ctk.CTkLabel(header, text="✒", width=46, height=46, corner_radius=13,
                            fg_color=C_ACCENT, text_color="#FFFFFF", font=ctk.CTkFont(size=22))
        logo.grid(row=0, column=0, rowspan=2, padx=(0, 14))
        ctk.CTkLabel(header, text="DocSign Host", font=self.f_title, text_color=C_TEXT, anchor="w").grid(
            row=0, column=1, sticky="sw")
        ctk.CTkLabel(header, text="Signature plotter & camera controller", font=self.f_small,
                     text_color=C_MUTED, anchor="w").grid(row=1, column=1, sticky="nw")

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.grid(row=0, column=2, rowspan=2, sticky="e")

        self.status_pill = ctk.CTkFrame(right, corner_radius=16, fg_color=C_FIELD, height=32)
        self.status_pill.grid(row=0, column=0, padx=(0, 8))
        self.status_dot = ctk.CTkLabel(self.status_pill, text="●", font=ctk.CTkFont(size=13), text_color=C_DANGER)
        self.status_dot.grid(row=0, column=0, padx=(12, 4), pady=5)
        self.status_text = ctk.CTkLabel(self.status_pill, text="Disconnected", font=self.f_small, text_color=C_TEXT)
        self.status_text.grid(row=0, column=1, padx=(0, 14), pady=5)

        self.theme_btn = ctk.CTkButton(right, text="◐", width=34, height=32, corner_radius=16,
                                       fg_color=C_FIELD, hover_color=C_FIELD_HV, text_color=C_TEXT,
                                       font=ctk.CTkFont(size=15), command=self._toggle_theme)
        self.theme_btn.grid(row=0, column=1)

    def _toggle_theme(self):
        ctk.set_appearance_mode("light" if ctk.get_appearance_mode() == "Dark" else "dark")

    def set_status(self, kind):
        color, text = STATUS_STYLES[kind]
        self.status_dot.configure(text_color=color)
        self.status_text.configure(text=text)

    def _build_devices_card(self):
        def refresh_btn(parent):
            self.refresh_btn = ctk.CTkButton(parent, text="⟳  Refresh", width=92, height=28, corner_radius=8,
                                             fg_color="transparent", hover_color=C_FIELD, text_color=C_ACCENT,
                                             font=self.f_small, command=self.refresh_hardware)
            return self.refresh_btn

        body = self._card(0, 0, "Devices", refresh_btn)

        self._field_label(body, "Webcam", 0)
        self.cam_menu = self._dropdown(body, 1)

        self._field_label(body, "Camera orientation", 2)
        self.rot_seg = ctk.CTkSegmentedButton(
            body, values=list(ROTATION_CHOICES.keys()), command=self._on_rotation_change, height=38,
            corner_radius=10, fg_color=C_SEG, unselected_color=C_SEG, unselected_hover_color=C_SEG_H,
            selected_color=C_ACCENT, selected_hover_color=C_ACCENT_H, text_color="#FFFFFF", font=self.f_body)
        self.rot_seg.grid(row=3, column=0, sticky="ew")
        self.rot_seg.set(list(ROTATION_CHOICES.keys())[0])

        self._field_label(body, "Machine port", 4)
        self.port_menu = self._dropdown(body, 5)

    def _on_rotation_change(self, _value=None):
        global camera_rotation
        camera_rotation = ROTATION_CHOICES[self.rot_seg.get()]

    def _build_tuning_card(self):
        body = self._card(0, 1, "Pen & alignment")
        body.grid_columnconfigure((0, 1), weight=1)

        top = ctk.CTkFrame(body, fg_color="transparent")
        top.grid(row=0, column=0, columnspan=2, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text="Pen pressure", font=self.f_body, text_color=C_TEXT, anchor="w").grid(
            row=0, column=0, sticky="w")
        self.pressure_lbl = ctk.CTkLabel(top, text=f"{PEN_DOWN_Z:.1f} mm", font=self.f_mono, text_color=C_ACCENT)
        self.pressure_lbl.grid(row=0, column=1, sticky="e")
        ctk.CTkLabel(top, text="How far the pen is pushed past the touch point (0 – 2 mm)", font=self.f_small,
                     text_color=C_MUTED, anchor="w").grid(row=1, column=0, columnspan=2, sticky="w")

        self.pressure_slider = ctk.CTkSlider(body, from_=0.0, to=2.0, number_of_steps=20, height=18,
                                             progress_color=C_ACCENT, button_color=C_ACCENT,
                                             button_hover_color=C_ACCENT_H, fg_color=C_FIELD_HV,
                                             command=self._on_pressure_change)
        self.pressure_slider.set(PEN_DOWN_Z)
        self.pressure_slider.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 2))

        ctk.CTkFrame(body, height=1, fg_color=C_BORDER).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 6))

        ctk.CTkLabel(body, text="Fine alignment", font=self.f_body, text_color=C_TEXT, anchor="w").grid(
            row=3, column=0, columnspan=2, sticky="w")
        ctk.CTkLabel(body, text="Applies to the next signature. Use “Draw Test Frame” to measure.",
                     font=self.f_small, text_color=C_MUTED, anchor="w").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(0, 6))

        steppers = []
        for i, (label, val, lo, hi, step, dec) in enumerate([
            ("Offset X (mm)", X_OFFSET_MM, -30, 30, 0.5, 1),
            ("Offset Y (mm)", Y_OFFSET_MM, -30, 30, 0.5, 1),
            ("Scale X", X_SCALE, 0.8, 1.2, 0.005, 3),
            ("Scale Y", Y_SCALE, 0.8, 1.2, 0.005, 3),
        ]):
            cell = ctk.CTkFrame(body, fg_color="transparent")
            cell.grid(row=5 + i // 2, column=i % 2, sticky="w", pady=(6, 0))
            ctk.CTkLabel(cell, text=label, font=self.f_small, text_color=C_MUTED, anchor="w").grid(
                row=0, column=0, sticky="w", pady=(0, 3))
            s = Stepper(cell, val, lo, hi, step, dec, self._on_align_change)
            s.grid(row=1, column=0, sticky="w")
            steppers.append(s)
        self.xoff, self.yoff, self.xsc, self.ysc = steppers

    def _on_pressure_change(self, value=None):
        global PEN_DOWN_Z
        v = float(value if value is not None else self.pressure_slider.get())
        PEN_DOWN_Z = max(0.0, min(2.0, round(v, 1)))
        self.pressure_lbl.configure(text=f"{PEN_DOWN_Z:.1f} mm")

    def _on_align_change(self):
        global X_OFFSET_MM, Y_OFFSET_MM, X_SCALE, Y_SCALE
        X_OFFSET_MM, Y_OFFSET_MM = self.xoff.get(), self.yoff.get()
        X_SCALE, Y_SCALE = self.xsc.get(), self.ysc.get()

    def _build_actions_card(self):
        body = self._card(1, 0, "Control")
        body.grid_columnconfigure((0, 1), weight=1)

        hint = ctk.CTkFrame(body, corner_radius=10, fg_color=C_FIELD)
        hint.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(hint, text="ⓘ", font=ctk.CTkFont(size=15), text_color=C_WARN).grid(
            row=0, column=0, padx=(12, 8), pady=10, sticky="n")
        ctk.CTkLabel(hint, text="Put the pen tip on the paper's top-left corner before pressing Connect "
                                "— that point becomes the machine origin (0, 0).",
                     font=self.f_small, text_color=C_TEXT, justify="left", anchor="w", wraplength=400).grid(
            row=0, column=1, padx=(0, 12), pady=10, sticky="w")

        self.connect_btn = ctk.CTkButton(body, text="Connect", height=44, corner_radius=12, font=self.f_h2,
                                         fg_color=C_ACCENT, hover_color=C_ACCENT_H, text_color="#FFFFFF",
                                         text_color_disabled=("#E2E8F0", "#64748B"), command=self.start_system)
        self.connect_btn.grid(row=1, column=0, sticky="ew", padx=(0, 6))

        self.disconnect_btn = ctk.CTkButton(body, text="Disconnect", height=44, corner_radius=12, font=self.f_h2,
                                            fg_color="transparent", border_width=1, border_color=C_DANGER,
                                            hover_color=C_DANGER_H, text_color=C_DANGER,
                                            text_color_disabled=C_MUTED, command=self.stop_system, state="disabled")
        self.disconnect_btn.grid(row=1, column=1, sticky="ew", padx=(6, 0))

        self.test_btn = ctk.CTkButton(body, text="Draw Test Frame  ·  needs paper in place", height=38,
                                      corner_radius=10, font=self.f_body, fg_color=C_FIELD, hover_color=C_FIELD_HV,
                                      text_color=C_TEXT, text_color_disabled=C_MUTED,
                                      command=self.draw_test_frame, state="disabled")
        self.test_btn.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))

        self.flicker_var = tk.BooleanVar(value=True)
        self.flicker_switch = ctk.CTkSwitch(body, text="Remove 50 Hz flicker stripes (live view + scans)",
                                            variable=self.flicker_var, command=self._on_flicker_toggle,
                                            font=self.f_body, text_color=C_TEXT, progress_color=C_ACCENT)
        self.flicker_switch.grid(row=3, column=0, columnspan=2, sticky="w", pady=(14, 0))

        self.cam_settings_btn = ctk.CTkButton(body, text="Camera driver settings…   (Power line frequency 50 Hz, exposure)",
                                              height=34, corner_radius=10, font=self.f_small, fg_color=C_FIELD,
                                              hover_color=C_FIELD_HV, text_color=C_TEXT, text_color_disabled=C_MUTED,
                                              command=self.open_camera_settings, state="disabled")
        self.cam_settings_btn.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    def _build_log_card(self):
        def clear_btn(parent):
            return ctk.CTkButton(parent, text="Clear", width=56, height=28, corner_radius=8,
                                 fg_color="transparent", hover_color=C_FIELD, text_color=C_ACCENT,
                                 font=self.f_small, command=self._clear_log)

        body = self._card(1, 1, "Activity", clear_btn, expand=True)
        body.grid_rowconfigure(0, weight=1)
        self.log_box = ctk.CTkTextbox(body, height=120, corner_radius=10, fg_color=C_FIELD, text_color=C_TEXT,
                                      font=self.f_mono, border_width=0, wrap="word")
        self.log_box.grid(row=0, column=0, sticky="nsew")
        self.log_box.tag_config("err", foreground="#F87171")
        self.log_box.tag_config("ok", foreground="#34D399")
        self.log_box.configure(state="disabled")
        self.log("Ready. Choose your webcam and machine port, then press Connect.")

    def log(self, text):
        LOG_QUEUE.put(text)

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _poll_log(self):
        messages = []
        try:
            while True:
                messages.append(LOG_QUEUE.get_nowait())
        except queue.Empty:
            pass

        if messages:
            self.log_box.configure(state="normal")
            stamp = datetime.datetime.now().strftime("%H:%M:%S")
            for msg in messages:
                low = msg.lower()
                if any(k in low for k in ("error", "failed", "stopped", "alarm")):
                    tag = "err"
                elif any(k in low for k in ("success", "finished", "drawn", "ready.")):
                    tag = "ok"
                else:
                    tag = None
                line = f"{stamp}  {msg}\n"
                if tag:
                    self.log_box.insert("end", line, tag)
                else:
                    self.log_box.insert("end", line)
            lines = int(self.log_box.index("end-1c").split(".")[0])
            if lines > 500:
                self.log_box.delete("1.0", f"{lines - 500}.0")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.after(120, self._poll_log)

    def _on_flicker_toggle(self):
        global flicker_removal_enabled
        flicker_removal_enabled = bool(self.flicker_var.get())
        self.log("Flicker-stripe removal " + ("ON." if flicker_removal_enabled else "OFF."))

    def open_camera_settings(self):
        global open_camera_settings_requested
        open_camera_settings_requested = True
        self.log("Opening the webcam driver dialog...")

    def draw_test_frame(self):
        self._on_align_change()
        test_frame_requested.set()
        self.log("Test frame requested.")

    def refresh_hardware(self, first_run=False):
        prev_cam, prev_port = self.cam_menu.get(), self.port_menu.get()

        cams = get_available_cameras()
        self.camera_map = {label: idx for idx, label in cams}
        cam_labels = list(self.camera_map) or ["No cameras found"]
        self.cam_menu.configure(values=cam_labels)
        self.cam_menu.set(prev_cam if prev_cam in cam_labels else cam_labels[0])

        ports = get_available_ports()
        self.port_map = {label: dev for dev, label in ports}
        port_labels = list(self.port_map) or ["No ports found"]
        self.port_menu.configure(values=port_labels)
        # Select the machine automatically on start-up; on a manual refresh keep the user's choice if still present.
        self.port_menu.set(port_labels[0] if first_run or prev_port not in port_labels else prev_port)
        self._last_port_set = tuple(sorted(self.port_map.values()))
        if first_run:
            self.after(3000, self._poll_ports)

        self.log(f"Found {len(self.camera_map)} camera(s) and {len(self.port_map)} serial port(s).")
        if self.camera_map and not self.port_map:
            self.log("No machine port found - Connect will start the camera only (live feed, no drawing).")
        if first_run and PYGRABBER_MISSING:
            self.log("Tip: run  pip install pygrabber  to show real camera names instead of 'USB Video Device'.")

    def _poll_ports(self):
        # Re-scan serial ports every few seconds while idle so a freshly plugged-in machine is picked up by itself.
        try:
            if not is_running:
                ports = get_available_ports()
                devs = tuple(sorted(dev for dev, _ in ports))
                if devs != getattr(self, "_last_port_set", None):
                    self.port_map = {label: dev for dev, label in ports}
                    labels = list(self.port_map) or ["No ports found"]
                    self.port_menu.configure(values=labels)
                    self.port_menu.set(labels[0])
                    self._last_port_set = devs
                    self.log(f"Serial ports changed - selected {labels[0].split('  [')[0]}.")
        except Exception:
            pass
        self.after(3000, self._poll_ports)

    def _set_selectors_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self.cam_menu.configure(state=state)
        self.port_menu.configure(state=state)
        self.refresh_btn.configure(state=state)

    def _on_machine_ready(self):
        def update_ui():
            if is_running:
                self.set_status("connected")
                self.test_btn.configure(state="normal")
        self.after(0, update_ui)

    def _on_machine_error(self, err_msg):
        # The machine could not be opened (unplugged, busy, wrong port ...). The camera and the live feed keep
        # running - only drawing is unavailable. Press Disconnect, fix the machine, then Connect again.
        def update_ui():
            if not is_running:
                return
            self.set_status("camera")
            self.test_btn.configure(state="disabled")
            self.log(f"Machine NOT connected: {err_msg}")
            self.log("Camera is still connected: live feed works, but signatures will NOT be drawn. "
                     "To use the machine: Disconnect, fix the connection, then Connect again.")
        self.after(0, update_ui)

    def start_system(self):
        global is_running
        cam_label, port_label = self.cam_menu.get(), self.port_menu.get()
        if cam_label not in self.camera_map:
            messagebox.showwarning("Select a webcam", "Please select a webcam first.\n"
                                                      "Use Refresh if the camera is missing.")
            return
        camera_only = port_label not in self.port_map      # no machine port: just stream the live feed
        self._on_rotation_change()
        self._on_pressure_change()
        self._on_align_change()
        self._on_flicker_toggle()
        _reset_camera_state()
        is_running = True
        self.cam_settings_btn.configure(state="normal")
        self.set_status("camera" if camera_only else "initializing")
        self.connect_btn.configure(state="disabled")
        self.disconnect_btn.configure(state="normal")
        self._set_selectors_enabled(False)

        global plotter_thread, machine_connected
        machine_connected = False
        cam_idx = self.camera_map[cam_label]
        if camera_only:
            self.log(f"Connecting  ·  {cam_label}  ·  (no machine)")
            self.log("Camera-only mode: the live feed will show in the phone app. The machine is NOT connected, "
                     "so signatures cannot be sent to it.")
        else:
            com_port = self.port_map[port_label]
            self.log(f"Connecting  ·  {cam_label}  ·  {com_port}")
        threading.Thread(target=camera_loop, args=(cam_idx,), daemon=True).start()
        threading.Thread(target=background_crop_loop, daemon=True).start()
        threading.Thread(target=lambda: asyncio.run(run_webrtc_signaling()), daemon=True).start()
        plotter_thread = None
        if not camera_only:
            plotter_thread = threading.Thread(
                target=plotter_loop,
                args=(com_port, self._on_machine_ready, self._on_machine_error),
                daemon=True
            )
            plotter_thread.start()

    def stop_system(self):
        global is_running, active_serial, camera, plotter_thread, machine_connected
        was_running = is_running
        is_running = False
        machine_connected = False
        # Let the plotter thread (the port's owner) wind down first, then close under the
        # lock. Closing the COM port while another thread is mid-write is what caused
        # Windows "Access is denied" on the next Connect.
        t = plotter_thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=3.0)
        with ser_lock:
            if active_serial is not None:
                try:
                    active_serial.close()
                except Exception:
                    pass
                active_serial = None
        time.sleep(0.3)   # let Windows fully release the COM handle
        if camera is not None:
            try:
                camera.release()
            except Exception:
                pass
            camera = None
        self.set_status("disconnected")
        self.connect_btn.configure(state="normal")
        self.disconnect_btn.configure(state="disabled")
        self.test_btn.configure(state="disabled")
        self.cam_settings_btn.configure(state="disabled")
        self._set_selectors_enabled(True)
        if was_running:
            self.log("Disconnected.")


def _keep_awake():
    """Stop Windows from sleeping while the host runs (24/7 operation)."""
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    except Exception:
        pass


if __name__ == "__main__":
    _keep_awake()
    app = DocSignHostApp()
    app.protocol("WM_DELETE_WINDOW", lambda: [app.stop_system(), app.destroy()])
    app.mainloop()