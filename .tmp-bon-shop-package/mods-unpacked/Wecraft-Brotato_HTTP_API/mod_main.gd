extends Node

const PORT = 8082
var _shop_api = preload("res://mods-unpacked/Wecraft-Brotato_HTTP_API/bot_shop.gd").new()

var server: = TCP_Server.new()
var clients: Array = []
var enabled: = false

# Bot control state
var _controlled_player = null
var _bot_player_index: = -1
var _bot_active: = false
var _bot_move_dir: = Vector2.ZERO
var _bot_aim_pos: = Vector2.ZERO

# In-game auto dodge (no Python) — toggle with F8
var _auto_dodge: = false
const AUTO_DANGER_DIST: = 120.0
const AUTO_PICKUP_DIST: = 200.0
const AUTO_KITE_DIST: = 180.0

func _ready():
	print("[BrotatoAPI] ================================")
	print("[BrotatoAPI] Brotato API Server v2.0")
	print("[BrotatoAPI] ================================")
	
	var err = server.listen(PORT, "127.0.0.1")
	if err == OK:
		print("[BrotatoAPI] OK - HTTP port: %d" % PORT)
		enabled = true
	else:
		print("[BrotatoAPI] FAIL - port %d" % PORT)
		return
	
	print("[BrotatoAPI] URL: http://localhost:%d" % PORT)
	print("[BrotatoAPI] F8 = toggle in-game dodge bot (no Python needed)")
	print("[BrotatoAPI] ================================")

func _input(event):
	if not enabled:
		return
	if event is InputEventKey and event.pressed and not event.echo:
		if event.scancode == KEY_F8:
			_toggle_auto_dodge()

# Updates every frame
func _process(delta):
	if not enabled:
		return
	
	# Built-in dodge bot decides movement when enabled
	if _auto_dodge:
		_tick_auto_dodge()
	
	# Apply bot movement every frame
	_apply_bot_control()
	
	# Accept new connections
	if server.is_connection_available():
		var client = server.take_connection()
		clients.append(client)
	
	# Process client requests
	var to_remove = []
	for i in range(clients.size()):
		var client = clients[i]
		
		if not client.is_connected_to_host():
			to_remove.append(i)
			continue
		
		var bytes = client.get_available_bytes()
		if bytes > 0:
			var request = client.get_utf8_string(bytes)
			var body = _handle_request(request)
			_send_json(client, body)
			client.disconnect_from_host()
			to_remove.append(i)
	
	# Cleanup
	for i in range(to_remove.size() - 1, -1, -1):
		clients.remove(i)

# ════════════════════════════════════════
# Bot control - applied every frame
# ════════════════════════════════════════

func _toggle_auto_dodge():
	_auto_dodge = not _auto_dodge
	if _auto_dodge:
		print("[BrotatoAPI] *** AUTO DODGE ON ***  Press F8 to stop")
	else:
		_release_bot_control()
		print("[BrotatoAPI] *** AUTO DODGE OFF ***  You have control")

func _tick_auto_dodge():
	var index = _target_player_index()
	var player = _get_player(index)
	if player == null or not is_instance_valid(player) or player.dead:
		_bot_move_dir = Vector2.ZERO
		_bot_active = false
		return
	if not player._can_move:
		_bot_move_dir = Vector2.ZERO
		_bot_active = true
		return
	
	var px = player.global_position
	var nearest_enemy = null
	var nearest_enemy_d = 999999.0
	var nearest_loot = null
	var nearest_loot_d = 999999.0
	
	var ec = _get_entities()
	if ec != null:
		for child in ec.get_children():
			if not is_instance_valid(child):
				continue
			var d = px.distance_to(child.global_position)
			if child is Enemy and not child.dead:
				if d < nearest_enemy_d:
					nearest_enemy_d = d
					nearest_enemy = child
			elif child is Player:
				continue
			else:
				# materials / pickups show up as other entities
				if d < nearest_loot_d:
					nearest_loot_d = d
					nearest_loot = child
	
	var move = Vector2.ZERO
	if nearest_enemy != null and nearest_enemy_d < AUTO_DANGER_DIST:
		# Flee + slight side step so we don't pin in corners
		var away = (px - nearest_enemy.global_position).normalized()
		var side = Vector2(-away.y, away.x)
		move = (away * 1.2 + side * 0.45).normalized()
		# Soft pull toward arena center when far out
		var center_pull = -px
		if center_pull.length() > 420.0:
			move = (move + center_pull.normalized() * 0.6).normalized()
	elif nearest_loot != null and nearest_loot_d < AUTO_PICKUP_DIST:
		move = (nearest_loot.global_position - px).normalized()
		if nearest_enemy != null and nearest_enemy_d < AUTO_KITE_DIST:
			var away2 = (px - nearest_enemy.global_position).normalized()
			move = (move + away2 * 0.35).normalized()
	elif nearest_enemy != null:
		# Kite ring: stay near AUTO_KITE_DIST
		var away3 = (px - nearest_enemy.global_position).normalized()
		var side3 = Vector2(-away3.y, away3.x)
		if nearest_enemy_d < AUTO_KITE_DIST - 30.0:
			move = (away3 * 0.5 + side3).normalized()
		elif nearest_enemy_d > AUTO_KITE_DIST + 60.0:
			move = (-away3 * 0.6 + side3 * 0.8).normalized()
		else:
			move = side3
	else:
		move = Vector2.ZERO
	
	_bot_move_dir = move
	_bot_player_index = index
	_bot_active = true

func _unlock_controlled_player():
	# Release the exact node we locked, even after death or slot changes.
	if is_instance_valid(_controlled_player):
		_controlled_player._move_locked = false
		_controlled_player._current_movement = Vector2.ZERO
	_controlled_player = null

func _apply_bot_control():
	var index = _bot_player_index if _bot_player_index >= 0 else _target_player_index()
	var player = _get_player(index)
	if not _bot_active or player == null:
		_unlock_controlled_player()
		return
	if not player._can_move or player.dead:
		_unlock_controlled_player()
		return
	if _controlled_player != player:
		_unlock_controlled_player()
		_controlled_player = player
	player._move_locked = true
	player._current_movement = _bot_move_dir

func _release_bot_control():
	_bot_active = false
	_bot_player_index = -1
	_auto_dodge = false
	_bot_move_dir = Vector2.ZERO
	_unlock_controlled_player()

# ════════════════════════════════════════
# HTTP request handling
# ════════════════════════════════════════

func _handle_request(request: String) -> String:
	var lines = request.split("\r\n")
	if lines.size() < 1:
		return '{"error":"Bad Request"}'
	
	var parts = lines[0].split(" ")
	if parts.size() < 2:
		return '{"error":"Bad Request"}'
	
	var method = parts[0]
	var path = parts[1]
	
	# Parse POST body
	var post_data = {}
	if method == "POST":
		var body_start = request.find("\r\n\r\n")
		if body_start >= 0:
			var body_str = request.right(body_start + 4)
			if body_str.length() > 0:
				var json_result = JSON.parse(body_str)
				if json_result.error == OK:
					post_data = json_result.result
	var player_index = _request_player_index(path, post_data)
	path = path.split("?")[0]
	
	if path == "/api/build":
		return JSON.print({"success": true, "data": _shop_api.character_state(self,player_index)})
	if path == "/api/shop" and method == "GET":
		return JSON.print(_shop_api.snapshot(self,player_index))
	if path == "/api/shop/action" and method == "POST":
		return JSON.print(_shop_api.act(self, post_data))
	# GET routes
	if path == "/" or path == "/health":
		return JSON.print({"status": "ok", "service": "brotato-api"})
	
	if path == "/api/stats":
		return _api_stats(player_index)
	
	if path == "/api/enemies":
		return _api_enemies()
	
	if path == "/api/entities":
		return _api_entities()
	
	if path == "/api/wave":
		return _api_wave()
	
	if path == "/api/items":
		return _api_items(player_index)
	
	if path == "/api/player_pos":
		return _api_player_pos(player_index)
	
	if path == "/api/auto_dodge":
		if method == "GET":
			return JSON.print({"success": true, "enabled": _auto_dodge})
		# POST {"enabled": true/false} or toggle if omitted
		if post_data.has("enabled"):
			var want = bool(post_data["enabled"])
			if want != _auto_dodge:
				_toggle_auto_dodge()
		else:
			_toggle_auto_dodge()
		return JSON.print({"success": true, "enabled": _auto_dodge})
	
	# POST routes - bot control
	if path == "/api/move":
		return _api_move(post_data, player_index)
	
	if path == "/api/stop":
		return _api_stop()
	
	if path == "/api/aim":
		return _api_aim(post_data, player_index)
	
	if path == "/api/release":
		return _api_release()
	
	return JSON.print({"error": "Not found: " + path})

func _send_json(client: StreamPeerTCP, body: String):
	var response = "HTTP/1.1 200 OK\r\n"
	response += "Content-Type: application/json\r\n"
	response += "Connection: close\r\n"
	response += "Content-Length: " + str(body.length()) + "\r\n"
	response += "\r\n"
	response += body
	client.put_data(response.to_utf8())

# ════════════════════════════════════════
# Safe game reference helpers
# ════════════════════════════════════════

func _get_run_data():
	var rd = get_node_or_null("/root/RunData")
	if rd != null and is_instance_valid(rd):
		return rd
	return null

func _get_main():
	var m = get_node_or_null("/root/Main")
	if m != null and is_instance_valid(m):
		return m
	return null

func _target_player_index() -> int:
	var rd = _get_run_data()
	if rd == null:
		return -1
	# Co-op P1 belongs to the human. Never select by living-player order.
	return 1 if rd.is_coop_run or rd.players_data.size() > 1 else 0

func _request_player_index(path: String, data: Dictionary) -> int:
	var index = _target_player_index()
	if data.has("player_index"):
		index = int(data["player_index"])
	elif path.find("?") >= 0:
		var query = path.split("?", false, 1)[1]
		for pair in query.split("&"):
			var fields = pair.split("=", false, 1)
			if fields.size() == 2 and fields[0] == "player_index":
				index = int(fields[1])
	if index < 0 or index > 3:
		return -1
	return index

func _get_player(index = -2):
	if index == -2:
		index = _target_player_index()
	var ec = _get_entities()
	if ec == null or index < 0:
		return null
	for child in ec.get_children():
		if is_instance_valid(child) and child is Player and child.player_index == index:
			return child
	return null

func _get_entities():
	var m = _get_main()
	if m == null:
		return null
	var e = m.get_node_or_null("%Entities")
	if e != null and is_instance_valid(e):
		return e
	return null

# ════════════════════════════════════════
# Query API implementations
# ════════════════════════════════════════

func _api_stats(index = -2) -> String:
	var rd = _get_run_data()
	if rd == null:
		return JSON.print({"success": false, "error": "RunData not found - start a game first"})
	
	if index == -2:
		index = _target_player_index()
	var pd = rd.players_data
	if pd.size() == 0:
		return JSON.print({"success": false, "error": "No player data"})
	
	if index < 0 or index >= pd.size():
		return JSON.print({"success": false, "error": "Target player not joined"})
	var p = pd[index]
	if not is_instance_valid(p):
		return JSON.print({"success": false, "error": "Player data invalid"})
	
	var data = {}
	data["health"] = p.current_health
	data["level"] = p.current_level
	data["xp"] = int(p.current_xp)
	data["gold"] = p.gold
	data["weapons_count"] = p.weapons.size()
	data["items_count"] = p.items.size()
	
	return JSON.print({"success": true, "data": data})

func _api_enemies() -> String:
	var ec = _get_entities()
	if ec == null:
		return JSON.print({"success": false, "error": "Entities not found - start a wave first"})
	
	var enemies = []
	for child in ec.get_children():
		if not is_instance_valid(child):
			continue
		if child is Enemy and not child.dead:
			var e = {}
			e["x"] = child.global_position.x
			e["y"] = child.global_position.y
			e["health"] = child.current_stats.health
			e["max_health"] = child.max_stats.health
			e["speed"] = child.current_stats.speed
			e["damage"] = child.current_stats.damage
			e["enemy_id"] = child.enemy_id
			enemies.append(e)
	
	return JSON.print({"success": true, "count": enemies.size(), "enemies": enemies})

func _api_entities() -> String:
	var ec = _get_entities()
	if ec == null:
		return JSON.print({"success": false, "error": "Entities not found"})
	
	var entities = []
	for child in ec.get_children():
		if not is_instance_valid(child):
			continue
		var e = {}
		e["x"] = child.global_position.x
		e["y"] = child.global_position.y
		e["class"] = child.get_class()
		if child is Enemy:
			e["type"] = "enemy"
			e["dead"] = child.dead
		elif child is Player:
			e["type"] = "player"
			e["player_index"] = child.player_index
		else:
			e["type"] = "other"
		entities.append(e)
	
	return JSON.print({"success": true, "count": entities.size(), "entities": entities})

func _api_wave() -> String:
	var m = _get_main()
	if m == null:
		return JSON.print({"success": false, "error": "Main not found"})
	
	var data = {}
	var wm = m.get_node_or_null("%WaveManager")
	if wm != null and is_instance_valid(wm):
		data["current_wave"] = wm.current_wave
	else:
		data["current_wave"] = 0
	data["total_waves"] = 20
	
	return JSON.print({"success": true, "data": data})

func _api_items(index = -2) -> String:
	var rd = _get_run_data()
	if rd == null:
		return JSON.print({"success": false, "error": "RunData not found"})
	
	if index == -2:
		index = _target_player_index()
	var pd = rd.players_data
	if pd.size() == 0:
		return JSON.print({"success": false, "error": "No player data"})
	
	if index < 0 or index >= pd.size():
		return JSON.print({"success": false, "error": "Target player not joined"})
	var p = pd[index]
	var items = []
	for item in p.items:
		items.append(str(item))
	for w in p.weapons:
		items.append(str(w))
	
	return JSON.print({"success": true, "count": items.size(), "items": items})

func _api_player_pos(index = -2) -> String:
	if index == -2:
		index = _target_player_index()
	var player = _get_player(index)
	if player == null:
		return JSON.print({"success": false, "error": "Player not found"})
	
	var data = {}
	data["player_index"] = player.player_index
	data["x"] = player.global_position.x
	data["y"] = player.global_position.y
	data["health"] = player.current_stats.health
	data["max_health"] = player.max_stats.health
	data["speed"] = player.current_stats.speed
	data["dead"] = player.dead
	
	return JSON.print({"success": true, "data": data})

# ════════════════════════════════════════
# Control API implementations
# ════════════════════════════════════════

func _api_move(data: Dictionary, index = -2) -> String:
	var explicit_index = index != -2
	if index == -2:
		index = _target_player_index()
	var player = _get_player(index)
	if player == null:
		return JSON.print({"success": false, "error": "Player not found"})
	
	# Support both direction string and x/y vector
	var dx = 0.0
	var dy = 0.0
	
	if data.has("direction"):
		# Direction string: up/down/left/right + combos
		var dir = str(data["direction"]).to_lower()
		if dir == "up":
			dy = -1.0
		elif dir == "down":
			dy = 1.0
		elif dir == "left":
			dx = -1.0
		elif dir == "right":
			dx = 1.0
		elif dir == "up_left":
			dx = -1.0; dy = -1.0
		elif dir == "up_right":
			dx = 1.0; dy = -1.0
		elif dir == "down_left":
			dx = -1.0; dy = 1.0
		elif dir == "down_right":
			dx = 1.0; dy = 1.0
		elif dir == "stop":
			dx = 0.0; dy = 0.0
		else:
			return JSON.print({"success": false, "error": "Unknown direction: " + dir})
	elif data.has("x") and data.has("y"):
		dx = float(data["x"])
		dy = float(data["y"])
	else:
		return JSON.print({"success": false, "error": "Need 'direction' or 'x'+'y'"})
	
	var move_vec = Vector2(dx, dy).normalized()
	_bot_player_index = index if explicit_index else -1
	_bot_move_dir = move_vec
	_bot_active = true
	
	return JSON.print({"success": true, "player_index": index, "dx": move_vec.x, "dy": move_vec.y})

func _api_stop() -> String:
	_bot_move_dir = Vector2.ZERO
	# Keep bot active but zero movement (player stays still, bot still in control)
	return JSON.print({"success": true, "message": "Movement stopped, bot still in control"})

func _api_release() -> String:
	_release_bot_control()
	return JSON.print({"success": true, "message": "Bot control released, player input restored", "auto_dodge": false})

func _api_aim(data: Dictionary, index = -2) -> String:
	if index == -2:
		index = _target_player_index()
	var player = _get_player(index)
	if player == null:
		return JSON.print({"success": false, "error": "Player not found"})
	
	# Find nearest enemy to target position
	var target_x = 0.0
	var target_y = 0.0
	if data.has("x") and data.has("y"):
		target_x = float(data["x"])
		target_y = float(data["y"])
	else:
		return JSON.print({"success": false, "error": "Need x and y"})
	
	var target_pos = Vector2(target_x, target_y)
	
	# Find the actual enemy node closest to target position
	var ec = _get_entities()
	var best_enemy = null
	var best_dist = 999999.0
	if ec != null:
		for child in ec.get_children():
			if not is_instance_valid(child):
				continue
			if child is Enemy and not child.dead:
				var d = child.global_position.distance_squared_to(target_pos)
				if d < best_dist:
					best_dist = d
					best_enemy = child
	
	if best_enemy == null:
		return JSON.print({"success": false, "error": "No enemy found near target"})
	
	# Set weapon target as [enemy_node, distance] array
	var weapons = player.current_weapons
	var aimed = 0
	for weapon in weapons:
		if is_instance_valid(weapon):
			var dist_to_enemy = weapon.global_position.distance_to(best_enemy.global_position)
			weapon._current_target = [best_enemy, dist_to_enemy]
			aimed += 1
	
	return JSON.print({"success": true, "aimed_weapons": aimed, "enemy_id": best_enemy.enemy_id})

func _exit_tree():
	_release_bot_control()
	server.stop()
	print("[BrotatoAPI] Server stopped")

