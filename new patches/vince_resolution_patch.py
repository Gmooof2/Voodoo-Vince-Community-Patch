"""
Restores the resolution option (and the 3 display modes) of Voodoo Vince
Remastered 1.11.10 in the 1.14.2 executable.

Usage:  python vince_resolution_patch.py "path\\to\\Vince.exe" [output.exe]
Default output: Vince_respatch.exe next to the input. The input is never modified.

Requires: pip install pefile keystone-engine

What it changes (1.14.2, SHA-256 F7E08E9B...5489):
  * Display setter 0x462a80: drop the override that turned "Fullscreen" into
    borderless at the largest mode, so exclusive fullscreen uses the chosen size.
  * Video menu: mode cycles Windowed / Fullscreen / Fullscreen Windowed again.
  * Video menu: new "Resolution  < W x H >" row between Quality and FOV
    (rows: mode, quality, resolution, fov, apply).
  * Settings load: width/height are only rounded up to a multiple of 16 in
    windowed mode (otherwise 1920x1080 would be reloaded as 1920x1088).
  * The added code section gets base-relocation entries, so it works when
    Windows loads the game at a random address (ASLR).
"""
import hashlib
import os
import re
import struct
import sys

import pefile
from keystone import Ks, KS_ARCH_X86, KS_MODE_32

EXPECTED_SHA256 = 'F7E08E9BAE9656DE98B75FFFC74BFC5960AF8648F0A947AC65343934E5A35489'

EXIT = 0x4efcc9          # common "done handling input" label in the menu input handler
SPACING = 0x6dd388       # float: vertical spacing between menu rows

CAVE_SRC = r'''
; ---- render: draw the Resolution row before the FOV row (ebx = menu) ----
render_res:
    movss xmm0, dword ptr [ebp-0x8c]
    addss xmm0, dword ptr [{SPACING}]
    movss dword ptr [ebp-0x8c], xmm0
    push {STR_RES}
    lea ecx, [ebp-0x28]
    call 0x407e70                      ; std::string(const char*)
    mov byte ptr [ebp-4], 0x11
    lea eax, [ebp-0x28]
    push 0
    push eax
    call 0x4c1b90                      ; string table
    mov ecx, eax
    call 0x507530                      ; localized text
    mov esi, eax
    mov byte ptr [ebp-4], 0xd
    lea ecx, [ebp-0x28]
    call 0x407f20                      ; ~std::string
    movss xmm0, dword ptr [ebp-0x8c]
    subss xmm0, dword ptr [0xadcf04]
    push ecx
    mov ecx, dword ptr [ebx+0xa8]
    mov dword ptr [esp], 0
    push 1
    addss xmm0, dword ptr [0xadcf00]
    push esi
    push -1
    sub esp, 8
    movss dword ptr [ebp-0xa0], xmm0
    movss dword ptr [esp+4], xmm0
    movss xmm0, dword ptr [ebp-0x94]
    movss dword ptr [esp], xmm0
    call 0x478180                      ; draw label
    push dword ptr [ebx+0x5f0]
    lea eax, [ebp-0xb8]
    push dword ptr [ebx+0x5ec]
    push {STR_FMT}
    push eax
    call 0x40b900                      ; format "< %d x %d >"
    add esp, 0x10
    mov byte ptr [ebp-4], 0x13
    lea ecx, [ebp-0x88]
    cmp ecx, eax
    je render_res_assigned
    push -1
    push 0
    push eax
    call 0x40e610                      ; assign
render_res_assigned:
    mov byte ptr [ebp-4], 0xd
    lea ecx, [ebp-0xb8]
    call 0x40fae0                      ; ~temp
    cmp dword ptr [ebp-0x74], 8
    lea eax, [ebp-0x88]
    movss xmm0, dword ptr [ebp-0xa0]
    cmovae eax, dword ptr [ebp-0x88]
    push ecx
    mov ecx, dword ptr [ebx+0xa8]
    mov dword ptr [esp], 0
    push 0
    push eax
    push -1
    sub esp, 8
    movss dword ptr [esp+4], xmm0
    movss xmm0, dword ptr [ebp-0x98]
    movss dword ptr [esp], xmm0
    call 0x478180                      ; draw value
    ; move the FOV slider bar / line down one row with its label
    movss xmm0, dword ptr [ebx+0x4f8]
    addss xmm0, dword ptr [{SPACING}]
    movss dword ptr [ebx+0x4f8], xmm0
    movss xmm0, dword ptr [ebx+0x590]
    addss xmm0, dword ptr [{SPACING}]
    movss dword ptr [ebx+0x590], xmm0
    movss xmm0, dword ptr [ebp-0x8c]   ; replaced instruction
    jmp 0x4e9477

; ---- input: left on video page, eax = row - 1 (edi = menu) ----
left_dispatch:
    sub eax, 1
    je res_left
    sub eax, 1
    je 0x4ef217                        ; FOV left
    jmp {EXIT}
res_left:
    mov eax, dword ptr [edi+0x604]
    sub eax, dword ptr [edi+0x600]
    sar eax, 2
    test eax, eax
    je {EXIT}
    mov ecx, dword ptr [edi+0x60c]
    test ecx, ecx
    jle res_left_wrap
    cmp ecx, eax
    jg res_left_wrap
    lea eax, [ecx-1]
    jmp res_left_store
res_left_wrap:
    dec eax
res_left_store:
    mov dword ptr [edi+0x60c], eax
    mov ecx, dword ptr [edi+0x600]
    movzx edx, word ptr [ecx+eax*4+2]
    mov dword ptr [edi+0x5ec], edx     ; width
    movzx edx, word ptr [ecx+eax*4]
    mov dword ptr [edi+0x5f0], edx     ; height
    jmp {EXIT}

; ---- input: right on video page, eax = row - 1 ----
right_dispatch:
    sub eax, 1
    je res_right
    sub eax, 1
    je 0x4ef654                        ; FOV right
    jmp {EXIT}
res_right:
    mov eax, dword ptr [edi+0x604]
    sub eax, dword ptr [edi+0x600]
    sar eax, 2
    test eax, eax
    je {EXIT}
    mov ecx, dword ptr [edi+0x60c]
    inc ecx
    cmp ecx, eax
    jb res_right_ok
    xor ecx, ecx
res_right_ok:
    mov eax, ecx
res_store:
    mov dword ptr [edi+0x60c], eax
    mov ecx, dword ptr [edi+0x600]
    movzx edx, word ptr [ecx+eax*4+2]
    mov dword ptr [edi+0x5ec], edx     ; width
    movzx edx, word ptr [ecx+eax*4]
    mov dword ptr [edi+0x5f0], edx     ; height
    jmp {EXIT}

; ---- input: confirm on video page, Apply moved from row 3 to row 4 ----
apply_check:
    cmp dword ptr [edi+0xb0], 4
    jne {EXIT}
    jmp 0x4efa55

; ---- settings load: align(value, 16) only when windowed (ebx = settings) ----
align_if_windowed:
    cmp dword ptr [ebx+0x68], 0
    je 0x40cb90
    mov eax, dword ptr [esp+4]
    ret
'''

# (va, original bytes, description)  -- patch bytes are filled in below
SITES = {
    'setter':      (0x462a8c, bytes.fromhex('7539')),
    'mode_left':   (0x4ef2d8, bytes.fromhex('0f85eb090000')),
    'mode_right':  (0x4ef70c, bytes.fromhex('0f85b7050000')),
    'fsw_label':   (0x4e9246, struct.pack('<I', 0x6dcfa0)),
    'rows':        (0xb573e8, struct.pack('<I', 4)),
    'render':      (0x4e946f, bytes.fromhex('f30f108574ffffff')),
    'left':        (0x4ef20e, bytes.fromhex('83e8010f85b20a0000')),
    'right':       (0x4ef64b, bytes.fromhex('83e8010f8575060000')),
    'apply':       (0x4efa49, bytes.fromhex('3987b00000000f8574020000')),
    'align1':      (0x53342e, bytes.fromhex('e85d97edff')),
    'align2':      (0x53343b, bytes.fromhex('e85097edff')),
}


def main():
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(src), 'Vince_respatch.exe')
    data = bytearray(open(src, 'rb').read())
    digest = hashlib.sha256(data).hexdigest().upper()
    if digest != EXPECTED_SHA256:
        sys.exit(f'Unexpected Vince.exe (sha256 {digest}); this patch is for 1.14.2 only.')

    pe = pefile.PE(data=bytes(data), fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    salign = pe.OPTIONAL_HEADER.SectionAlignment
    falign = pe.OPTIONAL_HEADER.FileAlignment
    last = pe.sections[-1]
    sec_rva = pe.OPTIONAL_HEADER.SizeOfImage
    sec_raw = last.PointerToRawData + last.SizeOfRawData
    assert sec_raw == len(data), 'unexpected overlay data'
    sec_va = base + sec_rva

    def off(va):
        return pe.get_offset_from_rva(va - base)

    for name, (va, orig) in SITES.items():
        cur = bytes(data[off(va):off(va) + len(orig)])
        if cur != orig:
            sys.exit(f'{name}: bytes at {va:#x} are {cur.hex()}, expected {orig.hex()}')

    # Strings live at the start of the new section, code after them.
    strings = [b'video_resolution\0', b'< %d x %d >\0', b'video_fullscreen_windowed\0']
    blob = bytearray()
    addr = {}
    for s in strings:
        addr[s] = sec_va + len(blob)
        blob += s
    blob += b'\0' * (-len(blob) % 16)
    code_va = sec_va + len(blob)

    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    asm = CAVE_SRC.format(SPACING=hex(SPACING), EXIT=hex(EXIT),
                          STR_RES=hex(addr[strings[0]]), STR_FMT=hex(addr[strings[1]]))
    # Entry label address = size of everything assembled before it (blocks only
    # reference labels inside themselves or earlier blocks, so prefixes assemble).
    labels = {}
    # Keystone treats ';' as a statement separator, so strip comments first.
    lines = [l.split(';')[0].rstrip() for l in asm.splitlines()]
    lines = [l for l in lines if l.strip()]
    asm = '\n'.join(lines)
    for lbl in ('render_res', 'left_dispatch', 'right_dispatch', 'apply_check', 'align_if_windowed'):
        idx = next(i for i, l in enumerate(lines) if l.strip() == lbl + ':')
        enc, _ = ks.asm('\n'.join(lines[:idx]) + '\nnop', code_va) if idx else ([0x90], 0)
        labels[lbl] = code_va + len(enc) - 1
    code, _ = ks.asm(asm, code_va)

    # Find the absolute addresses in the cave so they can get relocation entries
    # (the game is loaded at a random base). Assemble again with every image
    # address and the cave itself moved by DELTA: rel32 jumps/calls come out
    # identical, absolute operands differ by exactly DELTA.
    DELTA = 0x01010101
    lo, hi = base, base + sec_rva + salign

    def shift(m):
        v = int(m.group(0), 16)
        return hex(v + DELTA) if lo <= v < hi else m.group(0)

    moved, _ = ks.asm(re.sub(r'0x[0-9a-fA-F]+', shift, asm), code_va + DELTA)
    assert len(moved) == len(code)
    code_rva = code_va - base
    abs_rvas = []
    i = 0
    while i < len(code):
        if code[i] != moved[i]:
            a, b = struct.unpack_from('<I', bytes(code), i)[0], struct.unpack_from('<I', bytes(moved), i)[0]
            assert (b - a) & 0xffffffff == DELTA, f'odd difference at cave+{i:#x}'
            abs_rvas.append(code_rva + i)
            i += 4
        else:
            i += 1
    blob += bytes(code)

    def jmp(frm, to, total):
        b = b'\xe9' + struct.pack('<i', to - (frm + 5))
        return b + b'\x90' * (total - len(b))

    def call(frm, to):
        return b'\xe8' + struct.pack('<i', to - (frm + 5))

    patches = {
        'setter':     b'\xeb\x39',
        'mode_left':  jmp(0x4ef2d8, EXIT, 6),
        'mode_right': jmp(0x4ef70c, EXIT, 6),
        'fsw_label':  struct.pack('<I', addr[strings[2]]),
        'rows':       struct.pack('<I', 5),
        'render':     jmp(0x4e946f, labels['render_res'], 8),
        'left':       jmp(0x4ef20e, labels['left_dispatch'], 9),
        'right':      jmp(0x4ef64b, labels['right_dispatch'], 9),
        'apply':      jmp(0x4efa49, labels['apply_check'], 12),
        'align1':     call(0x53342e, labels['align_if_windowed']),
        'align2':     call(0x53343b, labels['align_if_windowed']),
    }
    for name, new in patches.items():
        va, orig = SITES[name]
        assert len(new) == len(orig), name
        data[off(va):off(va) + len(new)] = new

    # Relocations: copy the existing table into the new section and append
    # blocks for the cave's absolute addresses (.reloc has no spare room).
    oh = pe.OPTIONAL_HEADER.get_file_offset()
    rdir = oh + 96 + 5 * 8                      # IMAGE_DIRECTORY_ENTRY_BASERELOC
    rel_rva, rel_size = struct.unpack_from('<II', data, rdir)
    old_rel = bytes(data[off(base + rel_rva):off(base + rel_rva) + rel_size])
    existing = set()
    p = 0
    while p < len(old_rel):
        page, size = struct.unpack_from('<II', old_rel, p)
        for (e,) in struct.iter_unpack('<H', old_rel[p + 8:p + size]):
            if e >> 12 == 3:
                existing.add(page + (e & 0xfff))
        p += size
    # The patched label pointer reuses an existing relocated operand.
    assert 0x4e9246 - base in existing, 'fsw_label site has no relocation'
    new_rel = bytearray()
    for page in sorted({r & ~0xfff for r in abs_rvas}):
        ents = [0x3000 | (r & 0xfff) for r in abs_rvas if r & ~0xfff == page]
        if len(ents) % 2:
            ents.append(0)
        new_rel += struct.pack('<II', page, 8 + 2 * len(ents)) + struct.pack(f'<{len(ents)}H', *ents)
    blob += b'\0' * (-len(blob) % 4)
    reloc_rva = sec_rva + len(blob)
    blob += old_rel + new_rel
    struct.pack_into('<II', data, rdir, reloc_rva, len(old_rel) + len(new_rel))

    # Append the new section.
    vsize = len(blob)
    rsize = (vsize + falign - 1) // falign * falign
    blob += b'\0' * (rsize - vsize)
    nsec = pe.FILE_HEADER.NumberOfSections
    hdr_off = last.get_file_offset() + 40
    assert hdr_off + 40 <= pe.OPTIONAL_HEADER.SizeOfHeaders
    assert data[hdr_off:hdr_off + 40] == b'\0' * 40
    data[hdr_off:hdr_off + 40] = struct.pack('<8sIIIIIIHHI', b'.respat', vsize, sec_rva, rsize, sec_raw,
                                             0, 0, 0, 0, 0x60000020)
    data += blob

    fh = pe.FILE_HEADER.get_file_offset()
    struct.pack_into('<H', data, fh + 2, nsec + 1)
    struct.pack_into('<I', data, oh + 56, sec_rva + (vsize + salign - 1) // salign * salign)   # SizeOfImage
    struct.pack_into('<I', data, oh + 64, 0)                                                    # CheckSum

    open(dst, 'wb').write(data)
    print(f'Wrote {dst}  ({len(abs_rvas)} new relocations)')
    for k, v in labels.items():
        print(f'  {k:18s} {v:#x}')


if __name__ == '__main__':
    main()
