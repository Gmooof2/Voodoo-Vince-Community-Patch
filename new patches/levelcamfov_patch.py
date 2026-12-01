"""Voodoo Vince Remastered: level-placed cameras keep the Xbox's vertical framing (ultrawide add-on),
except while the Xbox would have shown letterbox bars (cutscenes, the level fly-through).

Cameras placed in a level's [Cameras] block (index.tdf, e.g. camera_harpPuzzle in Gatekeeper Jam)
carry a horizontal FOV authored for the Xbox's 4:3 screen. The game (and the ultrawide patch's
Hor+ helper at .vwide 0xC7F000) treats every camera FOV as horizontal at 16:9, so these fixed
cameras lose a quarter of their vertical view (Vert-) compared with the Xbox.

Letterboxed shots are the exception: the Xbox covered about as much of the picture with black bars
as the remaster crops, so their 16:9 framing is already right.

Letterbox state (names from the Xbox beta's default.pdb): AnimCam::SwitchTo (0x4C31E0) and the
cutscene code call HUDUI::BeginLetterbox(fade, pct, exPct); the remaster replaced that with a
shared empty stub (0x4125B0, "ret 0xC", also used by ~1800 vtable slots), so the five letterbox
calls to it are redirected to a thunk that sets a flag byte. HUDUI::EndLetterbox(fade) (0x4E3820)
still exists; its entry is hooked to clear the flag. Some scripts drop the bars instantly by writing
the HUD's "letterbox on" byte (+0xEC) to 0 (e.g. the harp puzzle after switching to its camera);
those three writes also clear the flag. HUD +0xEC itself stays untouched (the remaster always
leaves it 0 and ~17 places read it).

Level cameras have their own class (vtable 0x6D73DC, built by 0x4C2CA0 from the level loader
only). Its FOV getter slot (+0x38 = 0x44B310, used by the projection 0x44B900 and the culling
frustum) is pointed at a thunk that calls the original getter and, unless the letterbox flag is
set, converts the result:

    fov16x9 = 2 * atan(tan(fov4x3 / 2) * 4/3)

The code is position independent (the game uses ASLR) and lives in the zero slack of the .vlight
section at +0xC0; the flag is a byte in the slack of the writable .vfogd section at +0x10. Both
sections' VirtualSize are raised to cover them. The vtable slot holds an absolute address that
already has a base relocation, so the loader relocates the new target too.
Older versions of this patch (loader conversion at 0x4FB32C, clock-flag getter) are replaced.

    python levelcamfov_patch.py              apply
    python levelcamfov_patch.py --status     show the state
    python levelcamfov_patch.py --restore    undo
"""
import argparse
import os
import shutil
import struct

EXE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Vince.exe')
BACKUP = EXE + '.before-levelcamfov'
IMAGE_BASE = 0x400000

VT_SLOT = 0x6D7414                                  # level camera vtable 0x6D73DC + 0x38
FN_GET_FOV = 0x44B310                               # Camera::GetFOV (fov * zoom), returns st0
FN_STUB = 0x4125B0                                  # shared empty stub, was HUDUI::BeginLetterbox
BEGIN_CALLS = [0x4C3296, 0x4D1730, 0x509E84, 0x5DC378, 0x679BDC]
FN_END = 0x4E3820                                   # HUDUI::EndLetterbox(float)
END_ORIG = bytes.fromhex('558bec f30f104d08'.replace(' ', ''))     # push ebp; mov ebp,esp; movss xmm1,[ebp+8]
# scripts that cut the bars instantly write HUD +0xEC ("letterbox on", beta +0xE4) directly,
# e.g. the Gatekeeper Jam harp puzzle right after switching to camera_harpPuzzle
OFF_SITES = [0x5D0A4E, 0x5DAE52, 0x5DC0F0]
OFF_ORIG = bytes.fromhex('c680ec00000000')         # mov byte ptr [eax+0xEC], 0

OLD_SITE = 0x4FB32C                                 # version 1: loader FOV store
OLD_SITE_ORIG = bytes.fromhex('d99d70ffffff')      # fstp dword ptr [ebp-0x90]

CODE_SEC, CODE_VSIZE_OLD, CODE_OFF = b'.vlight\0', 0xB7, 0xC0
FLAG_SEC, FLAG_VSIZE_OLD, FLAG_OFF = b'.vfogd\0\0', 0x4, 0x10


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


def build_code(base, flag):
    """Returns (code, entry points)."""
    c = bytearray()
    fix = []        # (pos, kind, target)
    labels = {}

    def b(h):
        c.extend(bytes.fromhex(h.replace(' ', '')))

    def short(op, label):
        c.extend([op, 0]); fix.append((len(c) - 1, 'short', label))

    def rel32(op, target):
        b(op); fix.append((len(c), 'rel32', target)); b('00000000')

    def flag_addr(name):                # eax = runtime address of the flag (PIC)
        b('e8 00000000')                # call next
        labels[name] = base + len(c)
        b('58')                         # pop eax
        b('8d 80'); c.extend(struct.pack('<i', flag - labels[name]))     # lea eax, [eax + rel]

    # Level camera GetFOV (thiscall, ecx = camera, result in st0)
    labels['getfov'] = base + len(c)
    rel32('e8', FN_GET_FOV)             # call GetFOV             st0 = fov
    b('50')                             # push eax
    flag_addr('n1')
    b('80 38 00')                       # cmp byte [eax], 0
    short(0x75, 'done')                 # jne done                letterboxed: keep the 16:9 framing
    b('68 0000003f')                    # push 0.5
    b('d8 0c 24')                       # fmul dword [esp]        fov/2
    b('d9 f2')                          # fptan
    b('dd d8')                          # fstp st(0)              pop the 1.0
    b('c7 04 24 abaaaa3f')              # mov dword [esp], 4/3
    b('d8 0c 24')                       # fmul dword [esp]        tan * 4/3
    b('d9 e8')                          # fld1
    b('d9 f3')                          # fpatan                  atan(tan * 4/3)
    b('d8 c0')                          # fadd st(0), st(0)       * 2
    b('8d 64 24 04')                    # lea esp, [esp+4]
    labels['done'] = base + len(c)
    b('58')                             # pop eax
    b('c3')                             # ret

    # BeginLetterbox(fade, pct, exPct) replacement: set the flag
    labels['begin'] = base + len(c)
    b('50')                             # push eax
    flag_addr('n2')
    b('c6 00 01')                       # mov byte [eax], 1
    b('58')                             # pop eax
    b('c2 0c 00')                       # ret 0xC

    # EndLetterbox(fade) entry: clear the flag, run the replaced prologue, continue
    labels['end'] = base + len(c)
    b('50')                             # push eax
    flag_addr('n3')
    b('c6 00 00')                       # mov byte [eax], 0
    b('58')                             # pop eax
    c.extend(END_ORIG)                  # push ebp; mov ebp, esp; movss xmm1, [ebp+8]
    rel32('e9', FN_END + len(END_ORIG))  # jmp back

    # Direct "HUD letterbox off" write: do it, clear the flag (flags register untouched)
    labels['off'] = base + len(c)
    c.extend(OFF_ORIG)                  # mov byte [eax+0xEC], 0
    b('50')                             # push eax
    flag_addr('n4')
    b('c6 00 00')                       # mov byte [eax], 0
    b('58')                             # pop eax
    b('c3')                             # ret

    for pos, kind, t in fix:
        if kind == 'short':
            d = labels[t] - (base + pos + 1)
            assert -128 <= d < 128
            c[pos] = d & 0xFF
        else:
            c[pos:pos + 4] = struct.pack('<i', t - (base + pos + 4))
    return bytes(c), {k: labels[k] for k in ('getfov', 'begin', 'end', 'off')}


def main():
    ap = argparse.ArgumentParser(description='Level cameras keep the Xbox vertical FOV outside letterboxed shots.')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--status', action='store_true')
    g.add_argument('--restore', action='store_true')
    args = ap.parse_args()

    data = bytearray(open(EXE, 'rb').read())
    p = PE(data)
    ci, (_, cvs, csva, crs, cro) = p.find(CODE_SEC)
    fi, (_, fvs, fsva, frs, fro) = p.find(FLAG_SEC)
    cva, flag = IMAGE_BASE + csva + CODE_OFF, IMAGE_BASE + fsva + FLAG_OFF
    code, ent = build_code(cva, flag)
    assert CODE_OFF + len(code) <= crs and FLAG_OFF < frs
    coff, foff = cro + CODE_OFF, fro + FLAG_OFF
    voff, ooff, eoff = p.off(VT_SLOT), p.off(OLD_SITE), p.off(FN_END)

    def call_to(site, target, op=b'\xE8'):
        return op + struct.pack('<i', target - (site + 5))

    def target_of(site):
        o = p.off(site)
        return site + 5 + struct.unpack_from('<i', data, o + 1)[0] if data[o] in (0xE8, 0xE9) else None

    in_code = lambda t: t is not None and cva <= t < IMAGE_BASE + csva + crs
    slot = struct.unpack_from('<I', data, voff)[0]
    calls = [target_of(s) for s in BEGIN_CALLS]
    offs = [bytes(data[p.off(s):p.off(s) + 7]) for s in OFF_SITES]
    applied = (slot == ent['getfov'] and data[coff:coff + len(code)] == code
               and all(t == ent['begin'] for t in calls)
               and data[eoff:eoff + 8] == call_to(FN_END, ent['end'], b'\xE9') + b'\x90\x90\x90'
               and all(b == call_to(s, ent['off']) + b'\x90\x90' for s, b in zip(OFF_SITES, offs))
               and data[ooff:ooff + 6] == OLD_SITE_ORIG)
    original = (slot == FN_GET_FOV and all(t == FN_STUB for t in calls) and data[eoff:eoff + 8] == END_ORIG
                and all(b == OFF_ORIG for b in offs)
                and data[ooff:ooff + 6] == OLD_SITE_ORIG and not any(data[coff:cro + crs]) and not data[foff])
    known = ((slot in (FN_GET_FOV,) or in_code(slot)) and all(t == FN_STUB or in_code(t) for t in calls)
             and (data[eoff:eoff + 8] == END_ORIG or in_code(target_of(FN_END)))
             and all(b == OFF_ORIG or in_code(target_of(s)) for s, b in zip(OFF_SITES, offs))
             and (data[ooff:ooff + 6] == OLD_SITE_ORIG or in_code(target_of(OLD_SITE))))
    state = 'applied' if applied else 'original' if original else 'older version' if known else 'unknown'
    print(f'{EXE}\n  level camera FOV / letterbox patch: {state}, code at {cva:#x}, flag at {flag:#x}')
    if args.status:
        return
    if state == 'unknown':
        raise SystemExit('  unexpected bytes at one of the sites; refusing')
    rel = relocs(data, p)
    if VT_SLOT not in rel:
        raise SystemExit('  the vtable slot has no base relocation; refusing')
    for lo, n in [(s, 5) for s in BEGIN_CALLS] + [(s, 7) for s in OFF_SITES] + [(FN_END, 8)]:
        if any(lo - 3 <= r < lo + n for r in rel):
            raise SystemExit(f'  a relocation touches {lo:#x}; refusing')

    def clear():
        data[ooff:ooff + 6] = OLD_SITE_ORIG
        struct.pack_into('<I', data, voff, FN_GET_FOV)
        for s in BEGIN_CALLS:
            o = p.off(s); data[o:o + 5] = call_to(s, FN_STUB)
        data[eoff:eoff + 8] = END_ORIG
        for s in OFF_SITES:
            o = p.off(s); data[o:o + 7] = OFF_ORIG
        data[coff:cro + crs] = bytes(cro + crs - coff)
        data[foff] = 0
        struct.pack_into('<I', data, p.so + 40 * ci + 8, CODE_VSIZE_OLD)
        struct.pack_into('<I', data, p.so + 40 * fi + 8, FLAG_VSIZE_OLD)

    if args.restore:
        if state == 'original':
            print('  nothing to restore'); return
        clear()
        open(EXE, 'wb').write(data)
        print('  restored'); return

    if state == 'applied':
        print('  already applied'); return
    if state == 'original' and (cvs > CODE_OFF or fvs > FLAG_OFF):
        raise SystemExit('  .vlight or .vfogd slack is in use; refusing')
    if not os.path.exists(BACKUP):
        shutil.copy2(EXE, BACKUP)
        print(f'  backup: {BACKUP}')
    if state != 'original':
        clear()
        print('  removed the older version')
    data[coff:coff + len(code)] = code
    struct.pack_into('<I', data, p.so + 40 * ci + 8, CODE_OFF + len(code))
    struct.pack_into('<I', data, p.so + 40 * fi + 8, FLAG_OFF + 1)
    struct.pack_into('<I', data, voff, ent['getfov'])
    for s in BEGIN_CALLS:
        o = p.off(s); data[o:o + 5] = call_to(s, ent['begin'])
    data[eoff:eoff + 8] = call_to(FN_END, ent['end'], b'\xE9') + b'\x90\x90\x90'
    for s in OFF_SITES:
        o = p.off(s); data[o:o + 7] = call_to(s, ent['off']) + b'\x90\x90'
    open(EXE, 'wb').write(data)
    print(f'  patched: FOV getter, {len(BEGIN_CALLS)} BeginLetterbox calls, EndLetterbox entry, '
          f'{len(OFF_SITES)} letterbox-off writes ({len(code)} bytes of code)')


if __name__ == '__main__':
    main()
