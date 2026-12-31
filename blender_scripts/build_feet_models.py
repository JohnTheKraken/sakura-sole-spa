"""
Blender 4.0 Headless Anatomical 3D Foot Sculpting & PBR Texturing Pipeline
for Sakura Sole Spa (Kraken Games Studio).

Generates 4 anatomically distinct, sculpted, UV-mapped, PBR-textured 3D foot pairs (.glb):
  - feet-hana.glb : High-Arch Pointe (sculpted high arch, tapered Egyptian toes, pink satin ribbon)
  - feet-ren.glb  : Broad Flat-Arch Sprinter (wide forefoot, flat arch, Greek 2nd-toe longest, orange braided cord)
  - feet-aoi.glb  : Petite Soft-Cushioned (compact plump pads, even rounded toes, silver moon charm anklet)
  - feet-yuki.glb : Long Narrow Seiza Instep (elongated slender narrow feet, dorsal tendons, crimson kumihimo cord)
"""

import math
import os
import struct
import sys
import zlib
import numpy as np
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
OUT_MODELS_DIR = os.path.join(PROJECT_DIR, "public", "models")
TEX_CACHE_DIR = os.path.join(SCRIPT_DIR, "_tex_cache")
PREVIEW_DIR = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/c07890a4-5185-4bf3-b4e9-fa554d45f9d0/scratch"

os.makedirs(OUT_MODELS_DIR, exist_ok=True)
os.makedirs(TEX_CACHE_DIR, exist_ok=True)
os.makedirs(PREVIEW_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# 0. Fast Pure-Python PNG Writer (Zero Blender buffer-flush quirks!)
# ---------------------------------------------------------------------------

def write_png_rgb(filepath: str, rgb_u8: np.ndarray):
    """Write an HxWx3 uint8 numpy array directly to a valid RGB PNG file (top-to-bottom)."""
    h, w, c = rgb_u8.shape
    assert c == 3
    # Flip vertically so row 0 of numpy (v=0 bottom) becomes bottom of PNG (standard UV convention)
    flipped = np.ascontiguousarray(rgb_u8[::-1, :, :])
    # Prefix each scanline with filter byte 0
    raw = np.empty((h, w * 3 + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = flipped.reshape(h, w * 3)
    compressed = zlib.compress(raw.tobytes(), level=6)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )
    with open(filepath, "wb") as f:
        f.write(png_bytes)


# ---------------------------------------------------------------------------
# 1. Anatomically Calibrated 3D Foot Structure Profiles (Right Foot Local Space)
#    -X = Medial (Big toe / inner arch side)
#    +X = Lateral (Pinky / outer border side)
#    +Y = Toward toes, -Y = Toward heel & ankle
#    +Z = Dorsal (Top), -Z = Plantar (Sole)
# ---------------------------------------------------------------------------

FOOT_SPECS = {
    "hana": {
        "label": "Hana · High-Arch Pointe",
        "length_scale": 1.00,
        "width_scale": 0.93,
        "arch_height": 0.145,       # Deep sculpted ballet medial arch hollow
        "arch_pinch": 0.088,        # Graceful slender ballet waist
        "heel_width": 0.245,
        "ball_width": 0.365,
        "instep_height": 0.280,     # High sculpted dancer instep
        "tendon_relief": 0.011,
        "toe_pad_plump": 1.00,
        # Diagonal metatarsal front curve: medial y_front -> lateral y_front
        "meta_y_med": 0.61,
        "meta_y_lat": 0.43,
        # Egyptian tapered toes: big toe longest, softly nestled natural spacing
        # (x_base, y_base, length, rx, rz, yaw_deg, curl_deg)
        "toes": [
            (-0.236, 0.560, 0.295, 0.092, 0.072,  1.0, -5.0),  # Big toe
            (-0.074, 0.580, 0.262, 0.053, 0.052,  0.2, -7.0),  # 2nd
            ( 0.044, 0.550, 0.226, 0.049, 0.048, -1.6, -8.5),  # 3rd
            ( 0.152, 0.495, 0.192, 0.045, 0.045, -4.0, -9.5),  # 4th
            ( 0.248, 0.418, 0.152, 0.042, 0.042, -7.0, -10.5), # Pinky
        ],
        "skin_base": (0.97, 0.80, 0.72),
        "skin_blush": (0.94, 0.54, 0.61),
        "skin_shadow": (0.80, 0.58, 0.52),
        "nail_color": (0.94, 0.46, 0.64),  # Sakura pearl pink gel lacquer
        "accessory": "ribbon_pink",
        "accessory_side": "right",
    },
    "ren": {
        "label": "Ren · Broad Flat-Arch Sprinter",
        "length_scale": 1.02,
        "width_scale": 1.13,
        "arch_height": 0.036,       # Broad muscular flat-arch sprinter footprint
        "arch_pinch": 0.018,        # Full wide athletic midfoot
        "heel_width": 0.295,
        "ball_width": 0.405,
        "instep_height": 0.238,
        "tendon_relief": 0.016,
        "toe_pad_plump": 1.06,
        "meta_y_med": 0.59,
        "meta_y_lat": 0.42,
        # Greek athletic toes: 2nd toe noticeably longer than big toe!
        "toes": [
            (-0.242, 0.550, 0.270, 0.096, 0.075,  0.6, -4.0),  # Big toe
            (-0.076, 0.580, 0.308, 0.056, 0.055,  0.0, -5.5),  # 2nd (LONGEST!)
            ( 0.048, 0.550, 0.258, 0.052, 0.051, -1.6, -6.5),  # 3rd
            ( 0.164, 0.492, 0.214, 0.048, 0.047, -4.0, -7.5),  # 4th
            ( 0.264, 0.412, 0.168, 0.045, 0.044, -6.8, -8.5),  # Pinky
        ],
        "skin_base": (0.89, 0.68, 0.54),
        "skin_blush": (0.87, 0.49, 0.42),
        "skin_shadow": (0.69, 0.47, 0.36),
        "nail_color": (0.94, 0.50, 0.14),  # Sunset tangerine
        "accessory": "cord_orange",
        "accessory_side": "right",
    },
    "aoi": {
        "label": "Aoi · Petite Soft-Cushioned",
        "length_scale": 0.87,
        "width_scale": 1.06,
        "arch_height": 0.082,
        "arch_pinch": 0.044,
        "heel_width": 0.282,
        "ball_width": 0.388,
        "instep_height": 0.248,
        "tendon_relief": 0.004,     # Smooth plush soft instep
        "toe_pad_plump": 1.15,      # Extra plump soft cushions
        "meta_y_med": 0.58,
        "meta_y_lat": 0.42,
        # Compact even rounded Giselle/square toes
        "toes": [
            (-0.232, 0.542, 0.240, 0.094, 0.076,  1.0, -5.0),  # Big toe
            (-0.074, 0.556, 0.236, 0.056, 0.055,  0.2, -6.0),  # 2nd
            ( 0.048, 0.534, 0.224, 0.052, 0.051, -1.4, -7.0),  # 3rd
            ( 0.160, 0.484, 0.194, 0.048, 0.047, -3.8, -8.0),  # 4th
            ( 0.258, 0.412, 0.156, 0.045, 0.044, -6.5, -9.0),  # Pinky
        ],
        "skin_base": (0.98, 0.86, 0.81),
        "skin_blush": (0.93, 0.58, 0.69),
        "skin_shadow": (0.83, 0.66, 0.62),
        "nail_color": (0.68, 0.52, 0.90),  # Lavender cloud
        "accessory": "silver_moon",
        "accessory_side": "left",
    },
    "yuki": {
        "label": "Yuki · Long Narrow Seiza Instep",
        "length_scale": 1.07,
        "width_scale": 0.85,
        "arch_height": 0.120,
        "arch_pinch": 0.072,
        "heel_width": 0.235,
        "ball_width": 0.345,
        "instep_height": 0.262,
        "tendon_relief": 0.022,     # Prominent elegant dorsal seiza tendons
        "toe_pad_plump": 0.94,
        "meta_y_med": 0.62,
        "meta_y_lat": 0.43,
        # Long slender aristocratic toes
        "toes": [
            (-0.222, 0.570, 0.312, 0.086, 0.068,  1.0, -4.5),  # Big toe
            (-0.066, 0.590, 0.295, 0.050, 0.049,  0.0, -6.0),  # 2nd
            ( 0.044, 0.560, 0.258, 0.047, 0.046, -1.4, -7.0),  # 3rd
            ( 0.146, 0.504, 0.216, 0.044, 0.043, -3.6, -8.0),  # 4th
            ( 0.234, 0.424, 0.172, 0.040, 0.039, -6.4, -9.0),  # Pinky
        ],
        "skin_base": (0.98, 0.84, 0.78),
        "skin_blush": (0.92, 0.50, 0.55),
        "skin_shadow": (0.81, 0.62, 0.56),
        "nail_color": (0.72, 0.11, 0.17),  # Kyoto crimson lacquer
        "accessory": "kumihimo_red",
        "accessory_side": "left",
    },
}


# ---------------------------------------------------------------------------
# 2. Vectorized 1024x1024 Anatomical PBR Skin Textures (BaseColor, Roughness, Normal)
# ---------------------------------------------------------------------------

def generate_pbr_skin_textures(client_id: str, spec: dict):
    """
    Generate crisp 1024x1024 BaseColor, Roughness, and Tangent-Space Normal maps
    mapped to split planar UVs:
      u in [0.0, 0.5] -> Sole / Plantar side (rosy heel/ball/toe pads, soft creases, warm arch)
      u in [0.5, 1.0] -> Top / Dorsal side   (knuckle/ankle blush, delicate tendons, silky skin)
      v in [0.0, 1.0] -> Lower calf/ankle (-Y) to Toe tips (+Y)
    """
    size = 1024
    base_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_base.png")
    rough_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_rough.png")
    norm_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_normal.png")

    u_1d = np.linspace(0.0, 1.0, size, dtype=np.float32)
    v_1d = np.linspace(0.0, 1.0, size, dtype=np.float32)
    u, v = np.meshgrid(u_1d, v_1d)  # shape (size, size)

    is_sole = u < 0.5
    # On sole (u in [0..0.5]), lu runs 0 (lateral) -> 1 (medial) because u was mirrored (0.48 - lx*0.46)
    # Wait: let's define lx_anatomical = 0 at medial (big toe), 1 at lateral (pinky)!
    # In assign_split_planar_uvs:
    #   Top  (u >= 0.5): u = 0.52 + lx * 0.46  => lx = (u - 0.52) / 0.46
    #   Sole (u <  0.5): u = 0.48 - lx * 0.46  => lx = (0.48 - u) / 0.46
    lx = np.where(is_sole, (0.48 - u) / 0.46, (u - 0.52) / 0.46)
    lx = np.clip(lx, 0.0, 1.0)

    def gauss2d(x, y, cx, cy, sx, sy):
        return np.exp(-0.5 * (((x - cx) / sx) ** 2 + ((y - cy) / sy) ** 2))

    def smooth_noise(x, y):
        ix = np.floor(x)
        iy = np.floor(y)
        fx = x - ix
        fy = y - iy
        ux = fx * fx * (3.0 - 2.0 * fx)
        uy = fy * fy * (3.0 - 2.0 * fy)

        def h(a, b):
            s = np.sin(a * 127.1 + b * 311.7) * 43758.5453
            return s - np.floor(s)

        a = h(ix, iy)
        b = h(ix + 1.0, iy)
        c = h(ix, iy + 1.0)
        d = h(ix + 1.0, iy + 1.0)
        return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy

    n1 = smooth_noise(lx * 22.0, v * 46.0)
    n2 = smooth_noise(lx * 64.0 + 7.3, v * 120.0 + 2.1)
    micro = (n1 * 0.6 + n2 * 0.4) - 0.5

    # ---- Sole (Plantar) Anatomy ----
    # Note: v spans y in [-1.42 .. +0.94] (~2.36 units):
    #   Ankle/calf: v ~ 0.00..0.28
    #   Heel pad:   v ~ 0.25..0.44
    #   Arch:       v ~ 0.44..0.64
    #   Ball pad:   v ~ 0.64..0.81
    #   Toe sulcus: v ~ 0.78..0.83 (diagonal!)
    #   Toes:       v ~ 0.80..0.99
    sole_blush = (
        0.50 * gauss2d(lx, v, 0.48, 0.34, 0.25, 0.085)   # Rosy heel pad
        + 0.54 * gauss2d(lx, v, 0.45, 0.72, 0.32, 0.075) # Rosy metatarsal ball
        + 0.24 * gauss2d(lx, v, 0.78, 0.53, 0.16, 0.18)  # Outer sole border warmth
        + 0.48 * gauss2d(lx, v, 0.44, 0.89, 0.34, 0.065) # Rosy plump toe pads
    )
    # Subtle medial arch hollow contour shadow & diagonal toe-sulcus crease
    sulcus_v = 0.815 - 0.075 * lx
    sole_shade = (
        0.22 * gauss2d(lx, v, 0.22, 0.54, 0.18, 0.11)
        + 0.28 * np.exp(-((v - sulcus_v) / 0.016) ** 2) * gauss2d(lx, v, 0.48, 0.78, 0.38, 0.09)
    )
    # Delicate natural plantar skin creases
    c_ball = np.exp(-((v - (0.68 + 0.018 * np.sin(lx * 4.5))) / 0.0055) ** 2) * gauss2d(lx, v, 0.46, 0.68, 0.30, 0.06)
    c_arch = np.exp(-((lx - (0.33 + 0.06 * np.sin(v * 6.0))) / 0.012) ** 2) * gauss2d(lx, v, 0.35, 0.54, 0.18, 0.10)
    c_heel = np.exp(-((v - (0.41 - 0.016 * np.cos(lx * 5.0))) / 0.0065) ** 2) * gauss2d(lx, v, 0.48, 0.41, 0.22, 0.04)
    c_sulc = np.exp(-((v - sulcus_v) / 0.008) ** 2) * gauss2d(lx, v, 0.48, 0.78, 0.38, 0.08)
    crease_sum = c_ball * 0.45 + c_arch * 0.35 + c_heel * 0.30 + c_sulc * 0.55

    sole_shade = sole_shade + crease_sum * 0.16
    sole_bump = micro * 0.12 - crease_sum * 0.42
    sole_rough = 0.68 + micro * 0.045 + crease_sum * 0.05

    # ---- Top (Dorsal) Anatomy ----
    dorsal_blush = (
        0.34 * gauss2d(lx, v, 0.45, 0.87, 0.35, 0.070)   # Toe knuckles & cuticle warmth
        + 0.18 * gauss2d(lx, v, 0.46, 0.70, 0.28, 0.08)  # Forefoot soft glow
        + 0.20 * gauss2d(lx, v, 0.22, 0.30, 0.14, 0.075) # Medial ankle malleolus blush
        + 0.18 * gauss2d(lx, v, 0.78, 0.28, 0.14, 0.075) # Lateral ankle malleolus blush
    )
    dorsal_shade = (
        0.14 * gauss2d(lx, v, 0.08, 0.52, 0.10, 0.24)
        + 0.14 * gauss2d(lx, v, 0.92, 0.52, 0.10, 0.24)
    )
    # Delicate dorsal extensor tendons fanning from ankle to toes
    tendon = np.zeros_like(lx)
    for tx in (0.26, 0.42, 0.57, 0.71):
        t_center = 0.46 + (tx - 0.46) * (0.45 + 0.85 * np.clip((v - 0.30) / 0.50, 0.0, 1.0))
        tendon += np.exp(-((lx - t_center) / 0.018) ** 2) * gauss2d(lx, v, 0.48, 0.58, 0.36, 0.16)
    knuckle_v = 0.84 - 0.065 * lx
    knuckle_crease = np.exp(-((v - knuckle_v) / 0.006) ** 2) * gauss2d(lx, v, 0.46, 0.81, 0.35, 0.07)

    dorsal_bump = micro * 0.10 + tendon * (0.22 + spec["tendon_relief"] * 10.0) - knuckle_crease * 0.20
    dorsal_rough = 0.62 + micro * 0.04

    # Combine split halves
    blush = np.clip(np.where(is_sole, sole_blush, dorsal_blush), 0.0, 0.64)
    shade = np.clip(np.where(is_sole, sole_shade, dorsal_shade), 0.0, 0.42)
    rough = np.clip(np.where(is_sole, sole_rough, dorsal_rough), 0.50, 0.86)
    height = np.where(is_sole, sole_bump, dorsal_bump)

    sr, sg, sb = spec["skin_base"]
    br, bg, bb = spec["skin_blush"]
    dr, dg, db = spec["skin_shadow"]

    r = (sr * (1.0 - blush) + br * blush) * (1.0 - shade) + dr * shade + micro * 0.014
    g = (sg * (1.0 - blush) + bg * blush) * (1.0 - shade) + dg * shade + micro * 0.012
    b = (sb * (1.0 - blush) + bb * blush) * (1.0 - shade) + db * shade + micro * 0.011

    base_rgb = np.stack([np.clip(r, 0.0, 1.0), np.clip(g, 0.0, 1.0), np.clip(b, 0.0, 1.0)], axis=-1)
    base_u8 = (base_rgb * 255.0 + 0.5).astype(np.uint8)
    write_png_rgb(base_path, base_u8)

    rough_u8 = (np.stack([rough, rough, rough], axis=-1) * 255.0 + 0.5).astype(np.uint8)
    write_png_rgb(rough_path, rough_u8)

    # Tangent-space normal map via Sobel/central finite differences
    strength = 0.85
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    # Zero borders cleanly
    dx[:, 0] = dx[:, -1] = 0.0
    dy[0, :] = dy[-1, :] = 0.0
    nx = -dx
    ny = -dy
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    norm_rgb = np.stack([nx * inv_len * 0.5 + 0.5, ny * inv_len * 0.5 + 0.5, nz * inv_len * 0.5 + 0.5], axis=-1)
    norm_u8 = (np.clip(norm_rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    write_png_rgb(norm_path, norm_u8)

    def load_packed(filepath: str, colorspace: str):
        img = bpy.data.images.load(filepath, check_existing=False)
        img.colorspace_settings.name = colorspace
        img.pack()
        return img

    img_base = load_packed(base_path, "sRGB")
    img_rough = load_packed(rough_path, "Non-Color")
    img_norm = load_packed(norm_path, "Non-Color")
    return img_base, img_rough, img_norm


# ---------------------------------------------------------------------------
# 3. Sculpted 3D Anatomical Foot Mesh Builder
# ---------------------------------------------------------------------------

def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0 + 1e-8)))
    return t * t * (3.0 - 2.0 * t)


def ankle_center_z(t_ankle: float) -> float:
    """Shared ankle centerline Z so ankle mesh and 3D anklets align perfectly with zero clipping."""
    return 0.095 + t_ankle * 0.21 - 0.035 * math.sin(t_ankle * math.pi)


def build_lofted_foot_body(spec: dict) -> bpy.types.Object:
    """
    Build the main anatomical right foot volume with a real diagonal metatarsal toe-line
    (curving smoothly from big-toe ball back to pinky-toe base — no boxy lateral shoulder!).
    """
    bm = bmesh.new()

    arch_h = spec["arch_height"]
    arch_pinch = spec["arch_pinch"]
    heel_w = spec["heel_width"]
    ball_w = spec["ball_width"]
    instep_h = spec["instep_height"]
    tendon_relief = spec["tendon_relief"]
    meta_y_med = spec["meta_y_med"]
    meta_y_lat = spec["meta_y_lat"]

    n_len = 40
    n_ring = 40
    y_min = -0.82

    rings = []
    for iy in range(n_len):
        t = iy / (n_len - 1)

        # Smooth rounded heel & metatarsal caps
        cap_heel = math.sqrt(max(0.04, 1.0 - max(0.0, (0.15 - t) / 0.15) ** 2))
        cap_front = math.sqrt(max(0.08, 1.0 - max(0.0, (t - 0.85) / 0.15) ** 2))

        arch_bell = math.exp(-((t - 0.44) / 0.18) ** 2)
        ball_bell = math.exp(-((t - 0.78) / 0.22) ** 2)

        # Natural medial & lateral silhouette curves
        x_med = -(heel_w + (ball_w - heel_w) * ball_bell * 0.84 - arch_pinch * arch_bell) * cap_heel * cap_front
        x_lat = (
            heel_w * 1.03
            + (ball_w - heel_w) * 0.96 * smoothstep(0.16, 0.74, t)
            - 0.015 * arch_bell
            - 0.055 * smoothstep(0.76, 1.0, t)  # Graceful taper into the pinky base!
        ) * cap_heel * cap_front

        x_shift = 0.012 * smoothstep(0.35, 0.85, t)
        x_med += x_shift
        x_lat += x_shift

        # Dorsal instep profile: high graceful arch over navicular/cuneiform, smooth slope to toes
        top_z = (
            instep_h * (0.76 + 0.42 * math.exp(-((t - 0.26) / 0.25) ** 2)) * (1.0 - 0.56 * smoothstep(0.28, 0.97, t))
            + 0.052
        ) * cap_heel * cap_front

        # Plantar fat pads
        heel_cushion = -0.122 * math.exp(-((t - 0.16) / 0.16) ** 2)
        ball_cushion = -0.106 * math.exp(-((t - 0.77) / 0.18) ** 2)
        mid_base = -0.076

        ring_verts = []
        for ir in range(n_ring):
            ang = (ir / n_ring) * math.tau
            ca = math.cos(ang)
            sa = math.sin(ang)

            # u_lat: 0 = medial (-X), 1 = lateral (+X)
            u_lat = 0.5 * (ca + 1.0)
            x = x_med * (1.0 - u_lat) + x_lat * u_lat

            # Real diagonal metatarsal front boundary: medial extends further forward than lateral!
            y_max_local = meta_y_med * (1.0 - u_lat ** 1.35) + meta_y_lat * (u_lat ** 1.35)
            # Blend from uniform heel (t=0) to diagonal forefoot (t=1)
            y = y_min + t * (y_max_local - y_min)

            if sa >= 0.0:
                medial_crest = 1.0 + 0.20 * (1.0 - u_lat) * smoothstep(0.10, 0.75, t)
                z = (sa ** 0.82) * top_z * medial_crest
                if tendon_relief > 0.001 and 0.25 < t < 0.86:
                    t_env = math.sin(((t - 0.25) / 0.61) * math.pi)
                    for tx in (0.26, 0.42, 0.57, 0.71):
                        z += tendon_relief * t_env * math.exp(-((u_lat - tx) / 0.042) ** 2) * (sa ** 1.4)
            else:
                s_down = (-sa) ** 0.72
                sole_z = (mid_base + heel_cushion + ball_cushion) * cap_heel * cap_front
                arch_medial_weight = (1.0 - u_lat) ** 1.45
                arch_lift = arch_h * arch_bell * arch_medial_weight
                z = sole_z * s_down + arch_lift * (0.35 + 0.65 * s_down)
                if u_lat > 0.55:
                    z -= 0.010 * (u_lat - 0.55) * s_down

            ring_verts.append(bm.verts.new((x, y, z)))
        rings.append(ring_verts)

    for iy in range(n_len - 1):
        r0 = rings[iy]
        r1 = rings[iy + 1]
        for ir in range(n_ring):
            irn = (ir + 1) % n_ring
            bm.faces.new((r0[ir], r1[ir], r1[irn], r0[irn]))

    # Smooth closed caps
    heel_center = bm.verts.new((0.0, y_min - 0.010, 0.015))
    front_center = bm.verts.new((-0.02, 0.5 * (meta_y_med + meta_y_lat), -0.01))
    for ir in range(n_ring):
        irn = (ir + 1) % n_ring
        bm.faces.new((heel_center, rings[0][ir], rings[0][irn]))
        bm.faces.new((front_center, rings[-1][irn], rings[-1][ir]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("FootBodyMesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("FootBody", mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def build_sculpted_ankle_and_calf(spec: dict) -> bpy.types.Object:
    """Build a silky-smooth ankle, subtle malleoli, Achilles tendon, and lower calf that blends seamlessly into the heel."""
    bm = bmesh.new()
    w_scale = spec["width_scale"]
    n_len = 26
    n_ring = 32

    rings = []
    for i in range(n_len):
        t = i / (n_len - 1)
        cy = -0.58 - t * 0.84  # Anchored cleanly inside heel/talus, never poking out medial arch!
        cz = ankle_center_z(t)

        # Taper gently inward at root (t=0) inside heel, slim ankle waist around t=0.28, soft calf swell toward t=1
        root_taper = 0.78 + 0.22 * smoothstep(0.0, 0.18, t)
        ankle_slim = -0.018 * math.exp(-((t - 0.30) / 0.18) ** 2)
        calf_swell = 0.050 * smoothstep(0.36, 1.0, t)

        rx = (0.200 + ankle_slim + calf_swell) * root_taper * (0.68 + 0.32 * w_scale)
        rz = (0.208 + ankle_slim * 0.7 + calf_swell * 0.85) * root_taper * (0.72 + 0.28 * w_scale)

        ring = []
        for ir in range(n_ring):
            ang = (ir / n_ring) * math.tau
            ca = math.cos(ang)
            sa = math.sin(ang)

            px = ca * rx
            pz = sa * rz

            # Subtle Achilles tendon ridge posteriorly (-Z)
            achilles = math.exp(-((t - 0.24) / 0.22) ** 2) * max(0.0, -sa) ** 3 * 0.022
            pz -= achilles

            # Soft medial malleolus (inner ankle bone, gently rounded)
            med_mal = math.exp(-((t - 0.24) / 0.13) ** 2) * max(0.0, -ca) ** 3 * 0.017
            px -= med_mal

            # Soft lateral malleolus (outer ankle bone, slightly lower)
            lat_mal = math.exp(-((t - 0.29) / 0.13) ** 2) * max(0.0, ca) ** 3 * 0.016
            px += lat_mal

            ring.append(bm.verts.new((px, cy, cz + pz)))
        rings.append(ring)

    for i in range(n_len - 1):
        for ir in range(n_ring):
            irn = (ir + 1) % n_ring
            bm.faces.new((rings[i][ir], rings[i][irn], rings[i + 1][irn], rings[i + 1][ir]))

    c0 = bm.verts.new((0.0, -0.57, ankle_center_z(0.0)))
    c1 = bm.verts.new((0.0, -1.425, ankle_center_z(1.0)))
    for ir in range(n_ring):
        irn = (ir + 1) % n_ring
        bm.faces.new((c0, rings[0][irn], rings[0][ir]))
        bm.faces.new((c1, rings[-1][ir], rings[-1][irn]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("AnkleMesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("Ankle", mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def build_sculpted_toe_and_nail(
    toe_idx: int,
    toe_tuple: tuple,
    plump: float,
) -> tuple[bpy.types.Object, bpy.types.Object]:
    """
    Build a softly rounded, anatomically proportioned 3D toe (true hemispherical dome tip —
    ZERO pointy spikes!) plus a sleek, delicate, gently curved 3D toenail plate seated flush
    on the distal dorsal bed.
    """
    bx, by, length, rx, rz, yaw_deg, curl_deg = toe_tuple
    rz *= plump

    bm = bmesh.new()
    n_body = 16
    n_cap = 7
    n_ring = 24
    rings = []

    yaw = math.radians(yaw_deg)
    curl = math.radians(curl_deg)
    dir_v = Vector((math.sin(yaw), math.cos(yaw), 0.0)).normalized()
    right_v = Vector((math.cos(yaw), -math.sin(yaw), 0.0)).normalized()

    # Anchor well inside the metatarsal edge for organic toe webs
    overlap = 0.11
    base_pos = Vector((bx, by - overlap, -0.016))
    cyl_len = length + overlap - rx * 0.72  # Reserve hemispherical dome radius at tip!
    dome_r_y = rx * 0.78

    # Collect (s, scale_r, t_norm) stations along toe shaft + smooth dome cap
    stations = []
    for i in range(n_body):
        u = i / (n_body - 1)
        s = u * cyl_len
        t_norm = s / (cyl_len + dome_r_y)
        stations.append((s, 1.0, t_norm))
    for k in range(1, n_cap):
        # phi from 0 to ~82 degrees so dome closes smoothly without sharp point
        phi = (k / n_cap) * (math.pi * 0.46)
        s = cyl_len + math.sin(phi) * dome_r_y
        cap_scale = math.cos(phi)
        t_norm = s / (cyl_len + dome_r_y)
        stations.append((s, cap_scale, t_norm))

    total_len = cyl_len + dome_r_y

    for s, cap_scale, t in stations:
        waist = 1.0 - 0.09 * math.exp(-((t - 0.44) / 0.18) ** 2)
        distal_pad = 1.0 + 0.12 * math.exp(-((t - 0.75) / 0.15) ** 2)

        cur_rx = rx * waist * (0.97 + 0.07 * math.exp(-((t - 0.75) / 0.15) ** 2)) * cap_scale
        cur_rz = rz * waist * distal_pad * cap_scale

        z_arc = -0.022 * (t ** 1.7) + math.sin(curl) * s * 0.30
        center = base_pos + dir_v * s + Vector((0.0, 0.0, z_arc))

        ring = []
        for ir in range(n_ring):
            ang = (ir / n_ring) * math.tau
            ca = math.cos(ang)
            sa = math.sin(ang)

            local_x = ca * cur_rx
            if sa >= 0.0:
                knuckle = 0.010 * math.exp(-((t - 0.42) / 0.12) ** 2) * (sa ** 2) * cap_scale
                nail_bed_flat = 1.0 - 0.14 * math.exp(-((t - 0.80) / 0.14) ** 2)
                local_z = (sa ** 0.86) * cur_rz * nail_bed_flat + knuckle
            else:
                pad_bulge = 1.0 + 0.20 * math.exp(-((t - 0.76) / 0.16) ** 2)
                local_z = -((-sa) ** 0.78) * cur_rz * pad_bulge

            world_p = center + right_v * local_x + Vector((0.0, 0.0, local_z))
            ring.append(bm.verts.new(world_p))
        rings.append(ring)

    for i in range(len(rings) - 1):
        for ir in range(n_ring):
            irn = (ir + 1) % n_ring
            bm.faces.new((rings[i][ir], rings[i + 1][ir], rings[i + 1][irn], rings[i][irn]))

    c_root = bm.verts.new(base_pos - dir_v * 0.008)
    tip_z = -0.022 + math.sin(curl) * total_len * 0.30
    c_tip = bm.verts.new(base_pos + dir_v * total_len + Vector((0.0, 0.0, tip_z)))
    for ir in range(n_ring):
        irn = (ir + 1) % n_ring
        bm.faces.new((c_root, rings[0][ir], rings[0][irn]))
        bm.faces.new((c_tip, rings[-1][irn], rings[-1][ir]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    toe_mesh = bpy.data.meshes.new(f"ToeMesh_{toe_idx}")
    bm.to_mesh(toe_mesh)
    bm.free()
    toe_obj = bpy.data.objects.new(f"Toe_{toe_idx}", toe_mesh)
    bpy.context.collection.objects.link(toe_obj)

    # ---- Delicate, Sleek, Flush Curved 3D Toenail Plate ----
    nbm = bmesh.new()
    nail_len = length * (0.31 if toe_idx == 0 else 0.27)
    nail_w = rx * (0.64 if toe_idx == 0 else 0.62)
    nail_thick = 0.0052
    nail_start_s = total_len - nail_len - (0.028 if toe_idx == 0 else 0.020)

    nu, nv = 10, 10
    top_grid = []
    bot_grid = []
    for iv in range(nv):
        tv = iv / (nv - 1)
        s = nail_start_s + tv * nail_len
        t_toe = s / total_len
        # Classic rounded-squoval anime nail silhouette (soft U cuticle, tidy rounded tip)
        cuticle_taper = math.sqrt(max(0.28, 1.0 - max(0.0, (0.30 - tv) / 0.30) ** 2 * 0.48))
        tip_taper = math.sqrt(max(0.32, 1.0 - max(0.0, (tv - 0.76) / 0.24) ** 2 * 0.50))
        width_env = cuticle_taper * tip_taper

        z_arc = -0.022 * (t_toe ** 1.7) + math.sin(curl) * s * 0.30
        # Match actual dorsal toe height along shaft & dome
        if s <= cyl_len:
            cap_s = 1.0
        else:
            frac = min(0.96, (s - cyl_len) / max(1e-4, dome_r_y))
            cap_s = math.sqrt(max(0.08, 1.0 - frac * frac))
        distal_pad = 1.0 + 0.12 * math.exp(-((t_toe - 0.75) / 0.15) ** 2)
        nail_bed_flat = 1.0 - 0.14 * math.exp(-((t_toe - 0.80) / 0.14) ** 2)
        dorsal_z = rz * distal_pad * nail_bed_flat * cap_s

        t_row = []
        b_row = []
        for iu in range(nu):
            tu = (iu / (nu - 1)) * 2.0 - 1.0
            lx = tu * nail_w * width_env
            # Hug the transverse toe curvature closely so edges tuck seamlessly into the nail folds!
            curve_drop = (tu * tu) * (0.017 if toe_idx == 0 else 0.012)
            # Subtle cuticle tuck at tv=0
            cuticle_dip = -0.004 * ((1.0 - tv) ** 3)
            long_arch = math.sin(tv * math.pi) * 0.0045
            center = base_pos + dir_v * s + Vector((0.0, 0.0, z_arc + dorsal_z + long_arch + cuticle_dip - curve_drop))
            p_top = center + right_v * lx + Vector((0.0, 0.0, nail_thick))
            p_bot = center + right_v * lx - Vector((0.0, 0.0, nail_thick * 0.9))
            t_row.append(nbm.verts.new(p_top))
            b_row.append(nbm.verts.new(p_bot))
        top_grid.append(t_row)
        bot_grid.append(b_row)

    for iv in range(nv - 1):
        for iu in range(nu - 1):
            nbm.faces.new((top_grid[iv][iu], top_grid[iv][iu + 1], top_grid[iv + 1][iu + 1], top_grid[iv + 1][iu]))
            nbm.faces.new((bot_grid[iv][iu], bot_grid[iv + 1][iu], bot_grid[iv + 1][iu + 1], bot_grid[iv][iu + 1]))

    for iv in range(nv - 1):
        nbm.faces.new((top_grid[iv][0], bot_grid[iv][0], bot_grid[iv + 1][0], top_grid[iv + 1][0]))
        nbm.faces.new((top_grid[iv][-1], top_grid[iv + 1][-1], bot_grid[iv + 1][-1], bot_grid[iv][-1]))
    for iu in range(nu - 1):
        nbm.faces.new((top_grid[0][iu], top_grid[0][iu + 1], bot_grid[0][iu + 1], bot_grid[0][iu]))
        nbm.faces.new((top_grid[-1][iu], bot_grid[-1][iu], bot_grid[-1][iu + 1], top_grid[-1][iu + 1]))

    bmesh.ops.recalc_face_normals(nbm, faces=nbm.faces)
    nail_mesh = bpy.data.meshes.new(f"NailMesh_{toe_idx}")
    nbm.to_mesh(nail_mesh)
    nbm.free()
    nail_obj = bpy.data.objects.new(f"Nail_{toe_idx}", nail_mesh)
    bpy.context.collection.objects.link(nail_obj)
    for poly in nail_obj.data.polygons:
        poly.use_smooth = True

    return toe_obj, nail_obj


def assign_split_planar_uvs(obj: bpy.types.Object):
    """
    Assign clean positive-winding planar split UVs matching generate_pbr_skin_textures():
      Sole faces (normal.z < 0)  -> u in [0.02, 0.48] (mirrored so UV triangle winding stays positive!)
      Top faces  (normal.z >= 0) -> u in [0.52, 0.98]
    """
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_layer = mesh.uv_layers.active.data

    xs = [v.co.x for v in mesh.vertices]
    ys = [v.co.y for v in mesh.vertices]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(1e-5, max_x - min_x)
    span_y = max(1e-5, max_y - min_y)

    for poly in mesh.polygons:
        is_sole = poly.normal.z < 0.0
        for loop_idx in poly.loop_indices:
            vco = mesh.vertices[mesh.loops[loop_idx].vertex_index].co
            lx = (vco.x - min_x) / span_x
            lv = (vco.y - min_y) / span_y
            u = (0.48 - lx * 0.46) if is_sole else (0.52 + lx * 0.46)
            uv_layer[loop_idx].uv = (u, lv)


# ---------------------------------------------------------------------------
# 4. Sculpted 3D Ankle Accessories (Aligned to Exact Ankle Centerline — Zero Clipping!)
# ---------------------------------------------------------------------------

def build_3d_anklet(kind: str, w_scale: float) -> bpy.types.Object:
    bm = bmesh.new()
    # Match build_sculpted_ankle_and_calf at t_ankle = 0.48 (above malleoli, slim elegant ankle)
    t_ank = 0.48
    cy = -0.58 - t_ank * 0.84
    cz = ankle_center_z(t_ank)
    # Add generous clearance (+0.022) around ankle cross-section + Achilles ridge so zero clipping!
    rx = (0.200 + 0.014 + 0.022) * (0.68 + 0.32 * w_scale)
    rz = (0.208 + 0.014 + 0.026) * (0.72 + 0.28 * w_scale)

    if kind == "ribbon_pink":
        for dy, tilt in [(0.025, 0.035), (-0.045, -0.040)]:
            n_seg = 44
            band_w = 0.034
            thick = 0.008
            ring_out = []
            ring_in = []
            for i in range(n_seg):
                a = (i / n_seg) * math.tau
                ca, sa = math.cos(a), math.sin(a)
                y_off = dy + math.sin(a) * tilt
                # Adjust cz slightly with y_off to track ankle slope
                cz_local = cz - y_off * 0.22
                for sgn, r_arr in [(-1, ring_in), (1, ring_out)]:
                    dr = thick if sgn > 0 else 0.0
                    p1 = Vector((ca * (rx + dr), cy + y_off - band_w * 0.5, cz_local + sa * (rz + dr)))
                    p2 = Vector((ca * (rx + dr), cy + y_off + band_w * 0.5, cz_local + sa * (rz + dr)))
                    r_arr.append((bm.verts.new(p1), bm.verts.new(p2)))
            for i in range(n_seg):
                inext = (i + 1) % n_seg
                bm.faces.new((ring_out[i][0], ring_out[inext][0], ring_out[inext][1], ring_out[i][1]))
                bm.faces.new((ring_in[i][0], ring_in[i][1], ring_in[inext][1], ring_in[inext][0]))
                bm.faces.new((ring_out[i][0], ring_in[i][0], ring_in[inext][0], ring_out[inext][0]))
                bm.faces.new((ring_out[i][1], ring_out[inext][1], ring_in[inext][1], ring_in[i][1]))

        bow_center = Vector((rx + 0.014, cy - 0.01, cz + 0.02))
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.026, matrix=Matrix.Translation(bow_center))
        for side_z in (-1, 1):
            loop_c = bow_center + Vector((0.052, -0.02 * side_z, 0.042 * side_z))
            mat = Matrix.Translation(loop_c) @ Euler((0.28 * side_z, 0.35, 0.32 * side_z)).to_matrix().to_4x4() @ Matrix.Diagonal((0.062, 0.020, 0.032, 1.0))
            bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0, matrix=mat)

    elif kind in ("cord_orange", "kumihimo_red"):
        n_seg = 64
        for strand in (0, 1):
            phase = strand * math.pi
            tube_rings = []
            r_tube = 0.013 if kind == "kumihimo_red" else 0.015
            for i in range(n_seg):
                a = (i / n_seg) * math.tau
                twist = a * 12.0 + phase
                r_off = 0.007 * math.cos(twist)
                y_off = 0.011 * math.sin(twist)
                c_pos = Vector((math.cos(a) * (rx + r_off), cy + y_off, cz + math.sin(a) * (rz + r_off)))
                tang = Vector((-math.sin(a) * rx, 0.0, math.cos(a) * rz)).normalized()
                up = Vector((0.0, 1.0, 0.0))
                rad_v = tang.cross(up).normalized()
                ring = []
                for k in range(8):
                    ka = (k / 8.0) * math.tau
                    pt = c_pos + (rad_v * math.cos(ka) + up * math.sin(ka)) * r_tube
                    ring.append(bm.verts.new(pt))
                tube_rings.append(ring)
            for i in range(n_seg):
                inext = (i + 1) % n_seg
                for k in range(8):
                    kn = (k + 1) % 8
                    bm.faces.new((tube_rings[i][k], tube_rings[inext][k], tube_rings[inext][kn], tube_rings[i][kn]))

        if kind == "kumihimo_red":
            knot_c = Vector((rx + 0.018, cy, cz + 0.015))
            bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.025, matrix=Matrix.Translation(knot_c))
            for sgn in (-1, 1):
                tassel = knot_c + Vector((0.052, -0.045 + 0.025 * sgn, 0.022 * sgn))
                mat = Matrix.Translation(tassel) @ Matrix.Diagonal((0.048, 0.017, 0.020, 1.0))
                bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0, matrix=mat)

    elif kind == "silver_moon":
        n_beads = 42
        rx_m = rx + 0.016
        rz_m = rz + 0.016
        for i in range(n_beads):
            a = (i / n_beads) * math.tau
            p = Vector((math.cos(a) * rx_m, cy + math.sin(a * 2.0) * 0.008, cz + math.sin(a) * rz_m))
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.014, matrix=Matrix.Translation(p))
        charm_c = Vector((rx_m + 0.036, cy - 0.038, cz + 0.018))
        for k in range(11):
            t = (k / 10.0) * math.pi * 1.3 - 0.32
            rad = 0.038
            mp = charm_c + Vector((math.cos(t) * rad * 0.58, math.sin(t) * rad, 0.012))
            thickness = 0.013 * math.sin((k + 0.5) / 11.0 * math.pi)
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=max(0.005, thickness), matrix=Matrix.Translation(mp))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"Anklet_{kind}")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(f"Anklet_{kind}", mesh)
    bpy.context.collection.objects.link(obj)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


# ---------------------------------------------------------------------------
# 5. PBR Materials
# ---------------------------------------------------------------------------

def create_skin_material(client_id: str, img_base, img_rough, img_norm):
    mat = bpy.data.materials.new(name=f"Skin_{client_id}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Specular IOR Level"].default_value = 0.38
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = 0.16
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.025
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.04
        bsdf.inputs["Coat Roughness"].default_value = 0.30

    tex_base = nt.nodes.new("ShaderNodeTexImage")
    tex_base.image = img_base
    nt.links.new(tex_base.outputs["Color"], bsdf.inputs["Base Color"])

    tex_rough = nt.nodes.new("ShaderNodeTexImage")
    tex_rough.image = img_rough
    nt.links.new(tex_rough.outputs["Color"], bsdf.inputs["Roughness"])

    tex_norm = nt.nodes.new("ShaderNodeTexImage")
    tex_norm.image = img_norm
    norm_node = nt.nodes.new("ShaderNodeNormalMap")
    norm_node.inputs["Strength"].default_value = 0.32
    nt.links.new(tex_norm.outputs["Color"], norm_node.inputs["Color"])
    nt.links.new(norm_node.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_nail_material(client_id: str, color):
    mat = bpy.data.materials.new(name=f"Nail_{client_id}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.12
    bsdf.inputs["Specular IOR Level"].default_value = 0.65
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.90
        bsdf.inputs["Coat Roughness"].default_value = 0.08
    return mat


def create_accessory_material(kind: str):
    mat = bpy.data.materials.new(name=f"Acc_{kind}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if kind == "ribbon_pink":
        bsdf.inputs["Base Color"].default_value = (0.94, 0.56, 0.70, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.30
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.5
    elif kind == "cord_orange":
        bsdf.inputs["Base Color"].default_value = (0.90, 0.44, 0.14, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.68
    elif kind == "silver_moon":
        bsdf.inputs["Base Color"].default_value = (0.86, 0.89, 0.94, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.92
        bsdf.inputs["Roughness"].default_value = 0.18
    elif kind == "kumihimo_red":
        bsdf.inputs["Base Color"].default_value = (0.76, 0.14, 0.18, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.45
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.4
    return mat


# ---------------------------------------------------------------------------
# 6. Build Single Seamless Foot + Export Complete Client Pair (.glb)
# ---------------------------------------------------------------------------

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def clean_and_fix_normals(obj: bpy.types.Object):
    """Guarantee valid manifold-friendly mesh, zero degenerate faces, outward normals & smooth shading."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.validate(verbose=False)
    for poly in obj.data.polygons:
        poly.use_smooth = True


def build_single_right_foot(client_id: str, spec: dict, skin_mat, nail_mat, acc_mat):
    body = build_lofted_foot_body(spec)
    ankle = build_sculpted_ankle_and_calf(spec)

    toe_objs = []
    nail_objs = []
    for idx, tdata in enumerate(spec["toes"]):
        tobj, nobj = build_sculpted_toe_and_nail(idx, tdata, spec["toe_pad_plump"])
        toe_objs.append(tobj)
        nail_objs.append(nobj)

    bpy.ops.object.select_all(action="DESELECT")
    for o in [body, ankle] + toe_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()

    body.scale = (spec["width_scale"], spec["length_scale"], 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    clean_and_fix_normals(body)

    # Fine Voxel Remesh (0.0095) fuses seamless heel/ankle/instep + organic toe webs while keeping all 5 toes crisp!
    remesh = body.modifiers.new(name="VoxelRemesh", type="REMESH")
    remesh.mode = "VOXEL"
    remesh.voxel_size = 0.0095
    remesh.use_smooth_shade = True

    smooth = body.modifiers.new(name="OrganicSmooth", type="SMOOTH")
    smooth.factor = 0.48
    smooth.iterations = 4

    bpy.ops.object.modifier_apply(modifier="VoxelRemesh")
    bpy.ops.object.modifier_apply(modifier="OrganicSmooth")

    # Targeted heavy organic smoothing ONLY across the ankle-to-foot junction & metatarsal toe-root line!
    # This eliminates any horizontal doll-joint seam while keeping the distal 5 toes crisp and separated.
    vg = body.vertex_groups.new(name="SeamBlend")
    l_scale = spec["length_scale"]
    y_ank_lo, y_ank_hi = -0.96 * l_scale, -0.46 * l_scale
    y_toe_lo, y_toe_hi = 0.32 * l_scale, 0.56 * l_scale
    for v in body.data.vertices:
        vy = v.co.y
        w = 0.0
        if y_ank_lo <= vy <= y_ank_hi:
            # Smooth bell centered around ankle-heel transition (-0.72)
            t_a = (vy - y_ank_lo) / (y_ank_hi - y_ank_lo)
            w = max(w, math.sin(t_a * math.pi))
        if y_toe_lo <= vy <= y_toe_hi:
            # Gentle blend across forefoot-to-toe-web base without touching toe tips
            t_b = (vy - y_toe_lo) / (y_toe_hi - y_toe_lo)
            w = max(w, 0.85 * math.sin(t_b * math.pi))
        if w > 0.01:
            vg.add([v.index], w, "REPLACE")

    seam_smooth = body.modifiers.new(name="SeamSmooth", type="SMOOTH")
    seam_smooth.vertex_group = "SeamBlend"
    seam_smooth.factor = 0.65
    seam_smooth.iterations = 20
    bpy.ops.object.modifier_apply(modifier="SeamSmooth")

    decimate = body.modifiers.new(name="WebGLDecimate", type="DECIMATE")
    decimate.ratio = 0.13
    bpy.ops.object.modifier_apply(modifier="WebGLDecimate")

    clean_and_fix_normals(body)
    assign_split_planar_uvs(body)
    body.data.materials.append(skin_mat)
    body.name = f"FootSkin_{client_id}_right"

    bpy.ops.object.select_all(action="DESELECT")
    for n in nail_objs:
        n.select_set(True)
    bpy.context.view_layer.objects.active = nail_objs[0]
    bpy.ops.object.join()
    nails = nail_objs[0]
    nails.scale = (spec["width_scale"], spec["length_scale"], 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    clean_and_fix_normals(nails)
    nails.data.materials.append(nail_mat)
    nails.name = f"FootNails_{client_id}_right"

    anklet = build_3d_anklet(spec["accessory"], spec["width_scale"])
    anklet.scale = (spec["width_scale"], spec["length_scale"], 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    clean_and_fix_normals(anklet)
    anklet.data.materials.append(acc_mat)
    anklet.name = f"FootAnklet_{client_id}"

    return body, nails, anklet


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
    clean_and_fix_normals(dup)
    return dup


def build_and_export_client(client_id: str, spec: dict, render_preview: bool = False):
    clear_scene()
    print(f"\n=== Sculpting & Texturing {spec['label']} ({client_id}) ===")

    img_base, img_rough, img_norm = generate_pbr_skin_textures(client_id, spec)
    skin_mat = create_skin_material(client_id, img_base, img_rough, img_norm)
    nail_mat = create_nail_material(client_id, spec["nail_color"])
    acc_mat = create_accessory_material(spec["accessory"])

    r_skin, r_nails, anklet = build_single_right_foot(client_id, spec, skin_mat, nail_mat, acc_mat)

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
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=88,
        export_apply=False,
    )
    kb = os.path.getsize(out_glb) / 1024.0
    print(f"Exported {out_glb} ({kb:.1f} KB, r_verts={len(r_skin.data.vertices)})")

    if render_preview:
        render_studio_preview(client_id, left_root, right_root)


def render_studio_preview(client_id: str, left_root, right_root):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = -0.38

    world = bpy.data.worlds.new("SpaWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.86, 0.78, 0.68, 1.0)
    bg.inputs["Strength"].default_value = 0.58

    def add_light(name, loc, energy, color, size=2.8):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        lobj.location = loc
        direction = Vector((0, 0, 0)) - Vector(loc)
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lobj)

    add_light("KeySun", (2.6, 1.6, 4.0), 195, (1.0, 0.94, 0.86), 3.4)
    add_light("FillWarm", (-2.6, -0.5, 3.0), 105, (1.0, 0.90, 0.92), 3.8)
    add_light("Rim", (0.0, 2.8, 1.8), 85, (1.0, 0.96, 0.88), 2.6)

    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 45
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    # 1. Top View
    left_root.location = (-0.54, 0.0, 0.0)
    left_root.rotation_euler = (0.0, 0.0, 0.0)
    right_root.location = (0.54, 0.0, 0.0)
    right_root.rotation_euler = (0.0, 0.0, 0.0)
    cam.location = (0.0, -0.08, 4.65)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"blender_{client_id}_top.png")
    bpy.ops.render.render(write_still=True)

    # 2. Sole View
    left_root.location = (0.54, 0.0, 0.0)
    left_root.rotation_euler = (0.0, math.pi, 0.0)
    right_root.location = (-0.54, 0.0, 0.0)
    right_root.rotation_euler = (0.0, math.pi, 0.0)
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"blender_{client_id}_sole.png")
    bpy.ops.render.render(write_still=True)

    # 3. 3/4 Spa-Angle Profile for hana & ren
    if client_id in ("hana", "ren"):
        left_root.location = (-0.54, 0.0, 0.0)
        left_root.rotation_euler = (0.0, 0.0, 0.0)
        right_root.location = (0.54, 0.0, 0.0)
        right_root.rotation_euler = (0.0, 0.0, 0.0)
        cam.location = (1.65, -2.55, 2.55)
        cam.rotation_euler = (Vector((0.0, -0.05, 0.0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = os.path.join(PREVIEW_DIR, f"blender_{client_id}_angle.png")
        bpy.ops.render.render(write_still=True)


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
