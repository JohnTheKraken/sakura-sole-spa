"""
Blender 4.0 Pure-Quad Branched Anatomical 3D Foot Sculpting & 3D-Position-Baked PBR Pipeline
for Sakura Sole Spa (Kraken Games Studio — v0.7.0 Remodel, Rev B).

Modeled directly from bespoke Neon character turnaround sheets:
  - feet-hana.glb : High-Arch Pointe Dancer (deep cavus arch vault, high dorsal instep dome,
                    compact Egyptian tapered toes, almond-oval sheer sakura-pearl nails w/ lunulae & French tip,
                    sculpted flat-satin double-wrap ballet ribbon bow)
  - feet-ren.glb  : Broad Flat-Arch Sprinter (wide muscular forefoot & sturdy heel, flat abductor-hallucis arch,
                    Greek Morton's 2nd-toe longest, sporty trimmed squoval sunset-amber nails,
                    3-strand braided orange athletic ankle cord)
  - feet-aoi.glb  : Petite Soft-Cushioned (compact short proportions, pillowy tendon-free mochi instep,
                    plush fat pads, compact rounded Giselle toes 1-3 nearly even, petite round lavender nails,
                    draped silver chain anklet w/ sculpted 3D crescent-moon charm)
  - feet-yuki.glb : Long Narrow Seiza Instep (elongated slender Kyoto silhouette, fanning dorsal extensor tendons
                    & subtle subsurface veins, straight poised slender toes, narrow camellia-crimson lacquer nails,
                    braided crimson silk kumihimo ankle cord)
"""

import math
import os
import struct
import sys
import zlib
import numpy as np
import bpy
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
OUT_MODELS_DIR = os.path.join(PROJECT_DIR, "public", "models")
TEX_CACHE_DIR = os.path.join(SCRIPT_DIR, "_tex_cache")
PREVIEW_DIR = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/c07890a4-5185-4bf3-b4e9-fa554d45f9d0/scratch"

os.makedirs(OUT_MODELS_DIR, exist_ok=True)
os.makedirs(TEX_CACHE_DIR, exist_ok=True)
os.makedirs(PREVIEW_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# 0. Fast Pure-Python PNG Writer & Math Helpers
# ---------------------------------------------------------------------------

def write_png_rgb(filepath: str, rgb_u8: np.ndarray):
    h, w, c = rgb_u8.shape
    assert c == 3
    flipped = np.ascontiguousarray(rgb_u8[::-1, :, :])
    raw = np.empty((h, w * 3 + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = flipped.reshape(h, w * 3)
    compressed = zlib.compress(raw.tobytes(), level=6)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    with open(filepath, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b""))


def smoothstep_scalar(e0: float, e1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0 + 1e-8)))
    return t * t * (3.0 - 2.0 * t)


def smoothstep_np(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def catmull_rom_1d(u_query: float, knots_u: list[float], knots_v: list[float]) -> float:
    n = len(knots_u)
    if u_query <= knots_u[0]:
        return knots_v[0]
    if u_query >= knots_u[-1]:
        return knots_v[-1]
    idx = 0
    for i in range(n - 1):
        if knots_u[i] <= u_query <= knots_u[i + 1]:
            idx = i
            break
    u0, u1 = knots_u[idx], knots_u[idx + 1]
    t = (u_query - u0) / max(1e-6, u1 - u0)

    v_m1 = knots_v[max(0, idx - 1)]
    v_0 = knots_v[idx]
    v_1 = knots_v[idx + 1]
    v_2 = knots_v[min(n - 1, idx + 2)]

    m0 = 0.5 * (v_1 - v_m1)
    m1 = 0.5 * (v_2 - v_0)
    t2 = t * t
    t3 = t2 * t
    return (2 * t3 - 3 * t2 + 1) * v_0 + (t3 - 2 * t2 + t) * m0 + (-2 * t3 + 3 * t2) * v_1 + (t3 - t2) * m1


# ---------------------------------------------------------------------------
# 1. Bespoke Character Anatomical Profiles (Calibrated to Neon Turnaround Sheets)
#    Foot Y spans: Posterior Calcaneal Heel Rim y = -0.68 -> Toe Tips y = +0.89 (L_foot = 1.57)
#    Reclined Ankle/Lower Shin rises cleanly at ~68 deg to y = -0.92, z = +0.68
# ---------------------------------------------------------------------------

FOOT_SPECS = {
    "hana": {
        "label": "Hana · High-Arch Pointe Dancer",
        "length_scale": 1.00,
        "width_scale": 0.95,
        "heel_med_w": 0.168,
        "heel_lat_w": 0.174,
        "ball_med_w": 0.302,       # Graceful dancer forefoot flare (W_ball / L_foot ~ 0.37)
        "ball_lat_w": 0.284,
        "mtp_med_w":  0.290,
        "mtp_lat_w":  0.270,
        "arch_scoop": 0.082,       # Graceful ballet medial waist C-curve
        "arch_vault": 0.145,       # Deep sculpted cavus medial arch hollow
        "instep_dome": 0.062,      # High ballerina dorsal instep dome (cou-de-pied)
        "styloid_5th": 0.014,
        "tendon_strength": 0.0065,
        "vein_alpha": 0.10,
        "pad_plump": 1.04,
        "ankle_slim": 0.94,
        # Tightly nestled cage gaps (Subsurf opens ~0.008 natural shadow cleft without webbing!)
        "cleft_gaps": [0.008, 0.0020, 0.0018, 0.0015],
        "toe_width_weights": [0.292, 0.192, 0.184, 0.172, 0.160],
        # Authentic human toe proportions (~16% of foot length — compact, plush, never finger-long!)
        "mtp_y": [0.632, 0.654, 0.620, 0.562, 0.480],
        "tip_y": [0.888, 0.860, 0.808, 0.734, 0.630],  # Egyptian tapered cascade (T0 > T1 > T2 > T3 > T4)
        "toe_drift_x": [0.010, 0.002, -0.003, -0.009, -0.020],
        "toe_curl_down": [0.005, 0.011, 0.013, 0.015, 0.017],
        # Custom Toenail Proportions (aspect = nail_length / nail_width — true human toenails!)
        "nail_shape": "almond_oval",
        "nail_wid_ratio": [0.68, 0.66, 0.65, 0.64, 0.60],
        "nail_aspect":    [0.88, 0.82, 0.78, 0.74, 0.68],  # Graceful almond-oval toenails
        "nail_color": (0.95, 0.66, 0.76),
        "nail_deep":  (0.85, 0.45, 0.58),
        "lunula_strength": 0.85,
        "french_tip": 0.65,
        # Warm Porcelain-Peach Skin w/ Rosy Ballet Pads & Creamy Arch
        "skin_base":   (0.960, 0.815, 0.745),
        "skin_pallor": (0.988, 0.888, 0.832),
        "skin_blush":  (0.915, 0.495, 0.560),
        "skin_crease": (0.715, 0.455, 0.405),
        "accessory": "ribbon_pink",
        "accessory_side": "right",
    },
    "ren": {
        "label": "Ren · Broad Flat-Arch Sprinter",
        "length_scale": 1.02,
        "width_scale": 1.11,
        "heel_med_w": 0.200,       # Sturdy wide shock-absorbing sprinter heel
        "heel_lat_w": 0.206,
        "ball_med_w": 0.320,       # Broad muscular push-off forefoot (W_ball / L_foot ~ 0.43)
        "ball_lat_w": 0.308,
        "mtp_med_w":  0.308,
        "mtp_lat_w":  0.294,
        "arch_scoop": 0.026,       # Full muscular abductor-hallucis medial arch border
        "arch_vault": 0.036,       # Low flat muscular sprinter arch
        "instep_dome": 0.015,
        "styloid_5th": 0.018,
        "tendon_strength": 0.011,  # Toned athletic extensor tendons under smooth skin
        "vein_alpha": 0.07,
        "pad_plump": 1.10,
        "ankle_slim": 1.04,
        "cleft_gaps": [0.012, 0.0030, 0.0026, 0.0022],
        "toe_width_weights": [0.286, 0.198, 0.184, 0.172, 0.160],
        "mtp_y": [0.625, 0.652, 0.620, 0.564, 0.482],
        # Greek / Morton's Athletic Toes: 2nd Toe (T1) NOTICEABLY LONGER than Big Toe (T0)!
        "tip_y": [0.864, 0.904, 0.842, 0.762, 0.650],
        "toe_drift_x": [-0.003, 0.000, -0.002, -0.007, -0.017],
        "toe_curl_down": [0.004, 0.010, 0.012, 0.013, 0.015],
        # Short Sporty Trimmed Squoval Nails (wider than tall, trimmed neat for running spikes!)
        "nail_shape": "sporty_squoval",
        "nail_wid_ratio": [0.71, 0.68, 0.67, 0.65, 0.62],
        "nail_aspect":    [0.74, 0.68, 0.65, 0.62, 0.58],
        "nail_color": (0.94, 0.56, 0.18),
        "nail_deep":  (0.80, 0.40, 0.10),
        "lunula_strength": 0.42,
        "french_tip": 0.0,
        # Sunlit Golden-Tan Athletic Skin w/ Rich Coral-Terracotta Sole Pads
        "skin_base":   (0.835, 0.615, 0.468),
        "skin_pallor": (0.900, 0.705, 0.565),
        "skin_blush":  (0.815, 0.405, 0.320),
        "skin_crease": (0.585, 0.355, 0.250),
        "accessory": "cord_orange",
        "accessory_side": "right",
    },
    "aoi": {
        "label": "Aoi · Petite Soft-Cushioned",
        "length_scale": 0.86,      # Compact petite short proportions!
        "width_scale": 1.05,
        "heel_med_w": 0.192,
        "heel_lat_w": 0.198,
        "ball_med_w": 0.306,
        "ball_lat_w": 0.298,
        "mtp_med_w":  0.294,
        "mtp_lat_w":  0.286,
        "arch_scoop": 0.045,
        "arch_vault": 0.074,
        "instep_dome": 0.038,      # Smooth pillowy mochi dorsal instep
        "styloid_5th": 0.006,
        "tendon_strength": 0.0020, # Smooth baby-soft instep with zero harsh tendon ridges
        "vein_alpha": 0.03,
        "pad_plump": 1.22,         # Extra-plush chubby cushions
        "ankle_slim": 1.02,
        "cleft_gaps": [0.007, 0.0018, 0.0016, 0.0015],
        "toe_width_weights": [0.288, 0.194, 0.186, 0.172, 0.160],
        "mtp_y": [0.628, 0.644, 0.618, 0.564, 0.486],
        # Compact Rounded Giselle / Peasant Toes: Toes 1, 2, 3 short, chubby & nearly even arc!
        "tip_y": [0.854, 0.848, 0.822, 0.754, 0.654],
        "toe_drift_x": [0.003, 0.000, -0.002, -0.008, -0.018],
        "toe_curl_down": [0.004, 0.009, 0.011, 0.013, 0.015],
        # Cute Petite Wide-Round Berry Toenails
        "nail_shape": "petite_round",
        "nail_wid_ratio": [0.70, 0.68, 0.67, 0.65, 0.62],
        "nail_aspect":    [0.72, 0.68, 0.66, 0.63, 0.58],
        "nail_color": (0.80, 0.69, 0.93),
        "nail_deep":  (0.66, 0.53, 0.84),
        "lunula_strength": 0.45,
        "french_tip": 0.0,
        # Very Fair Creamy-Porcelain Skin w/ Soft Rose-Lilac Cushion Blush
        "skin_base":   (0.978, 0.880, 0.835),
        "skin_pallor": (0.996, 0.935, 0.905),
        "skin_blush":  (0.930, 0.575, 0.680),
        "skin_crease": (0.765, 0.545, 0.525),
        "accessory": "silver_moon",
        "accessory_side": "left",
    },
    "yuki": {
        "label": "Yuki · Long Narrow Seiza Instep",
        "length_scale": 1.07,      # Elongated aristocratic Kyoto silhouette
        "width_scale": 0.85,       # Slender narrow foot
        "heel_med_w": 0.160,
        "heel_lat_w": 0.166,
        "ball_med_w": 0.278,
        "ball_lat_w": 0.262,
        "mtp_med_w":  0.268,
        "mtp_lat_w":  0.252,
        "arch_scoop": 0.066,
        "arch_vault": 0.116,
        "instep_dome": 0.044,
        "styloid_5th": 0.013,
        "tendon_strength": 0.014,  # Refined graceful fanning dorsal seiza extensor tendons!
        "vein_alpha": 0.16,        # Translucent dorsal veins on fair Kyoto ivory skin
        "pad_plump": 0.96,
        "ankle_slim": 0.90,
        "cleft_gaps": [0.008, 0.0022, 0.0020, 0.0018],
        "toe_width_weights": [0.284, 0.194, 0.184, 0.175, 0.163],
        "mtp_y": [0.638, 0.658, 0.624, 0.566, 0.484],
        # Sleek Poised Straight Classical Toes
        "tip_y": [0.904, 0.876, 0.822, 0.746, 0.642],
        "toe_drift_x": [0.000, 0.000, -0.002, -0.007, -0.016],
        "toe_curl_down": [0.004, 0.010, 0.012, 0.014, 0.016],
        # Sleek Narrow Camellia-Oval Lacquer Toenails
        "nail_shape": "narrow_camellia",
        "nail_wid_ratio": [0.64, 0.62, 0.61, 0.60, 0.57],
        "nail_aspect":    [0.98, 0.90, 0.86, 0.82, 0.75],
        "nail_color": (0.68, 0.10, 0.15),
        "nail_deep":  (0.46, 0.05, 0.09),
        "lunula_strength": 0.24,
        "french_tip": 0.0,
        # Translucent Kyoto Ivory Skin w/ Camellia-Rose Pads
        "skin_base":   (0.972, 0.860, 0.805),
        "skin_pallor": (0.995, 0.922, 0.882),
        "skin_blush":  (0.902, 0.475, 0.525),
        "skin_crease": (0.735, 0.505, 0.460),
        "accessory": "kumihimo_red",
        "accessory_side": "left",
    },
}


# ---------------------------------------------------------------------------
# 2. Custom Nail Shape Envelope
# ---------------------------------------------------------------------------

def nail_half_width_envelope(shape: str, tv: float) -> float:
    tv = max(0.0, min(1.0, tv))
    if shape == "almond_oval":
        cuticle = math.sqrt(max(0.18, 1.0 - max(0.0, (0.30 - tv) / 0.30) ** 2.0 * 0.66))
        tip = math.sqrt(max(0.16, 1.0 - max(0.0, (tv - 0.58) / 0.42) ** 1.9 * 0.72))
        return cuticle * tip
    elif shape == "sporty_squoval":
        cuticle = math.sqrt(max(0.28, 1.0 - max(0.0, (0.24 - tv) / 0.24) ** 2.4 * 0.52))
        tip = (max(0.22, 1.0 - max(0.0, (tv - 0.78) / 0.22) ** 3.2 * 0.68)) ** 0.42
        return cuticle * tip
    elif shape == "petite_round":
        cuticle = math.sqrt(max(0.24, 1.0 - max(0.0, (0.34 - tv) / 0.34) ** 2.0 * 0.60))
        tip = math.sqrt(max(0.22, 1.0 - max(0.0, (tv - 0.62) / 0.38) ** 2.0 * 0.68))
        return cuticle * tip
    else:  # narrow_camellia
        cuticle = math.sqrt(max(0.24, 1.0 - max(0.0, (0.26 - tv) / 0.26) ** 2.2 * 0.58))
        tip = math.sqrt(max(0.18, 1.0 - max(0.0, (tv - 0.68) / 0.32) ** 2.1 * 0.70))
        return cuticle * tip


# ---------------------------------------------------------------------------
# 3. Pure-Quad Branched Anatomical Foot + 68-Deg Reclined Ankle + 5 Plush Toes
# ---------------------------------------------------------------------------

def compute_toe_layout(spec: dict):
    x_left = -spec["mtp_med_w"]
    x_right = spec["mtp_lat_w"]
    total_w = x_right - x_left
    gaps = spec["cleft_gaps"]
    usable_w = total_w - sum(gaps)
    weights = spec["toe_width_weights"]

    toes = []
    cursor_x = x_left
    for k in range(5):
        diam = usable_w * weights[k]
        rx = diam * 0.5
        cx = cursor_x + rx
        y0 = spec["mtp_y"][k]
        y1 = spec["tip_y"][k]
        length = y1 - y0
        rz = rx * (0.78 if k == 0 else 0.90) * (0.92 + 0.08 * spec["pad_plump"])
        toes.append({
            "index": k,
            "x_base": cx,
            "y_base": y0,
            "y_tip": y1,
            "length": length,
            "rx": rx,
            "rz": rz,
            "drift_x": spec["toe_drift_x"][k],
            "curl_down": spec["toe_curl_down"][k],
        })
        cursor_x += diam + (gaps[k] if k < 4 else 0.0)
    return toes


def evaluate_toe_ring_8(toe: dict, t: float, spec: dict) -> list[Vector]:
    """
    Evaluate an 8-vertex anatomical ring along Toe `k` at t in [0..1],
    compensated by 1.11x against Catmull-Clark Subsurf shrinkage so adjacent plump toe bulbs
    kiss cozily (~0.8mm shadow cleft) with broad, lush, rounded oval tips (never pointy cones!).
    """
    k = toe["index"]
    x0 = toe["x_base"]
    y0 = toe["y_base"]
    L = toe["length"]
    # Subsurf shrinkage compensation (1 / cos(pi/8) ~ 1.082 -> 1.10 keeps toes cozily nestled!)
    subsurf_comp = 1.09 if k == 0 else 1.11
    rx0 = toe["rx"] * subsurf_comp
    rz0 = toe["rz"] * subsurf_comp
    plump = spec["pad_plump"]

    # Broad hemispherical oval dome starting at t=0.82 so toe tips stay wide, soft & rounded!
    if t <= 0.82:
        dome_scale = 1.0
        s_along = t * L * 0.95
    else:
        u_cap = (t - 0.82) / 0.18
        # True circular/superelliptical dome (stays wide right up to the rounded tip!)
        dome_scale = max(0.26, math.sqrt(max(0.04, 1.0 - (u_cap * 0.94) ** 2)))
        s_along = (0.82 * 0.95 + 0.18 * 0.95 * math.sin(u_cap * math.pi * 0.5)) * L

    # Slender proximal toe neck (t~0.26) blooming into a wide plump distal oval pulp pad (t~0.72)!
    neck_pinch = 1.0 - (0.075 if k == 0 else 0.105) * math.exp(-((t - 0.25) / 0.16) ** 2)
    pulp_flare = 1.0 + (0.085 if k == 0 else 0.105) * plump * math.exp(-((t - 0.72) / 0.20) ** 2)
    rx = rx0 * neck_pinch * pulp_flare * dome_scale

    cx = x0 + toe["drift_x"] * (t ** 1.45)
    cy = y0 + s_along

    curl_z = -toe["curl_down"] * (t ** 1.65)
    knuckle_z = (0.006 if k > 0 else 0.0045) * math.exp(-((t - 0.42) / 0.14) ** 2) * dome_scale
    dorsal_base = 0.068 * (1.0 - 0.30 * t) + knuckle_z + curl_z
    z_top = 0.002 + (dorsal_base - 0.002) * (0.30 + 0.70 * dome_scale)

    # Grounded natural plantar toe pad: shallow neck arch at t~0.24, level soft pad at t~0.70 (no hooked drop!)
    stem_undercut = 0.012 * math.exp(-((t - 0.22) / 0.16) ** 2)
    pulp_drop = -0.024 * (0.85 + 0.15 * plump) * math.exp(-((t - 0.68) / 0.26) ** 2)
    plantar_base = -0.074 + stem_undercut + pulp_drop + curl_z * 0.45
    z_bot = -0.032 + (plantar_base - (-0.032)) * (0.32 + 0.68 * dome_scale)

    z_mid = 0.5 * (z_top + z_bot)
    half_z_up = max(0.004, z_top - z_mid)
    half_z_dn = max(0.004, z_mid - z_bot)

    roll_rad = math.radians(4.5 if k == 3 else (12.0 if k == 4 else 0.0)) * smoothstep_scalar(0.05, 0.7, t)
    cr, sr = math.cos(roll_rad), math.sin(roll_rad)

    angles_deg = [130.0, 90.0, 50.0, 0.0, -50.0, -90.0, -130.0, 180.0]
    pts = []
    for adeg in angles_deg:
        ang = math.radians(adeg)
        ca = math.cos(ang)
        sa = math.sin(ang)
        # Broad softly-squared oval cross-section (exponent 0.86) for realistic human toe fullness
        lx = math.copysign(abs(ca) ** 0.88, ca) * rx
        if sa >= 0.0:
            lz = (sa ** 0.84) * half_z_up
        else:
            lz = -((-sa) ** 0.76) * half_z_dn

        rx_rot = lx * cr - lz * sr
        rz_rot = lx * sr + lz * cr
        pts.append(Vector((cx + rx_rot, cy, z_mid + rz_rot)))

    # At web base ring (t == 0.0), keep outer walls exact and recess inner cleft mid-walls into a soft U-web
    if t < 1e-4:
        if k == 0:
            pts[7].x = -spec["mtp_med_w"]
        if k == 4:
            pts[3].x = spec["mtp_lat_w"]
        if k < 4:
            pts[3].y -= 0.012
            mid_cleft = 0.5 * ((toe["x_base"] + toe["rx"]) + (toe["x_base"] + toe["rx"] + spec["cleft_gaps"][k]))
            pts[3].x = mid_cleft - spec["cleft_gaps"][k] * 0.22
        if k > 0:
            pts[7].y -= 0.012

    return pts


def build_pure_quad_foot_cage(client_id: str, spec: dict, toes: list[dict]) -> bpy.types.Object:
    """
    Construct the 100% pure-quad single-manifold anatomical foot + 68-deg reclined ankle + 5 toes cage.
    Using 26 body rings + 9 toe rings -> SUBSURF level 2 produces ~17,500 silky pure-quad vertices (~1.6 MB GLB).
    """
    bm = bmesh.new()

    n_toe_rings = 9
    toe_rings_bm = []
    toe_rings_pos = []
    vert_meta = {}

    for k in range(5):
        t_bm_list = []
        t_pos_list = []
        for ir in range(n_toe_rings):
            t = ir / (n_toe_rings - 1)
            pts = evaluate_toe_ring_8(toes[k], t, spec)
            ring_v = []
            for m, p in enumerate(pts):
                v = bm.verts.new(p)
                hemi = "dorsal" if m in (0, 1, 2) else ("plantar" if m in (4, 5, 6) else "equator")
                squish = (0.96 if m in (4, 5, 6) else 0.58) * (0.85 + 0.15 * t)
                vert_meta[v] = {
                    "hemi": hemi,
                    "toe_idx": k,
                    "toe_w": smoothstep_scalar(0.0, 0.85, t),
                    "squish": min(1.0, squish),
                }
                ring_v.append(v)
            t_bm_list.append(ring_v)
            t_pos_list.append(pts)

        for ir in range(n_toe_rings - 1):
            r_back = t_bm_list[ir]
            r_front = t_bm_list[ir + 1]
            for m in range(8):
                mn = (m + 1) % 8
                bm.faces.new((r_back[m], r_back[mn], r_front[mn], r_front[m]))

        # Broad rounded 4-quad distal toe tip cap
        last_r = t_bm_list[-1]
        last_pts = t_pos_list[-1]
        tip_center_p = sum(last_pts, Vector((0.0, 0.0, 0.0))) / 8.0 + Vector((0.0, toes[k]["rx"] * 0.10, -0.002))
        v_tip = bm.verts.new(tip_center_p)
        vert_meta[v_tip] = {"hemi": "equator", "toe_idx": k, "toe_w": 1.0, "squish": 0.94}

        bm.faces.new((last_r[0], last_r[1], last_r[2], v_tip))
        bm.faces.new((last_r[2], last_r[3], last_r[4], v_tip))
        bm.faces.new((last_r[4], last_r[5], last_r[6], v_tip))
        bm.faces.new((last_r[6], last_r[7], last_r[0], v_tip))

        toe_rings_bm.append(t_bm_list)
        toe_rings_pos.append(t_pos_list)

    # Stitch 4 interdigital web saddles (8 pure quads)
    for k in range(4):
        rL = toe_rings_bm[k][0]
        rR = toe_rings_bm[k + 1][0]
        bm.faces.new((rL[3], rL[2], rR[0], rR[7]))
        bm.faces.new((rL[4], rL[3], rR[7], rR[6]))

    # 32-vertex forefoot perimeter loop
    saddle_ring_bm = []
    for k in range(5):
        saddle_ring_bm.extend([toe_rings_bm[k][0][0], toe_rings_bm[k][0][1], toe_rings_bm[k][0][2]])
    saddle_ring_bm.append(toe_rings_bm[4][0][3])
    for k in range(4, -1, -1):
        saddle_ring_bm.extend([toe_rings_bm[k][0][4], toe_rings_bm[k][0][5], toe_rings_bm[k][0][6]])
    saddle_ring_bm.append(toe_rings_bm[0][0][7])
    saddle_pts = [v.co.copy() for v in saddle_ring_bm]

    s_min_x = min(p.x for p in saddle_pts)
    s_max_x = max(p.x for p in saddle_pts)
    u_lat_saddle = [(p.x - s_min_x) / max(1e-5, s_max_x - s_min_x) for p in saddle_pts]

    # ---- True 68-Degree Reclined Ankle + Crisp Protruding Calcaneal Heel Bulb Spine ----
    instep_d = spec["instep_dome"]
    ank_s = spec["ankle_slim"]

    u_knots = [0.00, 0.14, 0.26, 0.36, 0.46, 0.56, 0.70, 0.85, 1.00]
    # Anterior / Dorsal curve: natural ~55 deg reclined spa-chair shin extending cleanly off bottom canvas edge!
    y_top_k = [-0.82, -0.62, -0.43, -0.25, -0.06,  0.10,  0.29,  0.46,  0.58]
    z_top_k = [ 0.74,  0.48,  0.285, 0.242 + instep_d * 0.78, 0.226 + instep_d, 0.198 + instep_d * 0.80, 0.152 + instep_d * 0.44, 0.104, 0.068]

    # Posterior / Plantar curve: tucked retrocalcaneal Achilles notch (-0.67, +0.14) + protruding Calcaneal Heel Bulb (-0.69)!
    y_bot_k = [-1.06, -0.86, -0.675, -0.690, -0.57, -0.41, -0.04,  0.34,  0.55]
    z_bot_k = [ 0.60,  0.37,  0.140, -0.015, -0.112, -0.122, -0.104, -0.118, -0.068]

    hm = spec["heel_med_w"]
    hl = spec["heel_lat_w"]
    bm_w = spec["ball_med_w"]
    bl_w = spec["ball_lat_w"]
    mm_w = spec["mtp_med_w"]
    ml_w = spec["mtp_lat_w"]
    scoop = spec["arch_scoop"]
    sty5 = spec["styloid_5th"]

    # Medial half-width: notice ankle/malleolus at u=0.26 stays narrower than heel pad hm so it NEVER
    # pokes past the inner heel/arch silhouette when viewed from Sole View!
    w_med_k = [
        0.148 * ank_s,
        0.128 * ank_s,
        0.136 * ank_s,
        hm * 0.95,
        hm * 1.02,
        hm * 0.98 - scoop * 0.45,
        hm + (bm_w - hm) * 0.38 - scoop,
        bm_w,
        mm_w,
    ]
    w_lat_k = [
        0.148 * ank_s,
        0.128 * ank_s,
        0.138 * ank_s,
        hl * 0.95,
        hl * 1.02,
        hl * 1.05,
        hl + (bl_w - hl) * 0.60 + sty5,
        bl_w,
        ml_w,
    ]

    ring_angles = []
    for j in range(15):
        ring_angles.append(math.radians(166.0 - (j / 14.0) * 152.0))
    ring_angles.append(0.0)
    for j in range(15):
        ring_angles.append(math.radians(-14.0 - (j / 14.0) * 152.0))
    ring_angles.append(math.pi)

    n_body_rings = 26
    body_rings_bm = []

    for i in range(n_body_rings - 1):
        u = i / (n_body_rings - 1)

        yt = catmull_rom_1d(u, u_knots, y_top_k)
        zt = catmull_rom_1d(u, u_knots, z_top_k)
        yb = catmull_rom_1d(u, u_knots, y_bot_k)
        zb = catmull_rom_1d(u, u_knots, z_bot_k)
        wm = catmull_rom_1d(u, u_knots, w_med_k)
        wl = catmull_rom_1d(u, u_knots, w_lat_k)

        ym = 0.5 * (yt + yb)
        zm = 0.5 * (zt + zb)
        dy_rib = yt - yb
        dz_rib = zt - zb

        arch_bell = math.exp(-((u - 0.69) / 0.13) ** 2)
        ball_bell = math.exp(-((u - 0.85) / 0.09) ** 2)
        heel_bell = math.exp(-((u - 0.50) / 0.11) ** 2)
        forefoot_ray_blend = smoothstep_scalar(0.70, 1.00, u)

        ring_v = []
        for j in range(32):
            ang = ring_angles[j]
            ca = math.cos(ang)
            sa = math.sin(ang)

            u_lat_even = 0.5 * (ca + 1.0)
            u_lat = u_lat_even * (1.0 - forefoot_ray_blend) + u_lat_saddle[j] * forefoot_ray_blend
            ca_eff = u_lat * 2.0 - 1.0

            x = -wm * (1.0 - u_lat) + wl * u_lat

            # Asymmetric Malleoli (sculpted cleanly on the reclined ankle above the heel!)
            med_mal = math.exp(-((u - 0.225) / 0.052) ** 2) * (max(0.0, -ca_eff) ** 2.8) * max(0.0, 1.0 - abs(sa - 0.15) * 0.85)
            lat_mal = math.exp(-((u - 0.265) / 0.052) ** 2) * (max(0.0, ca_eff) ** 2.8) * max(0.0, 1.0 - abs(sa + 0.04) * 0.85)
            x -= med_mal * 0.026
            x += lat_mal * 0.025

            # Kager's Retrocalcaneal Hollows beside the Achilles tendon
            ach_zone = math.exp(-((u - 0.24) / 0.09) ** 2)
            if sa < 0.0:
                kager_pinch = ach_zone * (abs(ca_eff) ** 1.3) * (1.0 - abs(ca_eff) ** 4) * (-sa) * 0.036
                x *= (1.0 - kager_pinch * 2.2)

            # Dorsal medial instep also slopes inward gently over the arch so dorsal skin never overhangs medial arch!
            if sa > 0.0 and u > 0.45:
                dorsal_arch_taper = 0.022 * arch_bell * (1.0 - u_lat) * (sa ** 0.7)
                x += dorsal_arch_taper

            if sa >= 0.0:
                foot_mask = smoothstep_scalar(0.32, 0.55, u)
                dorsal_crest = 1.0 + 0.17 * foot_mask * (1.0 - u_lat) * (1.0 - 0.45 * forefoot_ray_blend)
                s_shaped = (sa ** 0.82) * dorsal_crest
            else:
                sole_flatness = 0.84 - 0.20 * smoothstep_scalar(0.38, 0.55, u)
                s_shaped = -((-sa) ** sole_flatness)

            y = ym + 0.5 * dy_rib * s_shaped
            z = zm + 0.5 * dz_rib * s_shaped

            diag_sweep = smoothstep_scalar(0.58, 0.98, u)
            y += diag_sweep * (0.068 * (1.0 - u_lat) - 0.088 * (u_lat ** 1.3))

            if sa < 0.0 and u > 0.38:
                s_down = (-sa) ** 0.75
                arch_med_profile = max(0.0, 1.0 - u_lat * 1.30) ** 1.45
                z += spec["arch_vault"] * arch_bell * arch_med_profile * (0.30 + 0.70 * s_down)

                # Two-lobed Metatarsal Ball Cushions + Sculpted Yusen Solar Plexus Valley!
                pad_1st = ball_bell * math.exp(-((u_lat - 0.20) / 0.15) ** 2) * 0.017 * spec["pad_plump"]
                pad_lat = ball_bell * math.exp(-((u_lat - 0.68) / 0.22) ** 2) * 0.013 * spec["pad_plump"]
                yusen_valley = math.exp(-((u - 0.79) / 0.065) ** 2) * math.exp(-((u_lat - 0.43) / 0.13) ** 2) * 0.020
                z -= (pad_1st + pad_lat - yusen_valley) * s_down

                z -= heel_bell * math.exp(-((u_lat - 0.50) / 0.34) ** 2) * 0.012 * spec["pad_plump"] * s_down

            p_analytic = Vector((x, y, z))
            if u > 0.78:
                hb = smoothstep_scalar(0.78, 1.00, u)
                p_target = saddle_pts[j] + Vector((0.0, -(1.0 - u) * 0.55, (1.0 - u) * (0.04 if sa >= 0 else -0.09)))
                p_final = p_analytic.lerp(p_target, hb * 0.88)
            else:
                p_final = p_analytic

            v = bm.verts.new(p_final)
            hemi = "dorsal" if j <= 14 else ("plantar" if 16 <= j <= 30 else "equator")
            squish = 0.96 if (hemi == "plantar" and u > 0.40) else (0.30 if u < 0.34 else 0.54)
            vert_meta[v] = {"hemi": hemi, "toe_idx": -1, "toe_w": 0.0, "squish": squish}
            ring_v.append(v)

        body_rings_bm.append(ring_v)

    # Prepend 5 smooth pure-quad lower-calf extension rings so the reclined lower leg ALWAYS
    # continues seamlessly off the bottom edge of the spa viewport (even for petite Aoi & 3D tilt!)
    ring0_cos = [v.co.copy() for v in body_rings_bm[0]]
    c0 = sum(ring0_cos, Vector((0.0, 0.0, 0.0))) / 32.0
    skirt_rings_bm = []
    n_skirt = 5
    for s_idx in range(n_skirt, 0, -1):
        t_ext = s_idx / float(n_skirt)
        calf_swell_x = 1.0 + 0.14 * (t_ext ** 1.15)
        calf_swell_yz = 1.0 + 0.12 * (t_ext ** 1.15)
        dy_ext = -0.62 * t_ext - 0.24 * (t_ext ** 2)
        dz_ext = 0.38 * t_ext - 0.14 * (t_ext ** 2)
        c_ext = c0 + Vector((0.0, dy_ext, dz_ext))
        s_ring = []
        for j in range(32):
            rel = ring0_cos[j] - c0
            p_ext = Vector((
                c_ext.x + rel.x * calf_swell_x,
                c_ext.y + rel.y * calf_swell_yz,
                c_ext.z + rel.z * calf_swell_yz,
            ))
            v = bm.verts.new(p_ext)
            hemi = "dorsal" if j <= 14 else ("plantar" if 16 <= j <= 30 else "equator")
            vert_meta[v] = {"hemi": hemi, "toe_idx": -1, "toe_w": 0.0, "squish": 0.26}
            s_ring.append(v)
        skirt_rings_bm.append(s_ring)

    body_rings_bm = skirt_rings_bm + body_rings_bm
    body_rings_bm.append(saddle_ring_bm)

    for i in range(len(body_rings_bm) - 1):
        r_back = body_rings_bm[i]
        r_front = body_rings_bm[i + 1]
        for j in range(32):
            jn = (j + 1) % 32
            bm.faces.new((r_back[j], r_back[jn], r_front[jn], r_front[j]))

    # 30-quad pure-quad cap on upper calf ring
    calf_r = body_rings_bm[0]
    mid_cap = []
    for m_idx in range(15):
        p_mid = 0.5 * (calf_r[m_idx].co + calf_r[30 - m_idx].co) + Vector((0.0, -0.004, 0.007))
        vm = bm.verts.new(p_mid)
        vert_meta[vm] = {"hemi": "dorsal", "toe_idx": -1, "toe_w": 0.0, "squish": 0.25}
        mid_cap.append(vm)
    bm.faces.new((calf_r[31], calf_r[30], mid_cap[0], calf_r[0]))
    for m_idx in range(14):
        bm.faces.new((calf_r[m_idx], mid_cap[m_idx], mid_cap[m_idx + 1], calf_r[m_idx + 1]))
        bm.faces.new((mid_cap[m_idx], calf_r[30 - m_idx], calf_r[29 - m_idx], mid_cap[m_idx + 1]))
    bm.faces.new((calf_r[14], mid_cap[14], calf_r[16], calf_r[15]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    ws = spec["width_scale"]
    ls = spec["length_scale"]
    for v in bm.verts:
        v.co.x *= ws
        v.co.y *= ls

    # Topological split UVs (aligned with Foot3DRenderer dynamic oil/warmth painter, with [0.008..0.14] reserved for lower-calf skirt!)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    min_x, max_x = min(xs), max(xs)
    min_y_all, max_y = min(ys), max(ys)
    foot_min_y = -1.06 * ls
    span_x = max(1e-5, max_x - min_x)
    span_y_foot = max(1e-5, max_y - foot_min_y)
    span_y_skirt = max(1e-5, foot_min_y - min_y_all)

    for face in bm.faces:
        p_votes = sum(1 for v in face.verts if vert_meta[v]["hemi"] == "plantar")
        d_votes = sum(1 for v in face.verts if vert_meta[v]["hemi"] == "dorsal")
        is_sole = p_votes > d_votes if (p_votes != d_votes) else (face.normal.z < 0.0)
        for loop in face.loops:
            vco = loop.vert.co
            lx = (vco.x - min_x) / span_x
            if vco.y >= foot_min_y:
                lv = 0.14 + ((vco.y - foot_min_y) / span_y_foot) * 0.852
            else:
                lv = 0.008 + ((vco.y - min_y_all) / span_y_skirt) * 0.132
            u = (0.48 - lx * 0.46) if is_sole else (0.52 + lx * 0.46)
            loop[uv_layer].uv = (u, min(0.992, max(0.008, lv)))

    mesh = bpy.data.meshes.new(f"FootSkinMesh_{client_id}")
    bm.verts.index_update()
    meta_by_idx = [vert_meta[v] for v in bm.verts]
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(f"FootSkin_{client_id}_right", mesh)
    bpy.context.collection.objects.link(obj)

    vg_toes = [obj.vertex_groups.new(name=f"Toe_{k}") for k in range(5)]
    vg_squish = obj.vertex_groups.new(name="Squish")

    for idx, md in enumerate(meta_by_idx):
        if md["toe_idx"] >= 0 and md["toe_w"] > 0.001:
            vg_toes[md["toe_idx"]].add([idx], md["toe_w"], "REPLACE")
        vg_squish.add([idx], md["squish"], "REPLACE")

    for poly in obj.data.polygons:
        poly.use_smooth = True

    return obj


# ---------------------------------------------------------------------------
# 4. Subdivision + High-Resolution 3D Anatomical Sculpting + Authentic Human Toenails
# ---------------------------------------------------------------------------

def sculpt_subdivided_anatomy_and_build_nails(
    obj: bpy.types.Object,
    client_id: str,
    spec: dict,
    toes: list[dict],
) -> tuple[bpy.types.Object, dict]:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    subsurf = obj.modifiers.new(name="AnatomicalSubsurf", type="SUBSURF")
    subsurf.subdivision_type = "CATMULL_CLARK"
    subsurf.levels = 2
    subsurf.render_levels = 2
    subsurf.uv_smooth = "PRESERVE_BOUNDARIES"
    bpy.ops.object.modifier_apply(modifier="AnatomicalSubsurf")

    mesh = obj.data
    n_verts = len(mesh.vertices)

    # Guarantee 100% valid, initialized vertex normals in Blender 4.0 via BMesh normal_update()!
    bm_init = bmesh.new()
    bm_init.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm_init, faces=bm_init.faces)
    bm_init.normal_update()
    bm_init.verts.ensure_lookup_table()
    coords = np.array([v.co[:] for v in bm_init.verts], dtype=np.float64)
    norms = np.array([v.normal[:] for v in bm_init.verts], dtype=np.float64)
    bm_init.free()

    ws = spec["width_scale"]
    ls = spec["length_scale"]
    x = coords[:, 0]
    y = coords[:, 1]
    nz = norms[:, 2]

    vg_idx_map = {vg.name: vg.index for vg in obj.vertex_groups}
    toe_id_arr = np.full(n_verts, -1, dtype=np.int32)
    toe_w_arr = np.zeros(n_verts, dtype=np.float32)
    squish_arr = np.full(n_verts, 0.5, dtype=np.float32)

    for vi, v in enumerate(mesh.vertices):
        best_t = -1
        best_w = 0.02
        for g in v.groups:
            if g.group == vg_idx_map["Squish"]:
                squish_arr[vi] = g.weight
            else:
                for k in range(5):
                    if g.group == vg_idx_map[f"Toe_{k}"] and g.weight > best_w:
                        best_w = g.weight
                        best_t = k
        if best_t >= 0:
            toe_id_arr[vi] = best_t
            toe_w_arr[vi] = min(1.0, best_w)

    nail_fold_mask = np.zeros(n_verts, dtype=np.float32)
    tendon_mask = np.zeros(n_verts, dtype=np.float32)
    plantar_crease_mask = np.zeros(n_verts, dtype=np.float32)

    # ---- 1. Sculpt 3D Recessed Nail Beds + Cuticle Folds + True Human-Proportion Toenails ----
    nail_bm = bmesh.new()
    nail_uv = nail_bm.loops.layers.uv.new("UVMap")
    nail_vert_rig = {}
    shape = spec["nail_shape"]

    for k in range(5):
        td = toes[k]
        L_scaled = td["length"] * ls
        rx_scaled = td["rx"] * ws * 1.04
        nail_half_w = rx_scaled * spec["nail_wid_ratio"][k]
        # Nail length proportional to NAIL WIDTH (authentic wider/squoval/oval human toenails!)
        nail_len = (2.0 * nail_half_w) * spec["nail_aspect"][k]
        nail_len = min(nail_len, L_scaled * 0.52)

        y_tip_s = td["y_tip"] * ls
        tip_margin = (0.016 if shape == "sporty_squoval" else 0.012) * ls * (1.15 if k == 0 else 0.85)
        y_nail_end = y_tip_s - tip_margin
        y_nail_start = y_nail_end - nail_len

        def toe_cx_at_y(yv):
            t_est = np.clip((yv - td["y_base"] * ls) / max(1e-5, L_scaled), 0.0, 1.0)
            return td["x_base"] * ws + td["drift_x"] * ws * (t_est ** 1.45)

        roll_rad = math.radians(4.5 if k == 3 else (12.0 if k == 4 else 0.0)) * 0.85
        up_dir = np.array([math.sin(roll_rad), 0.0, math.cos(roll_rad)], dtype=np.float64)
        lat_dir = np.array([math.cos(roll_rad), 0.0, -math.sin(roll_rad)], dtype=np.float64)

        dorsal_toe_mask = (toe_id_arr == k) & (nz > 0.05) & (y > y_nail_start - 0.032)
        idxs = np.where(dorsal_toe_mask)[0]
        tv_pts = (y[idxs] - y_nail_start) / max(1e-5, nail_len)
        cx_pts = toe_cx_at_y(y[idxs])
        dx_local = (x[idxs] - cx_pts) * lat_dir[0]

        for ii, vi in enumerate(idxs):
            tv = tv_pts[ii]
            if -0.26 <= tv <= 1.08:
                hw = nail_half_width_envelope(shape, np.clip(tv, 0.0, 1.0)) * nail_half_w
                qx = abs(dx_local[ii]) / max(1e-5, hw)
                if tv < 0.0:
                    signed_d = (-tv / 0.20) if qx < 0.94 else math.hypot(qx - 0.94, -tv / 0.20)
                elif tv > 1.0:
                    signed_d = math.hypot(max(0.0, qx - 0.9), (tv - 1.0) / 0.16)
                else:
                    signed_d = qx - 1.0

                if signed_d < 0.04:
                    bed_w = smoothstep_scalar(0.04, -0.18, signed_d)
                    coords[vi] -= up_dir * (0.0068 * bed_w)
                if -0.06 < signed_d < 0.40 and tv < 0.94:
                    fold_bell = math.exp(-((signed_d - 0.14) / 0.12) ** 2)
                    cuticle_boost = 1.20 - 0.35 * max(0.0, tv)
                    coords[vi] += up_dir * (0.0040 * fold_bell * cuticle_boost)
                    groove = math.exp(-((signed_d - 0.01) / 0.038) ** 2)
                    coords[vi] -= up_dir * (0.0026 * groove)
                    nail_fold_mask[vi] = max(nail_fold_mask[vi], max(fold_bell, groove))

        nu, nv = 15, 15
        top_grid = []
        bot_grid = []
        nail_thick = 0.0052 if k == 0 else 0.0042
        c_curve_depth = (0.0130 if k == 0 else 0.0088) * (1.06 if shape in ("almond_oval", "narrow_camellia") else 0.85)

        # Fit a glass-smooth analytical longitudinal z_bed(tv) curve from proximal & distal dorsal anchors
        # so the 3D nail dome has zero discrete row-to-row stair-stepping!
        central_all = idxs[(tv_pts >= -0.06) & (tv_pts <= 1.06) & (np.abs(dx_local) < nail_half_w * 0.72)]
        prox_band = idxs[(tv_pts >= -0.05) & (tv_pts <= 0.32) & (np.abs(dx_local) < nail_half_w * 0.68)]
        dist_band = idxs[(tv_pts >= 0.68) & (tv_pts <= 1.05) & (np.abs(dx_local) < nail_half_w * 0.68)]
        if len(prox_band) == 0:
            prox_band = central_all if len(central_all) > 0 else idxs
        if len(dist_band) == 0:
            dist_band = central_all if len(central_all) > 0 else idxs
        z0_bed = (float(np.percentile(coords[prox_band, 2], 96)) if len(prox_band) > 0 else 0.036) + 0.0016
        z1_bed = (float(np.percentile(coords[dist_band, 2], 96)) if len(dist_band) > 0 else 0.030) + 0.0016

        def eval_nail_z_base(tv_val: float) -> float:
            t_cl = max(0.0, min(1.0, tv_val))
            z_lin = z0_bed * (1.0 - t_cl) + z1_bed * t_cl
            long_arch = math.sin(t_cl * math.pi) * (0.0038 if k == 0 else 0.0026)
            root_tuck = -0.0012 * ((1.0 - t_cl) ** 3)
            return z_lin + long_arch + root_tuck

        for iv in range(nv):
            tv = iv / (nv - 1)
            yv = y_nail_start + tv * nail_len
            cx_n = float(toe_cx_at_y(yv))
            hw = nail_half_width_envelope(shape, tv) * nail_half_w
            z_base_row = eval_nail_z_base(tv)

            t_row = []
            b_row = []
            for iu in range(nu):
                tu = (iu / (nu - 1)) * 2.0 - 1.0
                lx_n = tu * hw
                trans_drop = (tu * tu) * c_curve_depth
                base_p = np.array([cx_n, yv, z_base_row], dtype=np.float64)
                offset_lat = lat_dir * lx_n - up_dir * trans_drop

                edge_thin = 0.58 + 0.42 * (1.0 - 0.50 * (tu * tu)) * smoothstep_scalar(0.0, 0.22, tv)
                p_top = base_p + offset_lat + up_dir * (nail_thick * edge_thin)
                p_bot = base_p + offset_lat - up_dir * (nail_thick * 0.98)

                vt = nail_bm.verts.new(Vector(p_top))
                vb = nail_bm.verts.new(Vector(p_bot))
                rig_col = ((k + 1) / 5.0, 0.92, 0.10)
                nail_vert_rig[vt] = rig_col
                nail_vert_rig[vb] = rig_col
                t_row.append((vt, (tu * 0.5 + 0.5, tv)))
                b_row.append((vb, (tu * 0.5 + 0.5, tv)))
            top_grid.append(t_row)
            bot_grid.append(b_row)

        # Mathematical guarantee: clamp ALL upper-toe skin vertices under the nail footprint well below
        # the analytical nail dome (10x deeper than max skin quad chord sagitta -> 0.00% poke-through!)
        upper_toe_idxs = np.where((toe_id_arr == k) & ((coords[:, 2] > -0.015) | (nz > -0.10)) & (y > y_nail_start - 0.035))[0]
        for vi in upper_toe_idxs:
            tv_v = (coords[vi, 1] - y_nail_start) / max(1e-5, nail_len)
            if -0.03 <= tv_v <= 1.03:
                tv_c = max(0.0, min(1.0, tv_v))
                cx_v = float(toe_cx_at_y(coords[vi, 1]))
                dx_v = (coords[vi, 0] - cx_v) * lat_dir[0]
                hw_v = nail_half_width_envelope(shape, tv_c) * nail_half_w
                qx_v = abs(dx_v) / max(1e-5, hw_v)
                if qx_v < 1.03:
                    tu_c = max(-1.0, min(1.0, dx_v / max(1e-5, hw_v)))
                    z_b = eval_nail_z_base(tv_c)
                    t_drop = (tu_c * tu_c) * c_curve_depth
                    e_thin = 0.58 + 0.42 * (1.0 - 0.50 * (tu_c * tu_c)) * smoothstep_scalar(0.0, 0.22, tv_c)
                    nail_base_pt = np.array([cx_v, coords[vi, 1], z_b], dtype=np.float64) + lat_dir * (tu_c * hw_v) - up_dir * t_drop
                    nail_top_h = float(np.dot(nail_base_pt, up_dir)) + nail_thick * e_thin
                    vert_h = float(np.dot(coords[vi], up_dir))
                    edge_prox = max(qx_v, max(0.0, (0.08 - tv_v) / 0.11 + 0.85), max(0.0, (tv_v - 0.92) / 0.11 + 0.85))
                    deep_clear = (0.0076 if k == 0 else 0.0062) * smoothstep_scalar(1.03, 0.80, edge_prox)
                    rim_clear = 0.0026 * smoothstep_scalar(1.04, 0.97, edge_prox)
                    target_max_h = nail_top_h - (deep_clear + rim_clear)
                    if vert_h > target_max_h:
                        coords[vi] -= up_dir * (vert_h - target_max_h)

        def add_nail_quad(a, b, c, d):
            f = nail_bm.faces.new((a[0], b[0], c[0], d[0]))
            for lp, uv_pt in zip(f.loops, [a[1], b[1], c[1], d[1]]):
                lp[nail_uv].uv = uv_pt

        for iv in range(nv - 1):
            for iu in range(nu - 1):
                add_nail_quad(top_grid[iv][iu], top_grid[iv][iu + 1], top_grid[iv + 1][iu + 1], top_grid[iv + 1][iu])
                add_nail_quad(bot_grid[iv][iu], bot_grid[iv + 1][iu], bot_grid[iv + 1][iu + 1], bot_grid[iv][iu + 1])
        for iv in range(nv - 1):
            add_nail_quad(top_grid[iv][0], bot_grid[iv][0], bot_grid[iv + 1][0], top_grid[iv + 1][0])
            add_nail_quad(top_grid[iv][-1], top_grid[iv + 1][-1], bot_grid[iv + 1][-1], bot_grid[iv][-1])
        for iu in range(nu - 1):
            add_nail_quad(top_grid[0][iu], top_grid[0][iu + 1], bot_grid[0][iu + 1], bot_grid[0][iu])
            add_nail_quad(top_grid[-1][iu], bot_grid[-1][iu], bot_grid[-1][iu + 1], top_grid[-1][iu + 1])

    bmesh.ops.recalc_face_normals(nail_bm, faces=nail_bm.faces)
    nail_mesh = bpy.data.meshes.new(f"FootNailsMesh_{client_id}")
    nail_bm.verts.index_update()
    nail_rig_list = [nail_vert_rig[v] for v in nail_bm.verts]
    nail_bm.to_mesh(nail_mesh)
    nail_bm.free()

    nails_obj = bpy.data.objects.new(f"FootNails_{client_id}_right", nail_mesh)
    bpy.context.collection.objects.link(nails_obj)
    for poly in nails_obj.data.polygons:
        poly.use_smooth = True

    # ---- 2. Sculpt 3D Fanning Dorsal Extensor Tendons ----
    t_str = spec["tendon_strength"]
    dorsal_instep = (nz > 0.28) & (toe_id_arr < 0) & (y > -0.34 * ls) & (y < 0.62 * ls)
    d_idxs = np.where(dorsal_instep)[0]
    if len(d_idxs) > 0 and t_str > 0.001:
        yd = y[d_idxs] / ls
        xd = x[d_idxs] / ws
        ank_xs = [-0.052, -0.015, 0.014, 0.040, 0.064]
        t_env = np.sin(np.clip((yd - (-0.32)) / 0.92, 0.0, 1.0) * np.pi) ** 1.15
        total_t = np.zeros_like(yd)
        for k in range(5):
            frac_y = np.clip((yd - (-0.30)) / (toes[k]["y_base"] - (-0.30)), 0.0, 1.0)
            ray_x = ank_xs[k] * (1.0 - frac_y) + toes[k]["x_base"] * frac_y
            width_t = 0.025 if k == 0 else 0.0185
            weight_k = 1.18 if k == 0 else (1.0 - 0.10 * k)
            total_t += weight_k * np.exp(-((xd - ray_x) / width_t) ** 2)

        coords[d_idxs, 2] += total_t * t_env * t_str * (norms[d_idxs, 2] ** 1.2)
        tendon_mask[d_idxs] = np.clip(total_t * t_env, 0.0, 1.0)

    # ---- 3. Sculpt Toe Joint Wrinkles & Plantar Hallux IP / MTP / Ball Sulcus Creases ----
    toe_verts = np.where(toe_id_arr >= 0)[0]
    for vi in toe_verts:
        k = toe_id_arr[vi]
        td = toes[k]
        t_along = (coords[vi, 1] / ls - td["y_base"]) / max(1e-5, td["length"])
        if norms[vi, 2] > 0.35:
            pip_pos = 0.34 if k == 0 else 0.38
            pip_rip = (
                math.exp(-((t_along - (pip_pos - 0.025)) / 0.024) ** 2)
                + 0.75 * math.exp(-((t_along - (pip_pos + 0.025)) / 0.022) ** 2)
            )
            coords[vi, 2] -= 0.0010 * pip_rip * norms[vi, 2]
        elif norms[vi, 2] < -0.30:
            # Deep crisp MTP under-toe sulcus (t ~ 0.04) + Hallux IP / Lesser PIP flexion crease (t ~ 0.38)!
            mtp_sulc = math.exp(-((t_along - 0.04) / 0.055) ** 2)
            ip_flex = math.exp(-((t_along - 0.38) / 0.038) ** 2) * (1.25 if k == 0 else 0.90)
            crease_d = 0.0052 * mtp_sulc + 0.0034 * ip_flex
            coords[vi, 2] += crease_d * (-norms[vi, 2])
            plantar_crease_mask[vi] = min(1.0, mtp_sulc * 0.95 + ip_flex * 0.85)

    # Sculpt 3D Plantar Oblique Ball Valley (separating 1st MTP Sesamoid Ball from Lateral Ball -> Yusen!)
    sole_body = (nz < -0.30) & (toe_id_arr < 0)
    s_idxs = np.where(sole_body)[0]
    if len(s_idxs) > 0:
        ys = coords[s_idxs, 1] / ls
        xs_n = coords[s_idxs, 0] / ws
        # Curved oblique crease running from medial arch-ball transition (-0.22, +0.26) up toward 1st-2nd web (-0.06, +0.56)
        oblique_x = -0.20 + 0.45 * np.clip((ys - 0.22) / 0.34, 0.0, 1.0)
        c_oblique = np.exp(-((xs_n - oblique_x) / 0.024) ** 2) * np.exp(-((ys - 0.38) / 0.14) ** 2)
        # Transverse Yusen smile line right under central ball
        yusen_y = 0.25 + 0.12 * ((xs_n - 0.02) ** 2)
        c_yusen = np.exp(-((ys - yusen_y) / 0.022) ** 2) * np.exp(-((xs_n - 0.01) / 0.13) ** 2)
        # Fine longitudinal arch flexion lines
        arch_x1 = -0.07 + 0.03 * np.sin(ys * 5.0)
        c_arch = np.exp(-((xs_n - arch_x1) / 0.020) ** 2) * np.exp(-((ys - (-0.02)) / 0.18) ** 2)

        c_tot = c_oblique * 0.90 + c_yusen * 0.75 + c_arch * 0.55
        coords[s_idxs, 2] += c_tot * 0.0042 * (-norms[s_idxs, 2])
        plantar_crease_mask[s_idxs] = np.clip(c_tot, 0.0, 1.0)

    mesh.vertices.foreach_set("co", coords.ravel())
    mesh.update()

    bm_clean = bmesh.new()
    bm_clean.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm_clean, faces=bm_clean.faces)
    bm_clean.to_mesh(mesh)
    bm_clean.free()
    for poly in mesh.polygons:
        poly.use_smooth = True

    def write_rig_color_attr(target_mesh: bpy.types.Mesh, rgb_per_vert: np.ndarray):
        col_attr = target_mesh.color_attributes.new(name="ToeRigCol", type="BYTE_COLOR", domain="POINT")
        rgba = np.ones((len(target_mesh.vertices), 4), dtype=np.float32)
        rgba[:, :3] = np.clip(rgb_per_vert, 0.0, 1.0)
        col_attr.data.foreach_set("color", rgba.ravel())

    skin_rig_rgb = np.zeros((n_verts, 3), dtype=np.float32)
    skin_rig_rgb[:, 0] = np.where(toe_id_arr >= 0, (toe_id_arr + 1) / 5.0, 0.0)
    skin_rig_rgb[:, 1] = toe_w_arr
    skin_rig_rgb[:, 2] = squish_arr
    write_rig_color_attr(mesh, skin_rig_rgb)
    write_rig_color_attr(nail_mesh, np.array(nail_rig_list, dtype=np.float32))

    return nails_obj, {
        "nail_fold_mask": nail_fold_mask,
        "tendon_mask": tendon_mask,
        "plantar_crease_mask": plantar_crease_mask,
    }


# ---------------------------------------------------------------------------
# 5. Sculpted 3D Ankle Accessories (Aligned to 68-Deg Reclined Ankle Waist — Zero Overlap!)
# ---------------------------------------------------------------------------

def build_3d_anklet(kind: str, spec: dict) -> bpy.types.Object:
    bm = bmesh.new()
    ws = spec["width_scale"]
    ls = spec["length_scale"]
    ank_s = spec["ankle_slim"]

    # Match spine at u = 0.14 (Anterior (-0.62, +0.48), Posterior (-0.86, +0.37))
    cy = -0.740 * ls
    cz = 0.425
    shin_axis = Vector((0.0, -0.54 * ls, 0.84)).normalized()
    lat_axis = Vector((1.0, 0.0, 0.0))
    ant_axis = shin_axis.cross(lat_axis).normalized()
    if ant_axis.y < 0:
        ant_axis = -ant_axis
    center = Vector((0.0, cy, cz))

    rx = (0.132 * ank_s + 0.011) * ws
    ra = 0.138 + 0.011

    if kind == "ribbon_pink":
        # Offset outer crisscross band radially by +0.0052 so zero Z-fighting where bands cross!
        for idx_wrap, (wrap_offset, tilt_s) in enumerate([(0.018, 0.022), (-0.018, -0.024)]):
            n_seg = 56
            band_half_w = 0.021
            thick = 0.0042
            r_layer = idx_wrap * 0.0050
            rings_in = []
            rings_out = []
            for i in range(n_seg):
                a = (i / n_seg) * math.tau
                ca, sa = math.cos(a), math.sin(a)
                axial = wrap_offset + math.sin(a) * tilt_s
                radial_dir = lat_axis * (ca * (rx + r_layer)) + ant_axis * (sa * (ra + r_layer))
                radial_norm = radial_dir.normalized()
                p_in_lo = center + radial_dir + shin_axis * (axial - band_half_w)
                p_in_hi = center + radial_dir + shin_axis * (axial + band_half_w)
                p_out_lo = p_in_lo + radial_norm * thick
                p_out_hi = p_in_hi + radial_norm * thick
                rings_in.append((bm.verts.new(p_in_lo), bm.verts.new(p_in_hi)))
                rings_out.append((bm.verts.new(p_out_lo), bm.verts.new(p_out_hi)))
            for i in range(n_seg):
                inext = (i + 1) % n_seg
                bm.faces.new((rings_out[i][0], rings_out[inext][0], rings_out[inext][1], rings_out[i][1]))
                bm.faces.new((rings_in[i][0], rings_in[i][1], rings_in[inext][1], rings_in[inext][0]))
                bm.faces.new((rings_out[i][0], rings_in[i][0], rings_in[inext][0], rings_out[inext][0]))
                bm.faces.new((rings_out[i][1], rings_out[inext][1], rings_in[inext][1], rings_in[i][1]))

        knot_p = center + lat_axis * (rx + 0.014) + ant_axis * 0.012
        bmesh.ops.create_icosphere(
            bm, subdivisions=2, radius=1.0,
            matrix=Matrix.Translation(knot_p) @ Matrix.Diagonal((0.015, 0.019, 0.017, 1.0)),
        )
        for sgn in (-1.0, 1.0):
            n_u = 22
            loop_rings = []
            for iu in range(n_u):
                tu = iu / (n_u - 1)
                ang = tu * math.pi
                reach = math.sin(ang) * 0.082
                spread = math.sin(ang * 2.0) * 0.024
                lp_c = (
                    knot_p
                    + lat_axis * (reach * 0.68 + 0.005)
                    + ant_axis * (sgn * reach * 0.62 + spread * 0.25)
                    + shin_axis * (0.024 * math.sin(ang) + sgn * 0.008)
                )
                w_rib = 0.007 + 0.016 * math.sin(ang * 0.85 + 0.15)
                n_dir = (lat_axis * 0.5 - ant_axis * sgn * 0.4 + shin_axis * 0.4).normalized()
                v0 = bm.verts.new(lp_c - shin_axis * w_rib)
                v1 = bm.verts.new(lp_c + shin_axis * w_rib)
                v2 = bm.verts.new(lp_c + shin_axis * w_rib + n_dir * 0.004)
                v3 = bm.verts.new(lp_c - shin_axis * w_rib + n_dir * 0.004)
                loop_rings.append((v0, v1, v2, v3))
            for iu in range(n_u - 1):
                for m in range(4):
                    mn = (m + 1) % 4
                    bm.faces.new((loop_rings[iu][m], loop_rings[iu + 1][m], loop_rings[iu + 1][mn], loop_rings[iu][mn]))

            n_tail = 12
            tail_rings = []
            for it in range(n_tail):
                tt = it / (n_tail - 1)
                tp_c = (
                    knot_p
                    + lat_axis * (0.015 + tt * 0.062)
                    + ant_axis * (sgn * (0.014 + tt * 0.040))
                    - shin_axis * (tt * 0.095 + 0.01 * math.sin(tt * 4.0))
                )
                w_tail = 0.015 * (1.0 - 0.22 * tt)
                v0 = bm.verts.new(tp_c - ant_axis * (w_tail * 0.6))
                v1 = bm.verts.new(tp_c + ant_axis * (w_tail * 0.6))
                v2 = bm.verts.new(tp_c + ant_axis * (w_tail * 0.6) + lat_axis * 0.0035)
                v3 = bm.verts.new(tp_c - ant_axis * (w_tail * 0.6) + lat_axis * 0.0035)
                tail_rings.append((v0, v1, v2, v3))
            for it in range(n_tail - 1):
                for m in range(4):
                    mn = (m + 1) % 4
                    bm.faces.new((tail_rings[it][m], tail_rings[it + 1][m], tail_rings[it + 1][mn], tail_rings[it][mn]))

    elif kind in ("cord_orange", "kumihimo_red"):
        n_seg = 84
        r_strand = 0.0110 if kind == "kumihimo_red" else 0.0118
        for strand in range(3):
            phase = strand * (math.tau / 3.0)
            tube_rings = []
            for i in range(n_seg):
                a = (i / n_seg) * math.tau
                twist = a * 16.0 + phase
                r_off = 0.0055 * math.cos(twist)
                ax_off = 0.0085 * math.sin(twist)
                radial = lat_axis * (math.cos(a) * (rx + r_off)) + ant_axis * (math.sin(a) * (ra + r_off))
                c_pos = center + radial + shin_axis * ax_off
                rad_n = radial.normalized()
                ring = []
                for k in range(8):
                    ka = (k / 8.0) * math.tau
                    pt = c_pos + (rad_n * math.cos(ka) + shin_axis * math.sin(ka)) * r_strand
                    ring.append(bm.verts.new(pt))
                tube_rings.append(ring)
            for i in range(n_seg):
                inext = (i + 1) % n_seg
                for k in range(8):
                    kn = (k + 1) % 8
                    bm.faces.new((tube_rings[i][k], tube_rings[inext][k], tube_rings[inext][kn], tube_rings[i][kn]))

    elif kind == "silver_moon":
        n_links = 58
        rx_c = rx + 0.007
        ra_c = ra + 0.007
        charm_ang = math.radians(108.0)
        for i in range(n_links):
            a = (i / n_links) * math.tau
            dip = -0.020 * math.exp(-(((a - charm_ang + math.pi) % math.tau - math.pi) / 0.55) ** 2)
            p = center + lat_axis * (math.cos(a) * rx_c) + ant_axis * (math.sin(a) * ra_c) + shin_axis * dip
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.0078, matrix=Matrix.Translation(p))

        charm_top = (
            center
            + lat_axis * (math.cos(charm_ang) * (rx_c + 0.006))
            + ant_axis * (math.sin(charm_ang) * (ra_c + 0.010))
            - shin_axis * 0.038
        )
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.007, matrix=Matrix.Translation(charm_top + shin_axis * 0.020))

        n_arc = 19
        moon_rad = 0.028
        moon_rings = []
        tang_plane_x = (-lat_axis * math.sin(charm_ang) + ant_axis * math.cos(charm_ang)).normalized()
        out_n = (lat_axis * math.cos(charm_ang) + ant_axis * math.sin(charm_ang)).normalized()
        for ia in range(n_arc):
            ta = ia / (n_arc - 1)
            theta = -math.pi * 0.72 + ta * (math.pi * 1.44)
            taper = max(0.12, math.sin(ta * math.pi) ** 0.85)
            arc_p = charm_top + tang_plane_x * (math.sin(theta) * moon_rad) - shin_axis * (math.cos(theta) * moon_rad * 0.92)
            r_m = 0.010 * taper
            r_thick = 0.0058 * taper
            ring = []
            for k in range(8):
                ka = (k / 8.0) * math.tau
                radial_in_plane = (tang_plane_x * math.sin(theta) - shin_axis * math.cos(theta)).normalized()
                pt = arc_p + radial_in_plane * (math.cos(ka) * r_m) + out_n * (math.sin(ka) * r_thick)
                ring.append(bm.verts.new(pt))
            moon_rings.append(ring)
        for ia in range(n_arc - 1):
            for k in range(8):
                kn = (k + 1) % 8
                bm.faces.new((moon_rings[ia][k], moon_rings[ia + 1][k], moon_rings[ia + 1][kn], moon_rings[ia][kn]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"Anklet_{kind}")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(f"FootAnklet_{kind}", mesh)
    bpy.context.collection.objects.link(obj)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


# ---------------------------------------------------------------------------
# 6. Zero-Seam 3D-Coordinate & 3D-Normal Driven PBR Skin & Nail Texture Baker!
# ---------------------------------------------------------------------------

def compute_mesh_ao_and_curvature(skin_obj: bpy.types.Object, nails_obj: bpy.types.Object):
    mesh = skin_obj.data
    n_verts = len(mesh.vertices)

    bm_skin = bmesh.new()
    bm_skin.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm_skin, faces=bm_skin.faces)
    bm_skin.normal_update()
    bm_skin.verts.ensure_lookup_table()
    skin_cos = [v.co.copy() for v in bm_skin.verts]
    skin_nrms = [v.normal.copy() for v in bm_skin.verts]
    coords = np.array([c[:] for c in skin_cos], dtype=np.float32)
    norms = np.array([n[:] for n in skin_nrms], dtype=np.float32)
    bm_skin.free()

    bm_comb = bmesh.new()
    bm_comb.from_mesh(mesh)
    bm_comb.from_mesh(nails_obj.data)
    bvh = BVHTree.FromBMesh(bm_comb)
    bm_comb.free()

    n_rays = 22
    local_dirs = []
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n_rays):
        z_h = (i + 0.5) / n_rays
        r_h = math.sqrt(max(0.0, 1.0 - z_h * z_h))
        phi = i * golden_angle
        local_dirs.append(Vector((r_h * math.cos(phi), r_h * math.sin(phi), z_h)))

    ao = np.ones(n_verts, dtype=np.float32)
    max_dist = 0.12

    for vi in range(n_verts):
        nrm = skin_nrms[vi]
        if nrm.length_squared < 1e-8:
            continue
        origin = skin_cos[vi] + nrm * 0.0020
        up_ref = Vector((0.0, 1.0, 0.0)) if abs(nrm.y) < 0.9 else Vector((1.0, 0.0, 0.0))
        t1 = nrm.cross(up_ref).normalized()
        t2 = nrm.cross(t1).normalized()

        occ_sum = 0.0
        weight_sum = 0.0
        for ld in local_dirs:
            ray_d = t1 * ld.x + t2 * ld.y + nrm * ld.z
            hit_loc, _, _, hit_dist = bvh.ray_cast(origin, ray_d, max_dist)
            w = ld.z
            weight_sum += w
            if hit_loc is not None:
                occ_sum += w * (1.0 - (hit_dist / max_dist) ** 0.72)
        ao[vi] = max(0.16, 1.0 - (occ_sum / max(1e-5, weight_sum)) * 0.95)

    edges = np.empty(len(mesh.edges) * 2, dtype=np.int32)
    mesh.edges.foreach_get("vertices", edges)
    edges = edges.reshape((-1, 2))

    nbr_sum = np.zeros_like(coords)
    nbr_cnt = np.zeros(n_verts, dtype=np.float32)
    np.add.at(nbr_sum, edges[:, 0], coords[edges[:, 1]])
    np.add.at(nbr_sum, edges[:, 1], coords[edges[:, 0]])
    np.add.at(nbr_cnt, edges[:, 0], 1.0)
    np.add.at(nbr_cnt, edges[:, 1], 1.0)

    nbr_avg = nbr_sum / np.maximum(1.0, nbr_cnt)[:, None]
    curv = np.clip(np.sum((coords - nbr_avg) * norms, axis=1) / 0.0040, -1.6, 1.6)
    return ao, curv, coords, norms


def splat_mesh_channels_to_uv(mesh: bpy.types.Mesh, channels: np.ndarray, tex_size: int = 512) -> np.ndarray:
    uv_data = mesh.uv_layers.active.data
    n_loops = len(mesh.loops)
    loop_v = np.empty(n_loops, dtype=np.int32)
    loop_uv = np.empty(n_loops * 2, dtype=np.float32)
    mesh.loops.foreach_get("vertex_index", loop_v)
    uv_data.foreach_get("uv", loop_uv)
    loop_uv = loop_uv.reshape((n_loops, 2))

    pts_uv = [loop_uv]
    pts_val = [channels[loop_v]]

    poly_starts = np.empty(len(mesh.polygons), dtype=np.int32)
    poly_totals = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get("loop_start", poly_starts)
    mesh.polygons.foreach_get("loop_total", poly_totals)
    q_starts = poly_starts[poly_totals == 4]
    if len(q_starts) > 0:
        uv0, uv1, uv2, uv3 = loop_uv[q_starts], loop_uv[q_starts + 1], loop_uv[q_starts + 2], loop_uv[q_starts + 3]
        c0, c1, c2, c3 = channels[loop_v[q_starts]], channels[loop_v[q_starts + 1]], channels[loop_v[q_starts + 2]], channels[loop_v[q_starts + 3]]
        for bu, bv in [(0.5, 0.5), (0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75), (0.5, 0.25), (0.5, 0.75), (0.25, 0.5), (0.75, 0.5)]:
            w0, w1, w2, w3 = (1 - bu) * (1 - bv), bu * (1 - bv), bu * bv, (1 - bu) * bv
            pts_uv.append(w0 * uv0 + w1 * uv1 + w2 * uv2 + w3 * uv3)
            pts_val.append(w0 * c0 + w1 * c1 + w2 * c2 + w3 * c3)

    all_uv = np.concatenate(pts_uv, axis=0)
    all_val = np.concatenate(pts_val, axis=0)

    n_ch = channels.shape[1]
    grid_acc = np.zeros((tex_size, tex_size, n_ch), dtype=np.float32)
    grid_w = np.zeros((tex_size, tex_size), dtype=np.float32)

    px = np.clip((all_uv[:, 0] * (tex_size - 1) + 0.5).astype(np.int32), 0, tex_size - 1)
    py = np.clip((all_uv[:, 1] * (tex_size - 1) + 0.5).astype(np.int32), 0, tex_size - 1)

    np.add.at(grid_acc, (py, px), all_val)
    np.add.at(grid_w, (py, px), 1.0)

    def box_blur_2d(arr):
        p = np.pad(arr, ((1, 1), (1, 1), (0, 0)), mode="edge")
        h = (p[:, :-2] + 2.0 * p[:, 1:-1] + p[:, 2:]) * 0.25
        return (h[:-2, :] + 2.0 * h[1:-1, :] + h[2:, :]) * 0.25

    wgt = grid_w[:, :, None]
    filled = np.where(wgt > 1e-4, grid_acc / np.maximum(1e-4, wgt), 0.0)
    mask = (wgt > 1e-4).astype(np.float32)
    cur_f, cur_m = filled, mask
    for _ in range(14):
        bf = box_blur_2d(cur_f * cur_m)
        bm_w = box_blur_2d(cur_m)
        nxt = np.where(bm_w > 1e-5, bf / np.maximum(1e-5, bm_w), cur_f)
        cur_f = np.where(cur_m > 0.5, cur_f, nxt)
        cur_m = np.clip(bm_w * 3.0, 0.0, 1.0)

    return box_blur_2d(cur_f)


def bake_pbr_skin_and_nail_textures(
    client_id: str,
    spec: dict,
    skin_obj: bpy.types.Object,
    nails_obj: bpy.types.Object,
    sculpt_info: dict,
):
    """
    Zero-Seam 3D-Position & 3D-Normal PBR Skin Baker:
    Every pixel evaluates shading from the splatted 3D coordinates (X3D, Y3D, Z3D) and 3D normal (NZ3D),
    so Dorsal and Plantar UV islands match with 100.0% seamless continuity across every side border & heel!
    """
    ao, curv, coords, norms = compute_mesh_ao_and_curvature(skin_obj, nails_obj)
    ws = spec["width_scale"]
    ls = spec["length_scale"]

    channels = np.stack([
        ao,
        curv,
        sculpt_info["nail_fold_mask"],
        sculpt_info["tendon_mask"],
        sculpt_info["plantar_crease_mask"],
        coords[:, 0] / ws,   # X3D unscaled (-0.31 .. +0.31)
        coords[:, 1] / ls,   # Y3D unscaled (-0.88 .. +0.90)
        coords[:, 2],        # Z3D (-0.125 .. +0.72)
        norms[:, 2],         # NZ3D (-1.0 sole .. +1.0 dorsal)
    ], axis=1).astype(np.float32)

    baked_512 = splat_mesh_channels_to_uv(skin_obj.data, channels, tex_size=512)
    size = 1024
    baked = np.repeat(np.repeat(baked_512, 2, axis=0), 2, axis=1)
    # 1 light 3x3 smoothing pass after 2x upsample for silky sub-texel interpolation
    p_b = np.pad(baked, ((1, 1), (1, 1), (0, 0)), mode="edge")
    baked = ((p_b[:, :-2] + 2 * p_b[:, 1:-1] + p_b[:, 2:]) * 0.25)
    baked = ((baked[:-2, :] + 2 * baked[1:-1, :] + baked[2:, :]) * 0.25)

    ao_map = np.clip(baked[:, :, 0], 0.16, 1.0)
    curv_map = baked[:, :, 1]
    fold_map = np.clip(baked[:, :, 2], 0.0, 1.0)
    tendon_map = np.clip(baked[:, :, 3], 0.0, 1.0)
    pcrease_map = np.clip(baked[:, :, 4], 0.0, 1.0)
    x3d = baked[:, :, 5]
    y3d = baked[:, :, 6]
    z3d = baked[:, :, 7]
    nz3d = baked[:, :, 8]

    # Continuous 3D plantar vs dorsal orientation weights (ZERO hard UV seam!!)
    w_plantar = smoothstep_np(0.08, -0.52, nz3d) * smoothstep_np(0.20, 0.02, z3d)
    w_dorsal = smoothstep_np(-0.08, 0.48, nz3d)

    def gauss3d_xy(cx, cy, sx, sy):
        return np.exp(-0.5 * (((x3d - cx) / sx) ** 2 + ((y3d - cy) / sy) ** 2))

    def smooth_noise(x, y):
        ix, iy = np.floor(x), np.floor(y)
        fx, fy = x - ix, y - iy
        ux, uy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)

        def h(a, b):
            s = np.sin(a * 127.1 + b * 311.7) * 43758.5453
            return s - np.floor(s)

        return (h(ix, iy) * (1 - ux) + h(ix + 1, iy) * ux) * (1 - uy) + (
            h(ix, iy + 1) * (1 - ux) + h(ix + 1, iy + 1) * ux
        ) * uy

    n_med = smooth_noise((x3d + 0.5) * 32.0, (y3d + 1.0) * 36.0) - 0.5
    n_pore = smooth_noise((x3d + 0.5) * 185.0 + 3.7, (y3d + 1.0) * 195.0 + 6.1) - 0.5
    ridge_wave = np.sin(((x3d + 0.5) * 140.0 + (y3d + 1.0) * 155.0 + n_med * 3.2) * math.pi) * 0.5
    micro = n_med * 0.55 + n_pore * 0.45

    # ---- True 3D Anatomical Capillary Blush & Arch Pallor ----
    # 1) Plantar weight-bearing rosy cushions (evaluated smoothly in 3D space!):
    sole_pad_blush = w_plantar * (
        0.58 * gauss3d_xy(0.00, -0.49, 0.14, 0.14)    # Rounded calcaneal heel fat pad
        + 0.56 * gauss3d_xy(-0.14, 0.42, 0.12, 0.13)  # 1st MTP sesamoid ball cushion
        + 0.48 * gauss3d_xy(0.11, 0.36, 0.13, 0.12)   # Lateral 2nd-5th metatarsal cushion
        + 0.32 * gauss3d_xy(0.19, -0.02, 0.08, 0.28)  # Outer lateral weight-bearing border
        + 0.62 * gauss3d_xy(-0.01, 0.77, 0.25, 0.12)  # All 5 plump rosy distal toe pads!
    )
    # 2) Dorsal capillary warmth (toe tips, cuticles, & ankle malleoli — continuous across 3D horizon!):
    dorsal_warmth = (
        0.36 * w_dorsal * gauss3d_xy(0.00, 0.76, 0.25, 0.12)
        + 0.30 * fold_map
        + 0.24 * gauss3d_xy(-0.15, -0.44, 0.07, 0.08) * smoothstep_np(0.05, 0.36, z3d)  # Medial malleolus
        + 0.22 * gauss3d_xy(0.15, -0.48, 0.07, 0.08) * smoothstep_np(0.05, 0.36, z3d)   # Lateral malleolus
        + 0.22 * gauss3d_xy(0.00, -0.66, 0.09, 0.08) * smoothstep_np(-0.06, 0.12, z3d)  # Posterior calcaneal rim blush
    )
    blush = np.clip(sole_pad_blush + dorsal_warmth, 0.0, 0.68)

    # 3) Creamy non-weight-bearing Medial Arch Pallor & Dorsal Convex Tendon Pallor:
    arch_pallor = 0.44 * w_plantar * gauss3d_xy(-0.12, -0.04, 0.11, 0.20)
    convex_pallor = np.clip(curv_map * 0.20 + tendon_map * 0.28 + arch_pallor, 0.0, 0.52)

    # 4) Fine 3D plantar flexion lines (complementing the 3D sculpted grooves!)
    oblique_x = -0.20 + 0.45 * np.clip((y3d - 0.22) / 0.34, 0.0, 1.0)
    tex_crease = w_plantar * (
        0.55 * np.exp(-((x3d - oblique_x) / 0.011) ** 2) * gauss3d_xy(-0.06, 0.38, 0.14, 0.13)
        + 0.42 * np.exp(-((x3d - (-0.07 + 0.025 * np.sin(y3d * 6.0))) / 0.010) ** 2) * gauss3d_xy(-0.07, -0.02, 0.09, 0.18)
        + 0.38 * np.exp(-((x3d - (-0.02 + 0.020 * np.cos(y3d * 7.0))) / 0.009) ** 2) * gauss3d_xy(-0.02, 0.02, 0.08, 0.15)
        + 0.35 * np.exp(-((y3d - (-0.33 + 0.03 * np.cos(x3d * 8.0))) / 0.012) ** 2) * gauss3d_xy(0.00, -0.33, 0.13, 0.06)
    )

    # 5) Delicate translucent dorsal veins over mid-instep
    vein = np.zeros_like(x3d)
    if spec["vein_alpha"] > 0.01:
        vx1 = -0.07 + 0.035 * np.sin(y3d * 6.5)
        vx2 = 0.06 - 0.030 * np.cos(y3d * 5.5)
        v_zone = w_dorsal * gauss3d_xy(0.00, 0.14, 0.16, 0.24) * smoothstep_np(0.32, 0.12, z3d)
        vein = (np.exp(-((x3d - vx1) / 0.009) ** 2) + 0.8 * np.exp(-((x3d - vx2) / 0.008) ** 2)) * v_zone

    # 6) Baked 3D Ambient Occlusion + Sculpted Crease Warmth
    concavity = np.clip(-curv_map, 0.0, 1.3) * 0.34 + pcrease_map * 0.38 + tex_crease * 0.36 + fold_map * 0.32
    ao_shade = np.clip((1.0 - ao_map) * 0.76 + concavity * 0.44, 0.0, 0.76)

    sr, sg, sb = spec["skin_base"]
    pr, pg, pb = spec["skin_pallor"]
    br, bg, bb = spec["skin_blush"]
    cr_c, cg_c, cb_c = spec["skin_crease"]

    r = sr * (1.0 - convex_pallor) + pr * convex_pallor
    g = sg * (1.0 - convex_pallor) + pg * convex_pallor
    b = sb * (1.0 - convex_pallor) + pb * convex_pallor

    r = r * (1.0 - blush) + br * blush
    g = g * (1.0 - blush) + bg * blush
    b = b * (1.0 - blush) + bb * blush

    v_amt = np.clip(vein * spec["vein_alpha"], 0.0, 0.18)
    r = r * (1.0 - v_amt) + (sr * 0.70) * v_amt
    g = g * (1.0 - v_amt) + (sg * 0.84) * v_amt
    b = b * (1.0 - v_amt) + min(1.0, sb * 1.05) * v_amt

    r = r * (1.0 - ao_shade) + cr_c * ao_shade + micro * 0.014
    g = g * (1.0 - ao_shade) + cg_c * ao_shade + micro * 0.012
    b = b * (1.0 - ao_shade) + cb_c * ao_shade + micro * 0.011

    base_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_base.png")
    rough_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_rough.png")
    norm_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_normal.png")

    write_png_rgb(base_path, (np.clip(np.stack([r, g, b], axis=-1), 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8))

    rough = (0.60 + 0.06 * w_plantar) + micro * 0.04 + concavity * 0.12 - convex_pallor * 0.07
    rough = np.clip(rough, 0.46, 0.85)
    write_png_rgb(rough_path, (np.stack([rough, rough, rough], axis=-1) * 255.0 + 0.5).astype(np.uint8))

    height = (
        n_pore * 0.085
        + w_plantar * (ridge_wave * 0.032 - tex_crease * 0.55 - pcrease_map * 0.25)
        + w_dorsal * (tendon_map * 0.20 - fold_map * 0.26)
        - np.clip(-curv_map, 0.0, 1.0) * 0.16
    )
    strength = 0.82
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    dx[:, 0] = dx[:, -1] = 0.0
    dy[0, :] = dy[-1, :] = 0.0
    nx, ny = -dx, -dy
    nz_m = np.ones_like(nx)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz_m * nz_m)
    write_png_rgb(
        norm_path,
        (np.clip(np.stack([nx * inv_l * 0.5 + 0.5, ny * inv_l * 0.5 + 0.5, nz_m * inv_l * 0.5 + 0.5], axis=-1), 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8),
    )

    # ---- 512x512 Toenail PBR Texture ----
    nsize = 512
    nu_1d = np.linspace(0.0, 1.0, nsize, dtype=np.float32)
    nv_1d = np.linspace(0.0, 1.0, nsize, dtype=np.float32)
    nu_g, nv_g = np.meshgrid(nu_1d, nv_1d)

    nr_c, ng_c, nb_c = spec["nail_color"]
    dr_c, dg_c, db_c = spec["nail_deep"]

    grad_t = smoothstep_np(0.15, 0.85, nv_g)
    nr = nr_c * (1.0 - grad_t * 0.28) + dr_c * (grad_t * 0.28)
    ng = ng_c * (1.0 - grad_t * 0.28) + dg_c * (grad_t * 0.28)
    nb = nb_c * (1.0 - grad_t * 0.28) + db_c * (grad_t * 0.28)

    lunula_arc = 0.24 * (1.0 - ((nu_g - 0.5) * 1.80) ** 2)
    lunula_mask = smoothstep_np(lunula_arc + 0.04, lunula_arc - 0.03, nv_g) * spec["lunula_strength"]
    nr = nr * (1.0 - lunula_mask * 0.58) + 0.99 * (lunula_mask * 0.58)
    ng = ng * (1.0 - lunula_mask * 0.58) + 0.94 * (lunula_mask * 0.58)
    nb = nb * (1.0 - lunula_mask * 0.58) + 0.94 * (lunula_mask * 0.58)

    if spec["french_tip"] > 0.01:
        smile_line = 0.84 + 0.06 * ((nu_g - 0.5) * 2.0) ** 2
        tip_mask = smoothstep_np(smile_line - 0.025, smile_line + 0.025, nv_g) * spec["french_tip"]
        nr = nr * (1.0 - tip_mask * 0.62) + 0.99 * (tip_mask * 0.62)
        ng = ng * (1.0 - tip_mask * 0.62) + 0.95 * (tip_mask * 0.62)
        nb = nb * (1.0 - tip_mask * 0.62) + 0.94 * (tip_mask * 0.62)

    edge_ao = (
        0.25 * smoothstep_np(0.09, 0.0, nv_g)
        + 0.20 * smoothstep_np(0.11, 0.0, nu_g)
        + 0.20 * smoothstep_np(0.89, 1.0, nu_g)
    )
    striation = (np.sin(nu_g * 190.0) * 0.5 + np.sin(nu_g * 430.0 + 1.3) * 0.5) * 0.008
    nr = np.clip(nr * (1.0 - edge_ao) + dr_c * 0.52 * edge_ao + striation, 0.0, 1.0)
    ng = np.clip(ng * (1.0 - edge_ao) + dg_c * 0.52 * edge_ao + striation, 0.0, 1.0)
    nb = np.clip(nb * (1.0 - edge_ao) + db_c * 0.52 * edge_ao + striation, 0.0, 1.0)

    nail_base_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_nail_base.png")
    write_png_rgb(nail_base_path, (np.stack([nr, ng, nb], axis=-1) * 255.0 + 0.5).astype(np.uint8))

    def load_packed(filepath: str, colorspace: str):
        img = bpy.data.images.load(filepath, check_existing=False)
        img.colorspace_settings.name = colorspace
        img.pack()
        return img

    return (
        load_packed(base_path, "sRGB"),
        load_packed(rough_path, "Non-Color"),
        load_packed(norm_path, "Non-Color"),
        load_packed(nail_base_path, "sRGB"),
    )


# ---------------------------------------------------------------------------
# 7. PBR Materials & Export
# ---------------------------------------------------------------------------

def create_skin_material(client_id: str, img_base, img_rough, img_norm):
    mat = bpy.data.materials.new(name=f"Skin_{client_id}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Specular IOR Level"].default_value = 0.36
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = 0.24
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.032
    if "Subsurface Radius" in bsdf.inputs:
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.38, 0.26)
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = 0.22
        bsdf.inputs["Sheen Roughness"].default_value = 0.68

    tex_base = nt.nodes.new("ShaderNodeTexImage")
    tex_base.image = img_base
    nt.links.new(tex_base.outputs["Color"], bsdf.inputs["Base Color"])

    tex_rough = nt.nodes.new("ShaderNodeTexImage")
    tex_rough.image = img_rough
    nt.links.new(tex_rough.outputs["Color"], bsdf.inputs["Roughness"])

    tex_norm = nt.nodes.new("ShaderNodeTexImage")
    tex_norm.image = img_norm
    norm_node = nt.nodes.new("ShaderNodeNormalMap")
    norm_node.inputs["Strength"].default_value = 0.36
    nt.links.new(tex_norm.outputs["Color"], norm_node.inputs["Color"])
    nt.links.new(norm_node.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_nail_material(client_id: str, img_nail):
    mat = bpy.data.materials.new(name=f"Nail_{client_id}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.10
    bsdf.inputs["Specular IOR Level"].default_value = 0.72
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 1.0
        bsdf.inputs["Coat Roughness"].default_value = 0.05

    tex_nail = nt.nodes.new("ShaderNodeTexImage")
    tex_nail.image = img_nail
    nt.links.new(tex_nail.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_accessory_material(kind: str):
    mat = bpy.data.materials.new(name=f"Acc_{kind}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if kind == "ribbon_pink":
        bsdf.inputs["Base Color"].default_value = (0.93, 0.62, 0.73, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.26
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.65
    elif kind == "cord_orange":
        bsdf.inputs["Base Color"].default_value = (0.86, 0.44, 0.15, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.64
    elif kind == "silver_moon":
        bsdf.inputs["Base Color"].default_value = (0.89, 0.91, 0.95, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.95
        bsdf.inputs["Roughness"].default_value = 0.15
    elif kind == "kumihimo_red":
        bsdf.inputs["Base Color"].default_value = (0.68, 0.11, 0.15, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.42
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.45
    return mat


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def mirror_object_x(src_obj: bpy.types.Object, new_name: str) -> bpy.types.Object:
    dup = src_obj.copy()
    dup.data = src_obj.data.copy()
    dup.name = new_name
    bpy.context.collection.objects.link(dup)
    dup.scale = (-1.0, 1.0, 1.0)
    bpy.ops.object.select_all(action="DESELECT")
    dup.select_set(True)
    bpy.context.view_layer.objects.active = dup
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

    bm = bmesh.new()
    bm.from_mesh(dup.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(dup.data)
    bm.free()
    for poly in dup.data.polygons:
        poly.use_smooth = True
    return dup


def build_and_export_client(client_id: str, spec: dict, render_preview: bool = True):
    clear_scene()
    print(f"\n=== Remodeling Pure-Quad Anatomical 3D Feet: {spec['label']} ({client_id}) ===")

    toes = compute_toe_layout(spec)
    r_skin = build_pure_quad_foot_cage(client_id, spec, toes)
    r_nails, sculpt_info = sculpt_subdivided_anatomy_and_build_nails(r_skin, client_id, spec, toes)
    anklet = build_3d_anklet(spec["accessory"], spec)

    img_base, img_rough, img_norm, img_nail = bake_pbr_skin_and_nail_textures(
        client_id, spec, r_skin, r_nails, sculpt_info
    )
    skin_mat = create_skin_material(client_id, img_base, img_rough, img_norm)
    nail_mat = create_nail_material(client_id, img_nail)
    acc_mat = create_accessory_material(spec["accessory"])

    r_skin.data.materials.append(skin_mat)
    r_nails.data.materials.append(nail_mat)
    anklet.data.materials.append(acc_mat)
    r_skin.vertex_groups.clear()

    l_skin = mirror_object_x(r_skin, f"FootSkin_{client_id}_left")
    l_nails = mirror_object_x(r_nails, f"FootNails_{client_id}_left")

    if spec["accessory_side"] == "left":
        anklet_final = mirror_object_x(anklet, f"FootAnklet_{client_id}_left")
        bpy.data.objects.remove(anklet, do_unlink=True)
    else:
        anklet_final = anklet
        anklet_final.name = f"FootAnklet_{client_id}_right"

    right_root = bpy.data.objects.new("RightFoot", None)
    left_root = bpy.data.objects.new("LeftFoot", None)
    bpy.context.collection.objects.link(right_root)
    bpy.context.collection.objects.link(left_root)

    r_skin.parent = right_root
    r_nails.parent = right_root
    l_skin.parent = left_root
    l_nails.parent = left_root
    if spec["accessory_side"] == "left":
        anklet_final.parent = left_root
    else:
        anklet_final.parent = right_root

    out_glb = os.path.join(OUT_MODELS_DIR, f"feet-{client_id}.glb")
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(
        filepath=out_glb,
        export_format="GLB",
        export_texcoords=True,
        export_normals=True,
        export_attributes=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=90,
        export_apply=False,
    )
    kb = os.path.getsize(out_glb) / 1024.0
    print(f"Exported {out_glb} ({kb:.1f} KB, skin_verts={len(r_skin.data.vertices)}, nail_verts={len(r_nails.data.vertices)})")

    if render_preview:
        render_turnaround_sheet(client_id, left_root, right_root)


def render_turnaround_sheet(client_id: str, left_root, right_root):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 28
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 1024
    scene.render.resolution_y = 680
    try:
        scene.view_settings.view_transform = "Filmic"
    except Exception:
        scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = -0.10

    world = bpy.data.worlds.new("SpaStudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.76, 0.72, 0.68, 1.0)
    bg.inputs["Strength"].default_value = 0.52

    def add_light(name, loc, energy, color, size=2.6):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        lobj.location = loc
        lobj.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lobj)

    add_light("KeySun", (2.4, 1.4, 3.8), 205, (1.0, 0.95, 0.88), 3.0)
    add_light("FillWarm", (-2.5, -0.6, 2.8), 105, (1.0, 0.91, 0.93), 3.4)
    add_light("RimBack", (0.0, 2.6, 1.5), 95, (1.0, 0.97, 0.90), 2.4)

    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    # 1. Top / Dorsal View
    left_root.location = (-0.46, 0.0, 0.0)
    left_root.rotation_euler = (0.0, 0.0, 0.0)
    right_root.location = (0.46, 0.0, 0.0)
    right_root.rotation_euler = (0.0, 0.0, 0.0)
    cam.location = (0.0, 0.04, 3.85)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"v7_{client_id}_top.png")
    bpy.ops.render.render(write_still=True)

    # 2. Sole / Plantar View
    left_root.location = (0.46, 0.0, 0.0)
    left_root.rotation_euler = (0.0, math.pi, 0.0)
    right_root.location = (-0.46, 0.0, 0.0)
    right_root.rotation_euler = (0.0, math.pi, 0.0)
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"v7_{client_id}_sole.png")
    bpy.ops.render.render(write_still=True)

    # 3. Medial Side & 3/4 Arch Profile View (hide LeftFoot so we get a clean unobstructed view of RightFoot's medial arch!)
    left_root.hide_render = True
    right_root.location = (0.0, 0.0, 0.0)
    right_root.rotation_euler = (0.0, 0.0, 0.0)
    cam.location = (-2.05, -0.55, 0.62)
    cam.rotation_euler = (Vector((0.0, 0.06, 0.08)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"v7_{client_id}_profile.png")
    bpy.ops.render.render(write_still=True)
    left_root.hide_render = False


def main():
    only = None
    do_render = True
    if "--" in sys.argv:
        args = sys.argv[sys.argv.index("--") + 1:]
        for a in args:
            if a == "--no-render":
                do_render = False
            else:
                only = a

    for cid, spec in FOOT_SPECS.items():
        if only and cid != only:
            continue
        build_and_export_client(cid, spec, render_preview=do_render)


if __name__ == "__main__":
    main()
