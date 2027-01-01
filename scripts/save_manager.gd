class_name SaveManager
extends RefCounted

const SAVE_PATH := "user://sakura_sole_spa_save.json"

static func default_save() -> Dictionary:
	return {
		"yen": 1200,
		"day": 1,
		"unlocked_upgrades": [],
		"client_hearts": {"hana": 0, "ren": 0, "aoi": 0, "yuki": 0},
		"best_scores": {},
		"total_sessions": 0,
		"muted": false,
	}

static func load_save() -> Dictionary:
	var data := default_save()
	if not FileAccess.file_exists(SAVE_PATH):
		return data
	var txt := FileAccess.get_file_as_string(SAVE_PATH)
	var parsed: Variant = JSON.parse_string(txt)
	if parsed is Dictionary:
		for k in data.keys():
			if parsed.has(k):
				data[k] = parsed[k]
	return data

static func save_state(data: Dictionary) -> void:
	var f := FileAccess.open(SAVE_PATH, FileAccess.WRITE)
	if f:
		f.store_string(JSON.stringify(data, "\t"))
		f.close()
