#!/usr/bin/env python3
"""
mod-class-tweaks: optional client patch so in-game tooltips show this module's changes.

The module works without it. The server changes the spells as they're used; the client builds
its tooltips from its own Spell.dbc, so without this patch they show the stock numbers and text.
This only changes what tooltips say: never put the patched Spell.dbc on the server, or the
server's own numbers change as well and the module's multipliers apply on top of them.

The client uses the Spell.dbc of the highest patch MPQ that has one, so start from that patch
to keep its other changes (every other file in it is copied unchanged):

    python3 build_tooltip_patch.py --conf mod_class_tweaks.conf --from-mpq patch-enUS-7.MPQ --out new/patch-enUS-7.MPQ
    python3 build_tooltip_patch.py --conf mod_class_tweaks.conf --dbc Spell.dbc

--conf is the realm's mod_class_tweaks.conf (missing settings use the module's defaults; without
--conf everything is at its default). Every value is written from the stock 3.3.5a value, so the
patch can be rebuilt on its own output after changing the conf, and settings at their stock
value, or switched off, put the stock tooltip back. Rebuild it whenever the conf changes.

What it changes (enUS text):

- Rogue
    Rupture (all ranks): each combo point line's damage x DamageMultiplier.
    Find Weakness (PoisonBypass): notes that at rank 3 poisons and Envenom go through a
        creature's Nature immunity.
- Hunter
    Spirit Bond (SpiritBond.HealMultiplier): the % of total health healed per tick
        (a fraction shows as written, e.g. 1.5%).
    Invigoration (ManaPct, PetFocus): the % of mana, and the Focus your pet gains.
    Ferocious Inspiration (AllDamage): the bonus applies to all damage by you and your pet.
    Cobra Strikes (ChanceRank1-3): the chance of each rank.
- Priest
    Smite and Holy Fire (all ranks, SmiteHolyFire.DamageMultiplier): the damage, as against
        creatures (players and their pets take stock damage).
    Holy Concentration (HolyConcentration.AoEProcs): adds Circle of Healing and Prayer of Healing.

Not shown, because tooltips don't show that part: the poison attack power multiplier and the
Circle of Healing and Prayer of Healing spell power multiplier.

Packing needs StormLib (libstorm). Point STORMLIB at it if it isn't /usr/local/lib/libstorm.dylib.

Released under the MIT License.
"""

import argparse
import ctypes
import math
import os
import re
import shutil
import struct
import sys
import tempfile

# --- Spell.dbc layout (3.3.5a, build 12340) --------------------------------------------------

SPELL_FIELDS = 234
F_ID = 0
F_PROC_CHANCE = 35
F_DIE_SIDES = 74          # 3 effects
F_POINTS_PER_LEVEL = 77   # 3 effects, float
F_BASE_POINTS = 80        # 3 effects
F_NAME = 136              # enUS
F_DESCRIPTION = 170       # enUS
F_TOOLTIP = 187           # enUS (the buff's text)

# --- Stock 3.3.5a values ------------------------------------------------------------------------

RUPTURE = (1943, 8639, 8640, 11273, 11274, 11275, 26867, 48671, 48672)
RUPTURE_TEXT = ("Finishing move that causes damage over time, increased by your attack power.  Lasts longer per combo point:\r\n"
                "   1 point  : ${($m1+$b1*1+0.015*$AP)*4} damage over $<dur1> secs\r\n"
                "   2 points: ${($m1+$b1*2+0.024*$AP)*5} damage over $<dur2> secs\r\n"
                "   3 points: ${($m1+$b1*3+0.03*$AP)*6} damage over $<dur3> secs\r\n"
                "   4 points: ${($m1+$b1*4+0.03428571*$AP)*7} damage over $<dur4> secs\r\n"
                "   5 points: ${($m1+$b1*5+0.0375*$AP)*8} damage over $<dur5> secs")

FIND_WEAKNESS = (31234, 31235, 31236)
FIND_WEAKNESS_TEXT = "Offensive ability damage increased by $s1%."

# Talent ranks and the aura each one's text reads its numbers from.
SPIRIT_BOND = {19578: 19579, 20895: 24529}
SPIRIT_BOND_TALENT_TEXT = ("While your pet is active, you and your pet will regenerate $%ds1%% of total health every $%dt1 sec., "
                           "and increases healing done to you and your pet by $s2%%.")
SPIRIT_BOND_AURA_TEXT = "While your pet is active, you and your pet will regenerate $%ds1%% of total health every $%dt1 sec."
SPIRIT_BOND_AURA_TOOLTIP = "Regenerate $s1% of total health every $t1 sec."
SPIRIT_BOND_AURA_PCT = {19579: 1, 24529: 2}

INVIGORATION = (53252, 53253)
INVIGORATION_MANA = 53398
INVIGORATION_STOCK_PCT = 1
INVIGORATION_TEXT = ("When your pet scores a critical hit with a special ability, you have a $s1% chance to instantly "
                     "regenerate $53398s1% mana.")

FEROCIOUS_INSPIRATION = {34455: 75593, 34459: 75446, 34460: 75447}
FEROCIOUS_INSPIRATION_TEXT = ("All party and raid members have all damage increased by $%ds1%% within $%da1 yards of your pet. "
                              "In addition, increases the damage dealt by Arcane Shot and Steady Shot by $s3%%.")

COBRA_STRIKES = {53256: 20, 53259: 40, 53260: 60}

# id: (effect 0 base points, die sides, points per level) or (..., effect 1 base points) for Holy
# Fire's damage over time. Points per level are added up to the rank's max level, so they're
# multiplied too.
SMITE = {585: (12, 5, 0.5), 591: (24, 7, 0.6), 598: (53, 9, 0.9), 984: (90, 15, 1.3), 1004: (149, 21, 1.6),
         6060: (211, 29, 2.0), 10933: (286, 37, 2.3), 10934: (370, 45, 2.7), 25363: (404, 49, 3.4),
         25364: (544, 67, 4.1), 48122: (603, 73, 5.0), 48123: (706, 87, 6.0)}
HOLY_FIRE = {14914: (101, 27, 1.5, 2), 15262: (136, 37, 1.7, 3), 15263: (199, 53, 2.0, 5), 15264: (266, 73, 2.2, 7),
             15265: (347, 93, 2.5, 9), 15266: (429, 117, 2.9, 12), 15267: (528, 143, 3.2, 15),
             15261: (638, 173, 3.4, 17), 25384: (704, 191, 3.6, 20), 48134: (731, 197, 4.0, 40),
             48135: (889, 241, 5.0, 49)}

HOLY_CONCENTRATION = {34753: 34754, 34859: 63724, 34860: 63725}
HOLY_CONCENTRATION_TEXT = ("Your mana regeneration from spirit is increased by $%ds1%% for $%dd after you critically heal with "
                           "Flash Heal, Greater Heal, Binding Heal or Empowered Renew.")

# --- Config (same names, defaults and limits as the module) -------------------------------------

DEFAULTS = {
    "ClassTweaks.Rogue.FindWeakness.PoisonBypass": "1",
    "ClassTweaks.Rogue.Rupture.DamageMultiplier": "1.5",
    "ClassTweaks.Hunter.SpiritBond.HealMultiplier": "2.0",
    "ClassTweaks.Hunter.Invigoration.ManaPct": "2",
    "ClassTweaks.Hunter.Invigoration.PetFocus": "15",
    "ClassTweaks.Hunter.FerociousInspiration.AllDamage": "1",
    "ClassTweaks.Hunter.CobraStrikes.ChanceRank1": "30",
    "ClassTweaks.Hunter.CobraStrikes.ChanceRank2": "60",
    "ClassTweaks.Hunter.CobraStrikes.ChanceRank3": "100",
    "ClassTweaks.Priest.SmiteHolyFire.DamageMultiplier": "1.25",
    "ClassTweaks.Priest.HolyConcentration.AoEProcs": "1",
}


class Config:
    def __init__(self, path):
        self.values = dict(DEFAULTS)
        if path:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = (part.strip() for part in line.split("=", 1))
                    if key in self.values:
                        self.values[key] = value.strip('"')

    def get(self, key):
        return self.values[key]

    def flag(self, key):
        return self.get(key).lower() in ("1", "true", "yes")

    def number(self, key):
        try:
            return float(self.get(key))
        except ValueError:
            sys.exit("%s = %s is not a number" % (key, self.get(key)))

    def multiplier(self, key):
        return max(1.0, self.number(key))

    def whole(self, key):
        return max(0, int(self.number(key)))


# --- Spell.dbc ------------------------------------------------------------------------------------

class SpellDbc:
    """Spell.dbc kept in its own row order; changed text is appended to the string block."""

    def __init__(self, path):
        with open(path, "rb") as f:
            data = f.read()
        magic, count, nfields, size, strsize = struct.unpack_from("<4s4I", data, 0)
        if magic != b"WDBC" or nfields != SPELL_FIELDS or size != SPELL_FIELDS * 4:
            sys.exit("%s: not a 3.3.5a Spell.dbc (%d fields, expected %d)" % (path, nfields, SPELL_FIELDS))
        self.data = bytearray(data[:20 + count * size])
        self.strings = bytearray(data[20 + count * size:20 + count * size + strsize])
        self.count, self.size = count, size
        self.rows = {}
        for i in range(count):
            self.rows[struct.unpack_from("<I", data, 20 + i * size)[0]] = 20 + i * size

    def write(self, path):
        struct.pack_into("<I", self.data, 16, len(self.strings))
        with open(path, "wb") as f:
            f.write(self.data)
            f.write(self.strings)

    def row(self, spell_id, name):
        at = self.rows.get(spell_id)
        if at is None:
            sys.exit("Spell.dbc has no spell %d (%s)" % (spell_id, name))
        found = self.string(self.get(spell_id, F_NAME))
        if found != name:
            sys.exit("Spell.dbc spell %d is %r, expected %r" % (spell_id, found, name))
        return at

    def get(self, spell_id, field):
        return struct.unpack_from("<I", self.data, self.rows[spell_id] + field * 4)[0]

    def set(self, spell_id, field, value):
        struct.pack_into("<i" if value < 0 else "<I", self.data, self.rows[spell_id] + field * 4, value)

    def set_float(self, spell_id, field, value):
        struct.pack_into("<f", self.data, self.rows[spell_id] + field * 4, value)

    def string(self, at):
        return self.strings[at:self.strings.index(b"\0", at)].decode("utf-8")

    def set_text(self, spell_id, field, text):
        """Points the field at text: an existing whole string if there is one, else appended."""
        raw = text.encode("utf-8") + b"\0"
        at = self.strings.find(b"\0" + raw)
        if at >= 0:
            at += 1
        else:
            at = len(self.strings)
            self.strings.extend(raw)
        self.set(spell_id, field, at)


# --- Changes --------------------------------------------------------------------------------------

def rounded(value):
    return int(math.floor(value + 0.5))


def shown(value):
    """A number as the tooltip shows it: 1.5 as 1.5, 2.0 as 2."""
    return ("%.2f" % value).rstrip("0").rstrip(".")


def build(dbc, conf):
    changed = []

    # Rogue: Rupture
    mult = conf.multiplier("ClassTweaks.Rogue.Rupture.DamageMultiplier")
    text = RUPTURE_TEXT
    if mult != 1.0:
        text = re.sub(r"\)\*(\d)\}", lambda m: ")*%s*%s}" % (m.group(1), shown(mult)), RUPTURE_TEXT)
        changed.append("Rupture damage x%s" % shown(mult))
    for spell in RUPTURE:
        dbc.row(spell, "Rupture")
        dbc.set_text(spell, F_DESCRIPTION, text)

    # Rogue: Find Weakness
    bypass = conf.flag("ClassTweaks.Rogue.FindWeakness.PoisonBypass")
    for rank, spell in enumerate(FIND_WEAKNESS, 1):
        dbc.row(spell, "Find Weakness")
        text = FIND_WEAKNESS_TEXT
        if bypass:
            text += ("\r\n\r\nYour poisons and Envenom also hit creatures that are immune to Nature." if rank == 3 else
                     "\r\n\r\nAt rank 3, your poisons and Envenom also hit creatures that are immune to Nature.")
        dbc.set_text(spell, F_DESCRIPTION, text)
    if bypass:
        changed.append("Find Weakness poison bypass")

    # Hunter: Spirit Bond
    mult = conf.multiplier("ClassTweaks.Hunter.SpiritBond.HealMultiplier")
    for talent, aura in SPIRIT_BOND.items():
        dbc.row(talent, "Spirit Bond")
        dbc.row(aura, "Spirit Bond")
        pct = SPIRIT_BOND_AURA_PCT[aura] * mult
        talent_text = SPIRIT_BOND_TALENT_TEXT % (aura, aura)
        aura_text = SPIRIT_BOND_AURA_TEXT % (aura, aura)
        aura_tooltip = SPIRIT_BOND_AURA_TOOLTIP
        if pct == int(pct):
            dbc.set(aura, F_BASE_POINTS, int(pct) - 1)  # die sides 1: value = base points + 1
        else:  # a fraction can't be a spell value: write it into the text
            dbc.set(aura, F_BASE_POINTS, SPIRIT_BOND_AURA_PCT[aura] - 1)
            token = "$%ds1" % aura
            talent_text = talent_text.replace(token, shown(pct))
            aura_text = aura_text.replace(token, shown(pct))
            aura_tooltip = aura_tooltip.replace("$s1", shown(pct))
        dbc.set_text(talent, F_DESCRIPTION, talent_text)
        dbc.set_text(aura, F_DESCRIPTION, aura_text)
        dbc.set_text(aura, F_TOOLTIP, aura_tooltip)
    if mult != 1.0:
        changed.append("Spirit Bond heal x%s" % shown(mult))

    # Hunter: Invigoration
    mana = max(INVIGORATION_STOCK_PCT, conf.whole("ClassTweaks.Hunter.Invigoration.ManaPct"))
    focus = conf.whole("ClassTweaks.Hunter.Invigoration.PetFocus")
    dbc.row(INVIGORATION_MANA, "Invigoration")
    dbc.set(INVIGORATION_MANA, F_BASE_POINTS, mana - 1)
    text = INVIGORATION_TEXT
    if focus:
        text = text[:-1] + " and your pet gains %d Focus." % focus
    for spell in INVIGORATION:
        dbc.row(spell, "Invigoration")
        dbc.set_text(spell, F_DESCRIPTION, text)
    if mana != INVIGORATION_STOCK_PCT:
        changed.append("Invigoration %d%% mana" % mana)
    if focus:
        changed.append("Invigoration %d pet Focus" % focus)

    # Hunter: Ferocious Inspiration
    all_damage = conf.flag("ClassTweaks.Hunter.FerociousInspiration.AllDamage")
    for spell, aura in FEROCIOUS_INSPIRATION.items():
        dbc.row(spell, "Ferocious Inspiration")
        text = FEROCIOUS_INSPIRATION_TEXT % (aura, aura)
        if all_damage:
            text = text.replace("increases the damage dealt by Arcane Shot and Steady Shot",
                                "increases all damage dealt by you and your pet")
        dbc.set_text(spell, F_DESCRIPTION, text)
    if all_damage:
        changed.append("Ferocious Inspiration all damage")

    # Hunter: Cobra Strikes
    chances = []
    for rank, (spell, stock) in enumerate(COBRA_STRIKES.items(), 1):
        dbc.row(spell, "Cobra Strikes")
        chance = min(100, conf.whole("ClassTweaks.Hunter.CobraStrikes.ChanceRank%d" % rank)) or stock
        dbc.set(spell, F_PROC_CHANCE, chance)
        chances.append(chance)
    if chances != list(COBRA_STRIKES.values()):
        changed.append("Cobra Strikes %s%%" % "/".join(map(str, chances)))

    # Priest: Smite and Holy Fire
    mult = conf.multiplier("ClassTweaks.Priest.SmiteHolyFire.DamageMultiplier")

    def damage(spell, effect, base, die, per_level=0.0):
        low, high = rounded((base + 1) * mult), rounded((base + die) * mult)
        dbc.set(spell, F_BASE_POINTS + effect, low - 1)
        dbc.set(spell, F_DIE_SIDES + effect, high - low + 1)
        dbc.set_float(spell, F_POINTS_PER_LEVEL + effect, per_level * mult)

    for spell, (base, die, per_level) in SMITE.items():
        dbc.row(spell, "Smite")
        damage(spell, 0, base, die, per_level)
    for spell, (base, die, per_level, tick) in HOLY_FIRE.items():
        dbc.row(spell, "Holy Fire")
        damage(spell, 0, base, die, per_level)
        damage(spell, 1, tick, 1)
    if mult != 1.0:
        changed.append("Smite and Holy Fire damage x%s" % shown(mult))

    # Priest: Holy Concentration
    aoe = conf.flag("ClassTweaks.Priest.HolyConcentration.AoEProcs")
    for spell, buff in HOLY_CONCENTRATION.items():
        dbc.row(spell, "Holy Concentration")
        text = HOLY_CONCENTRATION_TEXT % (buff, buff)
        if aoe:
            text = text[:-1] + ", or with Circle of Healing or Prayer of Healing if you have the Circle of Healing talent."
        dbc.set_text(spell, F_DESCRIPTION, text)
    if aoe:
        changed.append("Holy Concentration from Circle of Healing and Prayer of Healing")

    return changed


# --- MPQ (same StormLib calls and flags as the other patch builders) ------------------------------

def stormlib():
    lib = ctypes.CDLL(os.environ.get("STORMLIB", "/usr/local/lib/libstorm.dylib"))
    handle = ctypes.c_void_p
    lib.SFileOpenArchive.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(handle)]
    lib.SFileCreateArchive.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(handle)]
    lib.SFileExtractFile.argtypes = [handle, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    lib.SFileAddFileEx.argtypes = [handle, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
    lib.SFileCloseArchive.argtypes = [handle]

    class FindData(ctypes.Structure):
        _fields_ = [("cFileName", ctypes.c_char * 1024), ("szPlainName", ctypes.c_char_p),
                    ("dwHashIndex", ctypes.c_uint), ("dwBlockIndex", ctypes.c_uint),
                    ("dwFileSize", ctypes.c_uint), ("dwFileFlags", ctypes.c_uint),
                    ("dwCompSize", ctypes.c_uint), ("dwFileTimeLo", ctypes.c_uint),
                    ("dwFileTimeHi", ctypes.c_uint), ("lcLocale", ctypes.c_uint)]

    lib.SFileFindFirstFile.argtypes = [handle, ctypes.c_char_p, ctypes.POINTER(FindData), ctypes.c_char_p]
    lib.SFileFindFirstFile.restype = handle
    lib.SFileFindNextFile.argtypes = [handle, ctypes.POINTER(FindData)]
    lib.SFileFindClose.argtypes = [handle]
    # They return a C++ bool, one byte: read as ctypes' default int, the rest of the register can
    # make false read true.
    for name in ("SFileOpenArchive", "SFileCreateArchive", "SFileExtractFile", "SFileAddFileEx",
                 "SFileCloseArchive", "SFileFindNextFile", "SFileFindClose"):
        getattr(lib, name).restype = ctypes.c_bool
    return lib, handle, FindData


def extract_all(mpq, folder):
    lib, handle, FindData = stormlib()
    h = handle()
    if not lib.SFileOpenArchive(mpq.encode(), 0, 0x100, ctypes.byref(h)):
        sys.exit("can't open %s" % mpq)

    names = []
    found = FindData()
    search = lib.SFileFindFirstFile(h, b"*", ctypes.byref(found), None)
    while search:
        name = found.cFileName.decode()
        if name in names:  # the search came round again: stop rather than loop
            break
        names.append(name)
        if not lib.SFileFindNextFile(search, ctypes.byref(found)):
            break
    if search:
        lib.SFileFindClose(search)

    files = []
    for name in names:
        if name in ("(listfile)", "(attributes)", "(signature)"):
            continue
        dst = os.path.join(folder, *name.split("\\"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if not lib.SFileExtractFile(h, name.encode(), dst.encode(), 0):
            sys.exit("can't extract %s" % name)
        files.append((dst, name))
    lib.SFileCloseArchive(h)
    return files


def pack(out, files):
    lib, handle, _ = stormlib()
    if os.path.exists(out):
        os.remove(out)
    h = handle()
    # MPQ v1 with a listfile and attributes; each file zlib-compressed.
    if not lib.SFileCreateArchive(out.encode(), 0x00300000, max(16, len(files) * 2), ctypes.byref(h)):
        sys.exit("can't create %s" % out)
    for src, name in files:
        if not lib.SFileAddFileEx(h, src.encode(), name.encode(), 0x80000200, 0x02, 0x02):
            sys.exit("can't add %s" % name)
    lib.SFileCloseArchive(h)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--conf", help="the realm's mod_class_tweaks.conf (default: the module's defaults)")
    parser.add_argument("--from-mpq", help="the highest client patch MPQ that has DBFilesClient\\Spell.dbc")
    parser.add_argument("--out", help="with --from-mpq: the new MPQ (every file of the old one, Spell.dbc changed)")
    parser.add_argument("--dbc", help="instead of --from-mpq: a Spell.dbc, changed in place")
    args = parser.parse_args()
    if bool(args.from_mpq) == bool(args.dbc):
        parser.error("give --from-mpq or --dbc")
    if bool(args.from_mpq) != bool(args.out):
        parser.error("--from-mpq and --out go together")
    if args.out and os.path.abspath(args.out) == os.path.abspath(args.from_mpq):
        parser.error("--out must be a different file from --from-mpq")

    conf = Config(args.conf)
    work = tempfile.mkdtemp(prefix="class-tweaks-tooltips-")
    try:
        if args.from_mpq:
            files = extract_all(args.from_mpq, os.path.join(work, "mpq"))
            spell = next((src for src, name in files if name.lower() == "dbfilesclient\\spell.dbc"), None)
            if spell is None:
                sys.exit("%s has no DBFilesClient\\Spell.dbc; use the highest patch that has one" % args.from_mpq)
        else:
            spell = args.dbc

        dbc = SpellDbc(spell)
        changed = build(dbc, conf)
        dbc.write(spell)

        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            pack(args.out, files)
        print("%s: %s" % (args.out or args.dbc, "; ".join(changed) if changed else "all stock"))
    finally:
        shutil.rmtree(work)


if __name__ == "__main__":
    main()
