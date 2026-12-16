#!/usr/bin/env python3
"""The language pack: the files of the player's European disc (GEAP8P: English, French, German and Spanish) that the
port reads, with SOAL_LANG set, before the American disc's (port/host/lang.c, dvd.c).

The European field scripts hold the four languages, so they replace the American ones whole; they need the European
program's font and the field models they were made with (some of them load models by language, a090a0-3.mld and
a297ae/f/g/s.mld, and the scene models those replace are left almost empty on that disc). The game's other data
(battles, enemies, sound samples) is the same on both discs.

Nothing read here is kept in the repository: the pack goes into the build folder.

    python tools/3ds/lang_pack.py PAL_DISC [--us US_DISC] [--out FOLDER]

PAL_DISC and US_DISC are extracted discs, with files/ and sys/ (dtk vfs cp, as make_cia.sh does); US_DISC defaults to
build/disc-extract, FOLDER to build/lang. The pack is FOLDER/files, laid out as the disc's files/, with a file `stamp`
("FORMAT GEAE8P GEAP8P"): the program reads a pack only of its own format (SOAL_LANG_VERSION, port/3ds/data_title.h).
cia.py --languages makes it the add-on title soal-lang.cia.

The program's own text (item, spell and ship names, their descriptions, menus, the logbook, the discoveries) is in the
American program; the European program asks its .sot files for it by table and index instead. For each language the
pack also holds text/LANGUAGE.bin, the American program's strings replaced by that language's (TABLES below says where
each table is in the American program; port/host/lang.c applies it when the program is loaded):

    "SOLT", version 1, the number of writes, the number of strings (big-endian words)
    each write: address, length, the bytes (NUL included), padded to 4: written over the program at that address
    each string: length, the number of slots, the slots' addresses, the bytes (NUL included), padded to 4: the string
        is put in memory the game does not use, and each slot (a word of the program that points at the American
        string) is made to point at it; a slot with its lowest bit set is instead the address of an American string
        too short for its translation, which the code that names it asks port_text() for (lang.c)
"""
import argparse
import bisect
import hashlib
import re
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import disc_art  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# The European program's text: its font, and the tables of the program's own text by language (used later).
WHOLE = ["FontData.EU", "english.sot", "french.sot", "german.sot", "spanish.sot"]

# Field models that differ for another reason than the language, kept as the American disc has them: the sky of
# a200a.mld has three cloud layers on the American disc that the European one does not (the European scripts draw it
# the same way). The other models that differ add the languages' versions of pictures with text in them (ships'
# names, captions), or (a090a, a297a) leave theirs to models of each language that the European scripts load.
KEEP_AMERICAN = {"field/a200a.mld"}

LANGUAGES = ["english", "french", "spanish", "german"]  # the scripts' numbers (lang.c)

# Where each table of the .sot files is in the American program (GEAE8P, main.dol of revision 0). Found by looking for
# the European English strings there; the strings that differ (spelling fixed, Japanese placeholders in unused
# entries) are placed by their neighbours.
#   ("slots", base, stride[, group, inner, count])  the program points at string k from the word at
#        base + (k // group) * stride + (k % group) * inner: the translation goes elsewhere and the word points at it
#   ("fields", base, stride[, count])  string k is the name at the start of record k (base + k * stride), written over
#        in place (the room is what the records leave before their next nonzero byte)
#   ("at", {k: [addresses]})  strings the code names one by one, written over in place (the room is what is free
#        before the next string or symbol)
# Tables not listed are the Dreamcast's (its disc changes, its memory unit), the save files' names (which must not
# change) or are not in the American program.
TABLES = {
    "sotBtlContinue": ("at", {0: [0x802ACC64], 1: [0x802ACC84]}),
    "EnspatkDataTable": ("fields", 0x802AD440, 0x24),
    "sotBtlPCAction": ("at", {0: [0x802B0C10], 1: [0x802B0C1C], 2: [0x802B0C2C], 5: [0x802B0C3C],
                              6: [0x802B0C4C], 8: [0x802B0C5C], 9: [0x802B0C6C]}),
    "sotBtlResult": ("at", {0: [0x802B48CC, 0x802EBB48]}),
    "sotPauseMenu": ("slots", 0x802E2878, 4),
    "guildShopMsgTbl": ("slots", 0x802ED218, 4),
    "guildDataTbl": ("slots", 0x802ED258, 0x28, 3, 4),
    "guildMsgTbl": ("slots", 0x802EE040, 4),
    "IslandTbl": ("slots", 0x802E38BC, 0x14),
    "sotBtlEnd": ("at", {0: [0x803497E8], 1: [0x802B1B44], 2: [0x803497D0], 3: [0x802B1B34]}),
    "lWmapTownName": ("slots", 0x802B2080, 8),
    "NisshiData": ("slots", 0x802EBA08, 0xC),
    **{"NisshiTxt%d" % k: ("slots", 0x802EB080 + 4 * k, 4) for k in range(24)},
    "OptionData": ("slots", 0x802E990C, 0x14, 4, 4),
    "savenameTbl": ("slots", 0x802B9428, 4),
    "sotSbpMenu": ("at", {0: [0x802B3458], 1: [0x802B34B0], 2: [0x802B34F8], 3: [0x802B3534]}),
    "SbMagicOrder": ("slots", 0x802E6F68, 4),
    "SbNothingName": ("slots", 0x802E6FCC, 4),
    "SbGutsName": ("slots", 0x802E6FF0, 4),
    "SbActionName": ("slots", 0x802E702C, 0xC),
    "RIDE_ONOFF": ("at", {0: [0x802B44C0, 0x802E8F60], 1: [0x8034B2AC]}),
    "sotStatusCharaCard": ("at", {0: [0x8034AD0C, 0x8034B944], 1: [0x8034AD14, 0x8034B94C],
                                  2: [0x8034AD20, 0x8034B954]}),
    "StaCmdName": ("slots", 0x802E8FD0, 4),
    "MoonSeedName": ("at", {0: [0x802E9640], 1: [0x802E964C], 2: [0x802E9660]}),
    "STACMD_CREWJOB": ("fields", 0x802E98A0, 9),
    "ExpLabel": ("slots", 0x803467C0, 4),
    "sotShipCard": ("at", {0: [0x8034B44C], 1: [0x8034B42C]}),
    "NO_EQUIP": ("at", {1: [0x802B8D80, 0x802EBB20, 0x802EBB34, 0x802EE634], 3: [0x802EBB54], 4: [0x802EBB68],
                        5: [0x802EBB7C]}),
    "VMRESULT_TITLE": ("slots", 0x802EBCB0, 4, 1, 0, 4),
    "WmemTbl": ("at", {0: [0x803467E8], 1: [0x803467F0], 2: [0x803467F8], 3: [0x80346800], 4: [0x80346808],
                       5: [0x8034680C], 9: [0x802B648C, 0x802EBE7C]}),
    "WmemMsgTbl": ("slots", 0x802B6814, 4),
    "shopDataBaseTbl": ("slots", 0x802EC0A4, 0x68),
    "cmdString": ("slots", 0x802EC01C, 8),
    "cardmsgtbl": ("slots", 0x802EC04C, 4),
    "MagicMessageDataTable": ("slots", 0x802F6918, 4),
    "WeaponMessageDataTable": ("slots", 0x802F6A10, 4),
    "ArmorMessageDataTable": ("slots", 0x802F6B50, 4),
    "AccessoryMessageDataTable": ("slots", 0x802F6C90, 4),
    "IppanItemMessageDataTable": ("slots", 0x802F6DD0, 4),
    "ClearItemMessageDataTable": ("slots", 0x802F6F10, 4),
    "ShipHouMessageDataTable": ("slots", 0x802F7050, 4),
    "ShipAccessoryMessageDataTable": ("slots", 0x802F70F0, 4),
    "ShipItemMessageDataTable": ("slots", 0x802F7190, 4),
    "ShipMagicMessageDataTable": ("slots", 0x802F7208, 4),
    "ShipCrewMessageDataTable": ("slots", 0x802F7298, 4),
    "HakkenMes": ("slots", 0x80346850, 4),
    "HamachouTalkData": ("slots", 0x802F781C, 4),
    "MagicDataTable": ("fields", 0x802C4BF0, 0x30),
    "WeaponDataTable": ("fields", 0x802C5790, 0x20),
    "ArmorDataTable": ("fields", 0x802C6190, 0x28),
    "AccessDataTable": ("fields", 0x802C6E10, 0x28),
    "IppanItemDataTable": ("fields", 0x802C7C34, 0x24),
    "ClearItemDataTable": ("fields", 0x802C8774, 0x16),
    "OtokogiDataTable": ("fields", 0x802C8E54, 0x22),
    "sotScptMessage": ("at", {0: [0x802D6388], 1: [0x802D642C], 2: [0x802D63F0], 3: [0x802D6630], 4: [0x802D6410],
                              5: [0x802D6468], 6: [0x802D63C0], 7: [0x8034C27C], 8: [0x802D64B8]}),
    "PlShipInitParamP": ("fields", 0x802D6740, 0x64),
    "EnShipInitParamP": ("fields", 0x802D6934, 0x78),
    "ShipWeaponParamP": ("fields", 0x802D7E4C, 0x24),
    "ShipAccessParamP": ("fields", 0x802D83EC, 0x28),
    "ShipItemParamP": ("fields", 0x802D8A2C, 0x24),
    "ShipCrewParamP": ("fields", 0x802D8E64, 0x24),
    "EnemyShipActionNameTable": ("slots", 0x802F8698, 4),
    "hakkenNameDisp": ("slots", 0x80346810, 4),
    "wanted_name": ("slots", 0x802EBF7C, 4, 1, 0, 8),
    "wanted_info": ("slots", 0x802EBF9C, 4),
    "wanted_l_info": ("slots", 0x802EBFDC, 4),
    "ln_chara": ("fields", 0x802F7538, 0x28, 17),
    "gMsgTbl": ("slots", 0x802F9238, 4),
    "MF_GET_MESSAGE": ("at", {0: [0x802C4824]}),
}
# Tables of messages for the script's message window: their \n stays two characters, as the American program has it.
MESSAGES = {"sotScptMessage", "HakkenMes", "MF_GET_MESSAGE"}


def disc_id(disc):
    boot = disc / "sys" / "boot.bin"
    return boot.read_bytes()[:6].decode("ascii", "replace") if boot.exists() else None


def index(files):
    """Every file under `files` by its path in lower case (the disc's names are of mixed case)."""
    return {p.relative_to(files).as_posix().lower(): p for p in files.rglob("*") if p.is_file()}


def same(a, b):
    if a.stat().st_size != b.stat().st_size:
        return False
    with a.open("rb") as fa, b.open("rb") as fb:
        while True:
            x, y = fa.read(1 << 20), fb.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


class Program:
    """The American main.dol: its bytes by address, and where its symbols start (config/GEAE8P/symbols.txt)."""

    def __init__(self, dol_path):
        self.data = dol_path.read_bytes()
        expected = (ROOT / "config" / "GEAE8P" / "build.sha1").read_text().split()[0]
        if hashlib.sha1(self.data).hexdigest() != expected:
            sys.exit(f"{dol_path}: not the American program this port is made for (sha1 {expected})")
        header = struct.unpack_from(">54I", self.data, 0)
        self.sections = [(header[18 + i], header[i], header[36 + i]) for i in range(18) if header[36 + i]]
        starts = set()
        for line in (ROOT / "config" / "GEAE8P" / "symbols.txt").read_text(encoding="latin-1").splitlines():
            m = re.match(r"\S+ = \.\w+:0x([0-9A-Fa-f]+);", line)
            if m:
                starts.add(int(m.group(1), 16))
        self.symbols = sorted(starts)

    def offset(self, address):
        for start, offset, size in self.sections:
            if start <= address < start + size:
                return offset + address - start
        raise ValueError("%08X is not in the program" % address)

    def word(self, address):
        return struct.unpack_from(">I", self.data, self.offset(address))[0]

    def string(self, address):
        o = self.offset(address)
        return self.data[o:self.data.index(b"\0", o)]

    def room(self, address):
        """The bytes from `address` to the next nonzero byte after its string, or to the next symbol if sooner."""
        o = self.offset(address)
        end = self.data.index(b"\0", o)
        while end < len(self.data) and self.data[end] == 0:
            end += 1
        i = bisect.bisect_right(self.symbols, address)
        if i < len(self.symbols):
            end = min(end, o + self.symbols[i] - address)
        return end - o


def sot_tables(path):
    """{table: [strings]} of a .sot file (little-endian: the count, then 48-byte entries: name, offset, -1, count,
    -1, size; the strings NUL-terminated)."""
    data = path.read_bytes()
    count = struct.unpack_from("<I", data, 0)[0]
    tables = {}
    for i in range(count):
        o = 16 + i * 48
        name = data[o:o + 32].split(b"\0")[0].decode("ascii")
        offset, _, n, _, size = struct.unpack_from("<IIHHI", data, o + 32)
        tables[name] = data[offset:offset + size].split(b"\0")[:n]
    return tables


# Signs of the American program that its single-byte text cannot show (Shift-JIS), written as the European program
# has them, the same in every language: the results' full-width digits, the quantity signs, question marks.
SIGNS = {**{0x80349750 + 4 * digit: b"%d " % digit for digit in range(10)},  # fldResultsDigitZero to Nine
         0x803497E0: b" x",  # fldResultsItemQuantitySeparator
         0x8034B7B8: b" x",  # wshopQuantityPrefix
         0x8034B984: b"x",  # the shops' other quantity sign
         0x8034C138: b"? ? ?",  # an item not yet known
         0x802B45D8: b"? ? ? ? ? ? ? ?",  # statusMenuJournalLockedEntryText
         0x802B8F94: b"? ? ? ? ? ? ? ? "}  # the bounty poster's name not yet known


def text_patch(program, tables):
    """(writes, strings, report) for one language: writes {address: bytes}, strings [(bytes, [slots])]. A string too
    long for its place is moved, and its "slot" is its American address plus 1: port_text() gives the moved one."""
    writes, owners, strings, moved, overflows, conflicts = {}, {}, [], {}, [], []
    for name, spec in TABLES.items():
        texts = tables.get(name)
        if texts is None:
            continue
        kind = spec[0]
        if name not in MESSAGES:
            texts = [t.replace(b"\\n", b"\n") for t in texts]
        if kind == "slots":
            base, stride = spec[1], spec[2]
            group, inner, count = (spec[3:] + (1, 0, len(texts))[len(spec) - 3:])[:3]
            for k, text in enumerate(texts[:count]):
                slot = base + (k // group) * stride + (k % group) * inner
                if program.word(slot) == 0:
                    continue  # no string in the American program (an unused entry)
                strings.append((text + b"\0", [slot]))
            continue
        if kind == "fields":
            base, stride = spec[1], spec[2]
            count = spec[3] if len(spec) > 3 else len(texts)
            places = {k: [base + k * stride] for k in range(count)}
            room = min(min(program.room(base + k * stride), stride) for k in range(count))
        else:
            places, room = spec[1], None
        for k, addresses in places.items():
            text = texts[k] + b"\0"
            for address in addresses:
                limit = room if room is not None else program.room(address)
                if len(text) > limit:
                    text = texts[k].strip(b" ") + b"\0"  # the European program's centring spaces
                if len(text) > limit:
                    # too long for its place: put elsewhere, for the code that asks port_text() for it
                    overflows.append((name, k, address, len(text), limit, texts[k]))
                    if address not in moved:
                        moved[address] = text
                        strings.append((text, [address | 1]))
                    continue
                if address in writes and writes[address] != text:
                    conflicts.append((name, k, address, owners[address]))
                    continue
                writes[address], owners[address] = text, (name, k)
    for address, sign in SIGNS.items():
        assert len(sign) < program.room(address) and address not in writes, hex(address)
        writes[address] = sign + b"\0"
    return writes, strings, (overflows, conflicts)


def pack_text(writes, strings):
    out = [b"SOLT", struct.pack(">III", 1, len(writes), len(strings))]
    for address, text in sorted(writes.items()):
        out.append(struct.pack(">II", address, len(text)) + text + b"\0" * (-len(text) % 4))
    for text, slots in strings:
        out.append(struct.pack(">II", len(text), len(slots)) + b"".join(struct.pack(">I", s) for s in slots)
                   + text + b"\0" * (-len(text) % 4))
    return b"".join(out)


def make_text(pal_files, us_disc, out, verbose=False):
    """Write text/LANGUAGE.bin for each language; report what did not fit."""
    program = Program(us_disc / "sys" / "main.dol")
    (out / "text").mkdir(parents=True, exist_ok=True)
    for language in LANGUAGES:
        sot = next(p for p in pal_files.iterdir() if p.name.lower() == language + ".sot")
        writes, strings, (overflows, conflicts) = text_patch(program, sot_tables(sot))
        data = pack_text(writes, strings)
        (out / "text" / (language + ".bin")).write_bytes(data)
        room = sum(len(t) + (-len(t) % 4) for t, _ in strings)
        print(f"{language}: {len(writes)} strings written over, {len(strings)} moved ({room} bytes), "
              f"{len(overflows)} of them too long for their place, {len(conflicts)} places another table took")
        if verbose:
            for name, k, address, need, limit, text in overflows:
                print(f"    moved: {name}[{k}] at {address:08X}: {need} > {limit}: {text[:60]!r}")
            for name, k, address, owner in conflicts:
                print(f"    taken: {name}[{k}] at {address:08X} by {owner[0]}[{owner[1]}]")


# The pictures with text (the menus, the battle's commands and status icons, the results, the title, the warning, the
# ending): the American disc's file, and the European disc's file for each language in LANGUAGES' order, which the
# European program names by a letter or a number after the English one's. The texture lists their code indexes hold
# the same textures in the same order as the American files' (some names have the language's letter at the end, which
# the game's lookups by name do not compare), so they are used whole, in the pack's folder of their language
# (LANGUAGE/, read before the pack's other files) under the American name.
LETTERS, DIGITS = ("", "f", "s", "g"), ("", "1", "2", "3")
PICTURES = [
    ("battle/stsicon.mld", "battle/stsicon%s.mld", LETTERS),
    ("field/stsicon.mld", "field/stsicon%s.mld", LETTERS),
    ("battle/command.mld", "battle/command%s.mld", LETTERS),
    ("battle/PCWindow.mld", "battle/pcwindow%s.mld", LETTERS),
    ("field/Sprite00.mld", "field/sprite00%s.mld", LETTERS),
    ("field/ts000110.gvr", "field/ts000110%s.gvr", LETTERS),  # the results' atlas, also the menus' screen copy
    ("field/HrsBin_sbp.mll", "field/hrsbin_sbp%s.mll", LETTERS),
    ("field/save_hrs.mll", "field/save_hrs%s.mll", ("e", "f", "s", "g")),
    ("field/shop_hrse.mll", "field/shop_hrs%s.mll", ("e", "f", "s", "g")),
    ("title/ts900000.mld", "title/ts900000%s.mld", LETTERS),
    ("title/warning.mld", "title/warning%s.mld", LETTERS),
    ("ending/sr.mll", "ending/sr%s.mll", DIGITS),
    ("ending/srok.mll", "ending/srok%s.mll", DIGITS),
]
# The European disc's one file for every language: the layouts of the menus' pictures above (where each picture is
# cut from its texture, laid out anew for the four languages), and the enemies' models, whose names over them in battle
# are Latin words on that disc instead of English ones.
SHARED = ["battle/HrsBinCW.bin", "field/HrsBin_Status.mll", "field/hrs_wmap.mll"]
SHARED_FOLDERS = ["bchara"]
# The world map's pages (field/sekai2NN.mld): the European ones hold the place names in the four languages as textures
# xxx_N + the American name (N the language's number), and their models differ; the American page is kept with the
# language's place names written over its own.
MAP_PAGES = "field/sekai2%02d.mld"


def model_textures(data):
    """[(name, offset, size)] of a model's textures in its directory's order: the word at 16 points to their count and
    44-byte records (a name of 32 bytes, the size in the last word); the textures follow, from the next 32 bytes."""
    table = struct.unpack_from(">I", data, 16)[0]
    count = struct.unpack_from(">I", data, table)[0]
    at = (table + 4 + 44 * count + 31) & ~31
    found = []
    for i in range(count):
        record = table + 4 + 44 * i
        size = struct.unpack_from(">I", data, record + 40)[0]
        found.append((data[record:record + 32].split(b"\0")[0].decode("latin-1"), at, size))
        at += size
    return found


def aklz_pack(data):
    """The game's compression (disc_art.aklz reads it): greedy references of 3 to 18 bytes up to 4,078 bytes back."""
    n = len(data)
    out = bytearray(b"AKLZ\x7e\x3f\x51\x64\x3d\xcc\xcc\xcd" + struct.pack(">I", n))
    heads = {}
    i, bit, flags_at = 0, 8, 0
    while i < n:
        if bit == 8:
            flags_at, bit = len(out), 0
            out.append(0)
        best, best_at = 0, 0
        chain = heads.get(data[i:i + 3]) if i + 3 <= n else None
        if chain:
            limit = min(18, n - i)
            for p in reversed(chain):
                if i - p > 4078:
                    break
                length = 3
                while length < limit and data[p + length] == data[i + length]:
                    length += 1
                if length > best:
                    best, best_at = length, p
                    if length == limit:
                        break
        if best >= 3:
            read = (0xFEE + best_at) & 0xFFF
            out += bytes((read & 0xFF, (read >> 4) & 0xF0 | (best - 3)))
            step = best
        else:
            out[flags_at] |= 1 << bit
            out.append(data[i])
            step = 1
        for j in range(i, min(i + step, n - 2)):
            chain = heads.setdefault(data[j:j + 3], [])
            chain.append(j)
            if len(chain) > 48:
                del chain[:16]
        i += step
        bit += 1
    return bytes(out)


def load(path):
    data = path.read_bytes()
    return disc_art.aklz(data) if disc_art.is_aklz(data) else data


def texture_sums(data, name):
    """{texture name without a language's letter: (sum, width, height, format)} of a model, a list of them (.mll) or a
    texture (.gvr): the sum of the first level's bytes as port/host/gfx_tex.c's sum_of makes it (the port's pictures
    and the sides of the results are found by it). Formats with a palette left out (their sums take the palette in)."""
    def one(block):
        at = block.find(b"GVRT")
        try:
            texture = disc_art.gvr(block, at) if at >= 0 else None
        except (IndexError, ValueError, struct.error):
            texture = None
        if not texture:
            return None
        if texture["format"] >= 8:
            return None
        width, height, start = texture["levels"][0]
        size = disc_art.level_size(width, height, texture["format"])
        return sum_of(block[start:start + size]), width, height, texture["format"]

    def model(block, found):
        try:
            for texture, at, size in model_textures(block):
                value = one(block[at:at + size])
                key = texture[:-1] if texture[-1:] in "efgs" and texture[:-1][-1:].isdigit() else texture
                if value:
                    found[re.sub(r"^xxx_\d", "", key)] = value
        except (struct.error, ValueError, IndexError):
            pass

    found = {}
    lower = name.lower()
    if lower.endswith(".gvr"):
        value = one(data)
        if value:
            found[""] = value
    elif lower.endswith(".mld"):
        model(data, found)
    elif lower.endswith(".mll"):
        count = struct.unpack_from(">H", data, 4)[0]
        for i in range(count):
            entry = 8 + 32 * i
            part = data[entry:entry + 20].split(b"\0")[0].decode("latin-1")
            offset, size = struct.unpack_from(">II", data, entry + 20)
            if part.lower().endswith(".mld"):
                sub = {}
                model(data[offset:offset + size], sub)
                found.update({part.lower() + "/" + k: v for k, v in sub.items()})
    return found


def sum_of(data):
    """port/host/gfx_tex.c's sum_of from 0: little-endian words in fours, then the bytes left."""
    a, b = 0, 0xFFFFFFFF
    whole = len(data) // 16 * 16
    for (word,) in struct.iter_unpack("<I", data[:whole]):
        a = (a + word) & 0xFFFFFFFF
        b = (b + a) & 0xFFFFFFFF
    for value in data[whole:]:
        a = (a + value) & 0xFFFFFFFF
        b = (b + a) & 0xFFFFFFFF
    return a ^ ((b << 16 | b >> 16) & 0xFFFFFFFF)


def make_pictures(pal, us, us_files, out):
    """Each language's folder (LANGUAGE/ in the pack): its pictures with text, the shared files, the world map's
    pages, and aliases.txt: for each texture of those that the American disc has under the same name with other bytes,
    the language's sum and the American one ("%08X %08X" a line), so that the port's own additions to a picture of the
    American disc (the title's "3D", the sides of the results) go on the language's picture of it too."""
    def us_file(name):
        path = us.get(name.lower())
        if not path:
            sys.exit(f"the American disc has no {name}")
        return path

    def pal_file(name):
        path = pal.get(name.lower())
        if not path:
            sys.exit(f"the European disc has no {name}")
        return path

    shared = [(name, pal_file(name)) for name in SHARED]
    for folder in SHARED_FOLDERS:
        for name, path in sorted(pal.items()):
            if name.startswith(folder + "/") and name in us and not same(path, us[name]):
                shared.append((us[name].relative_to(us_files).as_posix(), path))
    total = 0
    for name, path in shared:
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        total += path.stat().st_size
    print(f"{out}: {len(shared)} files for every language ({total / 1e6:.1f} MB)")

    for k, language in enumerate(LANGUAGES):
        folder = out / language
        aliases = {}
        files = []
        for name, pattern, suffixes in PICTURES:
            american = us_file(name)
            path = pal_file(pattern % suffixes[k])
            if same(path, american):
                continue
            target = folder / american.relative_to(us_files)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            files.append(target)
        for name, path in shared:
            files.append(out / name)
        pages = 0
        for page in range(17):
            name = MAP_PAGES % page
            if name.lower() not in us or name.lower() not in pal:
                continue
            american = load(us[name.lower()])
            european = load(pal[name.lower()])
            theirs = {t: (at, size) for t, at, size in model_textures(european)}
            page_data = bytearray(american)
            for texture, at, size in model_textures(american):
                found = theirs.get("xxx_%d%s" % (k, texture))
                if found and found[1] == size:
                    page_data[at:at + size] = european[found[0]:found[0] + size]
            if page_data != american:
                target = folder / us[name.lower()].relative_to(us_files)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(aklz_pack(bytes(page_data)))
                files.append(target)
                pages += 1
        for target in files:
            rel = target.relative_to(folder if target.is_relative_to(folder) else out).as_posix()
            mine = texture_sums(load(target), rel)
            theirs = texture_sums(load(us_file(rel)), rel)
            for key, (value, width, height, fmt) in mine.items():
                other = theirs.get(key)
                if other and other[0] != value and other[1:] == (width, height, fmt):
                    aliases[value] = other[0]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "aliases.txt").write_text("".join("%08X %08X\n" % item for item in sorted(aliases.items())),
                                             newline="\n")
        size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        print(f"{language}: {len(files) - len(shared) - pages} pictures, {pages} world map pages, "
              f"{len(aliases)} textures of the American disc's, {size / 1e6:.1f} MB")


def wanted(pal, us):
    """(path in the pack, the European file): the scripts, the font and tables, and the field models of the scenes
    (names a + three digits) that differ from the American disc's or that it does not have."""
    chosen = []
    for name, path in sorted(pal.items()):
        top = name.split("/")[0]
        base = name.rsplit("/", 1)[-1]
        if name in (w.lower() for w in WHOLE):
            chosen.append(path)
        elif top == "field" and base.endswith(".sct"):
            chosen.append(path)
        elif top == "field" and base[:1] == "a" and base[1:4].isdigit() and base.endswith((".mld", ".mll", ".mlk")):
            if name in KEEP_AMERICAN:
                continue
            if name not in us or not same(path, us[name]):
                chosen.append(path)
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("pal", type=Path, help="the European disc, extracted (files/, sys/)")
    parser.add_argument("--us", type=Path, default=ROOT / "build" / "disc-extract", help="the American disc, extracted")
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "lang", help="the pack's folder")
    parser.add_argument("--verbose", action="store_true", help="list the strings moved for their length")
    args = parser.parse_args()

    if disc_id(args.pal) != "GEAP8P":
        sys.exit(f"{args.pal}: not the European disc (GEAP8P): {disc_id(args.pal)}")
    if disc_id(args.us) != "GEAE8P":
        sys.exit(f"{args.us}: not the American disc (GEAE8P): {disc_id(args.us)}")
    pal_files, us_files = args.pal / "files", args.us / "files"
    pal, us = index(pal_files), index(us_files)
    missing = [w for w in WHOLE if w.lower() not in pal]
    if missing:
        sys.exit(f"{pal_files}: missing {', '.join(missing)}")

    out = args.out / "files"
    if out.exists():
        shutil.rmtree(out)
    total = scripts = models = 0
    for path in wanted(pal, us):
        rel = path.relative_to(pal_files)
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        total += path.stat().st_size
        scripts += rel.suffix.lower() == ".sct"
        models += rel.suffix.lower() in (".mld", ".mll", ".mlk")
    print(f"{out}: {scripts} scripts, {models} models, {len(WHOLE)} font and text files, {total / 1e6:.1f} MB")
    make_text(pal_files, args.us, out, verbose=args.verbose)
    make_pictures(pal, us, us_files, out)
    header = (ROOT / "port" / "3ds" / "data_title.h").read_text()
    version = re.search(r'^#define SOAL_LANG_VERSION "(\w+)"$', header, re.MULTILINE).group(1)
    # written last: a pack cut short has none, and the program and cia.py refuse it
    (out / "stamp").write_bytes(("%s GEAE8P GEAP8P\n" % version).encode("ascii"))
    print(f"{out}: format {version}")


if __name__ == "__main__":
    main()
