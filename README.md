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

# Co-op: join as Player 2 (virtual Xbox pad — needs ViGEmBus)
py -3 -u join_p2.py
```

Persona default: **Bon Ho-evy** (`BROTATO_PERSONA=bon-ho-evy`). Mute voice with `BROTATO_VOICE_OFF=1`.

## Hot reload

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
- `join_p2.py` — ViGEm virtual pad join for co-op P2
- `personas.py` / `voice_banter.py` — Bon Ho-evy lines + Echo Mirage TTS
- `bot.py` / `test.py` — upstream API examples

## Safety

- Localhost only.
- Always `/api/release` (or Ctrl+C) so keyboard works again.
- Shop / level-ups are still manual — API does not buy items.

## License

Bot code here is for personal / community use with Brotato mods. Upstream HTTP API mod is GPLv3 (see that repo).
