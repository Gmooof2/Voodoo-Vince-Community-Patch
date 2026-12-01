"""Voodoo Vince Remastered: higher camera near plane only during cutscenes (no pupil z-fighting).

The camera's near plane is 0.01 against a 24-bit depth buffer, so far-away cutscene cameras
make Vince's pupil (separate geometry just above the eyeball) z-fight, e.g. the rat race
prelude. Raising the near plane globally (nearplane_patch.py) fixes that, but in gameplay the
camera then clips through walls. This patch keeps 0.01 for gameplay and uses a higher value
while a cutscene is running.

"Cutscene running" is the letterbox flag byte of levelcamfov_patch.py (.vfogd+0x10): set by
the BeginLetterbox redirects, cleared by EndLetterbox and the direct HUD letterbox-off writes.

Camera::GetProjection (0x44B900) already calls the liveaspect thunk at 0x44B909 every time it
is asked for the projection. That call is pointed at a new thunk which, for a camera whose near
plane (+0xB4) is the default 0.01 or the cutscene value, writes the wanted value and clears the
cached-projection flag (+0xF8) when it changes, then tail-jumps to the liveaspect thunk (which
ends with the original `cmp byte [edi+0xF8], 0`). Cameras with any other near plane are left
alone. Fog and the spooky renderer read +0xB4 too, so they stay consistent with the projection.

The camera constructor's near plane (0x44B3A0, changed by nearplane_patch.py) is put back to 0.01.
The code is position independent and lives in the zero slack of .vbcar at +0x80
(bumpercarshadow_patch.py ends at +0x68); .vbcar's VirtualSize is raised to cover it.

    python cutscenenear_patch.py                 apply (cutscene near 0.05)
    python cutscenenear_patch.py --near 0.08     apply / change the cutscene near plane
    python cutscenenear_patch.py --status        show the state
    python cutscenenear_patch.py --restore       undo (constructor stays at 0.01)
"""
import argparse
import os
import shutil
import struct

EXE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Vince.exe')
BACKUP = EXE + '.before-cutscenenear'
IMAGE_BASE = 0x400000

GAME_NEAR = 0.01
DEFAULT_CUT_NEAR = 0.05

CTOR_NEAR = 0x44B3A0                    # mov dword [esi+0xB4], imm32 ; mov dword [esi+0xB8], 1000.0
CTOR_PREFIX = bytes.fromhex('c786b4000000')
CTOR_NEXT = bytes.fromhex('c786b8000000' '00007a44')
SITE = 0x44B909                         # call <liveaspect thunk>
CODE_SEC, CODE_OFF, CODE_VSIZE_MIN = b'.vbcar\0\0', 0x80, 0x68
FLAG_SEC, FLAG_OFF = b'.vfogd\0\0', 0x10
ASPECT_SEC, ASPECT_OFF = b'.vacfix\0', 0x80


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


def f32(v):
    return struct.pack('<f', v)


def build_code(base, flag, aspect, cut_near):
    c = bytearray()

    def b(h):
        c.extend(bytes.fromhex(h.replace(' ', '')))

    game, cut = f32(GAME_NEAR), f32(cut_near)
    b('50 51')                              # push eax / push ecx
    b('e8 00000000')                        # call next
    here = base + len(c)
    b('58')                                 # pop eax
    b('8d 80'); c.extend(struct.pack('<i', flag - here))     # lea eax, [eax + rel]   letterbox flag
    b('b9'); c.extend(game)                 # mov ecx, GAME_NEAR
    b('80 38 00')                           # cmp byte [eax], 0
    b('74 05')                              # je  +5
    b('b9'); c.extend(cut)                  # mov ecx, cut_near
    b('8b 87 b4000000')                     # mov eax, [edi+0xB4]
    b('39 c8')                              # cmp eax, ecx
    b('74 1b')                              # je  done
    b('3d'); c.extend(game)                 # cmp eax, GAME_NEAR
    b('74 07')                              # je  set
    b('3d'); c.extend(cut)                  # cmp eax, cut_near
    b('75 0d')                              # jne done
    b('89 8f b4000000')                     # set: mov [edi+0xB4], ecx
    b('c6 87 f8000000 00')                  # mov byte [edi+0xF8], 0     rebuild the projection
    b('59 58')                              # done: pop ecx / pop eax
    b('e9'); c.extend(struct.pack('<i', aspect - (base + len(c) + 4)))   # jmp liveaspect thunk
    return bytes(c)


def main():
    ap = argparse.ArgumentParser(description='Higher camera near plane during cutscenes only.')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--status', action='store_true')
    g.add_argument('--restore', action='store_true')
    ap.add_argument('--near', type=float, default=DEFAULT_CUT_NEAR, help=f'cutscene near plane (default {DEFAULT_CUT_NEAR})')
    args = ap.parse_args()
    if not GAME_NEAR < args.near < 10.0:
        raise SystemExit(f'refusing cutscene near plane {args.near:g}')

    data = bytearray(open(EXE, 'rb').read())
    p = PE(data)
    ci, (_, cvs, csva, crs, cro) = p.find(CODE_SEC)
    _, (_, _, fsva, frs, _) = p.find(FLAG_SEC)
    _, (_, _, asva, _, _) = p.find(ASPECT_SEC)
    cva, flag, aspect = IMAGE_BASE + csva + CODE_OFF, IMAGE_BASE + fsva + FLAG_OFF, IMAGE_BASE + asva + ASPECT_OFF
    coff = cro + CODE_OFF
    so, co = p.off(SITE), p.off(CTOR_NEAR)
    if data[co:co + 6] != CTOR_PREFIX or data[co + 10:co + 20] != CTOR_NEXT:
        raise SystemExit('  camera constructor bytes not recognised; refusing')
    if data[so] != 0xE8:
        raise SystemExit(f'  no call at {SITE:#x}; refusing')
    target = SITE + 5 + struct.unpack_from('<i', data, so + 1)[0]
    ctor_near = struct.unpack_from('<f', data, co + 6)[0]

    def call_to(t):
        return b'\xE8' + struct.pack('<i', t - (SITE + 5))

    # the cutscene near plane is the immediate of the second `mov ecx, imm32`
    tmpl = build_code(cva, flag, aspect, args.near)
    cut_pos = tmpl.index(b'\xb9', tmpl.index(b'\xb9') + 5) + 1
    cur_cut = struct.unpack_from('<f', data, coff + cut_pos)[0]
    if target == aspect:
        state, cur_cut = 'original', None
    elif (target == cva and GAME_NEAR < cur_cut < 10.0
          and data[coff:coff + len(tmpl)] == build_code(cva, flag, aspect, cur_cut)):
        state = 'applied'
    else:
        state, cur_cut = 'unknown', None
    print(f'{EXE}\n  cutscene near-plane patch: {state}'
          + (f', cutscene near {cur_cut:g}' if cur_cut is not None else '')
          + f'; constructor near {ctor_near:g}; code at {cva:#x}, flag at {flag:#x}')
    if args.status:
        return
    if state == 'unknown':
        raise SystemExit(f'  {SITE:#x} calls {target:#x}, expected the liveaspect thunk {aspect:#x}; refusing')

    def set_vsize(i, v):
        struct.pack_into('<I', data, p.so + 40 * i + 8, v)

    if args.restore:
        if state == 'original':
            print('  nothing to restore'); return
        data[so:so + 5] = call_to(aspect)
        data[coff:coff + 0x60] = bytes(0x60)
        set_vsize(ci, CODE_VSIZE_MIN)
        open(EXE, 'wb').write(data)
        print('  restored (constructor near plane left at its current value)'); return

    if state == 'original' and (cvs > CODE_OFF or any(data[coff:cro + crs])):
        raise SystemExit('  .vbcar slack is in use; refusing')
    code = build_code(cva, flag, aspect, args.near)
    assert CODE_OFF + len(code) <= min(crs, 0xE0) and FLAG_OFF < frs
    if not os.path.exists(BACKUP):
        shutil.copy2(EXE, BACKUP)
        print(f'  backup: {BACKUP}')
    data[coff:coff + 0x60] = code + bytes(0x60 - len(code))
    set_vsize(ci, CODE_OFF + len(code))
    data[so:so + 5] = call_to(cva)
    data[co + 6:co + 10] = f32(GAME_NEAR)
    try:
        open(EXE, 'wb').write(data)
    except PermissionError:
        raise SystemExit('  cannot write Vince.exe: close the game and run again')
    print(f'  patched: gameplay near {GAME_NEAR:g}, cutscene near {args.near:g} ({len(code)} bytes of code)')


if __name__ == '__main__':
    main()
