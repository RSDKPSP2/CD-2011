from __future__ import annotations

import argparse
import hashlib
import struct
import zlib
from pathlib import Path
from xml.sax.saxutils import escape

COMM_ID = "NPUB00789_00"
TROPHY_SET_VERSION = "01.01"

TROPHIES = [
    (0, "P", -1, "Sonic CD Platinum", "Unlock all other trophies."),
    (1, "B", 0, "88 Miles Per Hour", "Travel Through Time."),
    (2, "B", 0, "Just One Hug is Enough", "Get a hug from Amy."),
    (3, "B", 0, "Paradise Found", "Complete a zone in the Good Future."),
    (4, "S", 0, "Take the High Road", "Pass the upper Signpost in Collision Chaos Zone 2."),
    (5, "S", 0, "King of the Rings", "Collect 200 rings."),
    (6, "S", 0, "Statue Saviour", "Find the angel statue in Wacky Workbench."),
    (7, "G", 0, "Heavy Metal", "Defeat Metal Sonic without getting hurt."),
    (8, "B", 0, "All Stages Clear!", "Finish the game."),
    (9, "G", 0, "Treasure Hunter", "Collect all the Time Stones."),
    (10, "B", 0, "Dr. Eggman Got Served", "Destroy Dr. Eggman's final machine."),
    (11, "G", 0, "Just in Time!", "Complete Time Attack mode in under 25 minutes."),
    (12, "G", 0, "Saviour of the Planet", "Destroy all robot teleporters and Metal Sonic holograms in the past."),
]

def png(width: int, height: int, pixels: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\0" + pixels[y * width * 4:(y + 1) * width * 4]
                   for y in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))

def decode_png_rgba(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path}")
    pos, chunks = 8, {}
    while pos < len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        kind = data[pos + 4:pos + 8]
        chunks[kind] = chunks.get(kind, b"") + data[pos + 8:pos + 8 + length]
        pos += 12 + length
    w, h, depth, color, comp, filt, interlace = struct.unpack(">IIBBBBB", chunks[b"IHDR"])
    if depth != 8 or comp or filt or interlace or color not in (2, 3, 6):
        raise ValueError(f"unsupported PNG format in {path}")
    bpp = 1 if color == 3 else 3 if color == 2 else 4
    packed = zlib.decompress(chunks[b"IDAT"])
    rows, cursor, prev = [], 0, bytearray(w * bpp)
    for _ in range(h):
        ftype = packed[cursor]
        line = bytearray(packed[cursor + 1:cursor + 1 + w * bpp])
        cursor += 1 + w * bpp
        for i, v in enumerate(line):
            left = line[i - bpp] if i >= bpp else 0
            up = prev[i]
            ul = prev[i - bpp] if i >= bpp else 0
            if ftype == 1:
                line[i] = (v + left) & 0xFF
            elif ftype == 2:
                line[i] = (v + up) & 0xFF
            elif ftype == 3:
                line[i] = (v + ((left + up) >> 1)) & 0xFF
            elif ftype == 4:
                p = left + up - ul
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - ul)
                line[i] = (v + (left if pa <= pb and pa <= pc else up if pb <= pc else ul)) & 0xFF
            elif ftype != 0:
                raise ValueError(f"unsupported PNG filter in {path}")
        rows.append(line)
        prev = line
    flat = b"".join(rows)
    if color == 6:
        return w, h, flat
    out = bytearray(w * h * 4)
    if color == 2:
        for i in range(w * h):
            out[i * 4:i * 4 + 3] = flat[i * 3:i * 3 + 3]
            out[i * 4 + 3] = 255
        return w, h, bytes(out)
    pal, alpha = chunks[b"PLTE"], chunks.get(b"tRNS", b"")
    for i, idx in enumerate(flat):
        out[i * 4:i * 4 + 4] = pal[idx * 3:idx * 3 + 3] + bytes((alpha[idx] if idx < len(alpha) else 255,))
    return w, h, bytes(out)

def resize_png(path: Path, width: int, height: int, letterbox: bool = False) -> bytes:
    sw, sh, src = decode_png_rgba(path)
    out = bytearray(width * height * 4)
    if letterbox:
        scale = min(width / sw, height / sh)
        tw, th = max(1, int(sw * scale)), max(1, int(sh * scale))
        ox, oy = (width - tw) // 2, (height - th) // 2
    else:
        tw, th, ox, oy = width, height, 0, 0
    for y in range(th):
        sy = y * sh // th
        for x in range(tw):
            sx = x * sw // tw
            t = ((y + oy) * width + (x + ox)) * 4
            s = (sy * sw + sx) * 4
            out[t:t + 4] = src[s:s + 4]
    return png(width, height, bytes(out))

def platinum_icon() -> bytes:
    size = 240
    data = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            dx, dy = x - 119.5, y - 119.5
            radius = (dx * dx + dy * dy) ** 0.5
            o = (y * size + x) * 4
            if radius < 107:
                edge = max(0, min(255, int((107 - radius) * 14)))
                data[o:o + 4] = bytes((90 + edge // 3, 178 + edge // 4, 230 + edge // 10, 255))
            if (abs(dx) < 20 and abs(dy) < 82) or (abs(dy) < 20 and abs(dx) < 82):
                data[o:o + 4] = bytes((244, 209, 71, 255))
    return png(size, size, bytes(data))

def trophy_xml(configuration_only: bool = False) -> bytes:
    lines = [
        f'<!--Sce-Np-Trophy-Signature: {"x" * 320}-->',
        '<trophyconf version="1.1" platform="psp2" policy="large">',
        f' <npcommid>{COMM_ID}</npcommid>',
        f' <trophyset-version>{TROPHY_SET_VERSION}</trophyset-version>',
        ' <parental-level license-area="default">0</parental-level>',
    ]
    if not configuration_only:
        lines += [
            ' <title-name>Sonic CD</title-name>',
            ' <title-detail>Sonic CD Vita trophy set</title-detail>',
        ]
    for tid, grade, parent, name, detail in TROPHIES:
        pid = "-1" if parent < 0 else f"{parent:03d}"
        attrs = f'id="{tid:03d}" hidden="no" ttype="{grade}" pid="{pid}"'
        if configuration_only:
            lines.append(f' <trophy {attrs}/>')
        else:
            lines += [f' <trophy {attrs}>',
                      f'  <name>{escape(name)}</name>',
                      f'  <detail>{escape(detail)}</detail>',
                      ' </trophy>']
    lines.append('</trophyconf>')
    return ("\n".join(lines) + "\n").encode("utf-8")

def build_trp(files: dict[str, bytes]) -> bytes:
    header_size, entry_size = 0x40, 0x40
    entries = list(files.items())
    offset = header_size + len(entries) * entry_size

    table, bodies = [], []
    for name, payload in entries:
        offset = (offset + 15) & ~15
        bodies.append((offset, payload))
        table.append(name.encode("ascii").ljust(32, b"\0")
                     + struct.pack(">QQI12x", offset, len(payload), 0))
        offset += len(payload)

    image = bytearray(offset)
    image[:header_size] = struct.pack(">IIQIII20s16x", 0xDCA24D00, 2, offset,
                                      len(entries), entry_size, 0, b"\0" * 20)
    image[header_size:header_size + len(entries) * entry_size] = b"".join(table)
    for position, payload in bodies:
        image[position:position + len(payload)] = payload

    image[0x1C:0x30] = hashlib.sha1(image).digest()
    return bytes(image)

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--livearea-icon", type=Path, required=True)
    parser.add_argument("--art-dir", type=Path, default=Path(__file__).parent,
                        help="folder with TROP000.png..TROP012.png (240x240); "
                             "missing ones fall back to a resized LiveArea icon")
    args = parser.parse_args()

    if not args.livearea_icon.is_file():
        raise FileNotFoundError(args.livearea_icon)
    args.out.parent.mkdir(parents=True, exist_ok=True)

    files = {
        "TROPCONF.SFM": trophy_xml(configuration_only=True),
        "TROP.SFM": trophy_xml(),
        "ICON0.PNG": resize_png(args.livearea_icon, 320, 176, letterbox=True),
    }
    for tid, *_ in TROPHIES:
        art = args.art_dir / f"TROP{tid:03d}.png"
        if art.is_file():
            files[f"TROP{tid:03d}.PNG"] = resize_png(art, 240, 240)
        elif tid == 0:
            files["TROP000.PNG"] = platinum_icon()
        else:
            files[f"TROP{tid:03d}.PNG"] = resize_png(args.livearea_icon, 240, 240, letterbox=True)

    args.out.write_bytes(build_trp(files))
    print(f"Wrote {args.out} ({args.out.stat().st_size} bytes, {len(TROPHIES)} trophies, {COMM_ID} v{TROPHY_SET_VERSION})")


if __name__ == "__main__":
    main()
