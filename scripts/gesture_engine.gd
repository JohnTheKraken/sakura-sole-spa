class_name GestureEngine
extends RefCounted

## Pure-math tactile mouse gesture recognizer for Sakura Sole Spa:
## recognizes smooth effleurage oil glides, circular knot kneading,
## back-and-forth warm towel sweeps, stationary shiatsu holds, and directional toe stretches.

var _samples: Array[Dictionary] = []
var _is_down: bool = false
var _down_origin: Vector2 = Vector2.ZERO
var _down_time: float = 0.0
var _still_start_time: float = 0.0
var _last_anchor: Vector2 = Vector2.ZERO
var _stroke_distance: float = 0.0
var _smooth_speed: float = 0.0
var _prev_dir: Vector2 = Vector2(0.0, -1.0)
var _direction_flips: int = 0
var _flip_decay_timer: float = 0.0

func reset() -> void:
	_samples.clear()
	_is_down = false
	_stroke_distance = 0.0
	_smooth_speed = 0.0
	_direction_flips = 0

func pointer_down(pos: Vector2, now_sec: float) -> void:
	_is_down = true
	_down_origin = pos
	_last_anchor = pos
	_down_time = now_sec
	_still_start_time = now_sec
	_stroke_distance = 0.0
	_direction_flips = 0
	_samples = [{"pos": pos, "t": now_sec}]

func pointer_up() -> void:
	_is_down = false
	_samples.clear()
	_stroke_distance = 0.0
	_direction_flips = 0

func pointer_move(pos: Vector2, now_sec: float) -> void:
	if _samples.size() > 0:
		var prev_pos: Vector2 = _samples[_samples.size() - 1]["pos"]
		var delta := pos - prev_pos
		var dist := delta.length()
		if _is_down:
			_stroke_distance += dist
		if dist > 2.5:
			var ndir := delta / dist
			if ndir.dot(_prev_dir) < -0.35:
				_direction_flips = mini(8, _direction_flips + 1)
			_prev_dir = ndir
		if pos.distance_to(_last_anchor) > 14.0:
			_last_anchor = pos
			_still_start_time = now_sec

	_samples.append({"pos": pos, "t": now_sec})
	var cutoff := now_sec - 0.65
	while _samples.size() > 2 and float(_samples[0]["t"]) < cutoff:
		_samples.pop_front()

func evaluate(now_sec: float, dt: float) -> Dictionary:
	_flip_decay_timer += dt
	if _flip_decay_timer > 0.28:
		_flip_decay_timer = 0.0
		_direction_flips = maxi(0, _direction_flips - 1)

	var cutoff := now_sec - 0.65
	while _samples.size() > 1 and float(_samples[0]["t"]) < cutoff:
		_samples.pop_front()

	var n := _samples.size()
	if n == 0:
		_smooth_speed *= maxf(0.0, 1.0 - dt * 8.0)
		return {
			"speed": 0.0,
			"smooth_speed": _smooth_speed,
			"glide_quality": 0.0,
			"circularity": 0.0,
			"angular_speed": 0.0,
			"sweep_energy": 0.0,
			"stroke_distance": 0.0,
			"hold_duration": 0.0,
			"still_hold_duration": 0.0,
			"dir": _prev_dir,
			"drag_vec": Vector2.ZERO,
		}

	var last: Dictionary = _samples[n - 1]
	var last_pos: Vector2 = last["pos"]
	var last_t: float = last["t"]
	var inst_speed := 0.0
	if n >= 2:
		var prev: Dictionary = _samples[n - 2]
		var dts := maxf(0.008, last_t - float(prev["t"]))
		if now_sec - last_t < 0.14:
			inst_speed = last_pos.distance_to(prev["pos"]) / dts
	_smooth_speed = _smooth_speed * 0.72 + inst_speed * 0.28

	var centroid := Vector2.ZERO
	for s in _samples:
		centroid += s["pos"]
	centroid /= float(n)

	var total_angle := 0.0
	var avg_radius := 0.0
	var radius_var := 0.0
	var path_len := 0.0
	if n >= 5:
		var radii: Array[float] = []
		var p0: Vector2 = _samples[0]["pos"]
		var prev_ang := atan2(p0.y - centroid.y, p0.x - centroid.x)
		for i in range(n):
			var sp: Vector2 = _samples[i]["pos"]
			var r := sp.distance_to(centroid)
			radii.append(r)
			avg_radius += r
			if i > 0:
				path_len += sp.distance_to(_samples[i - 1]["pos"])
				var ang := atan2(sp.y - centroid.y, sp.x - centroid.x)
				var da := wrapf(ang - prev_ang, -PI, PI)
				if absf(da) < PI * 0.65 and r > 3.0:
					total_angle += da
				prev_ang = ang
		avg_radius /= float(n)
		for r in radii:
			radius_var += (r - avg_radius) * (r - avg_radius)
		radius_var = sqrt(radius_var / float(n))

	var first_pos: Vector2 = _samples[0]["pos"]
	var direct_dist := last_pos.distance_to(first_pos) if n >= 2 else 0.0
	var straightness := minf(1.0, direct_dist / (path_len * 0.75)) if path_len > 8.0 else 0.0
	var window_dur := maxf(0.1, last_t - float(_samples[0]["t"]))
	var angular_speed := absf(total_angle) / window_dur
	var radius_consistency := maxf(0.0, 1.0 - radius_var / (avg_radius * 1.15)) if avg_radius > 4.0 else 0.0
	var size_fit := 1.0 if (avg_radius >= 4.0 and avg_radius <= 95.0) else (0.55 if avg_radius > 95.0 else 0.0)
	var loop_factor := maxf(0.0, 1.0 - maxf(0.0, straightness - 0.35) / 0.55)
	var circularity := 0.0
	if _is_down and n >= 5 and absf(total_angle) > 0.85:
		circularity = minf(1.0, (absf(total_angle) / 3.4) * (0.45 + 0.55 * radius_consistency) * size_fit * loop_factor)

	var speed_band := _smooth_speed / 35.0 if _smooth_speed < 35.0 else (1.0 if _smooth_speed <= 580.0 else maxf(0.3, 1.0 - (_smooth_speed - 580.0) / 900.0))
	var glide_quality := minf(1.0, speed_band * (0.45 + 0.55 * straightness)) if (_is_down and _smooth_speed > 25.0) else 0.0
	var sweep_energy := minf(1.0, (_smooth_speed / 340.0) * (0.45 + 0.14 * float(_direction_flips))) if _is_down else 0.0

	return {
		"speed": inst_speed,
		"smooth_speed": _smooth_speed,
		"glide_quality": glide_quality,
		"circularity": circularity,
		"angular_speed": angular_speed,
		"sweep_energy": sweep_energy,
		"stroke_distance": _stroke_distance,
		"hold_duration": maxf(0.0, now_sec - _down_time) if _is_down else 0.0,
		"still_hold_duration": maxf(0.0, now_sec - _still_start_time) if _is_down else 0.0,
		"dir": _prev_dir,
		"drag_vec": (last_pos - _down_origin) if _is_down else Vector2.ZERO,
	}

static func evaluate_pressure(current_p: float, ideal_p: float, ticklishness: float, tolerance_bonus: float = 0.0) -> Dictionary:
	var half_band := 0.62 + tolerance_bonus
	var diff := current_p - ideal_p
	var light_thresh := -half_band + ticklishness * 0.14
	if diff < light_thresh:
		return {"status": "ticklish", "accuracy": maxf(0.1, 1.0 - absf(diff) / 2.2)}
	if diff > half_band + 0.12:
		return {"status": "too_hard", "accuracy": maxf(0.05, 1.0 - absf(diff) / 1.9)}
	var norm := maxf(0.0, 1.0 - absf(diff) / (half_band + 0.25))
	return {"status": "sweet_spot", "accuracy": 0.65 + 0.35 * norm}
