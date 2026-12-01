"""Voodoo Vince Remastered: "spooky" models are no longer cut off by the floor (Evil Vince lying dead).

SwampSpookyRenderer::FinishRender (0x48CA80) pastes the offscreen image of a spooky model
back with one screen-filling quad. The quad is a flat plane at a single view depth z, the
depth of the centre of the model's bounding box, and it is depth tested (LessEqual, no
writes) against the scene. Every part of the model that is nearer to the camera than its
centre is therefore hidden wherever the scene behind it is nearer than the centre too. For
an upright model that rarely shows, but when Evil Vince falls over and lies towards the
camera, the floor under the front half of his body cuts him off along a straight line.
The Xbox version does the same.

The quad's size is z * tan(fov / 2) (see spookyfov_patch.py), so it covers exactly the
screen at any depth and can be moved forward freely. This patch moves it to the front of
the bounding sphere:

    z' = max(z - R, min(z, 2 * near))

R is half the diagonal of the model's local bounding box times the largest scale of its
world matrix (rows 0..2). Both callers of FinishRender read the local box
(vtable +4, {min xyz, max xyz}) right before transforming its centre with the world matrix,
so two small hooks compute R there and leave it in a float; FinishRender's hook uses and
clears it where it stores z ([ebp-0x18], 0x48CDA6, read again for the quad's size and its
vertices). Scene geometry between the front of the model and its centre no longer hides it
(it had hidden the model's own front half before), everything nearer still does.

    0x436E89  movss xmm1,[eax] / movss xmm2,[eax+0x10]    (caller 0x436DF0, matrix [ebp+0xC])
    0x437DA3  mov ecx,[ebp+8] / movss xmm2,[eax+0xC]       (caller 0x437890, matrix [ebp+8])
    0x48CDA6  movss [ebp-0x18],xmm4                        (FinishRender, esi = camera, +0xB4 near)

The code is position independent (the game uses ASLR) and lives in the zero slack of the
.vacfix section at +0x110 (liveaspect_patch.py ends at +0x109); R is a float in the slack of
the writable .vfogd section at +0x20 (levelcamfov_patch.py uses +0x10). Both sections'
VirtualSize are raised to cover them. None of the replaced bytes carry a base relocation.

    python spookydepth_patch.py              apply
    python spookydepth_patch.py --status     show the state
    python spookydepth_patch.py --restore    undo
"""
import argparse
import os
import shutil
import struct

EXE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Vince.exe')
BACKUP = EXE + '.before-spookydepth'
IMAGE_BASE = 0x400000

SITE_A = 0x436E89
ORIG_A = bytes.fromhex('f30f1008 f30f105010'.replace(' ', ''))   # movss xmm1,[eax] / movss xmm2,[eax+0x10]
SITE_B = 0x437DA3
ORIG_B = bytes.fromhex('8b4d08 f30f10500c'.replace(' ', ''))     # mov ecx,[ebp+8] / movss xmm2,[eax+0xc]
SITE_C = 0x48CDA6
ORIG_C = bytes.fromhex('f30f1165e8')                              # movss [ebp-0x18],xmm4

CODE_SEC, CODE_OFF, CODE_VSIZE_MIN = b'.vacfix\0', 0x110, 0x71
DATA_SEC, DATA_OFF = b'.vfogd\0\0', 0x20


class PE:
    def __init__(self, data):
        self.pe = struct.unpack_from('<I', data, 0x3C)[0]
        self.n = struct.unpack_from('<H', data, self.pe + 6)[0]
        self.so = self.pe + 24 + struct.unpack_from('<H', data, self.pe + 20)[0]
        self.secs = [(data[self.so + 40 * i:self.so + 40 * i + 8],)
                     + struct.unpack_from('<IIII', data, self.so + 40 * i + 8) for i in range(self.n)]

    def off(self, va):
        rva = va - IMAGE_BASE
        for name, vs, sva, rs, ro in self.secs:
            if sva <= rva < sva + max(vs, rs):
                return ro + rva - sva
        raise ValueError(hex(va))

    def find(self, name):
        for i, s in enumerate(self.secs):
            if s[0] == name:
                return i, s
        raise SystemExit(f'no {name.rstrip(bytes(1)).decode()} section in Vince.exe; this patch expects that layout')


def relocs(data, p):
    """Set of VAs carrying a HIGHLOW base relocation."""
    out = set()
    dd = p.pe + 24 + 96 + 5 * 8
    rva, size = struct.unpack_from('<II', data, dd)
    o, end = p.off(IMAGE_BASE + rva), p.off(IMAGE_BASE + rva) + size
    while o < end:
        page, bs = struct.unpack_from('<II', data, o)
        if bs < 8:
            break
        for k in range(8, bs, 2):
            e = struct.unpack_from('<H', data, o + k)[0]
            if e >> 12 == 3:
                out.add(IMAGE_BASE + page + (e & 0xFFF))
        o += bs
    return out


def build_code(base, rvar):
    """Returns (code, entry points)."""
    c = bytearray()
    fix = []        # (pos, target label)
    labels = {}

    def b(h):
        c.extend(bytes.fromhex(h.replace(' ', '')))

    def call(label):
        b('e8'); fix.append((len(c), label)); b('00000000')

    def r_addr(name):                   # eax = runtime address of R (PIC)
        b('e8 00000000')                # call next
        labels[name] = base + len(c)
        b('58')                         # pop eax
        b('8d 80'); c.extend(struct.pack('<i', rvar - labels[name]))     # lea eax, [eax + rel]

    # R = |max - min| / 2 * max row length; eax = local box {min xyz, max xyz}, edx = world matrix
    labels['calc'] = base + len(c)
    b('d9 40 0c  d8 20     d8 c8')      # fld [eax+0xc]  / fsub [eax]   / square
    b('d9 40 10  d8 60 04  d8 c8  de c1')
    b('d9 40 14  d8 60 08  d8 c8  de c1')
    b('d9 fa')                          # fsqrt                   st0 = diagonal
    for k in (0, 0x10, 0x20):           # squared length of matrix row k/16
        b(f'd9 42 {k:02x}  d8 c8')
        b(f'd9 42 {k + 4:02x}  d8 c8  de c1')
        b(f'd9 42 {k + 8:02x}  d8 c8  de c1')
        if k:
            b('db f1')                  # fcomi st0, st1
            b('da c1')                  # fcmovb st0, st1         keep the larger
            b('dd d9')                  # fstp st1
    b('d9 fa')                          # fsqrt                   st0 = scale
    b('de c9')                          # fmulp st1               diagonal * scale
    b('68 0000003f')                    # push 0.5
    b('d8 0c 24')                       # fmul dword [esp]
    b('8d 64 24 04')                    # lea esp, [esp+4]
    b('50')                             # push eax
    r_addr('n1')
    b('d9 18')                          # fstp dword [eax]        R
    b('58')                             # pop eax
    b('c3')                             # ret

    # caller 0x436DF0 (world matrix = arg 2)
    labels['a'] = base + len(c)
    b('52  8b 55 0c')                   # push edx / mov edx, [ebp+0xc]
    call('calc')
    b('5a')                             # pop edx
    c.extend(ORIG_A)
    b('c3')

    # caller 0x437890 (world matrix = arg 1)
    labels['b'] = base + len(c)
    b('52  8b 55 08')                   # push edx / mov edx, [ebp+8]
    call('calc')
    b('5a')
    c.extend(ORIG_B)
    b('c3')

    # FinishRender: xmm4 = depth of the box centre, esi = camera
    labels['c'] = base + len(c)
    b('50')                             # push eax                (the GetFOV pointer)
    r_addr('n2')
    b('f3 0f 10 08')                    # movss xmm1, [eax]       R
    b('c7 00 00000000')                 # mov dword [eax], 0      used up
    b('f3 0f 10 86 b4000000')           # movss xmm0, [esi+0xb4]  near plane
    b('f3 0f 58 c0')                    # addss xmm0, xmm0
    b('f3 0f 5d c4')                    # minss xmm0, xmm4        lowest allowed depth
    b('f3 0f 5c e1')                    # subss xmm4, xmm1        front of the bounding sphere
    b('f3 0f 5f e0')                    # maxss xmm4, xmm0
    c.extend(ORIG_C)                    # movss [ebp-0x18], xmm4
    b('58')                             # pop eax
    b('c3')

    for pos, t in fix:
        c[pos:pos + 4] = struct.pack('<i', labels[t] - (base + pos + 4))
    return bytes(c), {k: labels[k] for k in ('a', 'b', 'c')}


def main():
    ap = argparse.ArgumentParser(description='Spooky render quads sit in front of the model, not at its centre.')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--status', action='store_true')
    g.add_argument('--restore', action='store_true')
    args = ap.parse_args()

    data = bytearray(open(EXE, 'rb').read())
    p = PE(data)
    ci, (_, cvs, csva, crs, cro) = p.find(CODE_SEC)
    di, (_, dvs, dsva, drs, dro) = p.find(DATA_SEC)
    cva, rvar = IMAGE_BASE + csva + CODE_OFF, IMAGE_BASE + dsva + DATA_OFF
    code, ent = build_code(cva, rvar)
    assert CODE_OFF + len(code) <= crs and DATA_OFF + 4 <= drs
    coff = cro + CODE_OFF
    sites = [(SITE_A, ORIG_A, ent['a']), (SITE_B, ORIG_B, ent['b']), (SITE_C, ORIG_C, ent['c'])]

    def call_to(site, target, n):
        return b'\xE8' + struct.pack('<i', target - (site + 5)) + b'\x90' * (n - 5)

    cur = [bytes(data[p.off(s):p.off(s) + len(o)]) for s, o, _ in sites]
    applied = (all(b == call_to(s, t, len(o)) for b, (s, o, t) in zip(cur, sites))
               and data[coff:coff + len(code)] == code)
    original = all(b == o for b, (s, o, t) in zip(cur, sites)) and not any(data[coff:cro + crs])
    state = 'applied' if applied else 'original' if original else 'unknown'
    print(f'{EXE}\n  spooky quad depth patch: {state}, code at {cva:#x}, R at {rvar:#x}')
    if args.status:
        return
    if state == 'unknown':
        raise SystemExit('  unexpected bytes at one of the sites or in the .vacfix slack; refusing')

    def set_vsize(i, v):
        struct.pack_into('<I', data, p.so + 40 * i + 8, v)

    if args.restore:
        if state == 'original':
            print('  nothing to restore'); return
        for (s, o, _) in sites:
            data[p.off(s):p.off(s) + len(o)] = o
        data[coff:coff + len(code)] = bytes(len(code))
        used = [j for j in range(CODE_OFF) if data[cro + j]]
        set_vsize(ci, max(CODE_VSIZE_MIN, used[-1] + 1 if used else 0))
        data[dro + DATA_OFF:dro + DATA_OFF + 4] = bytes(4)
        if dvs == DATA_OFF + 4:
            set_vsize(di, 0x11 if p.secs[p.find(b'.vlight\0')[0]][1] > 0xB7 else 0x4)   # levelcamfov flag
        open(EXE, 'wb').write(data)
        print('  restored'); return

    if state == 'applied':
        print('  already applied'); return
    if cvs > CODE_OFF or dvs > DATA_OFF:
        raise SystemExit('  .vacfix or .vfogd slack is in use; refusing')
    rel = relocs(data, p)
    for s, o, _ in sites:
        if any(s - 3 <= r < s + len(o) for r in rel):
            raise SystemExit(f'  a relocation touches {s:#x}; refusing')
    if not os.path.exists(BACKUP):
        shutil.copy2(EXE, BACKUP)
        print(f'  backup: {BACKUP}')
    data[coff:coff + len(code)] = code
    set_vsize(ci, CODE_OFF + len(code))
    set_vsize(di, DATA_OFF + 4)
    for s, o, t in sites:
        data[p.off(s):p.off(s) + len(o)] = call_to(s, t, len(o))
    open(EXE, 'wb').write(data)
    print(f'  patched: 2 bounding box hooks, FinishRender depth hook ({len(code)} bytes of code)')


if __name__ == '__main__':
    main()
