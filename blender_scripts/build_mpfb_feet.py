"""
Sakura Sole Spa v1.0.0 — Genuine Artist-Sculpted CC0 MakeHuman/MPFB2 3D Foot Pipeline (Blender 4.0)
====================================================================================================
Builds all 4 salon guests' uniquely structured 3D feet directly from the artist-sculpted CC0 1.0
MakeHuman / MPFB2 human base mesh (`base.obj`), official CC0 anatomical morph targets, artist-painted
per-toe bone weights (`weights.default.json`), and artist-mapped toenail polygons (`mpfb_toenails.jpg`).

Outputs per guest into `assets/models/feet-<client>.glb` (plus `assets/models/feet_metadata.json`):
  - LeftFoot & RightFoot roots with:
      * FootSkin_<client>_{left,right}  (~20k pure-quad Catmull-Clark Subsurf verts derived from MakeHuman)
      * FootNails_<client>_{left,right} (solid 3D contoured gel/lacquer nails seated natively in real nail beds)
      * FootAnklet_<kind>               (custom 3D satin ribbon / braided cord / silver moon chain / kumihimo)
  - 1024x1024 Zero-Seam 3D-Coordinate PBR Skin Maps (BaseColor, Roughness, OpenGL Normal, SSS Thickness)
  - 512x512 Gel/Lacquer Nail Texture (with realistic lunula crescent, cuticle depth & optional French tip)
  - UV0: Split Dorsal/Plantar continuous UV (aligned with Godot 4 dynamic Oil & Warmth canvas painter!)
  - COLOR_0 (`ToeRigCol`): R=(toeIdx+1)/5, G=real MakeHuman toe weight, B=anatomical fat-pad softness

Run:
  blender --background --python blender_scripts/build_mpfb_feet.py
  blender --background --python blender_scripts/build_mpfb_feet.py -- hana
  blender --background --python blender_scripts/build_mpfb_feet.py -- --no-render
"""

import bpy
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
import gzip
import json
import math
import os
import struct
import sys
import zlib
import numpy as np

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT_MODELS_DIR = os.path.join(REPO_ROOT, "assets", "models")
TEX_CACHE_DIR = os.path.join(REPO_ROOT, "blender_scripts", "_tex_cache_mpfb")
MPFB_DATA = (
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "c07890a4-5185-4bf3-b4e9-fa554d45f9d0/scratch/mpfb2/src/mpfb/data"
)
PREVIEW_DIR = (
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "c07890a4-5185-4bf3-b4e9-fa554d45f9d0/scratch"
)

os.makedirs(OUT_MODELS_DIR, exist_ok=True)
os.makedirs(TEX_CACHE_DIR, exist_ok=True)
os.makedirs(PREVIEW_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def smoothstep_np(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smoothstep_s(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0 + 1e-8)))
    return t * t * (3.0 - 2.0 * t)


def write_png_rgb(path: str, rgb_u8: np.ndarray):
    """Write an (H, W, 3) uint8 array (row 0 = bottom, OpenGL/Blender convention) as an RGB PNG."""
    img = np.ascontiguousarray(rgb_u8[::-1, :, :], dtype=np.uint8)
    h, w, _ = img.shape

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=6))
        + chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png)


def write_png_gray(path: str, gray_u8: np.ndarray):
    rgb = np.repeat(gray_u8[:, :, None], 3, axis=2)
    write_png_rgb(path, rgb)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.objects):
        for item in list(col):
            col.remove(item)


# ---------------------------------------------------------------------------
# 1. Per-Character CC0 MakeHuman Morph & Anatomical Sculpt Profiles
# ---------------------------------------------------------------------------

FOOT_SPECS = {
    "hana": {
        "label": "Hana · High-Arch Pointe Ballet Dancer",
        "targets": [
            ("macrodetails/universal-female-young-averagemuscle-minweight.target.gz", 0.72),
            ("macrodetails/universal-female-young-maxmuscle-minweight.target.gz", 0.28),
            ("macrodetails/asian-female-young.target.gz", 0.85),
            ("feet/measure-ankle-circ-decr.target.gz", 0.60),
            ("feet/r-foot-scale-horiz-decr.target.gz", 0.35),
            ("feet/r-foot-scale-vert-incr.target.gz", 0.35),
            ("legs/r-lowerleg-muscle-incr.target.gz", 0.25),
        ],
        "length_scale": 1.00,
        "width_scale": 0.94,
        "ankle_plantarflex_deg": 42.0,
        # High ballet cou-de-pied arch dome & deep medial cavus scoop
        "arch_lift": 0.052,
        "instep_dome": 0.032,
        "pad_plump": 1.00,
        "tendon_strength": 0.0045,
        "vein_alpha": 0.08,
        # Egyptian cascade: graceful slightly prominent hallux, tapering toes 2..5
        "toe_len_delta": [0.020, 0.000, -0.008, -0.014, -0.018],
        "toe_width_scale": [1.00, 0.98, 0.96, 0.95, 0.95],
        # Almond-oval sheer sakura French nails
        "nail_shape": "almond_oval",
        "nail_len_mult": 1.12,
        "nail_lift": 0.0034,
        "nail_color": (0.965, 0.700, 0.785),
        "nail_deep":  (0.880, 0.520, 0.640),
        "lunula_strength": 0.52,
        "french_tip": 0.68,
        # Fair warm porcelain-peach skin w/ soft sakura-rose sole pads
        "skin_base":   (0.958, 0.828, 0.758),
        "skin_pallor": (0.988, 0.905, 0.855),
        "skin_blush":  (0.915, 0.510, 0.575),
        "skin_crease": (0.725, 0.485, 0.435),
        "accessory": "ribbon_pink",
        "accessory_side": "right",
    },
    "ren": {
        "label": "Ren · Broad Flat-Arch Track Sprinter",
        "targets": [
            ("macrodetails/universal-female-young-maxmuscle-averageweight.target.gz", 0.88),
            ("macrodetails/universal-female-young-averagemuscle-averageweight.target.gz", 0.12),
            ("macrodetails/asian-female-young.target.gz", 0.72),
            ("feet/r-foot-scale-horiz-incr.target.gz", 0.78),
            ("feet/r-foot-scale-depth-incr.target.gz", 0.25),
            ("feet/measure-ankle-circ-incr.target.gz", 0.35),
            ("legs/r-lowerleg-muscle-incr.target.gz", 0.75),
        ],
        "length_scale": 1.03,
        "width_scale": 1.08,
        "ankle_plantarflex_deg": 37.0,
        # Broad grounded low athletic arch
        "arch_lift": -0.022,
        "instep_dome": 0.010,
        "pad_plump": 1.08,
        "tendon_strength": 0.0060,
        "vein_alpha": 0.05,
        # Greek / Morton's athletic foot: 2nd toe noticeably longer than big toe!
        "toe_len_delta": [-0.024, 0.068, 0.014, 0.000, -0.008],
        "toe_width_scale": [1.04, 1.05, 1.03, 1.02, 1.02],
        # Short sporty trimmed squoval sunset-amber nails
        "nail_shape": "sporty_squoval",
        "nail_len_mult": 0.90,
        "nail_lift": 0.0032,
        "nail_color": (0.935, 0.565, 0.195),
        "nail_deep":  (0.790, 0.395, 0.105),
        "lunula_strength": 0.42,
        "french_tip": 0.0,
        # Sunlit golden-tan athletic skin w/ warm coral-terracotta pads
        "skin_base":   (0.835, 0.620, 0.482),
        "skin_pallor": (0.900, 0.710, 0.578),
        "skin_blush":  (0.815, 0.425, 0.340),
        "skin_crease": (0.580, 0.365, 0.265),
        "accessory": "cord_orange",
        "accessory_side": "right",
    },
    "aoi": {
        "label": "Aoi · Petite Soft-Cushioned",
        "targets": [
            ("macrodetails/universal-female-young-minmuscle-averageweight.target.gz", 0.65),
            ("macrodetails/universal-female-young-minmuscle-maxweight.target.gz", 0.35),
            ("macrodetails/asian-female-young.target.gz", 0.90),
            ("feet/r-foot-scale-decr.target.gz", 0.55),
            ("legs/r-lowerleg-fat-incr.target.gz", 0.30),
        ],
        "length_scale": 0.87,
        "width_scale": 1.03,
        "ankle_plantarflex_deg": 39.0,
        # Soft pillowy mochi cushion & smooth tendon-free instep
        "arch_lift": 0.014,
        "instep_dome": 0.022,
        "pad_plump": 1.18,
        "tendon_strength": 0.0005,
        "vein_alpha": 0.02,
        # Compact rounded Giselle toes: 1-3 soft & nearly even arc
        "toe_len_delta": [-0.026, -0.004, 0.010, 0.008, 0.004],
        "toe_width_scale": [1.05, 1.05, 1.05, 1.04, 1.04],
        # Cute petite rounded pastel-lavender nails
        "nail_shape": "petite_round",
        "nail_len_mult": 0.92,
        "nail_lift": 0.0032,
        "nail_color": (0.805, 0.695, 0.935),
        "nail_deep":  (0.665, 0.535, 0.845),
        "lunula_strength": 0.45,
        "french_tip": 0.0,
        # Fair creamy-porcelain skin w/ rose-lilac soft cushions
        "skin_base":   (0.972, 0.875, 0.832),
        "skin_pallor": (0.994, 0.932, 0.902),
        "skin_blush":  (0.925, 0.575, 0.675),
        "skin_crease": (0.755, 0.545, 0.525),
        "accessory": "silver_moon",
        "accessory_side": "left",
    },
    "yuki": {
        "label": "Yuki · Long Narrow Seiza Instep",
        "targets": [
            ("macrodetails/universal-female-young-minmuscle-minweight.target.gz", 0.72),
            ("macrodetails/universal-female-young-averagemuscle-minweight.target.gz", 0.28),
            ("macrodetails/asian-female-young.target.gz", 0.95),
            ("feet/r-foot-scale-horiz-decr.target.gz", 0.68),
            ("feet/r-foot-scale-depth-incr.target.gz", 0.55),
            ("feet/measure-ankle-circ-decr.target.gz", 0.55),
        ],
        "length_scale": 1.06,
        "width_scale": 0.88,
        "ankle_plantarflex_deg": 41.0,
        # Graceful elongated narrow seiza instep w/ refined dorsal tendons & translucent veins
        "arch_lift": 0.036,
        "instep_dome": 0.026,
        "pad_plump": 0.94,
        "tendon_strength": 0.0072,
        "vein_alpha": 0.14,
        # Sleek poised straight classical toes
        "toe_len_delta": [0.028, 0.014, 0.002, -0.006, -0.012],
        "toe_width_scale": [0.96, 0.95, 0.95, 0.94, 0.94],
        # Sleek narrow camellia-crimson lacquer nails
        "nail_shape": "narrow_camellia",
        "nail_len_mult": 1.16,
        "nail_lift": 0.0036,
        "nail_color": (0.690, 0.105, 0.155),
        "nail_deep":  (0.465, 0.052, 0.092),
        "lunula_strength": 0.24,
        "french_tip": 0.0,
        # Fair Kyoto ivory skin w/ delicate camellia-rose pads
        "skin_base":   (0.968, 0.858, 0.805),
        "skin_pallor": (0.994, 0.920, 0.882),
        "skin_blush":  (0.900, 0.485, 0.530),
        "skin_crease": (0.725, 0.505, 0.465),
        "accessory": "kumihimo_red",
        "accessory_side": "left",
    },
}


# ---------------------------------------------------------------------------
# 2. Load CC0 MakeHuman Base Mesh, Targets, Bone Weights & Nail Mask
# ---------------------------------------------------------------------------

_MPFB_CACHE = {}


def load_mpfb_base():
    if _MPFB_CACHE:
        return _MPFB_CACHE

    verts = []
    uvs = []
    faces = []
    with open(os.path.join(MPFB_DATA, "3dobjs", "base.obj"), "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("v "):
                verts.append(list(map(float, line.split()[1:4])))
            elif line.startswith("vt "):
                uvs.append(tuple(map(float, line.split()[1:3])))
            elif line.startswith("f "):
                toks = line.split()[1:]
                v_i = [int(t.split("/")[0]) - 1 for t in toks]
                vt_i = [int(t.split("/")[1]) - 1 for t in toks]
                faces.append((v_i, vt_i))

    vg = json.load(open(os.path.join(MPFB_DATA, "mesh_metadata", "basemesh_vertex_groups.json")))
    body_idxs = {i for a, b in vg["body"] for i in range(a, b + 1)}
    weights_raw = json.load(open(os.path.join(MPFB_DATA, "rigs", "standard", "weights.default.json")))["weights"]

    # Load mpfb_toenails.jpg via Blender Image
    tmp_img = bpy.data.images.load(os.path.join(MPFB_DATA, "textures", "mpfb_toenails.jpg"))
    iw, ih = tmp_img.size
    nail_mask_px = np.array(tmp_img.pixels[:], dtype=np.float32).reshape((ih, iw, 4))[:, :, 0].copy()
    bpy.data.images.remove(tmp_img)

    # Precompute per-vertex right-foot bone weight maps (original MakeHuman vertex indices)
    toe_w = {k: {} for k in range(5)}
    for k in range(5):
        for sub in (1, 2, 3):
            bn = f"toe{k + 1}-{sub}.R"
            if bn in weights_raw:
                for vi, wt in weights_raw[bn]:
                    toe_w[k][vi] = toe_w[k].get(vi, 0.0) + float(wt)

    lowerleg_w = {}
    for bn in ("lowerleg01.R", "lowerleg02.R"):
        if bn in weights_raw:
            for vi, wt in weights_raw[bn]:
                lowerleg_w[vi] = lowerleg_w.get(vi, 0.0) + float(wt)

    foot_w = {}
    if "foot.R" in weights_raw:
        for vi, wt in weights_raw["foot.R"]:
            foot_w[vi] = foot_w.get(vi, 0.0) + float(wt)

    _MPFB_CACHE.update({
        "verts": np.array(verts, dtype=np.float64),
        "uvs": uvs,
        "faces": faces,
        "vg": vg,
        "body_idxs": body_idxs,
        "toe_w": toe_w,
        "lowerleg_w": lowerleg_w,
        "foot_w": foot_w,
        "nail_mask_px": nail_mask_px,
    })
    return _MPFB_CACHE


def build_mpfb_character_foot(client_id: str, spec: dict):
    """
    Extract Right lower-leg + foot from CC0 MakeHuman `base.obj`, apply official CC0 female/character
    morph targets, pose ankle in relaxed spa-chair plantarflexion using artist bone weights, apply
    character-specific anatomical refinements (arch vault, toe formula, tendon relief), subdivide
    Catmull-Clark level 2 (~20k smooth pure quads), and extract solid contoured 3D toenails natively
    fitted to MakeHuman's 58 artist-mapped nail quads!
    """
    cache = load_mpfb_base()
    verts = cache["verts"].copy()
    uvs = cache["uvs"]
    faces = cache["faces"]
    vg = cache["vg"]
    body_idxs = cache["body_idxs"]
    toe_w = cache["toe_w"]
    lowerleg_w = cache["lowerleg_w"]
    nail_mask_px = cache["nail_mask_px"]
    ih, iw = nail_mask_px.shape

    # 1. Apply official CC0 MakeHuman morph targets
    for rel_path, weight in spec["targets"]:
        tpath = os.path.join(MPFB_DATA, "targets", rel_path)
        if not os.path.exists(tpath):
            print(f"  [warn] target missing: {rel_path}")
            continue
        with gzip.open(tpath, "rt", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                parts = s.split()
                if len(parts) < 4:
                    continue
                vi = int(parts[0])
                verts[vi, 0] += float(parts[1]) * weight
                verts[vi, 1] += float(parts[2]) * weight
                verts[vi, 2] += float(parts[3]) * weight

    def joint_avg(name: str) -> np.ndarray:
        pts = [verts[idx] for a, b in vg[name] for idx in range(a, b + 1)]
        return np.mean(pts, axis=0)

    p_ankle = joint_avg("joint-r-ankle")
    p_knee = joint_avg("joint-r-knee")
    p_foot1 = joint_avg("joint-r-foot-1")
    p_foot2 = joint_avg("joint-r-foot-2")
    p_toes_base = [joint_avg(f"joint-r-toe-{k + 1}-1") for k in range(5)]
    p_toes_tip = [
        joint_avg("joint-r-toe-1-3"),
        joint_avg("joint-r-toe-2-4"),
        joint_avg("joint-r-toe-3-4"),
        joint_avg("joint-r-toe-4-4"),
        joint_avg("joint-r-toe-5-4"),
    ]

    # 2. Extract Right lower leg + foot (from just below knee down through all 5 toes!)
    y_cut = p_knee[1] - 0.15
    keep_faces = []
    for v_i, vt_i in faces:
        if all(vi in body_idxs for vi in v_i):
            if all(verts[vi, 0] < -0.10 and verts[vi, 1] < y_cut for vi in v_i):
                keep_faces.append((v_i, vt_i))

    orig_verts = sorted({vi for v_i, _ in keep_faces for vi in v_i})
    orig_to_local = {vi: i for i, vi in enumerate(orig_verts)}

    # 3. Pose lower leg in natural relaxed Kyoto spa-chair plantarflexion around `p_ankle`
    #    and gently align the upper shin vertically (removing MakeHuman's slight standing knee-inward lean)
    flex_rad = math.radians(spec["ankle_plantarflex_deg"])
    shin_lean_x = (p_knee[0] - p_ankle[0]) / max(1e-4, p_knee[1] - p_ankle[1])
    local_pts = np.zeros((len(orig_verts), 3), dtype=np.float64)
    local_toe_id = np.full(len(orig_verts), -1, dtype=np.int32)
    local_toe_w = np.zeros(len(orig_verts), dtype=np.float32)

    for li, vi in enumerate(orig_verts):
        p = verts[vi].copy()

        # Per-toe character formula sculpting (Ren's Greek longer 2nd toe, Hana's Egyptian cascade, Aoi's Giselle!)
        best_t = -1
        best_w = 0.04
        for k in range(5):
            wk = toe_w[k].get(vi, 0.0)
            if wk > best_w:
                best_w = wk
                best_t = k
        if best_t >= 0:
            local_toe_id[li] = best_t
            local_toe_w[li] = min(1.0, best_w)
            t_dir = p_toes_tip[best_t] - p_toes_base[best_t]
            t_len = float(np.linalg.norm(t_dir))
            if t_len > 1e-5:
                t_axis = t_dir / t_len
                rel_t = p - p_toes_base[best_t]
                along = float(np.dot(rel_t, t_axis))
                if along > 0.0:
                    p += t_axis * (spec["toe_len_delta"][best_t] * along * 2.2 * min(1.0, best_w))
                    w_sc = spec["toe_width_scale"][best_t]
                    if abs(w_sc - 1.0) > 1e-4:
                        lat_comp = rel_t - t_axis * along
                        p += lat_comp * ((w_sc - 1.0) * smoothstep_s(0.15, 0.85, best_w))

        # Remove MakeHuman's slight inward standing leg angle so lower legs run parallel & graceful down screen
        h_shin = max(0.0, p[1] - p_ankle[1])
        if h_shin > 0.0:
            p[0] -= shin_lean_x * h_shin * 0.85

        # Smooth spa-chair ankle plantarflexion weighted by MakeHuman's lowerleg01/02.R weights
        wl = lowerleg_w.get(vi, 0.0)
        h_above_ankle = p[1] - (p_ankle[1] - 0.12)
        w_bend = max(wl, smoothstep_s(-0.18, 0.55, h_above_ankle))
        if w_bend > 1e-4:
            ang = flex_rad * w_bend
            rel = p - p_ankle
            ca, sa = math.cos(ang), math.sin(ang)
            ny = rel[1] * ca + rel[2] * sa
            nz = -rel[1] * sa + rel[2] * ca
            p = np.array([p[0], p_ankle[1] + ny, p_ankle[2] + nz], dtype=np.float64)

        local_pts[li] = p

    # 4. Transform from MakeHuman space into Sakura Sole Spa foot frame
    sole_pts = local_pts[local_pts[:, 1] < p_ankle[1] + 0.18]
    mh_min_z = float(np.min(sole_pts[:, 2]))
    mh_max_z = float(np.max(sole_pts[:, 2]))
    mh_foot_len = max(1e-4, mh_max_z - mh_min_z)
    mh_mid_x = 0.5 * (float(np.min(sole_pts[:, 0])) + float(np.max(sole_pts[:, 0])))
    mh_mid_y = 0.5 * (float(np.min(sole_pts[:, 1])) + float(np.max(sole_pts[:, 1])))
    mh_mid_z = 0.5 * (mh_min_z + mh_max_z)

    base_norm_scale = 1.62 / mh_foot_len
    ls = spec["length_scale"]
    ws = spec["width_scale"]

    spa_pts = np.zeros_like(local_pts)
    spa_pts[:, 0] = -(local_pts[:, 0] - mh_mid_x) * base_norm_scale * ws
    spa_pts[:, 1] = (local_pts[:, 2] - mh_mid_z) * base_norm_scale * ls + 0.07 * ls
    spa_pts[:, 2] = (local_pts[:, 1] - mh_mid_y) * base_norm_scale

    def to_spa(p_mh: np.ndarray) -> np.ndarray:
        return np.array([
            -(p_mh[0] - mh_mid_x) * base_norm_scale * ws,
            (p_mh[2] - mh_mid_z) * base_norm_scale * ls + 0.07 * ls,
            (p_mh[1] - mh_mid_y) * base_norm_scale,
        ], dtype=np.float64)

    ankle_spa = to_spa(p_ankle)

    # 5. Character-specific anatomical sculpting on real MakeHuman mesh
    xn = spa_pts[:, 0] / max(0.1, ws)
    yn = spa_pts[:, 1] / max(0.1, ls)
    zn = spa_pts[:, 2]

    arch_env = np.exp(-((yn - (-0.06)) / 0.24) ** 2) * smoothstep_np(0.12, -0.22, xn)
    plantar_w = smoothstep_np(0.08, -0.14, zn)
    dorsal_w = smoothstep_np(-0.04, 0.16, zn)
    spa_pts[:, 2] += spec["arch_lift"] * arch_env * (0.45 + 0.55 * plantar_w)
    instep_env = np.exp(-((yn - (-0.12)) / 0.26) ** 2) * np.exp(-((xn - (-0.02)) / 0.20) ** 2)
    spa_pts[:, 2] += spec["instep_dome"] * instep_env * dorsal_w
    plump_delta = (spec["pad_plump"] - 1.0) * 0.065
    if abs(plump_delta) > 1e-4:
        heel_pad = np.exp(-((yn - (-0.52)) / 0.20) ** 2) * np.exp(-(xn / 0.22) ** 2)
        ball_pad = np.exp(-((yn - 0.34) / 0.18) ** 2) * np.exp(-(xn / 0.30) ** 2)
        spa_pts[:, 2] -= plump_delta * (heel_pad + ball_pad) * plantar_w

    # 6. Build BMesh for Skin (tagging artist-mapped nail faces for exact nail-bed measurement)
    bm = bmesh.new()
    bm_verts = [bm.verts.new(Vector(p)) for p in spa_pts]
    bm.verts.ensure_lookup_table()

    nail_face_toe_map = {}
    for v_i, vt_i in keep_faces:
        face_vs = [bm_verts[orig_to_local[vi]] for vi in v_i]
        try:
            f = bm.faces.new(face_vs)
        except ValueError:
            continue
        u_avg = sum(uvs[t][0] for t in vt_i) / len(vt_i)
        v_avg = sum(uvs[t][1] for t in vt_i) / len(vt_i)
        ix = min(iw - 1, max(0, int(u_avg * iw)))
        iy = min(ih - 1, max(0, int(v_avg * ih)))
        if nail_mask_px[iy, ix] > 0.35:
            best_k = max(range(5), key=lambda k: sum(toe_w[k].get(vi, 0.0) for vi in v_i))
            nail_face_toe_map[f] = best_k

    ankle_smooth_verts = [bm_verts[li] for li, vi in enumerate(orig_verts) if 0.05 < lowerleg_w.get(vi, 0.0) < 0.95]
    if ankle_smooth_verts:
        bmesh.ops.smooth_vert(bm, verts=ankle_smooth_verts, factor=0.35, use_axis_x=True, use_axis_y=True, use_axis_z=True)

    open_edges = [e for e in bm.edges if e.is_boundary]
    if open_edges:
        bmesh.ops.contextual_create(bm, geom=open_edges)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()

    # Assign continuous split Dorsal/Plantar UVs aligned with Godot's dynamic Oil/Warmth painter!
    uv_layer = bm.loops.layers.uv.new("UVMap")
    all_xs = [v.co.x for v in bm.verts]
    all_ys = [v.co.y for v in bm.verts]
    min_x, max_x = min(all_xs), max(all_xs)
    min_y_all, max_y = min(all_ys), max(all_ys)
    foot_min_y = -1.06 * ls
    span_x = max(1e-5, max_x - min_x)
    span_y_foot = max(1e-5, max_y - foot_min_y)
    span_y_skirt = max(1e-5, foot_min_y - min_y_all)

    for face in bm.faces:
        # Use clear plantar criterion (normal.z < -0.12 & below ankle Z) so heel rim stays 100% smooth!
        fc_z = sum(v.co.z for v in face.verts) / len(face.verts)
        is_sole = (face.normal.z < -0.12) and (fc_z < 0.06)
        for loop in face.loops:
            vco = loop.vert.co
            lx = (vco.x - min_x) / span_x
            if vco.y >= foot_min_y:
                lv = 0.14 + ((vco.y - foot_min_y) / span_y_foot) * 0.852
            else:
                lv = 0.008 + ((vco.y - min_y_all) / span_y_skirt) * 0.132
            u = (0.475 - lx * 0.455) if is_sole else (0.525 + lx * 0.455)
            loop[uv_layer].uv = (u, min(0.992, max(0.008, lv)))

    for f in bm.faces:
        f.material_index = (nail_face_toe_map[f] + 1) if f in nail_face_toe_map else 0

    skin_mesh = bpy.data.meshes.new(f"FootSkinMesh_{client_id}")
    bm.verts.index_update()
    bm.to_mesh(skin_mesh)
    bm.free()

    skin_obj = bpy.data.objects.new(f"FootSkin_{client_id}_right", skin_mesh)
    bpy.context.collection.objects.link(skin_obj)
    for _ in range(6):
        skin_obj.data.materials.append(None)

    vg_toes = [skin_obj.vertex_groups.new(name=f"Toe_{k}") for k in range(5)]
    vg_squish = skin_obj.vertex_groups.new(name="Squish")
    for li in range(len(orig_verts)):
        p = spa_pts[li]
        tk = int(local_toe_id[li])
        tw = float(local_toe_w[li])
        if tk >= 0 and tw > 0.01:
            vg_toes[tk].add([li], tw, "REPLACE")
        sq = 0.28 if p[1] < -0.78 * ls else (0.96 if p[2] < 0.0 else (0.72 if tk >= 0 else 0.56))
        vg_squish.add([li], sq, "REPLACE")

    for poly in skin_obj.data.polygons:
        poly.use_smooth = True

    # 7. Catmull-Clark SUBSURF levels=2 (~20,700 silky pure quads from MakeHuman!)
    bpy.ops.object.select_all(action="DESELECT")
    skin_obj.select_set(True)
    bpy.context.view_layer.objects.active = skin_obj
    subsurf = skin_obj.modifiers.new(name="AnatomicalSubsurf", type="SUBSURF")
    subsurf.subdivision_type = "CATMULL_CLARK"
    subsurf.levels = 2
    subsurf.render_levels = 2
    subsurf.uv_smooth = "PRESERVE_BOUNDARIES"
    bpy.ops.object.modifier_apply(modifier="AnatomicalSubsurf")

    # 8. Fit Glass-Smooth Analytically Contoured 3D Toenails Directly Inside MakeHuman's Real Nail Beds!
    mesh = skin_obj.data
    bm_sub = bmesh.new()
    bm_sub.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm_sub, faces=bm_sub.faces)
    bm_sub.normal_update()
    bm_sub.verts.ensure_lookup_table()
    bm_sub.faces.ensure_lookup_table()

    n_verts = len(bm_sub.verts)
    coords = np.array([v.co[:] for v in bm_sub.verts], dtype=np.float64)
    norms = np.array([v.normal[:] for v in bm_sub.verts], dtype=np.float64)

    vg_idx_map = {vg_i.name: vg_i.index for vg_i in skin_obj.vertex_groups}
    toe_id_arr = np.full(n_verts, -1, dtype=np.int32)
    toe_w_arr = np.zeros(n_verts, dtype=np.float32)
    squish_arr = np.full(n_verts, 0.55, dtype=np.float32)
    for vi, mv in enumerate(mesh.vertices):
        best_t = -1
        best_w = 0.02
        for g in mv.groups:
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

    def nail_hw_env(shape: str, tv: float) -> float:
        tv = max(0.0, min(1.0, tv))
        if shape == "almond_oval":
            c = math.sqrt(max(0.20, 1.0 - max(0.0, (0.30 - tv) / 0.30) ** 2.0 * 0.64))
            t = math.sqrt(max(0.18, 1.0 - max(0.0, (tv - 0.58) / 0.42) ** 1.9 * 0.72))
            return c * t
        elif shape == "sporty_squoval":
            c = math.sqrt(max(0.28, 1.0 - max(0.0, (0.24 - tv) / 0.24) ** 2.4 * 0.50))
            t = (max(0.24, 1.0 - max(0.0, (tv - 0.78) / 0.22) ** 3.0 * 0.66)) ** 0.44
            return c * t
        elif shape == "petite_round":
            c = math.sqrt(max(0.24, 1.0 - max(0.0, (0.34 - tv) / 0.34) ** 2.0 * 0.58))
            t = math.sqrt(max(0.24, 1.0 - max(0.0, (tv - 0.62) / 0.38) ** 2.0 * 0.66))
            return c * t
        else:  # narrow_camellia
            c = math.sqrt(max(0.24, 1.0 - max(0.0, (0.26 - tv) / 0.26) ** 2.2 * 0.56))
            t = math.sqrt(max(0.20, 1.0 - max(0.0, (tv - 0.66) / 0.34) ** 2.0 * 0.68))
            return c * t

    nail_bm = bmesh.new()
    nail_uv = nail_bm.loops.layers.uv.new("UVMap")
    nail_vert_rig = {}
    nail_fold_mask = np.zeros(n_verts, dtype=np.float32)
    tendon_mask = np.zeros(n_verts, dtype=np.float32)
    plantar_crease_mask = np.zeros(n_verts, dtype=np.float32)

    nail_shape = spec["nail_shape"]
    nail_len_mult = spec["nail_len_mult"]

    # Build a BVH of the subdivided skin mesh so every nail grid point conforms to the exact MakeHuman toe surface!
    skin_bvh = BVHTree.FromBMesh(bm_sub)

    for k in range(5):
        n_faces = [f for f in bm_sub.faces if f.material_index == (k + 1)]
        if not n_faces:
            continue

        n_verts_set = {v for f in n_faces for v in f.verts}
        pts_k = np.array([v.co[:] for v in n_verts_set], dtype=np.float64)
        nrm_k = np.mean([v.normal[:] for v in n_verts_set], axis=0)
        up_dir = nrm_k / max(1e-6, float(np.linalg.norm(nrm_k)))
        # Ensure up_dir points mostly +Z with natural lateral roll of the toe
        if up_dir[2] < 0.5:
            up_dir = np.array([0.0, 0.0, 1.0], dtype=np.float64)

        # Measure real MakeHuman toe tip Y so nails ALWAYS end cleanly BEFORE the distal toe pulp (never poke out!)
        toe_k_mask = (toe_id_arr == k) & (toe_w_arr > 0.25)
        toe_tip_y = float(np.max(coords[toe_k_mask, 1])) if np.any(toe_k_mask) else float(np.max(pts_k[:, 1])) + 0.015

        cx_k = float(np.median(pts_k[:, 0]))
        hw_raw = 0.5 * (float(np.percentile(pts_k[:, 0], 94)) - float(np.percentile(pts_k[:, 0], 6)))
        y0_raw = float(np.percentile(pts_k[:, 1], 6))
        y1_raw = float(np.percentile(pts_k[:, 1], 92))
        # Clamp free edge safely inside the real MakeHuman toe tip (zero protrusion in Sole View!)
        tip_safe_margin = (0.014 if k == 0 else 0.010) * ls
        y_end = min(y1_raw, toe_tip_y - tip_safe_margin)
        raw_len = max(0.018, y_end - y0_raw)
        # Apply gentle character aspect while staying strictly inside the real MakeHuman nail bed!
        target_len = raw_len * min(1.06, max(0.86, nail_len_mult))
        y_start = y_end - target_len
        hw_scale = 0.90 if nail_shape == "narrow_camellia" else (1.02 if nail_shape == "sporty_squoval" else 0.96)
        nail_hw = hw_raw * hw_scale

        # Local orthonormal basis on the nail bed: fwd_dir along +Y projected perpendicular to up_dir
        fwd_raw = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        fwd_dir = fwd_raw - up_dir * float(np.dot(fwd_raw, up_dir))
        fwd_dir /= max(1e-6, float(np.linalg.norm(fwd_dir)))
        lat_dir = np.cross(fwd_dir, up_dir)
        lat_dir /= max(1e-6, float(np.linalg.norm(lat_dir)))
        if lat_dir[0] < 0.0:
            lat_dir = -lat_dir

        # Fit smooth longitudinal spine z_bed(tv) by raycasting down onto the real MakeHuman toe centerline!
        def sample_toe_surface_z(sx: float, sy: float, fallback_z: float) -> float:
            hit_loc, _, _, _ = skin_bvh.ray_cast(Vector((sx, sy, fallback_z + 0.12)), Vector((0.0, 0.0, -1.0)), 0.30)
            if hit_loc is not None:
                return float(hit_loc.z)
            return fallback_z

        z_med = float(np.median(pts_k[:, 2]))
        z_samples = [sample_toe_surface_z(cx_k, y_start + (iv / 4.0) * target_len, z_med) for iv in range(5)]
        z_p0 = z_samples[0]
        z_p1 = z_samples[-1]

        def eval_bed_z(tv_v: float) -> float:
            t_c = max(0.0, min(1.0, tv_v))
            z_lin = z_p0 * (1.0 - t_c) + z_p1 * t_c
            arch = math.sin(t_c * math.pi) * (0.0028 if k == 0 else 0.0018)
            root_dip = -0.0012 * ((1.0 - t_c) ** 3)
            return z_lin + arch + root_dip

        nu, nv = 15, 15
        nail_thick = 0.0040 if k == 0 else 0.0032
        c_curve = (0.0095 if k == 0 else 0.0062) * (1.08 if nail_shape in ("almond_oval", "narrow_camellia") else 0.85)
        top_grid, bot_grid = [], []

        for iv in range(nv):
            tv = iv / (nv - 1)
            yv = y_start + tv * target_len
            hw_row = nail_hw_env(nail_shape, tv) * nail_hw
            zb_row = eval_bed_z(tv)
            t_row, b_row = [], []
            for iu in range(nu):
                tu = (iu / (nu - 1)) * 2.0 - 1.0
                trans_drop = (tu * tu) * c_curve
                base_p = np.array([cx_k, yv, zb_row], dtype=np.float64) + lat_dir * (tu * hw_row) - up_dir * trans_drop
                e_thin = 0.58 + 0.42 * (1.0 - 0.45 * (tu * tu)) * smoothstep_s(0.0, 0.24, tv)
                p_top = base_p + up_dir * (nail_thick * e_thin + 0.0010)
                p_bot = base_p - up_dir * (nail_thick * 0.95)
                vt = nail_bm.verts.new(Vector(p_top))
                vb = nail_bm.verts.new(Vector(p_bot))
                rig_col = ((k + 1) / 5.0, 0.92, 0.10)
                nail_vert_rig[vt] = rig_col
                nail_vert_rig[vb] = rig_col
                t_row.append((vt, (tu * 0.5 + 0.5, tv)))
                b_row.append((vb, (tu * 0.5 + 0.5, tv)))
            top_grid.append(t_row)
            bot_grid.append(b_row)

        def add_nq(a, b, c, d):
            f = nail_bm.faces.new((a[0], b[0], c[0], d[0]))
            for lp, uvp in zip(f.loops, [a[1], b[1], c[1], d[1]]):
                lp[nail_uv].uv = uvp

        for iv in range(nv - 1):
            for iu in range(nu - 1):
                add_nq(top_grid[iv][iu], top_grid[iv][iu + 1], top_grid[iv + 1][iu + 1], top_grid[iv + 1][iu])
                add_nq(bot_grid[iv][iu], bot_grid[iv + 1][iu], bot_grid[iv + 1][iu + 1], bot_grid[iv][iu + 1])
        for iv in range(nv - 1):
            add_nq(top_grid[iv][0], bot_grid[iv][0], bot_grid[iv + 1][0], top_grid[iv + 1][0])
            add_nq(top_grid[iv][-1], top_grid[iv + 1][-1], bot_grid[iv + 1][-1], bot_grid[iv][-1])
        for iu in range(nu - 1):
            add_nq(top_grid[0][iu], top_grid[0][iu + 1], bot_grid[0][iu + 1], bot_grid[0][iu])
            add_nq(top_grid[-1][iu], bot_grid[-1][iu], bot_grid[-1][iu + 1], top_grid[-1][iu + 1])

        # Clamp dorsal toe skin under the smooth nail footprint well below the nail top + add soft cuticle fold!
        upper_idxs = np.where((toe_id_arr == k) & (norms[:, 2] > -0.10) & (coords[:, 1] > y_start - 0.025))[0]
        for vi in upper_idxs:
            tv_v = (coords[vi, 1] - y_start) / max(1e-5, target_len)
            if -0.22 <= tv_v <= 1.06:
                tv_c = max(0.0, min(1.0, tv_v))
                hw_v = nail_hw_env(nail_shape, tv_c) * nail_hw
                dx_v = (coords[vi, 0] - cx_k) * lat_dir[0]
                qx_v = abs(dx_v) / max(1e-5, hw_v)
                if -0.02 <= tv_v <= 1.02 and qx_v < 1.02:
                    tu_c = max(-1.0, min(1.0, dx_v / max(1e-5, hw_v)))
                    zb_v = eval_bed_z(tv_c)
                    td_v = (tu_c * tu_c) * c_curve
                    et_v = 0.58 + 0.42 * (1.0 - 0.45 * (tu_c * tu_c)) * smoothstep_s(0.0, 0.24, tv_c)
                    n_pt = np.array([cx_k, coords[vi, 1], zb_v], dtype=np.float64) + lat_dir * (tu_c * hw_v) - up_dir * td_v
                    n_top_h = float(np.dot(n_pt, up_dir)) + nail_thick * et_v + 0.0010
                    v_h = float(np.dot(coords[vi], up_dir))
                    clear_d = (0.0060 if k == 0 else 0.0046) * smoothstep_s(1.02, 0.80, max(qx_v, abs(tv_v - 0.5) * 2.0)) + 0.0020
                    if v_h > n_top_h - clear_d:
                        coords[vi] -= up_dir * (v_h - (n_top_h - clear_d))
                elif tv_v < 0.92 and qx_v < 1.32:
                    sd = max(qx_v - 1.0, -tv_v / 0.18)
                    if 0.0 < sd < 0.35:
                        fb = math.exp(-((sd - 0.12) / 0.11) ** 2)
                        coords[vi] += up_dir * (0.0016 * fb)
                        nail_fold_mask[vi] = max(nail_fold_mask[vi], fb)

    for f in bm_sub.faces:
        f.material_index = 0

    # 9. Sculpt subtle dorsal extensor tendons & gentle plantar oblique sole crease!
    t_str = spec["tendon_strength"]
    if t_str > 0.0008:
        toe_x_bases = [to_spa(p_toes_base[k])[0] for k in range(5)]
        toe_y_bases = [to_spa(p_toes_base[k])[1] for k in range(5)]
        dorsal_instep = (norms[:, 2] > 0.25) & (toe_id_arr < 0) & (coords[:, 1] > -0.35 * ls) & (coords[:, 1] < 0.56 * ls)
        d_idxs = np.where(dorsal_instep)[0]
        if len(d_idxs) > 0:
            yd = coords[d_idxs, 1]
            xd = coords[d_idxs, 0]
            ank_xs = np.linspace(-0.045 * ws, 0.055 * ws, 5)
            t_env = np.sin(np.clip((yd - (-0.34 * ls)) / (0.88 * ls), 0.0, 1.0) * np.pi) ** 1.25
            tot_t = np.zeros_like(yd)
            for k in range(5):
                fy = np.clip((yd - (-0.32 * ls)) / max(1e-4, toe_y_bases[k] - (-0.32 * ls)), 0.0, 1.0)
                rx_ray = ank_xs[k] * (1.0 - fy) + toe_x_bases[k] * fy
                w_ray = (0.024 if k == 0 else 0.017) * ws
                wt_k = 1.15 if k == 0 else (1.0 - 0.10 * k)
                tot_t += wt_k * np.exp(-((xd - rx_ray) / w_ray) ** 2)
            coords[d_idxs, 2] += tot_t * t_env * t_str * (norms[d_idxs, 2] ** 1.2)
            tendon_mask[d_idxs] = np.clip(tot_t * t_env, 0.0, 1.0)

    # Subtle 3D plantar Yusen valley & under-toe sulcus definition so Sole View feels extra tactile!
    sole_body = (norms[:, 2] < -0.35) & (toe_id_arr < 0)
    s_idxs = np.where(sole_body)[0]
    if len(s_idxs) > 0:
        ys_n = coords[s_idxs, 1] / max(0.1, ls)
        xs_n = coords[s_idxs, 0] / max(0.1, ws)
        ob_x = -0.18 + 0.42 * np.clip((ys_n - 0.14) / 0.34, 0.0, 1.0)
        c_ob = np.exp(-((xs_n - ob_x) / 0.026) ** 2) * np.exp(-((ys_n - 0.30) / 0.14) ** 2)
        c_yu = np.exp(-((ys_n - 0.22) / 0.045) ** 2) * np.exp(-((xs_n - (-0.02)) / 0.11) ** 2)
        coords[s_idxs, 2] += (c_ob * 0.0028 + c_yu * 0.0065) * (-norms[s_idxs, 2])
        plantar_crease_mask[s_idxs] = np.clip(c_ob * 0.85 + c_yu * 0.60, 0.0, 1.0)

    for vi, v in enumerate(bm_sub.verts):
        v.co = Vector(coords[vi])
    bmesh.ops.recalc_face_normals(bm_sub, faces=bm_sub.faces)
    bm_sub.to_mesh(mesh)
    bm_sub.free()
    mesh.materials.clear()
    for poly in mesh.polygons:
        poly.use_smooth = True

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

    def write_rig_col(target_mesh: bpy.types.Mesh, rgb: np.ndarray):
        col_attr = target_mesh.color_attributes.new(name="ToeRigCol", type="BYTE_COLOR", domain="POINT")
        rgba = np.ones((len(target_mesh.vertices), 4), dtype=np.float32)
        rgba[:, :3] = np.clip(rgb, 0.0, 1.0)
        col_attr.data.foreach_set("color", rgba.ravel())

    skin_rig_rgb = np.zeros((n_verts, 3), dtype=np.float32)
    skin_rig_rgb[:, 0] = np.where(toe_id_arr >= 0, (toe_id_arr + 1) / 5.0, 0.0)
    skin_rig_rgb[:, 1] = toe_w_arr
    skin_rig_rgb[:, 2] = squish_arr
    write_rig_col(mesh, skin_rig_rgb)
    write_rig_col(nail_mesh, np.array(nail_rig_list, dtype=np.float32))

    # Measure exact 3D toe base/tip & ankle polar cross-section for snug 3D anklet wrapping!
    toe_meta = []
    for k in range(5):
        mask_k = (toe_id_arr == k) & (toe_w_arr > 0.20)
        if np.any(mask_k):
            pts_t = coords[mask_k]
            tip_idx = int(np.argmax(pts_t[:, 1]))
            base_mask = (toe_id_arr == k) & (toe_w_arr > 0.05) & (toe_w_arr < 0.35)
            base_p = np.mean(coords[base_mask], axis=0) if np.any(base_mask) else np.mean(pts_t, axis=0)
            toe_meta.append({
                "index": k,
                "base": [round(float(c), 4) for c in base_p],
                "tip": [round(float(c), 4) for c in pts_t[tip_idx]],
                "center": [round(float(c), 4) for c in np.mean(pts_t, axis=0)],
            })

    # Compute exact slim ankle waist ring ~0.24 units up the shin from ankle_spa using a BVH polar ray ring!
    calf_band = coords[:, 1] < ankle_spa[1] - 0.55 * ls
    calf_c = np.mean(coords[calf_band], axis=0) if np.any(calf_band) else ankle_spa + np.array([0.0, -0.7, 0.7])
    shin_axis = Vector(calf_c - ankle_spa).normalized()
    lat_axis = Vector((1.0, 0.0, 0.0))
    ant_axis = shin_axis.cross(lat_axis).normalized()
    if ant_axis.y < 0:
        ant_axis = -ant_axis
    lat_axis = ant_axis.cross(shin_axis).normalized()
    if lat_axis.x < 0:
        lat_axis = -lat_axis

    # Place anklet cleanly at the narrowest ankle waist above the malleoli!
    ank_center_guess = Vector(ankle_spa) + shin_axis * (0.28 * ls)
    # Center the slice on the actual skin cross-section at that height along shin_axis
    rel_all = coords - np.array(ank_center_guess[:])
    proj_s = rel_all @ np.array(shin_axis[:])
    slice_pts = coords[np.abs(proj_s) < 0.06]
    ank_center = Vector(np.mean(slice_pts, axis=0)) if len(slice_pts) > 10 else ank_center_guess

    bm_ank = bmesh.new()
    bm_ank.from_mesh(mesh)
    ank_bvh = BVHTree.FromBMesh(bm_ank)
    bm_ank.free()

    # Sample exact 64-angle polar skin radius around the real MakeHuman ankle!
    n_polar = 64
    polar_r = []
    for i in range(n_polar):
        th = (i / n_polar) * math.tau
        rad_dir = (lat_axis * math.cos(th) + ant_axis * math.sin(th)).normalized()
        # Cast ray inward from outside toward ank_center so we always find the exact outer skin surface!
        start_p = ank_center + rad_dir * 0.45
        hit_loc, _, _, _ = ank_bvh.ray_cast(start_p, -rad_dir, 0.50)
        if hit_loc is not None:
            r_val = float((hit_loc - ank_center).dot(rad_dir))
            polar_r.append(max(0.06, r_val))
        else:
            polar_r.append(0.14)
    # Light circular smoothing of polar_r so anklet drapes smoothly over tendons
    pr_arr = np.array(polar_r, dtype=np.float64)
    for _ in range(3):
        pr_arr = 0.25 * np.roll(pr_arr, -1) + 0.50 * pr_arr + 0.25 * np.roll(pr_arr, 1)

    sculpt_info = {
        "nail_fold_mask": nail_fold_mask,
        "tendon_mask": tendon_mask,
        "plantar_crease_mask": plantar_crease_mask,
        "toe_meta": toe_meta,
        "ankle_center": ank_center,
        "ankle_polar_r": pr_arr.tolist(),
        "shin_axis": shin_axis,
        "ant_axis": ant_axis,
        "lat_axis": lat_axis,
        "foot_bounds": {
            "min_x": round(float(np.min(coords[:, 0])), 4),
            "max_x": round(float(np.max(coords[:, 0])), 4),
            "min_y": round(float(np.min(coords[:, 1])), 4),
            "max_y": round(float(np.max(coords[:, 1])), 4),
            "min_z": round(float(np.min(coords[:, 2])), 4),
            "max_z": round(float(np.max(coords[:, 2])), 4),
            "foot_min_y": round(float(foot_min_y), 4),
        },
    }
    return skin_obj, nails_obj, sculpt_info


# ---------------------------------------------------------------------------
# 3. Sculpted 3D Ankle Accessories Snugly Form-Fitted to Measured Polar Ankle Ring
# ---------------------------------------------------------------------------

def build_3d_anklet(kind: str, sculpt_info: dict) -> bpy.types.Object:
    bm = bmesh.new()
    center = sculpt_info["ankle_center"]
    shin_axis = sculpt_info["shin_axis"]
    ant_axis = sculpt_info["ant_axis"]
    lat_axis = sculpt_info["lat_axis"]
    polar_r = sculpt_info["ankle_polar_r"]
    n_p = len(polar_r)

    def sample_r(th: float) -> float:
        f = ((th % math.tau) / math.tau) * n_p
        i0 = int(f) % n_p
        i1 = (i0 + 1) % n_p
        t = f - math.floor(f)
        return polar_r[i0] * (1.0 - t) + polar_r[i1] * t

    def skin_pt(th: float, radial_off: float, shin_off: float) -> tuple[Vector, Vector]:
        rad_dir = (lat_axis * math.cos(th) + ant_axis * math.sin(th)).normalized()
        r = sample_r(th) + radial_off
        return center + rad_dir * r + shin_axis * shin_off, rad_dir

    if kind == "ribbon_pink":
        for idx_wrap, (wrap_off, tilt_s) in enumerate([(0.022, 0.018), (-0.022, -0.020)]):
            n_seg = 64
            band_half_w = 0.018
            thick = 0.0040
            r_off = 0.0055 + idx_wrap * 0.0052
            rings = []
            for i in range(n_seg):
                th = (i / n_seg) * math.tau
                base_p, out_dir = skin_pt(th, r_off, wrap_off + math.sin(th) * tilt_s)
                rings.append([
                    bm.verts.new(base_p - shin_axis * band_half_w - out_dir * (thick * 0.5)),
                    bm.verts.new(base_p - shin_axis * band_half_w + out_dir * (thick * 0.5)),
                    bm.verts.new(base_p + shin_axis * band_half_w + out_dir * (thick * 0.5)),
                    bm.verts.new(base_p + shin_axis * band_half_w - out_dir * (thick * 0.5)),
                ])
            for i in range(n_seg):
                rn = (i + 1) % n_seg
                for k in range(4):
                    kn = (k + 1) % 4
                    bm.faces.new((rings[i][k], rings[i][kn], rings[rn][kn], rings[rn][k]))

        knot_p, out_k = skin_pt(0.18, 0.013, 0.0)
        tang_k = shin_axis.cross(out_k).normalized()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.014, matrix=Matrix.Translation(knot_p))
        for side_s in (-1.0, 1.0):
            n_loop = 24
            bw = 0.011
            l_rings = []
            for il in range(n_loop):
                t = il / (n_loop - 1)
                ang = t * math.pi
                p = (
                    knot_p
                    + out_k * (0.044 * math.sin(ang))
                    + shin_axis * (side_s * (0.038 * math.sin(ang) + 0.009 * (1.0 - math.cos(ang))))
                    + tang_k * (0.015 * math.sin(2.0 * ang))
                )
                l_rings.append([
                    bm.verts.new(p - tang_k * bw - out_k * 0.002),
                    bm.verts.new(p - tang_k * bw + out_k * 0.002),
                    bm.verts.new(p + tang_k * bw + out_k * 0.002),
                    bm.verts.new(p + tang_k * bw - out_k * 0.002),
                ])
            for il in range(n_loop - 1):
                for k in range(4):
                    kn = (k + 1) % 4
                    bm.faces.new((l_rings[il][k], l_rings[il][kn], l_rings[il + 1][kn], l_rings[il + 1][k]))

    elif kind in ("cord_orange", "kumihimo_red"):
        n_seg = 96
        r_strand = 0.0082 if kind == "cord_orange" else 0.0074
        for s_idx in range(3):
            phase = s_idx * (math.tau / 3.0)
            rings = []
            for i in range(n_seg):
                th = (i / n_seg) * math.tau
                braid_a = th * 20.0 + phase
                c_p, out_dir = skin_pt(th, 0.0075 + math.cos(braid_a) * r_strand * 0.50, math.sin(braid_a) * r_strand * 0.72)
                p_next, _ = skin_pt(th + 0.04, 0.0075, 0.0)
                tang = (p_next - c_p).normalized()
                n1 = out_dir
                n2 = tang.cross(n1).normalized()
                rings.append([
                    bm.verts.new(c_p + n1 * (math.cos((k / 6.0) * math.tau) * r_strand) + n2 * (math.sin((k / 6.0) * math.tau) * r_strand))
                    for k in range(6)
                ])
            for i in range(n_seg):
                rn = (i + 1) % n_seg
                for k in range(6):
                    kn = (k + 1) % 6
                    bm.faces.new((rings[i][k], rings[i][kn], rings[rn][kn], rings[rn][k]))

    elif kind == "silver_moon":
        n_beads = 56
        for i in range(n_beads):
            th = (i / n_beads) * math.tau
            drape = -0.020 * max(0.0, math.sin(th))
            p, _ = skin_pt(th, 0.0085, drape)
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.0056, matrix=Matrix.Translation(p))

        charm_c, out_n = skin_pt(math.pi * 0.5, 0.015, -0.036)
        n_arc = 18
        moon_rings = []
        for ia in range(n_arc):
            t = ia / (n_arc - 1)
            theta = math.radians(-115.0 + 230.0 * t)
            taper = max(0.14, math.sin(t * math.pi) ** 0.72)
            arc_p = charm_c + lat_axis * (math.sin(theta) * 0.026) - shin_axis * (math.cos(theta) * 0.026)
            r_m = 0.0088 * taper
            r_thick = 0.0048 * taper
            rad_p = (lat_axis * math.sin(theta) - shin_axis * math.cos(theta)).normalized()
            moon_rings.append([
                bm.verts.new(arc_p + rad_p * (math.cos((k / 8.0) * math.tau) * r_m) + out_n * (math.sin((k / 8.0) * math.tau) * r_thick))
                for k in range(8)
            ])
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
# 4. Zero-Seam 3D-Coordinate & 3D-Normal PBR Skin & Nail Texture Baker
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

    n_rays = 20
    local_dirs = []
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n_rays):
        z_h = (i + 0.5) / n_rays
        r_h = math.sqrt(max(0.0, 1.0 - z_h * z_h))
        phi = i * golden_angle
        local_dirs.append(Vector((r_h * math.cos(phi), r_h * math.sin(phi), z_h)))

    ao = np.ones(n_verts, dtype=np.float32)
    max_dist = 0.14
    for vi in range(n_verts):
        nrm = skin_nrms[vi]
        if nrm.length_squared < 1e-8:
            continue
        origin = skin_cos[vi] + nrm * 0.0022
        up_ref = Vector((0.0, 1.0, 0.0)) if abs(nrm.y) < 0.9 else Vector((1.0, 0.0, 0.0))
        t1 = nrm.cross(up_ref).normalized()
        t2 = nrm.cross(t1).normalized()
        occ_sum = 0.0
        w_sum = 0.0
        for ld in local_dirs:
            ray_d = t1 * ld.x + t2 * ld.y + nrm * ld.z
            hit_loc, _, _, hit_dist = bvh.ray_cast(origin, ray_d, max_dist)
            w = ld.z
            w_sum += w
            if hit_loc is not None:
                occ_sum += w * (1.0 - (hit_dist / max_dist) ** 0.72)
        ao[vi] = max(0.18, 1.0 - (occ_sum / max(1e-5, w_sum)) * 0.92)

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
    curv = np.clip(np.sum((coords - nbr_avg) * norms, axis=1) / 0.0038, -1.6, 1.6)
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


def bake_pbr_skin_and_nail_textures(client_id: str, spec: dict, skin_obj, nails_obj, sculpt_info: dict):
    ao, curv, coords, norms = compute_mesh_ao_and_curvature(skin_obj, nails_obj)
    ws = spec["width_scale"]
    ls = spec["length_scale"]

    channels = np.stack([
        ao,
        curv,
        sculpt_info["nail_fold_mask"],
        sculpt_info["tendon_mask"],
        sculpt_info["plantar_crease_mask"],
        coords[:, 0] / ws,
        coords[:, 1] / ls,
        coords[:, 2],
        norms[:, 2],
    ], axis=1).astype(np.float32)

    baked_512 = splat_mesh_channels_to_uv(skin_obj.data, channels, tex_size=512)
    baked = np.repeat(np.repeat(baked_512, 2, axis=0), 2, axis=1)
    p_b = np.pad(baked, ((1, 1), (1, 1), (0, 0)), mode="edge")
    baked = ((p_b[:, :-2] + 2 * p_b[:, 1:-1] + p_b[:, 2:]) * 0.25)
    baked = ((baked[:-2, :] + 2 * baked[1:-1, :] + baked[2:, :]) * 0.25)

    ao_map = np.clip(baked[:, :, 0], 0.18, 1.0)
    curv_map = baked[:, :, 1]
    fold_map = np.clip(baked[:, :, 2], 0.0, 1.0)
    tendon_map = np.clip(baked[:, :, 3], 0.0, 1.0)
    x3d = baked[:, :, 5]
    y3d = baked[:, :, 6]
    z3d = baked[:, :, 7]
    nz3d = baked[:, :, 8]

    w_plantar = smoothstep_np(0.08, -0.50, nz3d) * smoothstep_np(0.24, 0.02, z3d)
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
    ridge_wave = np.sin(((x3d + 0.5) * 145.0 + (y3d + 1.0) * 160.0 + n_med * 3.0) * math.pi) * 0.5
    micro = n_med * 0.55 + n_pore * 0.45

    # Natural capillary blush on weight-bearing heel, metatarsal ball, toe pads & cuticles
    sole_pad_blush = w_plantar * (
        0.56 * gauss3d_xy(0.00, -0.52, 0.16, 0.16)
        + 0.54 * gauss3d_xy(-0.14, 0.36, 0.13, 0.14)
        + 0.46 * gauss3d_xy(0.12, 0.30, 0.14, 0.13)
        + 0.30 * gauss3d_xy(0.20, -0.05, 0.09, 0.28)
        + 0.60 * gauss3d_xy(0.00, 0.72, 0.28, 0.15)
    )
    dorsal_warmth = (
        0.34 * w_dorsal * gauss3d_xy(0.00, 0.72, 0.28, 0.14)
        + 0.32 * fold_map
        + 0.22 * gauss3d_xy(-0.16, -0.46, 0.08, 0.09) * smoothstep_np(0.05, 0.36, z3d)
        + 0.20 * gauss3d_xy(0.16, -0.50, 0.08, 0.09) * smoothstep_np(0.05, 0.36, z3d)
    )
    blush = np.clip(sole_pad_blush + dorsal_warmth, 0.0, 0.66)

    arch_pallor = 0.40 * w_plantar * gauss3d_xy(-0.12, -0.06, 0.12, 0.20)
    convex_pallor = np.clip(curv_map * 0.18 + tendon_map * 0.26 + arch_pallor, 0.0, 0.50)

    # Fine plantar flexion creases
    oblique_x = -0.20 + 0.44 * np.clip((y3d - 0.16) / 0.34, 0.0, 1.0)
    tex_crease = w_plantar * (
        0.48 * np.exp(-((x3d - oblique_x) / 0.011) ** 2) * gauss3d_xy(-0.06, 0.32, 0.14, 0.13)
        + 0.36 * np.exp(-((x3d - (-0.07 + 0.025 * np.sin(y3d * 6.0))) / 0.010) ** 2) * gauss3d_xy(-0.07, -0.04, 0.09, 0.18)
        + 0.32 * np.exp(-((y3d - (-0.34 + 0.03 * np.cos(x3d * 8.0))) / 0.012) ** 2) * gauss3d_xy(0.00, -0.34, 0.14, 0.06)
    )

    vein = np.zeros_like(x3d)
    if spec["vein_alpha"] > 0.01:
        vx1 = -0.07 + 0.035 * np.sin(y3d * 6.5)
        vx2 = 0.06 - 0.030 * np.cos(y3d * 5.5)
        v_zone = w_dorsal * gauss3d_xy(0.00, 0.10, 0.16, 0.24) * smoothstep_np(0.32, 0.10, z3d)
        vein = (np.exp(-((x3d - vx1) / 0.009) ** 2) + 0.8 * np.exp(-((x3d - vx2) / 0.008) ** 2)) * v_zone

    concavity = np.clip(-curv_map, 0.0, 1.3) * 0.30 + tex_crease * 0.34 + fold_map * 0.30
    ao_shade = np.clip((1.0 - ao_map) * 0.72 + concavity * 0.42, 0.0, 0.74)

    sr, sg, sb = spec["skin_base"]
    pr, pg, pb = spec["skin_pallor"]
    br, bg, bb = spec["skin_blush"]
    cr, cg, cb = spec["skin_crease"]

    r = sr * (1.0 - convex_pallor) + pr * convex_pallor
    g = sg * (1.0 - convex_pallor) + pg * convex_pallor
    b = sb * (1.0 - convex_pallor) + pb * convex_pallor

    r = r * (1.0 - blush * 0.56) + br * (blush * 0.56)
    g = g * (1.0 - blush * 0.56) + bg * (blush * 0.56)
    b = b * (1.0 - blush * 0.56) + bb * (blush * 0.56)

    va = spec["vein_alpha"]
    if va > 0.01:
        v_mix = np.clip(vein * va, 0.0, 0.20)
        r = r * (1.0 - v_mix) + 0.45 * v_mix
        g = g * (1.0 - v_mix) + 0.58 * v_mix
        b = b * (1.0 - v_mix) + 0.72 * v_mix

    r = r * (1.0 - ao_shade * 0.54) + cr * (ao_shade * 0.54)
    g = g * (1.0 - ao_shade * 0.54) + cg * (ao_shade * 0.54)
    b = b * (1.0 - ao_shade * 0.54) + cb * (ao_shade * 0.54)

    r = np.clip(r + micro * 0.020, 0.0, 1.0)
    g = np.clip(g + micro * 0.016, 0.0, 1.0)
    b = np.clip(b + micro * 0.014, 0.0, 1.0)

    base_rgb = np.stack([r, g, b], axis=-1)
    base_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_base.png")
    write_png_rgb(base_path, (base_rgb * 255.0).astype(np.uint8))

    # Roughness map (soft silky satin skin)
    rough = 0.54 + 0.05 * w_plantar - 0.06 * w_dorsal - 0.04 * tendon_map + 0.08 * concavity + micro * 0.025
    rough_u8 = (np.clip(rough, 0.34, 0.80) * 255.0).astype(np.uint8)
    rough_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_rough.png")
    write_png_gray(rough_path, rough_u8)

    # Tangent Normal map (fine pores + plantar dermal ridges + sole creases)
    h_field = (
        micro * 0.14
        + ridge_wave * 0.22 * w_plantar
        - tex_crease * 0.80
        + fold_map * 0.18
    )
    dh_dx = (np.roll(h_field, -1, axis=1) - np.roll(h_field, 1, axis=1)) * 0.85
    dh_dy = (np.roll(h_field, -1, axis=0) - np.roll(h_field, 1, axis=0)) * 0.85
    nx, ny, nz = -dh_dx, -dh_dy, np.ones_like(dh_dx)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    norm_rgb = np.stack([(nx * inv_l) * 0.5 + 0.5, (ny * inv_l) * 0.5 + 0.5, (nz * inv_l) * 0.5 + 0.5], axis=-1)
    norm_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_normal.png")
    write_png_rgb(norm_path, (np.clip(norm_rgb, 0.0, 1.0) * 255.0).astype(np.uint8))

    # 512x512 Nail BaseColor texture (lunula crescent + gloss gradient + optional French tip)
    nsize = 512
    nu_g = np.linspace(0.0, 1.0, nsize, dtype=np.float32)[None, :]
    nv_g = np.linspace(0.0, 1.0, nsize, dtype=np.float32)[:, None]
    nr, ng, nb = spec["nail_color"]
    dr, dg, db = spec["nail_deep"]

    edge_dark = ((nu_g - 0.5) * 2.0) ** 2 * 0.22 + (1.0 - nv_g) ** 2.0 * 0.34
    rr = nr * (1.0 - edge_dark) + dr * edge_dark
    gg = ng * (1.0 - edge_dark) + dg * edge_dark
    bb_n = nb * (1.0 - edge_dark) + db * edge_dark

    lun_r = np.sqrt(((nu_g - 0.5) / 0.34) ** 2 + ((nv_g - 0.02) / 0.22) ** 2)
    lun_m = smoothstep_np(1.06, 0.72, lun_r) * spec["lunula_strength"]
    rr = rr * (1.0 - lun_m) + 0.995 * lun_m
    gg = gg * (1.0 - lun_m) + 0.965 * lun_m
    bb_n = bb_n * (1.0 - lun_m) + 0.955 * lun_m

    if spec["french_tip"] > 0.01:
        smile_y = 0.76 + 0.08 * (((nu_g - 0.5) * 2.0) ** 2)
        ft_m = smoothstep_np(smile_y - 0.03, smile_y + 0.04, nv_g) * spec["french_tip"]
        rr = rr * (1.0 - ft_m) + 0.995 * ft_m
        gg = gg * (1.0 - ft_m) + 0.985 * ft_m
        bb_n = bb_n * (1.0 - ft_m) + 0.980 * ft_m

    striation = np.sin(nu_g * 52.0 * math.pi) * 0.008
    nail_rgb = np.stack([np.clip(rr + striation, 0.0, 1.0), np.clip(gg + striation, 0.0, 1.0), np.clip(bb_n + striation, 0.0, 1.0)], axis=-1)
    nail_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_nail_base.png")
    write_png_rgb(nail_path, (nail_rgb * 255.0).astype(np.uint8))

    def load_img(path: str, colorspace: str):
        im = bpy.data.images.load(path)
        im.colorspace_settings.name = colorspace
        im.pack()
        return im

    return (
        load_img(base_path, "sRGB"),
        load_img(rough_path, "Non-Color"),
        load_img(norm_path, "Non-Color"),
        load_img(nail_path, "sRGB"),
    )


def create_skin_material(client_id: str, img_base, img_rough, img_norm):
    mat = bpy.data.materials.new(name=f"SkinMat_{client_id}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.34
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = 0.28
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.020
    if "Subsurface Radius" in bsdf.inputs:
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.36, 0.26)

    t_base = nt.nodes.new("ShaderNodeTexImage")
    t_base.image = img_base
    t_rough = nt.nodes.new("ShaderNodeTexImage")
    t_rough.image = img_rough
    t_norm = nt.nodes.new("ShaderNodeTexImage")
    t_norm.image = img_norm
    n_map = nt.nodes.new("ShaderNodeNormalMap")
    n_map.inputs["Strength"].default_value = 0.38

    nt.links.new(t_base.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(t_rough.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(t_norm.outputs["Color"], n_map.inputs["Color"])
    nt.links.new(n_map.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_nail_material(client_id: str, img_nail):
    mat = bpy.data.materials.new(name=f"NailMat_{client_id}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.11
    bsdf.inputs["Metallic"].default_value = 0.01
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 1.0
        bsdf.inputs["Coat Roughness"].default_value = 0.04
    t_nail = nt.nodes.new("ShaderNodeTexImage")
    t_nail.image = img_nail
    nt.links.new(t_nail.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_accessory_material(kind: str):
    mat = bpy.data.materials.new(name=f"AccMat_{kind}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if kind == "ribbon_pink":
        bsdf.inputs["Base Color"].default_value = (0.94, 0.60, 0.72, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.34
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.85
    elif kind == "cord_orange":
        bsdf.inputs["Base Color"].default_value = (0.93, 0.56, 0.16, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.64
    elif kind == "silver_moon":
        bsdf.inputs["Base Color"].default_value = (0.90, 0.92, 0.96, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.95
        bsdf.inputs["Roughness"].default_value = 0.15
    elif kind == "kumihimo_red":
        bsdf.inputs["Base Color"].default_value = (0.76, 0.14, 0.21, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.42
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.70
    return mat


def mirror_object_x(src_obj: bpy.types.Object, new_name: str) -> bpy.types.Object:
    dup = src_obj.copy()
    dup.data = src_obj.data.copy()
    dup.name = new_name
    bpy.context.collection.objects.link(dup)

    bm = bmesh.new()
    bm.from_mesh(dup.data)
    for v in bm.verts:
        v.co.x = -v.co.x
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(dup.data)
    bm.free()
    for poly in dup.data.polygons:
        poly.use_smooth = True
    return dup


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
    scene.view_settings.exposure = -0.08

    world = bpy.data.worlds.new("SpaStudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.76, 0.72, 0.68, 1.0)
    bg.inputs["Strength"].default_value = 0.54

    def add_light(name, loc, energy, color, size=2.6):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        lobj.location = loc
        lobj.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lobj)

    add_light("KeySun", (2.4, 1.4, 3.8), 210, (1.0, 0.95, 0.88), 3.0)
    add_light("FillWarm", (-2.5, -0.6, 2.8), 110, (1.0, 0.91, 0.93), 3.4)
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
    cam.location = (0.0, 0.06, 3.85)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"mpfb_{client_id}_top.png")
    bpy.ops.render.render(write_still=True)

    # 2. Sole / Plantar View
    left_root.location = (0.46, 0.0, 0.0)
    left_root.rotation_euler = (0.0, math.pi, 0.0)
    right_root.location = (-0.46, 0.0, 0.0)
    right_root.rotation_euler = (0.0, math.pi, 0.0)
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"mpfb_{client_id}_sole.png")
    bpy.ops.render.render(write_still=True)

    # 3. Medial Side & 3/4 Arch Profile View
    for ch in left_root.children:
        ch.hide_render = True
    right_root.location = (0.0, 0.0, 0.0)
    right_root.rotation_euler = (0.0, 0.0, 0.0)
    cam.location = (-2.45, -0.32, 0.42)
    cam.rotation_euler = (Vector((0.0, 0.04, 0.05)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = os.path.join(PREVIEW_DIR, f"mpfb_{client_id}_profile.png")
    bpy.ops.render.render(write_still=True)
    for ch in left_root.children:
        ch.hide_render = False


def build_and_export_client(client_id: str, spec: dict, render_preview: bool = True):
    clear_scene()
    print(f"\n=== Building MakeHuman/MPFB2 CC0 3D Feet: {spec['label']} ({client_id}) ===")

    r_skin, r_nails, sculpt_info = build_mpfb_character_foot(client_id, spec)
    anklet = build_3d_anklet(spec["accessory"], sculpt_info)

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
        export_jpeg_quality=92,
        export_apply=False,
    )
    kb = os.path.getsize(out_glb) / 1024.0
    print(f"Exported {out_glb} ({kb:.1f} KB, skin_verts={len(r_skin.data.vertices)}, nail_verts={len(r_nails.data.vertices)})")

    if render_preview:
        render_turnaround_sheet(client_id, left_root, right_root)

    return {
        "bounds": sculpt_info["foot_bounds"],
        "toes_right": sculpt_info["toe_meta"],
    }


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

    meta_path = os.path.join(OUT_MODELS_DIR, "feet_metadata.json")
    meta_all = json.load(open(meta_path)) if os.path.exists(meta_path) else {}

    for cid, spec in FOOT_SPECS.items():
        if only and cid != only:
            continue
        meta_all[cid] = build_and_export_client(cid, spec, render_preview=do_render)

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_all, f, indent=2)


if __name__ == "__main__":
    main()
