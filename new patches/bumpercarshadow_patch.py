"""Voodoo Vince Remastered: hide Vince's drop shadow while he rides a bumper car.

In bumpercarbumpoff Vince keeps his blob shadow (SwampShadow "Drop shadow for
vince", a 6-vertex BasicOneTexture quad) under the bumper car. The shadow draw
function 0x4A1820 (called from the actor render 0x437860 and from the scene
shadow list 0x4A6830) starts with
    0x4A1864  movss xmm0, [esi+0B0h]          ; shadow strength
              ucomiss xmm0, xmm1 / lahf / test ah, 44h
    0x4A1873  jnp   0x4A1DAD                  ; strength == 0: skip drawing
The patch turns those 15 bytes into `call thunk / nop10`. The thunk runs the
same compare and additionally forces the skip (PF=0) when the shadow's owner
(shadow+0A8h) is Vince ([[0xB631EC]+1Ch]) and his ride name (std::string at
Vince+0x510, the vehicle he is driving) is "bumpercar". eax is dead at that
point; nothing has to be switched back when he leaves the car.

The thunk lives in a new section .vbcar (like the other on-disk patches'
sections) and is position independent: it finds 0xB631EC relative to its own
address (call/pop), so the ASLR relocation of the exe does not matter.

usage:
    python bumpercarshadow_patch.py               apply
    python bumpercarshadow_patch.py --restore     undo (also removes .vbcar if it is the last section)
    python bumpercarshadow_patch.py --check       report state only
    python bumpercarshadow_patch.py PATH\\Vince.exe

Before the first change it saves Vince.exe.before-bumpercarshadow (never
overwrites an existing backup). Close the game before running it.
Only for the Steam build 1.14.2.0; the patch site is byte-checked first.
Earlier versions hooked the VinceEnterBumperCar/ExitBumperCar constructors
(never reached in bumpercarbumpoff) and the shadow check in 0x437860 at
0x43793D (not the path that draws Vince's shadow); both are removed if found.
"""
import argparse
import os
import shutil
import struct
import sys

BACKUP_SUFFIX = '.before-bumpercarshadow'
SITE = 0x4A1864
SITE_ORIG = bytes.fromhex('f30f1086b0000000' '0f2ec1' '9f' 'f6c444')  # movss/ucomiss/lahf/test
SITE_NEXT = bytes.fromhex('0f8b34050000')            # jnp 0x4A1DAD (left alone)
PLAYER_GLOBAL = 0xB631EC                            # [[this]+1Ch] = Vince actor
SEC_NAME = b'.vbcar\0\0'

# first version: call sites -> int3 cave thunks
OLD_SITES = ((0x576C36, 0x69E204), (0x576F16, 0x69E215))
OLD_TARGET = 0x524E00
# second version: cmp at 0x43793D -> call .vbcar
OLD2_SITE = 0x43793D
OLD2_ORIG = bytes.fromhex('83befc00000000')


def rel(src_next, dst):
    return struct.pack('<i', dst - src_next)


def thunk(va):
    """Code placed at va. Replays the original compare; PF=0 afterwards means skip the shadow."""
    c = bytearray()
    c += SITE_ORIG                                  # movss xmm0,[esi+0B0h] / ucomiss / lahf / test ah,44h
    c += b'\x7B\x00'; j_ret = len(c) - 1            # jnp ret (already skipping)
    c += b'\xE8\x00\x00\x00\x00'; here = va + len(c)  # call $+5
    c += b'\x58'                                    # pop eax  (eax = here)
    c += b'\x8B\x80' + struct.pack('<i', PLAYER_GLOBAL - here)  # mov eax, [eax+disp] = [0xB631EC]
    c += b'\x85\xC0'                                # test eax, eax
    c += b'\x74\x00'; j1 = len(c) - 1               # jz draw
    c += b'\x8B\x40\x1C'                            # mov eax, [eax+1Ch]   (Vince)
    c += b'\x3B\x86\xA8\x00\x00\x00'                # cmp eax, [esi+0A8h]  (shadow owner)
    c += b'\x75\x00'; j2 = len(c) - 1               # jne draw
    c += b'\x83\xB8\x20\x05\x00\x00\x09'            # cmp dword [eax+520h], 9   (ride name length)
    c += b'\x75\x00'; j3 = len(c) - 1
    c += b'\x83\xB8\x24\x05\x00\x00\x10'            # cmp dword [eax+524h], 16  (capacity < 16: inline buffer)
    c += b'\x73\x00'; j4 = len(c) - 1               # jae draw
    c += b'\x81\xB8\x10\x05\x00\x00' + b'bump'      # cmp dword [eax+510h], 'bump'
    c += b'\x75\x00'; j5 = len(c) - 1
    c += b'\x81\xB8\x14\x05\x00\x00' + b'erca'      # cmp dword [eax+514h], 'erca'
    c += b'\x75\x00'; j6 = len(c) - 1
    c += b'\x80\xB8\x18\x05\x00\x00' + b'r'         # cmp byte [eax+518h], 'r'
    c += b'\x75\x00'; j7 = len(c) - 1
    c += b'\xB0\x01\x84\xC0\xC3'                    # mov al,1 / test al,al (PF=0: skip) / ret
    draw = len(c)
    c += b'\x31\xC0\xC3'                            # xor eax,eax (PF=1: draw) / ret
    ret = len(c)
    c += b'\xC3'
    for j in (j1, j2, j3, j4, j5, j6, j7):
        c[j] = draw - (j + 1)
    c[j_ret] = ret - (j_ret + 1)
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


def remove_old_hook(p):
    d = p.d
    for site, cave in OLD_SITES:
        o = p.off(site)
        if d[o] == 0xE8 and struct.unpack_from('<i', d, o + 1)[0] == cave - (site + 5):
            d[o + 1:o + 5] = rel(site + 5, OLD_TARGET)
            d[p.off(cave):p.off(cave) + 17] = b'\xCC' * 17
            print(f'  removed old enter/exit hook at {site:#x}')
    o = p.off(OLD2_SITE)
    if d[o] == 0xE8 and d[o + 5:o + 7] == b'\x66\x90':
        d[o:o + 7] = OLD2_ORIG
        print(f'  removed old actor-render hook at {OLD2_SITE:#x}')


def main():
    ap = argparse.ArgumentParser(description="Hide Vince's drop shadow in bumper cars.")
    ap.add_argument('exe', nargs='?')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--restore', action='store_true')
    g.add_argument('--check', action='store_true')
    args = ap.parse_args()

    exe = args.exe or default_exe()
    data = bytearray(open(exe, 'rb').read())
    p = PE(data)
    o = p.off(SITE)
    cur = bytes(data[o:o + 15])
    sec = p.find(SEC_NAME)
    if data[o + 15:o + 21] != SITE_NEXT:
        raise SystemExit(f'unexpected bytes after {SITE:#x}; unsupported Vince.exe build')
    if cur == SITE_ORIG:
        state = 'original'
    elif cur[0] == 0xE8 and cur[5:] == b'\x90' * 10 and sec:
        tva = p.base + sec[3]
        if struct.unpack_from('<i', cur, 1)[0] != tva - (SITE + 5):
            raise SystemExit(f'{SITE:#x} calls somewhere other than .vbcar; refusing')
        state = 'patched'
    else:
        raise SystemExit(f'unexpected bytes at {SITE:#x}: {cur.hex()}; unsupported Vince.exe build')
    print(f'{exe}\n  shadow check at {SITE:#x}: {state}' + (f', .vbcar at {p.base + sec[3]:#x}' if sec else ''))
    if args.check:
        return

    if args.restore:
        if state == 'original' and not sec:
            print('  already original')
        data[o:o + 15] = SITE_ORIG
        remove_old_hook(p)
        if sec:
            i, _, vs, va, rs, ro = sec
            if i != p.nsec - 1 or ro + rs != len(data):
                raise SystemExit('  .vbcar is not the last section; restore from the backup instead')
            data[p.so + 40 * i:p.so + 40 * i + 40] = b'\0' * 40
            struct.pack_into('<H', data, p.pe + 6, p.nsec - 1)
            struct.pack_into('<I', data, p.opt + 56, va)          # SizeOfImage
            del data[ro:]
    else:
        remove_old_hook(p)
        if not sec:
            n = p.nsec
            hdr = p.so + 40 * n
            if hdr + 40 > struct.unpack_from('<I', data, p.opt + 60)[0]:
                raise SystemExit('  no room for another section header')
            last = list(p.secs())[-1]
            va = (last[3] + max(last[2], last[4]) + 0xFFF) & ~0xFFF
            ro = len(data)
            if ro % 0x200:
                raise SystemExit('  file end is not section aligned')
            code = thunk(p.base + va)
            struct.pack_into('<8sIIIIIIHHI', data, hdr, SEC_NAME, len(code), va, 0x200, ro, 0, 0, 0, 0, 0x60000020)
            struct.pack_into('<H', data, p.pe + 6, n + 1)
            struct.pack_into('<I', data, p.opt + 56, va + 0x1000)  # SizeOfImage
            data += code + b'\0' * (0x200 - len(code))
            sec = (n, SEC_NAME, len(code), va, 0x200, ro)
        else:                                       # rewrite the code of an existing .vbcar
            i, _, vs, va, rs, ro = sec
            code = thunk(p.base + va)
            data[ro:ro + rs] = code + b'\0' * (rs - len(code))
            struct.pack_into('<I', data, p.so + 40 * i + 8, len(code))  # VirtualSize
        tva = p.base + sec[3]
        data[o:o + 15] = b'\xE8' + rel(SITE + 5, tva) + b'\x90' * 10

    backup = exe + BACKUP_SUFFIX
    if not os.path.exists(backup):
        shutil.copy2(exe, backup)
        print(f'  backup saved: {backup}')
    try:
        open(exe, 'wb').write(data)
    except PermissionError:
        raise SystemExit('  cannot write Vince.exe: close the game and run again')
    print('  restored' if args.restore else f'  patched: shadow check -> thunk at {tva:#x}')


if __name__ == '__main__':
    sys.exit(main())
