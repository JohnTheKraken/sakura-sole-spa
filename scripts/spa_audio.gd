class_name SpaAudio
extends Node

## Procedural Kyoto spa soundscape & tactile massage foley synthesizer (zero external audio files needed).
## Synthesizes pentatonic koto plucks, singing-bowl meridian chimes, crisp toe-release pops,
## warm knot-melt chords, and subtle bamboo wind chimes via AudioStreamGenerator.

const SAMPLE_RATE := 22050.0
const PENTATONIC := [261.63, 293.66, 329.63, 392.00, 440.00, 523.25, 587.33, 659.25]

var _player: AudioStreamPlayer
var _playback: AudioStreamGeneratorPlayback
var _voices: Array[Dictionary] = []
var _koto_timer: float = 1.2
var _phase: float = 0.0
var muted: bool = false
var _foley_level: float = 0.0
var _foley_target: float = 0.0
var _foley_filter: float = 0.0

func _ready() -> void:
	_player = AudioStreamPlayer.new()
	var gen := AudioStreamGenerator.new()
	gen.mix_rate = SAMPLE_RATE
	gen.buffer_length = 0.08
	_player.stream = gen
	_player.volume_db = -6.0
	add_child(_player)
	_player.play()
	_playback = _player.get_stream_playback() as AudioStreamGeneratorPlayback

func _exit_tree() -> void:
	_playback = null
	if _player:
		_player.stop()
		_player.stream = null

func set_muted(m: bool) -> void:
	muted = m
	if _player:
		_player.volume_db = -80.0 if m else -6.0

func set_rub_foley(intensity: float) -> void:
	_foley_target = clampf(intensity, 0.0, 1.0)

func play_koto(freq: float = 0.0, amp: float = 0.16, dur: float = 1.35) -> void:
	if muted:
		return
	var f := freq if freq > 20.0 else float(PENTATONIC[randi() % PENTATONIC.size()])
	_voices.append({"type": "koto", "freq": f, "amp": amp, "t": 0.0, "dur": dur, "phase": 0.0})

func play_bowl(freq: float = 432.0, amp: float = 0.22) -> void:
	if muted:
		return
	_voices.append({"type": "bowl", "freq": freq, "amp": amp, "t": 0.0, "dur": 1.8, "phase": 0.0})

func play_toe_pop() -> void:
	if muted:
		return
	_voices.append({"type": "pop", "freq": 520.0, "amp": 0.28, "t": 0.0, "dur": 0.14, "phase": 0.0})
	play_koto(587.33, 0.14, 0.8)

func play_knot_release() -> void:
	if muted:
		return
	play_koto(392.00, 0.16, 1.1)
	play_koto(523.25, 0.16, 1.3)
	play_bowl(659.25, 0.16)

func play_stage_chime() -> void:
	if muted:
		return
	play_bowl(523.25, 0.20)
	play_koto(659.25, 0.18, 1.6)
	play_koto(783.99, 0.15, 1.8)

func _process(delta: float) -> void:
	if muted or _playback == null:
		return
	_koto_timer -= delta
	if _koto_timer <= 0.0:
		_koto_timer = randf_range(2.2, 4.4)
		play_koto(0.0, 0.085, 1.7)

	_foley_level = lerpf(_foley_level, _foley_target, minf(1.0, delta * 10.0))
	_foley_target = maxf(0.0, _foley_target - delta * 3.5)

	var frames := _playback.get_frames_available()
	if frames <= 0:
		return
	var dt_s := 1.0 / SAMPLE_RATE
	for _i in range(frames):
		var sample := 0.0
		# Soft tactile silk/oil rubbing noise filtered warm
		if _foley_level > 0.01:
			var wn := randf_range(-1.0, 1.0)
			_foley_filter = _foley_filter * 0.86 + wn * 0.14
			sample += _foley_filter * _foley_level * 0.11

		var idx := _voices.size() - 1
		while idx >= 0:
			var v := _voices[idx]
			var t: float = v["t"]
			var dur: float = v["dur"]
			if t >= dur:
				_voices.remove_at(idx)
				idx -= 1
				continue
			var env := exp(-t * (4.2 / dur))
			var ph: float = v["phase"]
			var fr: float = v["freq"]
			if v["type"] == "pop":
				fr = lerpf(640.0, 190.0, t / dur)
				env = sin((t / dur) * PI) * exp(-t * 16.0)
				sample += sin(ph) * env * float(v["amp"])
			elif v["type"] == "bowl":
				sample += (sin(ph) * 0.72 + sin(ph * 2.756) * 0.22 + sin(ph * 5.4) * 0.06) * env * float(v["amp"])
			else:
				sample += (sin(ph) * 0.65 + sin(ph * 2.0) * 0.25 + sin(ph * 3.0) * 0.10) * env * float(v["amp"])
			v["phase"] = ph + TAU * fr * dt_s
			v["t"] = t + dt_s
			idx -= 1

		sample = clampf(sample, -0.85, 0.85)
		_playback.push_frame(Vector2(sample, sample))
