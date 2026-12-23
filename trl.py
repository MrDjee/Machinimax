"""Lecture et ecriture des films The Movies (.trl).

Structure relevee dans MoviesSE.exe (FUN_007563d0, FUN_00755c30, FUN_00755ee0, FUN_00753350).
  python trl.py verifier <dossier>     controle tous les films et leur reecriture
  python trl.py lire <fichier.trl>     decrit un film
"""
import glob, hashlib, os, re, struct, sys

HEADER_SIZE = 0x10A0
CHECKSUM_OFFSET = 0x2E2


def checksum(data):
    step = len(data) % 11 or 0x11
    total = sum((b - 256 if b > 127 else b) for b in data[0:len(data):step])
    return hashlib.md5(data + str(total).encode() + b"80").digest()


def text(b):
    return b.split(b"\0", 1)[0].decode("latin1")


def wtext(b):
    return b.decode("utf-16-le", "ignore").split("\0", 1)[0]


class Scene:
    """Bloc de type 1 : 0xE8 octets, puis listes, puis 0xA4 octets de fin."""

    SETS, ACTORS, PROPS, EXTRAS = 0x35 * 4, 0x36 * 4, 0x37 * 4, 0x38 * 4

    def __init__(self, raw):
        self.head = raw[:0xE8]
        counts = struct.unpack_from("<4I", raw, self.SETS)
        p = 0xE8
        self.items = []
        for _ in range(counts[0]):
            self.items.append(raw[p:p + 0x108])
            p += 0x108
        self.actors = []
        for _ in range(counts[1]):
            extra_ptr = struct.unpack_from("<I", raw, p + 0x164)[0]
            size = 0x168
            extra = struct.unpack_from("<I", raw, p + 0x168)[0] if extra_ptr else 0
            size += extra
            self.actors.append(raw[p:p + size])
            p += size
        self.props = []
        for _ in range(counts[2]):
            self.props.append(raw[p:p + 0x50])
            p += 0x50
        self.extras = []
        for _ in range(counts[3]):
            self.extras.append(raw[p:p + 0x24])
            p += 0x24
        self.tail = raw[p:]
        if len(self.tail) != 0xA4:
            raise ValueError(f"fin de scene de {len(self.tail)} octets au lieu de 0xA4")

    def pack(self):
        body = b"".join(self.items + self.actors + self.props + self.extras)
        size = struct.pack("<I", len(self.head) + len(body) + len(self.tail))
        return self.head[:4] + size + self.head[8:] + body + self.tail

    def names(self):
        return sorted(set(m.decode() for m in re.findall(rb"[A-Za-z_][A-Za-z0-9_./-]{3,}\.(?:flm|msh|dds|cos|hd)", self.pack())))


class Film:
    def __init__(self, data):
        if struct.unpack_from("<I", data, 20)[0] != HEADER_SIZE:
            raise ValueError("en-tete inattendu")
        self.header = data[:HEADER_SIZE]
        self.blocks = []
        p = HEADER_SIZE
        while p + 8 <= len(data):
            kind, size = struct.unpack_from("<II", data, p)
            if size < 8 or p + size > len(data):
                raise ValueError(f"bloc {kind} invalide a {p:#x}")
            self.blocks.append((kind, data[p:p + size]))
            p += size
        if p != len(data):
            raise ValueError(f"{len(data) - p} octets en trop")

    @property
    def title(self):
        return wtext(self.header[24:24 + 0x208])

    def scenes(self):
        return [Scene(b) for k, b in self.blocks if k == 1]

    def pack(self):
        out = bytearray(self.header)
        for kind, block in self.blocks:
            block = bytearray(block)
            if kind == 5:
                block[8 + CHECKSUM_OFFSET:8 + CHECKSUM_OFFSET + 16] = checksum(bytes(out))
            out += block
        return bytes(out)


def describe(path):
    film = Film(open(path, "rb").read())
    print(f"{os.path.basename(path)} : titre {film.title!r}, blocs {[k for k, _ in film.blocks]}")
    for i, s in enumerate(film.scenes()):
        print(f"  scene {i} : {len(s.items)} elements, {len(s.actors)} acteurs, {len(s.props)} accessoires, {len(s.extras)} autres")
        print("    ", ", ".join(s.names()))


def verify(folder):
    bad = 0
    for path in sorted(glob.glob(os.path.join(folder, "*.trl"))):
        data = open(path, "rb").read()
        try:
            film = Film(data)
            scenes = film.scenes()
            same_scenes = all(s.pack() == b for s, (k, b) in zip(scenes, [x for x in film.blocks if x[0] == 1]))
            same = film.pack() == data
            print(f"{os.path.basename(path):40} {len(scenes):3} scenes  scenes identiques={same_scenes}  fichier identique={same}")
            bad += not (same and same_scenes)
        except ValueError as e:
            print(f"{os.path.basename(path):40} ERREUR {e}")
            bad += 1
    print("problemes :", bad)


if __name__ == "__main__":
    {"verifier": verify, "lire": describe}[sys.argv[1]](sys.argv[2])
