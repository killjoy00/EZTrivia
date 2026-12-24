extends "res://tests/screenshot_harness.gd"
## Reuse the pinned game's real controls and renderer with isolated in-memory saves.
func _run() -> void:
	root.size = Vector2i(1170, 2532)
	await process_frame
	DirAccess.make_dir_recursive_absolute(output)
	var shots := ["cards", "ships", "pilots", "hangar-weapons", "prototypes", "route", "beam-charging", "beam-canceled", "wave-2-760", "wave-3-770","wave-4-835","wave-4-517","wave-3-617","wave-2-490","boss-4-245","boss-3-300","boss-2-306", "wave-2-610", "wave-3-510", "wave-4-700", "boss-1-138", "boss-2-205", "boss-3-240", "boss-4-180", "boss-4-320"]
	if "archive-boss-lattice" in SCREENS:
		shots.append_array(["combat-drones","archive-boss-lattice","merchant-shop","fusion","rival-intro","boss-1-charging"])
	for screen in shots:
		var scene := Main.new()
		scene.services = MemoryServices.new()
		root.add_child(scene)
		scene.set_process(false)
		scene.world.set_process(false)
		scene.sound.enabled = false
		scene.sound.music_enabled = false
		scene.profile.cores = 84
		scene._layout()
		scene.sim = Sim.new(84101, scene.profile.hangar)
		scene.stage_clear_clock = 2.0
		if screen.begins_with("wave-") or (screen.begins_with("boss-") and screen.get_slice("-", 2).is_valid_int()):
			_prepare(scene, "combat-1")
			var params = screen.split("-")
			scene.sim.stage = int(params[1])
			var world = scene.sim.stage
			scene.sim.level = 8 * (world - 1) + (7 if params[0] == "boss" else 2)
			scene.sim.active_slots = ["aegis", "barrage", "wing_drones", "overdrive"]
			for ability in scene.sim.active_slots:
				scene.sim.upgrades[ability] = 1
			scene.sim.upgrades.pulse = 3
			scene.sim.upgrades.seeker = 3
			if world > 2:
				scene.sim.upgrades.arc = 2
			if params[0] == "boss":
				scene.sim._spawn_boss()
			for tick in range(int(params[2])):
				var left = int(params[2]) - tick
				if left == 99:
					scene.sim.activate("wing_drones")
				if left == 23:
					scene.sim.activate("barrage")
				if left == 9 and int(params[2]) % 2 == 0:
					scene.sim.activate("aegis")
				scene.sim.step()
				if not scene.sim.cards.is_empty():
					scene.sim.choose_card(0)
		else:
			_prepare(scene, screen)
		scene.world._process(0.0)
		scene._update_hud()
		scene._process(0.0)
		scene.world.queue_redraw()
		await create_timer(0.30).timeout
		await process_frame
		await RenderingServer.frame_post_draw
		var picture := root.get_texture().get_image()
		if picture.get_size() != root.size or picture.save_png(output.path_join(screen + ".png")) != OK:
			quit(1)
			return
		scene.queue_free()
		await process_frame
	print("Gallery captured ", shots.size(), " game screens")
	quit(0)
