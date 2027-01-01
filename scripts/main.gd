extends Control

## Sakura Sole Spa v1.0.0 — Main Game Controller & Kyoto Washi-Paper UI
## Runs natively in Godot 4.8 Forward+ with real sss_mode_skin Subsurface Scattering,
## CC0 MakeHuman/MPFB2 sculpted 3D feet, tactile mouse-gesture physics, 24 anime emotion portraits,
## 5-stage Kyoto spa ritual, Free Relaxation sandbox, and Spa Emporium progression.

const COL_BG := Color("#3a241a")
const COL_WASHI := Color("#fbf5eb")
const COL_WASHI_WARM := Color("#f3e7d6")
const COL_CARD := Color("#fffcf7")
const COL_BORDER := Color("#c6ab94")
const COL_CEDAR := Color("#42281c")
const COL_CEDAR_SOFT := Color("#7a5948")
const COL_SAKURA := Color("#d85c87")
const COL_SAKURA_SOFT := Color("#fce4ec")
const COL_MATCHA := Color("#3d7a52")
const COL_MATCHA_SOFT := Color("#e2f2e7")
const COL_GOLD := Color("#d69128")

var save_data: Dictionary = {}
var audio: SpaAudio
var gesture: GestureEngine

# Screen containers
var lobby_screen: Control
var salon_screen: Control
var shop_modal: Control
var summary_modal: Control

# Lobby UI refs
var lobby_yen_lbl: Label
var lobby_day_lbl: Label
var lobby_cards_box: HBoxContainer
var shop_list_box: VBoxContainer
var shop_yen_lbl: Label

# Salon UI refs
var header_yen_lbl: Label
var header_mute_btn: Button
var stepper_pills: Dictionary = {}
var banner_title_lbl: Label
var banner_inst_lbl: Label
var banner_prog_lbl: Label
var banner_next_btn: Button
var banner_flip_btn: Button

var portrait_tex: TextureRect
var mood_badge_lbl: Label
var guest_name_lbl: Label
var guest_jp_lbl: Label
var dialogue_lbl: Label
var struct_title_lbl: Label
var struct_jp_lbl: Label
var struct_note_lbl: Label
var struct_tech_lbl: Label
var tech_pill_panel: PanelContainer
var tech_pill_lbl: Label
var bliss_val_lbl: Label
var bliss_bar: ProgressBar
var pressure_val_lbl: Label
var pressure_slider: HSlider
var oil_buttons: Dictionary = {}
var temp_buttons: Dictionary = {}
var tool_buttons: Dictionary = {}
var view_toggle_btn: Button
var tilt_toggle_btn: Button
var focus_toggle_btn: Button
var sense_toggle_btn: Button

# 3D Parlor Viewport + 2D Overlay
var stage_container: Control
var sub_viewport: SubViewport
var stage_3d: Foot3DStage
var overlay_2d: SpaOverlay2D

# Active Session State
var in_session: bool = false
var client: Dictionary = {}
var mode: String = "career" # "career" | "free"
var stage_id: String = "soak" # soak | oil_glide | knead_knots | reflexology | hot_stone | complete
var tool_id: String = "soak_hand"
var oil_id: String = "sakura"
var water_temp: String = "warm"
var view_mode: String = "sole"
var foot_focus_mode: String = "both"
var show_sense: bool = false

var pressure: float = 2.6
var rmb_boost: bool = false
var bliss: float = 18.0
var expression: String = "neutral"
var expression_timer: float = 0.0
var dialogue_cooldown: float = 0.0
var tech_feedback_timer: float = 0.0
var auto_flip_timer: float = 0.0

var soak_warmth: float = 0.0
var towel_dryness: float = 0.0
var soak_towel_phase: bool = false
var oil_match_bonus: bool = false
var temp_match_bonus: bool = false

var zones: Dictionary = {} # side -> zone -> {oil, warmth, stone}
var knots: Array[Dictionary] = []
var reflex_points: Array[Dictionary] = []
var toes: Array[Dictionary] = []
var active_toe_id: String = ""
var toe_grab_origin: Vector2 = Vector2.ZERO

var session_time: float = 0.0
var breath_phase: float = 0.0
var tickle_twitch: float = 0.0
var pointer_pos: Vector2 = Vector2.ZERO
var pointer_down: bool = false
var pointer_in_stage: bool = false
var last_hit: Dictionary = {"hit": false}
var stamp_throttle: float = 0.0
var particle_throttle: float = 0.0
var wince_count: int = 0
var tickle_count: int = 0
var portrait_cache: Dictionary = {}

# Summary modal refs
var summary_rank_lbl: Label
var summary_quote_lbl: Label
var summary_stats_lbl: Label

func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	save_data = SaveManager.load_save()
	gesture = GestureEngine.new()
	audio = SpaAudio.new()
	add_child(audio)
	audio.set_muted(bool(save_data.get("muted", false)))

	_build_lobby_ui()
	_build_salon_ui()
	_build_shop_modal()
	_build_summary_modal()

	_show_lobby()

# =========================================================================
# STYLING HELPERS
# =========================================================================

func _make_box(bg: Color, border: Color = COL_BORDER, radius: int = 12, pad_h: int = 12, pad_v: int = 8) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1 if border.a > 0.01 else 0)
	sb.set_corner_radius_all(radius)
	sb.content_margin_left = pad_h
	sb.content_margin_right = pad_h
	sb.content_margin_top = pad_v
	sb.content_margin_bottom = pad_v
	return sb

func _style_button(btn: Button, bg: Color, fg: Color = COL_CEDAR, border: Color = COL_BORDER, radius: int = 16) -> void:
	btn.add_theme_color_override("font_color", fg)
	btn.add_theme_color_override("font_hover_color", fg)
	btn.add_theme_color_override("font_pressed_color", fg)
	btn.add_theme_stylebox_override("normal", _make_box(bg, border, radius, 12, 6))
	btn.add_theme_stylebox_override("hover", _make_box(bg.lightened(0.06), border, radius, 12, 6))
	btn.add_theme_stylebox_override("pressed", _make_box(bg.darkened(0.06), border, radius, 12, 6))
	btn.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND

func _load_tex(path: String) -> Texture2D:
	if portrait_cache.has(path):
		return portrait_cache[path]
	var t := load(path) as Texture2D
	if t:
		portrait_cache[path] = t
	return t

# =========================================================================
# 1. LOBBY SCREEN
# =========================================================================

func _build_lobby_ui() -> void:
	lobby_screen = Control.new()
	lobby_screen.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(lobby_screen)

	var bg_tex := TextureRect.new()
	bg_tex.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	bg_tex.texture = _load_tex("res://assets/art/hero.jpg")
	bg_tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	bg_tex.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	lobby_screen.add_child(bg_tex)

	var dim := ColorRect.new()
	dim.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	dim.color = Color(0.16, 0.09, 0.06, 0.56)
	lobby_screen.add_child(dim)

	var root_v := VBoxContainer.new()
	root_v.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root_v.add_theme_constant_override("separation", 14)
	var m := MarginContainer.new()
	m.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	m.add_theme_constant_override("margin_left", 28)
	m.add_theme_constant_override("margin_right", 28)
	m.add_theme_constant_override("margin_top", 20)
	m.add_theme_constant_override("margin_bottom", 24)
	lobby_screen.add_child(m)
	m.add_child(root_v)

	# Top Lobby Bar
	var top_bar := HBoxContainer.new()
	top_bar.add_theme_constant_override("separation", 12)
	root_v.add_child(top_bar)

	var brand := Label.new()
	brand.text = "🌸 SAKURA SOLE SPA · 桜足つぼ庵  (Godot 4 Forward+ Native)"
	brand.add_theme_font_size_override("font_size", 22)
	brand.add_theme_color_override("font_color", Color("#fffaf2"))
	top_bar.add_child(brand)

	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_bar.add_child(spacer)

	lobby_day_lbl = Label.new()
	lobby_day_lbl.add_theme_font_size_override("font_size", 15)
	lobby_day_lbl.add_theme_color_override("font_color", Color("#ffe9c7"))
	top_bar.add_child(lobby_day_lbl)

	lobby_yen_lbl = Label.new()
	lobby_yen_lbl.add_theme_font_size_override("font_size", 16)
	lobby_yen_lbl.add_theme_color_override("font_color", Color("#ffd87a"))
	top_bar.add_child(lobby_yen_lbl)

	var shop_btn := Button.new()
	shop_btn.text = "🏮 Spa Emporium"
	_style_button(shop_btn, COL_WASHI, COL_CEDAR, COL_BORDER, 18)
	shop_btn.pressed.connect(_open_shop)
	top_bar.add_child(shop_btn)

	# Hero Title Copy
	var hero_v := VBoxContainer.new()
	hero_v.alignment = BoxContainer.ALIGNMENT_CENTER
	root_v.add_child(hero_v)

	var h_title := Label.new()
	h_title.text = "Welcome to Your Kyoto Reflexology Sanctuary"
	h_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	h_title.add_theme_font_size_override("font_size", 32)
	h_title.add_theme_color_override("font_color", Color("#fffaf2"))
	hero_v.add_child(h_title)

	var h_sub := Label.new()
	h_sub.text = "High-res 3D photogrammetry sculpted anatomy · 2K skin normal maps & recessed gel nails · Dermal SSS & tactile soft-tissue massage"
	h_sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	h_sub.add_theme_font_size_override("font_size", 14)
	h_sub.add_theme_color_override("font_color", Color("#f8e9d6"))
	hero_v.add_child(h_sub)

	# 4 Client Cards Grid
	lobby_cards_box = HBoxContainer.new()
	lobby_cards_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	lobby_cards_box.add_theme_constant_override("separation", 16)
	root_v.add_child(lobby_cards_box)

func _refresh_lobby() -> void:
	lobby_day_lbl.text = "Day %d" % int(save_data.get("day", 1))
	lobby_yen_lbl.text = "💴 ¥%d" % int(save_data.get("yen", 1200))

	for c in lobby_cards_box.get_children():
		c.queue_free()

	var hearts_map: Dictionary = save_data.get("client_hearts", {})
	var oils := SpaData.get_oils()

	for cl in SpaData.get_clients():
		var card := PanelContainer.new()
		card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		card.add_theme_stylebox_override("panel", _make_box(Color(0.99, 0.96, 0.92, 0.95), COL_BORDER, 16, 14, 14))
		lobby_cards_box.add_child(card)

		var cv := VBoxContainer.new()
		cv.add_theme_constant_override("separation", 8)
		card.add_child(cv)

		# Portrait
		var p_img := TextureRect.new()
		p_img.texture = _load_tex(cl["portraits"]["neutral"])
		p_img.custom_minimum_size = Vector2(0, 185)
		p_img.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		p_img.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
		cv.add_child(p_img)

		# Name + Hearts
		var name_h := HBoxContainer.new()
		cv.add_child(name_h)
		var nl := Label.new()
		nl.text = cl["name"]
		nl.add_theme_font_size_override("font_size", 18)
		nl.add_theme_color_override("font_color", COL_CEDAR)
		name_h.add_child(nl)
		var sp := Control.new()
		sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		name_h.add_child(sp)
		var jpl := Label.new()
		jpl.text = cl["jp"]
		jpl.add_theme_font_size_override("font_size", 12)
		jpl.add_theme_color_override("font_color", COL_CEDAR_SOFT)
		name_h.add_child(jpl)

		var role_l := Label.new()
		var h_cnt := int(hearts_map.get(cl["id"], 0))
		var h_str := "♥".repeat(mini(5, h_cnt)) + "♡".repeat(maxi(0, 5 - h_cnt))
		role_l.text = "%s  ·  %s" % [cl["title"], h_str]
		role_l.add_theme_font_size_override("font_size", 12)
		role_l.add_theme_color_override("font_color", COL_SAKURA)
		cv.add_child(role_l)

		# Foot Structure Pill
		var st: Dictionary = cl["structure"]
		var st_panel := PanelContainer.new()
		st_panel.add_theme_stylebox_override("panel", _make_box(COL_WASHI_WARM, COL_BORDER, 10, 8, 5))
		cv.add_child(st_panel)
		var st_lbl := Label.new()
		st_lbl.text = "%s %s (%s)\n%s" % [st["icon"], st["name"], st["jp"], st["technique_summary"]]
		st_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		st_lbl.add_theme_font_size_override("font_size", 11)
		st_lbl.add_theme_color_override("font_color", COL_CEDAR)
		st_panel.add_child(st_lbl)

		var bio_l := Label.new()
		bio_l.text = cl["bio"]
		bio_l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		bio_l.size_flags_vertical = Control.SIZE_EXPAND_FILL
		bio_l.add_theme_font_size_override("font_size", 12)
		bio_l.add_theme_color_override("font_color", COL_CEDAR_SOFT)
		cv.add_child(bio_l)

		var fav_oil: Dictionary = oils[cl["favorite_oil"]]
		var pref_l := Label.new()
		pref_l.text = "🌸 %s  ·  💪 Ideal %.1f  ·  💴 ¥%d" % [fav_oil["name"], float(cl["ideal_pressure"]), int(cl["base_fee"])]
		pref_l.add_theme_font_size_override("font_size", 11)
		pref_l.add_theme_color_override("font_color", COL_CEDAR)
		cv.add_child(pref_l)

		# Actions: Full Ritual + Free Relax
		var act_h := HBoxContainer.new()
		act_h.add_theme_constant_override("separation", 8)
		cv.add_child(act_h)

		var btn_ritual := Button.new()
		btn_ritual.text = "Start 5-Stage Ritual"
		btn_ritual.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_style_button(btn_ritual, COL_SAKURA, Color.WHITE, COL_SAKURA.darkened(0.15), 14)
		btn_ritual.pressed.connect(_start_session.bind(cl["id"], "career"))
		act_h.add_child(btn_ritual)

		var btn_free := Button.new()
		btn_free.text = "Free Relax"
		_style_button(btn_free, COL_WASHI_WARM, COL_CEDAR, COL_BORDER, 14)
		btn_free.pressed.connect(_start_session.bind(cl["id"], "free"))
		act_h.add_child(btn_free)

# =========================================================================
# 2. SALON PARLOR SCREEN
# =========================================================================

func _build_salon_ui() -> void:
	salon_screen = VBoxContainer.new()
	salon_screen.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	salon_screen.add_theme_constant_override("separation", 0)
	salon_screen.visible = false
	add_child(salon_screen)

	# ---- Top Header Bar ----
	var header := PanelContainer.new()
	header.custom_minimum_size = Vector2(0, 52)
	header.add_theme_stylebox_override("panel", _make_box(COL_WASHI, COL_BORDER, 0, 14, 6))
	salon_screen.add_child(header)

	var hh := HBoxContainer.new()
	hh.add_theme_constant_override("separation", 10)
	header.add_child(hh)

	var back_btn := Button.new()
	back_btn.text = "← Salon Lobby"
	_style_button(back_btn, COL_WASHI_WARM, COL_CEDAR, COL_BORDER, 16)
	back_btn.pressed.connect(_show_lobby)
	hh.add_child(back_btn)

	var step_h := HBoxContainer.new()
	step_h.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	step_h.alignment = BoxContainer.ALIGNMENT_CENTER
	step_h.add_theme_constant_override("separation", 6)
	hh.add_child(step_h)

	var stages := [
		["soak", "1. Herbal Soak"],
		["oil_glide", "2. Oil Glide"],
		["knead_knots", "3. Knot Knead"],
		["reflexology", "4. Reflexology & Toes"],
		["hot_stone", "5. Hot Stone Finale"],
	]
	for st in stages:
		var pill := PanelContainer.new()
		pill.add_theme_stylebox_override("panel", _make_box(COL_WASHI_WARM, Color.TRANSPARENT, 14, 10, 4))
		var pl := Label.new()
		pl.text = st[1]
		pl.add_theme_font_size_override("font_size", 12)
		pl.add_theme_color_override("font_color", COL_CEDAR_SOFT)
		pill.add_child(pl)
		step_h.add_child(pill)
		stepper_pills[st[0]] = {"panel": pill, "label": pl}

	header_yen_lbl = Label.new()
	header_yen_lbl.add_theme_font_size_override("font_size", 14)
	header_yen_lbl.add_theme_color_override("font_color", COL_CEDAR)
	hh.add_child(header_yen_lbl)

	header_mute_btn = Button.new()
	header_mute_btn.text = "🎵 Audio"
	_style_button(header_mute_btn, COL_WASHI_WARM, COL_CEDAR, COL_BORDER, 16)
	header_mute_btn.pressed.connect(_toggle_mute)
	hh.add_child(header_mute_btn)

	# ---- Center Workspace: Left Guest Sidebar + Right 3D Parlor Stage ----
	var workspace := HBoxContainer.new()
	workspace.size_flags_vertical = Control.SIZE_EXPAND_FILL
	workspace.add_theme_constant_override("separation", 0)
	salon_screen.add_child(workspace)

	# Left Sidebar
	var sb_panel := PanelContainer.new()
	sb_panel.custom_minimum_size = Vector2(316, 0)
	sb_panel.add_theme_stylebox_override("panel", _make_box(COL_WASHI, COL_BORDER, 0, 12, 10))
	workspace.add_child(sb_panel)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	sb_panel.add_child(scroll)

	var sv := VBoxContainer.new()
	sv.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sv.add_theme_constant_override("separation", 8)
	scroll.add_child(sv)

	# Emotion Portrait Frame
	var p_wrap := Control.new()
	p_wrap.custom_minimum_size = Vector2(0, 164)
	sv.add_child(p_wrap)

	portrait_tex = TextureRect.new()
	portrait_tex.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	portrait_tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	portrait_tex.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	p_wrap.add_child(portrait_tex)

	var mb_panel := PanelContainer.new()
	mb_panel.position = Vector2(8, 128)
	mb_panel.add_theme_stylebox_override("panel", _make_box(Color(0.99, 0.96, 0.93, 0.94), COL_BORDER, 14, 10, 3))
	p_wrap.add_child(mb_panel)
	mood_badge_lbl = Label.new()
	mood_badge_lbl.text = "🍵 Settling In"
	mood_badge_lbl.add_theme_font_size_override("font_size", 11)
	mood_badge_lbl.add_theme_color_override("font_color", COL_CEDAR)
	mb_panel.add_child(mood_badge_lbl)

	# Guest Name Row
	var gname_h := HBoxContainer.new()
	sv.add_child(gname_h)
	guest_name_lbl = Label.new()
	guest_name_lbl.add_theme_font_size_override("font_size", 18)
	guest_name_lbl.add_theme_color_override("font_color", COL_CEDAR)
	gname_h.add_child(guest_name_lbl)
	var gn_sp := Control.new()
	gn_sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	gname_h.add_child(gn_sp)
	guest_jp_lbl = Label.new()
	guest_jp_lbl.add_theme_font_size_override("font_size", 12)
	guest_jp_lbl.add_theme_color_override("font_color", COL_CEDAR_SOFT)
	gname_h.add_child(guest_jp_lbl)

	# Dialogue Card
	var dlg_p := PanelContainer.new()
	dlg_p.add_theme_stylebox_override("panel", _make_box(COL_CARD, COL_BORDER, 10, 10, 8))
	sv.add_child(dlg_p)
	dialogue_lbl = Label.new()
	dialogue_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	dialogue_lbl.add_theme_font_size_override("font_size", 12)
	dialogue_lbl.add_theme_color_override("font_color", COL_CEDAR)
	dlg_p.add_child(dialogue_lbl)

	# Foot Structure Card
	var st_card := PanelContainer.new()
	st_card.add_theme_stylebox_override("panel", _make_box(COL_CARD, COL_BORDER, 10, 10, 8))
	sv.add_child(st_card)
	var st_v := VBoxContainer.new()
	st_v.add_theme_constant_override("separation", 4)
	st_card.add_child(st_v)
	var st_top := HBoxContainer.new()
	st_v.add_child(st_top)
	struct_title_lbl = Label.new()
	struct_title_lbl.add_theme_font_size_override("font_size", 13)
	struct_title_lbl.add_theme_color_override("font_color", COL_CEDAR)
	st_top.add_child(struct_title_lbl)
	var st_sp := Control.new()
	st_sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	st_top.add_child(st_sp)
	struct_jp_lbl = Label.new()
	struct_jp_lbl.add_theme_font_size_override("font_size", 11)
	struct_jp_lbl.add_theme_color_override("font_color", COL_CEDAR_SOFT)
	st_top.add_child(struct_jp_lbl)

	struct_note_lbl = Label.new()
	struct_note_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	struct_note_lbl.add_theme_font_size_override("font_size", 11)
	struct_note_lbl.add_theme_color_override("font_color", COL_CEDAR_SOFT)
	st_v.add_child(struct_note_lbl)

	struct_tech_lbl = Label.new()
	struct_tech_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	struct_tech_lbl.add_theme_font_size_override("font_size", 11)
	struct_tech_lbl.add_theme_color_override("font_color", COL_MATCHA)
	st_v.add_child(struct_tech_lbl)

	tech_pill_panel = PanelContainer.new()
	tech_pill_panel.visible = false
	tech_pill_panel.add_theme_stylebox_override("panel", _make_box(COL_MATCHA_SOFT, COL_MATCHA, 12, 8, 4))
	st_v.add_child(tech_pill_panel)
	tech_pill_lbl = Label.new()
	tech_pill_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	tech_pill_lbl.add_theme_font_size_override("font_size", 11)
	tech_pill_lbl.add_theme_color_override("font_color", COL_MATCHA)
	tech_pill_panel.add_child(tech_pill_lbl)

	# Client Bliss Meter
	var bl_h := HBoxContainer.new()
	sv.add_child(bl_h)
	var bl_t := Label.new()
	bl_t.text = "Client Bliss"
	bl_t.add_theme_font_size_override("font_size", 12)
	bl_t.add_theme_color_override("font_color", COL_CEDAR)
	bl_h.add_child(bl_t)
	var bl_sp := Control.new()
	bl_sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bl_h.add_child(bl_sp)
	bliss_val_lbl = Label.new()
	bliss_val_lbl.text = "18%"
	bliss_val_lbl.add_theme_font_size_override("font_size", 12)
	bliss_val_lbl.add_theme_color_override("font_color", COL_SAKURA)
	bl_h.add_child(bliss_val_lbl)

	bliss_bar = ProgressBar.new()
	bliss_bar.min_value = 0
	bliss_bar.max_value = 100
	bliss_bar.value = 18
	bliss_bar.show_percentage = false
	bliss_bar.custom_minimum_size = Vector2(0, 10)
	sv.add_child(bliss_bar)

	# Hand Pressure Panel
	var pr_p := PanelContainer.new()
	pr_p.add_theme_stylebox_override("panel", _make_box(COL_WASHI_WARM, COL_BORDER, 10, 10, 8))
	sv.add_child(pr_p)
	var pr_v := VBoxContainer.new()
	pr_v.add_theme_constant_override("separation", 4)
	pr_p.add_child(pr_v)

	var pr_h := HBoxContainer.new()
	pr_v.add_child(pr_h)
	var pr_t := Label.new()
	pr_t.text = "Hand Pressure"
	pr_t.add_theme_font_size_override("font_size", 12)
	pr_t.add_theme_color_override("font_color", COL_CEDAR)
	pr_h.add_child(pr_t)
	var pr_sp := Control.new()
	pr_sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pr_h.add_child(pr_sp)
	pressure_val_lbl = Label.new()
	pressure_val_lbl.add_theme_font_size_override("font_size", 12)
	pressure_val_lbl.add_theme_color_override("font_color", COL_CEDAR)
	pr_h.add_child(pressure_val_lbl)

	pressure_slider = HSlider.new()
	pressure_slider.min_value = 1.0
	pressure_slider.max_value = 4.0
	pressure_slider.step = 0.1
	pressure_slider.value = 2.6
	pressure_slider.value_changed.connect(func(v: float): pressure = snappedf(v, 0.1); _update_hud())
	pr_v.add_child(pressure_slider)

	var pr_hint := Label.new()
	pr_hint.text = "Scroll Wheel or RMB Hold for Deep Shiatsu Boost"
	pr_hint.add_theme_font_size_override("font_size", 10)
	pr_hint.add_theme_color_override("font_color", COL_CEDAR_SOFT)
	pr_v.add_child(pr_hint)

	# Aromatherapy Oil & Water Temp Panel
	var oil_p := PanelContainer.new()
	oil_p.add_theme_stylebox_override("panel", _make_box(COL_WASHI_WARM, COL_BORDER, 10, 10, 8))
	sv.add_child(oil_p)
	var oil_v := VBoxContainer.new()
	oil_v.add_theme_constant_override("separation", 6)
	oil_p.add_child(oil_v)

	var oil_t := Label.new()
	oil_t.text = "AROMATHERAPY OIL & WATER"
	oil_t.add_theme_font_size_override("font_size", 11)
	oil_t.add_theme_color_override("font_color", COL_CEDAR_SOFT)
	oil_v.add_child(oil_t)

	var oil_grid := GridContainer.new()
	oil_grid.columns = 3
	oil_grid.add_theme_constant_override("h_separation", 5)
	oil_grid.add_theme_constant_override("v_separation", 5)
	oil_v.add_child(oil_grid)

	var oils := SpaData.get_oils()
	for oid in SpaData.get_oil_order():
		var ob := Button.new()
		ob.text = oils[oid]["name"].split(" ")[0]
		ob.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_style_button(ob, COL_CARD, COL_CEDAR, COL_BORDER, 12)
		ob.pressed.connect(_select_oil.bind(oid))
		oil_grid.add_child(ob)
		oil_buttons[oid] = ob

	var temp_h := HBoxContainer.new()
	temp_h.add_theme_constant_override("separation", 6)
	oil_v.add_child(temp_h)
	for td in [["warm", "♨ Warm (39°C)"], ["hot", "🔥 Hot (42°C)"]]:
		var tb := Button.new()
		tb.text = td[1]
		tb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_style_button(tb, COL_CARD, COL_CEDAR, COL_BORDER, 12)
		tb.pressed.connect(_select_temp.bind(td[0]))
		temp_h.add_child(tb)
		temp_buttons[td[0]] = tb

	# ---- Right 3D Parlor Viewport + Floating Banner & View Buttons ----
	stage_container = Control.new()
	stage_container.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	stage_container.size_flags_vertical = Control.SIZE_EXPAND_FILL
	stage_container.clip_contents = true
	stage_container.resized.connect(_sync_viewport_update_mode)
	workspace.add_child(stage_container)

	var svc := SubViewportContainer.new()
	svc.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	svc.stretch = true
	svc.mouse_filter = Control.MOUSE_FILTER_IGNORE
	stage_container.add_child(svc)

	sub_viewport = SubViewport.new()
	sub_viewport.size = Vector2i(1280, 720)
	sub_viewport.own_world_3d = true
	sub_viewport.handle_input_locally = false
	sub_viewport.msaa_3d = Viewport.MSAA_4X
	sub_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	svc.add_child(sub_viewport)

	stage_3d = Foot3DStage.new()
	sub_viewport.add_child(stage_3d)

	overlay_2d = SpaOverlay2D.new()
	overlay_2d.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	overlay_2d.stage_3d = stage_3d
	overlay_2d.mouse_filter = Control.MOUSE_FILTER_PASS
	overlay_2d.gui_input.connect(_on_stage_gui_input)
	overlay_2d.mouse_entered.connect(func(): pointer_in_stage = true)
	overlay_2d.mouse_exited.connect(func(): pointer_in_stage = false; pointer_down = false; gesture.pointer_up(); active_toe_id = "")
	stage_container.add_child(overlay_2d)

	# Top Floating Stage Banner
	var banner := PanelContainer.new()
	banner.set_anchors_preset(Control.PRESET_TOP_WIDE)
	banner.offset_left = 44
	banner.offset_right = -44
	banner.offset_top = 12
	banner.offset_bottom = 74
	banner.add_theme_stylebox_override("panel", _make_box(Color(0.99, 0.96, 0.92, 0.92), COL_BORDER, 16, 16, 8))
	stage_container.add_child(banner)

	var bh := HBoxContainer.new()
	bh.add_theme_constant_override("separation", 12)
	banner.add_child(bh)
	var bv := VBoxContainer.new()
	bv.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bh.add_child(bv)
	banner_title_lbl = Label.new()
	banner_title_lbl.add_theme_font_size_override("font_size", 15)
	banner_title_lbl.add_theme_color_override("font_color", COL_CEDAR)
	bv.add_child(banner_title_lbl)
	banner_inst_lbl = Label.new()
	banner_inst_lbl.add_theme_font_size_override("font_size", 12)
	banner_inst_lbl.add_theme_color_override("font_color", COL_CEDAR_SOFT)
	bv.add_child(banner_inst_lbl)

	banner_prog_lbl = Label.new()
	banner_prog_lbl.add_theme_font_size_override("font_size", 16)
	banner_prog_lbl.add_theme_color_override("font_color", COL_MATCHA)
	bh.add_child(banner_prog_lbl)

	banner_flip_btn = Button.new()
	banner_flip_btn.text = "🔄 Flip View [F]"
	banner_flip_btn.visible = false
	_style_button(banner_flip_btn, COL_GOLD, Color.WHITE, COL_GOLD.darkened(0.15), 14)
	banner_flip_btn.pressed.connect(_toggle_view)
	bh.add_child(banner_flip_btn)

	banner_next_btn = Button.new()
	banner_next_btn.text = "Next Stage →"
	banner_next_btn.visible = false
	_style_button(banner_next_btn, COL_MATCHA, Color.WHITE, COL_MATCHA.darkened(0.15), 14)
	banner_next_btn.pressed.connect(_advance_stage)
	bh.add_child(banner_next_btn)

	# Bottom-Right Floating 3D Controls
	var ctrl_v := VBoxContainer.new()
	ctrl_v.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	ctrl_v.offset_left = -196
	ctrl_v.offset_right = -14
	ctrl_v.offset_top = -170
	ctrl_v.offset_bottom = -14
	ctrl_v.add_theme_constant_override("separation", 6)
	stage_container.add_child(ctrl_v)

	view_toggle_btn = Button.new()
	view_toggle_btn.text = "🦶 Sole View [F]"
	_style_button(view_toggle_btn, Color(0.99, 0.96, 0.92, 0.94), COL_CEDAR, COL_BORDER, 16)
	view_toggle_btn.pressed.connect(_toggle_view)
	ctrl_v.add_child(view_toggle_btn)

	tilt_toggle_btn = Button.new()
	tilt_toggle_btn.text = "📐 3D Angle: OFF [V]"
	_style_button(tilt_toggle_btn, Color(0.99, 0.96, 0.92, 0.94), COL_CEDAR, COL_BORDER, 16)
	tilt_toggle_btn.pressed.connect(_toggle_tilt)
	ctrl_v.add_child(tilt_toggle_btn)

	focus_toggle_btn = Button.new()
	focus_toggle_btn.text = "👣 Both Feet"
	_style_button(focus_toggle_btn, Color(0.99, 0.96, 0.92, 0.94), COL_CEDAR, COL_BORDER, 16)
	focus_toggle_btn.pressed.connect(_cycle_focus)
	ctrl_v.add_child(focus_toggle_btn)

	sense_toggle_btn = Button.new()
	sense_toggle_btn.text = "👁 Therapist Sense [T]"
	_style_button(sense_toggle_btn, Color(0.99, 0.96, 0.92, 0.94), COL_CEDAR, COL_BORDER, 16)
	sense_toggle_btn.pressed.connect(_toggle_sense)
	ctrl_v.add_child(sense_toggle_btn)

	# ---- Bottom 8-Tool Dock ----
	var dock := PanelContainer.new()
	dock.custom_minimum_size = Vector2(0, 74)
	dock.add_theme_stylebox_override("panel", _make_box(COL_BG, Color(0.24, 0.14, 0.10), 0, 14, 8))
	salon_screen.add_child(dock)

	var dh := HBoxContainer.new()
	dh.alignment = BoxContainer.ALIGNMENT_CENTER
	dh.add_theme_constant_override("separation", 8)
	dock.add_child(dh)

	for td in SpaData.get_tools():
		var tb := Button.new()
		tb.custom_minimum_size = Vector2(124, 54)
		tb.text = "%s %s\n[%s]" % [td["icon"], td["name"], td["key"]]
		tb.tooltip_text = td["desc"]
		_style_button(tb, Color("#56392a"), Color("#fbf0e4"), Color("#785542"), 12)
		tb.pressed.connect(_select_tool.bind(td["id"]))
		dh.add_child(tb)
		tool_buttons[td["id"]] = tb

# =========================================================================
# 3. SHOP & SESSION SUMMARY MODALS
# =========================================================================

func _build_shop_modal() -> void:
	shop_modal = ColorRect.new()
	shop_modal.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	shop_modal.color = Color(0.12, 0.06, 0.04, 0.65)
	shop_modal.visible = false
	add_child(shop_modal)

	var center := CenterContainer.new()
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	shop_modal.add_child(center)

	var panel := PanelContainer.new()
	panel.custom_minimum_size = Vector2(680, 520)
	panel.add_theme_stylebox_override("panel", _make_box(COL_WASHI, COL_BORDER, 20, 22, 18))
	center.add_child(panel)

	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 12)
	panel.add_child(v)

	var top := HBoxContainer.new()
	v.add_child(top)
	var title := Label.new()
	title.text = "🏮 Kyoto Spa Emporium · 道具店"
	title.add_theme_font_size_override("font_size", 22)
	title.add_theme_color_override("font_color", COL_CEDAR)
	top.add_child(title)
	var sp := Control.new()
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(sp)
	shop_yen_lbl = Label.new()
	shop_yen_lbl.add_theme_font_size_override("font_size", 16)
	shop_yen_lbl.add_theme_color_override("font_color", COL_GOLD)
	top.add_child(shop_yen_lbl)

	shop_list_box = VBoxContainer.new()
	shop_list_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	shop_list_box.add_theme_constant_override("separation", 8)
	v.add_child(shop_list_box)

	var close_btn := Button.new()
	close_btn.text = "Close Shop"
	_style_button(close_btn, COL_SAKURA, Color.WHITE, COL_SAKURA.darkened(0.15), 14)
	close_btn.pressed.connect(func(): shop_modal.visible = false)
	v.add_child(close_btn)

func _open_shop() -> void:
	shop_yen_lbl.text = "💴 ¥%d" % int(save_data.get("yen", 0))
	for c in shop_list_box.get_children():
		c.queue_free()
	var owned: Array = save_data.get("unlocked_upgrades", [])
	for up in SpaData.get_shop_upgrades():
		var row := PanelContainer.new()
		row.add_theme_stylebox_override("panel", _make_box(COL_CARD, COL_BORDER, 12, 12, 8))
		shop_list_box.add_child(row)
		var h := HBoxContainer.new()
		h.add_theme_constant_override("separation", 12)
		row.add_child(h)
		var info := VBoxContainer.new()
		info.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		h.add_child(info)
		var tl := Label.new()
		tl.text = "%s %s (%s)" % [up["icon"], up["name"], up["jp"]]
		tl.add_theme_font_size_override("font_size", 14)
		tl.add_theme_color_override("font_color", COL_CEDAR)
		info.add_child(tl)
		var dl := Label.new()
		dl.text = "%s — %s" % [up["desc"], up["effect"]]
		dl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		dl.add_theme_font_size_override("font_size", 11)
		dl.add_theme_color_override("font_color", COL_CEDAR_SOFT)
		info.add_child(dl)

		var btn := Button.new()
		var is_owned := owned.has(up["id"])
		var can_afford := int(save_data.get("yen", 0)) >= int(up["cost"])
		btn.text = "✓ Owned" if is_owned else "Buy ¥%d" % int(up["cost"])
		btn.disabled = is_owned or not can_afford
		_style_button(btn, COL_MATCHA_SOFT if is_owned else (COL_GOLD if can_afford else COL_WASHI_WARM), COL_CEDAR, COL_BORDER, 12)
		btn.pressed.connect(_buy_upgrade.bind(up))
		h.add_child(btn)
	shop_modal.visible = true

func _buy_upgrade(up: Dictionary) -> void:
	var cost := int(up["cost"])
	if int(save_data.get("yen", 0)) < cost:
		return
	var owned: Array = save_data.get("unlocked_upgrades", [])
	if owned.has(up["id"]):
		return
	save_data["yen"] = int(save_data["yen"]) - cost
	owned.append(up["id"])
	save_data["unlocked_upgrades"] = owned
	SaveManager.save_state(save_data)
	audio.play_stage_chime()
	_refresh_lobby()
	_open_shop()

func _build_summary_modal() -> void:
	summary_modal = ColorRect.new()
	summary_modal.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	summary_modal.color = Color(0.12, 0.06, 0.04, 0.70)
	summary_modal.visible = false
	add_child(summary_modal)

	var center := CenterContainer.new()
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	summary_modal.add_child(center)

	var panel := PanelContainer.new()
	panel.custom_minimum_size = Vector2(540, 360)
	panel.add_theme_stylebox_override("panel", _make_box(COL_WASHI, COL_BORDER, 22, 26, 22))
	center.add_child(panel)

	var v := VBoxContainer.new()
	v.alignment = BoxContainer.ALIGNMENT_CENTER
	v.add_theme_constant_override("separation", 14)
	panel.add_child(v)

	summary_rank_lbl = Label.new()
	summary_rank_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	summary_rank_lbl.add_theme_font_size_override("font_size", 32)
	summary_rank_lbl.add_theme_color_override("font_color", COL_SAKURA)
	v.add_child(summary_rank_lbl)

	summary_quote_lbl = Label.new()
	summary_quote_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	summary_quote_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	summary_quote_lbl.add_theme_font_size_override("font_size", 14)
	summary_quote_lbl.add_theme_color_override("font_color", COL_CEDAR)
	v.add_child(summary_quote_lbl)

	summary_stats_lbl = Label.new()
	summary_stats_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	summary_stats_lbl.add_theme_font_size_override("font_size", 15)
	summary_stats_lbl.add_theme_color_override("font_color", COL_MATCHA)
	v.add_child(summary_stats_lbl)

	var back := Button.new()
	back.text = "Return to Salon Lobby"
	_style_button(back, COL_SAKURA, Color.WHITE, COL_SAKURA.darkened(0.15), 16)
	back.pressed.connect(func(): summary_modal.visible = false; _show_lobby())
	v.add_child(back)

# =========================================================================
# 4. SESSION LIFECYCLE & GAMEPLAY PHYSICS
# =========================================================================

func _sync_viewport_update_mode() -> void:
	if not sub_viewport:
		return
	var can_render: bool = in_session and salon_screen != null and salon_screen.visible \
		and stage_container != null and stage_container.size.x >= 64.0 and stage_container.size.y >= 64.0
	var target_mode := SubViewport.UPDATE_WHEN_VISIBLE if can_render else SubViewport.UPDATE_DISABLED
	if sub_viewport.render_target_update_mode != target_mode:
		sub_viewport.render_target_update_mode = target_mode

func _show_lobby() -> void:
	in_session = false
	salon_screen.visible = false
	_sync_viewport_update_mode()
	summary_modal.visible = false
	lobby_screen.visible = true
	_refresh_lobby()

func _start_session(cid: String, chosen_mode: String) -> void:
	client = SpaData.get_client_by_id(cid)
	mode = chosen_mode
	in_session = true
	lobby_screen.visible = false
	summary_modal.visible = false
	salon_screen.visible = true
	_sync_viewport_update_mode()

	stage_id = "oil_glide" if mode == "free" else "soak"
	tool_id = "oil_glide" if mode == "free" else "soak_hand"
	oil_id = client["favorite_oil"] if mode == "free" else "sakura"
	water_temp = "warm"
	view_mode = "sole"
	foot_focus_mode = "both"
	show_sense = false
	pressure = float(client["ideal_pressure"])
	pressure_slider.value = pressure
	bliss = 18.0
	expression = "neutral"
	expression_timer = 0.0
	soak_warmth = 20.0 if _has_upgrade("golden_hinoki") else 0.0
	towel_dryness = 0.0
	soak_towel_phase = false
	oil_match_bonus = (oil_id == client["favorite_oil"])
	temp_match_bonus = (water_temp == client["preferred_temp"])
	wince_count = 0
	tickle_count = 0
	active_toe_id = ""
	gesture.reset()

	zones = {"left": _empty_zones(), "right": _empty_zones()}
	knots.clear()
	for i in range(client["knots"].size()):
		var tpl: Dictionary = client["knots"][i]
		knots.append({
			"id": "knot-%d" % i,
			"name": tpl["name"],
			"foot": tpl["foot"],
			"view": tpl["view"],
			"lx": float(tpl["lx"]),
			"ly": float(tpl["ly"]),
			"ideal_p": float(tpl["ideal_p"]),
			"tension": 100.0,
			"released": false,
		})

	reflex_points = SpaData.create_reflexology_points(client["structure"]["id"])
	toes.clear()
	var toe_names := ["Big Toe", "Second Toe", "Middle Toe", "Fourth Toe", "Pinky Toe"]
	for side in ["left", "right"]:
		for k in range(5):
			toes.append({
				"id": "%s-toe-%d" % [side, k],
				"name": "%s %s" % [side.capitalize(), toe_names[k]],
				"foot": side,
				"toe_index": k,
				"stretch": 0.0,
				"released": false,
				"offset_x": 0.0,
				"offset_y": 0.0,
			})

	stage_3d.load_client(client)
	stage_3d.view_mode = view_mode
	stage_3d.focus_mode = foot_focus_mode
	stage_3d.set_stage_visuals(stage_id, 1.0 if stage_id == "soak" else 0.0)

	dialogue_lbl.text = client["complaint"]
	_update_hud()

func _empty_zones() -> Dictionary:
	var d := {}
	for z in ["heel", "arch", "outer_edge", "ball", "toes", "instep"]:
		d[z] = {"oil": 0.0, "warmth": 0.0, "stone": 0.0}
	return d

func _has_upgrade(uid: String) -> bool:
	return (save_data.get("unlocked_upgrades", []) as Array).has(uid)

func _say(text: String, mood: String = "happy") -> void:
	if dialogue_cooldown > 0.0 and mood != "wince":
		return
	dialogue_lbl.text = text
	dialogue_cooldown = 1.6
	_set_expression(mood, 3.0)

func _pick_line(key: String) -> String:
	var bank: Dictionary = client["dialogue"]
	var arr: Variant = bank.get(key, [""])
	if arr is Array and arr.size() > 0:
		return str(arr[randi() % arr.size()])
	return str(arr)

func _set_expression(mood: String, dur: float = 2.6) -> void:
	expression = mood
	expression_timer = dur

func _show_tech_feedback(msg: String, is_bonus: bool) -> void:
	tech_pill_lbl.text = msg
	tech_pill_panel.visible = true
	tech_pill_panel.add_theme_stylebox_override(
		"panel",
		_make_box(COL_MATCHA_SOFT if is_bonus else COL_SAKURA_SOFT, COL_MATCHA if is_bonus else COL_SAKURA, 12, 8, 4),
	)
	tech_pill_lbl.add_theme_color_override("font_color", COL_MATCHA if is_bonus else COL_SAKURA)
	tech_feedback_timer = 2.4

func _select_oil(oid: String) -> void:
	oil_id = oid
	oil_match_bonus = (oid == client["favorite_oil"])
	if oil_match_bonus:
		_say(_pick_line("soak_good"), "happy")
		bliss = minf(100.0, bliss + 4.0)
	else:
		_say(_pick_line("wrong_oil"), "neutral")
	_update_hud()

func _select_temp(t: String) -> void:
	water_temp = t
	temp_match_bonus = (t == client["preferred_temp"])
	if temp_match_bonus:
		bliss = minf(100.0, bliss + 3.0)
	_update_hud()

func _select_tool(tid: String) -> void:
	if tid == "jade_roller" and mode == "career" and not _has_upgrade("jade_roller"):
		_show_tech_feedback("Buy Kyoto Jade Roller in Spa Emporium!", false)
		return
	tool_id = tid
	active_toe_id = ""
	_update_hud()

func _toggle_view() -> void:
	view_mode = "top" if view_mode == "sole" else "sole"
	stage_3d.view_mode = view_mode
	active_toe_id = ""
	auto_flip_timer = 0.0
	_update_hud()

func _toggle_tilt() -> void:
	stage_3d.tilt_enabled = not stage_3d.tilt_enabled
	_update_hud()

func _cycle_focus() -> void:
	foot_focus_mode = "left" if foot_focus_mode == "both" else ("right" if foot_focus_mode == "left" else "both")
	stage_3d.focus_mode = foot_focus_mode
	_update_hud()

func _toggle_sense() -> void:
	show_sense = not show_sense
	_update_hud()

func _toggle_mute() -> void:
	audio.set_muted(not audio.muted)
	save_data["muted"] = audio.muted
	SaveManager.save_state(save_data)
	_update_hud()

func _unhandled_input(event: InputEvent) -> void:
	if not in_session:
		return
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_F: _toggle_view()
			KEY_V: _toggle_tilt()
			KEY_T: _toggle_sense()
			KEY_M: _toggle_mute()
			KEY_UP, KEY_EQUAL:
				pressure = clampf(snappedf(pressure + 0.2, 0.1), 1.0, 4.0)
				pressure_slider.value = pressure
				_update_hud()
			KEY_DOWN, KEY_MINUS:
				pressure = clampf(snappedf(pressure - 0.2, 0.1), 1.0, 4.0)
				pressure_slider.value = pressure
				_update_hud()
			KEY_1: _select_tool("soak_hand")
			KEY_2: _select_tool("towel")
			KEY_3: _select_tool("oil_glide")
			KEY_4: _select_tool("knead_thumbs")
			KEY_5: _select_tool("shiatsu_point")
			KEY_6: _select_tool("toe_stretch")
			KEY_7: _select_tool("hot_stone")
			KEY_8: _select_tool("jade_roller")

func _on_stage_gui_input(event: InputEvent) -> void:
	if not in_session:
		return
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			pressure = clampf(snappedf(pressure + 0.2, 0.1), 1.0, 4.0)
			pressure_slider.value = pressure
			_update_hud()
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			pressure = clampf(snappedf(pressure - 0.2, 0.1), 1.0, 4.0)
			pressure_slider.value = pressure
			_update_hud()
		elif mb.button_index == MOUSE_BUTTON_RIGHT:
			rmb_boost = mb.pressed
			_update_hud()
		elif mb.button_index == MOUSE_BUTTON_LEFT:
			pointer_pos = mb.position
			if mb.pressed:
				pointer_down = true
				gesture.pointer_down(mb.position, session_time)
				if tool_id == "toe_stretch":
					_try_grab_toe(mb.position)
			else:
				pointer_down = false
				gesture.pointer_up()
				active_toe_id = ""
	elif event is InputEventMouseMotion:
		var mm := event as InputEventMouseMotion
		pointer_pos = mm.position
		gesture.pointer_move(mm.position, session_time)

func _try_grab_toe(screen_pos: Vector2) -> void:
	var best_id := ""
	var best_d := 44.0
	for tj in toes:
		var sp := stage_3d.project_toe_to_screen(tj["foot"], int(tj["toe_index"]))
		var d := sp.distance_to(screen_pos)
		if d < best_d:
			best_d = d
			best_id = tj["id"]
	if best_id != "":
		active_toe_id = best_id
		toe_grab_origin = screen_pos

func _process(delta: float) -> void:
	if not in_session:
		return
	_sync_viewport_update_mode()

	session_time += delta
	breath_phase = fmod(breath_phase + delta * 1.45, TAU)
	dialogue_cooldown = maxf(0.0, dialogue_cooldown - delta)
	tickle_twitch = maxf(0.0, tickle_twitch - delta * 2.4)
	stamp_throttle = maxf(0.0, stamp_throttle - delta)
	particle_throttle = maxf(0.0, particle_throttle - delta)

	if expression_timer > 0.0:
		expression_timer -= delta
		if expression_timer <= 0.0:
			expression = "bliss" if bliss >= 78.0 else ("happy" if bliss >= 45.0 else "neutral")

	if tech_feedback_timer > 0.0:
		tech_feedback_timer -= delta
		if tech_feedback_timer <= 0.0:
			tech_pill_panel.visible = false

	# Spring toes back cleanly when not actively pulled
	for tj in toes:
		if tj["id"] != active_toe_id:
			tj["offset_x"] = lerpf(float(tj["offset_x"]), 0.0, minf(1.0, delta * 12.0))
			tj["offset_y"] = lerpf(float(tj["offset_y"]), 0.0, minf(1.0, delta * 12.0))

	# Raycast mouse directly against the real MakeHuman 3D foot trimesh!
	last_hit = stage_3d.raycast_pointer(pointer_pos) if pointer_in_stage else {"hit": false}
	var eff_p := clampf(pressure + (0.8 if rmb_boost else 0.0), 1.0, 4.0)

	var metrics := gesture.evaluate(session_time, delta)
	if pointer_down:
		_process_active_massage(delta, metrics, eff_p)
	else:
		audio.set_rub_foley(0.0)

	# Auto-flip helper in Stage 3 if all knots on the current view are cleared!
	if mode == "career" and stage_id == "knead_knots":
		var rem_here := 0
		var rem_other := 0
		for k in knots:
			if not k["released"]:
				if k["view"] == view_mode:
					rem_here += 1
				else:
					rem_other += 1
		if rem_here == 0 and rem_other > 0:
			auto_flip_timer += delta
			if auto_flip_timer > 1.1:
				_toggle_view()
				_show_tech_feedback("Auto-flipped to finish remaining knot!", true)

	# Update 3D stage & 2D overlay
	var uv := Vector2(pointer_pos.x / maxf(1.0, stage_container.size.x), pointer_pos.y / maxf(1.0, stage_container.size.y))
	stage_3d.update_stage(delta, uv, pointer_down, last_hit, eff_p, tickle_twitch, toes, active_toe_id)

	overlay_2d.view_mode = view_mode
	overlay_2d.stage_id = stage_id
	overlay_2d.tool_id = tool_id
	overlay_2d.show_sense = show_sense
	overlay_2d.breath_phase = breath_phase
	overlay_2d.pointer_pos = pointer_pos
	overlay_2d.pointer_in_area = pointer_in_stage
	overlay_2d.pointer_down = pointer_down
	overlay_2d.pressure = eff_p
	overlay_2d.knots = knots
	overlay_2d.reflex_points = reflex_points
	overlay_2d.toes = toes
	overlay_2d.active_toe_id = active_toe_id
	overlay_2d.step_particles(delta)

	_update_hud()

func _process_active_massage(delta: float, m: Dictionary, eff_p: float) -> void:
	var speed: float = float(m["smooth_speed"])
	var struct_info: Dictionary = client["structure"]
	var oils := SpaData.get_oils()
	var oil_col: Color = oils[oil_id]["petal"]

	# Toe Stretch works directly in screen space even slightly past the toe tip!
	if tool_id == "toe_stretch":
		if active_toe_id == "":
			_try_grab_toe(pointer_pos)
		for tj in toes:
			if tj["id"] == active_toe_id:
				var drag := pointer_pos - toe_grab_origin
				tj["offset_x"] = clampf(drag.x / 72.0, -0.45, 0.45)
				tj["offset_y"] = clampf(drag.y / 72.0, -0.85, 0.25)
				var pull_up := maxf(0.0, -drag.y)
				if pull_up > 18.0:
					tj["stretch"] = minf(1.0, float(tj["stretch"]) + delta * 1.45)
					if float(tj["stretch"]) >= 1.0 and not tj["released"]:
						tj["released"] = true
						bliss = minf(100.0, bliss + 4.5)
						audio.play_toe_pop()
						_say(_pick_line("toe_pop"), "happy")
						for _i in range(6):
							overlay_2d.spawn_particle(pointer_pos, "petal", oil_col)
						active_toe_id = ""
		return

	if not last_hit.get("hit", false):
		audio.set_rub_foley(0.0)
		return

	var foot: String = last_hit["foot"]
	var lx: float = float(last_hit["lx"])
	var ly: float = float(last_hit["ly"])
	var zone: String = last_hit["zone"]
	var tol_bonus := 0.25 if _has_upgrade("master_shiatsu") else 0.0
	if tool_id == "jade_roller":
		tol_bonus += 0.22

	audio.set_rub_foley(clampf(speed / 360.0, 0.15, 0.9))

	match tool_id:
		"soak_hand":
			if speed > 22.0:
				var mult := (1.25 if oil_match_bonus else 1.0) * (1.20 if temp_match_bonus else 1.0)
				soak_warmth = minf(100.0, soak_warmth + delta * (14.0 + float(m["circularity"]) * 18.0) * mult)
				bliss = minf(100.0, bliss + delta * 2.2)
				if soak_warmth >= 100.0 and not soak_towel_phase:
					soak_towel_phase = true
					_select_tool("towel")
					_say(_pick_line("soak_good"), "happy")
				if particle_throttle <= 0.0:
					particle_throttle = 0.09
					overlay_2d.spawn_particle(pointer_pos, "bubble", Color(0.84, 0.94, 1.0))

		"towel":
			if speed > 30.0:
				towel_dryness = minf(100.0, towel_dryness + delta * (24.0 + float(m["sweep_energy"]) * 28.0))
				bliss = minf(100.0, bliss + delta * 1.6)
				if particle_throttle <= 0.0:
					particle_throttle = 0.11
					overlay_2d.spawn_particle(pointer_pos, "steam", Color(1.0, 0.97, 0.92))

		"oil_glide", "jade_roller":
			if speed > 18.0:
				var pe := GestureEngine.evaluate_pressure(eff_p, float(client["ideal_pressure"]), float(client["ticklishness"]), tol_bonus + 0.18)
				if pe["status"] == "ticklish" and speed > float(struct_info["max_comfort_speed"]):
					tickle_twitch = 1.0
					tickle_count += 1
					_say(_pick_line("ticklish"), "ticklish")
					return
				var cov_mult := 1.35 if _has_upgrade("camellia_elixir") else 1.0
				# Structure-specific technique bonus!
				if struct_info["id"] == "high_arch" and zone == "arch":
					cov_mult *= 1.55
					_show_tech_feedback("🩰 Pointe Arch Sweep ×1.55!", true)
				elif struct_info["id"] == "broad_flat" and eff_p >= 2.5:
					cov_mult *= 1.55
					_show_tech_feedback("⚡ Firm Sprinter Strip ×1.55!", true)
				elif struct_info["id"] == "petite_soft" and speed <= float(struct_info["max_comfort_speed"]):
					cov_mult *= 1.75
					_show_tech_feedback("☁️ Silky Slow Flow ×1.75!", true)
				elif struct_info["id"] == "long_narrow" and view_mode == "top":
					cov_mult *= 1.80
					_show_tech_feedback("🌿 Seiza Instep Glide ×1.80!", true)

				var zstate: Dictionary = zones[foot][zone]
				zstate["oil"] = minf(100.0, float(zstate["oil"]) + delta * (26.0 + float(m["glide_quality"]) * 34.0) * cov_mult)
				bliss = minf(100.0, bliss + delta * 2.5 * float(pe["accuracy"]))

				if stamp_throttle <= 0.0:
					stamp_throttle = 0.055
					stage_3d.paint_surface_stamp(foot, lx, ly, view_mode, "oil", 0.24, 0.72)
				if particle_throttle <= 0.0:
					particle_throttle = 0.10
					overlay_2d.spawn_particle(pointer_pos, "oil", oil_col)

				# Jade roller also gently melts knots in Stage 3!
				if tool_id == "jade_roller":
					_apply_knot_work(delta, foot, lx, ly, m, eff_p, tol_bonus, 0.85)

		"knead_thumbs":
			_apply_knot_work(delta, foot, lx, ly, m, eff_p, tol_bonus, 1.0)

		"shiatsu_point":
			for rp in reflex_points:
				if rp["done"] or rp["foot"] != foot or rp["view"] != view_mode:
					continue
				var d := Vector2(lx - float(rp["lx"]), ly - float(rp["ly"])).length()
				if d < 0.22:
					var pe := GestureEngine.evaluate_pressure(eff_p, float(client["ideal_pressure"]), float(client["ticklishness"]), tol_bonus)
					if pe["status"] == "too_hard":
						wince_count += 1
						_say(_pick_line("too_hard"), "wince")
						return
					var breath_mult := 1.0
					if struct_info["stage4_breath_sync"]:
						var exhale_align := 0.5 + 0.5 * sin(breath_phase)
						breath_mult = 0.65 + 0.85 * exhale_align
						if exhale_align > 0.72:
							_show_tech_feedback("🌿 Breath-Synced Meridian Hold!", true)
					rp["hold"] = minf(1.0, float(rp["hold"]) + delta * 0.82 * float(pe["accuracy"]) * breath_mult)
					if stamp_throttle <= 0.0:
						stamp_throttle = 0.10
						stage_3d.paint_surface_stamp(foot, lx, ly, view_mode, "warmth", 0.20, 0.55)
					if float(rp["hold"]) >= 1.0:
						rp["hold"] = 0.0
						rp["pulses"] = int(rp["pulses"]) + 1
						audio.play_bowl(440.0 + float(rp["pulses"]) * 65.0, 0.22)
						bliss = minf(100.0, bliss + 5.5)
						if int(rp["pulses"]) >= int(rp["req"]):
							rp["done"] = true
							_say(_pick_line("reflex_hit"), "bliss")
						for _i in range(6):
							overlay_2d.spawn_particle(pointer_pos, "spark", Color(1.0, 0.88, 0.48))

		"hot_stone":
			if speed > 16.0:
				var st_mult := 1.40 if _has_upgrade("volcanic_basalt") else 1.0
				var zstate: Dictionary = zones[foot][zone]
				zstate["stone"] = minf(100.0, float(zstate["stone"]) + delta * (28.0 + float(m["glide_quality"]) * 32.0) * st_mult)
				bliss = minf(100.0, bliss + delta * 3.4 * st_mult)
				if stamp_throttle <= 0.0:
					stamp_throttle = 0.055
					stage_3d.paint_surface_stamp(foot, lx, ly, view_mode, "stone", 0.26, 0.68)
				if particle_throttle <= 0.0:
					particle_throttle = 0.10
					overlay_2d.spawn_particle(pointer_pos, "warm", Color(1.0, 0.64, 0.42))
				if randf() < delta * 0.4:
					_say(_pick_line("stone_bliss"), "sleepy")

func _apply_knot_work(delta: float, foot: String, lx: float, ly: float, m: Dictionary, eff_p: float, tol_bonus: float, tool_mult: float) -> void:
	var struct_info: Dictionary = client["structure"]
	for k in knots:
		if k["released"] or k["foot"] != foot or k["view"] != view_mode:
			continue
		var d := Vector2(lx - float(k["lx"]), ly - float(k["ly"])).length()
		if d < 0.24:
			var pe := GestureEngine.evaluate_pressure(eff_p, float(k["ideal_p"]), float(client["ticklishness"]), tol_bonus)
			if pe["status"] == "ticklish":
				tickle_twitch = 0.9
				tickle_count += 1
				_say(_pick_line("ticklish"), "ticklish")
				return
			if pe["status"] == "too_hard":
				wince_count += 1
				_say(_pick_line("too_hard"), "wince")
				return
			var circ: float = float(m["circularity"])
			var hold_d: float = float(m["still_hold_duration"])
			var tech_mult := 1.0
			if struct_info["stage3_tight_circles"]:
				tech_mult = 1.45 if circ > 0.35 else 0.72
				if circ > 0.40:
					_show_tech_feedback("🩰 Tight Pointe Circle ×1.45!", true)
			elif struct_info["stage3_deep_hold"]:
				tech_mult = 1.45 if (eff_p >= 3.3 or hold_d > 0.35) else 0.75
				if eff_p >= 3.3:
					_show_tech_feedback("⚡ Deep Sprinter Shiatsu ×1.45!", true)
			var up_mult := 1.30 if _has_upgrade("master_shiatsu") else 1.0
			var motion_power := 14.0 + circ * 42.0 + (18.0 if hold_d > 0.3 else 0.0)
			k["tension"] = maxf(0.0, float(k["tension"]) - delta * motion_power * float(pe["accuracy"]) * tech_mult * up_mult * tool_mult)
			bliss = minf(100.0, bliss + delta * 3.0)
			if stamp_throttle <= 0.0:
				stamp_throttle = 0.08
				stage_3d.paint_surface_stamp(foot, lx, ly, view_mode, "warmth", 0.22, 0.50)
			if float(k["tension"]) <= 0.0:
				k["released"] = true
				audio.play_knot_release()
				bliss = minf(100.0, bliss + 8.0)
				_say(_pick_line("knot_done"), "bliss")
				for _i in range(10):
					overlay_2d.spawn_particle(pointer_pos, "petal", Color(1.0, 0.68, 0.78))
			elif randf() < delta * 0.6:
				_say(_pick_line("knot_sweet"), "happy")

func _compute_stage_status() -> Dictionary:
	if mode == "free":
		return {
			"title": "Free Relaxation · %s 自由施術" % client["name"],
			"inst": "Pick any oil, tool, view [F], 3D angle [V], or pressure and massage freely at your own pace!",
			"prog": int(round(bliss)),
			"ready": false,
			"needs_flip": false,
		}

	match stage_id:
		"soak":
			var p := int(round(soak_warmth * 0.65 + towel_dryness * 0.35))
			var inst := "Swirl warm water with [1] Soak Swirl (%d%%)" % int(soak_warmth) if not soak_towel_phase else "Pat both feet dry with [2] Warm Towel (%d%%)" % int(towel_dryness)
			return {"title": "Stage 1 · Hinoki Herbal Footbath 檜足湯", "inst": inst, "prog": p, "ready": soak_warmth >= 95.0 and towel_dryness >= 85.0, "needs_flip": false}
		"oil_glide":
			var sum_o := 0.0
			var cnt := 0
			for s in ["left", "right"]:
				for z in ["heel", "arch", "outer_edge", "ball", "toes"]:
					sum_o += float(zones[s][z]["oil"])
					cnt += 1
				if client["structure"]["stage2_needs_top"]:
					sum_o += float(zones[s]["instep"]["oil"])
					cnt += 1
			var avg := int(round(sum_o / maxf(1.0, float(cnt))))
			var needs_top: bool = client["structure"]["stage2_needs_top"] and view_mode == "sole" and avg >= 60
			return {"title": "Stage 2 · Aromatic Oil Effleurage アロマ塗布", "inst": "Glide long smooth strokes with [3] Oil Glide across both feet" + (" (and flip [F] for Top Insteps!)" if client["structure"]["stage2_needs_top"] else ""), "prog": avg, "ready": avg >= 78, "needs_flip": needs_top}
		"knead_knots":
			var done := 0
			var rem_other := 0
			for k in knots:
				if k["released"]:
					done += 1
				elif k["view"] != view_mode:
					rem_other += 1
			var pct := int(round((float(done) / maxf(1.0, float(knots.size()))) * 100.0))
			var rem_here := knots.size() - done - rem_other
			return {"title": "Stage 3 · Deep Muscle Knot Kneading 揉みほぐし", "inst": "Melt all %d tension knots with [4] Knead Thumbs (%d/%d released)" % [knots.size(), done, knots.size()], "prog": pct, "ready": done >= knots.size(), "needs_flip": rem_here == 0 and rem_other > 0}
		"reflexology":
			var rp_done := 0
			for rp in reflex_points:
				if rp["done"]: rp_done += 1
			var toe_done := 0
			for tj in toes:
				if tj["released"]: toe_done += 1
			var rp_t := int(client["structure"]["stage4_reflex_target"])
			var toe_t := int(client["structure"]["stage4_toe_target"])
			var pct := int(round((minf(1.0, float(rp_done) / float(rp_t)) * 0.55 + minf(1.0, float(toe_done) / float(toe_t)) * 0.45) * 100.0))
			return {"title": "Stage 4 · Ashitsubo Reflexology & 3D Toe Stretch 足つぼ", "inst": "Pulse %d/%d meridians ([5] Shiatsu) & stretch %d/%d 3D toes ([6] Toe Stretch)" % [rp_done, rp_t, toe_done, toe_t], "prog": pct, "ready": rp_done >= rp_t and toe_done >= toe_t, "needs_flip": false}
		"hot_stone":
			var sum_s := 0.0
			for s in ["left", "right"]:
				for z in ["heel", "arch", "outer_edge", "ball", "toes"]:
					sum_s += float(zones[s][z]["stone"])
			var avg := int(round(sum_s / 10.0))
			return {"title": "Stage 5 · Mt. Fuji Hot Stone Finale 温石仕上げ", "inst": "Glide heated basalt stones [7] smoothly across both feet to seal in warmth", "prog": avg, "ready": avg >= 75, "needs_flip": false}
	return {"title": "Complete", "inst": "", "prog": 100, "ready": false, "needs_flip": false}

func _advance_stage() -> void:
	audio.play_stage_chime()
	match stage_id:
		"soak":
			stage_id = "oil_glide"
			tool_id = "oil_glide"
			stage_3d.set_stage_visuals(stage_id, 0.0)
			_say(_pick_line("oil_good"), "happy")
		"oil_glide":
			stage_id = "knead_knots"
			tool_id = "knead_thumbs"
			show_sense = true
		"knead_knots":
			stage_id = "reflexology"
			tool_id = "shiatsu_point"
			show_sense = true
		"reflexology":
			stage_id = "hot_stone"
			tool_id = "hot_stone"
			show_sense = false
		"hot_stone":
			_finish_session()
			return
	_update_hud()

func _finish_session() -> void:
	stage_id = "complete"
	var score := clampi(int(round(bliss + (8.0 if oil_match_bonus else 0.0) + (5.0 if temp_match_bonus else 0.0) - float(wince_count) * 4.0)), 45, 100)
	var rank := "S" if score >= 90 else ("A" if score >= 78 else ("B" if score >= 62 else "C"))
	var base_fee := int(client["base_fee"])
	var tip_mult := 1.35 if _has_upgrade("golden_hinoki") else 1.0
	var tip := int(round(float(base_fee) * (0.45 if rank == "S" else (0.28 if rank == "A" else 0.14)) * tip_mult))
	var total_yen := base_fee + tip

	save_data["yen"] = int(save_data.get("yen", 0)) + total_yen
	save_data["day"] = int(save_data.get("day", 1)) + 1
	save_data["total_sessions"] = int(save_data.get("total_sessions", 0)) + 1
	var hearts: Dictionary = save_data.get("client_hearts", {})
	if rank == "S" or rank == "A":
		hearts[client["id"]] = mini(5, int(hearts.get(client["id"], 0)) + 1)
		save_data["client_hearts"] = hearts
	SaveManager.save_state(save_data)

	summary_rank_lbl.text = "🌸 Session Complete · Rank %s (%d/100)" % [rank, score]
	summary_quote_lbl.text = "\"%s\"" % str(client["dialogue"]["finish_s" if rank == "S" else ("finish_a" if rank == "A" else "finish_b")])
	summary_stats_lbl.text = "Base Fee: ¥%d  +  Tip: ¥%d  =  Total Earned: ¥%d\nClient Bliss: %d%%" % [base_fee, tip, total_yen, int(round(bliss))]
	summary_modal.visible = true

func _update_hud() -> void:
	if not in_session:
		return
	header_yen_lbl.text = "💴 ¥%d" % int(save_data.get("yen", 0))
	header_mute_btn.text = "🔇 Muted" if audio.muted else "🎵 Audio"

	# Update emotion portrait & mood badge
	var p_path: String = client["portraits"].get(expression, client["portraits"]["neutral"])
	portrait_tex.texture = _load_tex(p_path)
	var mood_labels := {
		"neutral": "🍵 Settling In",
		"happy": "🌸 Relaxed",
		"bliss": "✨ Pure Bliss",
		"ticklish": "😆 Ticklish!",
		"wince": "😣 Too Firm!",
		"sleepy": "☁️ Cozy & Dreamy",
	}
	mood_badge_lbl.text = mood_labels.get(expression, "🍵 Settling In")

	guest_name_lbl.text = client["name"]
	guest_jp_lbl.text = client["jp"]
	var st: Dictionary = client["structure"]
	struct_title_lbl.text = "%s %s" % [st["icon"], st["name"]]
	struct_jp_lbl.text = st["jp"]
	struct_note_lbl.text = st["anatomy_note"]
	struct_tech_lbl.text = "✦ " + st["technique_summary"]

	bliss_val_lbl.text = "%d%%" % int(round(bliss))
	bliss_bar.value = bliss

	var eff_p := clampf(pressure + (0.8 if rmb_boost else 0.0), 1.0, 4.0)
	var p_word := "Feather" if eff_p < 1.6 else ("Gentle" if eff_p < 2.4 else ("Firm" if eff_p < 3.3 else "Deep Shiatsu"))
	pressure_val_lbl.text = "%s (%.1f)%s" % [p_word, eff_p, " +RMB" if rmb_boost else ""]

	# Stepper pills
	var order := ["soak", "oil_glide", "knead_knots", "reflexology", "hot_stone"]
	var cur_idx := order.find(stage_id)
	for i in range(order.size()):
		var sid: String = order[i]
		var pd: Dictionary = stepper_pills[sid]
		var pnl: PanelContainer = pd["panel"]
		var lbl: Label = pd["label"]
		if mode == "free":
			pnl.add_theme_stylebox_override("panel", _make_box(COL_SAKURA_SOFT, COL_SAKURA, 14, 10, 4))
			lbl.add_theme_color_override("font_color", COL_SAKURA)
		elif i < cur_idx:
			pnl.add_theme_stylebox_override("panel", _make_box(COL_MATCHA_SOFT, COL_MATCHA, 14, 10, 4))
			lbl.add_theme_color_override("font_color", COL_MATCHA)
		elif i == cur_idx:
			pnl.add_theme_stylebox_override("panel", _make_box(COL_SAKURA_SOFT, COL_SAKURA, 14, 10, 4))
			lbl.add_theme_color_override("font_color", COL_SAKURA)
		else:
			pnl.add_theme_stylebox_override("panel", _make_box(COL_WASHI_WARM, Color.TRANSPARENT, 14, 10, 4))
			lbl.add_theme_color_override("font_color", COL_CEDAR_SOFT)

	# Banner status
	var status := _compute_stage_status()
	banner_title_lbl.text = status["title"]
	banner_inst_lbl.text = status["inst"]
	banner_prog_lbl.text = "%d%%" % int(status["prog"])
	banner_next_btn.visible = bool(status["ready"])
	banner_next_btn.text = "Finish Ritual ✨" if stage_id == "hot_stone" else "Next Stage →"
	banner_flip_btn.visible = bool(status["needs_flip"])

	# Oil / Temp / Tool highlights
	for oid in oil_buttons.keys():
		var b: Button = oil_buttons[oid]
		var active: bool = (str(oid) == oil_id)
		_style_button(b, COL_SAKURA_SOFT if active else COL_CARD, COL_CEDAR, COL_SAKURA if active else COL_BORDER, 12)
	for tid in temp_buttons.keys():
		var b: Button = temp_buttons[tid]
		var active: bool = (str(tid) == water_temp)
		_style_button(b, COL_SAKURA_SOFT if active else COL_CARD, COL_CEDAR, COL_SAKURA if active else COL_BORDER, 12)
	for tid in tool_buttons.keys():
		var b: Button = tool_buttons[tid]
		var active: bool = (str(tid) == tool_id)
		_style_button(b, COL_WASHI if active else Color("#56392a"), COL_CEDAR if active else Color("#fbf0e4"), COL_GOLD if active else Color("#785542"), 12)

	# Floating 3D controls
	view_toggle_btn.text = "🦶 Sole View [F]" if view_mode == "sole" else "🩰 Top Instep [F]"
	tilt_toggle_btn.text = "📐 3D Angle: ON [V]" if stage_3d.tilt_enabled else "📐 3D Angle: OFF [V]"
	focus_toggle_btn.text = "👣 Both Feet" if foot_focus_mode == "both" else ("🦶 Left Only" if foot_focus_mode == "left" else "🦶 Right Only")
	sense_toggle_btn.text = "👁 Sense: ON [T]" if show_sense else "👁 Therapist Sense [T]"
