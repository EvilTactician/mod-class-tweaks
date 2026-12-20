# Class Tweaks 1.3

<div align="center">

![Interface Version](https://img.shields.io/badge/Interface-30300-blue)
![WoW Version](https://img.shields.io/badge/WoW-3.3.5a-orange)
[![Version](https://img.shields.io/badge/Version-1.3.2-green)](https://github.com/EvilTactician/mod-class-tweaks)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

**AzerothCore module (WotLK 3.3.5a) with class quality-of-life and balance tweaks. No client patch needed. Only real players are affected; playerbots keep stock behaviour. Every feature can be switched off or tuned in `mod_class_tweaks.conf`.**

</div>

Built for AzerothCore with mod-playerbots. Playerbot sessions are detected through
`WorldSession::IsHeadless()` (or `IsBot()` on older cores); if neither exists the build fails
rather than silently treating bots as players.

## Rogue

- **Combo points follow you** between targets (based on
  [buildthehomelab/wow-mod-forever-rogue](https://github.com/buildthehomelab/wow-mod-forever-rogue), rewritten
  event-driven). Points move to the next hostile target you select or use a builder on; points from a target
  that died wait a configurable time.
- **Quick lockpick** (based on [buildthehomelab/wow-mod-quick-lockpick](https://github.com/buildthehomelab/wow-mod-quick-lockpick)).
  Right-click a locked box to Pick Lock it; it opens once picked.
- **Poison duration**: configurable (stock 60 minutes by default).
- **Poison auto-apply**: when a poison runs out on the main or off hand, the same poison (same rank) is taken
  from your bags and put back on that weapon. In dungeons and raids, optionally everywhere. Per character via
  `.classtweaks poison auto on|off` and `.classtweaks poison outside on|off`, or from
  [my DragonUI fork](https://github.com/EvilTactician/wow-addon-DragonUI) (see Addon support below).
- **Poison attack power scaling**: the attack power part of Instant, Deadly and Wound Poison damage × multiplier.
- **Find Weakness poison bypass**: with Find Weakness rank 3 (Assassination), poisons and Envenom go through a
  creature's own Nature immunity. Other rogues, bots, players and temporary immunities are unaffected.
- **Rupture**: damage multiplier.

## Druid

- **Combo points follow you in Cat Form**, the same as the rogue feature (own toggle). Other forms are unchanged.

## Hunter

Aimed at making Beast Mastery competitive with Marksmanship and making skipped talents worth taking.

- **Spirit Bond**: health ticks on you and your pet heal twice as much (configurable).
- **Invigoration**: restores 2% mana instead of 1%, and gives your pet 15 focus.
- **Ferocious Inspiration**: the 3/6/9% damage bonus applies to all damage done by you and your pet, not just
  Arcane Shot and Steady Shot.
- **Cobra Strikes**: proc chance 30/60/100% instead of 20/40/60% (also for playerbot hunters).

## Priest

- **Smite and Holy Fire**: damage multiplier against creatures (not in Shadowform; PvP untouched).
- **Holy AoE healing** (priests with the Circle of Healing talent): critical Circle of Healing and Prayer of
  Healing heals also trigger Holy Concentration, and their spell power part is multiplied.

## All classes

- **Talent reset without a trainer**: reset the talents of your active spec from
  [my DragonUI fork's](https://github.com/EvilTactician/wow-addon-DragonUI) talent window, anywhere. It uses the
  core's own trainer reset, so it costs what the trainer would (free with `NoResetTalentsCost = 1` in
  `worldserver.conf`). Not in combat, while dead, or in a battleground or arena.

## Install

1. Put the `mod-class-tweaks` folder in `azerothcore/modules/` (the folder name must stay `mod-class-tweaks`).
2. Rebuild the worldserver. The module's SQL (`data/sql/db-world/`) is applied automatically on startup.
3. Copy `conf/mod_class_tweaks.conf.dist` to your config folder as `mod_class_tweaks.conf`.
4. For per-character poison choices to be kept between sessions, set `EnablePlayerSettings = 1` in
   `worldserver.conf`.

The worldserver log shows on startup:

```
mod-class-tweaks 1.3.2: N rogue poison enchants found (N poison items, N proc spells).
mod-class-tweaks: Find Weakness poison bypass ready (N spells).
mod-class-tweaks: Hunter tweaks ready (Spirit Bond N spells, Ferocious Inspiration 3 ranks, Invigoration stock 1%, Cobra Strikes 3 of 3 ranks changed).
mod-class-tweaks: N Holy Concentration ranks found.
```

## Client tooltip patch (optional)

Everything works without it. Your client builds tooltips from its own `Spell.dbc`, so without the
patch they show the stock numbers and text while the server applies the changes. The patch only
changes what tooltips say:

- **Rogue:** Rupture's damage per combo point; Find Weakness notes that at rank 3 your poisons and
  Envenom go through Nature immunity.
- **Hunter:** Spirit Bond's % of health per tick; Invigoration's % of mana and your pet's Focus;
  Ferocious Inspiration's bonus on all damage by you and your pet; Cobra Strikes' chance per rank.
- **Priest:** Smite and Holy Fire damage (as against creatures; players and their pets take stock
  damage); Holy Concentration lists Circle of Healing and Prayer of Healing.

The poison attack power and Circle of Healing / Prayer of Healing spell power bonuses aren't shown,
because tooltips don't show that part of the damage or healing.

The client uses the `Spell.dbc` of the highest patch MPQ that has one, so build from that patch;
every other file in it is copied unchanged. It needs Python 3 and
[StormLib](https://github.com/ladislav-zezula/StormLib) (point `STORMLIB` at it if it isn't
`/usr/local/lib/libstorm.dylib`):

```
python3 tools/build_tooltip_patch.py --conf mod_class_tweaks.conf --from-mpq patch-enUS-7.MPQ --out new/patch-enUS-7.MPQ
```

Then replace that patch in the client's `Data/enUS/` with the new one and restart the client.
Settings missing from `--conf` (or all of them, without it) use the module's defaults. Rebuild the
patch whenever you change these settings, or when another patch's `Spell.dbc` changes: it can be
built from its own output, and settings switched off or at their stock value give the stock
tooltip back. Never put the patched `Spell.dbc` on the server.

## Addon support

[My DragonUI fork](https://github.com/EvilTactician/wow-addon-DragonUI) supports the poison auto-apply options:
rogues get checkboxes for auto-apply in dungeons and raids and outside them. They only appear when the server runs
this module; everything also works without the addon through the chat command.

Its talent window's reset button also resets your talents (after showing the cost) when nothing is staged,
but only when the server runs this module.

## Addon protocol (optional)

Any addon can show the poison auto-apply options. Messages use the addon prefix `ClassTweaks`, sent as an addon
whisper to the player themselves; the server answers the same way.

| Direction | Message | Meaning |
|---|---|---|
| client → server | `HELLO 1` | Ask whether the module is there |
| client → server | `SET AUTOAPPLY 0\|1` | Auto-apply in dungeons and raids |
| client → server | `SET OUTSIDE 0\|1` | Also auto-apply outside dungeons and raids |
| server → client | `STATE 1 <autoapply> <outside> <outsideAllowed>` | Current settings (after `HELLO` and every change) |

No answer to `HELLO` means the module isn't installed, the character isn't a rogue, or auto-apply is off on
the realm; the addon should then show nothing.

Talent reset, any class (same prefix):

| Direction | Message | Meaning |
|---|---|---|
| client → server | `TALENTS HELLO 1` | Ask whether talent reset is available |
| client → server | `TALENTS COST` | Ask what a reset costs now |
| client → server | `TALENTS RESET <copper>` | Reset the active spec; `<copper>` is the cost the player agreed to |
| server → client | `TALENTS 1` | Available (protocol 1) |
| server → client | `TALENTS COST <copper>` | Current cost |
| server → client | `TALENTS DONE` | Talents reset |
| server → client | `TALENTS ERR <COMBAT\|DEAD\|BATTLEGROUND\|NOTALENTS\|MONEY>` | Not reset, and why |
| server → client | `TALENTS ERR COST <copper>` | Not reset: the cost went up since the player agreed |

No answer to `TALENTS HELLO` means the module isn't installed or the feature is off.

## Files

- `src/ClassTweaksScripts.cpp` — config, hooks (each registered only for what it uses), chat command
- `src/RogueComboPoints.cpp`, `src/RogueQuickLockpick.cpp`, `src/RoguePoisons.cpp`, `src/RogueBalance.cpp`
- `src/HunterBalance.cpp`, `src/PriestBalance.cpp`
- `src/TalentReset.cpp`
- `src/ClassTweaks.h` — shared state and the playerbot check
- `tools/build_tooltip_patch.py` — builds the optional client tooltip patch
- `data/sql/db-world/mod_class_tweaks_spell_scripts.sql` — binds the Holy AoE spell script

## Credits

The combo point and quick lockpick features are based on buildthehomelab's MIT-licensed modules
[wow-mod-forever-rogue](https://github.com/buildthehomelab/wow-mod-forever-rogue) and
[wow-mod-quick-lockpick](https://github.com/buildthehomelab/wow-mod-quick-lockpick).
All other features are my original work.
