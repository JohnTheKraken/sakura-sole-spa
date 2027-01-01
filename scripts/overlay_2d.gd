class_name SpaOverlay2D
extends Control

## Crisp 2D tactile overlay rendered over the 3D SubViewport:
## Therapist Sense knots, breath-synced Ashitsubo meridian points, toe-stretch guides,
## ankle side badges, floating sakura petals/steam/sparkles, and custom spa tool cursor.

var stage_3d: Foot3DStage
var view_mode: String = "sole"
var stage_id: String = "soak"
var tool_id: String = "soak_hand"
var show_sense: bool = false
var breath_phase: float = 0.0
var pointer_pos: Vector2 = Vector2(-200, -200)
var pointer_in_area: bool = false
var pointer_down: bool = false
var pressure: float = 2.5

var knots: Array[Dictionary] = []
var reflex_points: Array[Dictionary] = []
var toes: Array[Dictionary] = []
var active_toe_id: String = ""
var particles: Array[Dictionary] = []

func spawn_particle(pos: Vector2, kind: String, tint: Color = Color(1.0, 0.78, 0.86)) -> void:
	if particles.size() > 90:
		particles.pop_front()
	particles.append({
		"pos": pos + Vector2(randf_range(-10.0, 10.0), randf_range(-10.0, 10.0)),
		"vel": Vector2(randf_range(-22.0, 22.0), randf_range(-58.0, -22.0)),
		"life": 1.0,
		"size": randf_range(5.0, 11.0),
		"kind": kind,
		"color": tint,
	})

func step_particles(delta: float) -> void:
	var i := particles.size() - 1
	while i >= 0:
		var p := particles[i]
		p["pos"] = (p["pos"] as Vector2) + (p["vel"] as Vector2) * delta
		p["life"] = float(p["life"]) - delta * 1.15
		if float(p["life"]) <= 0.0:
			particles.remove_at(i)
		i -= 1
	queue_redraw()

func _draw() -> void:
	if stage_3d == null:
		return

	var font := ThemeDB.fallback_font
	var is_knead_stage := (stage_id == "knead_knots" or tool_id == "knead_thumbs" or show_sense)
	var is_reflex_stage := (stage_id == "reflexology" or tool_id == "shiatsu_point" or show_sense)
	var is_toe_stage := (stage_id == "reflexology" or tool_id == "toe_stretch")

	# 1. Ankle side labels (LEFT · 左足 / RIGHT · 右足)
	for side in ["left", "right"]:
		var p_ank := stage_3d.project_foot_local_to_screen(side, 0.0, 0.88, view_mode)
		if p_ank.x > 0 and p_ank.x < size.x and p_ank.y > 0 and p_ank.y < size.y:
			var label := "LEFT · 左足" if side == "left" else "RIGHT · 右足"
			var rect := Rect2(p_ank.x - 46, p_ank.y - 12, 92, 22)
			draw_rect(rect, Color(0.99, 0.96, 0.92, 0.84), true)
			draw_rect(rect, Color(0.66, 0.50, 0.40, 0.45), false, 1.2)
			draw_string(font, Vector2(rect.position.x + 12, rect.position.y + 15), label, HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Color(0.35, 0.22, 0.16))

	# 2. Tension Knots (Stage 3 / Knead Thumbs / Therapist Sense)
	if is_knead_stage:
		for k in knots:
			if k["view"] != view_mode or k["released"]:
				continue
			var sp := stage_3d.project_foot_local_to_screen(k["foot"], float(k["lx"]), float(k["ly"]), view_mode)
			var tension := float(k["tension"]) / 100.0
			var pulse := 1.0 + 0.12 * sin(breath_phase * 2.6)
			var rad := (16.0 + 14.0 * tension) * pulse
			draw_circle(sp, rad, Color(0.95, 0.36, 0.44, 0.24 + 0.22 * tension))
			draw_arc(sp, rad, 0.0, TAU, 28, Color(0.95, 0.28, 0.38, 0.86), 2.5, true)
			draw_arc(sp, rad + 5.0, -PI * 0.5, -PI * 0.5 + TAU * (1.0 - tension), 28, Color(0.35, 0.82, 0.54, 0.95), 3.0, true)
			draw_string(font, sp + Vector2(-38, -rad - 6), str(k["name"]), HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Color(0.99, 0.96, 0.92))

	# 3. Ashitsubo Reflexology Points (Stage 4 / Shiatsu Point / Therapist Sense)
	if is_reflex_stage:
		var breath_ring := 0.5 + 0.5 * sin(breath_phase)
		for rp in reflex_points:
			if rp["view"] != view_mode:
				continue
			var sp := stage_3d.project_foot_local_to_screen(rp["foot"], float(rp["lx"]), float(rp["ly"]), view_mode)
			var done: bool = rp["done"]
			var col := Color(0.32, 0.78, 0.52, 0.85) if done else Color(0.96, 0.76, 0.28, 0.90)
			if not done:
				draw_arc(sp, 14.0 + 14.0 * breath_ring, 0.0, TAU, 28, Color(1.0, 0.86, 0.44, 0.45 + 0.35 * (1.0 - breath_ring)), 2.2, true)
			draw_circle(sp, 9.0, col)
			var hold: float = float(rp["hold"])
			if hold > 0.01 and not done:
				draw_arc(sp, 15.0, -PI * 0.5, -PI * 0.5 + TAU * hold, 24, Color(1.0, 0.98, 0.82), 3.2, true)
			var tag := "%s (%d/%d)" % [rp["jp"], int(rp["pulses"]), int(rp["req"])]
			draw_string(font, sp + Vector2(-42, 24), tag, HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Color(1.0, 0.97, 0.90))

	# 4. Individual 3D Toe Stretch Targets (Stage 4 / Toe Stretch tool)
	if is_toe_stage and tool_id == "toe_stretch":
		for tj in toes:
			var sp := stage_3d.project_toe_to_screen(tj["foot"], int(tj["toe_index"]))
			var done: bool = bool(tj["released"])
			var is_act: bool = (str(tj["id"]) == active_toe_id)
			var r := 11.0 if is_act else 8.5
			var col := Color(0.38, 0.82, 0.55, 0.80) if done else Color(0.98, 0.58, 0.74, 0.88)
			draw_arc(sp, r, 0.0, TAU, 20, col, 2.4, true)
			if not done:
				# Crisp upward pull arrow
				draw_line(sp + Vector2(0, -r - 2), sp + Vector2(0, -r - 16), col, 2.2, true)
				draw_line(sp + Vector2(0, -r - 16), sp + Vector2(-5, -r - 10), col, 2.2, true)
				draw_line(sp + Vector2(0, -r - 16), sp + Vector2(5, -r - 10), col, 2.2, true)

	# 5. Floating Spa Particles (Sakura petals, oil sparkles, basalt glow, bliss hearts)
	for p in particles:
		var life: float = clampf(float(p["life"]), 0.0, 1.0)
		var c: Color = p["color"]
		c.a = life * 0.85
		draw_circle(p["pos"], float(p["size"]) * (0.4 + 0.6 * life), c)

	# 6. Warm Tactile Therapist Cursor Ring
	if pointer_in_area:
		var r_cur := 14.0 + (pressure - 1.0) * 5.0
		var col_cur := Color(1.0, 0.82, 0.65, 0.85) if not pointer_down else Color(0.98, 0.52, 0.66, 0.95)
		draw_arc(pointer_pos, r_cur, 0.0, TAU, 28, col_cur, 2.4, true)
		if pointer_down:
			draw_circle(pointer_pos, 4.5, col_cur)
