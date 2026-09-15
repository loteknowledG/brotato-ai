# brotato-ai

Python bots and personas for [Brotato](https://store.steampowered.com/app/1942280/Brotato/) via the local HTTP API mod.

Requires: [Brotato-HTTP-server](https://github.com/s1yle/Brotato-HTTP-server) (Steam Workshop / mods) serving `http://localhost:8082`.

## Quick start

```bash
py -3 -m pip install requests
# optional voice (Echo Mirage voice_profile.py) + co-op pad:
py -3 -m pip install edge-tts pygame vgamepad

# Solo bot (P1 via HTTP API)
py -3 -u dodge_bot.py

# Two players: human P1 + Bon Ho-evy P2
# Run these in separate terminals; keep the virtual-pad process open.
py -3 -u join_p2.py --player 2
py -3 -u dodge_bot.py --player 2

# Three players: humans P1/P2 join first, then Bon Ho-evy P3
py -3 -u join_p2.py --player 3
py -3 -u dodge_bot.py --player 3
```

Persona default: **Bon Ho-evy** (`BROTATO_PERSONA=bon-ho-evy`). Mute voice with `BROTATO_VOICE_OFF=1`.

## Hot reload

The Python fighter now prioritizes nearby threats over loot, evaluates 32 escape directions against enemy positions and configured arena boundaries, and preserves urgent dodges through the motion layer. Run `py -3 -m unittest test_survival -v` for the five survival regression scenarios. These changes are in this folder's Python bot; the mod's F8-only dodge bot is a separate implementation. Full-wave survival improvement has not yet been measured in-game.

Edit `heuristic_config.json` while the bot runs (e.g. between waves). It reloads on save — no process restart.

Useful knobs:

| Key | Meaning |
|-----|---------|
| `danger_r` | Flee / dodge distance |
| `pickup_r` / `greed` | How hungry for gold |
| `buddy_pull` | Stay near P1 (co-op) |
| `tick_s` | Loop rate (keep ≥ 0.05) |

## Layout

- `dodge_bot.py` — heuristic fighter + vacuum loot + personas
- `heuristic_config.json` — tunables (hot-reloaded)
- `config_reload.py` — JSON watcher
- `join_p2.py` — ViGEm virtual pad join for Bon Ho-evy in P2 or P3
- `personas.py` / `voice_banter.py` — Bon Ho-evy lines + Echo Mirage TTS
- `bot.py` / `test.py` — upstream API examples

## Safety

- Localhost only.
- Player selection is explicit; a missing/dead P2 or P3 never falls back to P1.
- Always `/api/release` (or Ctrl+C) so keyboard works again.
- Bon automatically chooses level upgrades, crate rewards, and useful affordable
  shop purchases for her selected player slot, then readies that slot.

## License

Bot code here is for personal / community use with Brotato mods. Upstream HTTP API mod is GPLv3 (see that repo).
