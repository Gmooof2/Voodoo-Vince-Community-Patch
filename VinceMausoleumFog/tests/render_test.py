"""Offline checks of the patched FogZone shaders on the WARP software renderer.

1. Stock zones are unchanged: a stock fog box drawn with the stock shaders and with the new ones gives the
   same pixels. Both pairs are linked by register, as the game links the stock pair.
2. Ground haze over a ground plane with a far wall: from outside the box (the box is drawn), from inside it
   (Render's full-screen quad), and just above and below the box top, which must look the same. Writes PNGs to .run/render/ for a look.

usage: render_test.py --stock <game folder>   (needs .run/harness.exe, built from tests/harness.c)
"""
import argparse
import math
import struct
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import patch_exe  # noqa: E402

RUN = HERE / '.run' / 'render'
HARNESS = HERE / '.run' / 'harness.exe'
W, H = 320, 180
NEAR, FAR = 0.01, 1000.0  # the stock game's near plane


# ---- DXBC reflection: constant-buffer variable offsets --------------------------------------------------
def chunks(blob):
    n = struct.unpack_from('<I', blob, 28)[0]
    out = {}
    for o in struct.unpack_from(f'<{n}I', blob, 32):
        out[blob[o:o + 4].decode()] = blob[o + 8:o + 8 + struct.unpack_from('<I', blob, o + 4)[0]]
    return out


def cbuffer_layout(blob, name):
    rdef = chunks(blob)['RDEF']
    count, offset = struct.unpack_from('<II', rdef, 0)
    cstr = lambda o: rdef[o:rdef.index(b'\0', o)].decode()
    for i in range(count):
        nm, nvars, voff, size = struct.unpack_from('<IIII', rdef, offset + i * 24)
        if cstr(nm) != name:
            continue
        layout = {}
        for v in range(nvars):
            vn, start, vsize = struct.unpack_from('<III', rdef, voff + v * 24)
            layout[cstr(vn)] = (start, vsize)
        return layout, size
    raise KeyError(name)


def pack(layout, size, values):
    buf = bytearray(size)
    for name, (sub, floats) in values.items():
        start, vsize = layout[name]
        data = struct.pack(f'<{len(floats)}f', *floats)
        assert sub + len(data) <= vsize, name
        buf[start + sub:start + sub + len(data)] = data
    return bytes(buf)


# ---- camera and scene ------------------------------------------------------------------------------------
def sub(a, b): return [x - y for x, y in zip(a, b)]
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
def norm(a): l = math.sqrt(dot(a, a)); return [x / l for x in a]


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


class Camera:
    def __init__(self, eye, target, fov=1.0):
        self.eye = eye
        self.f = norm(sub(target, eye))
        self.r = norm(cross([0, 1, 0], self.f))
        self.u = cross(self.f, self.r)
        self.view = [[self.r[0], self.u[0], self.f[0], 0], [self.r[1], self.u[1], self.f[1], 0],
                     [self.r[2], self.u[2], self.f[2], 0],
                     [-dot(self.r, eye), -dot(self.u, eye), -dot(self.f, eye), 1]]
        self.ys = 1 / math.tan(fov / 2)
        self.xs = self.ys * H / W
        q = FAR / (FAR - NEAR)
        self.proj = [[self.xs, 0, 0, 0], [0, self.ys, 0, 0], [0, 0, q, 1], [0, 0, -NEAR * q, 0]]

    def ray(self, px, py):
        x = ((px + 0.5) / W * 2 - 1) / self.xs
        y = (1 - (py + 0.5) / H * 2) / self.ys
        return [self.f[i] + x * self.r[i] + y * self.u[i] for i in range(3)]  # view z of this vector is 1

    def depth_buffer(self, ground_y=0.0, wall_z=60.0):
        """Ground plane at y = ground_y and a wall at z = wall_z; stored as D3D depth values."""
        out = []
        for py in range(H):
            for px in range(W):
                d = self.ray(px, py)
                ts = []
                if d[1] < -1e-6:
                    ts.append((ground_y - self.eye[1]) / d[1])
                if d[2] > 1e-6:
                    ts.append((wall_z - self.eye[2]) / d[2])
                ez = min([t for t in ts if t > 0] or [FAR])  # t is the view z, since view z of d is 1
                ez = min(ez, FAR)
                out.append((FAR - NEAR * FAR / ez) / (FAR - NEAR))
        return struct.pack(f'<{len(out)}f', *out)


def cube(center, scale):
    """Triangle list of a box with corners at center +/- scale/2, local positions, 9 floats a vertex."""
    h = [s / 2 for s in scale]
    c = [[sx * h[0], sy * h[1], sz * h[2]] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    verts = []
    for a, b, cc, d in quads:
        for tri in ((a, b, cc), (a, cc, d)):
            p0, p1, p2 = (c[i] for i in tri)
            n = cross(sub(p1, p0), sub(p2, p0))
            if dot(n, [x + y + z for x, y, z in zip(p0, p1, p2)]) < 0:  # wind clockwise seen from outside
                p1, p2 = p2, p1
            for v in (p0, p1, p2):
                verts += v + [1, 1, 1, 1, 0, 0]
    world = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [center[0], center[1], center[2], 1]]
    return struct.pack(f'<{len(verts)}f', *verts), world


# ---- one draw ---------------------------------------------------------------------------------------------
def quad(z):
    """Render's full-screen quad (camera inside the box): clip-space corners, drawn with identity matrices."""
    c = [[-1, 1], [1, 1], [1, -1], [-1, -1]]
    verts = []
    for i in (0, 1, 2, 0, 2, 3):
        verts += c[i] + [z, 1, 1, 1, 1, 0, 0]
    return struct.pack(f'<{len(verts)}f', *verts)


IDENTITY = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


def draw(name, vs, ps, cam, center, scale, thickness, ground_y=0.0, zone_color=(0.243137, 0.745098, 0.643137),
         full_screen=False, stock_view=False):
    """One fog-zone draw. full_screen: Render's camera-inside path. stock_view: that path as stock Render
    left it, with gViewMatrix = identity (the patched exe keeps the real view there)."""
    if full_screen:
        verts, world, viewproj = quad(NEAR), IDENTITY, IDENTITY
    else:
        verts, world = cube(center, scale)
        viewproj = matmul(cam.view, cam.proj)
    view = IDENTITY if stock_view else cam.view
    vlayout, vsize = cbuffer_layout(vs, 'VS_CONSTANT_BUFFER')
    vcb = pack(vlayout, vsize, {
        'gMatViewProj': (0, sum(viewproj, [])),
        'gMatProj': (0, sum(cam.proj, [])),
        'gWorldMatrix': (0, sum(world, [])),
        'gViewMatrix': (0, sum(view, [])),
    })
    playout, psize = cbuffer_layout(ps, 'PS_CONSTANT_BUFFER')
    pcb = pack(playout, psize, {
        'gEyePosPS': (0, cam.eye + [1]),
        'gFogColor': (0, [3 / 255, 50 / 255, 50 / 255, 1]),
        'gFogParams': (0, [1, 0, 50, 300]),
        'gFogZoneColor': (0, list(zone_color) + [1]),
        'gFogZoneParams': (0, [W, H, NEAR, FAR, 0.5, thickness, 0, 0]),
    })
    RUN.mkdir(parents=True, exist_ok=True)
    files = {}
    for key, data in (('vs', vs), ('ps', ps), ('vcb', vcb), ('pcb', pcb),
                      ('depth', cam.depth_buffer(ground_y)), ('verts', verts)):
        files[key] = RUN / f'{name}.{key}'
        files[key].write_bytes(data)
    out = RUN / f'{name}.rgba'
    subprocess.run([str(HARNESS), *(str(files[k]) for k in
                    ('vs', 'ps', 'vcb', 'pcb', 'depth', 'verts')), str(W), str(H), str(out)], check=True)
    pixels = out.read_bytes()
    write_png(RUN / f'{name}.png', pixels)
    return pixels


def write_png(path, rgba):
    rgba = bytearray(rgba)
    rgba[3::4] = b'\xff' * (len(rgba) // 4)  # show colour only; alpha is the blended destination alpha
    rows =b''.join(b'\0' + rgba[y * W * 4:(y + 1) * W * 4] for y in range(H))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 6, 0, 0, 0)) +
                     chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def stats(pixels, rows):
    """Mean green-minus-grey per band of rows: how much haze shows."""
    out = []
    for a, b in rows:
        vals = [pixels[(y * W + x) * 4 + 1] - 64 for y in range(a, b) for x in range(W)]
        out.append(round(sum(vals) / len(vals), 1))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--stock', required=True, type=Path)
    ap.add_argument('--proto', action='store_true', help="test the Xbox-prototype haze (patch_exe.py --proto)")
    ap.add_argument('--exe', type=Path, help="test the blobs a patched exe's VS16/PS10 entries point at (no compile)")
    ap.add_argument('--harness', type=Path, help="harness.exe (default .run/harness.exe)")
    ap.add_argument('--work', type=Path, help="scratch for inputs, outputs and PNGs (default .run/render)")
    args = ap.parse_args()
    global RUN, HARNESS
    RUN = args.work or RUN
    HARNESS = args.harness or HARNESS
    exe = (args.stock / 'Vince.exe').read_bytes()
    stock_vs = exe[0x6A3C30:0x6A3C30 + 49524]  # BasicNoTextureVS, which the game draws fog zones with
    stock_ps = exe[0x4AD7A8:0x4AD7A8 + 62544]
    build = RUN
    build.mkdir(parents=True, exist_ok=True)
    if args.exe:
        data = args.exe.read_bytes()
        pe = patch_exe.pefile.PE(data=data, fast_load=True)
        base = pe.OPTIONAL_HEADER.ImageBase
        new_vs, new_ps = (data[pe.get_offset_from_rva(va - base):pe.get_offset_from_rva(va - base) + size]
                          for va, size in (struct.unpack_from('<II', data, e[0] + 4) for e in patch_exe.ENTRIES))
    else:
        new_vs = patch_exe.compile_shader('vs_4_1', 'FogZoneVS', 'FogZoneVS.hlsl', build / 'FogZoneVS.dxbc')
        new_ps = patch_exe.compile_shader('ps_4_1', 'FogZonePS', 'FogZonePS.hlsl', build / 'FogZonePS.dxbc',
                                          ['HAZE_PROTO'] if args.proto else [])

    ok = True
    outside = Camera([0, 2.0, 0], [0, 1.2, 20])
    inside_cam = Camera([0, 3.0, 22], [0, 1.0, 40])
    # 1. stock zones: from outside (the box) and from inside (the full-screen quad, which stock Render drew
    #    with an identity gViewMatrix and the patched exe draws with the real one)
    for i, (center, scale, cam, full) in enumerate((([0, 1, 20], [10, 12, 8], outside, False),
                                                   ([3, 0.5, 30], [40, 3, 40], outside, False),
                                                   ([0, 1, 20], [10, 12, 8], inside_cam, True))):
        a = draw(f'stock{i}_old', stock_vs, stock_ps, cam, center, scale, 0.2, full_screen=full, stock_view=full)
        b = draw(f'stock{i}_new', new_vs, new_ps, cam, center, scale, 0.2, full_screen=full)
        worst = max(abs(x - y) for x, y in zip(a, b))
        print(f'stock zone {i}{" (camera inside)" if full else ""}: largest pixel difference stock vs new = {worst}')
        ok &= worst <= 1

    # 2. ground haze: band y -0.5 to 1.0 (the box), Color = (bottom, top, 0)
    haze = ([0, 0.25, 30], [60, 1.5, 60])
    band = (-0.5, 1.0, 0.0)
    bands = [(0, 60), (60, 90), (90, 120), (120, 180)]
    results = {}
    for name, cam, full in (('haze_outside', outside, False),
                            ('haze_inside', Camera([0, 0.6, 10], [0, 0.3, 30]), True),
                            ('haze_just_above', Camera([0, 1.02, 10], [0, 0.6, 30]), False),
                            ('haze_just_below', Camera([0, 0.98, 10], [0, 0.6, 30]), True)):
        px = draw(name, new_vs, new_ps, cam, haze[0], haze[1], -0.6 / 1.5, zone_color=band, full_screen=full)
        s = stats(px, bands)
        results[name] = s
        print(f'{name}: haze by screen band (top to bottom) {s}')
        ok &= all(v >= 0 for v in s) and max(s) > 2
    step = max(abs(a - b) for a, b in zip(results['haze_just_above'], results['haze_just_below']))
    print(f'crossing the box top changes the haze by at most {step} per band')
    ok &= step <= 3
    print('PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
