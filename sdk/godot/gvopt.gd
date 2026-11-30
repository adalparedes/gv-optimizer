# GV Optimizer — SDK para Godot 4.
# Proyecto > Configuración del proyecto > Autoload: añade este script con el nombre "GVOpt".
#
#   GVOpt.measure("asset", "boss.tscn", func(): boss = load("res://boss.tscn"))
#   GVOpt.event("animation", "Boss_Attack", ms)
#   GVOpt.mark("inicio_jefe")
#   GVOpt.log_msg("error", "algo falló")
#
# Envía cada frame: frametime, draw calls, objetos, primitivas, memoria, VRAM, nodos y
# NODOS HUÉRFANOS (fuga típica en Godot cuando se hace remove_child sin queue_free).
extends Node

@export var host := "127.0.0.1"
@export var port := 7777
@export var send_frames := true

var _udp := PacketPeerUDP.new()

func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	_udp.connect_to_host(host, port)
	mark("inicio %s" % ProjectSettings.get_setting("application/config/name"))
	get_tree().tree_changed.connect(_on_tree_changed, CONNECT_DEFERRED)

var _last_scene := ""
func _on_tree_changed() -> void:
	var s := get_tree().current_scene
	if s and s.scene_file_path != _last_scene:
		_last_scene = s.scene_file_path
		mark("escena " + _last_scene.get_file())

func _process(delta: float) -> void:
	if not send_frames:
		return
	_send({
		"t": "frame",
		"dt": delta * 1000.0,
		"draw": Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
		"objects": Performance.get_monitor(Performance.RENDER_TOTAL_OBJECTS_IN_FRAME),
		"prims": Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME),
		"process_ms": Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0,
		"physics_ms": Performance.get_monitor(Performance.TIME_PHYSICS_PROCESS) * 1000.0,
		"mem_mb": Performance.get_monitor(Performance.MEMORY_STATIC) / 1048576.0,
		"vram_mb_engine": Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0,
		"nodes": Performance.get_monitor(Performance.OBJECT_NODE_COUNT),
		"orphans": Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT),
	})

func event(cat: String, name: String, ms: float) -> void:
	_send({"t": "event", "cat": cat, "name": name, "ms": ms})

func log_msg(level: String, msg: String) -> void:
	_send({"t": "log", "level": level, "msg": msg})

func mark(name: String) -> void:
	_send({"t": "mark", "name": name})

func measure(cat: String, name: String, fn: Callable) -> Variant:
	var t := Time.get_ticks_usec()
	var r = fn.call()
	event(cat, name, (Time.get_ticks_usec() - t) / 1000.0)
	return r

func _send(d: Dictionary) -> void:
	_udp.put_packet(JSON.stringify(d).to_utf8_buffer())
