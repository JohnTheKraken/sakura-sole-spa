class_name Foot3DStage
extends Node3D

## Godot 4.8 Forward+ 3D Foot Spa Parlor Stage
## Loads CC0 MakeHuman/MPFB2 Blender GLB pairs, applies real sss_mode_skin Subsurface Scattering,
## live 256x256 oil clearcoat & warmth painting, GPU soft-tissue press indentation,
## real-time 5-toe 3D articulation, 3D trimesh raycast hit-testing, and shadow-receiving spa backdrop.

const SKIN_SHADER := preload("res://shaders/skin_sss.gdshader")
const NAIL_SHADER := preload("res://shaders/nail_gel.gdshader")

var camera: Camera3D
var env_node: WorldEnvironment
var key_light: DirectionalLight3D
var fill_light: DirectionalLight3D
var rim_light: DirectionalLight3D
var backdrop_mesh: MeshInstance3D
var backdrop_mat: StandardMaterial3D
var contact_shadows: Dictionary = {}  # "left" | "right" -> MeshInstance3D

var _tex_cushion: Texture2D
var _tex_hinoki: Texture2D

var _client_cache: Dictionary = {}  # client_id -> bundle dict
var active_client_id: String = ""
var active_client: Dictionary = {}

# Pose & camera state
var view_mode: String = "sole"  # "sole" | "top"
var focus_mode: String = "both" # "both" | "left" | "right"
var tilt_enabled: bool = false
var _current_tilt: float = 0.0
var _time: float = 0.0
var _stage_id: String = "soak"
var _wetness: float = 0.0
var _tickle_twitch: float = 0.0

func _ready() -> void:
	_tex_cushion = load("res://assets/art/spa-cushion.jpg")
	_tex_hinoki = load("res://assets/art/hinoki-tub.jpg")
	_build_studio_scene()

func _create_kyoto_studio_sky() -> Sky:
	# Synthesize a warm Kyoto shoji-screen studio HDRI panorama (128x64 RGBF) so Forward+ IBL
	# gives silky window-light reflections across curved skin, tendons, and mirror-gloss gel nails!
	var w := 128
	var h := 64
	var img := Image.create(w, h, false, Image.FORMAT_RGBF)
	for py in range(h):
		var v := (float(py) + 0.5) / float(h)
		var theta := v * PI  # 0=zenith (+Y), PI=nadir (-Y)
		var sy := cos(theta)
		var sr := sin(theta)
		for px in range(w):
			var u := (float(px) + 0.5) / float(w)
			var phi := (u - 0.5) * TAU
			var d := Vector3(sr * sin(phi), sy, sr * cos(phi)).normalized()
			# Warm cedar & shoji studio base ambient
			var col := Color(0.24, 0.19, 0.16)
			# Upper-right sunlit Kyoto shoji screen softbox (rich silky IBL reflections without overexposing!)
			var key_dir := Vector3(0.42, 0.45, 0.78).normalized()
			var key_w := pow(maxf(0.0, d.dot(key_dir)), 5.5)
			col += Color(1.32, 1.12, 0.94) * key_w
			# Left sakura-cream silk reflector fill
			var fill_dir := Vector3(-0.68, 0.12, 0.72).normalized()
			var fill_w := pow(maxf(0.0, d.dot(fill_dir)), 3.2)
			col += Color(0.54, 0.44, 0.47) * fill_w
			# Overhead warm paper-lantern rim strip
			var rim_dir := Vector3(0.0, 0.86, 0.50).normalized()
			var rim_w := pow(maxf(0.0, d.dot(rim_dir)), 7.0)
			col += Color(0.75, 0.66, 0.56) * rim_w
			# Warm linen/tatami floor bounce below
			var floor_w := maxf(0.0, -d.y) * 0.35
			col += Color(0.32, 0.23, 0.17) * floor_w
			img.set_pixel(px, py, col)
	var pan_tex := ImageTexture.create_from_image(img)
	var sky_mat := PanoramaSkyMaterial.new()
	sky_mat.panorama = pan_tex
	var sky := Sky.new()
	sky.sky_material = sky_mat
	sky.radiance_size = Sky.RADIANCE_SIZE_128
	return sky

func _create_contact_shadow_tex() -> ImageTexture:
	var sz := 128
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	for py in range(sz):
		var dy := (float(py) + 0.5) / float(sz) * 2.0 - 1.0
		for px in range(sz):
			var dx := (float(px) + 0.5) / float(sz) * 2.0 - 1.0
			# Soft warm anatomical footprint/heel contact shadow oval (strongest under heel/ankle!)
			var d_main := (dx * dx) / 0.52 + ((dy - 0.08) * (dy - 0.08)) / 0.86
			var d_heel := (dx * dx) / 0.36 + ((dy - 0.42) * (dy - 0.42)) / 0.44
			var a1 := exp(-d_main * 2.3) * 0.30
			var a2 := exp(-d_heel * 3.0) * 0.32
			var a := clampf(a1 + a2, 0.0, 0.50)
			# Warm deep cedar-linen umbra shadow (never cold black!)
			img.set_pixel(px, py, Color(0.20, 0.12, 0.08, a))
	return ImageTexture.create_from_image(img)

func _build_studio_scene() -> void:
	# ---- Camera3D framed squarely onto the Kyoto foot ottoman ----
	camera = Camera3D.new()
	camera.name = "SpaCamera"
	camera.fov = 26.0
	camera.near = 0.1
	camera.far = 30.0
	camera.look_at_from_position(Vector3(0.0, 0.0, 4.95), Vector3.ZERO, Vector3.UP)
	add_child(camera)

	# ---- Forward+ WorldEnvironment (Kyoto Studio IBL HDRI + ACES Filmic + SSAO) ----
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.24, 0.16, 0.12)
	env.sky = _create_kyoto_studio_sky()
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_sky_contribution = 0.85
	env.ambient_light_energy = 0.28
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 0.72
	env.ssao_enabled = true
	env.ssao_radius = 0.18
	env.ssao_intensity = 1.25
	env.glow_enabled = false
	env_node = WorldEnvironment.new()
	env_node.environment = env
	add_child(env_node)

	# ---- Grounded Kyoto Shoji-Window 3-Point Studio Lighting (Tight Natural Soft Shadows!) ----
	key_light = DirectionalLight3D.new()
	key_light.name = "KeySun"
	key_light.light_color = Color(1.0, 0.94, 0.87)
	key_light.light_energy = 0.66
	key_light.shadow_enabled = true
	key_light.shadow_bias = 0.015
	key_light.shadow_normal_bias = 1.2
	key_light.shadow_blur = 4.6
	key_light.directional_shadow_max_distance = 14.0
	# Front-upper-right angle keeps real shadows tucked snugly right behind the feet instead of detached!
	key_light.look_at_from_position(Vector3(1.15, 1.35, 3.65), Vector3.ZERO, Vector3.UP)
	add_child(key_light)

	fill_light = DirectionalLight3D.new()
	fill_light.name = "FillSakura"
	fill_light.light_color = Color(1.0, 0.84, 0.87)
	fill_light.light_energy = 0.18
	fill_light.shadow_enabled = false
	fill_light.look_at_from_position(Vector3(-2.4, -0.5, 2.5), Vector3.ZERO, Vector3.UP)
	add_child(fill_light)

	rim_light = DirectionalLight3D.new()
	rim_light.name = "RimLantern"
	rim_light.light_color = Color(1.0, 0.95, 0.85)
	rim_light.light_energy = 0.16
	rim_light.shadow_enabled = false
	rim_light.look_at_from_position(Vector3(-0.3, 2.7, 1.3), Vector3.ZERO, Vector3.UP)
	add_child(rim_light)

	# ---- Grounded Shadow-Receiving Kyoto Spa Backdrop Plane (Linen Ottoman / Hinoki Tub) ----
	backdrop_mesh = MeshInstance3D.new()
	backdrop_mesh.name = "SpaBackdrop"
	var q := QuadMesh.new()
	q.size = Vector2(5.45, 3.28)
	backdrop_mesh.mesh = q
	backdrop_mesh.position = Vector3(0.0, 0.0, -0.92)
	backdrop_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	backdrop_mat = StandardMaterial3D.new()
	backdrop_mat.albedo_texture = _tex_cushion
	backdrop_mat.albedo_color = Color(0.88, 0.84, 0.80)
	backdrop_mat.roughness = 0.96
	backdrop_mat.metallic = 0.0
	backdrop_mat.shading_mode = BaseMaterial3D.SHADING_MODE_PER_PIXEL
	backdrop_mesh.material_override = backdrop_mat
	add_child(backdrop_mesh)

	# ---- Soft Grounded Contact-Shadow Cushion Decals Right Under Each Resting Foot & Heel ----
	var cs_tex := _create_contact_shadow_tex()
	for side_key in ["left", "right"]:
		var cs_mi := MeshInstance3D.new()
		cs_mi.name = "ContactShadow_%s" % side_key
		var cq := QuadMesh.new()
		cq.size = Vector2(0.82, 1.88)
		cs_mi.mesh = cq
		cs_mi.position = Vector3(-0.46 if side_key == "left" else 0.46, -0.10, -0.89)
		cs_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var cmat := StandardMaterial3D.new()
		cmat.albedo_texture = cs_tex
		cmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		cmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		cmat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		cs_mi.material_override = cmat
		add_child(cs_mi)
		contact_shadows[side_key] = cs_mi

func set_stage_visuals(stage_id: String, wetness: float) -> void:
	_stage_id = stage_id
	_wetness = wetness
	if backdrop_mat:
		backdrop_mat.albedo_texture = _tex_hinoki if stage_id == "soak" else _tex_cushion
	if key_light:
		key_light.light_energy = 0.62 if stage_id == "soak" else 0.68

func load_client(client_dict: Dictionary) -> void:
	var cid: String = client_dict["id"]
	active_client = client_dict
	active_client_id = cid

	for k in _client_cache.keys():
		var b: Dictionary = _client_cache[k]
		b["root"].visible = (k == cid)
		_set_bundle_colliders_enabled(b, k == cid)

	if _client_cache.has(cid):
		_reset_dynamic_maps(_client_cache[cid])
		return

	var model_path: String = client_dict["model"]
	var packed: PackedScene = load(model_path) as PackedScene
	if packed == null:
		push_error("Foot3DStage: failed to load GLB: %s" % model_path)
		return

	var inst := packed.instantiate()
	var root := Node3D.new()
	root.name = "ClientFeet_%s" % cid
	add_child(root)

	var left_node := inst.get_node_or_null("LeftFoot")
	var right_node := inst.get_node_or_null("RightFoot")
	if left_node == null or right_node == null:
		push_error("Foot3DStage: LeftFoot/RightFoot missing in %s" % model_path)
		inst.queue_free()
		return

	inst.remove_child(left_node)
	inst.remove_child(right_node)
	left_node.owner = null
	right_node.owner = null
	inst.queue_free()

	var left_rig := _setup_foot_rig("left", left_node, cid)
	var right_rig := _setup_foot_rig("right", right_node, cid)
	root.add_child(left_rig["pivot"])
	root.add_child(right_rig["pivot"])

	var bundle := {
		"client_id": cid,
		"root": root,
		"left": left_rig,
		"right": right_rig,
	}
	_client_cache[cid] = bundle
	_reset_dynamic_maps(bundle)

func _set_bundle_colliders_enabled(bundle: Dictionary, enabled: bool) -> void:
	for side_key in ["left", "right"]:
		var rig: Dictionary = bundle[side_key]
		var col: CollisionShape3D = rig.get("collider_shape")
		if col:
			col.disabled = not enabled

func _setup_foot_rig(side: String, foot_node: Node3D, _cid: String) -> Dictionary:
	var pivot := Node3D.new()
	pivot.name = "Pivot_%s" % side
	var normalizer := Node3D.new()
	normalizer.name = "Norm_%s" % side
	pivot.add_child(normalizer)

	# Rotate Blender/glTF Y-up (-Z forward) back to Spa Screen Space (+Y toes up, +Z dorsal out)
	foot_node.position = Vector3.ZERO
	foot_node.rotation = Vector3(PI * 0.5, 0.0, 0.0)
	foot_node.scale = Vector3.ONE
	normalizer.add_child(foot_node)

	var oil_img := Image.create(256, 256, false, Image.FORMAT_L8)
	oil_img.fill(Color(0.0, 0.0, 0.0))
	var oil_tex := ImageTexture.create_from_image(oil_img)

	var warmth_img := Image.create(256, 256, false, Image.FORMAT_RGB8)
	warmth_img.fill(Color(0.0, 0.0, 0.0))
	var warmth_tex := ImageTexture.create_from_image(warmth_img)

	var skin_mi: MeshInstance3D = null
	var nails_mi: MeshInstance3D = null
	var skin_mat: ShaderMaterial = null
	var nail_mat: ShaderMaterial = null

	var stack: Array[Node] = [foot_node]
	while stack.size() > 0:
		var n: Node = stack.pop_back()
		for c in n.get_children():
			stack.append(c)
		if n is MeshInstance3D:
			var mi := n as MeshInstance3D
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
			if mi.name.begins_with("FootSkin_"):
				skin_mi = mi
				var src_mat := _get_surface_standard_mat(mi)
				skin_mat = ShaderMaterial.new()
				skin_mat.shader = SKIN_SHADER
				if src_mat:
					if src_mat.albedo_texture:
						skin_mat.set_shader_parameter("albedo_tex", src_mat.albedo_texture)
					if src_mat.roughness_texture:
						skin_mat.set_shader_parameter("roughness_tex", src_mat.roughness_texture)
					if src_mat.normal_texture:
						skin_mat.set_shader_parameter("normal_tex", src_mat.normal_texture)
				skin_mat.set_shader_parameter("oil_map", oil_tex)
				skin_mat.set_shader_parameter("warmth_map", warmth_tex)
				mi.material_override = skin_mat
			elif mi.name.begins_with("FootNails_"):
				nails_mi = mi
				var src_nmat := _get_surface_standard_mat(mi)
				nail_mat = ShaderMaterial.new()
				nail_mat.shader = NAIL_SHADER
				if src_nmat and src_nmat.albedo_texture:
					nail_mat.set_shader_parameter("albedo_tex", src_nmat.albedo_texture)
				mi.material_override = nail_mat

	# Compute anatomical foot-to-ankle framing bounds (ignoring extra off-screen lower-calf skirt!)
	var aabb := skin_mi.mesh.get_aabb() if (skin_mi and skin_mi.mesh) else AABB(Vector3(-0.3, -0.2, -0.9), Vector3(0.6, 0.4, 2.0))
	# After Rx(+90 deg): screen Y = -mesh_z, screen Z = +mesh_y!
	var max_spa_y := -aabb.position.z
	var min_spa_y_all := -(aabb.position.z + aabb.size.z)
	var framing_min_y := maxf(min_spa_y_all, -max_spa_y * 1.18)
	var framing_center_y := 0.5 * (max_spa_y + framing_min_y)
	var framing_height := maxf(0.5, max_spa_y - framing_min_y)
	foot_node.position = Vector3(0.0, -framing_center_y, -0.02)

	# Compute exact MTP base pivots & rest tips for all 5 MakeHuman toes directly from mesh vertices!
	var toe_pivots: Array[Vector3] = []
	var toe_tips_local: Array[Vector3] = []
	var toe_centers_spa: Array[Vector3] = []
	_extract_makehuman_toe_landmarks(skin_mi, toe_pivots, toe_tips_local, toe_centers_spa)

	if skin_mat:
		skin_mat.set_shader_parameter("toe_pivots", toe_pivots)
		skin_mat.set_shader_parameter("toe_stretch", [Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO])
	if nail_mat:
		nail_mat.set_shader_parameter("toe_pivots", toe_pivots)
		nail_mat.set_shader_parameter("toe_stretch", [Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO])

	# Build trimesh StaticBody3D right on the skin mesh for pixel-accurate 3D mouse raycasting!
	var body := StaticBody3D.new()
	body.name = "HitBody_%s" % side
	body.collision_layer = 1
	body.collision_mask = 0
	body.set_meta("foot_side", side)
	var col_shape := CollisionShape3D.new()
	if skin_mi and skin_mi.mesh:
		col_shape.shape = skin_mi.mesh.create_trimesh_shape()
	body.add_child(col_shape)
	if skin_mi:
		skin_mi.add_child(body)

	return {
		"side": side,
		"pivot": pivot,
		"normalizer": normalizer,
		"foot_node": foot_node,
		"skin_mi": skin_mi,
		"nails_mi": nails_mi,
		"skin_mat": skin_mat,
		"nail_mat": nail_mat,
		"collider_shape": col_shape,
		"framing_height": framing_height,
		"framing_center_y": framing_center_y,
		"framing_min_y": framing_min_y,
		"framing_max_y": max_spa_y,
		"half_width_x": maxf(0.24, aabb.size.x * 0.5),
		"toe_pivots": toe_pivots,
		"toe_tips_local": toe_tips_local,
		"toe_centers_spa": toe_centers_spa,
		"toe_stretch": [Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO],
		"oil_img": oil_img,
		"oil_tex": oil_tex,
		"warmth_img": warmth_img,
		"warmth_tex": warmth_tex,
		"oil_dirty": false,
		"warmth_dirty": false,
		"current_flip_y": PI,
		"current_pos": Vector3.ZERO,
		"current_scale": 1.0,
		"current_press": 0.0,
		"current_hit_local": Vector3.ZERO,
		"initialized": false,
	}

func _get_surface_standard_mat(mi: MeshInstance3D) -> StandardMaterial3D:
	if mi.mesh and mi.mesh.get_surface_count() > 0:
		var m := mi.mesh.surface_get_material(0)
		if m is StandardMaterial3D:
			return m as StandardMaterial3D
	return null

func _extract_makehuman_toe_landmarks(
	skin_mi: MeshInstance3D,
	out_pivots: Array[Vector3],
	out_tips: Array[Vector3],
	out_centers_spa: Array[Vector3],
) -> void:
	out_pivots.clear()
	out_tips.clear()
	out_centers_spa.clear()
	for _k in range(5):
		out_pivots.append(Vector3(0.0, 0.0, -0.55))
		out_tips.append(Vector3(0.0, 0.0, -0.82))
		out_centers_spa.append(Vector3(0.0, 0.72, 0.0))

	if skin_mi == null or skin_mi.mesh == null or skin_mi.mesh.get_surface_count() == 0:
		return

	var arrs := skin_mi.mesh.surface_get_arrays(0)
	var verts: PackedVector3Array = arrs[Mesh.ARRAY_VERTEX]
	var cols: PackedColorArray = arrs[Mesh.ARRAY_COLOR]
	if cols.size() != verts.size():
		return

	var p_sum: Array[Vector3] = [Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO]
	var p_cnt: Array[int] = [0, 0, 0, 0, 0]
	var c_sum: Array[Vector3] = [Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3.ZERO]
	var c_cnt: Array[int] = [0, 0, 0, 0, 0]
	var best_z: Array[float] = [999.0, 999.0, 999.0, 999.0, 999.0]

	for i in range(verts.size()):
		var col := cols[i]
		var tk := int(round(col.r * 5.0)) - 1
		var tw := col.g
		if tk >= 0 and tk < 5:
			var v := verts[i]
			if tw > 0.04 and tw < 0.34:
				p_sum[tk] += v
				p_cnt[tk] += 1
			if tw > 0.35:
				c_sum[tk] += v
				c_cnt[tk] += 1
				if v.z < best_z[tk]:
					best_z[tk] = v.z
					out_tips[tk] = v

	for k in range(5):
		if p_cnt[k] > 0:
			out_pivots[k] = p_sum[k] / float(p_cnt[k])
		if c_cnt[k] > 0:
			var avg := c_sum[k] / float(c_cnt[k])
			# Convert glTF local (x, y, z) to Spa coordinates (x, -z, y)
			out_centers_spa[k] = Vector3(avg.x, -avg.z, avg.y)

func _reset_dynamic_maps(bundle: Dictionary) -> void:
	for side_key in ["left", "right"]:
		var rig: Dictionary = bundle[side_key]
		rig["oil_img"].fill(Color(0.0, 0.0, 0.0))
		rig["warmth_img"].fill(Color(0.0, 0.0, 0.0))
		rig["oil_tex"].update(rig["oil_img"])
		rig["warmth_tex"].update(rig["warmth_img"])

func clear_dynamic_maps() -> void:
	if _client_cache.has(active_client_id):
		_reset_dynamic_maps(_client_cache[active_client_id])

func paint_surface_stamp(side: String, lx: float, ly: float, view: String, kind: String, radius_norm: float, alpha: float) -> void:
	if not _client_cache.has(active_client_id):
		return
	var rig: Dictionary = _client_cache[active_client_id][side]
	# Match Blender UV layout: u in [0.02..0.475] for sole, [0.525..0.98] for top; v in [0.008..0.860] in Godot top-down image!
	var lu := clampf(lx + 0.5, 0.0, 1.0)
	var foot_frac_y := clampf((ly + 1.0) * 0.5, 0.0, 1.0)
	var u := (0.475 - lu * 0.455) if view == "sole" else (0.525 + lu * 0.455)
	# Godot Image row 0 = top (UV v=1 -> toes!), so ly=-1 (toes) -> py near 0!
	var v_img := 0.008 + foot_frac_y * 0.852
	var cx := int(u * 255.0)
	var cy := int(v_img * 255.0)
	var rad := maxi(7, int(radius_norm * 72.0))

	if kind == "oil":
		var img: Image = rig["oil_img"]
		var x0 := maxi(0, cx - rad)
		var x1 := mini(255, cx + rad)
		var y0 := maxi(0, cy - rad)
		var y1 := mini(255, cy + rad)
		var inv_r := 1.0 / float(rad)
		for py in range(y0, y1 + 1):
			var dy := float(py - cy) * inv_r
			for px in range(x0, x1 + 1):
				var dx := float(px - cx) * inv_r
				var d2 := dx * dx + dy * dy
				if d2 >= 1.0:
					continue
				var falloff := (1.0 - d2) * (1.0 - d2) * alpha
				var cur := img.get_pixel(px, py).r
				var nxt := minf(1.0, cur + falloff * 0.55)
				img.set_pixel(px, py, Color(nxt, nxt, nxt))
		rig["oil_dirty"] = true
	else:
		var img: Image = rig["warmth_img"]
		var col := Color(1.0, 0.48, 0.28) if kind == "stone" else Color(0.96, 0.34, 0.44)
		var x0 := maxi(0, cx - rad)
		var x1 := mini(255, cx + rad)
		var y0 := maxi(0, cy - rad)
		var y1 := mini(255, cy + rad)
		var inv_r := 1.0 / float(rad)
		for py in range(y0, y1 + 1):
			var dy := float(py - cy) * inv_r
			for px in range(x0, x1 + 1):
				var dx := float(px - cx) * inv_r
				var d2 := dx * dx + dy * dy
				if d2 >= 1.0:
					continue
				var f := (1.0 - d2) * (1.0 - d2) * alpha * 0.42
				var cur := img.get_pixel(px, py)
				img.set_pixel(px, py, Color(
					minf(1.0, cur.r + col.r * f),
					minf(1.0, cur.g + col.g * f),
					minf(1.0, cur.b + col.b * f),
				))
		rig["warmth_dirty"] = true

func raycast_pointer(viewport_pos: Vector2) -> Dictionary:
	## Returns {hit: bool, foot: String, local_mesh_pos: Vector3, lx: float, ly: float, zone: String, world_pos: Vector3}
	if camera == null or not _client_cache.has(active_client_id):
		return {"hit": false}
	var origin := camera.project_ray_origin(viewport_pos)
	var dir := camera.project_ray_normal(viewport_pos)
	var space := get_world_3d().direct_space_state
	if space == null:
		return {"hit": false}

	var q := PhysicsRayQueryParameters3D.create(origin, origin + dir * 20.0, 1)
	var res := space.intersect_ray(q)
	if res.is_empty():
		return {"hit": false}

	var col_obj: Object = res["collider"]
	if not (col_obj is StaticBody3D) or not col_obj.has_meta("foot_side"):
		return {"hit": false}

	var side: String = str(col_obj.get_meta("foot_side"))
	var rig: Dictionary = _client_cache[active_client_id][side]
	var skin_mi: MeshInstance3D = rig["skin_mi"]
	var world_pos: Vector3 = res["position"]
	var local_mesh: Vector3 = skin_mi.to_local(world_pos)

	# Convert glTF local mesh pos -> normalized anatomy (lx in [-0.5..0.5], ly in [-1..+1] where -1=toe tip, +1=ankle!)
	var spa_x := local_mesh.x
	var spa_y := -local_mesh.z
	var medial_sign := 1.0 if side == "right" else -1.0
	var lx := clampf((spa_x * medial_sign) / maxf(0.15, float(rig["half_width_x"]) * 2.0), -0.5, 0.5)
	var f_min: float = rig["framing_min_y"]
	var f_max: float = rig["framing_max_y"]
	var frac_from_top := clampf((f_max - spa_y) / maxf(0.2, f_max - f_min), 0.0, 1.0)
	var ly := frac_from_top * 2.0 - 1.0

	var zone := _classify_zone(lx, ly, view_mode == "top")
	return {
		"hit": true,
		"foot": side,
		"local_mesh_pos": local_mesh,
		"world_pos": world_pos,
		"lx": lx,
		"ly": ly,
		"zone": zone,
	}

func _classify_zone(lx: float, ly: float, is_top: bool) -> String:
	if ly < -0.52:
		return "toes"
	if is_top and ly > -0.25 and ly < 0.58:
		return "instep"
	if ly >= 0.30:
		return "heel"
	if ly <= -0.18:
		return "ball"
	if lx < 0.04:
		return "arch"
	return "outer_edge"

func project_foot_local_to_screen(side: String, lx: float, ly: float, view: String) -> Vector2:
	if camera == null or not _client_cache.has(active_client_id):
		return Vector2(-1000, -1000)
	var rig: Dictionary = _client_cache[active_client_id][side]
	var pivot: Node3D = rig["pivot"]
	if not pivot.visible:
		return Vector2(-1000, -1000)
	var skin_mi: MeshInstance3D = rig["skin_mi"]
	var medial_sign := 1.0 if side == "right" else -1.0
	var spa_x := lx * float(rig["half_width_x"]) * 2.0 * medial_sign
	var f_min: float = rig["framing_min_y"]
	var f_max: float = rig["framing_max_y"]
	var frac := (ly + 1.0) * 0.5
	var spa_y := lerpf(f_max, f_min, frac)
	var spa_z := 0.14 if view == "top" else -0.12
	var local_mesh := Vector3(spa_x, spa_z, -spa_y)
	var world_p := skin_mi.to_global(local_mesh)
	return camera.unproject_position(world_p)

func project_toe_to_screen(side: String, toe_idx: int) -> Vector2:
	if camera == null or not _client_cache.has(active_client_id):
		return Vector2(-1000, -1000)
	var rig: Dictionary = _client_cache[active_client_id][side]
	var pivot: Node3D = rig["pivot"]
	if not pivot.visible or toe_idx < 0 or toe_idx >= 5:
		return Vector2(-1000, -1000)
	var skin_mi: MeshInstance3D = rig["skin_mi"]
	var tip_local: Vector3 = rig["toe_tips_local"][toe_idx]
	var piv_local: Vector3 = rig["toe_pivots"][toe_idx]
	var mid_local := piv_local.lerp(tip_local, 0.72)
	return camera.unproject_position(skin_mi.to_global(mid_local))

func update_stage(
	delta: float,
	pointer_uv: Vector2,
	pointer_down: bool,
	hit_info: Dictionary,
	pressure: float,
	tickle_twitch: float,
	toe_joints: Array[Dictionary],
	active_toe_id: String,
) -> void:
	_time += delta
	_tickle_twitch = tickle_twitch
	if not _client_cache.has(active_client_id):
		return

	var bundle: Dictionary = _client_cache[active_client_id]
	var target_tilt := 0.28 if tilt_enabled else 0.0
	_current_tilt = lerpf(_current_tilt, target_tilt, minf(1.0, delta * 8.0))
	var parallax_y := (pointer_uv.x - 0.5) * 0.14 if tilt_enabled else 0.0

	var target_flip_y := PI if view_mode == "sole" else 0.0
	var splay: float = float(active_client.get("outward_splay", 0.03))
	var gap: float = float(active_client.get("stance_gap", 0.48))

	# In Sole view: client's RIGHT foot is on viewer's LEFT; in Top view: client's LEFT foot is on viewer's LEFT
	var left_viewer_side := "right" if view_mode == "sole" else "left"

	for side_key: String in ["left", "right"]:
		var rig: Dictionary = bundle[side_key]
		var pivot: Node3D = rig["pivot"]
		var is_vis: bool = (focus_mode == "both" or focus_mode == side_key)
		pivot.visible = is_vis
		var cs_node: MeshInstance3D = contact_shadows.get(side_key)
		if cs_node:
			cs_node.visible = is_vis
		var col: CollisionShape3D = rig["collider_shape"]
		if col:
			col.disabled = not is_vis
		if not is_vis:
			continue

		var is_viewer_left: bool = (side_key == left_viewer_side)
		var pair_mode: float = 1.0 if focus_mode == "both" else 0.0
		var target_x := 0.0 if focus_mode != "both" else (-gap if is_viewer_left else gap)
		var target_scale := 1.15 if focus_mode != "both" else 0.94
		var breath_y := sin(_time * 1.55 + (0.0 if side_key == "left" else 0.85)) * 0.007
		# Natural relaxed resting asymmetry (eliminates stiff "twin-clone" mirror uncanny effect!)
		var asym_y := (0.022 if side_key == "left" else -0.020) * pair_mode
		var target_pos := Vector3(target_x, -0.05 + asym_y + breath_y, 0.0)
		var base_splay := splay + (0.024 if side_key == "left" else 0.012) * pair_mode
		var asym_yaw := (0.052 if is_viewer_left else -0.038) * pair_mode
		var asym_pitch := (0.018 if side_key == "left" else -0.014) * pair_mode
		var target_rot_z := (base_splay if is_viewer_left else -base_splay) + (sin(_time * 36.0) * 0.030 * tickle_twitch if tickle_twitch > 0.01 else 0.0)

		if not rig["initialized"]:
			rig["current_flip_y"] = target_flip_y
			rig["current_pos"] = target_pos
			rig["current_scale"] = target_scale
			rig["initialized"] = true
		else:
			var sm := minf(1.0, delta * 10.5)
			rig["current_flip_y"] = lerpf(float(rig["current_flip_y"]), target_flip_y, sm)
			rig["current_pos"] = (rig["current_pos"] as Vector3).lerp(target_pos, sm)
			rig["current_scale"] = lerpf(float(rig["current_scale"]), target_scale, sm)

		pivot.position = rig["current_pos"]
		pivot.scale = Vector3.ONE * float(rig["current_scale"])
		pivot.rotation_order = EULER_ORDER_XZY
		pivot.rotation = Vector3(-_current_tilt + asym_pitch, float(rig["current_flip_y"]) + parallax_y + asym_yaw, target_rot_z)

		# Keep soft grounded contact-shadow cushion decal tucked snugly directly behind the resting foot & heel
		if cs_node:
			var p_cur: Vector3 = rig["current_pos"]
			cs_node.position = Vector3(p_cur.x * 1.10 - 0.05, p_cur.y - 0.06, -0.89)
			cs_node.rotation = Vector3(0.0, 0.0, target_rot_z * 0.65)
			cs_node.scale = Vector3.ONE * (float(rig["current_scale"]) * 1.06)

		# Update GPU soft-tissue press indentation!
		var is_hit_this: bool = pointer_down and hit_info.get("hit", false) and hit_info.get("foot", "") == side_key
		var target_press := (0.020 + (pressure - 1.0) * 0.013) if is_hit_this else 0.0
		var p_rate := 18.0 if is_hit_this else 9.0
		rig["current_press"] = lerpf(float(rig["current_press"]), target_press, minf(1.0, delta * p_rate))
		if is_hit_this:
			rig["current_hit_local"] = (rig["current_hit_local"] as Vector3).lerp(hit_info["local_mesh_pos"], minf(1.0, delta * 24.0))

		# Update 5-toe 3D articulation (organic resting toe cascade + stretch + tickle curl + breathing!)
		var reflex_curl := 0.0
		if is_hit_this and float(hit_info.get("ly", 0.0)) > -0.35 and float(hit_info.get("ly", 0.0)) < 0.35 and view_mode == "sole":
			reflex_curl = 0.08 * minf(1.3, pressure * 0.35)

		var rest_toe_curls: PackedFloat32Array = PackedFloat32Array([-0.022, 0.008, 0.028, 0.048, 0.068]) if side_key == "right" else PackedFloat32Array([-0.010, 0.018, 0.038, 0.056, 0.075])
		var stretch_arr: Array = rig["toe_stretch"]
		var toe_sm := minf(1.0, delta * 15.0)
		for k in range(5):
			var target_sx := 0.0
			var target_sy := 0.0
			for tj in toe_joints:
				if tj["foot"] == side_key and int(tj["toe_index"]) == k:
					target_sx = float(tj["offset_x"]) * (0.14 if side_key == "right" else -0.14)
					target_sy = -float(tj["offset_y"]) * 0.20
					break
			var breath_curl := sin(_time * 1.45 + float(k) * 0.42 + (0.0 if side_key == "right" else 1.2)) * 0.015
			var tickle_curl := tickle_twitch * (0.17 + 0.09 * sin(_time * 32.0 + float(k) * 1.35)) if tickle_twitch > 0.005 else 0.0
			var pull_uncurl := -maxf(0.0, target_sy) * 1.35
			var target_curl := rest_toe_curls[k] + breath_curl + tickle_curl + reflex_curl + pull_uncurl
			var cur_v: Vector3 = stretch_arr[k]
			stretch_arr[k] = cur_v.lerp(Vector3(target_sx, target_sy, target_curl), toe_sm)

		var skin_mat: ShaderMaterial = rig["skin_mat"]
		if skin_mat:
			skin_mat.set_shader_parameter("hit_local", rig["current_hit_local"])
			skin_mat.set_shader_parameter("press_depth", float(rig["current_press"]))
			skin_mat.set_shader_parameter("press_radius", 0.17 + (pressure - 1.0) * 0.022)
			skin_mat.set_shader_parameter("toe_stretch", stretch_arr)
		var nail_mat: ShaderMaterial = rig["nail_mat"]
		if nail_mat:
			nail_mat.set_shader_parameter("toe_stretch", stretch_arr)

		# Upload painted Oil / Warmth maps only when dirtied!
		if rig["oil_dirty"]:
			rig["oil_tex"].update(rig["oil_img"])
			rig["oil_dirty"] = false
		if rig["warmth_dirty"]:
			rig["warmth_tex"].update(rig["warmth_img"])
			rig["warmth_dirty"] = false
