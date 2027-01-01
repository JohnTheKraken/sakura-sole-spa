"""
Sakura Sole Spa v1.1.0 — Photogrammetry 3D Foot Scan Pipeline (Blender 4.0)
===========================================================================
Builds all 4 salon guests' uniquely proportioned & textured 3D feet directly from
the high-resolution photogrammetry 3D foot scan (`womans_foot_3d_scan.glb`) with
its original 2048x2048 tangent-space normal map preserved intact.

Key engineering features:
  1. Welds all 5 Sketchfab mesh chunks into a single watertight right foot mesh,
     fills micro-pinholes, and levels the sole cleanly into Spa Screen Space.
  2. Seamlessly extrudes & tapers a smooth anatomical lower-calf/shin extension
     from the open ankle cuff, UV-mapped into the unused V=[0.02..0.19] strip
     so there is zero floating ankle cut in either Sole or Top view.
  3. Decimates cleanly to ~42k triangles per foot while preserving UV0 and the
     2048x2048 scan normal map with every real plantar crease, arch fold & cuticle.
  4. Paints glossy gel toenail polish + lunula + cuticle feathering directly onto
     the REAL sculpted recessed nail beds in 2048x2048 UV0 (zero floating nail shells!),
     encoding the nail gloss mask in Roughness.G for Godot's skin_sss.gdshader.
  5. Writes UV1 (`UVMap_Spa` -> Godot UV2) as a clean split Sole/Top canvas UV for
     real-time 256x256 massage oil clearcoat & rosy warmth painting.
  6. Writes COLOR_0 (`ToeRigCol`) with smooth per-toe articulation weights (R,G) and
     anatomical fat-pad softness (B) so all 5 toes stretch, curl, and squish naturally.
  7. Applies smooth anatomical morphs & polar-fitted 3D anklets unique to each guest:
     Hana (High-Arch Pointe), Ren (Broad Flat-Arch Sprinter w/ Greek 2nd toe),
     Aoi (Petite Soft-Cushioned), Yuki (Long Narrow Seiza Instep).

Run:
  blender --background --python blender_scripts/build_scan_feet.py -- hana
  blender --background --python blender_scripts/build_scan_feet.py
  blender --background --python blender_scripts/build_scan_feet.py -- --no-render
"""

import bpy
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
import json
import math
import os
import struct
import sys
import zlib
import numpy as np

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT_MODELS_DIR = os.path.join(REPO_ROOT, "assets", "models")
TEX_CACHE_DIR = os.path.join(REPO_ROOT, "blender_scripts", "_tex_cache_scan")
SCRATCH_DIR = (
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "c07890a4-5185-4bf3-b4e9-fa554d45f9d0/scratch"
)
RAW_SCAN_GLB = os.path.join(SCRATCH_DIR, "womans_foot_3d_scan.glb")

os.makedirs(OUT_MODELS_DIR, exist_ok=True)
os.makedirs(TEX_CACHE_DIR, exist_ok=True)
os.makedirs(SCRATCH_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Fast PNG & Math Helpers
# ---------------------------------------------------------------------------

def smoothstep_np(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smoothstep_s(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0 + 1e-8)))
    return t * t * (3.0 - 2.0 * t)


def write_png_rgb(path: str, rgb_u8: np.ndarray):
    """Write (H, W, 3) uint8 array (row 0 = bottom, OpenGL/Blender V=0) as PNG."""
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


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.objects):
        for item in list(col):
            col.remove(item)


# ---------------------------------------------------------------------------
# 1. Guest Profiles (Unique Proportions, Arch, Toe Formula, Skin & Gel Nails)
# ---------------------------------------------------------------------------

FOOT_SPECS = {
    "hana": {
        "label": "Hana · High-Arch Pointe Ballet Dancer",
        "length_scale": 1.00,
        "width_scale": 0.93,
        "depth_scale": 0.98,
        "arch_lift_mm": 8.5,
        "instep_dome_mm": 5.0,
        "heel_narrow": 0.94,
        "pad_plump": 1.00,
        "vein_alpha": 0.06,
        # Subtle Egyptian taper: big toe graceful, outer toes refined
        "toe_len_mm": [2.2, 0.0, -1.0, -1.6, -2.0],
        # French sakura-pink pearl gel polish
        "nail_color": (0.955, 0.680, 0.770),
        "nail_deep":  (0.845, 0.475, 0.595),
        "lunula_strength": 0.50,
        "french_tip": 0.65,
        # Fair warm porcelain-peach skin (PBR-calibrated so highlights roll off creamy, never chalk-white)
        "skin_base":   (0.895, 0.742, 0.658),
        "skin_pallor": (0.938, 0.822, 0.752),
        "skin_blush":  (0.885, 0.455, 0.485),
        "skin_crease": (0.715, 0.415, 0.355),
        "accessory": "ribbon_pink",
        "accessory_side": "right",
    },
    "ren": {
        "label": "Ren · Broad Flat-Arch Track Sprinter",
        "length_scale": 1.03,
        "width_scale": 1.08,
        "depth_scale": 1.04,
        "arch_lift_mm": -5.5,
        "instep_dome_mm": 1.5,
        "heel_narrow": 1.05,
        "pad_plump": 1.06,
        "vein_alpha": 0.04,
        # Greek / Morton's athletic foot: 2nd toe naturally longer without stretching toe webbing
        "toe_len_mm": [-1.6, 2.2, 0.8, 0.2, 0.0],
        # Sporty sunset-tangerine glossy gel polish
        "nail_color": (0.925, 0.525, 0.165),
        "nail_deep":  (0.745, 0.345, 0.085),
        "lunula_strength": 0.38,
        "french_tip": 0.0,
        # Sunlit golden-tan athletic skin w/ warm coral-apricot subsurface depth
        "skin_base":   (0.798, 0.578, 0.438),
        "skin_pallor": (0.865, 0.668, 0.532),
        "skin_blush":  (0.795, 0.395, 0.305),
        "skin_crease": (0.585, 0.330, 0.228),
        "accessory": "cord_orange",
        "accessory_side": "right",
    },
    "aoi": {
        "label": "Aoi · Petite Soft-Cushioned",
        "length_scale": 0.89,
        "width_scale": 1.02,
        "depth_scale": 1.05,
        "arch_lift_mm": 2.0,
        "instep_dome_mm": 4.2,
        "heel_narrow": 1.02,
        "pad_plump": 1.16,
        "vein_alpha": 0.02,
        # Compact rounded Giselle toes: softer even curve
        "toe_len_mm": [-2.0, -0.5, 1.2, 1.2, 0.8],
        # Cute pastel-lavender glossy gel polish
        "nail_color": (0.775, 0.640, 0.915),
        "nail_deep":  (0.615, 0.470, 0.810),
        "lunula_strength": 0.44,
        "french_tip": 0.0,
        # Soft creamy-porcelain anime-CG skin w/ rosy blossom cushions
        "skin_base":   (0.912, 0.788, 0.735),
        "skin_pallor": (0.948, 0.858, 0.818),
        "skin_blush":  (0.895, 0.505, 0.585),
        "skin_crease": (0.735, 0.465, 0.440),
        "accessory": "silver_moon",
        "accessory_side": "left",
    },
    "yuki": {
        "label": "Yuki · Long Narrow Seiza Instep",
        "length_scale": 1.06,
        "width_scale": 0.88,
        "depth_scale": 0.95,
        "arch_lift_mm": 5.5,
        "instep_dome_mm": 4.5,
        "heel_narrow": 0.90,
        "pad_plump": 0.94,
        "vein_alpha": 0.11,
        # Sleek poised straight classical toes
        "toe_len_mm": [2.8, 1.8, 0.5, -0.8, -1.5],
        # Deep camellia-crimson lacquer gel polish
        "nail_color": (0.665, 0.090, 0.140),
        "nail_deep":  (0.425, 0.042, 0.078),
        "lunula_strength": 0.20,
        "french_tip": 0.0,
        # Refined Kyoto ivory skin w/ warm peach-camellia subsurface contours
        "skin_base":   (0.906, 0.774, 0.708),
        "skin_pallor": (0.944, 0.846, 0.794),
        "skin_blush":  (0.880, 0.448, 0.482),
        "skin_crease": (0.715, 0.435, 0.390),
        "accessory": "kumihimo_red",
        "accessory_side": "left",
    },
}


# ---------------------------------------------------------------------------
# Exact Calibrated Nail Bed Regions in Canonical Reference Millimeter Frame
# (Read directly from `canon_toes_grid.png` to 0.25mm precision!)
# Format per toe: (cx_mm, cy_mm, rx_mm, ry_mm, tilt_deg, superellipse_p)
# ---------------------------------------------------------------------------
CANONICAL_NAIL_BEDS = [
    # Toe 0 (Big toe): X=[-33.5..-15.5], Y=[97.0..108.5], natural medial tilt
    (-24.5, 102.8, 8.9, 5.7, -8.0, 3.0),
    # Toe 1 (2nd toe): X=[-7.5..+2.8], Y=[105.0..112.2]
    (-2.4, 108.6, 5.0, 3.6, -5.0, 2.8),
    # Toe 2 (3rd toe): X=[+5.0..+14.0], Y=[96.2..103.0]
    (9.5, 99.6, 4.4, 3.4, -7.0, 2.8),
    # Toe 3 (4th toe): X=[+16.0..+23.2], Y=[89.2..94.8]
    (19.6, 92.0, 3.6, 2.8, -9.0, 2.6),
    # Toe 4 (Pinky toe): X=[+26.8..+32.0], Y=[77.6..81.8]
    (29.4, 79.7, 2.6, 2.1, -12.0, 2.4),
]

# Toe lateral partition centers & MTP base Y in Canonical Reference Millimeter Frame
# (x_center_mm, x_half_span_mm, mtp_base_y_mm, tip_y_mm)
CANONICAL_TOES = [
    (-24.5, 15.6, 65.0, 115.5),  # Toe 0: Big toe
    ( -2.2,  8.4, 68.0, 116.0),  # Toe 1: 2nd toe
    ( 10.0,  6.8, 65.0, 106.5),  # Toe 2: 3rd toe
    ( 20.4,  6.0, 61.0,  97.5),  # Toe 3: 4th toe
    ( 30.6,  6.8, 54.0,  85.5),  # Toe 4: Pinky toe
]


# ---------------------------------------------------------------------------
# 2. Load, Clean, Align, Extend Calf & Decimate the Real 3D Foot Scan
# ---------------------------------------------------------------------------

def load_and_prepare_canonical_scan():
    """
    Imports `womans_foot_3d_scan.glb`, bakes world transforms cleanly, welds all 5 chunks,
    levels into exact Spa Screen Space, seamlessly extends the open ankle cuff into a
    graceful lower calf/shin, decimates to ~42k tris preserving UV0, and extracts the
    2048x2048 tangent-space normal map.
    """
    bpy.ops.import_scene.gltf(filepath=RAW_SCAN_GLB)

    # Extract original 2048x2048 normal map BEFORE deleting/replacing anything
    norm_img = None
    for img in bpy.data.images:
        if img.size[0] >= 1024 and img.size[1] >= 1024:
            norm_img = img
            break
    if norm_img is None:
        raise RuntimeError("Could not find 2048x2048 normal map in womans_foot_3d_scan.glb")

    nw, nh = norm_img.size[0], norm_img.size[1]
    pix = np.empty(nw * nh * 4, dtype=np.float32)
    norm_img.pixels.foreach_get(pix)
    raw_normal_rgb = pix.reshape((nh, nw, 4))[:, :, :3].copy()  # row 0 = bottom (V=0)
    print(f"  Loaded original scan normal map: {nw}x{nh}")

    # Bake world transforms into every mesh chunk and unparent cleanly
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in mesh_objs:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        o.data.transform(mw)

    # Delete empty parent nodes
    for o in list(bpy.data.objects):
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)

    bpy.ops.object.select_all(action="DESELECT")
    for o in mesh_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = mesh_objs[0]
    bpy.ops.object.join()
    obj = bpy.context.active_object
    obj.name = "ScanFootRight"
    mesh = obj.data

    # Weld chunk seams & inspect boundary loops
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.05)

    # Fill tiny pinhole boundary loops (< 20 edges) while leaving the 364-vert ankle cuff open
    visited = set()
    ankle_loop_edges = []
    small_holes = []
    for e in bm.edges:
        if not e.is_boundary or e in visited:
            continue
        comp = []
        stack = [e]
        visited.add(e)
        while stack:
            ce = stack.pop()
            comp.append(ce)
            for v in ce.verts:
                for ne in v.link_edges:
                    if ne.is_boundary and ne not in visited:
                        visited.add(ne)
                        stack.append(ne)
        if len(comp) > len(ankle_loop_edges):
            if ankle_loop_edges:
                small_holes.append(ankle_loop_edges)
            ankle_loop_edges = comp
        else:
            small_holes.append(comp)

    for hole_edges in small_holes:
        if len(hole_edges) <= 24:
            try:
                bmesh.ops.holes_fill(bm, edges=hole_edges, sides=len(hole_edges))
            except Exception:
                pass

    # --- EXACT SPA ORIENTATION ALIGNMENT ---
    # 1) Rotate 180 deg around Z: toes -> +Y, dorsal -> +Z, medial big toe -> -X (RIGHT foot)
    for v in bm.verts:
        v.co = Vector((-v.co.x, -v.co.y, v.co.z))

    # 2) Level sole plane so heel pad and ball pad sit in our canonical millimeter frame
    #    First apply the exact verified canonical rotation (+26.38 deg X, +8.60 deg Z, -4.23 deg Y)
    #    so CANONICAL_NAIL_BEDS and CANONICAL_TOES match scan_flat_toes_grid.png to 0.5mm!
    Rx_canon = Matrix.Rotation(math.radians(26.38), 3, "X")
    Rz_canon = Matrix.Rotation(math.radians(8.60), 3, "Z")
    Ry_canon = Matrix.Rotation(math.radians(-4.23), 3, "Y")
    M_canon = Ry_canon @ Rz_canon @ Rx_canon
    for v in bm.verts:
        v.co = M_canon @ v.co

    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    cx_c = 0.5 * (min(xs) + max(xs))
    cy_c = 0.5 * (min(ys) + max(ys))
    z0_c = min(zs)
    for v in bm.verts:
        v.co -= Vector((cx_c, cy_c, z0_c))

    # Verify sole pitch after true world-baked alignment!
    # Check heel bottom Z vs ball bottom Z to see if extra leveling is needed for flat Spa Sole View
    y_min_c = min(v.co.y for v in bm.verts)
    y_max_c = max(v.co.y for v in bm.verts)
    y_len_c = y_max_c - y_min_c
    heel_z = min(v.co.z for v in bm.verts if y_min_c + 0.06 * y_len_c <= v.co.y <= y_min_c + 0.24 * y_len_c)
    ball_z = min(v.co.z for v in bm.verts if y_min_c + 0.65 * y_len_c <= v.co.y <= y_min_c + 0.80 * y_len_c)
    print(f"  Canonical frame bbox: X=[{min(v.co.x for v in bm.verts):.1f},{max(v.co.x for v in bm.verts):.1f}] "
          f"Y=[{y_min_c:.1f},{y_max_c:.1f}] Z=[{min(v.co.z for v in bm.verts):.1f},{max(v.co.z for v in bm.verts):.1f}] "
          f"heel_z={heel_z:.1f} ball_z={ball_z:.1f}")

    # Store canonical millimeter coordinates in a float vector layer BEFORE extending calf or extra pitch!
    # That way nails and toes ALWAYS track the exact canonical scan coordinates regardless of pose!
    uv_layer = bm.loops.layers.uv.active
    if uv_layer is None:
        uv_layer = bm.loops.layers.uv.new("UVMap")

    # --- SEAMLESS LOWER-CALF / SHIN EXTENSION ---
    # Re-locate the open ankle boundary edges and walk them in cyclic order
    ankle_edges = [e for e in bm.edges if e.is_boundary]
    if len(ankle_edges) >= 20:
        # Build vertex adjacency along boundary
        adj = {}
        for e in ankle_edges:
            v0, v1 = e.verts[0], e.verts[1]
            adj.setdefault(v0, []).append(v1)
            adj.setdefault(v1, []).append(v0)
        # Walk largest cycle
        start_v = max(adj.keys(), key=lambda v: v.co.z)
        ordered = [start_v]
        prev_v = None
        cur_v = start_v
        for _ in range(len(adj) + 2):
            nbrs = [nv for nv in adj.get(cur_v, []) if nv != prev_v]
            if not nbrs:
                break
            nxt = nbrs[0]
            if nxt == start_v:
                break
            ordered.append(nxt)
            prev_v, cur_v = cur_v, nxt

        n_ring = len(ordered)
        cuff_pts = [v.co.copy() for v in ordered]
        cuff_center = sum(cuff_pts, Vector()) / n_ring

        # Compute exact ankle ring frame:
        # Find centroid of scan verts 12..26mm inside from cuff to get true outgoing shin direction!
        inner_pts = [
            v.co for v in bm.verts
            if 12.0 < (v.co - cuff_center).length < 30.0 and v.co.y > cuff_center.y - 12.0 and v.co.z < cuff_center.z
        ]
        if inner_pts:
            inner_c = sum(inner_pts, Vector()) / len(inner_pts)
            shin_dir = (cuff_center - inner_c).normalized()
        else:
            shin_dir = Vector((0.0, -0.78, 0.62)).normalized()
        # Ensure shin_dir goes cleanly toward -Y (off bottom of screen) and upward (+Z)
        if shin_dir.y > -0.35:
            shin_dir = Vector((0.0, -0.74, 0.67)).normalized()

        # Project cuff vertices onto a plane perpendicular to shin_dir to measure oval radii
        lat_ax = Vector((1.0, 0.0, 0.0))
        ant_ax = shin_dir.cross(lat_ax).normalized()
        lat_ax = ant_ax.cross(shin_dir).normalized()

        # Compute angular parameterization around cuff for smooth UV & natural calf taper
        ring_angles = []
        ring_offsets = []
        for p in cuff_pts:
            rel = p - cuff_center
            rx = rel.dot(lat_ax)
            ry = rel.dot(ant_ax)
            rs = rel.dot(shin_dir)
            th = math.atan2(ry, rx)
            ring_angles.append(th)
            ring_offsets.append((rx, ry, rs))

        # Check cyclic orientation so extruded quad normals face outward
        # Signed area in (rx, ry)
        area2 = 0.0
        for i in range(n_ring):
            x0, y0, _ = ring_offsets[i]
            x1, y1, _ = ring_offsets[(i + 1) % n_ring]
            area2 += x0 * y1 - x1 * y0
        if area2 < 0.0:
            ordered.reverse()
            ring_angles.reverse()
            ring_offsets.reverse()

        # Extrude 18 smooth rings (~135mm) curving gracefully down toward -Y so calf extends
        # smoothly past the bottom edge of BOTH Sole and Top viewports with zero gap!
        n_ext = 18
        ext_len_mm = 138.0
        prev_ring = ordered
        prev_v_uv = 0.195

        # Gentle average radii of cuff for smooth elliptical transition along the calf
        avg_rx = math.sqrt(sum(r[0] ** 2 for r in ring_offsets) / n_ring) * 1.38
        avg_ry = math.sqrt(sum(r[1] ** 2 for r in ring_offsets) / n_ring) * 1.38

        cur_center = cuff_center.copy()
        target_dir = Vector((0.0, -0.92, 0.39)).normalized()
        ext_seam_rings = []

        for step in range(1, n_ext + 1):
            t = step / float(n_ext)
            dt = ext_len_mm / float(n_ext)
            # Smoothly bend shin axis from anatomical cuff tangent toward graceful resting lower calf
            bend_w = smoothstep_s(0.0, 0.75, t)
            step_dir = shin_dir.lerp(target_dir, bend_w).normalized()
            cur_center = cur_center + step_dir * dt

            s_lat = Vector((1.0, 0.0, 0.0))
            s_ant = step_dir.cross(s_lat).normalized()
            s_lat = s_ant.cross(step_dir).normalized()

            # Graceful feminine ankle-to-calf silhouette: slender supramalleolar ankle waist
            # right above the ankle bones (t=0.15..0.42), then gently curving into the lower calf
            ankle_waist = -0.13 * math.sin(min(1.0, t * 1.45) * math.pi)
            calf_flare = 0.14 * smoothstep_s(0.42, 1.0, t)
            calf_scale_x = 1.0 + ankle_waist + calf_flare
            calf_scale_y = 1.0 + ankle_waist * 0.85 + calf_flare * 1.05
            # Flatten uneven cut-plane offset smoothly over first 4 rings
            rs_decay = math.exp(-t * 6.5)
            # Smoothly relax irregular scan cut contour toward clean oval calf cross-section
            oval_blend = smoothstep_s(0.05, 0.55, t) * 0.65

            new_ring = []
            for i in range(n_ring):
                rx0, ry0, rs0 = ring_offsets[i]
                th = ring_angles[i]
                ov_x = math.cos(th) * avg_rx
                ov_y = math.sin(th) * avg_ry
                rx = (rx0 * (1.0 - oval_blend) + ov_x * oval_blend) * calf_scale_x
                ry = (ry0 * (1.0 - oval_blend) + ov_y * oval_blend) * calf_scale_y
                # Slight natural calf belly bulge posteriorly (-ant)
                if math.sin(th) < 0.0:
                    ry += math.sin(th) * 5.0 * smoothstep_s(0.40, 1.0, t)
                pt = cur_center + s_lat * rx + s_ant * ry + step_dir * (rs0 * rs_decay)
                new_ring.append(bm.verts.new(pt))

            # Connect prev_ring -> new_ring with clean quads and UV in unused V=[0.02..0.195] strip!
            cur_v_uv = 0.195 * (1.0 - t) + 0.020 * t
            for i in range(n_ring):
                inext = (i + 1) % n_ring
                v00 = prev_ring[i]
                v10 = prev_ring[inext]
                v11 = new_ring[inext]
                v01 = new_ring[i]
                f = bm.faces.new((v00, v10, v11, v01))
                u0 = 0.03 + 0.94 * (i / float(n_ring))
                u1 = 0.03 + 0.94 * ((i + 1) / float(n_ring))
                uvs = [(u0, prev_v_uv), (u1, prev_v_uv), (u1, cur_v_uv), (u0, cur_v_uv)]
                for lp, uv_val in zip(f.loops, uvs):
                    lp[uv_layer].uv = uv_val

            if step <= 3:
                ext_seam_rings.append(new_ring)
            prev_ring = new_ring
            prev_v_uv = cur_v_uv

        # Smooth only the ankle boundary + first 3 extruded rings so the scan cut transition is invisible!
        seam_verts = list(ordered)
        for ring_v in ext_seam_rings:
            seam_verts.extend(ring_v)
        for _ in range(5):
            bmesh.ops.smooth_vert(bm, verts=seam_verts, factor=0.55, use_axis_x=True, use_axis_y=True, use_axis_z=True)

        # Cap the far off-screen calf end cleanly so the mesh is 100% closed manifold
        cap_v = bm.verts.new(cur_center)
        for i in range(n_ring):
            inext = (i + 1) % n_ring
            f = bm.faces.new((prev_ring[i], prev_ring[inext], cap_v))
            for lp in f.loops:
                lp[uv_layer].uv = (0.5, 0.015)

        print(f"  Extended seamless lower calf ({n_ring} ring verts x {n_ext} rings, {ext_len_mm:.0f}mm)")

    # Clean isolated 1-vertex photogrammetry whiskers (e.g., where big toe & 2nd toe nearly touch)
    for _ in range(2):
        moves = []
        for v in bm.verts:
            if len(v.link_edges) < 3:
                continue
            nbrs = [e.other_vert(v).co for e in v.link_edges]
            avg = sum(nbrs, Vector()) / len(nbrs)
            diff = v.co - avg
            if diff.length > 1.35:
                moves.append((v, avg))
        for v, avg in moves:
            v.co = avg

    # Soften harsh dry mid-sole compression wrinkles (~60%) for youthful, supple Anime-CG skin
    # while keeping arch curve, heel cushion, ball pad, and toe contours 100% intact!
    bm.normal_update()
    sole_wrinkle_verts = [
        v for v in bm.verts
        if -74.0 <= v.co.y <= 22.0 and v.normal.z < -0.22 and v.co.z < 52.0
    ]
    if sole_wrinkle_verts:
        for _ in range(4):
            bmesh.ops.smooth_vert(
                bm,
                verts=sole_wrinkle_verts,
                factor=0.45,
                use_axis_x=True,
                use_axis_y=True,
                use_axis_z=True,
            )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    # Decimate smoothly to ~42k tris preserving UV0 (fast in Godot 4 & compact GLBs while keeping 100% silhouette!)
    orig_polys = len(mesh.polygons)
    target_polys = 44000
    if orig_polys > target_polys:
        dec = obj.modifiers.new(name="SmartDecimate", type="DECIMATE")
        dec.decimate_type = "COLLAPSE"
        dec.ratio = target_polys / float(orig_polys)
        dec.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=dec.name)
        print(f"  Decimated scan: {orig_polys} -> {len(obj.data.polygons)} faces (verts={len(obj.data.vertices)})")

    for p in obj.data.polygons:
        p.use_smooth = True

    # Clean bottom strip of normal map (V in [0.00, 0.215]) to neutral tangent normal (0.5, 0.5, 1.0)
    # so the seamless lower calf has zero scan-atlas bleed!
    cut_row = int(nh * 0.215)
    raw_normal_rgb[:cut_row, :, 0] = 0.5
    raw_normal_rgb[:cut_row, :, 1] = 0.5
    raw_normal_rgb[:cut_row, :, 2] = 1.0

    # Also compute a clean subtle normal-map cavity map at full 2048x2048 resolution!
    # Divergence of tangent normal (dNx/dx + dNy/dy) highlights EVERY micro-wrinkle, sole fold & cuticle!
    nx_m = (raw_normal_rgb[:, :, 0] - 0.5) * 2.0
    ny_m = (raw_normal_rgb[:, :, 1] - 0.5) * 2.0
    dnx = np.roll(nx_m, -1, axis=1) - np.roll(nx_m, 1, axis=1)
    dny = np.roll(ny_m, -1, axis=0) - np.roll(ny_m, 1, axis=0)
    cavity_2k = np.clip(-(dnx + dny) * 1.45, 0.0, 1.0)
    cavity_2k[:cut_row, :] = 0.0

    # Capture canonical coordinates & normals of every vertex in the decimated base mesh
    n_v = len(obj.data.vertices)
    canon_coords = np.empty(n_v * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", canon_coords)
    canon_coords = canon_coords.reshape((n_v, 3))

    bm_n = bmesh.new()
    bm_n.from_mesh(obj.data)
    bm_n.normal_update()
    canon_norms = np.array([v.normal[:] for v in bm_n.verts], dtype=np.float32)
    bm_n.free()

    return obj, canon_coords, canon_norms, raw_normal_rgb, cavity_2k


# ---------------------------------------------------------------------------
# 3. Compute Canonical Nail-Bed Masks, Per-Toe Rig Weights & Fat-Pad Softness
# ---------------------------------------------------------------------------

def evaluate_nail_fields_mm(coords_mm: np.ndarray, norms_mm: np.ndarray):
    """
    Evaluates exact per-vertex nail mask, nail local (u,v), cuticle fold & lunula
    directly in the calibrated canonical millimeter coordinate frame (`scan_flat_toes_grid.png`).
    """
    x = coords_mm[:, 0]
    y = coords_mm[:, 1]
    nz = norms_mm[:, 2]

    # Nails only exist on the dorsal upward-facing top surface of the toes!
    dorsal_gate = smoothstep_np(0.18, 0.58, nz)

    n_v = len(coords_mm)
    nail_mask = np.zeros(n_v, dtype=np.float32)
    cuticle_mask = np.zeros(n_v, dtype=np.float32)
    nail_u = np.full(n_v, 0.5, dtype=np.float32)  # 0..1 across width
    nail_v = np.full(n_v, 0.5, dtype=np.float32)  # 0=cuticle root -> 1=free tip edge

    for (cx, cy, rx, ry, tilt_deg, p_exp) in CANONICAL_NAIL_BEDS:
        ang = math.radians(tilt_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        dx = x - cx
        dy = y - cy
        lx = (dx * ca - dy * sa) / rx
        ly = (dx * sa + dy * ca) / ry

        # Squoval superellipse SDF: slightly rounder at cuticle (ly < 0), crisper across tip (ly > 0)
        p_loc = np.where(ly < 0.0, 2.2, p_exp)
        sdf = (np.abs(lx) ** p_loc + np.abs(ly) ** p_loc) ** (1.0 / p_loc)

        # Crisp feathered nail edge (0.94..1.05) gated strictly by dorsal surface normal
        m = (1.0 - smoothstep_np(0.92, 1.06, sdf)) * dorsal_gate
        # Cuticle groove halo right around the nail boundary (especially base & sides)
        cut_ring = np.exp(-((sdf - 1.04) / 0.14) ** 2) * dorsal_gate * smoothstep_np(0.95, 0.30, ly)

        better = m > nail_mask
        nail_mask = np.maximum(nail_mask, m)
        cuticle_mask = np.maximum(cuticle_mask, cut_ring)
        nail_u = np.where(better, np.clip(0.5 + lx * 0.5, 0.0, 1.0), nail_u)
        nail_v = np.where(better, np.clip(0.5 + ly * 0.5, 0.0, 1.0), nail_v)

    return nail_mask, cuticle_mask, nail_u, nail_v


def compute_toe_rig_and_squish(coords_mm: np.ndarray, norms_mm: np.ndarray):
    """
    Computes smooth per-toe indices (0..4), smooth MTP articulation weights (0..1),
    and anatomical fat-pad squishiness (0.22..1.0) in the canonical millimeter frame.
    """
    x = coords_mm[:, 0]
    y = coords_mm[:, 1]
    z = coords_mm[:, 2]
    nz = norms_mm[:, 2]
    n_v = len(coords_mm)

    toe_idx = np.full(n_v, -1, dtype=np.int32)
    toe_w = np.zeros(n_v, dtype=np.float32)

    # Assign each vertex in the forefoot/toe zone (y > 54mm) to its nearest toe column
    best_score = np.full(n_v, 1e9, dtype=np.float32)
    for k, (tx, hw, base_y, tip_y) in enumerate(CANONICAL_TOES):
        # Normalized lateral distance from toe centerline
        dx_norm = np.abs(x - tx) / max(1.0, hw)
        # Only consider vertices reasonably near this toe's Y span
        valid = (y > base_y - 12.0) & (dx_norm < 1.35)
        score = np.where(valid, dx_norm, 1e9)
        better = score < best_score
        best_score = np.where(better, score, best_score)
        toe_idx = np.where(better, k, toe_idx)

    # Smooth longitudinal weight from MTP joint base -> toe tip (0 at base, 1 at distal half)
    for k, (tx, hw, base_y, tip_y) in enumerate(CANONICAL_TOES):
        is_k = (toe_idx == k)
        w_long = smoothstep_np(base_y - 4.0, base_y + (tip_y - base_y) * 0.58, y)
        # Keep adjacent inter-toe webbing anchored smoothly so neighboring toes never tear
        w_lat = 1.0 - smoothstep_np(0.88, 1.18, np.abs(x - tx) / max(1.0, hw)) * 0.35
        toe_w = np.where(is_k, w_long * w_lat, toe_w)

    toe_idx = np.where(toe_w > 0.015, toe_idx, -1)

    # Anatomical fat-pad squishiness (B channel):
    # Plush heel pad, ball pad, and toe pads = 0.95..1.0; bony ankle malleoli & dorsal ridge = 0.25..0.40
    is_sole = smoothstep_np(0.10, -0.45, nz)
    heel_pad = np.exp(-(((x + 4.0) / 28.0) ** 2 + ((y + 82.0) / 36.0) ** 2))
    ball_pad = np.exp(-(((x - 2.0) / 38.0) ** 2 + ((y - 46.0) / 32.0) ** 2))
    arch_pad = np.exp(-(((x + 12.0) / 24.0) ** 2 + ((y + 12.0) / 42.0) ** 2)) * 0.72
    toe_pads = smoothstep_np(64.0, 96.0, y) * 0.80
    sole_plush = np.clip(heel_pad + ball_pad + arch_pad + toe_pads, 0.0, 1.0)
    squish = 0.32 + 0.68 * is_sole * sole_plush
    # Keep calf/shin gently firm
    squish = np.where(y < -118.0, 0.35, squish)
    squish = np.clip(squish, 0.24, 1.0).astype(np.float32)

    return toe_idx, toe_w.astype(np.float32), squish


# ---------------------------------------------------------------------------
# 4. Guest-Specific Smooth Anatomical Morphs + Final Spa Normalization
# ---------------------------------------------------------------------------

def apply_guest_morphs_and_normalize(
    mesh: bpy.types.Mesh,
    canon_coords: np.ndarray,
    toe_idx: np.ndarray,
    toe_w: np.ndarray,
    spec: dict,
):
    """
    Applies smooth, low-frequency anatomical morphs in millimeter space (preserving every
    real crease, toe contour & recessed nail bed!), tilts slightly for ideal flat Sole +
    Top presentation, and scales into Godot Spa Studio units (~1.62 units foot length).
    """
    pts = canon_coords.copy()
    x = pts[:, 0]
    y = pts[:, 1]
    z = pts[:, 2]

    # 1) Individual toe length formula (e.g. Ren's longer Greek 2nd toe, Hana's Egyptian taper)
    for k, dy_mm in enumerate(spec["toe_len_mm"]):
        if abs(dy_mm) > 0.05:
            mask_k = (toe_idx == k).astype(np.float32) * toe_w
            pts[:, 1] += dy_mm * mask_k

    # 2) Medial arch lift (Hana high-arch ballet cavus vs Ren grounded flat athletic arch)
    arch_lift = spec["arch_lift_mm"]
    if abs(arch_lift) > 0.1:
        # Smooth Gaussian centered on the medial midfoot arch (X in [-40..+5], Y in [-55..+35])
        w_arch = (
            np.exp(-(((x + 18.0) / 30.0) ** 2 + ((y + 8.0) / 48.0) ** 2))
            * smoothstep_np(-105.0, -55.0, y)
            * smoothstep_np(68.0, 28.0, y)
        )
        # Lift sole arch smoothly upward (+Z); dorsal instep lifts gently less to sculpt vault
        z_bot_w = smoothstep_np(65.0, 15.0, z)
        pts[:, 2] += arch_lift * w_arch * (0.45 + 0.55 * z_bot_w)

    # 3) Dorsal instep dome (cou-de-pied arch grace for Hana / Yuki / Aoi)
    instep_dome = spec["instep_dome_mm"]
    if abs(instep_dome) > 0.1:
        w_dom = (
            np.exp(-(((x + 4.0) / 34.0) ** 2 + ((y + 16.0) / 52.0) ** 2))
            * smoothstep_np(25.0, 72.0, z)
            * smoothstep_np(-108.0, -68.0, y)
        )
        pts[:, 2] += instep_dome * w_dom

    # 4) Heel narrowness / sturdy athletic heel
    hn = spec["heel_narrow"]
    if abs(hn - 1.0) > 0.005:
        w_heel = smoothstep_np(10.0, -65.0, y) * smoothstep_np(-155.0, -100.0, y)
        pts[:, 0] *= 1.0 + (hn - 1.0) * w_heel

    # 5) Soft cushion plumpness (Aoi's plush mochi sole vs Yuki's slender sculpted profile)
    plump = spec["pad_plump"]
    if abs(plump - 1.0) > 0.01:
        w_foot = smoothstep_np(-115.0, -75.0, y)
        z_mid = 34.0
        pts[:, 2] = z_mid + (pts[:, 2] - z_mid) * (1.0 + (plump - 1.0) * 0.45 * w_foot)

    # 6) Overall per-guest foot length / width / depth proportions
    ws = spec["width_scale"]
    ls = spec["length_scale"]
    ds = spec["depth_scale"]
    # Keep calf thickness harmoniously scaled with foot width
    pts[:, 0] *= ws
    pts[:, 1] *= ls
    pts[:, 2] *= ds

    # 7) Level sole plane (-20 deg around +X) so Sole View shows full-length unforeshortened
    #    heel, arch, ball & all 5 toe pads, while Top View shows instep & all 5 nails squarely!
    Rx_spa = Matrix.Rotation(math.radians(-20.0), 3, "X")
    R_np = np.array(Rx_spa, dtype=np.float32)
    pts = pts @ R_np.T

    # 8) Scale from millimeters -> Spa Studio units (1.0 unit = 148 mm -> ~1.66 units foot length)
    scale_mm_to_spa = 1.0 / 148.0
    pts *= scale_mm_to_spa

    # Center foot (ignoring the off-screen lower calf tail!) cleanly around origin
    foot_mask = canon_coords[:, 1] > -120.0
    f_pts = pts[foot_mask]
    fx_mid = 0.5 * (float(np.min(f_pts[:, 0])) + float(np.max(f_pts[:, 0])))
    fy_min = float(np.min(f_pts[:, 1]))
    fy_max = float(np.max(f_pts[:, 1]))
    fy_mid = 0.5 * (fy_min + fy_max)
    fz_min = float(np.min(f_pts[:, 2]))
    fz_max = float(np.max(f_pts[:, 2]))
    fz_mid = 0.5 * (fz_min + fz_max)

    pts[:, 0] -= fx_mid
    pts[:, 1] -= fy_mid
    pts[:, 2] -= fz_mid

    # Write final positions back to mesh
    mesh.vertices.foreach_set("co", pts.ravel())
    mesh.update()

    # Measure ankle cross-section in Spa coordinates for snugly polar-fitted 3D anklets!
    # Pick band cleanly above ankle malleoli & heel bulge (canonical y in [-142..-108], z > 52mm)
    ankle_band = (
        (canon_coords[:, 1] >= -142.0)
        & (canon_coords[:, 1] <= -108.0)
        & (canon_coords[:, 2] >= 52.0)
    )
    a_pts = pts[ankle_band]
    if len(a_pts) < 40:
        a_pts = pts[canon_coords[:, 1] < -110.0]
    ankle_center = Vector(np.mean(a_pts, axis=0).tolist())

    # Estimate shin axis from two bands along the lower ankle/calf
    band_low = pts[(canon_coords[:, 1] >= -130.0) & (canon_coords[:, 1] <= -108.0) & (canon_coords[:, 2] >= 46.0)]
    band_high = pts[(canon_coords[:, 1] >= -168.0) & (canon_coords[:, 1] <= -138.0)]
    if len(band_low) > 20 and len(band_high) > 20:
        shin_axis = (Vector(np.mean(band_high, axis=0).tolist()) - Vector(np.mean(band_low, axis=0).tolist())).normalized()
    else:
        shin_axis = Vector((0.0, -0.88, 0.47)).normalized()

    lat_axis = Vector((1.0, 0.0, 0.0))
    ant_axis = shin_axis.cross(lat_axis).normalized()
    lat_axis = ant_axis.cross(shin_axis).normalized()

    # Measure exact polar radius around ankle_center (64 angular bins) for zero-clipping anklet fit!
    n_p = 64
    polar_r = np.zeros(n_p, dtype=np.float32)
    rel_all = pts - np.array(ankle_center[:], dtype=np.float32)
    s_proj = rel_all @ np.array(shin_axis[:], dtype=np.float32)
    near_ring = np.abs(s_proj) < 0.055
    r_pts = rel_all[near_ring]
    lx_p = r_pts @ np.array(lat_axis[:], dtype=np.float32)
    ly_p = r_pts @ np.array(ant_axis[:], dtype=np.float32)
    angs = np.mod(np.arctan2(ly_p, lx_p), math.tau)
    rads = np.sqrt(lx_p * lx_p + ly_p * ly_p)
    for bi in range(n_p):
        a0 = (bi / n_p) * math.tau
        a1 = ((bi + 1) / n_p) * math.tau
        in_b = rads[(angs >= a0) & (angs < a1)]
        if len(in_b) > 0:
            polar_r[bi] = float(np.percentile(in_b, 82))
    # Fill any empty bin & smooth cyclically
    nonzero = polar_r[polar_r > 0.01]
    fallback_r = float(np.median(nonzero)) if len(nonzero) > 0 else 0.20
    polar_r = np.where(polar_r > 0.01, polar_r, fallback_r)
    for _ in range(3):
        polar_r = 0.25 * np.roll(polar_r, -1) + 0.50 * polar_r + 0.25 * np.roll(polar_r, 1)

    sculpt_info = {
        "spa_coords": pts,
        "foot_min_y": fy_min - fy_mid,
        "foot_max_y": fy_max - fy_mid,
        "ankle_center": ankle_center,
        "shin_axis": shin_axis,
        "ant_axis": ant_axis,
        "lat_axis": lat_axis,
        "ankle_polar_r": polar_r.tolist(),
    }
    return sculpt_info


# ---------------------------------------------------------------------------
# 5. Write UV2 (`UVMap_Spa` for Oil/Warmth Painting) & COLOR_0 (`ToeRigCol`)
# ---------------------------------------------------------------------------

def assign_spa_uv2_and_vertex_colors(
    mesh: bpy.types.Mesh,
    spa_coords: np.ndarray,
    foot_min_y: float,
    foot_max_y: float,
    toe_idx: np.ndarray,
    toe_w: np.ndarray,
    squish: np.ndarray,
):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.verts.ensure_lookup_table()

    # Ensure UV0 stays active ("UVMap") and add UV1 ("UVMap_Spa" -> Godot UV2!)
    uv_spa = bm.loops.layers.uv.get("UVMap_Spa")
    if uv_spa is None:
        uv_spa = bm.loops.layers.uv.new("UVMap_Spa")

    # Compute foot width bounds for normalized Spa UV2
    xs = spa_coords[:, 0]
    half_w = max(0.22, 0.5 * (float(np.max(xs)) - float(np.min(xs))))
    y_span = max(0.5, foot_max_y - foot_min_y)

    for f in bm.faces:
        # Decide Sole (left half U in [0.02..0.475]) vs Top (right half U in [0.525..0.98])
        is_sole = f.normal.z < 0.0
        for lp in f.loops:
            v = lp.vert
            lu = max(0.0, min(1.0, (v.co.x / (half_w * 2.0)) + 0.5))
            # foot_frac_y: 0 at toes (foot_max_y), 1 at heel (foot_min_y); in Godot Image row 0 = top (v_uv = 1.0)!
            frac_from_toes = max(0.0, min(1.0, (foot_max_y - v.co.y) / y_span))
            # Godot UV.y = 0 at top of Image (toes -> v_img=0.008), 1 at bottom -> in Blender UV v = 1 - v_img!
            v_img = 0.008 + frac_from_toes * 0.852
            v_blender = 1.0 - v_img
            u_val = (0.475 - lu * 0.455) if is_sole else (0.525 + lu * 0.455)
            lp[uv_spa].uv = (u_val, v_blender)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    # Keep UV0 ("UVMap") as the active render UV!
    if "UVMap" in mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers["UVMap"]
        mesh.uv_layers["UVMap"].active_render = True

    # Write COLOR_0 (`ToeRigCol`): R=(toeIdx+1)/5, G=toe_weight, B=fat_pad_squishiness
    if "ToeRigCol" in mesh.color_attributes:
        mesh.color_attributes.remove(mesh.color_attributes["ToeRigCol"])
    col_attr = mesh.color_attributes.new(name="ToeRigCol", type="BYTE_COLOR", domain="CORNER")
    n_loops = len(mesh.loops)
    loop_v = np.empty(n_loops, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", loop_v)
    rgba = np.ones((n_loops, 4), dtype=np.float32)
    rgba[:, 0] = np.clip((toe_idx[loop_v] + 1.0) / 5.0, 0.0, 1.0)
    rgba[:, 1] = np.clip(toe_w[loop_v], 0.0, 1.0)
    rgba[:, 2] = np.clip(squish[loop_v], 0.22, 1.0)
    rgba[:, 3] = 1.0
    col_attr.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# 6. 2048x2048 Direct-on-Scan PBR Skin + Embedded Sculpted Gel Nail Baker
# ---------------------------------------------------------------------------

def compute_scan_ao(mesh: bpy.types.Mesh):
    """Fast 16-ray BVH ambient occlusion per vertex for crisp inter-toe & arch depth."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.verts.ensure_lookup_table()
    bvh = BVHTree.FromBMesh(bm)

    n_v = len(bm.verts)
    cos = [v.co.copy() for v in bm.verts]
    nrms = [v.normal.copy() for v in bm.verts]
    bm.free()

    n_rays = 16
    local_dirs = []
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n_rays):
        zh = (i + 0.5) / n_rays
        rh = math.sqrt(max(0.0, 1.0 - zh * zh))
        phi = i * golden_angle
        local_dirs.append(Vector((rh * math.cos(phi), rh * math.sin(phi), zh)))

    ao = np.ones(n_v, dtype=np.float32)
    max_dist = 0.14
    for vi in range(n_v):
        nrm = nrms[vi]
        if nrm.length_squared < 1e-8:
            continue
        origin = cos[vi] + nrm * 0.0020
        up_ref = Vector((0.0, 1.0, 0.0)) if abs(nrm.y) < 0.9 else Vector((1.0, 0.0, 0.0))
        t1 = nrm.cross(up_ref).normalized()
        t2 = nrm.cross(t1).normalized()
        occ = 0.0
        w_sum = 0.0
        for ld in local_dirs:
            rd = t1 * ld.x + t2 * ld.y + nrm * ld.z
            hit_loc, _, _, hit_dist = bvh.ray_cast(origin, rd, max_dist)
            w = ld.z
            w_sum += w
            if hit_loc is not None:
                occ += w * (1.0 - (hit_dist / max_dist) ** 0.72)
        ao[vi] = max(0.16, 1.0 - (occ / max(1e-5, w_sum)) * 0.92)
    return ao


def splat_triangles_to_uv(mesh: bpy.types.Mesh, channels: np.ndarray, tex_size: int = 1024) -> np.ndarray:
    """
    Fast vectorized triangle/quad UV splatting with edge dilation onto `UVMap` (UV0).
    Samples vertices + dense barycentric interior points per triangle so 1024x1024 has zero gaps.
    """
    uv_layer = mesh.uv_layers["UVMap"].data
    n_loops = len(mesh.loops)
    loop_v = np.empty(n_loops, dtype=np.int32)
    loop_uv = np.empty(n_loops * 2, dtype=np.float32)
    mesh.loops.foreach_get("vertex_index", loop_v)
    uv_layer.foreach_get("uv", loop_uv)
    loop_uv = loop_uv.reshape((n_loops, 2))

    pts_uv = [loop_uv]
    pts_val = [channels[loop_v]]

    poly_starts = np.empty(len(mesh.polygons), dtype=np.int32)
    poly_totals = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get("loop_start", poly_starts)
    mesh.polygons.foreach_get("loop_total", poly_totals)

    t_starts = poly_starts[poly_totals == 3]
    if len(t_starts) > 0:
        uv0, uv1, uv2 = loop_uv[t_starts], loop_uv[t_starts + 1], loop_uv[t_starts + 2]
        c0, c1, c2 = channels[loop_v[t_starts]], channels[loop_v[t_starts + 1]], channels[loop_v[t_starts + 2]]
        # 10 interior barycentric samples per triangle for rock-solid coverage!
        barys = [
            (0.333, 0.333, 0.334),
            (0.5, 0.5, 0.0), (0.5, 0.0, 0.5), (0.0, 0.5, 0.5),
            (0.65, 0.175, 0.175), (0.175, 0.65, 0.175), (0.175, 0.175, 0.65),
            (0.45, 0.45, 0.10), (0.45, 0.10, 0.45), (0.10, 0.45, 0.45),
        ]
        for w0, w1, w2 in barys:
            pts_uv.append(w0 * uv0 + w1 * uv1 + w2 * uv2)
            pts_val.append(w0 * c0 + w1 * c1 + w2 * c2)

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
    for _ in range(18):
        bf = box_blur_2d(cur_f * cur_m)
        bm_w = box_blur_2d(cur_m)
        nxt = np.where(bm_w > 1e-5, bf / np.maximum(1e-5, bm_w), cur_f)
        cur_f = np.where(cur_m > 0.5, cur_f, nxt)
        cur_m = np.clip(bm_w * 3.0, 0.0, 1.0)
    return cur_f


def bake_2k_scan_textures(
    client_id: str,
    spec: dict,
    mesh: bpy.types.Mesh,
    canon_coords: np.ndarray,
    canon_norms: np.ndarray,
    nail_mask_v: np.ndarray,
    cuticle_mask_v: np.ndarray,
    nail_u_v: np.ndarray,
    nail_v_v: np.ndarray,
    ao_v: np.ndarray,
    raw_normal_rgb: np.ndarray,
    cavity_2k: np.ndarray,
):
    """
    Bakes 2048x2048 Albedo (with embedded sculpted gel nail polish, lunula, cuticle depth,
    real capillary blush, raycast AO & normal-map micro-crease cavity) + 2048x2048 Roughness/NailMask
    + preserves the 2048x2048 photogrammetry Normal Map!
    """
    channels = np.stack([
        ao_v,
        canon_coords[:, 0],  # mm
        canon_coords[:, 1],  # mm
        canon_coords[:, 2],  # mm
        canon_norms[:, 2],   # dorsal (+1) vs plantar (-1)
        nail_mask_v,
        cuticle_mask_v,
        nail_u_v,
        nail_v_v,
    ], axis=1).astype(np.float32)

    # Splat at 1024x1024 then smoothly upsample to 2048x2048 to pair 1:1 with the 2K scan normal map!
    b1k = splat_triangles_to_uv(mesh, channels, tex_size=1024)
    baked = np.repeat(np.repeat(b1k, 2, axis=0), 2, axis=1)
    # 1-pass bilinear smoothing after 2x upsample
    p_b = np.pad(baked, ((1, 1), (1, 1), (0, 0)), mode="edge")
    baked = (p_b[:, :-2] + 2.0 * p_b[:, 1:-1] + p_b[:, 2:]) * 0.25
    baked = (baked[:-2, :] + 2.0 * baked[1:-1, :] + baked[2:, :]) * 0.25

    ao_map = np.clip(baked[:, :, 0], 0.18, 1.0)
    xmm = baked[:, :, 1]
    ymm = baked[:, :, 2]
    zmm = baked[:, :, 3]
    nz = baked[:, :, 4]

    # --- RAZOR-SHARP 2048x2048 PER-PIXEL ANALYTICAL NAIL BED MASKING (ZERO JAGGED EDGES!) ---
    dorsal_gate_2k = smoothstep_np(0.22, 0.56, nz)
    nail_m = np.zeros_like(xmm, dtype=np.float32)
    cut_m = np.zeros_like(xmm, dtype=np.float32)
    nu = np.full_like(xmm, 0.5, dtype=np.float32)
    nv = np.full_like(xmm, 0.5, dtype=np.float32)

    for (cx, cy, rx, ry, tilt_deg, p_exp) in CANONICAL_NAIL_BEDS:
        ang = math.radians(tilt_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        dx = xmm - cx
        dy = ymm - cy
        lx = (dx * ca - dy * sa) / rx
        ly = (dx * sa + dy * ca) / ry
        p_loc = np.where(ly < 0.0, 2.2, p_exp)
        sdf = (np.abs(lx) ** p_loc + np.abs(ly) ** p_loc) ** (1.0 / p_loc)
        # Ultra-clean salon-manicured anti-aliased edge at full 2048x2048 resolution!
        m = (1.0 - smoothstep_np(0.955, 1.015, sdf)) * dorsal_gate_2k
        cut_ring = np.exp(-((sdf - 1.035) / 0.11) ** 2) * dorsal_gate_2k * smoothstep_np(0.92, 0.25, ly)
        better = m > nail_m
        nail_m = np.maximum(nail_m, m)
        cut_m = np.maximum(cut_m, cut_ring)
        nu = np.where(better, np.clip(0.5 + lx * 0.5, 0.0, 1.0), nu)
        nv = np.where(better, np.clip(0.5 + ly * 0.5, 0.0, 1.0), nv)

    w_plantar = smoothstep_np(0.10, -0.48, nz) * smoothstep_np(58.0, 12.0, zmm)
    w_dorsal = smoothstep_np(-0.08, 0.48, nz)
    w_calf = smoothstep_np(-112.0, -138.0, ymm)

    # Soften harsh dry mid-sole compression wrinkles (~64%) while preserving delicate youthful creases!
    w_midsole_wrinkle = (
        w_plantar
        * smoothstep_np(-86.0, -56.0, ymm)
        * smoothstep_np(34.0, 8.0, ymm)
    )

    def gauss_mm(cx, cy, sx, sy):
        return np.exp(-0.5 * (((xmm - cx) / sx) ** 2 + ((ymm - cy) / sy) ** 2))

    # Subtle micro skin grain (continuous in 3D mm coordinates -> zero UV seam!)
    def snoise(a, b):
        ia, ib = np.floor(a), np.floor(b)
        fa, fb = a - ia, b - ib
        ua, ub = fa * fa * (3.0 - 2.0 * fa), fb * fb * (3.0 - 2.0 * fb)
        def h(p, q):
            s = np.sin(p * 127.1 + q * 311.7) * 43758.5453
            return s - np.floor(s)
        return (h(ia, ib) * (1 - ua) + h(ia + 1, ib) * ua) * (1 - ub) + (
            h(ia, ib + 1) * (1 - ua) + h(ia + 1, ib + 1) * ua
        ) * ub

    n_low = snoise(xmm * 0.055 + 1.3, ymm * 0.055 + 2.7) - 0.5
    n_med = snoise(xmm * 0.18, ymm * 0.18) - 0.5
    n_fine = snoise(xmm * 0.85 + 4.1, ymm * 0.85 + 7.3) - 0.5
    micro = n_med * 0.52 + n_fine * 0.48

    # Rich Anime-CG multi-tone capillary blush (rosy heel rim, metatarsal ball, toe pads, dorsal knuckles & cuticles!)
    sole_blush = w_plantar * (
        0.70 * gauss_mm(-4.0, -82.0, 26.0, 30.0)
        + 0.66 * gauss_mm(-18.0, 44.0, 25.0, 26.0)
        + 0.58 * gauss_mm(18.0, 36.0, 24.0, 24.0)
        + 0.36 * gauss_mm(28.0, -14.0, 16.0, 52.0)
        + 0.74 * gauss_mm(0.0, 96.0, 44.0, 26.0)
    )
    dorsal_blush = (
        0.42 * w_dorsal * gauss_mm(0.0, 94.0, 42.0, 24.0)
        + 0.24 * w_dorsal * gauss_mm(0.0, 62.0, 38.0, 16.0)
        + 0.38 * cut_m
        + 0.24 * gauss_mm(-28.0, -76.0, 14.0, 16.0) * smoothstep_np(22.0, 62.0, zmm)
        + 0.22 * gauss_mm(26.0, -82.0, 14.0, 16.0) * smoothstep_np(22.0, 62.0, zmm)
    )
    blush = np.clip((sole_blush + dorsal_blush) * (1.0 - w_calf * 0.82), 0.0, 0.78)

    # Luminous creamy-peach relief on medial arch vault & dorsal tendon crest
    arch_pallor = 0.44 * w_plantar * gauss_mm(-18.0, -12.0, 22.0, 36.0)
    dorsal_pallor = 0.20 * w_dorsal * gauss_mm(-2.0, -6.0, 26.0, 54.0)
    pallor = np.clip(arch_pallor + dorsal_pallor, 0.0, 0.48)

    # Subtle natural cylindrical shin edge warmth so lower calves feel sculpted & three-dimensional
    shin_edge = w_calf * smoothstep_np(14.0, 34.0, np.abs(xmm)) * 0.22

    # Suppress scan-cut edge cavity/AO right across the ankle-to-calf seam AND soften harsh mid-sole dry wrinkles!
    seam_clear = smoothstep_np(-68.0, -96.0, ymm) * smoothstep_np(38.0, 64.0, zmm)
    ao_clean = ao_map * (1.0 - seam_clear) + 1.0 * seam_clear
    cav_clean = cavity_2k * (1.0 - seam_clear) * (1.0 - w_midsole_wrinkle * 0.65)

    # Warm peach-coral subsurface shadows (inter-toe valleys, gentle arch contours & cuticle rim)
    crease_depth = np.clip((1.0 - ao_clean) * 0.68 + cav_clean * 0.34 + cut_m * 0.26 + shin_edge, 0.0, 0.74)

    sr, sg, sb = spec["skin_base"]
    pr, pg, pb = spec["skin_pallor"]
    br, bg, bb = spec["skin_blush"]
    cr, cg, cb = spec["skin_crease"]

    r = sr * (1.0 - pallor) + pr * pallor
    g = sg * (1.0 - pallor) + pg * pallor
    b = sb * (1.0 - pallor) + pb * pallor

    # Organic low-frequency dermal warmth variation (breaks up uniform silicone/wax look!)
    r = np.clip(r + n_low * 0.022, 0.0, 1.0)
    g = np.clip(g + n_low * 0.014, 0.0, 1.0)
    b = np.clip(b + n_low * 0.008, 0.0, 1.0)

    r = r * (1.0 - blush * 0.56) + br * (blush * 0.56)
    g = g * (1.0 - blush * 0.56) + bg * (blush * 0.56)
    b = b * (1.0 - blush * 0.56) + bb * (blush * 0.56)

    # Subtle translucent dorsal veins for Yuki / Hana
    va = spec["vein_alpha"]
    if va > 0.01:
        vx1 = -10.0 + 5.5 * np.sin(ymm * 0.045)
        vx2 = 10.0 - 4.5 * np.cos(ymm * 0.040)
        v_zone = w_dorsal * gauss_mm(0.0, -10.0, 26.0, 46.0) * (1.0 - w_calf)
        vein = (np.exp(-((xmm - vx1) / 1.8) ** 2) + 0.75 * np.exp(-((xmm - vx2) / 1.6) ** 2)) * v_zone
        vm = np.clip(vein * va, 0.0, 0.16)
        r = r * (1.0 - vm) + 0.46 * vm
        g = g * (1.0 - vm) + 0.58 * vm
        b = b * (1.0 - vm) + 0.72 * vm

    # Apply warm subsurface crease shading (peach-coral hemoglobin glow, never dull grey!)
    r = r * (1.0 - crease_depth * 0.46) + cr * (crease_depth * 0.46)
    g = g * (1.0 - crease_depth * 0.46) + cg * (crease_depth * 0.46)
    b = b * (1.0 - crease_depth * 0.46) + cb * (crease_depth * 0.46)

    r = np.clip(r + micro * 0.012, 0.0, 1.0)
    g = np.clip(g + micro * 0.010, 0.0, 1.0)
    b = np.clip(b + micro * 0.008, 0.0, 1.0)

    # --- PAINT RAZOR-SHARP 2K MANICURED GEL TOENAILS DIRECTLY ONTO THE SCULPTED NAIL BEDS ---
    nc_r, nc_g, nc_b = spec["nail_color"]
    nd_r, nd_g, nd_b = spec["nail_deep"]

    edge_curve = np.clip(np.abs(nu - 0.5) * 2.0, 0.0, 1.0) ** 2.0
    root_depth = (1.0 - smoothstep_np(0.0, 0.34, nv)) * 0.52 + edge_curve * 0.36
    nr = nc_r * (1.0 - root_depth) + nd_r * root_depth
    ng = nc_g * (1.0 - root_depth) + nd_g * root_depth
    nb = nc_b * (1.0 - root_depth) + nd_b * root_depth

    lun_d = ((nu - 0.5) / 0.34) ** 2 + ((nv - 0.06) / 0.20) ** 2
    lun = (1.0 - smoothstep_np(0.55, 1.05, lun_d)) * spec["lunula_strength"]
    nr = nr * (1.0 - lun * 0.52) + 0.99 * (lun * 0.52)
    ng = ng * (1.0 - lun * 0.52) + 0.96 * (lun * 0.52)
    nb = nb * (1.0 - lun * 0.52) + 0.95 * (lun * 0.52)

    ft = spec["french_tip"]
    if ft > 0.01:
        tip_curve = 0.78 - 0.06 * ((nu - 0.5) * 2.0) ** 2
        tip_m = smoothstep_np(tip_curve - 0.05, tip_curve + 0.06, nv) * ft
        nr = nr * (1.0 - tip_m) + 0.995 * tip_m
        ng = ng * (1.0 - tip_m) + 0.965 * tip_m
        nb = nb * (1.0 - tip_m) + 0.975 * tip_m

    r = r * (1.0 - nail_m) + nr * nail_m
    g = g * (1.0 - nail_m) + ng * nail_m
    b = b * (1.0 - nail_m) + nb * nail_m

    base_rgb = np.stack([np.clip(r, 0.0, 1.0), np.clip(g, 0.0, 1.0), np.clip(b, 0.0, 1.0)], axis=-1)
    base_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_base.png")
    write_png_rgb(base_path, (base_rgb * 255.0).astype(np.uint8))

    # --- 2048x2048 ROUGHNESS MAP (0.38..0.52 silky Anime-CG satin skin vs 0.05 mirror-gloss gel nails!) ---
    skin_rough = np.clip(0.42 + 0.06 * w_plantar + 0.04 * cav_clean - 0.03 * pallor + micro * 0.025, 0.36, 0.56)
    rough_val = skin_rough * (1.0 - nail_m) + 0.05 * nail_m
    rough_rgb = np.stack([rough_val, rough_val, rough_val], axis=-1)
    rough_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_rough.png")
    write_png_rgb(rough_path, (np.clip(rough_rgb, 0.0, 1.0) * 255.0).astype(np.uint8))

    # --- 2048x2048 SOFT ANIME-CG NORMAL MAP ---
    # Soften harsh dry mid-sole compression wrinkles (~62%) + self-level glossy gel nail plates (~72%)
    # while keeping crisp natural toe creases, arch contours, dorsal tendons & cuticle borders!
    n_out = raw_normal_rgb.copy()
    flat_n = np.array([0.5, 0.5, 1.0], dtype=np.float32)[None, None, :]
    soften_amt = np.clip(
        np.maximum(nail_m * 0.72, w_midsole_wrinkle * 0.62),
        0.0,
        0.78,
    )[:, :, None]
    # Also gently smooth out harsh micro-noise overall by 18% for youthful Anime-CG skin silkiness
    soften_amt = np.clip(soften_amt + 0.18 * (1.0 - nail_m)[:, :, None], 0.0, 0.80)
    n_out = n_out * (1.0 - soften_amt) + flat_n * soften_amt
    norm_path = os.path.join(TEX_CACHE_DIR, f"{client_id}_skin_normal.png")
    write_png_rgb(norm_path, (np.clip(n_out, 0.0, 1.0) * 255.0).astype(np.uint8))

    img_base = bpy.data.images.load(base_path, check_existing=False)
    img_base.colorspace_settings.name = "sRGB"
    img_base.pack()

    img_rough = bpy.data.images.load(rough_path, check_existing=False)
    img_rough.colorspace_settings.name = "Non-Color"
    img_rough.pack()

    img_norm = bpy.data.images.load(norm_path, check_existing=False)
    img_norm.colorspace_settings.name = "Non-Color"
    img_norm.pack()

    return img_base, img_rough, img_norm


# ---------------------------------------------------------------------------
# 7. Polar-Fitted 3D Anklets & Materials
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

    def skin_pt(th: float, radial_off: float, shin_off: float):
        rad_dir = (lat_axis * math.cos(th) + ant_axis * math.sin(th)).normalized()
        r = sample_r(th) + radial_off
        return center + rad_dir * r + shin_axis * shin_off, rad_dir

    if kind == "ribbon_pink":
        for idx_wrap, (wrap_off, tilt_s) in enumerate([(0.020, 0.016), (-0.020, -0.018)]):
            n_seg = 64
            band_half_w = 0.016
            thick = 0.0038
            r_off = 0.0055 + idx_wrap * 0.0048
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
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.013, matrix=Matrix.Translation(knot_p))
        for side_s in (-1.0, 1.0):
            n_loop = 24
            bw = 0.010
            l_rings = []
            for il in range(n_loop):
                t = il / (n_loop - 1)
                ang = t * math.pi
                p = (
                    knot_p
                    + out_k * (0.042 * math.sin(ang))
                    + shin_axis * (side_s * (0.036 * math.sin(ang) + 0.008 * (1.0 - math.cos(ang))))
                    + tang_k * (0.014 * math.sin(2.0 * ang))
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
        r_strand = 0.0078 if kind == "cord_orange" else 0.0070
        for s_idx in range(3):
            phase = s_idx * (math.tau / 3.0)
            rings = []
            for i in range(n_seg):
                th = (i / n_seg) * math.tau
                braid_a = th * 20.0 + phase
                c_p, out_dir = skin_pt(th, 0.0075 + math.cos(braid_a) * r_strand * 0.48, math.sin(braid_a) * r_strand * 0.70)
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
            drape = -0.015 * max(0.0, math.sin(th))
            p, _ = skin_pt(th, 0.0065, drape)
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.0074, matrix=Matrix.Translation(p))
        charm_c, out_n = skin_pt(math.pi * 0.5, 0.014, -0.032)
        n_arc = 18
        moon_rings = []
        for ia in range(n_arc):
            t = ia / (n_arc - 1)
            theta = math.radians(-115.0 + 230.0 * t)
            taper = max(0.14, math.sin(t * math.pi) ** 0.72)
            arc_p = charm_c + lat_axis * (math.sin(theta) * 0.024) - shin_axis * (math.cos(theta) * 0.024)
            r_m = 0.0082 * taper
            r_thick = 0.0044 * taper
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


def create_skin_material(client_id: str, img_base, img_rough, img_norm):
    mat = bpy.data.materials.new(name=f"SkinMat_{client_id}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.36
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = 0.28
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.018
    if "Subsurface Radius" in bsdf.inputs:
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.36, 0.26)

    t_base = nt.nodes.new("ShaderNodeTexImage")
    t_base.image = img_base
    t_rough = nt.nodes.new("ShaderNodeTexImage")
    t_rough.image = img_rough
    t_norm = nt.nodes.new("ShaderNodeTexImage")
    t_norm.image = img_norm
    n_map = nt.nodes.new("ShaderNodeNormalMap")
    n_map.inputs["Strength"].default_value = 0.68

    nt.links.new(t_base.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(t_rough.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(t_norm.outputs["Color"], n_map.inputs["Color"])
    nt.links.new(n_map.outputs["Normal"], bsdf.inputs["Normal"])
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
        bsdf.inputs["Roughness"].default_value = 0.62
    elif kind == "silver_moon":
        bsdf.inputs["Base Color"].default_value = (0.90, 0.92, 0.96, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.95
        bsdf.inputs["Roughness"].default_value = 0.14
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


def render_preview_sheet(client_id: str, left_root, right_root):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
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
    bg.inputs["Color"].default_value = (0.74, 0.70, 0.66, 1.0)
    bg.inputs["Strength"].default_value = 0.50

    def add_light(name, loc, energy, color, size=2.6):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        lobj.location = loc
        lobj.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lobj)

    add_light("KeySun", (2.4, 1.6, 3.8), 200, (1.0, 0.95, 0.88), 2.8)
    add_light("FillWarm", (-2.5, -0.5, 2.8), 100, (1.0, 0.91, 0.93), 3.4)
    add_light("RimBack", (0.0, 2.8, 1.5), 90, (1.0, 0.97, 0.90), 2.2)

    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    # 1. Top / Dorsal View
    left_root.location = (-0.44, 0.0, 0.0)
    left_root.rotation_euler = (0.0, 0.0, 0.0)
    right_root.location = (0.44, 0.0, 0.0)
    right_root.rotation_euler = (0.0, 0.0, 0.0)
    cam.location = (0.0, 0.05, 3.75)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.render.filepath = os.path.join(SCRATCH_DIR, f"scan_{client_id}_top.png")
    bpy.ops.render.render(write_still=True)

    # 2. Sole / Plantar View
    left_root.location = (0.44, 0.0, 0.0)
    left_root.rotation_euler = (0.0, math.pi, 0.0)
    right_root.location = (-0.44, 0.0, 0.0)
    right_root.rotation_euler = (0.0, math.pi, 0.0)
    scene.render.filepath = os.path.join(SCRATCH_DIR, f"scan_{client_id}_sole.png")
    bpy.ops.render.render(write_still=True)

    # 3. Close-up of Right Foot Toes & Recessed Gel Nails
    for ch in left_root.children:
        ch.hide_render = True
    right_root.location = (0.0, 0.0, 0.0)
    right_root.rotation_euler = (0.0, 0.0, 0.0)
    cam.location = (0.0, 0.52, 1.45)
    cam.rotation_euler = (Vector((0.0, 0.55, 0.0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = os.path.join(SCRATCH_DIR, f"scan_{client_id}_toes_close.png")
    bpy.ops.render.render(write_still=True)
    for ch in left_root.children:
        ch.hide_render = False


def build_and_export_client(client_id: str, spec: dict, render_preview: bool = True):
    clear_scene()
    print(f"\n=== Building Photogrammetry Scan 3D Feet: {spec['label']} ({client_id}) ===")

    r_skin, canon_coords, canon_norms, raw_normal_rgb, cavity_2k = load_and_prepare_canonical_scan()
    r_skin.name = f"FootSkin_{client_id}_right"

    nail_mask_v, cuticle_mask_v, nail_u_v, nail_v_v = evaluate_nail_fields_mm(canon_coords, canon_norms)
    toe_idx, toe_w, squish = compute_toe_rig_and_squish(canon_coords, canon_norms)

    sculpt_info = apply_guest_morphs_and_normalize(r_skin.data, canon_coords, toe_idx, toe_w, spec)
    assign_spa_uv2_and_vertex_colors(
        r_skin.data,
        sculpt_info["spa_coords"],
        sculpt_info["foot_min_y"],
        sculpt_info["foot_max_y"],
        toe_idx,
        toe_w,
        squish,
    )

    ao_v = compute_scan_ao(r_skin.data)
    img_base, img_rough, img_norm = bake_2k_scan_textures(
        client_id,
        spec,
        r_skin.data,
        canon_coords,
        canon_norms,
        nail_mask_v,
        cuticle_mask_v,
        nail_u_v,
        nail_v_v,
        ao_v,
        raw_normal_rgb,
        cavity_2k,
    )

    skin_mat = create_skin_material(client_id, img_base, img_rough, img_norm)
    r_skin.data.materials.clear()
    r_skin.data.materials.append(skin_mat)

    anklet = build_3d_anklet(spec["accessory"], sculpt_info)
    acc_mat = create_accessory_material(spec["accessory"])
    anklet.data.materials.append(acc_mat)

    l_skin = mirror_object_x(r_skin, f"FootSkin_{client_id}_left")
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
    l_skin.parent = left_root
    if spec["accessory_side"] == "left":
        anklet_final.parent = left_root
    else:
        anklet_final.parent = right_root

    out_glb = os.path.join(OUT_MODELS_DIR, f"feet-{client_id}.glb")
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(
        filepath=out_glb,
        export_format="GLB",
        use_selection=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
        export_attributes=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=92,
        export_yup=True,
    )
    size_kb = os.path.getsize(out_glb) / 1024.0
    print(f"  Exported {out_glb} ({size_kb:.1f} KB, verts={len(r_skin.data.vertices)}, faces={len(r_skin.data.polygons)})")

    if render_preview:
        render_preview_sheet(client_id, left_root, right_root)

    pts = sculpt_info["spa_coords"]
    return {
        "client": client_id,
        "label": spec["label"],
        "source": "Photogrammetry 3D Woman Foot Scan + Seamless Calf + 2K Normal & Embedded Gel Nails",
        "verts_per_foot": len(r_skin.data.vertices),
        "faces_per_foot": len(r_skin.data.polygons),
        "glb_kb": round(size_kb, 1),
        "bounds": {
            "min_x": round(float(np.min(pts[:, 0])), 4),
            "max_x": round(float(np.max(pts[:, 0])), 4),
            "min_y": round(float(np.min(pts[:, 1])), 4),
            "max_y": round(float(np.max(pts[:, 1])), 4),
            "min_z": round(float(np.min(pts[:, 2])), 4),
            "max_z": round(float(np.max(pts[:, 2])), 4),
            "foot_min_y": round(float(sculpt_info["foot_min_y"]), 4),
            "foot_max_y": round(float(sculpt_info["foot_max_y"]), 4),
        },
    }


def main():
    argv = sys.argv
    args = argv[argv.index("--") + 1 :] if "--" in argv else []
    render_preview = "--no-render" not in args
    targets = [a for a in args if a in FOOT_SPECS]
    if not targets:
        targets = list(FOOT_SPECS.keys())

    meta_path = os.path.join(OUT_MODELS_DIR, "feet_metadata.json")
    metadata = {}
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r") as f:
                metadata = json.load(f)
        except Exception:
            metadata = {}

    for cid in targets:
        metadata[cid] = build_and_export_client(cid, FOOT_SPECS[cid], render_preview=render_preview)

    with open(meta_path, "w") as f:
        json.dump(metadata, f, indent=2)
    print("\n=== All requested Photogrammetry Scan 3D feet built! ===")


if __name__ == "__main__":
    main()
