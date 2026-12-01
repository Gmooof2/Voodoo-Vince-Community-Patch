"""Voodoo Vince Remastered: full-screen dims and fades cover the whole screen on ultrawide.

With the ultrawide patch the 2D layer (virtual 1920x1080) sits in a centred 16:9 area,
so solid full-screen fills left the sides uncovered. Two draw paths are patched:

1. Display::FillRect 0x4667E0(int rect[4] {x, y, w, h}*, ARGB color) - intro fade,
   fades to black. It builds two triangles from
       0x4668F2  mov ecx,[eax] / mov esi,[eax+8] / mov edx,[eax+4] / add esi,ecx
                 mov eax,[eax+0Ch] / add eax,edx          ; ecx=x0 esi=x1 edx=y0 eax=y1
   Those 15 bytes become `call fill_thunk / nop10`. The thunk computes the same four
   values and, when the rect covers the whole virtual screen (x0<=0, y0<=0, x1>=1920,
   y1>=1080), pushes every edge 8192 virtual pixels outwards.

2. The pause-screen dim 0x4D55A0: a 0xB2000000 (70% black) quad from (0,0) to the
   display's virtual size, drawn through the quad helper 0x4EC340. Its corners come from
       0x4D5667  movaps xmm0,[0xADD040]       ; {0,0,0,1}: top-left x,y,z,w
       0x4D5675  movd xmm1,[ecx+1Ch] / movd xmm2,[ecx+20h]   ; 1920 / 1080 (ints)
       0x4D56C3  mov [ebp-60h],0             ; top-right y
       0x4D56F5  mov [ebp-2Ch],0             ; bottom-left x
   The two movd (10 bytes) become `call dim_thunk / nop5`; the thunk returns
   width+8192 / height+8192 and sets xmm0.x/y to -8192.0. The two zero immediates
   become -8192.0f. So the dim spans -8192..1920+8192 x -8192..1080+8192.

3. The pause-menu dim actually on screen (found with a runtime draw trace): 0x4E6860
   draws a 0xA8000000 (66% black) quad through 0x4EC340 from
       0x4E6D57  movaps xmm0,[0xADD040] / movups [ebp-74h],xmm0   ; top-left
       0x4E6D67  mov [ebp-54h],0                                   ; top-right y
       0x4E6D6E  movd xmm0,[ebp-8Ch] / cvtdq2ps xmm0,xmm0          ; width (1920)
       0x4E6DA0  movd xmm0,[ebp-80h] / cvtdq2ps xmm0,xmm0          ; height (1080)
       0x4E6DA8  mov [ebp-20h],0                                   ; bottom-left x
   The width load (11 bytes) becomes `call menu_w / nop6`: it also writes -8192.0 to the
   top-left x,y (already stored by then) and returns width+8192. The height load (8 bytes)
   becomes `call menu_h / nop3` returning height+8192. The two zeros become -8192.0f.

The GPU clips the excess, so the fills reach the real screen edges at any aspect
ratio; smaller rects (menu boxes, debug HUD) and textured sprites are untouched.

The PE header has no room for another section header (17 sections fill the 0x400
bytes), so the thunks go into the zero slack of the ultrawide section .vwide at
+0x120 (its own code ends at +0x119), and .vwide's VirtualSize is raised to cover them.
They use no absolute addresses, so the ASLR relocation of the exe does not matter.

usage:
    python fullscreenfill_patch.py               apply
    python fullscreenfill_patch.py --restore     undo (zeroes the thunks, VirtualSize back to 0x120)
    python fullscreenfill_patch.py --check       report state only
    python fullscreenfill_patch.py PATH\\Vince.exe

Before the first change it saves Vince.exe.before-fullscreenfill (never overwrites an
existing backup). Close the game before running it.
Only for the Steam build 1.14.2.0; every patch site is byte-checked first.
"""
import argparse
import os
import shutil
import struct
import sys

BACKUP_SUFFIX = '.before-fullscreenfill'
SEC_NAME = b'.vwide\0\0'
SEC_VSIZE_OLD = 0x120                               # .vwide's own code ends at +0x119
FILL_OFF = 0x120                                    # thunk offsets inside .vwide
DIM_OFF = 0x160
MENU_W_OFF = 0x190
MENU_H_OFF = 0x1C0
OLD_VSIZES = (0x15B, 0x18D)                         # earlier versions of this patch
VIRT_W, VIRT_H = 1920, 1080
EXTEND = 8192
F_MINUS_EXTEND = struct.pack('<f', -EXTEND)         # 0xC6000000

FILL_SITE = 0x4668F2
FILL_ORIG = bytes.fromhex('8b08' '8b7008' '8b5004' '03f1' '8b400c' '03c2')
DIM_SITE = 0x4D5675
DIM_ORIG = bytes.fromhex('660f6e491c' '660f6e5120')    # movd xmm1,[ecx+1Ch] / movd xmm2,[ecx+20h]
DIM_TR_Y = 0x4D56C6                                 # imm32 of mov [ebp-60h],0
DIM_BL_X = 0x4D56F8                                 # imm32 of mov [ebp-2Ch],0
MENU_W_SITE = 0x4E6D6E
MENU_W_ORIG = bytes.fromhex('660f6e8574ffffff' '0f5bc0')     # movd xmm0,[ebp-8Ch] / cvtdq2ps
MENU_H_SITE = 0x4E6DA0
MENU_H_ORIG = bytes.fromhex('660f6e4580' '0f5bc0')           # movd xmm0,[ebp-80h] / cvtdq2ps
MENU_TR_Y = 0x4E6D6A                                # imm32 of mov [ebp-54h],0
MENU_BL_X = 0x4E6DAB                                # imm32 of mov [ebp-20h],0
CHECKS = ((0x4668F2 + 15, bytes.fromhex('660f6ed9')),          # movd xmm3, ecx
          (0x4D56C3, bytes.fromhex('c745a0')), (0x4D56F5, bytes.fromhex('c745d4')),
          (0x4D572B, bytes.fromhex('e8')),                     # call 0x4EC340
          (0x4E6D5E, bytes.fromhex('8d458c0f11458c')),         # lea eax,[ebp-74h] / movups [ebp-74h],xmm0
          (0x4E6D67, bytes.fromhex('c745ac')), (0x4E6DA8, bytes.fromhex('c745e0')),
          (0x4E6DC7, bytes.fromhex('e8')))                     # call 0x4EC340


def rel(src_next, dst):
    return struct.pack('<i', dst - src_next)


def fill_thunk():
    """In: eax = rect*. Out: ecx=x0 esi=x1 edx=y0 eax=y1, as the original."""
    c = bytearray()
    c += FILL_ORIG                                  # the replaced instructions
    c += b'\x85\xC9'                                # test ecx, ecx
    c += b'\x7F\x00'; j1 = len(c) - 1               # jg ret        (x0 > 0)
    c += b'\x85\xD2'                                # test edx, edx
    c += b'\x7F\x00'; j2 = len(c) - 1               # jg ret        (y0 > 0)
    c += b'\x81\xFE' + struct.pack('<i', VIRT_W)    # cmp esi, 1920
    c += b'\x7C\x00'; j3 = len(c) - 1               # jl ret
    c += b'\x3D' + struct.pack('<i', VIRT_H)        # cmp eax, 1080
    c += b'\x7C\x00'; j4 = len(c) - 1               # jl ret
    c += b'\xB9' + struct.pack('<i', -EXTEND)              # mov ecx, -8192
    c += b'\xBA' + struct.pack('<i', -EXTEND)              # mov edx, -8192
    c += b'\xBE' + struct.pack('<i', VIRT_W + EXTEND)      # mov esi, 1920+8192
    c += b'\xB8' + struct.pack('<i', VIRT_H + EXTEND)      # mov eax, 1080+8192
    ret = len(c)
    c += b'\xC3'
    for j in (j1, j2, j3, j4):
        c[j] = ret - (j + 1)
    return bytes(c)


def dim_thunk():
    """In: ecx = display, xmm0 = {0,0,0,1}. Out: xmm1/xmm2 = int width/height + 8192,
    xmm0 = {-8192,-8192,0,1}. Only xmm3 is clobbered (dead until the next call)."""
    c = bytearray()
    c += b'\x52'                                    # push edx
    c += b'\x8B\x51\x1C'                            # mov edx, [ecx+1Ch]
    c += b'\x81\xC2' + struct.pack('<i', EXTEND)    # add edx, 8192
    c += b'\x66\x0F\x6E\xCA'                        # movd xmm1, edx
    c += b'\x8B\x51\x20'                            # mov edx, [ecx+20h]
    c += b'\x81\xC2' + struct.pack('<i', EXTEND)    # add edx, 8192
    c += b'\x66\x0F\x6E\xD2'                        # movd xmm2, edx
    c += b'\xBA' + F_MINUS_EXTEND                   # mov edx, -8192.0f
    c += b'\x66\x0F\x6E\xDA'                        # movd xmm3, edx
    c += b'\x0F\x14\xDB'                            # unpcklps xmm3, xmm3
    c += b'\xF2\x0F\x10\xC3'                        # movsd xmm0, xmm3   (x,y = -8192)
    c += b'\x5A'                                    # pop edx
    c += b'\xC3'                                    # ret
    return bytes(c)


def menu_w_thunk():
    """Caller's ebp frame. Top-left x,y ([ebp-74h],[ebp-70h]) = -8192.0;
    out: xmm0 = float([ebp-8Ch] + 8192). Keeps eax (the vertex pointer about to be pushed)."""
    c = bytearray()
    c += b'\x52'                                    # push edx
    c += b'\xBA' + F_MINUS_EXTEND                   # mov edx, -8192.0f
    c += b'\x89\x55\x8C'                            # mov [ebp-74h], edx
    c += b'\x89\x55\x90'                            # mov [ebp-70h], edx
    c += b'\x8B\x95\x74\xFF\xFF\xFF'                # mov edx, [ebp-8Ch]
    c += b'\x81\xC2' + struct.pack('<i', EXTEND)    # add edx, 8192
    c += b'\x66\x0F\x6E\xC2'                        # movd xmm0, edx
    c += b'\x0F\x5B\xC0'                            # cvtdq2ps xmm0, xmm0
    c += b'\x5A\xC3'                                # pop edx / ret
    return bytes(c)


def menu_h_thunk():
    """Out: xmm0 = float([ebp-80h] + 8192)."""
    c = bytearray()
    c += b'\x52'                                    # push edx
    c += b'\x8B\x55\x80'                            # mov edx, [ebp-80h]
    c += b'\x81\xC2' + struct.pack('<i', EXTEND)    # add edx, 8192
    c += b'\x66\x0F\x6E\xC2'                        # movd xmm0, edx
    c += b'\x0F\x5B\xC0'                            # cvtdq2ps xmm0, xmm0
    c += b'\x5A\xC3'                                # pop edx / ret
    return bytes(c)


class PE:
    def __init__(self, data):
        if data[:2] != b'MZ':
            raise SystemExit('not an exe (no MZ header)')
        self.d = data
        self.pe = struct.unpack_from('<I', data, 0x3C)[0]
        self.opt = self.pe + 24
        self.base = struct.unpack_from('<I', data, self.opt + 28)[0]
        self.so = self.opt + struct.unpack_from('<H', data, self.pe + 20)[0]

    @property
    def nsec(self):
        return struct.unpack_from('<H', self.d, self.pe + 6)[0]

    def secs(self):
        for i in range(self.nsec):
            name, vs, va, rs, ro = struct.unpack_from('<8sIIII', self.d, self.so + 40 * i)
            yield i, name, vs, va, rs, ro

    def off(self, va):
        r = va - self.base
        for _, _, vs, sva, rs, ro in self.secs():
            if sva <= r < sva + max(vs, rs):
                return r - sva + ro
        raise SystemExit(f'VA {va:#x} not in any section')

    def find(self, name):
        for s in self.secs():
            if s[1] == name:
                return s
        return None


def default_exe():
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (os.getcwd(), here, os.path.dirname(here)):
        p = os.path.join(d, 'Vince.exe')
        if os.path.isfile(p):
            return p
    raise SystemExit('Vince.exe not found; pass its path as an argument')


def main():
    ap = argparse.ArgumentParser(description='Full-screen dims and fades cover the whole ultrawide screen.')
    ap.add_argument('exe', nargs='?')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--restore', action='store_true')
    g.add_argument('--check', action='store_true')
    args = ap.parse_args()

    exe = args.exe or default_exe()
    data = bytearray(open(exe, 'rb').read())
    p = PE(data)
    sec = p.find(SEC_NAME)
    if not sec:
        raise SystemExit('no .vwide section: apply the ultrawide patch first')
    i, _, vs, va, rs, ro = sec
    hdr_vs = p.so + 40 * i + 8
    fill_va, dim_va = p.base + va + FILL_OFF, p.base + va + DIM_OFF
    mw_va, mh_va = p.base + va + MENU_W_OFF, p.base + va + MENU_H_OFF
    fill, dim, mw, mh = fill_thunk(), dim_thunk(), menu_w_thunk(), menu_h_thunk()
    assert FILL_OFF + len(fill) <= DIM_OFF and DIM_OFF + len(dim) <= MENU_W_OFF
    assert MENU_W_OFF + len(mw) <= MENU_H_OFF
    vs_new = MENU_H_OFF + len(mh)
    if vs_new > rs or vs not in (SEC_VSIZE_OLD, vs_new) + OLD_VSIZES:
        raise SystemExit(f'.vwide layout is not the expected one (VirtualSize {vs:#x}); refusing')
    for at, want in CHECKS:
        if bytes(data[p.off(at):p.off(at) + len(want)]) != want:
            raise SystemExit(f'unexpected bytes at {at:#x}; unsupported Vince.exe build')

    # (name, file offset, original bytes, patched bytes)
    parts = [
        ('FillRect thunk', ro + FILL_OFF, bytes(len(fill)), fill),
        ('pause dim thunk', ro + DIM_OFF, bytes(len(dim)), dim),
        ('FillRect hook', p.off(FILL_SITE), FILL_ORIG, b'\xE8' + rel(FILL_SITE + 5, fill_va) + b'\x90' * 10),
        ('pause dim hook', p.off(DIM_SITE), DIM_ORIG, b'\xE8' + rel(DIM_SITE + 5, dim_va) + b'\x90' * 5),
        ('pause dim top-right y', p.off(DIM_TR_Y), bytes(4), F_MINUS_EXTEND),
        ('pause dim bottom-left x', p.off(DIM_BL_X), bytes(4), F_MINUS_EXTEND),
        ('menu dim width thunk', ro + MENU_W_OFF, bytes(len(mw)), mw),
        ('menu dim height thunk', ro + MENU_H_OFF, bytes(len(mh)), mh),
        ('menu dim width hook', p.off(MENU_W_SITE), MENU_W_ORIG, b'\xE8' + rel(MENU_W_SITE + 5, mw_va) + b'\x90' * 6),
        ('menu dim height hook', p.off(MENU_H_SITE), MENU_H_ORIG, b'\xE8' + rel(MENU_H_SITE + 5, mh_va) + b'\x90' * 3),
        ('menu dim top-right y', p.off(MENU_TR_Y), bytes(4), F_MINUS_EXTEND),
        ('menu dim bottom-left x', p.off(MENU_BL_X), bytes(4), F_MINUS_EXTEND),
    ]
    states = []
    for name, o, orig, new in parts:
        cur = bytes(data[o:o + len(orig)])
        s = 'patched' if cur == new else 'original' if cur == orig else None
        if s is None:
            raise SystemExit(f'unexpected bytes for {name} (file {o:#x}: {cur.hex()}); refusing')
        states.append(s)
    print(exe)
    for (name, *_), s in zip(parts, states):
        print(f'  {name:26s} {s}')
    if args.check:
        return

    if args.restore:
        if all(s == 'original' for s in states) and vs == SEC_VSIZE_OLD:
            print('  already original')
            return
        for name, o, orig, new in parts:
            data[o:o + len(orig)] = orig
        struct.pack_into('<I', data, hdr_vs, SEC_VSIZE_OLD)
    else:
        if all(s == 'patched' for s in states) and vs == vs_new:
            print('  already patched')
            return
        for name, o, orig, new in parts:
            data[o:o + len(new)] = new
        struct.pack_into('<I', data, hdr_vs, vs_new)

    backup = exe + BACKUP_SUFFIX
    if not os.path.exists(backup):
        shutil.copy2(exe, backup)
        print(f'  backup saved: {backup}')
    try:
        open(exe, 'wb').write(data)
    except PermissionError:
        raise SystemExit('  cannot write Vince.exe: close the game and run again')
    print('  restored' if args.restore else f'  patched: thunks at {fill_va:#x} / {dim_va:#x}')


if __name__ == '__main__':
    sys.exit(main())
