"""Voodoo Vince Remastered: cameras follow window aspect changes immediately (ultrawide add-on).

The ultrawide patch takes the camera aspect from the real viewport, but only in the camera
constructor (0x44B370), so after resizing the window or changing the resolution the 3D view
stays squeezed or stretched until the next area load creates new cameras.

This hooks the projection cache check in Camera::GetProjection (0x44B900,
"cmp byte [edi+0xF8], 0" at 0x44B909): before the check, a thunk compares the camera aspect
(+0xB0) with the display's current viewport (+0x44 / +0x48). When they differ it stores the new
aspect, refreshes the camera's pixel rect (0x44B840 with zero size = from the display, as all
game callers do) and clears the cached flag so the projection is rebuilt. The culling frustum
(0x44B9E0) reads +0xB0 on every call, so it follows too.

The thunk is position independent (the game uses ASLR) and lives in the zero slack of the
.vacfix section at +0x80; .vacfix's VirtualSize is raised to cover it. Needs the ultrawide
patch (it reads the same viewport fields), but does not depend on its code.

    python liveaspect_patch.py              apply
    python liveaspect_patch.py --status     show the state
    python liveaspect_patch.py --restore    undo (zeroes the thunk, VirtualSize back)
"""
import argparse
import os
import shutil
import struct

EXE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Vince.exe')
BACKUP = EXE + '.before-liveaspect'
IMAGE_BASE = 0x400000

SITE = 0x44B909
SITE_ORIG = bytes.fromhex('80bff800000000')         # cmp byte ptr [edi+0xf8], 0
G_GAME = 0xB653F4                                   # [[G_GAME]+0xC] = display
FN_CAM_RECT = 0x44B840                              # camera pixel rect (xmm1/xmm2 = size, 0 = display)

SEC_NAME = b'.vacfix\0'
SEC_VSIZE_OLD = 0x71
THUNK_OFF = 0x80
F_ONE = 0x3F800000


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
        return None, None


def build_thunk(base):
    c = bytearray()
    fix = []        # (pos, kind, target)

    def b(h):
        c.extend(bytes.fromhex(h.replace(' ', '')))

    def short(op, label):
        c.extend([op, 0]); fix.append((len(c) - 1, 'short', label))

    labels = {}
    b('50 51 52')                       # push eax / ecx / edx
    b('83 ec 30')                       # sub esp, 0x30
    b('0f 11 04 24')                    # movups [esp], xmm0
    b('0f 11 4c 24 10')                 # movups [esp+0x10], xmm1
    b('0f 11 54 24 20')                 # movups [esp+0x20], xmm2
    b('e8 00 00 00 00')                 # call next
    labels['next'] = base + len(c)
    b('58')                             # pop eax                 eax = runtime address of next
    b('8b 80'); c.extend(struct.pack('<i', G_GAME - labels['next']))   # mov eax, [eax + rel] (PIC)
    b('85 c0'); short(0x74, 'done')     # test eax, eax / jz done
    b('8b 40 0c')                       # mov eax, [eax+0xc]     display
    b('85 c0'); short(0x74, 'done')
    b('f3 0f 10 40 48')                 # movss xmm0, [eax+0x48] viewport height
    b('68'); c.extend(struct.pack('<I', F_ONE))   # push 1.0
    b('0f 2f 04 24')                    # comiss xmm0, [esp]
    b('8d 64 24 04')                    # lea esp, [esp+4]
    short(0x72, 'done')                 # jb done                (not set up yet / NaN)
    b('f3 0f 10 48 44')                 # movss xmm1, [eax+0x44] viewport width
    b('f3 0f 5e c8')                    # divss xmm1, xmm0       display aspect (same formula as the ctor)
    b('0f 2e 8f b0 00 00 00')           # ucomiss xmm1, [edi+0xb0]
    short(0x74, 'done')                 # je done                unchanged
    b('f3 0f 11 8f b0 00 00 00')        # movss [edi+0xb0], xmm1
    b('c6 87 f8 00 00 00 00')           # mov byte [edi+0xf8], 0 projection dirty
    b('8b cf')                          # mov ecx, edi
    b('0f 57 c9 0f 57 d2')              # xorps xmm1, xmm1 / xorps xmm2, xmm2
    b('e8'); fix.append((len(c), 'rel32', FN_CAM_RECT)); b('00000000')
    labels['done'] = base + len(c)
    b('0f 10 04 24')                    # movups xmm0, [esp]
    b('0f 10 4c 24 10')                 # movups xmm1, [esp+0x10]
    b('0f 10 54 24 20')                 # movups xmm2, [esp+0x20]
    b('83 c4 30')                       # add esp, 0x30
    b('5a 59 58')                       # pop edx / ecx / eax
    b('80 bf f8 00 00 00 00')           # cmp byte ptr [edi+0xf8], 0   (the replaced instruction)
    b('c3')                             # ret (flags kept for the je that follows)
    for pos, kind, t in fix:
        if kind == 'short':
            d = labels[t] - (base + pos + 1)
            assert -128 <= d < 128
            c[pos] = d & 0xFF
        else:
            c[pos:pos + 4] = struct.pack('<i', t - (base + pos + 4))
    return bytes(c)


def main():
    ap = argparse.ArgumentParser(description='Cameras follow window aspect changes immediately.')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--status', action='store_true')
    g.add_argument('--restore', action='store_true')
    args = ap.parse_args()

    data = bytearray(open(EXE, 'rb').read())
    p = PE(data)
    i, s = p.find(SEC_NAME)
    if s is None:
        raise SystemExit('no .vacfix section in Vince.exe; this patch expects that layout')
    _, vs, sva, rs, ro = s
    tva = IMAGE_BASE + sva + THUNK_OFF
    thunk = build_thunk(tva)
    assert THUNK_OFF + len(thunk) <= rs
    toff = ro + THUNK_OFF
    soff = p.off(SITE)
    call = b'\xE8' + struct.pack('<i', tva - (SITE + 5)) + b'\x66\x90'
    site_now = bytes(data[soff:soff + 7])
    applied = site_now == call and data[toff:toff + len(thunk)] == thunk
    original = site_now == SITE_ORIG and not any(data[toff:toff + len(thunk)])
    state = 'applied' if applied else 'original' if original else 'unknown'
    print(f'{EXE}\n  projection cache check at {SITE:#x}: {state}, thunk at {tva:#x}')
    if args.status:
        return
    if state == 'unknown':
        raise SystemExit('  unexpected bytes at the site or in the .vacfix slack; refusing')

    if args.restore:
        if state == 'original':
            print('  nothing to restore'); return
        data[soff:soff + 7] = SITE_ORIG
        data[toff:toff + len(thunk)] = bytes(len(thunk))
        if vs == THUNK_OFF + len(thunk):
            struct.pack_into('<I', data, p.so + 40 * i + 8, SEC_VSIZE_OLD)
        open(EXE, 'wb').write(data)
        print('  restored'); return

    if state == 'applied':
        print('  already applied'); return
    if vs > THUNK_OFF:
        raise SystemExit(f'  .vacfix VirtualSize is {vs:#x}, its slack is in use; refusing')
    if not os.path.exists(BACKUP):
        shutil.copy2(EXE, BACKUP)
        print(f'  backup: {BACKUP}')
    data[toff:toff + len(thunk)] = thunk
    struct.pack_into('<I', data, p.so + 40 * i + 8, THUNK_OFF + len(thunk))
    data[soff:soff + 7] = call
    open(EXE, 'wb').write(data)
    print(f'  patched: cache check -> thunk ({len(thunk)} bytes)')


if __name__ == '__main__':
    main()
