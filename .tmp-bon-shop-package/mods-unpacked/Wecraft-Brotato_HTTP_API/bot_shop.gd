extends Reference

# All mutations resolve the server-owned player slot and a fresh offer token.
# Never inject controller events or accept an arbitrary player index from HTTP.
var completed = {}

func prop(obj, key, fallback = null):
	if obj == null or not is_instance_valid(obj): return fallback
	for entry in obj.get_property_list():
		if entry.name == key: return obj.get(key)
	return fallback

func describe(item):
	if item == null: return {}
	var data = {"id": prop(item, "my_id", ""), "name": prop(item, "name", ""), "tier": prop(item, "tier", 0), "effects": [], "tags": prop(item, "tags", [])}
	for effect in prop(item, "effects", []):
		data.effects.append({"key": prop(effect, "key", ""), "value": prop(effect, "value", 0), "custom_key": prop(effect, "custom_key", ""), "storage_method": prop(effect, "storage_method", 0)})
	var family = prop(item, "weapon_id", "")
	data["weapon_id"] = family
	if family != "":
		data["weapon_type"] = prop(item, "type", 0)
		data["scaling"] = prop(prop(item, "stats"), "scaling_stats", [])
		data["range"] = prop(prop(item, "stats"), "max_range", 150)
	return data

func character_state(api, index = -2):
	var rd = api._get_run_data()
	if index == -2: index = api._target_player_index()
	if rd == null or index < 0 or index >= rd.players_data.size(): return {}
	var player = rd.players_data[index]
	var character = player.current_character
	if character == null: return {}
	var data = describe(character)
	data["wanted_tags"] = prop(character, "wanted_tags", [])
	data["banned_upgrades"] = prop(character, "banned_upgrades", [])
	data["weapons"] = []
	for weapon in player.weapons: data.weapons.append(describe(weapon))
	data["player_index"] = index
	data["wave"] = rd.current_wave
	return data

func _find_upgrade(node, index):
	if node.has_method("_get_upgrade_uis") and prop(node,"player_index",-1) == index and node.is_visible_in_tree(): return node
	for child in node.get_children():
		var result = _find_upgrade(child,index)
		if result != null: return result
	return null

func _token(scene, node, item, suffix = ""):
	return str(scene.get_instance_id()) + ":" + str(node.get_instance_id()) + ":" + str(item.get_instance_id()) + ":" + suffix

func snapshot(api, index = -2):
	if index == -2: index = api._target_player_index()
	var build = character_state(api,index)
	var result = {"success": true, "phase": "idle", "character": build, "offers": []}
	if build.empty(): return result
	var scene = api.get_tree().current_scene
	if scene == null or api.get_tree().paused: return result
	if scene.has_method("_get_shop_items_container"):
		var container = scene._get_shop_items_container(index)
		if container == null or not container.is_visible_in_tree() or container.player_index != index: return result
		result.phase = "shop"
		result["busy"] = container._is_delay_active
		result["ready"] = scene._player_pressed_go_button[index]
		for item in container._shop_items:
			if item == null or not item.active or item.item_data == null: continue
			var offer = describe(item.item_data)
			offer["token"] = _token(scene,item,item.item_data)
			offer["price"] = item.value
			offer["affordable"] = api._get_run_data().get_player_currency(index) >= item.value
			offer["legal"] = not container._is_delay_active
			if offer.weapon_id != "": offer.legal = offer.legal and container._can_weapon_be_bought(item)
			result.offers.append(offer)
		return result
	var upgrades = _find_upgrade(scene,index)
	if upgrades == null or upgrades._button_pressed: return result
	if upgrades._upgrades_container.is_visible_in_tree():
		result.phase = "upgrade"
		for ui in upgrades._get_upgrade_uis():
			if not ui.is_visible_in_tree(): continue
			var item = ui.upgrade_data
			var offer = describe(item)
			offer["token"] = _token(scene,ui,item,str(upgrades._level))
			result.offers.append(offer)
	elif upgrades._items_container.is_visible_in_tree() and upgrades._item_data != null:
		result.phase = "crate"
		var item = upgrades._item_data
		var offer = describe(item)
		offer["token"] = _token(scene,upgrades,item,str(upgrades._consumable_data.get_instance_id()))
		result.offers.append(offer)
	return result

func act(api, request):
	var index = api._request_player_index("",request)
	var state = snapshot(api,index)
	var scene = api.get_tree().current_scene
	var action = str(request.get("action",""))
	var token = str(request.get("token",""))
	if index < 0: return {"success":false,"error":"Invalid player slot"}
	if action == "ready" and state.phase == "shop":
		if not state.ready: scene._on_GoButton_pressed(index)
		return {"success":true}
	if completed.has(token): return {"success":true,"already_applied":true}
	var offer = null
	for candidate in state.offers:
		if candidate.token == token: offer = candidate
	if offer == null: return {"success":false,"error":"Stale or unavailable offer"}
	if state.phase == "shop" and action == "buy":
		if state.ready or not offer.affordable or not offer.legal: return {"success":false,"error":"Purchase not available"}
		var container = scene._get_shop_items_container(index)
		for item in container._shop_items:
			if item.active and _token(scene,item,item.item_data) == token:
				container.on_shop_item_buy_button_pressed(item)
				if item.active: return {"success":false,"error":"Game rejected purchase"}
				completed[token] = true
				return {"success":true}
	var upgrades = _find_upgrade(scene,index)
	if upgrades == null: return {"success":false,"error":"Not in upgrades"}
	if state.phase == "upgrade" and action == "choose":
		for ui in upgrades._get_upgrade_uis():
			if ui.is_visible_in_tree() and _token(scene,ui,ui.upgrade_data,str(upgrades._level)) == token:
				completed[token] = true
				upgrades._on_choose_button_pressed(ui.upgrade_data)
				return {"success":true}
	if state.phase == "crate" and action in ["take","recycle"]:
		completed[token] = true
		if action == "take": upgrades._on_TakeButton_pressed()
		else: upgrades._on_DiscardButton_pressed()
		return {"success":true}
	return {"success":false,"error":"Action does not match phase"}

