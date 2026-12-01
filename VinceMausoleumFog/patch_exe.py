"""Compile shader/FogZone{VS,PS}.hlsl and patch them into Vince.exe (Steam 1.14.2.0).

The exe keeps its precompiled shaders in .rdata and finds them through two tables in .data: pixel shaders
as 16-byte {name*, blob*, size, object} entries, vertex shaders as 40-byte {name*, blob*, size, layout*,
layout count, stride, ...} entries. FogZone::Render selects them by index: vertex shader 2 (BasicNoTexture)
and pixel shader 10 (FogZone); vertex shader 16 (FogZone) is never selected by anything.

This appends a section, .vhaze, holding the two new blobs, and
  - points pixel shader 10 at the new FogZonePS;
  - points vertex shader 16 at the new FogZoneVS and gives it BasicNoTexture's input layout (description,
    count, stride), since it reads the same vertices;
  - changes FogZone::Render's main draw (mov [renderer+0x628], 2 at 0x49F498) to select vertex shader 16.
    The stencil pass (0x49FA21) and the debug-bounds path (0x49F351) keep BasicNoTexture;
  - drops the gViewMatrix = identity upload on Render's full-screen (camera inside the box) path at
    0x49F714 (jumps over it; the skipped bytes, which the loader relocates, are left as they are), so the
    haze can rebuild the view rays there;
  - lets the fog pass draw every zone instead of only the one holding the camera (0x49DB0F);
  - sends haze zones (negative Density) through Render's full-screen path with no stencil or depth passes,
    via three small detours into .vhaze (see haze_caves);
  - hides the hovering training signs while they are faded out, so they stop blocking the haze (SIGN_ALPHA).
The blob and layout pointers are already in the base-relocation table, so ASLR still fixes them up.

usage: patch_exe.py --stock <game folder> --out <dir> [--proto] [--debug | --probe]
"""
import argparse
import hashlib
import struct
import subprocess
import sys
from pathlib import Path

import pefile

EXE_SHA256 = 'f7e08e9bae9656de98b75fffc74bfc5960af8648f0a947ac65343934e5a35489'  # Steam 1.14.2.0
FXC = Path(r'C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\fxc.exe')
HERE = Path(__file__).resolve().parent
# (table entry file offset, stock blob VA, stock size, shader)
ENTRIES = [
    (0x7587D8, 0x881DF0, 49552, ('vs_4_1', 'FogZoneVS', 'FogZoneVS.hlsl')),
    (0x758438, 0x8AE7A8, 62544, ('ps_4_1', 'FogZonePS', 'FogZonePS.hlsl')),
]
SECTION = b'.vhaze\0\0'
VS_FOGZONE = 0x7587D8         # vertex-shader table entry 16, FogZone
VS_BASIC_NO_TEXTURE = 0x7585A8  # vertex-shader table entry 2, BasicNoTexture
STOCK_VS16_LAYOUT = (0xB5A210, 6, 0x38)
BASIC_LAYOUT = (0xB5A4E8, 3, 0x18)
SELECT_VS = 0x49F498          # mov dword ptr [eax + 0x628], 2  (C7 80 28 06 00 00 imm32)
# full-screen path: mov ecx,[renderer]; lea eax,[ebp-0x60]; push 4; push eax; push 0x17; push 0;
# call SetConstants -- gViewMatrix = identity. Dropped whole, so the stack stays balanced.
IDENTITY_VIEW = (0x49F714, bytes.fromhex('8b0d3855b6008d45a06a04506a176a00e8e7f9fbff'))

# The fog pass (loop at 0x49DAB5) checks the zones in list order for the camera; the first zone that holds it is
# drawn alone and the rest are skipped. With a ground haze the camera is often inside, so the door and pit fog
# vanished. NOP the jne so every zone is drawn, each still choosing its own inside/outside path from +0x490.
ZONE_LOOP_BREAK = (0x49DB0F, bytes.fromhex('0f85fc000000'))
RENDER_STENCIL = 0x49F9F0     # FogZone::RenderStencil(mode): 4 = write the box's depth, 0 = stencil-mark the box
SET_STENCIL = 0x460790        # renderer stencil mode: 1 = draw where marked, then clear; 4 = stencil off
# FogZone::Render call sites rerouted for haze zones (thickness +0x480 < 0, i.e. negative Density). The stock
# passes write the box's depth (which later zones then read as scenery) and limit the full-screen path to where
# the box faces lie in front of the scenery, which from inside a thin slab cuts the haze off at a hard line.
# Haze zones skip both and always take the full-screen path with the stencil off; the shader clips to the band.
START_STENCIL = (0x49F472, bytes.fromhex('6a048bcfe875050000'))   # push 4; mov ecx, edi; call RenderStencil
FULL_STENCIL = (0x49F753, bytes.fromhex('6a016a01e83410fcff'))    # push 1; push 1; call SetStencil
END_STENCIL = (0x49F8B6, bytes.fromhex('6a048bcfe831010000'))     # push 4; mov ecx, edi; call RenderStencil
TEST_HAZE = bytes.fromhex('f6878304000080')   # test byte ptr [edi + 0x483], 0x80  (sign of +0x480)
# TrainingSignMain's update fades the hovering sign by distance (alpha 255 -> 0 via SetAlpha) but never hides it,
# so from afar an invisible quad still writes depth and the haze stops at it: a haze-free rectangle. At the end
# of the update: also set the model's hidden flag (node +0x88 bit 2, as the script 'visible' key does) while
# alpha is 0. Hidden nodes are skipped by the scene traversal (0x4298DF); the update keeps running.
SIGN_ALPHA = (0x5D4266, bytes.fromhex('8b4b1c6a01f30f2cc2506a00e8a94ee5ff'))  # mov ecx,[ebx+0x1c]; SetAlpha(0, a, 1)
SET_ALPHA = 0x429120
SET_NODE_FLAG = 0x429030      # (mask, set, recurse)


class Code:
    """x86 assembled at a known VA; only relative branches, so nothing needs relocating."""

    def __init__(self, va):
        self.va, self.b, self.fix = va, bytearray(), []

    def raw(self, hexs):
        self.b += bytes.fromhex(hexs) if isinstance(hexs, str) else hexs

    def rel(self, op, target):  # op + rel32 to a VA or to a label name
        self.raw(op)
        self.fix.append((len(self.b), target))
        self.b += b'\0\0\0\0'

    def label(self, name):
        setattr(self, name, self.va + len(self.b))

    def done(self):
        for at, t in self.fix:
            t = getattr(self, t) if isinstance(t, str) else t
            struct.pack_into('<i', self.b, at, t - (self.va + at + 4))
        return bytes(self.b)


def haze_caves(va):
    """The three FogZone::Render detours; returns (code, {site: cave VA})."""
    c = Code(va)
    entry = {}
    # start: haze -> no stencil passes, full-screen path ([ebp+0xb] is Render's inside flag)
    entry[START_STENCIL[0]] = c.va + len(c.b)
    c.raw(TEST_HAZE); c.rel('0f85', 'a_haze')
    c.raw('6a048bcf'); c.rel('e8', RENDER_STENCIL); c.rel('e9', 0x49F47B)
    c.label('a_haze'); c.raw('c6450b01'); c.rel('e9', 0x49F491)
    # full-screen draw: haze -> stencil off instead of "where marked"
    entry[FULL_STENCIL[0]] = c.va + len(c.b)
    c.raw('6a01'); c.raw(TEST_HAZE); c.rel('0f85', 'b_haze')
    c.raw('6a01'); c.rel('e9', 'b_call')
    c.label('b_haze'); c.raw('6a04')
    c.label('b_call'); c.rel('e8', SET_STENCIL); c.rel('e9', 0x49F75C)
    # after the full-screen draw: haze -> no closing depth pass
    entry[END_STENCIL[0]] = c.va + len(c.b)
    c.raw(TEST_HAZE); c.rel('0f85', 'c_skip')
    c.raw('6a048bcf'); c.rel('e8', RENDER_STENCIL)
    c.label('c_skip'); c.rel('e9', 0x49F920)
    # training sign: SetAlpha as before, then hidden = (alpha == 0); esi is saved and about to be popped
    entry[SIGN_ALPHA[0]] = c.va + len(c.b)
    c.raw('f30f2cf2')                          # cvttss2si esi, xmm2
    c.raw('8b4b1c6a01566a00'); c.rel('e8', SET_ALPHA)
    c.raw('8b4b1c6a00')                        # mov ecx, [ebx+0x1c]; push 0 (no recursion)
    c.raw('85f60f94c00fb6c0506a02'); c.rel('e8', SET_NODE_FLAG)   # push (esi == 0); push 2
    c.rel('e9', SIGN_ALPHA[0] + len(SIGN_ALPHA[1]))
    return c.done(), entry


def compile_shader(profile, entry, source, out, defines=()):
    flags = [f'/D{d}=1' for d in defines]
    subprocess.run([str(FXC), '/nologo', '/T', profile, '/E', entry, '/Qstrip_debug', *flags, '/Fo', str(out),
                    str(HERE / 'shader' / source)], check=True, stdout=subprocess.DEVNULL)
    return out.read_bytes()


def align(n, a):
    return (n + a - 1) // a * a


def patch(stock, blobs):
    pe = pefile.PE(data=stock)
    base = pe.OPTIONAL_HEADER.ImageBase
    for (entry, va, size, _), _blob in zip(ENTRIES, blobs):
        assert struct.unpack_from('<II', stock, entry + 4) == (va, size), hex(entry)
    assert pe.OPTIONAL_HEADER.DATA_DIRECTORY[4].Size == 0, 'signed exe'
    assert all(s.Name != SECTION for s in pe.sections), 'already patched'

    last = pe.sections[-1]
    header = pe.sections[-1].get_file_offset() + 40
    assert header + 40 <= min(s.PointerToRawData for s in pe.sections), 'no room for a section header'
    rva = align(last.VirtualAddress + last.Misc_VirtualSize, pe.OPTIONAL_HEADER.SectionAlignment)
    raw = align(len(stock), pe.OPTIONAL_HEADER.FileAlignment)
    assert raw == len(stock), 'data after the last section'

    body = bytearray()
    places = []
    for blob in blobs:
        body += b'\0' * (-len(body) % 16)
        places.append(rva + len(body))
        body += blob
    body += b'\xcc' * (-len(body) % 16)
    code, caves = haze_caves(base + rva + len(body))
    body += code
    vsize = len(body)
    body += b'\0' * (-len(body) % pe.OPTIONAL_HEADER.FileAlignment)

    out = bytearray(stock) + body
    struct.pack_into('<8sIIIIIIHHI', out, header, SECTION, vsize, rva, len(body), raw, 0, 0, 0, 0,
                     0x60000060)  # code, initialized data, execute, read
    struct.pack_into('<H', out, pe.FILE_HEADER.get_file_offset() + 2, pe.FILE_HEADER.NumberOfSections + 1)
    size_of_image = pe.OPTIONAL_HEADER.get_file_offset() + 56
    struct.pack_into('<I', out, size_of_image, align(rva + vsize, pe.OPTIONAL_HEADER.SectionAlignment))
    for (entry, _, _, _), place, blob in zip(ENTRIES, places, blobs):
        struct.pack_into('<II', out, entry + 4, base + place, len(blob))

    # vertex shader 16 reads BasicNoTexture's vertices
    assert struct.unpack_from('<3I', stock, VS_FOGZONE + 12) == STOCK_VS16_LAYOUT
    assert struct.unpack_from('<3I', stock, VS_BASIC_NO_TEXTURE + 12) == BASIC_LAYOUT
    struct.pack_into('<3I', out, VS_FOGZONE + 12, *BASIC_LAYOUT)

    # the fog draw selects vertex shader 16
    select = pe.get_offset_from_rva(SELECT_VS - base)
    assert stock[select:select + 10] == bytes.fromhex('c780280600000200 0000'.replace(' ', '')), 'unexpected code'
    struct.pack_into('<I', out, select + 6, 16)

    # the full-screen path keeps the real gViewMatrix (FogZoneVS recreates the identity view for stock zones)
    va, code = IDENTITY_VIEW
    at = pe.get_offset_from_rva(va - base)
    assert stock[at:at + len(code)] == code, 'unexpected code'
    # jmp short over it, not NOPs: the mov's absolute address (0x49F716) is in the relocation table, so on any
    # non-default load address the loader rewrites those bytes and NOPs there turn into a stray memory write
    out[at:at + 2] = bytes((0xEB, len(code) - 2))

    va, code = ZONE_LOOP_BREAK
    at = pe.get_offset_from_rva(va - base)
    assert stock[at:at + len(code)] == code, 'unexpected code'
    out[at:at + len(code)] = b'\x90' * len(code)

    # each site: jmp to its cave; the rest of the replaced bytes is never reached (int3)
    relocs = {e.rva + base for d in pe.DIRECTORY_ENTRY_BASERELOC for e in d.entries}
    for va, code in (START_STENCIL, FULL_STENCIL, END_STENCIL, SIGN_ALPHA):
        at = pe.get_offset_from_rva(va - base)
        assert stock[at:at + len(code)] == code, f'unexpected code at {va:#x}'
        assert not any(va <= r + k < va + len(code) for r in relocs for k in range(4)), f'relocated bytes at {va:#x}'
        out[at:at + len(code)] = b'\xe9' + struct.pack('<i', caves[va] - (va + 5)) + b'\xcc' * (len(code) - 5)
    return bytes(out), places


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--stock', required=True, type=Path, help='game folder (read only)')
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--proto', action='store_true',
                    help='Xbox-prototype haze: even density at every height, linear build-up capped at 1')
    ap.add_argument('--debug', action='store_true', help='colour haze pixels by why they would be dropped')
    ap.add_argument('--probe', action='store_true', help='colour haze pixels by which shader inputs look right')
    args = ap.parse_args()

    stock = (args.stock / 'Vince.exe').read_bytes()
    digest = hashlib.sha256(stock).hexdigest()
    if digest != EXE_SHA256:
        sys.exit(f'Vince.exe is not the stock Steam 1.14.2.0 build ({digest})')
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'shaders').mkdir(exist_ok=True)
    defines = (['HAZE_DEBUG'] if args.debug else []) + (['HAZE_PROBE'] if args.probe else []) + \
              (['HAZE_PROTO'] if args.proto else [])
    blobs = [compile_shader(*shader, args.out / 'shaders' / f'{shader[1]}.dxbc', defines) for *_, shader in ENTRIES]
    patched, places = patch(stock, blobs)

    pe = pefile.PE(data=patched)
    base = pe.OPTIONAL_HEADER.ImageBase
    for (entry, _, _, shader), place, blob in zip(ENTRIES, places, blobs):
        ptr, size = struct.unpack_from('<II', patched, entry + 4)
        assert pe.get_data(ptr - base, size) == blob, shader[1]
        print(f'{shader[1]}: {size} bytes at {ptr:#x}')
    (args.out / 'Vince.exe').write_bytes(patched)
    print(f'stock Vince.exe sha256 {digest}')
    print(f'wrote {args.out / "Vince.exe"} (sha256 {hashlib.sha256(patched).hexdigest()})')


if __name__ == '__main__':
    main()
