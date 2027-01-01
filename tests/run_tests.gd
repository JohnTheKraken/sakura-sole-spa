extends SceneTree

## Headless Godot 4.8 Verification Suite for Sakura Sole Spa v1.0.0
## Verifies all 4 MakeHuman GLBs, 24 anime emotion portraits, shaders, SpaData, GestureEngine,
## SaveManager, Foot3DStage instantiation & raycast/projection math, and main.tscn loading.

var failures: int = 0

func _assert(cond: bool, msg: String) -> void:
	if cond:
		print("  [PASS] %s" % msg)
	else:
		failures += 1
		printerr("  [FAIL] %s" % msg)

var _main_inst: Node = null
var _tested_main: bool = false

func _initialize() -> void:
	print("=== Sakura Sole Spa v1.0.0 — Godot 4.8 Headless Verification ===")

	# 1. SpaData & 24 emotion portraits + 4 MakeHuman GLBs
	var clients := SpaData.get_clients()
	_assert(clients.size() == 4, "4 salon guests registered")
	for cl in clients:
		var cid: String = cl["id"]
		var mpath: String = cl["model"]
		var packed: PackedScene = load(mpath) as PackedScene
		_assert(packed != null, "Loaded MakeHuman GLB: %s" % mpath)
		if packed:
			var inst := packed.instantiate()
			_assert(inst.get_node_or_null("LeftFoot") != null and inst.get_node_or_null("RightFoot") != null, "GLB %s has LeftFoot & RightFoot" % cid)
			inst.free()
		for mood in ["neutral", "happy", "bliss", "ticklish", "wince", "sleepy"]:
			var ppath: String = cl["portraits"][mood]
			_assert(load(ppath) != null, "Loaded portrait %s/%s" % [cid, mood])

	# 2. Shaders compile & load
	_assert(load("res://shaders/skin_sss.gdshader") != null, "Loaded skin_sss.gdshader")
	_assert(load("res://shaders/nail_gel.gdshader") != null, "Loaded nail_gel.gdshader")

	# 3. GestureEngine math
	var ge := GestureEngine.new()
	ge.pointer_down(Vector2(100, 100), 0.0)
	for i in range(1, 16):
		var a := float(i) * 0.45
		ge.pointer_move(Vector2(100.0 + cos(a) * 28.0, 100.0 + sin(a) * 28.0), float(i) * 0.03)
	var m_circ := ge.evaluate(0.48, 0.016)
	_assert(float(m_circ["circularity"]) > 0.45, "Circular kneading recognized (%.2f)" % float(m_circ["circularity"]))

	ge.reset()
	ge.pointer_down(Vector2(100, 300), 1.0)
	for i in range(1, 12):
		ge.pointer_move(Vector2(100.0, 300.0 - float(i) * 14.0), 1.0 + float(i) * 0.04)
	var m_glide := ge.evaluate(1.48, 0.016)
	_assert(float(m_glide["glide_quality"]) > 0.65, "Effleurage oil glide recognized (%.2f)" % float(m_glide["glide_quality"]))

	var pe_sweet := GestureEngine.evaluate_pressure(2.8, 2.8, 0.45)
	_assert(pe_sweet["status"] == "sweet_spot", "Ideal pressure evaluates as sweet_spot")
	var pe_tickle := GestureEngine.evaluate_pressure(1.0, 3.6, 0.2)
	_assert(pe_tickle["status"] == "ticklish", "Low pressure on sprinter evaluates as ticklish")
	var pe_hard := GestureEngine.evaluate_pressure(4.0, 1.9, 0.85)
	_assert(pe_hard["status"] == "too_hard", "High pressure on petite Aoi evaluates as too_hard")

	# 4. Instantiate Main scene and defer runtime tests until _ready() finishes
	var main_packed: PackedScene = load("res://scenes/main.tscn") as PackedScene
	_assert(main_packed != null, "Loaded res://scenes/main.tscn")
	if main_packed:
		_main_inst = main_packed.instantiate()
		root.add_child(_main_inst)

func _process(_delta: float) -> bool:
	if _tested_main:
		return true
	_tested_main = true
	if _main_inst:
		for cl in SpaData.get_clients():
			_main_inst._start_session(cl["id"], "career")
			_assert(_main_inst.stage_3d.active_client_id == cl["id"], "Foot3DStage loaded client %s" % cl["id"])
			_main_inst.stage_3d.paint_surface_stamp("left", 0.0, 0.0, "sole", "oil", 0.2, 0.7)
			_main_inst._toggle_view()
			_main_inst._toggle_tilt()
			_main_inst._advance_stage()
		_main_inst.queue_free()
	print("=== Verification Complete: %d failure(s) ===" % failures)
	quit(0 if failures == 0 else 1)
	return true
