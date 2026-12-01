"""Add a green ground-haze box over the whole of Gwistlethorpe Mausoleum, like the demo videos.

The box is drawn by the patched FogZonePS (patch_exe.py) in its ground-haze mode, which a negative
Density selects: the view ray is clipped to the box and the scenery, and the haze is thickest at the box's
bottom, fades to nothing at its top and is broken up by 3D noise. A box spans Location +/- Scale/2.

The five stock pit boxes and the two black door boxes stay as they are. One new box, groundhaze, is added
to the level's [Fog] section:
  - x/z: the level's object extent (x 32.4..76.7, z -123.2..-85.5) plus --margin;
  - y: --bottom (just under the walkable floor, -5.6; the grave locators sit at -4.4..-4.9 and the start
    point at -5.3) to --top;
  - Density = -(--strength): the haze's optical depth across one box height at full thickness;
  - Color = (bottom, top, 0): the haze mode reads its height band from Color; the haze colour itself is a
    constant in FogZonePS (the demo videos' green).

index.tdf (inside world.hot -> data.hot) is rewritten with the box added, both archives are rebuilt with
the stock layout (a no-change rebuild of data.hot is byte-identical), and verts.hot is copied unchanged.

settings.tdf gets a wider fade for the hovering training signs (--sign-near / --sign-far; stock 1 / 2, which
makes them pop in and out).

usage: build_fog.py --stock <game folder> --out <dir> [--bottom -5.6] [--top -3.0] [--strength 0.8] [--margin 4] [--first]
                    [--sign-near 1.5] [--sign-far 4.5]
"""
import argparse
import hashlib
import re
import struct
import zlib
from pathlib import Path

WORLD = Path('vincedata/levels/cryptcity/area_gwistlethorpemausoleum/world.hot')
SETTINGS = Path('vincedata/settings.tdf')
EXTENT_X = (32.44, 76.69)   # cc_amb01 / cc_amb01, the outermost objects
EXTENT_Z = (-123.16, -85.47)  # cc_amb03 / cc_amb03


def read_hot(data):
    """Return [(name, usize, csize, offset, blob)] for a flat HOT archive."""
    assert data[:4] == b'HOT ', 'not a HOT archive'
    names, count = struct.unpack_from('<II', data, 0x14)
    entries = []
    for i in range(count):
        e = struct.unpack_from('<8I', data, 0x1C + i * 0x20)
        noff, usize, csize, off = e[0], e[4], e[5], e[6]
        name = data[names + noff:data.index(b'\0', names + noff)]
        raw = data[off:off + (csize or usize)]
        blob = zlib.decompress(raw) if csize else raw
        assert len(blob) == usize, name
        entries.append((name, usize, csize, off, blob))
    return entries


def write_hot(stock, blobs):
    """Rebuild stock's archive with new decompressed blobs, same names, order and header layout.
    An entry whose blob equals stock's keeps stock's stored bytes verbatim; only changed packed entries are recompressed."""
    out = bytearray(stock[:struct.unpack_from('<I', stock, 0x08)[0]])  # header + name table
    for i, blob in enumerate(blobs):
        e = list(struct.unpack_from('<8I', stock, 0x1C + i * 0x20))
        stored = stock[e[6]:e[6] + (e[5] or e[4])]
        if e[5] and (zlib.decompress(stored) != blob):
            packed = zlib.compress(blob, 9)
        else:
            packed = stored if e[5] else blob
        e[4], e[5], e[6] = len(blob), len(packed) if e[5] else 0, len(out)
        struct.pack_into('<8I', out, 0x1C + i * 0x20, *e)
        out += packed
        out += b'\0' * (4 - len(out) % 4)  # stock: a zero byte after every entry, then 4-byte alignment
    struct.pack_into('<I', out, 0x10, len(out))
    return bytes(out)


def haze_box(args):
    x0, x1 = EXTENT_X[0] - args.margin, EXTENT_X[1] + args.margin
    z0, z1 = EXTENT_Z[0] - args.margin, EXTENT_Z[1] + args.margin
    height = args.top - args.bottom
    assert 0 < height <= min(x1 - x0, z1 - z0), 'the height must be the smallest dimension'
    assert args.strength > 0
    lines = [
        '\t[groundhaze]', '\t{',
        '\t\tZone = 4;',
        '\t\tType = 0;',
        f'\t\tLocation = {(x0 + x1) / 2:f} {(args.bottom + args.top) / 2:f} {(z0 + z1) / 2:f};',
        '\t\tRotation = 0.000000 0.000000 0.000000 1.000000;',
        f'\t\tScale = {x1 - x0:f} {height:f} {z1 - z0:f};',
        f'\t\tColor = {args.bottom:f} {args.top:f} 0.000000;',
        f'\t\tDensity = {-args.strength:f};',
        '\t\tinstancename = groundhaze;',
        '\t}',
    ]
    return ''.join(line + '\r\n' for line in lines).encode()


def add_haze(text, box, last=False):
    fog = re.search(rb'\r\n\[Fog\]\r\n\{\r\n().*?\r\n(\})\r\n', text, re.S)
    assert fog, 'no [Fog] section'
    assert b'groundhaze' not in fog.group(0)
    at = fog.start(2) if last else fog.start(1)
    return text[:at] + box + text[at:]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--stock', required=True, type=Path, help='game folder (read only)')
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--bottom', type=float, default=-5.6, help='box bottom, where the haze is thickest')
    ap.add_argument('--top', type=float, default=-3.0, help='box top, where the haze has faded out')
    ap.add_argument('--strength', type=float, default=0.8, help='optical depth of one box height at full haze')
    ap.add_argument('--margin', type=float, default=4.0, help='box size beyond the level objects')
    ap.add_argument('--first', action='store_true',
                    help='put the haze before the stock fog zones (default last: the haze takes Render\'s '
                         'full-screen path, which leaves state the zones drawn after it do not survive)')
    ap.add_argument('--sign-near', type=float, default=1.5,
                    help='training signs fully visible within this distance (stock 1.0)')
    ap.add_argument('--sign-far', type=float, default=4.5,
                    help='training signs faded out from this distance (stock 2.0)')
    args = ap.parse_args()
    assert 0 < args.sign_near < args.sign_far

    world = (args.stock / WORLD).read_bytes()
    outer = read_hot(world)
    assert [e[0] for e in outer] == [b'data.hot', b'verts.hot'], [e[0] for e in outer]
    data = outer[0][4]
    inner = read_hot(data)
    assert [e[0] for e in inner] == [b'collision.bsp', b'index.tdf', b'zone0004.fld'], [e[0] for e in inner]
    assert write_hot(data, [e[4] for e in inner]) == data, 'data.hot layout not understood'
    assert write_hot(world, [e[4] for e in outer]) == world, 'world.hot layout not understood'
    verts = outer[1][4]
    if verts[:4] == b'HOT ':
        assert write_hot(verts, [e[4] for e in read_hot(verts)]) == verts, 'verts.hot layout not understood'

    box = haze_box(args)
    text = add_haze(inner[1][4], box, last=not args.first)
    new_data = write_hot(data, [inner[0][4], text, inner[2][4]])
    built = write_hot(world, [new_data, outer[1][4]])

    check = read_hot(built)
    assert check[1][4] == outer[1][4] and check[0][4] == new_data
    assert [e[4] for e in read_hot(new_data)] == [inner[0][4], text, inner[2][4]]

    print(f'stock world.hot sha256 {hashlib.sha256(world).hexdigest()}')
    print(box.decode().replace('\r', ''), end='')
    target = args.out / WORLD
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(built)
    print(f'wrote {target} ({len(built)} bytes, sha256 {hashlib.sha256(built).hexdigest()})')

    # the training signs fade over MIN..MAX distance; stock 1..2 makes them pop in and out
    settings = (args.stock / SETTINGS).read_bytes()
    for key, value in ((b'TRAININGSIGN_MIN_VISIBLE_DIST', args.sign_near),
                       (b'TRAININGSIGN_MAX_VISIBLE_DIST', args.sign_far)):
        settings, n = re.subn(rb'(?m)^(' + key + rb' = )[-0-9.]+;$', rb'\g<1>%f;' % value, settings)
        assert n == 1, key
    target = args.out / SETTINGS
    target.write_bytes(settings)
    print(f'wrote {target} (training signs fade {args.sign_near:g} -> {args.sign_far:g})')


if __name__ == '__main__':
    main()
