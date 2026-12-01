"""AIO build (phase 1.4): compose the always-on exe components onto stock Vince.exe in memory.

Usage: python -I aio/build.py exe --stock <oracle dir> [--out <dir>]   (default out: build/aio)

Reads <oracle>/Vince.exe (never written), runs each step of aio/exe_chain.json through its adapter on the
bytes in memory, writes <out>/Vince.exe, <out>/stages/NN-<component>[-<sets>].exe (each step's output as the
applier returned it) and <out>/ownership.json. Every adapter loads the component's own applier from its folder
(importlib, no sys.path change) and compares the bytes it patches before writing; no installer or CLI runs and
nothing is written into a component folder. When a step refuses for lack of a section-header slot (measured:
free slots before the step < sections the step adds), a build-owned header_move step is inserted before it
(NT headers + section table to 0x40, as Cutscenewalk/tools/patch_walkout.py:141-176). The PE CheckSum is set
once, after the last step. ownership.json: byte diffs of each stage against its input; header bookkeeping
(NumberOfSections, SizeOfCode, SizeOfImage, CheckSum, data directories, .reloc) and header_move go to "build".
After the CheckSum, check_layout re-reads the final image (read only) and refuses unless: one header_move, e_lfanew
0x40, the 7 stock section headers byte-identical, the added sections exactly ADDED (order, flags), page-contiguous
from 0x87A000 with SizeOfImage at the end of the last, imports (dirs 1, 12, descriptor bytes, parsed thunks) equal
stock's, and .vbeam/.vfogz hold their applier's payload_at for the placed VA (.vfogd at .vfogz + rva_offset). main
prints the layout (header slots, one line per section, link_va -> placed) and ownership.json keeps it under "layout".

Exit codes: 0 ok, 1 a step refused (its text is printed), 2 bad input.
Scratch (2.3 T4): per process, .run/<phase>/build-<pid>/ (removed at exit); env VV_BUILD_ROOT=<dir> moves it to <dir>/scratch and every default --out to <dir>/aio.

       python -I aio/build.py dll [--out <dir>]   (default out: build/aio; 1.4 T6)

Builds the AIO core <out>/X3DAudio1_7.dll and prints its sha256: stops (exit 2) unless clang and lld-link in
toolchain.LLVM_BIN are LLVM_VERSION at LLVM_COMMIT; compiles VinceFix, VinceAudio and VinceSteam (each with its own
builder's flags) and aio/core/core.c, all with -DVINCE_AIO, plus VinceFix's thunks.s in a scratch dir under
.run/<phase>/ (deleted after); compiles aio/core/version.rc with llvm-rc -no-preprocess and links it with
/timestamp:LINK_TIMESTAMP /release (2.3.3 T7; was /Brepro), aio/core/exports.def and the aio/core/*.def import libraries; then
refuses (exit 1) unless the DLL is PE32 x86 with exactly the two X3DAudio exports (no forwarders), imports exactly
aio/core/imports-allowed.txt, has DYNAMIC_BASE, NX_COMPAT and NO_SEH (or an SEHandlerTable), and holds no repo path.
Also copies the settings template aio/core/VinceAIO.ini to <out>/VinceAIO.ini (byte copy; 1.4 T7).

       python -I aio/build.py data --stock <oracle dir> [--out <dir>]   (default out: build/aio; 1.5 T1)

Runs aio/data_chain.json in memory: each step reads its input (game-relative under the oracle, or repo-relative
with from=repo; input sha256 pinned), calls the component's pure entry (loaded by path, never its installer) or
copies, and asserts its pin: whole-file sha256 `ours` (our output bytes) under the chain's `ours_zlib` (= the zlib
runtime), and for HOT archives the changed decompressed entries (entry table unchanged, parsed by aio/hot.py) with
their sha256 plus any pinned report keys (bog matches_reference); pin `sha256` is the reference's, reported as equal
or not (2.3.1.1 T8, DATA-3). Only after every step passes: writes each output at
its game-relative path under <out> (release-held components under <out>/held/<component>/), the water d3d11.dll
(VinceWaterFix/tools/build_native.py build(), sha256 pinned in data_chain.json "water"; 1.5 T4) with
VinceWaterFix.NOTICES.txt, and <out>/ownership-data.json (zlib.ZLIB_RUNTIME_VERSION, per output: input, shas, changed entries, held, pin result).

       python -I aio/build.py options --stock <oracle dir> [--out <dir>]   (default out: build/aio; 1.6 T5)

Runs aio/options_chain.json in memory: composes the exe as `exe` (CheckSum, check_layout), asserts the base sha256,
builds the exe variants (none, voodoopowerfix, firebug, both) with their apply/final and aio/components.json range
pins, then the option data steps (run_step, the same step body as `data`; input from stock, the "over" set's output,
or the always-on data_chain output on that path; a "new" step (2.5 T11, the controller DLLs) has no input: its fn
builds the file from source, run_new). Only after every pin holds: replaces <out>/options/, writes
options/<set>/Vince.exe and released data at options/<set>/<game path> (set = none or ids joined by +, order
voodoopowerfix, firebug, retexture), held data at held/<component>/<game path>, and <out>/ownership-options.json
(files, and the 8 combinations: per game path the file built for exactly its enabled options that touch it).

       python -I aio/build.py compare --stock <oracle dir> [--out <dir>]   (default out: build/compare; 2.3 T13)

The developer-only comparison build (docs/aio/COMPARE.md): build_exe in scratch (Vince.exe and ownership.json copied
out, stages not), the toggle table compare-table.bin (format: COMPARE.md "## Table format"; units from aio/compare.json),
and the compare core variant X3DAudio1_7.dll (-DVINCE_COMPARE, compare.c and the table on the core tree only) with
VinceAIO.ini. Refuses an --out inside the oracle, build/aio or build/release.

       python -I aio/build.py rig --stock <oracle dir> [--out <dir>]   (default out: build/rig; 2.3.2 T3)

The compare build with the rig core variant (-DVINCE_COMPARE -DVINCE_RIG, compare.c + aio/core/rig.c): with
[VinceRig] Script=<name> in VinceAIO.ini it runs the script <name> from the rig-in folder beside the DLL, one step per
frame, and writes only into the rig-out folder beside it (rig.c's header: steps, outputs, BMP layout).
"""
import argparse
import ast
import atexit
import bisect
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import pefile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CHAIN = HERE / "exe_chain.json"
SCHEMA = 1


def _phase():
    # "# Phase 1.4 — ..." -> "1.4"; scratch lives under .run/<phase>/ only
    # env VV_PHASE names it between phases, when there is no PHASE_PLAN.md (2026-10-30)
    if os.environ.get("VV_PHASE"):
        return os.environ["VV_PHASE"]
    plan = ROOT / "phase-ends" / "current" / "PHASE_PLAN.md"
    if not plan.exists():  # the public source tree (release.py public) has no plan: scratch under .run/build/
        return "build"
    head = plan.read_text(encoding="utf-8").split("\n", 1)[0].split()
    assert len(head) >= 3 and head[1] == "Phase", "PHASE_PLAN.md header"
    return head[2]


RUN = ROOT / ".run" / _phase()  # the phase's run dir, shared across runs (test_delta's cross-run shas.json)
# 2.3 T4: scratch per process, so concurrent build.py runs (gate exe's free lane) never share a path
if os.environ.get("VV_BUILD_ROOT"):
    SCRATCH = Path(os.environ["VV_BUILD_ROOT"]) / "scratch"
    OUT = Path(os.environ["VV_BUILD_ROOT"]) / "aio"
else:
    SCRATCH = RUN / f"build-{os.getpid()}"
    OUT = ROOT / "build" / "aio"
    atexit.register(shutil.rmtree, SCRATCH, ignore_errors=True)


class Refused(Exception):
    pass


_modules = {}


def module(rel):
    """The component file at ROOT/rel, loaded once without touching sys.path."""
    if rel not in _modules:
        path = ROOT / rel
        spec = importlib.util.spec_from_file_location("aio_" + "".join(c if c.isalnum() else "_" for c in rel), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _modules[rel] = mod
    return _modules[rel]


def _gate_marker():
    """aio/gate_marker.py (2.3 T20), loaded by path (-I leaves aio/ off sys.path) into sys.modules so gate.py and
    release.py share it; None when absent: the public tree has no gate_marker.py, so its builds write no marker."""
    if "gate_marker" in sys.modules:
        return sys.modules["gate_marker"]
    try:
        spec = importlib.util.spec_from_file_location("gate_marker", HERE / "gate_marker.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except (ImportError, OSError):
        return None
    sys.modules["gate_marker"] = mod
    return mod


gate_marker = _gate_marker()


def load_json(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


# ---- adapters: (data: bytes, step: dict) -> bytes; Refused on any refusal ----

def adapt_lightning(data, step):
    try:
        return module("VinceLightningfix/tools/patch_lightning.py").build_patch(data, identity=False)[0]
    except ValueError as e:
        raise Refused(str(e)) from None


def adapt_vinceaudio(data, step):
    ps = module("Xaudio2 rework/scripts/patchset.py")
    text = ps.build_spec()
    spec = json.loads(text)
    sets = step["sets"]
    if "loader" in sets or not set(sets) <= set(spec["composition"]):
        raise Refused(f"sets {sets} not allowed (loader is never applied)")
    spec["composition"] = [p for p in spec["composition"] if p in sets]
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="build_work-", dir=SCRATCH))
    try:
        out, footprint = ps.apply_spec(data, spec, hashlib.sha256(text).hexdigest(), work=work)
    except ValueError as e:
        raise Refused(str(e)) from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    applied = {p for r in footprint["regions"] for p in r["patch"].split("+")}
    if not set(sets) <= applied:
        raise Refused(f"sets {sorted(set(sets) - applied)} already present; nothing applied for them")
    return out


def _identity_off(rel, name, data, **kw):
    """rel's build_patch(data, identity=False) output; the payload work dir (if any) is deleted after."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f"build_work-{name}-", dir=SCRATCH))
    work = tmp / name  # the payload builder gets a fresh dir it creates itself, as before
    try:
        if kw.pop("compiles", True):
            kw["work"] = work
        return module(rel).build_patch(data, identity=False, **kw)[0]
    except ValueError as e:
        raise Refused(str(e)) from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def adapt_charmainefix_narration(data, step):
    return _identity_off("Charmainefix/tools/patch_narration.py", "charmainefix_narration", data)


def adapt_charmainefix_timing(data, step):
    return _identity_off("Charmainefix/tools/patch_timing.py", "charmainefix_timing", data,
                         compiles=False, version=3)


def adapt_cutscenewalk(data, step):
    return _identity_off("Cutscenewalk/tools/patch_walkout.py", "cutscenewalk", data)


def adapt_cutscenefix(data, step):
    return _identity_off("VinceParticuleoverload/tools/patch_cutscenefix.py", "cutscenefix", data)


def adapt_smokefix(data, step):
    mod = module("Vincesmokefix/install_patch.py")
    ps = load_json("Vincesmokefix/patchset.json")
    try:
        states = mod.status(data, ps, identity=False)
        if set(states.values()) != {"stock"}:
            raise Refused(f"sites not stock: {states}")
        return mod.apply(data, ps, identity=False)
    except (ValueError, mod.Refused) as e:
        raise Refused(str(e)) from None


def _classify_apply(rel, spec_rel, data):
    mod = module(rel)
    spec = load_json(spec_rel)
    try:
        state, _, states = mod.classify(spec, data)
        if state != "base":
            raise Refused(f"{state}: sites {states}")
        out = mod.apply(spec, data)
        if mod.classify(spec, out)[0] != "installed":
            raise Refused("not installed after apply")
        return out
    except ValueError as e:
        raise Refused(str(e)) from None


def adapt_lighthouse(data, step):
    return _classify_apply("VinceLighthouseFix/install_patch.py", "VinceLighthouseFix/patchset.json", data)


def adapt_fogsort(data, step):
    return _classify_apply("VinceFogSortFix/install_patch.py", "VinceFogSortFix/patchset.json", data)


def _put(data, off, before, after, what):
    """data with after at off; Refused unless the bytes there are before and after is the same length."""
    if len(before) != len(after):
        raise Refused(f"{what}: length change {len(before)} -> {len(after)} at file {off:#x}")
    if data[off:off + len(before)] != before:
        raise Refused(f"{what}: unexpected bytes at file {off:#x}")
    return data[:off] + after + data[off + len(after):]


def adapt_lightglow(data, step):
    mod = module("VinceLightGlowFix/install_patch.py")
    try:
        state, off, current = mod.classify(data)       # table found via the section headers
        if state != "base":
            raise Refused(f"{state}: node-type table {current.hex()}")
        return _put(data, off, mod.ORIGINAL, mod.PATCHED, "lightglow table")
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


def adapt_spooky(data, step):
    mod = module("VinceSpookyFix/fix/patch_spooky_fov.py")
    try:
        off, size = mod.SHADER_OFFSET, mod.SHADER_SIZE
        current = data[off:off + size]
        if current[:4] != b"DXBC" or mod.hash_str(current) != mod.ORIGINAL_HASH \
                or mod.dxbc_checksum(current) != current[4:20]:
            raise Refused(f"SpookyVS at file {off:#x} is not the original shader")
        patched = mod.pad_to(mod.FIXED_SHADER, size)
        assert len(patched) == size and mod.dxbc_checksum(patched) == patched[4:20]
        return _put(data, off, current, patched, "SpookyVS")
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


AIO_NEAR = 0.05  # now the cutscene near plane (cutscenenear); the constructor is back to stock 0.01 since 2.1 T15
#                  was: nearplane_patch.DEFAULT_NEAR 0.1; developer's in-game pick 2026-10-30 (1.7 T13, docs/aio/INGAME_CHECKLIST.md:79-82)


def adapt_nearplane(data, step):
    mod = module("nearplane_patch.py")
    try:
        off, _ = mod.find_near(data)                   # exactly one pattern hit in .text
        return _put(data, off, struct.pack("<f", mod.ORIGINAL_NEAR), struct.pack("<f", AIO_NEAR),
                    "near plane")
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


UW_SPRITE_VA = 0xA39790   # PointSpriteVS DXBC, ultrawide/ultrawide_patch.py:275 (file SPRITE_OFF on stock)
UW_SECTION = b".vwide"


def _align(n, a):
    return (n + a - 1) // a * a


def _v2f(p, va, n):
    """File offset of VA va..va+n, which must lie inside one section's VirtualSize and raw data."""
    rva = va - 0x400000
    for _, vs, sva, rs, rp in p["secs"]:
        if sva <= rva and rva + n <= sva + min(vs, rs):
            return rp + rva - sva
    raise Refused(f"VA {va:#x}+{n} is not inside a section")


def adapt_ultrawide(data, step):
    """ultrawide on its own appended section .vwide: the CLI's caves (in .text padding, .text VirtualSize
    extended) move to .vwide at the same internal layout; .text VirtualSize is never touched."""
    uw = module("ultrawide/ultrawide_patch.py")
    try:
        p = pe_info(data)
        opt = p["opt"]
        base, salign, falign = struct.unpack_from("<III", data, opt + 28)
        if base != uw.IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        if any(name == UW_SECTION for name, *_ in p["secs"]):
            raise Refused(".vwide already present")
        if p["ndirs"] > 4 and struct.unpack_from("<I", data, opt + 96 + 8 * 4)[0]:
            raise Refused("exe has a certificate table")
        if len(data) != max(rp + rs for _, _, _, rs, rp in p["secs"]):
            raise Refused("data after the last section (overlay) is unsupported")
        if free_slots(data) < 1:
            raise Refused("No free section-header slot")
        size = uw.CAVE_END - uw.CAVE                   # 0x120
        last = max(p["secs"], key=lambda s: s[2])
        va = _align(last[2] + max(last[1], last[3]), salign)
        raw, rsize = _align(len(data), falign), _align(size, falign)
        b = bytearray(data) + bytes(raw - len(data) + rsize)
        hdr = p["table"] + 40 * p["count"]
        b[hdr:hdr + 40] = UW_SECTION.ljust(8, b"\0") + struct.pack("<IIIIIIHHI", size, va, rsize, raw,
                                                                   0, 0, 0, 0, 0x60000020)
        struct.pack_into("<H", b, p["lfanew"] + 6, p["count"] + 1)
        struct.pack_into("<I", b, opt + 56, _align(va + size, salign))
        cave = uw.IMAGE_BASE + va
        sites = [(name, at, before, after) for name, at, before, after
                 in uw.build_patches(cave, cave + (uw.CAVE2 - uw.CAVE), cave + size)]
        new = uw.sprite_new()   # as sprite_patch(): pointsprite_vs_fixed.bin (was the SPRITE_NEW_Z literal)
        assert len(new) == uw.SPRITE_SIZE and uw.sha(new) == uw.SPRITE_NEW_SHA
        q = pe_info(bytes(b))
        if _v2f(q, UW_SPRITE_VA, uw.SPRITE_SIZE) != uw.SPRITE_OFF:
            raise Refused(f"PointSpriteVS VA {UW_SPRITE_VA:#x} is not at file {uw.SPRITE_OFF:#x}")
        current = bytes(b[uw.SPRITE_OFF:uw.SPRITE_OFF + uw.SPRITE_SIZE])
        if uw.sha(current) != uw.SPRITE_ORIG_SHA:
            raise Refused("point sprites: PointSpriteVS is not the original shader")
        sites.append(("point sprites", UW_SPRITE_VA, current, new))
        out = bytes(b)
        for name, at, before, after in sites:
            out = _put(out, _v2f(q, at, len(after)), before, after, name)
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


def _slack_section(data, name, vs_old, off, vs_new):
    """(pe_info, header offset, section) of the existing section name whose zero slack takes thunks at
    off..vs_new; Refused unless its VirtualSize is exactly vs_old, vs_new fits its raw data and the span is zero."""
    p = pe_info(data)
    hits = [i for i, s in enumerate(p["secs"]) if s[0] == name]
    if len(hits) != 1:
        raise Refused(f"{len(hits)} {name.decode()} sections")
    i = hits[0]
    _, vs, sva, rs, rp = p["secs"][i]
    if vs != vs_old:
        raise Refused(f"{name.decode()} VirtualSize {vs:#x}, expected {vs_old:#x}")
    if vs_new > rs:
        raise Refused(f"{name.decode()} raw size {rs:#x} < {vs_new:#x}")
    if any(data[rp + off:rp + vs_new]):
        raise Refused(f"{name.decode()} slack {off:#x}..{vs_new:#x} is not zero")
    return p, p["table"] + 40 * i, p["secs"][i]


def adapt_liveaspect(data, step):
    """Chameleon's liveaspect thunk at .vacfix+0x80 and the 7 B call at the projection cache check;
    .vacfix VirtualSize 0x71 -> 0x80+len(thunk) (new patches/liveaspect_patch.py:126-168 without the file write)."""
    la = module("new patches/liveaspect_patch.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != la.IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")             # the script's SITE VA assumes 0x400000
        name = la.SEC_NAME.rstrip(b"\0")
        sva = next((s[2] for s in p["secs"] if s[0] == name), None)
        if sva is None:
            raise Refused("no .vacfix section")
        tva = base + sva + la.THUNK_OFF                   # the VA read here, never a constant
        thunk = la.build_thunk(tva)
        vs_new = la.THUNK_OFF + len(thunk)
        p, hdr, (_, _, _, _, rp) = _slack_section(data, name, la.SEC_VSIZE_OLD, la.THUNK_OFF, vs_new)
        call = b"\xE8" + struct.pack("<i", tva - (la.SITE + 5)) + b"\x66\x90"
        out = _put(data, rp + la.THUNK_OFF, bytes(len(thunk)), thunk, "liveaspect thunk")
        out = _put(out, _v2f(p, la.SITE, len(call)), la.SITE_ORIG, call, "liveaspect hook")
        return out[:hdr + 8] + struct.pack("<I", vs_new) + out[hdr + 12:]
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


def adapt_fullscreenfill(data, step):
    """Chameleon's fullscreenfill thunks at .vwide+0x120..0x1C0, 4 hooks and 4 imm32 zeros -> -8192.0f;
    .vwide VirtualSize 0x120 -> 0x1C0+len(menu_h) (new patches/fullscreenfill_patch.py:218-277, parts list
    :237-250, CHECKS :83-88; no OLD_VSIZES or patched-state acceptance, no file write)."""
    ff = module("new patches/fullscreenfill_patch.py")
    try:
        name = ff.SEC_NAME.rstrip(b"\0")
        fill, dim, mw, mh = ff.fill_thunk(), ff.dim_thunk(), ff.menu_w_thunk(), ff.menu_h_thunk()
        assert ff.FILL_OFF + len(fill) <= ff.DIM_OFF and ff.DIM_OFF + len(dim) <= ff.MENU_W_OFF
        assert ff.MENU_W_OFF + len(mw) <= ff.MENU_H_OFF
        vs_new = ff.MENU_H_OFF + len(mh)
        p, hdr, (_, _, sva, _, rp) = _slack_section(data, name, ff.SEC_VSIZE_OLD, ff.FILL_OFF, vs_new)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != 0x400000:
            raise Refused(f"ImageBase {base:#x}")             # the scripts' site VAs assume 0x400000
        for at, want in ff.CHECKS:
            if data[_v2f(p, at, len(want)):_v2f(p, at, len(want)) + len(want)] != want:
                raise Refused(f"fullscreenfill context check: unexpected bytes at VA {at:#x}")
        sec = base + sva

        def hook(site, off, nops):
            return b"\xE8" + ff.rel(site + 5, sec + off) + b"\x90" * nops

        parts = [  # (name, file offset, before, after) as fullscreenfill_patch.py:237-250
            ("FillRect thunk", rp + ff.FILL_OFF, bytes(len(fill)), fill),
            ("pause dim thunk", rp + ff.DIM_OFF, bytes(len(dim)), dim),
            ("FillRect hook", _v2f(p, ff.FILL_SITE, 15), ff.FILL_ORIG, hook(ff.FILL_SITE, ff.FILL_OFF, 10)),
            ("pause dim hook", _v2f(p, ff.DIM_SITE, 10), ff.DIM_ORIG, hook(ff.DIM_SITE, ff.DIM_OFF, 5)),
            ("pause dim top-right y", _v2f(p, ff.DIM_TR_Y, 4), bytes(4), ff.F_MINUS_EXTEND),
            ("pause dim bottom-left x", _v2f(p, ff.DIM_BL_X, 4), bytes(4), ff.F_MINUS_EXTEND),
            ("menu dim width thunk", rp + ff.MENU_W_OFF, bytes(len(mw)), mw),
            ("menu dim height thunk", rp + ff.MENU_H_OFF, bytes(len(mh)), mh),
            ("menu dim width hook", _v2f(p, ff.MENU_W_SITE, 11), ff.MENU_W_ORIG,
             hook(ff.MENU_W_SITE, ff.MENU_W_OFF, 6)),
            ("menu dim height hook", _v2f(p, ff.MENU_H_SITE, 8), ff.MENU_H_ORIG,
             hook(ff.MENU_H_SITE, ff.MENU_H_OFF, 3)),
            ("menu dim top-right y", _v2f(p, ff.MENU_TR_Y, 4), bytes(4), ff.F_MINUS_EXTEND),
            ("menu dim bottom-left x", _v2f(p, ff.MENU_BL_X, 4), bytes(4), ff.F_MINUS_EXTEND),
        ]
        out = data
        for what, off, before, after in parts:
            assert len(before) == len(after), what
            out = _put(out, off, before, after, f"fullscreenfill {what}")
        return out[:hdr + 8] + struct.pack("<I", vs_new) + out[hdr + 12:]
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


def adapt_levelcamfov(data, step):
    """Chameleon's levelcamfov code at .vlight+0xC0 (flag byte .vfogd+0x10, stays zero), the level camera vtable FOV
    slot, 5 BeginLetterbox calls, the EndLetterbox entry and 3 letterbox-off writes; .vlight VirtualSize 0xB7 ->
    0xC0+len(code), .vfogd 4 -> 0x11 (new patches/levelcamfov_patch.py:190-275 without the file write; every site's
    full before-bytes compared, the version-1 site :216-218 too; reloc checks :229-234)."""
    lc = module("new patches/levelcamfov_patch.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != lc.IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")             # the script's site VAs assume 0x400000
        cname, fname = lc.CODE_SEC.rstrip(b"\0"), lc.FLAG_SEC.rstrip(b"\0")
        svas = {s[0]: s[2] for s in p["secs"]}
        if cname not in svas or fname not in svas:
            raise Refused("no .vlight or .vfogd section")
        cva, flag = base + svas[cname] + lc.CODE_OFF, base + svas[fname] + lc.FLAG_OFF   # read here, never constants
        code, ent = lc.build_code(cva, flag)
        cvs, fvs = lc.CODE_OFF + len(code), lc.FLAG_OFF + 1
        _, chdr, (_, _, _, _, crp) = _slack_section(data, cname, lc.CODE_VSIZE_OLD, lc.CODE_OFF, cvs)
        _, fhdr, _ = _slack_section(data, fname, lc.FLAG_VSIZE_OLD, lc.FLAG_OFF, fvs)
        rel = lc.relocs(data, lc.PE(data))
        if lc.VT_SLOT not in rel:
            raise Refused(f"levelcamfov vtable slot {lc.VT_SLOT:#x} has no base relocation")
        for lo, n in [(s, 5) for s in lc.BEGIN_CALLS] + [(s, 7) for s in lc.OFF_SITES] + [(lc.FN_END, 8)]:
            if any(lo - 3 <= r < lo + n for r in rel):
                raise Refused(f"levelcamfov: a relocation touches {lo:#x}")
        o = _v2f(p, lc.OLD_SITE, 6)
        if data[o:o + 6] != lc.OLD_SITE_ORIG:
            raise Refused(f"levelcamfov version-1 site {lc.OLD_SITE:#x}: unexpected bytes")

        def call(site, target, op=b"\xE8"):
            return op + struct.pack("<i", target - (site + 5))

        parts = [("code", crp + lc.CODE_OFF, bytes(len(code)), code),
                 ("vtable slot", _v2f(p, lc.VT_SLOT, 4), struct.pack("<I", lc.FN_GET_FOV),
                  struct.pack("<I", ent["getfov"]))]
        parts += [(f"BeginLetterbox call {s:#x}", _v2f(p, s, 5), call(s, lc.FN_STUB), call(s, ent["begin"]))
                  for s in lc.BEGIN_CALLS]
        parts.append(("EndLetterbox entry", _v2f(p, lc.FN_END, 8), lc.END_ORIG,
                      call(lc.FN_END, ent["end"], b"\xE9") + b"\x90\x90\x90"))
        parts += [(f"letterbox-off write {s:#x}", _v2f(p, s, 7), lc.OFF_ORIG, call(s, ent["off"]) + b"\x90\x90")
                  for s in lc.OFF_SITES]
        out = data
        for what, off, before, after in parts:
            assert len(before) == len(after), what
            out = _put(out, off, before, after, f"levelcamfov {what}")
        out = out[:chdr + 8] + struct.pack("<I", cvs) + out[chdr + 12:]
        return out[:fhdr + 8] + struct.pack("<I", fvs) + out[fhdr + 12:]
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


BCAR_OFF, BCAR_VSIZE_OLD = 0xE0, 0xDE   # thunk offset in .vcsfix; cutscenefix's VirtualSize there


def adapt_bumpercarshadow(data, step):
    """Chameleon's bumpercarshadow thunk at .vcsfix+0xE0 (cutscenefix's section; its tail VS..raw size is one uniform
    fill, 0x00 or 0xCC int3 pad) and `call thunk / nop10` at the shadow-strength check 0x4A1864; .vcsfix VirtualSize
    0xDE -> 0xE0+len(thunk). No .vbcar section (new patches/bumpercarshadow_patch.py:58-89 thunk, :162-172 site checks,
    :214 hook; old-version sites :46-51 must be stock; no file write)."""
    bc = module("new patches/bumpercarshadow_patch.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != 0x400000:
            raise Refused(f"ImageBase {base:#x}")             # the script's site VAs assume 0x400000
        hits = [i for i, s in enumerate(p["secs"]) if s[0] == b".vcsfix"]
        if len(hits) != 1:
            raise Refused(f"{len(hits)} .vcsfix sections")
        hdr = p["table"] + 40 * hits[0]
        _, vs, sva, rs, rp = p["secs"][hits[0]]
        if vs != BCAR_VSIZE_OLD:
            raise Refused(f".vcsfix VirtualSize {vs:#x}, expected {BCAR_VSIZE_OLD:#x}")
        tva = base + sva + BCAR_OFF                       # the VA read here, never a constant
        t = bc.thunk(tva)
        vs_new = BCAR_OFF + len(t)
        if vs_new > rs:
            raise Refused(f".vcsfix raw size {rs:#x} < {vs_new:#x}")
        tail = data[rp + vs:rp + rs]
        if tail.strip(b"\0") and tail.strip(b"\xCC"):
            raise Refused(f".vcsfix slack {vs:#x}..{rs:#x} is not one uniform 0x00 or 0xCC fill")
        fill = data[rp + BCAR_OFF:rp + vs_new]
        o = _v2f(p, bc.SITE, 21)
        if data[o + 15:o + 21] != bc.SITE_NEXT:
            raise Refused(f"bumpercarshadow next insn {bc.SITE + 15:#x}: unexpected bytes")
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        if any(bc.SITE - 3 <= r < bc.SITE + 15 for r in lc.relocs(data, lc.PE(data))):
            raise Refused(f"bumpercarshadow: a relocation touches {bc.SITE:#x}")
        o2 = _v2f(p, bc.OLD2_SITE, 7)
        if data[o2:o2 + 7] != bc.OLD2_ORIG:
            raise Refused(f"bumpercarshadow old site {bc.OLD2_SITE:#x}: unexpected bytes")
        for site, _ in bc.OLD_SITES:
            os_ = _v2f(p, site, 5)
            if data[os_:os_ + 5] != b"\xE8" + bc.rel(site + 5, bc.OLD_TARGET):
                raise Refused(f"bumpercarshadow old site {site:#x}: not a call to {bc.OLD_TARGET:#x}")
        hook = b"\xE8" + bc.rel(bc.SITE + 5, tva) + b"\x90" * 10
        out = _put(data, rp + BCAR_OFF, fill, t, "bumpercarshadow thunk")
        out = _put(out, o, bc.SITE_ORIG, hook, "bumpercarshadow hook")
        return out[:hdr + 8] + struct.pack("<I", vs_new) + out[hdr + 12:]
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


SD_CODE_VSIZE_OLD, SD_DATA_VSIZE_OLD = 0x109, 0x11   # liveaspect's .vacfix end; levelcamfov's .vfogd end


def adapt_spookydepth(data, step):
    """Chameleon's spookydepth PIC code at .vacfix+0x110 (after liveaspect's thunk), R float at .vfogd+0x20 (after
    levelcamfov's flag), 3 call hooks; .vacfix VirtualSize 0x109 -> 0x110+len(code), .vfogd 0x11 -> 0x24. No section
    (new patches/spookydepth_patch.py:48-56 sites, :99-175 build_code, :228-241 apply without the file write; slack
    zero from the old VirtualSize, every site's full before-bytes compared, no reloc in any span :230-233)."""
    sd = module("new patches/spookydepth_patch.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != sd.IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")             # the script's site VAs assume 0x400000
        cname, dname = sd.CODE_SEC.rstrip(b"\0"), sd.DATA_SEC.rstrip(b"\0")
        svas = {s[0]: s[2] for s in p["secs"]}
        if cname not in svas or dname not in svas:
            raise Refused("no .vacfix or .vfogd section")
        cva, rvar = base + svas[cname] + sd.CODE_OFF, base + svas[dname] + sd.DATA_OFF   # read here, never constants
        code, ent = sd.build_code(cva, rvar)
        cvs, dvs = sd.CODE_OFF + len(code), sd.DATA_OFF + 4
        _, chdr, (_, _, _, _, crp) = _slack_section(data, cname, SD_CODE_VSIZE_OLD, SD_CODE_VSIZE_OLD, cvs)
        _, dhdr, _ = _slack_section(data, dname, SD_DATA_VSIZE_OLD, SD_DATA_VSIZE_OLD, dvs)
        sites = [("A", sd.SITE_A, sd.ORIG_A, ent["a"]), ("B", sd.SITE_B, sd.ORIG_B, ent["b"]),
                 ("C", sd.SITE_C, sd.ORIG_C, ent["c"])]
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        for k, s, orig, _ in sites:
            if any(s - 3 <= r < s + len(orig) for r in rel):
                raise Refused(f"spookydepth: a relocation touches site {k} {s:#x}")
        out = _put(data, crp + sd.CODE_OFF, bytes(len(code)), code, "spookydepth code")
        for k, s, orig, t in sites:
            hook = b"\xE8" + struct.pack("<i", t - (s + 5)) + b"\x90" * (len(orig) - 5)
            out = _put(out, _v2f(p, s, len(orig)), orig, hook, f"spookydepth site {k}")
        out = out[:chdr + 8] + struct.pack("<I", cvs) + out[chdr + 12:]
        return out[:dhdr + 8] + struct.pack("<I", dvs) + out[dhdr + 12:]
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


CN_CODE_OFF, CN_VSIZE_OLD = 0x150, 0x144   # .vlight: after levelcamfov's code (its VirtualSize end 0x144)


def adapt_cutscenenear(data, step):
    """Chameleon's cutscenenear PIC code at .vlight+0x150 (after levelcamfov's code, VS 0x144 -> 0x150+len(code));
    0x44B909's call to liveaspect's thunk (.vacfix+0x80) -> the code, which jumps on to the thunk; the camera
    constructor's near plane 0x44B3A0 AIO_NEAR (nearplane) -> stock 0.01, AIO_NEAR is now the cutscene value.
    Flag .vfogd+0x10 (levelcamfov's), all VAs read here (new patches/cutscenenear_patch.py:36-46 sites, :75-102
    build_code, :123-144,:171-174 apply without the file write; the script's main() targets .vbcar). No reloc (PIC)."""
    cn = module("new patches/cutscenenear_patch.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != cn.IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")             # the script's site VAs assume 0x400000
        svas = {s[0]: s[2] for s in p["secs"]}
        if b".vlight" not in svas or b".vfogd" not in svas or b".vacfix" not in svas:
            raise Refused("no .vlight, .vfogd or .vacfix section")
        cva = base + svas[b".vlight"] + CN_CODE_OFF
        flag = base + svas[b".vfogd"] + cn.FLAG_OFF
        aspect = base + svas[b".vacfix"] + cn.ASPECT_OFF
        code = cn.build_code(cva, flag, aspect, AIO_NEAR)
        vs_new = CN_CODE_OFF + len(code)
        _, hdr, (_, _, _, _, rp) = _slack_section(data, b".vlight", CN_VSIZE_OLD, CN_VSIZE_OLD, vs_new)
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        if any(cn.SITE - 3 <= r <= cn.SITE + 5 for r in rel):    # 0x44B906..0x44B90E
            raise Refused(f"cutscenenear: a relocation touches site {cn.SITE:#x}")
        call = lambda t: b"\xE8" + struct.pack("<i", t - (cn.SITE + 5))
        out = _put(data, rp + CN_CODE_OFF, bytes(len(code)), code, "cutscenenear code")
        out = _put(out, _v2f(p, cn.SITE, 5), call(aspect), call(cva), "cutscenenear site")
        ctor = _v2f(p, cn.CTOR_NEAR, 20)
        out = _put(out, ctor, cn.CTOR_PREFIX + struct.pack("<f", AIO_NEAR) + cn.CTOR_NEXT,
                   cn.CTOR_PREFIX + struct.pack("<f", cn.GAME_NEAR) + cn.CTOR_NEXT, "cutscenenear constructor")
        return out[:hdr + 8] + struct.pack("<I", vs_new) + out[hdr + 12:]
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


RESPAT = "new patches/vince_resolution_patch.py"   # imports keystone (:28): read with ast, never imported
RP_CODE_OFF, RP_CODE_END = 0x200, 0x500            # .vcsfix I30 code room (docs/aio/EXE_LAYOUT.md:39)
RP_STRINGS = (b"video_resolution\0", b"< %d x %d >\0", b"video_fullscreen_windowed\0")   # the script's :231
RP_LABELS = ("render_res", "left_dispatch", "right_dispatch", "apply_check", "align_if_windowed")
# PIC rewrites of the 7 absolute operands (SPACING x3, 0xadcf04, 0xadcf00, STR_RES, STR_FMT), exact text of the
# comment-stripped CAVE_SRC -> anchor `call .LpicN; .LpicN: pop r` + [r + picN_X], picN_X = X - .LpicN (respat_code
# .sets it; llvm-mc takes one symbol per memory operand); (old, new, count).
# r is a register the script's cave writes before reading: ecx at entry (lea ecx :42) and after the second draw
# call (dead at the 0x4e9477 exit: lea ecx); eax after ~string (:54; written inside the draw call 0x478180 on every
# path); ecx after the first draw call (:69; written in 0x40b900). Proof: docs/aio/evidence/2.2/t2/liveness.py/.txt;
# Chameleon's keystone cave == respat_code(pic=False) byte for byte: docs/aio/evidence/2.2/t2/crosscheck.txt.
RP_PIC = [
    ("render_res:\n    movss xmm0, dword ptr [ebp-0x8c]\n    addss xmm0, dword ptr [{SPACING}]\n"
     "    movss dword ptr [ebp-0x8c], xmm0\n    push {STR_RES}\n",
     "render_res:\n    call .Lpic0\n.Lpic0:\n    pop ecx\n    movss xmm0, dword ptr [ebp-0x8c]\n"
     "    addss xmm0, dword ptr [ecx + pic0_SPACING]\n    movss dword ptr [ebp-0x8c], xmm0\n"
     "    lea ecx, [ecx + pic0_STR_RES]\n    push ecx\n", 1),
    ("    call 0x407f20\n    movss xmm0, dword ptr [ebp-0x8c]\n    subss xmm0, dword ptr [0xadcf04]\n",
     "    call 0x407f20\n    call .Lpic1\n.Lpic1:\n    pop eax\n    movss xmm0, dword ptr [ebp-0x8c]\n"
     "    subss xmm0, dword ptr [eax + pic1_adcf04]\n", 1),
    ("    addss xmm0, dword ptr [0xadcf00]\n", "    addss xmm0, dword ptr [eax + pic1_adcf00]\n", 1),
    ("    push {STR_FMT}\n",
     "    call .Lpic2\n.Lpic2:\n    pop ecx\n    lea ecx, [ecx + pic2_STR_FMT]\n    push ecx\n", 1),
    ("    movss xmm0, dword ptr [ebx+0x4f8]\n    addss xmm0, dword ptr [{SPACING}]\n",
     "    call .Lpic3\n.Lpic3:\n    pop ecx\n    movss xmm0, dword ptr [ebx+0x4f8]\n"
     "    addss xmm0, dword ptr [ecx + pic3_SPACING]\n", 1),
    ("    movss xmm0, dword ptr [ebx+0x590]\n    addss xmm0, dword ptr [{SPACING}]\n",
     "    movss xmm0, dword ptr [ebx+0x590]\n    addss xmm0, dword ptr [ecx + pic3_SPACING]\n", 1),
]
_rp_source = []


def respat_source():
    """{CAVE_SRC, SITES, EXIT, SPACING} of the script, read with ast (literals, bytes.fromhex, struct.pack only)."""
    if not _rp_source:
        def lit(n):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
                fn = {("bytes", "fromhex"): bytes.fromhex, ("struct", "pack"): struct.pack}.get((n.func.value.id, n.func.attr))
                if fn and not n.keywords:
                    return fn(*[ast.literal_eval(a) for a in n.args])
            return ast.literal_eval(n)
        vals = {}
        for node in ast.parse((ROOT / RESPAT).read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name in ("CAVE_SRC", "EXIT", "SPACING"):
                    vals[name] = ast.literal_eval(node.value)
                elif name == "SITES":
                    vals[name] = {ast.literal_eval(k): (ast.literal_eval(v.elts[0]), lit(v.elts[1]))
                                  for k, v in zip(node.value.keys, node.value.values)}
        if sorted(vals) != ["CAVE_SRC", "EXIT", "SITES", "SPACING"] or len(vals["SITES"]) != 11:
            raise Refused(f"{RESPAT}: CAVE_SRC/SITES/EXIT/SPACING not found as literals")
        _rp_source.append(vals)
    return _rp_source[0]


def _coff_text(obj, want):
    """(.text bytes, {symbol name: .text offset} for names in want) of a COFF .obj; Refused on any .text reloc."""
    nsec, _, symtab, nsym, optsize = struct.unpack_from("<HIIIH", obj, 2)
    names = [obj[20 + optsize + 40 * i:28 + optsize + 40 * i].rstrip(b"\0") for i in range(nsec)]
    if names.count(b".text") != 1:
        raise Refused("respat: no single .text in the object")
    t = names.index(b".text")
    at = 20 + optsize + 40 * t
    size, ptr, nrel = struct.unpack_from("<I", obj, at + 16)[0], struct.unpack_from("<I", obj, at + 20)[0], \
        struct.unpack_from("<H", obj, at + 32)[0]
    if nrel:
        raise Refused(f"respat: {nrel} relocation(s) in the assembled .text")
    strtab, syms, i = symtab + 18 * nsym, {}, 0
    while i < nsym:
        s = symtab + 18 * i
        raw = obj[s:s + 8]
        name = (obj[strtab + struct.unpack_from("<I", raw, 4)[0]:].split(b"\0", 1)[0] if raw[:4] == bytes(4)
                else raw.rstrip(b"\0")).decode()
        value, secno = struct.unpack_from("<Ih", obj, s + 8)
        if name in want and secno == t + 1:
            syms[name] = value
        i += 1 + obj[s + 17]
    return obj[ptr:ptr + size], syms


def _clang_text(asm, want, name):
    """_coff_text of asm assembled by the pinned clang (i686 COFF) in a scratch dir under SCRATCH, deleted after."""
    bin_dir = module("aio/toolchain.py").LLVM_BIN
    check_llvm(bin_dir)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=SCRATCH))
    try:
        (work / f"{name}.s").write_text(asm, encoding="utf-8")
        _tool(bin_dir, "clang.exe", ["--target=i686-pc-windows-msvc", "-c", work / f"{name}.s", "-o", work / f"{name}.obj"])
        return _coff_text((work / f"{name}.obj").read_bytes(), want)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def respat_code(code_va, str_va, pic=True):
    """(code bytes, {label: VA}) of the script's CAVE_SRC assembled by the pinned clang at code_va, strings at str_va
    (RP_STRINGS order). Comments stripped; numeric call/jcc targets -> `.set ext_X, cave + (X - code_va)` so the
    object has no relocation; pic: RP_PIC rewrites (each match count asserted), else the script's absolute operands."""
    src = respat_source()
    text = "\n".join(l for l in (l.split(";")[0].rstrip() for l in src["CAVE_SRC"].splitlines()) if l.strip()) + "\n"
    absv = {"SPACING": src["SPACING"], "STR_RES": str_va, "STR_FMT": str_va + len(RP_STRINGS[0]),
            "adcf04": 0xadcf04, "adcf00": 0xadcf00}
    if pic:
        for old, new, count in RP_PIC:
            if text.count(old) != count:
                raise Refused(f"respat: PIC rewrite matches {text.count(old)}, expected {count}: {old.strip()[:40]!r}")
            text = text.replace(old, new)
        if re.search(r"\{(SPACING|STR_RES|STR_FMT)\}|0xadcf0[04]", text):
            raise Refused("respat: an absolute operand is left after the PIC rewrites")
    text = text.format(SPACING=hex(src["SPACING"]), EXIT=hex(src["EXIT"]), STR_RES=hex(absv["STR_RES"]),
                       STR_FMT=hex(absv["STR_FMT"]))
    targets = sorted({int(x, 16) for x in re.findall(r"^\s*(?:call|j[a-z]+)\s+0x([0-9a-fA-F]+)\s*$", text, re.M)})
    text = re.sub(r"^(\s*(?:call|j[a-z]+)\s+)0x([0-9a-fA-F]+)\s*$", lambda m: f"{m.group(1)}ext_{int(m.group(2), 16):x}",
                  text, flags=re.M)
    sets = [f".set ext_{x:x}, cave + ({x - code_va})" for x in targets]
    sets += [f".set pic{n}_{k}, cave + ({absv[k] - code_va}) - .Lpic{n}"     # one symbol per operand (llvm-mc)
             for n, k in sorted(set(re.findall(r"\bpic(\d)_(\w+)\]", text)))]
    asm = ".intel_syntax noprefix\n.text\ncave:\n" + text + "\n".join(sets) + "\n"
    code, syms = _clang_text(asm, RP_LABELS, "respat")
    if sorted(syms) != sorted(RP_LABELS) or syms["render_res"] != 0:
        raise Refused(f"respat: labels {syms}")
    return code, {k: code_va + v for k, v in syms.items()}


def adapt_respat(data, step):
    """Chameleon's I30 resolution patch (new patches/vince_resolution_patch.py): reserve_room_22 first (2.2 room), then
    the 3 strings at .vrdata+0, the cave (respat_code, PIC) at .vcsfix+0x200 (room 0xCC to +0x4FF) and the 11 sites
    (SITES :189-201 before-bytes, patches :282-301). Exclusive fullscreen at the chosen size (setter jne -> jmp) and
    align_if_windowed kept as the script has them. fsw_label keeps its stock reloc (asserted); no reloc may touch any
    other site; no reloc added. VAs read from the section table."""
    src = respat_source()
    sites, ext = src["SITES"], src["EXIT"]
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")             # the script's site VAs assume 0x400000
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        fsw = sites["fsw_label"][0]
        if fsw not in rel or any(fsw - 3 <= r < fsw + 4 and r != fsw for r in rel):
            raise Refused(f"respat: fsw_label {fsw:#x} must carry exactly its own relocation")
        for name, (va, orig) in sites.items():
            if name != "fsw_label" and any(va - 3 <= r < va + len(orig) for r in rel):
                raise Refused(f"respat: a relocation touches site {name} {va:#x}")
        out = reserve_room_22(data)
        p = pe_info(out)
        secs = {s[0]: s for s in p["secs"]}
        _, _, cva, _, crp = secs[b".vcsfix"]
        _, _, sva, _, srp = secs[b".vrdata"]
        cva, sva = base + cva + RP_CODE_OFF, base + sva
        code, lab = respat_code(cva, sva)
        if len(code) > RP_CODE_END - RP_CODE_OFF:
            raise Refused(f"respat: code {len(code):#x} B over the room {RP_CODE_END - RP_CODE_OFF:#x}")
        strings = b"".join(RP_STRINGS)
        out = _put(out, srp, bytes(len(strings)), strings, "respat strings room")
        out = _put(out, crp + RP_CODE_OFF, b"\xcc" * len(code), code, "respat code room")
        jmp = lambda frm, to, n: b"\xe9" + struct.pack("<i", to - (frm + 5)) + b"\x90" * (n - 5)
        call = lambda frm, to: b"\xe8" + struct.pack("<i", to - (frm + 5))
        va = {k: v[0] for k, v in sites.items()}
        patches = {   # the script's :289-301
            "setter": b"\xeb\x39",
            "mode_left": jmp(va["mode_left"], ext, 6),
            "mode_right": jmp(va["mode_right"], ext, 6),
            "fsw_label": struct.pack("<I", sva + len(RP_STRINGS[0]) + len(RP_STRINGS[1])),
            "rows": struct.pack("<I", 5),
            "render": jmp(va["render"], lab["render_res"], 8),
            "left": jmp(va["left"], lab["left_dispatch"], 9),
            "right": jmp(va["right"], lab["right_dispatch"], 9),
            "apply": jmp(va["apply"], lab["apply_check"], 12),
            "align1": call(va["align1"], lab["align_if_windowed"]),
            "align2": call(va["align2"], lab["align_if_windowed"]),
        }
        if sorted(patches) != sorted(sites):
            raise Refused(f"respat: SITES {sorted(sites)}")
        for name, new in patches.items():
            at, orig = sites[name]
            if len(new) != len(orig):
                raise Refused(f"respat: site {name} patch length {len(new)} != {len(orig)}")
            out = _put(out, _v2f(p, at, len(orig)), orig, new, f"respat site {name}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


# I31 frame-cap row (2.2 T3) on respat's output: rows mode 0, quality 1, resolution 2, frame cap 3, FOV 4, apply 5.
FC_CODE_OFF, FC_CODE_END = 0x500, 0x800            # .vcsfix I31 code room (docs/aio/EXE_LAYOUT.md:40)
FC_STR_OFF = 0x40                                   # .vrdata I31 room +0x40..+0xFF (EXE_LAYOUT.md:47): strings, caps
FC_STRINGS = (b"Frame cap\0", b"< %d >\0", b"< Off >\0")
FC_CAPS = (0, 30, 60, 75, 90, 120, 144, 165, 240)   # u32 table after the strings, 4-aligned; 0 = Off
FC_CELL_OFF, FC_CELL_VS_OLD, FC_CELL_VS_NEW = 0x40, 0x24, 0x50   # .vfogd RW cell (EXE_LAYOUT.md:50)
FC_TAG = 0x31504346                                 # cell+0 "FCP1"; +4 cap, +8 stdcall cb(int) or 0, +0xC 0 (core DLL)
FC_LABELS = ("fc_render", "fc_left", "fc_right", "fc_apply", "cap_left", "cap_right", "cap_store")
FC_EXT = {"EXIT": 0x4efcc9, "FOV_LEFT": 0x4ef217, "FOV_RIGHT": 0x4ef654, "APPLY": 0x4efa55, "BACK": 0x4e9477,
          "FORMAT": 0x40b900, "ASSIGN": 0x40e610, "DTOR": 0x40fae0, "DRAW": 0x478180}   # respat's CAVE_SRC targets
# Our own asm on respat's render_res pattern (vince_resolution_patch.py:36-113). The label goes through the value's
# format/assign path (0x40b900 -> [ebp-0xb8] -> assign 0x40e610 into [ebp-0x88] -> draw), no string-table key.
# PIC anchors all pop ecx: at fc_render ecx is dead (state == respat's exit to 0x4e9477, ecx dead there: lea ecx,
# docs/aio/evidence/2.2/t2/liveness.txt); every other anchor follows an ABI call (ecx clobbered) or a prior anchor.
# Dispatch: eax = row - 1; FOV is reached with eax 0 and ZF 1, as stock and respat reach it. Callee registers kept;
# the cap handlers clobber eax/ecx/edx before EXIT as respat's res handlers do.
FC_SRC = r'''
fc_render:
    call .Lpic0
.Lpic0:
    pop ecx
    movss xmm0, dword ptr [ebp-0x8c]
    addss xmm0, dword ptr [ecx + pic0_SPACING]
    movss dword ptr [ebp-0x8c], xmm0
    lea ecx, [ecx + pic0_LABEL]
    lea eax, [ebp-0xb8]
    push ecx
    push eax
    call ext_FORMAT
    add esp, 8
    mov byte ptr [ebp-4], 0x13
    lea ecx, [ebp-0x88]
    cmp ecx, eax
    je .Llabel_assigned
    push -1
    push 0
    push eax
    call ext_ASSIGN
.Llabel_assigned:
    mov byte ptr [ebp-4], 0xd
    lea ecx, [ebp-0xb8]
    call ext_DTOR
    call .Lpic1
.Lpic1:
    pop ecx
    movss xmm0, dword ptr [ebp-0x8c]
    subss xmm0, dword ptr [ecx + pic1_adcf04]
    addss xmm0, dword ptr [ecx + pic1_adcf00]
    movss dword ptr [ebp-0xa0], xmm0
    cmp dword ptr [ebp-0x74], 8
    lea eax, [ebp-0x88]
    cmovae eax, dword ptr [ebp-0x88]
    push ecx
    mov ecx, dword ptr [ebx+0xa8]
    mov dword ptr [esp], 0
    push 1
    push eax
    push -1
    sub esp, 8
    movss dword ptr [esp+4], xmm0
    movss xmm0, dword ptr [ebp-0x94]
    movss dword ptr [esp], xmm0
    call ext_DRAW
    call .Lpic2
.Lpic2:
    pop ecx
    mov eax, dword ptr [ecx + pic2_CAP]
    test eax, eax
    lea edx, [ecx + pic2_FMT]
    jne .Lvalue_fmt
    lea edx, [ecx + pic2_OFF]
.Lvalue_fmt:
    push eax
    push edx
    lea eax, [ebp-0xb8]
    push eax
    call ext_FORMAT
    add esp, 0xc
    mov byte ptr [ebp-4], 0x13
    lea ecx, [ebp-0x88]
    cmp ecx, eax
    je .Lvalue_assigned
    push -1
    push 0
    push eax
    call ext_ASSIGN
.Lvalue_assigned:
    mov byte ptr [ebp-4], 0xd
    lea ecx, [ebp-0xb8]
    call ext_DTOR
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
    call ext_DRAW
    call .Lpic3
.Lpic3:
    pop ecx
    movss xmm0, dword ptr [ebx+0x4f8]
    addss xmm0, dword ptr [ecx + pic3_SPACING]
    movss dword ptr [ebx+0x4f8], xmm0
    movss xmm0, dword ptr [ebx+0x590]
    addss xmm0, dword ptr [ecx + pic3_SPACING]
    movss dword ptr [ebx+0x590], xmm0
    movss xmm0, dword ptr [ebp-0x8c]
    jmp ext_BACK
fc_left:
    cmp eax, 1
    je ext_RP_LEFT
    cmp eax, 2
    je cap_left
    sub eax, 3
    jne ext_EXIT
    jmp ext_FOV_LEFT
fc_right:
    cmp eax, 1
    je ext_RP_RIGHT
    cmp eax, 2
    je cap_right
    sub eax, 3
    jne ext_EXIT
    jmp ext_FOV_RIGHT
fc_apply:
    cmp dword ptr [edi+0xb0], 5
    jne ext_EXIT
    jmp ext_APPLY
cap_right:
    call .Lpic4
.Lpic4:
    pop ecx
    mov edx, dword ptr [ecx + pic4_CAP]
    xor eax, eax
.Lright_next:
    inc eax
    cmp eax, {N}
    jae .Lright_off
    cmp edx, dword ptr [ecx + eax*4 + pic4_TABLE]
    jae .Lright_next
    mov eax, dword ptr [ecx + eax*4 + pic4_TABLE]
    jmp cap_store
.Lright_off:
    xor eax, eax
    jmp cap_store
cap_left:
    call .Lpic5
.Lpic5:
    pop ecx
    mov edx, dword ptr [ecx + pic5_CAP]
    mov eax, {LAST}
    test edx, edx
    je .Lleft_take
.Lleft_cmp:
    cmp edx, dword ptr [ecx + eax*4 + pic5_TABLE]
    ja .Lleft_take
    dec eax
    jmp .Lleft_cmp
.Lleft_take:
    mov eax, dword ptr [ecx + eax*4 + pic5_TABLE]
cap_store:
    call .Lpic6
.Lpic6:
    pop ecx
    mov dword ptr [ecx + pic6_CAP], eax
    cmp dword ptr [ecx + pic6_CB], 0
    je ext_EXIT
    push eax
    call dword ptr [ecx + pic6_CB]
    jmp ext_EXIT
'''


def framecap_data():
    """The I31 .vrdata bytes at +FC_STR_OFF: FC_STRINGS, zero pad to 4, FC_CAPS as u32; (bytes, {name: offset})."""
    s = b"".join(FC_STRINGS)
    table = len(s) + (-len(s)) % 4
    off = {"LABEL": 0, "FMT": len(FC_STRINGS[0]), "OFF": len(FC_STRINGS[0]) + len(FC_STRINGS[1]), "TABLE": table}
    return s.ljust(table, b"\0") + struct.pack(f"<{len(FC_CAPS)}I", *FC_CAPS), off


def framecap_code(code_va, str_va, cell_va, rp_left, rp_right):
    """(code bytes, {label: VA}) of FC_SRC assembled by the pinned clang at code_va: strings/table at str_va, cell at
    cell_va, respat's left_dispatch/right_dispatch at rp_left/rp_right; ext targets and PIC operands as .set symbols
    (one per operand, C0075), so the object has no relocation."""
    _, off = framecap_data()
    absv = {k: str_va + v for k, v in off.items()}
    absv.update(SPACING=respat_source()["SPACING"], adcf04=0xadcf04, adcf00=0xadcf00, CAP=cell_va + 4, CB=cell_va + 8)
    ext = dict(FC_EXT, RP_LEFT=rp_left, RP_RIGHT=rp_right)
    text = FC_SRC.format(N=len(FC_CAPS), LAST=len(FC_CAPS) - 1)
    sets = [f".set ext_{k}, cave + ({ext[k] - code_va})" for k in sorted(set(re.findall(r"\bext_(\w+)", text)))]
    sets += [f".set pic{n}_{k}, cave + ({absv[k] - code_va}) - .Lpic{n}"
             for n, k in sorted(set(re.findall(r"\bpic(\d+)_(\w+)\]", text)))]
    code, syms = _clang_text(".intel_syntax noprefix\n.text\ncave:\n" + text + "\n".join(sets) + "\n", FC_LABELS,
                             "framecap")
    if sorted(syms) != sorted(FC_LABELS) or syms["fc_render"] != 0:
        raise Refused(f"framecap: labels {syms}")
    return code, {k: code_va + v for k, v in syms.items()}


def adapt_framecap(data, step):
    """I31 frame-cap row (2.2 T3) over respat: FC_SRC at .vcsfix+0x500 (0xCC room to +0x7FF), strings + cap table at
    .vrdata+0x40 (zero), RW cell at .vfogd+0x40 (VS 0x24 -> 0x50, tag at +0, rest 0 for the core DLL); 5 sites, full
    before-bytes = respat's output (respat_code at the read VAs): left/right/apply E9 -> ours, rows 5 -> 6, respat's
    render tail `jmp 0x4e9477` -> fc_render. No reloc in any site span, none added (PIC)."""
    sites = respat_source()["SITES"]
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if not all(n in secs for n in (b".vcsfix", b".vrdata", b".vfogd")):
            raise Refused("framecap: no .vcsfix, .vrdata or .vfogd section")
        _, _, cva, _, crp = secs[b".vcsfix"]
        _, _, sva, _, srp = secs[b".vrdata"]
        _, dhdr, (_, _, dva, _, drp) = _slack_section(data, b".vfogd", FC_CELL_VS_OLD, FC_CELL_VS_OLD, FC_CELL_VS_NEW)
        _, rp = respat_code(base + cva + RP_CODE_OFF, base + sva)
        cell = base + dva + FC_CELL_OFF
        code, lab = framecap_code(base + cva + FC_CODE_OFF, base + sva + FC_STR_OFF, cell,
                                  rp["left_dispatch"], rp["right_dispatch"])
        if len(code) > FC_CODE_END - FC_CODE_OFF:
            raise Refused(f"framecap: code {len(code):#x} B over the room {FC_CODE_END - FC_CODE_OFF:#x}")
        jmp = lambda frm, to, n: b"\xe9" + struct.pack("<i", to - (frm + 5)) + b"\x90" * (n - 5)
        tail = rp["left_dispatch"] - 5                  # respat render_res's last instruction, `jmp 0x4e9477`
        va = {k: sites[k][0] for k in ("left", "right", "apply", "rows")}
        patches = [   # (name, VA, before (respat's output), after)
            ("left", va["left"], jmp(va["left"], rp["left_dispatch"], 9), jmp(va["left"], lab["fc_left"], 9)),
            ("right", va["right"], jmp(va["right"], rp["right_dispatch"], 9), jmp(va["right"], lab["fc_right"], 9)),
            ("apply", va["apply"], jmp(va["apply"], rp["apply_check"], 12), jmp(va["apply"], lab["fc_apply"], 12)),
            ("rows", va["rows"], struct.pack("<I", 5), struct.pack("<I", 6)),
            ("render", tail, jmp(tail, FC_EXT["BACK"], 5), jmp(tail, lab["fc_render"], 5)),
        ]
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        for name, at, orig, _ in patches:
            if any(at - 3 <= r < at + len(orig) for r in rel):
                raise Refused(f"framecap: a relocation touches site {name} {at:#x}")
        blob, _ = framecap_data()
        out = _put(data, srp + FC_STR_OFF, bytes(len(blob)), blob, "framecap strings room")
        out = _put(out, crp + FC_CODE_OFF, b"\xcc" * len(code), code, "framecap code room")
        out = _put(out, drp + FC_CELL_OFF, bytes(4), struct.pack("<I", FC_TAG), "framecap cell")
        out = _put(out, dhdr + 8, struct.pack("<I", FC_CELL_VS_OLD), struct.pack("<I", FC_CELL_VS_NEW),
                   "framecap .vfogd VirtualSize")
        p = pe_info(out)
        for name, at, orig, new in patches:
            out = _put(out, _v2f(p, at, len(orig)), orig, new, f"framecap site {name}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


CD_CODE_OFF, CD_CODE_END = 0x800, 0xA00            # .vcsfix I32 thunk room (docs/aio/EXE_LAYOUT.md:36-46)


def adapt_crawdad(data, step):
    """I32 crawdad controller, exe half (Chameleon2606, included with permission): the script's PIC thunks
    (assemble(read VA)) at .vcsfix+0x800 over 0xCC, never its exe_apply (.rdata cave + SCN_EXEC). Six sites, full
    stock before-bytes: object size 0x88 -> 0x8C (x2), init 7 B -> call+nop2, show/hide/tear 5 B -> call. No reloc
    in any site span, none added; no header change."""
    cd = module("new patches/crawdadcontroller_patch.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if b".vcsfix" not in secs:
            raise Refused("crawdad: no .vcsfix section")
        _, _, cva, _, crp = secs[b".vcsfix"]
        code, ent = cd.assemble(base + cva + CD_CODE_OFF)
        if len(code) > CD_CODE_END - CD_CODE_OFF:
            raise Refused(f"crawdad: code {len(code):#x} B over the room {CD_CODE_END - CD_CODE_OFF:#x}")
        for at, want in cd.CHECKS:
            if data[_v2f(p, at, len(want)):_v2f(p, at, len(want)) + len(want)] != want:
                raise Refused(f"crawdad: context bytes at {at:#x} are not stock")
        patches = [(f"size{i}", at, orig, new) for i, (at, orig, new) in enumerate(cd.SIZE_SITES)]
        at, orig = cd.SITE_INIT
        patches.append(("init", at, orig, cd.call5(at, ent["init"]) + b"\x66\x90"))
        for name, (at, orig) in (("show", cd.SITE_SHOW), ("hide", cd.SITE_HIDE), ("tear", cd.SITE_TEAR)):
            patches.append((name, at, orig, cd.call5(at, ent[name])))
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        for name, at, orig, _ in patches:
            if any(at - 3 <= r < at + len(orig) for r in rel):
                raise Refused(f"crawdad: a relocation touches site {name} {at:#x}")
        out = _put(data, crp + CD_CODE_OFF, b"\xcc" * len(code), code, "crawdad code room")
        for name, at, orig, new in patches:
            assert len(new) == len(orig), name
            out = _put(out, _v2f(p, at, len(orig)), orig, new, f"crawdad site {name}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


MF_CODE_OFF, MF_CODE_END = 0xA00, 0xBC0            # .vcsfix I33 detour room (docs/aio/EXE_LAYOUT.md:42); was 0xC00, +0xBC0.. is livesheart's (2.2 T20)
MF_CELL_OFF, MF_CELL_VS_OLD, MF_CELL_VS_NEW = 0x50, 0x50, 0x54   # .vfogd haze flag byte, after framecap's cell
MF_RELOC_IDENTITY = 0x49F716                        # IDENTITY_VIEW's mov absolute: relocated, so a short jmp over it
MF_BLOB_OFF, MF_BLOB_END = 0x100, 0x4800            # .vrdata I33 blob room (docs/aio/EXE_LAYOUT.md:50); was 0x5000, +0x4800.. is hudmenu's (2.2 T22)


def mausoleumfog_blobs():
    """[VS blob, PS blob]: FogZoneVS/FogZonePS from VinceMausoleumFog/shader/, the pinned fxc (aio/toolchain.py) with
    patch_exe.py:129-132's flags (no defines, no /O); temp output in a mkdtemp under SCRATCH, deleted after."""
    mf = module("VinceMausoleumFog/patch_exe.py")
    fxc = module("aio/toolchain.py").FXC
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="mausoleumfog-fxc-", dir=SCRATCH))
    try:
        out = []
        for _, _, _, (profile, entry, source) in mf.ENTRIES:
            fo = tmp / f"{entry}.dxbc"
            subprocess.run([str(fxc), "/nologo", "/T", profile, "/E", entry, "/Qstrip_debug", "/Fo", str(fo),
                            str(ROOT / "VinceMausoleumFog" / "shader" / source)], check=True, stdout=subprocess.DEVNULL)
            out.append(fo.read_bytes())
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def mausoleumfog_code(va, flag):
    """(code, {site VA: cave VA}) at va: the script's three Render detours (haze_caves cut before its sign body), then
    our scan (0x49DA64: flag = any zone in the fog list is haze), loop (0x49DB0F: no break while the flag is set) and
    sign (0x5D4266: the script's hide-at-alpha-0 only while the flag is set). PIC: flag via call $+5 / pop eax."""
    mf = module("VinceMausoleumFog/patch_exe.py")
    haze, ent = mf.haze_caves(va)
    sign = mf.SIGN_ALPHA[0]
    haze = haze[:ent.pop(sign) - va]
    c = mf.Code(va + len(haze))

    def anchor():    # call $+5; pop eax -> disp32 of flag from the pop
        c.raw("e800000000")
        d = flag - (c.va + len(c.b))
        c.raw("58")
        return struct.pack("<i", d).hex()
    ent[0x49DA64] = c.va + len(c.b)                     # scan the fog manager's zone list (edi)
    d = anchor()
    c.raw("8b0f")                                       # mov ecx, [edi]
    c.label("s_loop"); c.raw("3b4f04"); c.rel("0f83", "s_none")   # cmp ecx, [edi+4]; jae none
    c.raw("8b512c")                                     # mov edx, [ecx+0x2c]
    c.raw("f6828304000080"); c.rel("0f85", "s_some")   # test byte [edx+0x483], 0x80; jnz some
    c.raw("83c14c"); c.rel("e9", "s_loop")             # add ecx, 0x4c; jmp loop
    c.label("s_none"); c.raw("c680" + d + "00"); c.rel("e9", "s_out")   # mov byte [eax+d], 0
    c.label("s_some"); c.raw("c680" + d + "01")        # mov byte [eax+d], 1
    c.label("s_out"); c.raw("b8f31aca6b"); c.rel("e9", 0x49DA69)        # the replaced mov eax, 0x6bca1af3
    ent[mf.ZONE_LOOP_BREAK[0]] = c.va + len(c.b)        # zone loop break: only without haze
    c.raw("84c0"); c.rel("0f84", 0x49DB15)             # test al, al; jz continue
    c.raw("50"); d = anchor()                           # push eax
    c.raw("80b8" + d + "00"); c.raw("58")              # cmp byte [eax+d], 0; pop eax
    c.rel("0f85", 0x49DB15); c.rel("e9", 0x49DC11)     # haze: continue; else the stock break
    ent[sign] = c.va + len(c.b)                         # training sign: hide at alpha 0 only with haze
    d = anchor()
    c.raw("80b8" + d + "00"); c.rel("0f85", "g_haze")  # cmp byte [eax+d], 0; jne haze
    c.raw("8b4b1c6a01f30f2cc2506a00"); c.rel("e8", mf.SET_ALPHA); c.rel("e9", 0x5D4277)   # the stock 17 B
    c.label("g_haze")
    c.raw("f30f2cf2")                                   # patch_exe.py:121-124 verbatim
    c.raw("8b4b1c6a01566a00"); c.rel("e8", mf.SET_ALPHA)
    c.raw("8b4b1c6a00")
    c.raw("85f60f94c00fb6c0506a02"); c.rel("e8", mf.SET_NODE_FLAG)
    c.rel("e9", 0x5D4277)
    return haze + c.done(), ent


def adapt_mausoleumfog(data, step):
    """I33 mausoleum fog, exe half (developer's VinceMausoleumFog/patch_exe.py, never its patch()/main()): the
    script's Render detours + our scan/loop/sign caves at .vcsfix+0xA00 over 0xCC (room to +0xBFF); flag byte at
    .vfogd+0x50 (VS 0x50 -> 0x54). Sites, full stock before-bytes: VS select 2 -> 16; IDENTITY_VIEW `EB 13` (its
    0x49F716 is relocated, so no NOPs); scan 5 B, loop 6 B and START/FULL/END_STENCIL, SIGN_ALPHA -> E9 + 0xCC fill.
    Shaders (2.2 T6): mausoleumfog_blobs() at .vrdata+0x100 (VS, then PS 16-aligned; over zeros, room to +0x4FFF);
    VS16/PS10 table entries (patch_exe.ENTRIES) +4/+8 stock (VA, size) -> (blob VA, len), their +4 slots already
    relocated; VS16 +12 STOCK_VS16_LAYOUT -> BASIC_LAYOUT (VS2's, asserted; patch_exe.py:173-179).
    No reloc in any changed code span, none added; no header change but the .vfogd VS field."""
    mf = module("VinceMausoleumFog/patch_exe.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if b".vcsfix" not in secs or b".vrdata" not in secs:
            raise Refused("mausoleumfog: no .vcsfix or .vrdata section")
        _, _, cva, _, crp = secs[b".vcsfix"]
        _, _, sva, _, srp = secs[b".vrdata"]
        _, dhdr, (_, _, dva, _, drp) = _slack_section(data, b".vfogd", MF_CELL_VS_OLD, MF_CELL_OFF, MF_CELL_VS_NEW)
        code, ent = mausoleumfog_code(base + cva + MF_CODE_OFF, base + dva + MF_CELL_OFF)
        if len(code) > MF_CODE_END - MF_CODE_OFF:
            raise Refused(f"mausoleumfog: code {len(code):#x} B over the room {MF_CODE_END - MF_CODE_OFF:#x}")
        jmp = lambda frm, n, fill: b"\xe9" + struct.pack("<i", ent[frm] - (frm + 5)) + fill * (n - 5)
        sel = bytes.fromhex("c78028060000") + struct.pack("<I", 2)
        at, ident = mf.IDENTITY_VIEW
        patches = [   # (name, VA, before, after, bytes the reloc check covers)
            ("select", mf.SELECT_VS, sel, sel[:6] + struct.pack("<I", 16), 10),
            ("identity", at, ident, bytes((0xEB, len(ident) - 2)) + ident[2:], 2),
            ("scan", 0x49DA64, bytes.fromhex("b8f31aca6b"), jmp(0x49DA64, 5, b""), 5),
            ("loop", mf.ZONE_LOOP_BREAK[0], mf.ZONE_LOOP_BREAK[1], jmp(mf.ZONE_LOOP_BREAK[0], 6, b"\x90"), 6),
        ]
        for name, (at, orig) in (("start", mf.START_STENCIL), ("full", mf.FULL_STENCIL),
                                 ("end", mf.END_STENCIL), ("sign", mf.SIGN_ALPHA)):
            patches.append((name, at, orig, jmp(at, len(orig), b"\xcc"), len(orig)))
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        for name, at, _, _, n in patches:
            if any(at - 3 <= r < at + n for r in rel):
                raise Refused(f"mausoleumfog: a relocation touches site {name} {at:#x}")
        if MF_RELOC_IDENTITY not in rel:
            raise Refused(f"mausoleumfog: no relocation at {MF_RELOC_IDENTITY:#x} (IDENTITY_VIEW)")
        body, places = b"", []
        for blob in mausoleumfog_blobs():
            body += bytes(-len(body) % 16)
            places.append((MF_BLOB_OFF + len(body), blob))
            body += blob
        if MF_BLOB_OFF + len(body) > MF_BLOB_END:
            raise Refused(f"mausoleumfog: blobs {len(body):#x} B over the .vrdata room {MF_BLOB_END - MF_BLOB_OFF:#x}")
        f2v = lambda off: base + next(sv + off - rp for _, _, sv, rs, rp in p["secs"] if rp <= off < rp + rs)
        for (entry, _, _, _) in mf.ENTRIES:
            if f2v(entry + 4) not in rel:
                raise Refused(f"mausoleumfog: no relocation at shader entry {entry:#x}+4")
        if struct.unpack_from("<3I", data, mf.VS_BASIC_NO_TEXTURE + 12) != mf.BASIC_LAYOUT:
            raise Refused("mausoleumfog: VS2 layout is not BASIC_LAYOUT")
        out = _put(data, crp + MF_CODE_OFF, b"\xcc" * len(code), code, "mausoleumfog code room")
        out = _put(out, srp + MF_BLOB_OFF, bytes(len(body)), body, "mausoleumfog .vrdata blobs")
        for (entry, va, size, _), (off, blob) in zip(mf.ENTRIES, places):
            out = _put(out, entry + 4, struct.pack("<II", va, size), struct.pack("<II", base + sva + off, len(blob)),
                       f"mausoleumfog shader entry {entry:#x}")
        out = _put(out, mf.VS_FOGZONE + 12, struct.pack("<3I", *mf.STOCK_VS16_LAYOUT),
                   struct.pack("<3I", *mf.BASIC_LAYOUT), "mausoleumfog VS16 layout")
        out = _put(out, dhdr + 8, struct.pack("<I", MF_CELL_VS_OLD), struct.pack("<I", MF_CELL_VS_NEW),
                   "mausoleumfog .vfogd VirtualSize")
        for name, at, orig, new, _ in patches:
            assert len(new) == len(orig), name
            out = _put(out, _v2f(p, at, len(orig)), orig, new, f"mausoleumfog site {name}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


HE_CODE_OFF, HE_CODE_END = 0xC00, 0x1000           # .vcsfix hudedges room (docs/aio/EXE_LAYOUT.md spare)
HE_DISPLAY = 0xB653F4                               # [[0xb653f4]+0xc] = the Display object S (T11.c1 log)
HE_HUDUI = 0xB63278                                 # HUDUI singleton; +0xF1 byte = paused (T11.1.c1 log)
# Icon counters: 3D icon X = this.x*-0.01 - 1.7 at z -5.75 in HUDUI's camera (FOV 0.75, Hor+ via .vwide 0xC7F000), so
# 1 3D unit = 540/(5.75*tan(0.375)*0.5625) = 424.15 virtual px: this.x += halfE*K moves the icon halfE px (T11.1.c1 log).
HE_ICON_K = 0x3E716C9F                              # f32 100/424.15 = 0.235766
# T11.2: the stock slide moves only this.x (rest 0, hidden x clusters 360, pages/lives 450): text 1 px/unit, icon 4.24;
# S.left += round(x*HE_SLIDE_C) makes the text follow the icon (0 at rest, so the rest layout is T11.1's).
HE_SLIDE_C = 0x404F74A8                             # f32 1/K - 1 = 3.241495
HE_LATCH = 0xD7      # HUD element padding byte (base ctor 0x4E10A0: word +0xD5, derived from +0xD8; no .text access)
HE_CLASSES = [   # (name, slot-7 vtable entry VA, draw VA, mode); T11.c1 log, docs/aio/HUD_SURVEY.md F2. mode -1/1:
    # this.x += mode*halfE; 3: icon split (this.x += L*K, S.left += the rest + the slide term), L = 0 (centred) while
    # paused or latched (T11.2), else halfE. beads (the skull meter's bar, 0x4E61C0) was 2 (stock while paused): now 1
    ("health", 0x6DC11C, 0x4E7550, -1), ("beads", 0x6DC1B4, 0x4E61C0, 1), ("clusters", 0x6DC24C, 0x4E6520, 3),
    ("pages", 0x6DC2E4, 0x4EA8B0, 3), ("lives", 0x6DC37C, 0x4E86A0, 3), ("skull", 0x6DC4D4, 0x4EB7E0, 1)]
# T18 layout "wide": counters mode 5 (mode 3 without the pause check or
# latch: always L = halfE + the slide term); HelpUI (Exit/Options/Resume, draws from this.x +0x2c, slides by the generic
# 0x4F0AA0) mode 1 = +halfE; PauseUI mode 0 = the stock draw (centred, as in centred/edges; 2.2 T21.1, was T18's
# mode 6 panel -halfE, see HE_PANEL_SRC's DISABLED block).
# T18 PauseUI panel: its draw places every 2D item from the panel sprite x
# this+0xE0 (250.0, ctor 0x4DE8EE), the arrows are sprites +0x12C/+0x178, and the three 3D icons sit at node x
# [this+0x1D0/0x1D4/0x1D8]+0x2c, z -3.85 in the counters' camera (x flipped): 1 unit = 633.47 px (T18.c1 log).
HE_PANEL_K = 0x3ACEE93F                             # f32 1/633.47 = 0.0015786 (424.15*5.75/3.85 px per unit)
HE_WIDE_CLASSES = [(n, s, d, 5 if m == 3 else m) for n, s, d, m in HE_CLASSES] + [
    ("help", 0x6DC47C, 0x4E7BF0, 1), ("pause", 0x6DC448, 0x4EAAC0, 0)]   # pause was 6 (T18 panel), T21.1
# T21: one body, every slot hooked; (name, slot, draw, edges mode, wide mode), mode 0 = the stock draw. The layout is
# read at draw time from a RW cell .vfogd+0x60: +0 HE_TAG, +4 layout (0 centred = stock, 1 edges = T11.2, 2 wide =
# T18, else stock), +8 margin (virtual px, > HE_MARGIN_MAX -> 0; halfE_eff = halfE - margin, <= 0 -> stock), +0xC 0
# (2.2 T22: void __stdcall cb(void) or 0, filled by the core DLL, called by hudmenu after a store).
HE_ALL_CLASSES = [(n, s, d, m, w[3]) for (n, s, d, m), w in zip(
    HE_CLASSES + [("help", 0x6DC47C, 0x4E7BF0, 0), ("pause", 0x6DC448, 0x4EAAC0, 0)], HE_WIDE_CLASSES)]
HE_CELL_OFF, HE_CELL_VS_OLD, HE_CELL_VS_NEW = 0x60, 0x54, 0x70   # .vfogd RW cell, after mausoleumfog's flag
HE_TAG = 0x31445548                                 # cell+0 "HUD1"
HE_MARGIN_MAX = 960
HE_CELL_VA = 0xC7E060                               # IMAGE_BASE + .vfogd RVA 0x87E000 + HE_CELL_OFF on the chain (tests)
HE_SRC = '''
he_body:
    pop eax                             # the stub's `jmp draw` (the original draw)
    push esi
    push edi
    call .Lpic0
.Lpic0:
    pop esi
    mov edi, dword ptr [esi + pic0_cell + 4]   # layout
    cmp edi, 1
    je .Ledges
    cmp edi, 2
    jne .Lstock                         # 0 centred (= stock) or unknown
    sar edx, 8                          # wide's mode
    jmp .Lmode
.Ledges:
    movsx edx, dl                       # edges' mode
.Lmode:
    test edx, edx
    jz .Lstock
    cmp edx, 3
    jne .Lnopause
    mov edi, dword ptr [esi + pic0_hudui]
    test edi, edi
    jz .Lnopause
    cmp byte ptr [edi + 0xf1], 0        # paused: icon counters take the centred layout
    je .Lnopause
    mov edx, 4                          # 4 = mode 3 while paused
.Lnopause:
    mov edi, dword ptr [esi + pic0_cell + 8]   # margin
    cmp edi, HE_MARGIN_MAX
    jbe .Lmargin
    xor edi, edi                        # out of range: 0
.Lmargin:
    movd xmm3, edi
    mov esi, dword ptr [esi + pic0_display]
    test esi, esi
    jz .Lstock
    mov esi, dword ptr [esi + 0xc]      # S
    test esi, esi
    jz .Lstock
    cvtsi2sd xmm0, dword ptr [esi + 0x284]
    cvtss2sd xmm1, dword ptr [esi + 0x50]
    mulsd xmm0, xmm1
    mov edi, 540
    cvtsi2sd xmm1, edi
    mulsd xmm0, xmm1                    # 540*W*fx
    cvtsi2sd xmm1, dword ptr [esi + 0x288]
    cvtss2sd xmm2, dword ptr [esi + 0x54]
    mulsd xmm1, xmm2                    # H*fy
    divsd xmm0, xmm1
    mov edi, 960
    cvtsi2sd xmm1, edi
    subsd xmm0, xmm1
    cvtsd2si edi, xmm0                  # halfE (round to nearest; NaN/inf -> 0x80000000)
    test edi, edi
    jle .Lstock
    movd xmm1, edi
    psubd xmm1, xmm3
    movd edi, xmm1                      # halfE_eff = halfE - margin (no wrap: 0 < halfE, margin <= 960)
    test edi, edi
    jle .Lstock
    cmp edx, 3
    jge .Licon
    imul edi, edx                       # the stub's sign
    cvtsi2ss xmm0, edi
    mov esi, ecx
    mov edi, dword ptr [ecx + 0x2c]     # this.x, saved as raw bytes
    movss xmm1, dword ptr [ecx + 0x2c]
    addss xmm1, xmm0
    movss dword ptr [ecx + 0x2c], xmm1
    push dword ptr [esp + 12]           # the caller's argument
    call eax
    mov dword ptr [esi + 0x2c], edi
    pop edi
    pop esi
    ret 4
.Licon:
    cmp edx, 5
    je .Llayout                         # 5 (wide): the edge layout always (no pause check, no latch)
    cmp edx, 3
    jne .Llatch
    mov edx, dword ptr [ecx + 0xb8]    # timer: > 0.1f (a new show) or < 0 (hidden) ends the pause latch
    cmp edx, 0x3dcccccd                 # unsigned: negative floats compare above
    ja .Lunlatch
    cmp byte ptr [ecx + HE_LATCH], 0
    jne .Lcentred                       # shown by a pause, still out (timer held 0.1 by 0x4F0B27, then flying off)
    jmp .Llayout
.Lunlatch:
    mov byte ptr [ecx + HE_LATCH], 0
    jmp .Llayout
.Llatch:
    mov byte ptr [ecx + HE_LATCH], 1
.Lcentred:
    xor edi, edi                        # L = 0: the stock (centred) layout
.Llayout:
    cvtsi2ss xmm0, edi
    mov edx, HE_ICON_K
    movd xmm1, edx
    mulss xmm0, xmm1                    # dI = L*K (the icon's share, in this.x units)
    cvtss2si edx, xmm0
    sub edi, edx                        # e = L - round(dI), the text's rest via S.left
    movss xmm1, dword ptr [ecx + 0x2c]  # x, the stock slide (0 at rest)
    mov edx, HE_SLIDE_C
    movd xmm2, edx
    mulss xmm2, xmm1
    cvtss2si edx, xmm2
    add edi, edx                        # + round(x*(1/K - 1)): the text follows the icon in a slide
    push ebx
    push ebp
    mov ebx, ecx
    mov ebp, dword ptr [ecx + 0x2c]     # this.x, saved as raw bytes
    push dword ptr [esi + 0x2c]         # S.left, saved
    add dword ptr [esi + 0x2c], edi
    addss xmm1, xmm0
    movss dword ptr [ecx + 0x2c], xmm1
    push dword ptr [esp + 24]           # the caller's argument
    call eax
    pop dword ptr [esi + 0x2c]
    mov dword ptr [ebx + 0x2c], ebp
    pop ebp
    pop ebx
    pop edi
    pop esi
    ret 4
.Lstock:
    pop edi
    pop esi
    jmp eax
'''
# DISABLED: wide pause panel -halfE — 2.2 T21.1
# Original intent (T18): layout "wide" moved PauseUI's panel (2D items, arrows, 3D icons) left by halfE (mode 6,
#   reached by `jg .Lpanel` after `cmp edx, 5` in HE_SRC .Licon).
# Why disabled (developer 2026-11-05: 'that part should always be centered on the middle of the screen',
#   docs/aio/evidence/2.2/hud/329 wide.png): wide PauseUI is mode 0 (stock, centred); not assembled, no `jg .Lpanel`.
# Re-enable if a left-panel wide layout is wanted again: pause wide mode 6, `jg .Lpanel` after `je .Llayout`, and
#   append HE_PANEL_SRC (HE_PANEL_K substituted) to the text in hudedges_code.
HE_PANEL_SRC = '''
.Lpanel:
    push ebx
    mov ebx, ecx
    cvtsi2ss xmm0, edi                  # halfE
    push dword ptr [ebx + 0xe0]         # panel sprite x (every 2D item of the panel), saved
    push dword ptr [ebx + 0x12c]        # left arrow sprite x
    push dword ptr [ebx + 0x178]        # right arrow sprite x
    movss xmm1, dword ptr [ebx + 0xe0]
    subss xmm1, xmm0
    movss dword ptr [ebx + 0xe0], xmm1
    movss xmm1, dword ptr [ebx + 0x12c]
    subss xmm1, xmm0
    movss dword ptr [ebx + 0x12c], xmm1
    movss xmm1, dword ptr [ebx + 0x178]
    subss xmm1, xmm0
    movss dword ptr [ebx + 0x178], xmm1
    mov edx, HE_PANEL_K
    movd xmm1, edx
    mulss xmm0, xmm1                    # halfE/633.47: the icons' share (x flipped: + moves left)
''' + "".join(f'''    mov edx, dword ptr [ebx + {o:#x}]
    test edx, edx
    jz .Lpz{i}
    push dword ptr [edx + 0x2c]         # icon node x, saved
    movss xmm1, dword ptr [edx + 0x2c]
    addss xmm1, xmm0
    movss dword ptr [edx + 0x2c], xmm1
    jmp .Lpd{i}
.Lpz{i}:
    push edx
.Lpd{i}:
''' for i, o in enumerate((0x1d0, 0x1d4, 0x1d8))) + '''    push dword ptr [esp + 40]           # the caller's argument
    mov ecx, ebx
    call eax
''' + "".join(f'''    mov edx, dword ptr [ebx + {o:#x}]
    pop ecx
    test edx, edx
    jz .Lpr{i}
    mov dword ptr [edx + 0x2c], ecx
.Lpr{i}:
''' for i, o in ((2, 0x1d8), (1, 0x1d4), (0, 0x1d0))) + '''    pop dword ptr [ebx + 0x178]
    pop dword ptr [ebx + 0x12c]
    pop dword ptr [ebx + 0xe0]
    pop ebx
    pop edi
    pop esi
    ret 4
'''


def hudedges_code(code_va, cell_va=HE_CELL_VA):
    """(code bytes, {name: stub VA}) at code_va: HE_SRC's shared body (HE_PANEL_SRC disabled, T21.1), then one 15 B
    stub per HE_ALL_CLASSES entry (`mov edx, wide<<8 | edges&0xFF; call he_body; jmp draw`). PIC: [HE_DISPLAY], [HE_HUDUI]
    and the cell at cell_va (layout +4, margin +8) through `call $+5; pop esi`, rel32 to game code; HE_ICON_K is an
    immediate (no data in RX). T21: layouts chosen at draw time (T18's build-time pause_layout folded away)."""
    text = HE_SRC   # DISABLED (T21.1): + HE_PANEL_SRC.replace("HE_PANEL_K", f"{HE_PANEL_K:#x}")
    text = text.replace("HE_ICON_K", f"{HE_ICON_K:#x}").replace("HE_SLIDE_C", f"{HE_SLIDE_C:#x}")
    text = text.replace("HE_LATCH", f"{HE_LATCH:#x}").replace("HE_MARGIN_MAX", str(HE_MARGIN_MAX))
    for name, _, draw, edges, wide in HE_ALL_CLASSES:
        text += f"he_{name}:\n    mov edx, {wide * 256 | edges & 0xFF}\n    call he_body\n    jmp ext_{name}\n"
    sets = [f".set ext_{name}, cave + ({draw - code_va})" for name, _, draw, _, _ in HE_ALL_CLASSES]
    sets.append(f".set pic0_display, cave + ({HE_DISPLAY - code_va}) - .Lpic0")
    sets.append(f".set pic0_hudui, cave + ({HE_HUDUI - code_va}) - .Lpic0")
    sets.append(f".set pic0_cell, cave + ({cell_va - code_va}) - .Lpic0")
    want = ["he_body"] + [f"he_{n}" for n, _, _, _, _ in HE_ALL_CLASSES]
    code, syms = _clang_text(".intel_syntax noprefix\n.text\ncave:\n" + text + "\n".join(sets) + "\n", want, "hudedges")
    if sorted(syms) != sorted(want) or syms["he_body"] != 0:
        raise Refused(f"hudedges: labels {syms}")
    return code, {n: code_va + syms[f"he_{n}"] for n, _, _, _, _ in HE_ALL_CLASSES}


def adapt_hudedges(data, step):
    """2.2 T11 corner HUD to the screen edges at 21:9 (phase 2.2 F2): hudedges_code at .vcsfix+0xC00 over 0xCC
    (respat's reserved room, to +0xFFF); the six HUD classes' slot-7 vtable entries (.rdata, each covered by a stock
    reloc, asserted) from the stock draw VA to their stub. The wrapper shifts this.x (+0x2c float) by -halfE (health)
    or +halfE for the draw call only and restores the saved dword; halfE == 0 (16:9) jumps to the draw untouched.
    T11.1: beads/clusters/pages/lives run the stock draw while HUDUI+0xF1 (paused) is set; clusters/pages/lives
    split the shift (this.x += halfE*HE_ICON_K for the 3D icon, S.left += the rest for the text, both restored).
    T11.2: clusters/pages/lives stay centred for the whole pause-UI lifetime (byte this+HE_LATCH set while paused,
    cleared at timer +0xB8 > 0.1f or < 0) and their text follows the icon in a slide (S.left += round(x*HE_SLIDE_C));
    beads (the skull meter's bar) shifts like the skull, paused or not. The latch is written only at 21:9.
    T18: layout "wide" adds HelpUI (+halfE) and PauseUI (panel -halfE) and puts the counters at the edges while paused.
    T21.1: wide PauseUI is the stock draw (centred); the T18 panel shift is disabled (HE_PANEL_SRC).
    T21: one body, all 8 slots (HE_ALL_CLASSES) always; the layout and margin are read at draw time from a RW cell at
    .vfogd+0x60 (VS 0x54 -> 0x70, zero; tag HE_TAG, layout/margin/reserved 0 here: centred = the stock draw).
    No reloc in the code room or the cell, none added; no header change but the .vfogd VS field."""
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if b".vcsfix" not in secs:
            raise Refused("hudedges: no .vcsfix section")
        _, _, cva, _, crp = secs[b".vcsfix"]
        _, dhdr, (_, _, dva, _, drp) = _slack_section(data, b".vfogd", HE_CELL_VS_OLD, HE_CELL_VS_OLD, HE_CELL_VS_NEW)
        cell = base + dva + HE_CELL_OFF
        code, stub = hudedges_code(base + cva + HE_CODE_OFF, cell)
        if len(code) > HE_CODE_END - HE_CODE_OFF:
            raise Refused(f"hudedges: code {len(code):#x} B over the room {HE_CODE_END - HE_CODE_OFF:#x}")
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        lo = base + cva + HE_CODE_OFF
        if any(lo - 3 <= r < base + cva + HE_CODE_END for r in rel):
            raise Refused("hudedges: a relocation touches the code room")
        if any(cell - 3 <= r < cell + 0x10 for r in rel):
            raise Refused("hudedges: a relocation touches the cell")
        for name, slot, _, _, _ in HE_ALL_CLASSES:
            if slot not in rel:
                raise Refused(f"hudedges: no relocation at vtable slot {name} {slot:#x}")
        out = _put(data, crp + HE_CODE_OFF, b"\xcc" * len(code), code, "hudedges code room")
        out = _put(out, drp + HE_CELL_OFF, bytes(16), struct.pack("<4I", HE_TAG, 0, 0, 0), "hudedges cell")
        out = _put(out, dhdr + 8, struct.pack("<I", HE_CELL_VS_OLD), struct.pack("<I", HE_CELL_VS_NEW),
                   "hudedges .vfogd VirtualSize")
        for name, slot, draw, _, _ in HE_ALL_CLASSES:
            out = _put(out, _v2f(p, slot, 4), struct.pack("<I", draw), struct.pack("<I", stub[name]),
                       f"hudedges vtable slot {name}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


LH_CODE_OFF, LH_CODE_END = 0xBC0, 0xC00            # .vcsfix livesheart room (I33 room's tail, docs/aio/EXE_LAYOUT.md)
LH_SETTER = 0x45F8B0                                # device DepthEnable setter: thiscall(ecx dev, v) ret 4, returns old
LH_DEVICE = 0xB65538                                # [LH_DEVICE] = the render device (read PIC in cave2)
LH_HOOK1 = (0x4E880D, bytes.fromhex("57e89d70f7ff"), 0x4E8813)   # push edi; call setter (restore) -> cave1, back
LH_HOOK2 = (0x4E8834, bytes.fromhex("8b8bd8000000"), 0x4E883A)   # mov ecx,[ebx+0xd8] after the heart draw -> cave2


def no_reloc(rel, spans, what):
    """Refused if any HIGHLOW reloc field (4 B at r) overlaps a written span (va, n): the loader would add the ASLR
    delta into our bytes (2.2 T20 heartC crash, 0x4E8778)."""
    for va, n in spans:
        hit = sorted(r for r in rel if r < va + n and r + 4 > va)
        if hit:
            raise Refused(f"{what}: written range {va:#x}+{n} overlaps reloc field(s) {[hex(r) for r in hit]}")


def livesheart_code(cave):
    """(code bytes, cave1 VA, cave2 VA) at cave (2.2 T20, heartD): cave1 `push 1; call setter; jmp 0x4E8813` (the heart
    draws with DepthEnable 1, edi keeps the inherited value), 0xCC x4, cave2 `call $+5; pop eax; mov ecx,[eax+dev-anchor]
    (PIC); push edi; call setter (restore inherited); mov ecx,[ebx+0xd8]; jmp 0x4E883A`. rel32 and PIC only: no reloc."""
    rel = lambda at, to: struct.pack("<i", to - at)
    c1, c2 = cave, cave + 0x10
    b1 = b"\x6a\x01\xe8" + rel(c1 + 7, LH_SETTER) + b"\xe9" + rel(c1 + 12, LH_HOOK1[2])
    b2 = (b"\xe8\x00\x00\x00\x00\x58\x8b\x88" + rel(c2 + 5, LH_DEVICE) + b"\x57\xe8" + rel(c2 + 18, LH_SETTER)
          + LH_HOOK2[1] + b"\xe9" + rel(c2 + 29, LH_HOOK2[2]))
    assert len(b1) == 12 and len(b2) == 29
    return b1 + b"\xcc" * 4 + b2, c1, c2


def adapt_livesheart(data, step):
    """2.2 T20 (I28, stock bug): LivesUI draw 0x4E86A0 restores the inherited DepthEnable (0x4E880D) before drawing its
    heart (0x4E8831); unpaused it is 0, so the burlap back paints over the red front. ClustersUI's shape: the heart
    draws with DepthEnable 1, then the inherited value is restored. Hooks 0x4E880D and 0x4E8834 (6 B each, full stock
    before-bytes) -> `E9 rel32 90` to livesheart_code at .vcsfix+0xBC0 over 0xCC (respat's reserved room, to +0xBFF).
    No reloc field in any written range (hooks, cave; asserted), none added; no header change."""
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if b".vcsfix" not in secs:
            raise Refused("livesheart: no .vcsfix section")
        _, _, cva, _, crp = secs[b".vcsfix"]
        code, c1, c2 = livesheart_code(base + cva + LH_CODE_OFF)
        if len(code) > LH_CODE_END - LH_CODE_OFF:
            raise Refused(f"livesheart: code {len(code):#x} B over the room {LH_CODE_END - LH_CODE_OFF:#x}")
        hooks = [(LH_HOOK1[0], LH_HOOK1[1], b"\xe9" + struct.pack("<i", c1 - (LH_HOOK1[0] + 5)) + b"\x90", "hook1"),
                 (LH_HOOK2[0], LH_HOOK2[1], b"\xe9" + struct.pack("<i", c2 - (LH_HOOK2[0] + 5)) + b"\x90", "hook2")]
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        no_reloc(rel, [(va, len(new)) for va, _, new, _ in hooks] + [(c1, len(code))], "livesheart")
        out = _put(data, crp + LH_CODE_OFF, b"\xcc" * len(code), code, "livesheart code room")
        for va, before, new, name in hooks:
            out = _put(out, _v2f(p, va, len(before)), before, new, f"livesheart {name} {va:#x}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


HM_CODE_OFF, HM_CODE_END = 0x1000, 0x1800          # .vcsfix hudmenu room (2.2 T22; was 0x2000 = reserve_room_22's
# end; 2.2 T25.1 gives +0x1800..+0x1FFF to hudflights, hudmenu's code ends at +0x1416)
HM_STR_OFF, HM_STR_END = 0x4800, 0x5000            # .vrdata hudmenu room (MF_BLOB_END lowered to 0x4800)
HM_IFACE = "Interface"                              # UTF-16 (DRAW 0x478180 reads wchar_t, `cmp word ptr [edi], 0`)
HM_STRINGS = (b"HUD layout\0", b"HUD margin\0", b"Pause when unfocused\0", b"< Centred >\0", b"< Edges >\0",
              b"< Wide >\0", b"< On >\0", b"< Off >\0")
HM_STEP, HM_CAP = 20, 400                           # margin walk (virtual px): multiples of HM_STEP in 0..HM_CAP
HM_LABELS = ("hm_page", "hm_page4", "hm_rows", "hm_top", "hm_left", "hm_right", "pz_toggle", "lay_left",
             "lay_right", "mar_left", "mar_right", "hm_notify")
HM_EXT = {k: FC_EXT[k] for k in ("EXIT", "FORMAT", "ASSIGN", "DTOR", "DRAW")}
HM_EXT.update(TAIL=0x4ea7d1, TOP_BACK=0x4e8f7b, LEFT0=0x4ef2f5, RIGHT0=0x4ef729)   # render tail, stock continuations
HM_FOC_OFF, HM_FOC_TAG = 0x70, 0x31434F46          # focuspause's FOC1 cell (.vfogd+0x70): +4 mode, +0xC save cb
# Layout B (docs/aio/MENU_LAYOUT.md, 2.3 T11): top list Controls, Audio, Video, Interface, Subtitles, Credits (front
# end only); page 4 "Interface": HUD layout, HUD margin, Pause when unfocused. (VA, stock bytes, new bytes, name):
HM_IMM = [(0xb573dc, struct.pack("<I", 5), struct.pack("<I", 6), "rows top"),            # 0x4e4530 row counts
          (0xb573ec, struct.pack("<I", 1), struct.pack("<I", 3), "rows interface"),
          (0x4ef2f5, bytes.fromhex("83bfb000000003"), bytes.fromhex("83bfb000000004"), "subtitles left row"),
          (0x4ef729, bytes.fromhex("83bfb000000003"), bytes.fromhex("83bfb000000004"), "subtitles right row"),
          (0x4efb7b, bytes.fromhex("83f803"), bytes.fromhex("83f804"), "subtitles confirm row"),
          (0x4efb97, bytes.fromhex("83f804"), bytes.fromhex("83f805"), "credits confirm row")]
HM_HOOKS = [(0x4e8f73, bytes.fromhex("f30f108574ffffff"), "hm_top", "top label"),    # movss xmm0, [ebp-0x8c]
            (0x4ef2ed, bytes.fromhex("85c00f85d4090000"), "hm_left", "left"),         # test eax, eax; jne EXIT
            (0x4ef721, bytes.fromhex("85c00f85a0050000"), "hm_right", "right")]
HM_JA = (0x4e8b28, bytes.fromhex("0f87a31c0000"))   # render `ja 0x4ea7d1` (page > 3) -> ja hm_page
# One menu row on fc_render's pattern (label, then the value from {VALUE}); y advances by SPACING. Anchors pop
# ecx: ecx is dead at each (page-4 body, after an ABI call, or at a handler entry).
HM_ROW = r'''
    call .Lpic{a}
.Lpic{a}:
    pop ecx
    movss xmm0, dword ptr [ebp-0x8c]
    addss xmm0, dword ptr [ecx + pic{a}_SPACING]
    movss dword ptr [ebp-0x8c], xmm0
    lea ecx, [ecx + pic{a}_{LABEL}]
    lea eax, [ebp-0xb8]
    push ecx
    push eax
    call ext_FORMAT
    add esp, 8
    mov byte ptr [ebp-4], 0x13
    lea ecx, [ebp-0x88]
    cmp ecx, eax
    je .Llabel_assigned{a}
    push -1
    push 0
    push eax
    call ext_ASSIGN
.Llabel_assigned{a}:
    mov byte ptr [ebp-4], 0xd
    lea ecx, [ebp-0xb8]
    call ext_DTOR
    call .Lpic{b}
.Lpic{b}:
    pop ecx
    movss xmm0, dword ptr [ebp-0x8c]
    subss xmm0, dword ptr [ecx + pic{b}_adcf04]
    addss xmm0, dword ptr [ecx + pic{b}_adcf00]
    movss dword ptr [ebp-0xa0], xmm0
    cmp dword ptr [ebp-0x74], 8
    lea eax, [ebp-0x88]
    cmovae eax, dword ptr [ebp-0x88]
    push ecx
    mov ecx, dword ptr [ebx+0xa8]
    mov dword ptr [esp], 0
    push 1
    push eax
    push -1
    sub esp, 8
    movss dword ptr [esp+4], xmm0
    movss xmm0, dword ptr [ebp-0x94]
    movss dword ptr [esp], xmm0
    call ext_DRAW
    call .Lpic{c}
.Lpic{c}:
    pop ecx
{VALUE}
    push eax
    push edx
    lea eax, [ebp-0xb8]
    push eax
    call ext_FORMAT
    add esp, 0xc
    mov byte ptr [ebp-4], 0x13
    lea ecx, [ebp-0x88]
    cmp ecx, eax
    je .Lvalue_assigned{a}
    push -1
    push 0
    push eax
    call ext_ASSIGN
.Lvalue_assigned{a}:
    mov byte ptr [ebp-4], 0xd
    lea ecx, [ebp-0xb8]
    call ext_DTOR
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
    call ext_DRAW
'''
# Value parts: eax = the cell value (extra FORMAT arg), edx = the format; layout > 2 shows < Centred > (as hudedges).
HM_LAYOUT_VALUE = '''    mov eax, dword ptr [ecx + pic2_LAYOUT]
    lea edx, [ecx + pic2_CENTRED]
    cmp eax, 1
    jne .Lnot_edges
    lea edx, [ecx + pic2_EDGES]
.Lnot_edges:
    cmp eax, 2
    jne .Lnot_wide
    lea edx, [ecx + pic2_WIDE]
.Lnot_wide:'''
HM_MARGIN_VALUE = '''    mov eax, dword ptr [ecx + pic5_MARGIN]
    lea edx, [ecx + pic5_FMT]'''
HM_PAUSE_VALUE = '''    mov eax, dword ptr [ecx + pic13_FMODE]
    lea edx, [ecx + pic13_ON]
    cmp eax, 1
    jne .Lpz_on
    lea edx, [ecx + pic13_OFF]
.Lpz_on:'''
# Centred title/label draw (the top list's pattern, 0x4e8f3d..0x4e8f6e): eax = UTF-16 text, xmm0 = y; font {FONT}.
HM_CENTRED = '''    push ecx
    mov ecx, dword ptr [ebx+{FONT}]
    mov dword ptr [esp], 0
    push 2
    push eax
    push -1
    sub esp, 8
    movss dword ptr [esp+4], xmm0
    movss xmm0, dword ptr [ebp-0x90]
    movss dword ptr [esp], xmm0
    call ext_DRAW
'''
# Layout B (2.3 T11). hm_page: from the render's `ja` (eax = page > 3): 4 -> title + rows, else 0x4ea7d1 with the
# stock flags (`cmp eax, 3` replayed). Page 4 builds the [ebp-0x88] wstring and the columns as the Video page does
# (0x4e9171..0x4e9196, 0x4e91de, 0x4e92cc), draws row 0 at y0 (no SPACING add, as stock row 0), destroys it as
# 0x4e95b5. hm_top: after Video's label (0x4e8f73), the "Interface" row under pushfd/pushad, stock movss replayed.
# hm_left/hm_right: eax = page, edi = this; 0 -> the stock page-0 code, 4 -> row 0 layout, 1 margin, 2 pause, else
# EXIT with the stock flags. Handlers clobber eax/ecx/edx before EXIT; callbacks are void __stdcall(void).
HM_SRC = (r'''
hm_page:
    cmp eax, 4
    je hm_page4
    cmp eax, 3
    jmp ext_TAIL
hm_page4:
    call .Lpic14
.Lpic14:
    pop ecx
    lea eax, [ecx + pic14_IFACE_W]
    movss xmm0, dword ptr [ebp-0x94]
''' + HM_CENTRED.replace("{FONT}", "0xac") + r'''    call .Lpic15
.Lpic15:
    pop ecx
    movss xmm1, dword ptr [ebp-0x90]
    subss xmm1, dword ptr [ecx + pic15_adcefc]
    movss dword ptr [ebp-0x94], xmm1
    movss xmm1, dword ptr [ebp-0x90]
    addss xmm1, dword ptr [ecx + pic15_adcf08]
    movss dword ptr [ebp-0x98], xmm1
    xor eax, eax
    mov dword ptr [ebp-0x78], 0
    mov dword ptr [ebp-0x74], 7
    mov word ptr [ebp-0x88], ax
    mov dword ptr [ebp-4], 0xd
hm_rows:
''' + HM_ROW.replace("    addss xmm0, dword ptr [ecx + pic{a}_SPACING]\n", "").replace("{VALUE}", HM_LAYOUT_VALUE)
          .replace("{a}", "0").replace("{b}", "1").replace("{c}", "2").replace("{LABEL}", "LAYOUT_LABEL")
    + HM_ROW.replace("{VALUE}", HM_MARGIN_VALUE).replace("{a}", "3").replace("{b}", "4").replace("{c}", "5")
          .replace("{LABEL}", "MARGIN_LABEL")
    + HM_ROW.replace("{VALUE}", HM_PAUSE_VALUE).replace("{a}", "11").replace("{b}", "12").replace("{c}", "13")
          .replace("{LABEL}", "PAUSE_LABEL") + r'''
    mov dword ptr [ebp-4], -1
    lea ecx, [ebp-0x88]
    call ext_DTOR
    jmp ext_TAIL
hm_top:
    pushfd
    pushad
    call .Lpic16
.Lpic16:
    pop ecx
    movss xmm0, dword ptr [ebp-0x8c]
    addss xmm0, dword ptr [ecx + pic16_SPACING]
    movss dword ptr [ebp-0x8c], xmm0
    lea eax, [ecx + pic16_IFACE_W]
''' + HM_CENTRED.replace("{FONT}", "0xa8") + r'''    popad
    popfd
    movss xmm0, dword ptr [ebp-0x8c]
    jmp ext_TOP_BACK
hm_left:
    test eax, eax
    je ext_LEFT0
    cmp eax, 4
    je .Lleft4
    test eax, eax
    jmp ext_EXIT
.Lleft4:
    mov eax, dword ptr [edi+0xb0]
    test eax, eax
    je lay_left
    dec eax
    je mar_left
    dec eax
    je pz_toggle
    jmp ext_EXIT
hm_right:
    test eax, eax
    je ext_RIGHT0
    cmp eax, 4
    je .Lright4
    test eax, eax
    jmp ext_EXIT
.Lright4:
    mov eax, dword ptr [edi+0xb0]
    test eax, eax
    je lay_right
    dec eax
    je mar_right
    dec eax
    je pz_toggle
    jmp ext_EXIT
pz_toggle:
    call .Lpic17
.Lpic17:
    pop ecx
    xor eax, eax
    cmp dword ptr [ecx + pic17_FMODE], 1
    setne al
    mov dword ptr [ecx + pic17_FMODE], eax
    mov ecx, dword ptr [ecx + pic17_FCB]
    jmp hm_notify
lay_right:
    call .Lpic7
.Lpic7:
    pop ecx
    mov eax, dword ptr [ecx + pic7_LAYOUT]
    cmp eax, 2
    jbe .Llr_ok
    xor eax, eax
.Llr_ok:
    inc eax
    cmp eax, 3
    jb .Llr_store
    xor eax, eax
.Llr_store:
    mov dword ptr [ecx + pic7_LAYOUT], eax
    mov ecx, dword ptr [ecx + pic7_CB]
    jmp hm_notify
lay_left:
    call .Lpic8
.Lpic8:
    pop ecx
    mov eax, dword ptr [ecx + pic8_LAYOUT]
    cmp eax, 2
    jbe .Lll_ok
    xor eax, eax
.Lll_ok:
    dec eax
    jns .Lll_store
    mov eax, 2
.Lll_store:
    mov dword ptr [ecx + pic8_LAYOUT], eax
    mov ecx, dword ptr [ecx + pic8_CB]
    jmp hm_notify
mar_right:
    call .Lpic9
.Lpic9:
    pop ecx
    mov edx, dword ptr [ecx + pic9_MARGIN]
    xor eax, eax
.Lmr_next:
    add eax, {STEP}
    cmp eax, {CAP}
    ja .Lmr_zero
    cmp eax, edx
    jbe .Lmr_next
    jmp .Lmr_store
.Lmr_zero:
    xor eax, eax
.Lmr_store:
    mov dword ptr [ecx + pic9_MARGIN], eax
    mov ecx, dword ptr [ecx + pic9_CB]
    jmp hm_notify
mar_left:
    call .Lpic10
.Lpic10:
    pop ecx
    mov edx, dword ptr [ecx + pic10_MARGIN]
    mov eax, {CAP}
    test edx, edx
    je .Lml_store
.Lml_cmp:
    cmp eax, edx
    jb .Lml_store
    sub eax, {STEP}
    jmp .Lml_cmp
.Lml_store:
    mov dword ptr [ecx + pic10_MARGIN], eax
    mov ecx, dword ptr [ecx + pic10_CB]
hm_notify:
    test ecx, ecx
    je ext_EXIT
    call ecx
    jmp ext_EXIT
''')


def hudmenu_data():
    """The .vrdata bytes at +HM_STR_OFF: HM_IFACE as UTF-16 (2-aligned at +0), then HM_STRINGS back to back;
    (bytes, {name: offset})."""
    names = ("LAYOUT_LABEL", "MARGIN_LABEL", "PAUSE_LABEL", "CENTRED", "EDGES", "WIDE", "ON", "OFF")
    wide = (HM_IFACE + "\0").encode("utf-16-le")
    off, at = {"IFACE_W": 0}, len(wide)
    for n, s in zip(names, HM_STRINGS):
        off[n], at = at, at + len(s)
    return wide + b"".join(HM_STRINGS), off


def hudmenu_code(code_va, str_va, fmt_va, cell_va, foc_va):
    """(code bytes, {label: VA}) of HM_SRC assembled by the pinned clang at code_va: strings at str_va, framecap's
    "< %d >" at fmt_va, the HUD cell (hudedges, .vfogd+0x60) at cell_va (+4 layout, +8 margin, +0xC cb), focuspause's
    FOC1 cell at foc_va (+4 mode, +0xC cb); ext targets and PIC operands as .set symbols (one per operand, C0075): no
    relocation."""
    _, off = hudmenu_data()
    absv = {k: str_va + v for k, v in off.items()}
    absv.update(SPACING=respat_source()["SPACING"], adcf04=0xadcf04, adcf00=0xadcf00, adcefc=0xadcefc,
                adcf08=0xadcf08, FMT=fmt_va, LAYOUT=cell_va + 4, MARGIN=cell_va + 8, CB=cell_va + 0xC,
                FMODE=foc_va + 4, FCB=foc_va + 0xC)
    ext = HM_EXT
    text = HM_SRC.replace("{STEP}", str(HM_STEP)).replace("{CAP}", str(HM_CAP))
    sets = [f".set ext_{k}, cave + ({ext[k] - code_va})" for k in sorted(set(re.findall(r"\bext_(\w+)", text)))]
    sets += [f".set pic{n}_{k}, cave + ({absv[k] - code_va}) - .Lpic{n}"
             for n, k in sorted(set(re.findall(r"\bpic(\d+)_(\w+)\]", text)))]
    code, syms = _clang_text(".intel_syntax noprefix\n.text\ncave:\n" + text + "\n".join(sets) + "\n", HM_LABELS,
                             "hudmenu")
    if sorted(syms) != sorted(HM_LABELS) or syms["hm_page"] != 0:
        raise Refused(f"hudmenu: labels {syms}")
    return code, {k: code_va + v for k, v in syms.items()}


def adapt_hudmenu(data, step):
    """2.3 T11 Options layout B (docs/aio/MENU_LAYOUT.md; 2.2 T22 put HUD layout/margin on the Video page): top-list
    row 3 "Interface" (Subtitles -> 4, Credits -> 5) opens page 4 (row 3 falls to 0x4efc1a `inc eax`), rows HUD
    layout, HUD margin, Pause when unfocused; Video stays framecap's 6 rows. HM_SRC at .vcsfix+0x1000 (0xCC room to
    +0x17FF), strings at .vrdata+0x4800 (zero, to +0x4FFF), the margin value through framecap's "< %d >"; values in
    hudedges' HUD cell (.vfogd+0x60, tag HE_TAG asserted: +4 layout, +8 margin, +0xC void __stdcall cb(void) or 0) and
    focuspause's FOC1 cell (.vfogd+0x70, tag asserted: +4 mode, 1 = Off, else On; +0xC cb), both filled by the core
    DLL. Sites (stock before-bytes): HM_IMM row counts 0xb573dc 5 -> 6, 0xb573ec 1 -> 3, imm8 0x4ef2fb/0x4ef72f/
    0x4efb7d 3 -> 4, 0x4efb99 4 -> 5; HM_HOOKS E9 + 3 nop at 0x4e8f73, 0x4ef2ed, 0x4ef721; HM_JA rel32 -> hm_page.
    Both Options instances (front end, pause: credits hidden by 0x4e4530) share it; back from page 4 is stock 0x4efec8.
    No reloc in any span, none added."""
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if not all(n in secs for n in (b".vcsfix", b".vrdata", b".vfogd")):
            raise Refused("hudmenu: no .vcsfix, .vrdata or .vfogd section")
        _, cvs, cva, _, crp = secs[b".vcsfix"]
        _, _, sva, _, srp = secs[b".vrdata"]
        _, dvs, dva, _, drp = secs[b".vfogd"]
        if cvs < HM_CODE_END:
            raise Refused(f"hudmenu: .vcsfix VirtualSize {cvs:#x} < {HM_CODE_END:#x}")
        if dvs < HE_CELL_OFF + 0x10 or data[drp + HE_CELL_OFF:drp + HE_CELL_OFF + 4] != struct.pack("<I", HE_TAG):
            raise Refused("hudmenu: no HUD cell (hudedges) at .vfogd+0x60")
        if dvs < HM_FOC_OFF + 0x10 or data[drp + HM_FOC_OFF:drp + HM_FOC_OFF + 4] != struct.pack("<I", HM_FOC_TAG):
            raise Refused("hudmenu: no FOC1 cell (focuspause) at .vfogd+0x70")
        cell = base + dva + HE_CELL_OFF
        fmt = base + sva + FC_STR_OFF + framecap_data()[1]["FMT"]
        if data[_v2f(p, fmt, 7):][:7] != b"< %d >\0":
            raise Refused("hudmenu: no framecap \"< %d >\" at .vrdata+0x40")
        code, lab = hudmenu_code(base + cva + HM_CODE_OFF, base + sva + HM_STR_OFF, fmt, cell,
                                 base + dva + HM_FOC_OFF)
        if len(code) > HM_CODE_END - HM_CODE_OFF:
            raise Refused(f"hudmenu: code {len(code):#x} B over the room {HM_CODE_END - HM_CODE_OFF:#x}")
        blob, _ = hudmenu_data()
        if len(blob) > HM_STR_END - HM_STR_OFF:
            raise Refused(f"hudmenu: strings {len(blob):#x} B over the room")
        jmp = lambda frm, to, n: b"\xe9" + struct.pack("<i", to - (frm + 5)) + b"\x90" * (n - 5)
        ja_va, ja_before = HM_JA
        patches = [(name, at, before, after) for at, before, after, name in HM_IMM]   # (name, VA, before, after)
        patches += [(name, at, before, jmp(at, lab[to], len(before))) for at, before, to, name in HM_HOOKS]
        patches += [("page render", ja_va, ja_before, b"\x0f\x87" + struct.pack("<i", lab["hm_page"] - (ja_va + 6)))]
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        no_reloc(rel, [(at, len(orig)) for _, at, orig, _ in patches]
                 + [(base + cva + HM_CODE_OFF, len(code)), (base + sva + HM_STR_OFF, len(blob))], "hudmenu")
        out = _put(data, srp + HM_STR_OFF, bytes(len(blob)), blob, "hudmenu strings room")
        out = _put(out, crp + HM_CODE_OFF, b"\xcc" * len(code), code, "hudmenu code room")
        for name, at, orig, new in patches:
            out = _put(out, _v2f(p, at, len(orig)), orig, new, f"hudmenu site {name}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


FP_CODE_OFF, FP_CODE_END = 0x1F80, 0x2000          # .vcsfix focuspause room (2.3 T11; HF_CODE_END lowered)
FP_CELL_OFF, FP_CELL_VS_OLD, FP_CELL_VS_NEW = 0x70, 0x70, 0x80   # .vfogd RW cell, after hudedges' HUD cell
FP_TAG = 0x31434F46                                 # cell+0 "FOC1"
FP_SITE, FP_BEFORE = 0x4EE1D9, bytes.fromhex("0f85b2000000")   # jne 0x4EE291 (window active: no focus-loss pause)
FP_RUN, FP_PAUSE = 0x4EE291, 0x4EE1DF               # the jne's target and its fall-through (stock)
FP_SRC = """\
fp_entry:
    jne ext_RUN
    pushfd
    push eax
    call .Lpic0
.Lpic0:
    pop eax
    cmp dword ptr [eax + pic0_MODE], 1
    pop eax
    je .Lrun
    popfd
    jmp ext_PAUSE
.Lrun:
    popfd
    jmp ext_RUN
"""


def focuspause_code(code_va, cell_va):
    """(code bytes, entry VA) of FP_SRC assembled by the pinned clang at code_va: the stock `jne 0x4EE291` replayed;
    on fall-through the cell's +4 (mode, read PIC under pushfd/push eax) == 1 -> 0x4EE291, else 0x4EE1DF, flags and
    eax restored on both. Ext targets and the PIC operand as .set symbols (C0075): no relocation."""
    sets = [f".set ext_RUN, cave + ({FP_RUN - code_va})", f".set ext_PAUSE, cave + ({FP_PAUSE - code_va})",
            f".set pic0_MODE, cave + ({cell_va + 4 - code_va}) - .Lpic0"]
    code, syms = _clang_text(".intel_syntax noprefix\n.text\ncave:\n" + FP_SRC + "\n".join(sets) + "\n",
                             ("fp_entry",), "focuspause")
    if syms != {"fp_entry": 0}:
        raise Refused(f"focuspause: labels {syms}")
    return code, code_va


def adapt_focuspause(data, step):
    """2.3 T11 the stock focus-loss pause made switchable (site found by Chameleon2606): 0x4EE1D9 `jne 0x4EE291`
    (taken while the window-active byte [[0xB653F4]+4] is set) -> E9 focuspause_code + 90 at .vcsfix+0x1F80 over 0xCC
    (hudflights' room lowered to +0x1F7F); RW cell .vfogd+0x70 (VS 0x70 -> 0x80, zero): tag FOC1, +4 mode (0 = pause
    on focus loss = stock, 1 = keep running = Chameleon's `E9 B3 00 00 00 90`, else stock), +8 reserved, +0xC save cb
    (void __stdcall(void)) or 0; the build writes the tag only (the core DLL fills the rest). The pause button
    (0x45A720(4)) and the pause flag [[0xB653F4]+8]+0x16B branch to the pause body 0x4EE1ED before the site.
    No reloc in the site, the room or the cell, none added; no header change but the .vfogd VS field."""
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if b".vcsfix" not in secs:
            raise Refused("focuspause: no .vcsfix section")
        _, cvs, cva, _, crp = secs[b".vcsfix"]
        if cvs < FP_CODE_END:
            raise Refused(f"focuspause: .vcsfix VirtualSize {cvs:#x} < {FP_CODE_END:#x}")
        _, dhdr, (_, _, dva, _, drp) = _slack_section(data, b".vfogd", FP_CELL_VS_OLD, FP_CELL_OFF, FP_CELL_VS_NEW)
        if data[drp + HE_CELL_OFF:drp + HE_CELL_OFF + 4] != struct.pack("<I", HE_TAG):
            raise Refused("focuspause: no HUD cell (hudedges) at .vfogd+0x60")
        cell, code_va = base + dva + FP_CELL_OFF, base + cva + FP_CODE_OFF
        code, entry = focuspause_code(code_va, cell)
        if len(code) > FP_CODE_END - FP_CODE_OFF:
            raise Refused(f"focuspause: code {len(code):#x} B over the room {FP_CODE_END - FP_CODE_OFF:#x}")
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        no_reloc(rel, [(FP_SITE, len(FP_BEFORE)), (code_va, FP_CODE_END - FP_CODE_OFF), (cell, 0x10)], "focuspause")
        new = b"\xe9" + struct.pack("<i", entry - (FP_SITE + 5)) + b"\x90"
        out = _put(data, crp + FP_CODE_OFF, b"\xcc" * len(code), code, "focuspause code room")
        out = _put(out, drp + FP_CELL_OFF, bytes(16), struct.pack("<4I", FP_TAG, 0, 0, 0), "focuspause cell")
        out = _put(out, dhdr + 8, struct.pack("<I", FP_CELL_VS_OLD), struct.pack("<I", FP_CELL_VS_NEW),
                   "focuspause .vfogd VirtualSize")
        return _put(out, _v2f(p, FP_SITE, len(FP_BEFORE)), FP_BEFORE, new, "focuspause site")
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


HF_CODE_OFF, HF_CODE_END = 0x1800, 0x1E00          # .vcsfix hudflights room (2.2 T25.1; hudmenu's room lowered;
# was 0x2000 before 2.3 T11's focuspause took +0x1F80..+0x1FFF, then 0x1F80 before 2.7 T6's mirrorevil took
# +0x1F00..+0x1F7F, then 0x1F00 before 2.7 T17.c3's mirrorglow took +0x1E00..+0x1EFF; hudflights' code ends at +0x1BDA)
HF_K = struct.unpack("<I", struct.pack("<f", 1 / 424.15))[0]   # f32 3D units per virtual px in HUDUI's camera (C0091)
# 2.2 T25.1 (docs/aio/HUD_SURVEY.md "T25.1", E1-E10): (name, site VA, stock bytes, kind, op). The flyer ctors and
# get-flash spawns store a constant end point (3D, x flipped: + = screen left); kind 1 = health/beads (hudedges modes
# -1/1 in edges and wide), 3 = clusters/pages/lives (edges: 0 while HUDUI+0xF1, wide always); op addss = the target
# moved left (health), subss = moved right. E3 sits at the health meter (top left) though its parent is SkullUI.
# E10s replays `mov [ebp-0x1C], -1.7` (the bonus bag's start = the clusters icon) and shifts the stored float.
HF_SITES = [
    ("e1", 0x4E0E11, "660fd68fac000000", 1, "addss"),    # UIHealthMain ctor: dust sparkle end
    ("e2", 0x4E556E, "660fd64e2c894634", 1, "addss"),    # HealthUIMain 0x18: interface_gethealth
    ("e3", 0x4E5D4D, "660fd64f2c894734", 1, "addss"),    # SkullUIMain 0x18: same flash, health spot
    ("e4", 0x4E0830, "660fd68fac000000", 1, "subss"),    # UIBeadMain ctor: bead end slot
    ("e5", 0x4E2838, "660fd64f2c894734", 1, "subss"),    # BeadsUI: interface_getbead
    ("e6", 0x4E0C0B, "660fd64f40", 3, "subss"),          # UIClusterMain ctor: cluster end (+0x40)
    ("e7", 0x4E1311, "660fd68fac000000", 3, "subss"),    # UIPageMain ctor: page end
    ("e8", 0x4E2DCA, "660fd64e2c894634", 3, "subss"),    # PagesUI: interface_getpage
    ("e9", 0x4E0FF1, "660fd68fac000000", 3, "subss"),    # UIHeartMain ctor: extra life end
    ("e10s", 0x4E3AA7, "c745e49a99d9bf", 3, "subss"),    # ClustersUI slot 15: bonus bag start (clusters icon)
    ("e10e", 0x4E0905, "660fd68eac000000", 1, "addss"),  # UIBonusBagMain ctor: bonus bag end (under health)
]
HF_SRC = '''
hf_dx:                                  # in eax: kind (3 = icon counter); out xmm0 = D (f32), eax = its bits (0: none)
    push ecx                            # keeps every other GPR and xmm1, xmm2; flags clobbered
    push edx
    lea esp, [esp - 32]
    movdqu xmmword ptr [esp], xmm1
    movdqu xmmword ptr [esp + 16], xmm2
    mov edx, eax
    call .Lpic1
.Lpic1:
    pop ecx
    mov eax, dword ptr [ecx + pic1_cell + 4]   # layout
    cmp eax, 1
    je .Ledges
    cmp eax, 2
    jne .Lzero                          # 0 centred (= stock) or unknown
    jmp .Lgo
.Ledges:
    cmp edx, 3
    jne .Lgo
    mov eax, dword ptr [ecx + pic1_hudui]
    test eax, eax
    jz .Lgo
    cmp byte ptr [eax + 0xf1], 0        # paused: icon counters take the centred layout (hudedges mode 3)
    jne .Lzero
.Lgo:
    mov edx, dword ptr [ecx + pic1_cell + 8]   # margin
    cmp edx, HE_MARGIN_MAX
    jbe .Lmargin
    xor edx, edx                        # out of range: 0
.Lmargin:
    mov eax, dword ptr [ecx + pic1_display]
    test eax, eax
    jz .Lzero
    mov eax, dword ptr [eax + 0xc]      # S
    test eax, eax
    jz .Lzero
    cvtsi2sd xmm0, dword ptr [eax + 0x284]
    cvtss2sd xmm1, dword ptr [eax + 0x50]
    mulsd xmm0, xmm1
    mov ecx, 540
    cvtsi2sd xmm1, ecx
    mulsd xmm0, xmm1                    # 540*W*fx
    cvtsi2sd xmm1, dword ptr [eax + 0x288]
    cvtss2sd xmm2, dword ptr [eax + 0x54]
    mulsd xmm1, xmm2                    # H*fy
    divsd xmm0, xmm1
    mov ecx, 960
    cvtsi2sd xmm1, ecx
    subsd xmm0, xmm1
    cvtsd2si eax, xmm0                  # halfE as HE_SRC (round to nearest; NaN/inf -> 0x80000000)
    test eax, eax
    jle .Lzero
    sub eax, edx                        # halfE_eff = halfE - margin (no wrap: 0 < halfE, margin <= 960)
    test eax, eax
    jle .Lzero
    cvtsi2ss xmm0, eax
    mov eax, HF_K
    movd xmm1, eax
    mulss xmm0, xmm1                    # D = halfE_eff/424.15 3D units
    movd eax, xmm0
    jmp .Lout
.Lzero:
    xorps xmm0, xmm0
    xor eax, eax
.Lout:
    movdqu xmm1, xmmword ptr [esp]
    movdqu xmm2, xmmword ptr [esp + 16]
    lea esp, [esp + 32]
    pop edx
    pop ecx
    ret
'''


def hudflights_code(code_va, cell_va=HE_CELL_VA):
    """(code bytes, {name: stub VA}) at code_va: HF_SRC's helper hf_dx, then one stub per HF_SITES entry. A stub saves
    flags, eax, xmm0 and xmm1, gets D, shifts xmm1.x (E10s: the replayed [ebp-0x1C]) only when D != 0, restores eax and
    xmm0, replays the site's stock bytes, restores xmm1 and flags and jumps back: only the stored float differs from
    stock. PIC: [HE_DISPLAY], [HE_HUDUI] and the cell through `call $+5; pop ecx`, rel32 to game code; HF_K is an
    immediate (no data in RX)."""
    text = HF_SRC.replace("HF_K", f"{HF_K:#x}").replace("HE_MARGIN_MAX", str(HE_MARGIN_MAX))
    byt = lambda h: "    .byte " + ", ".join(f"0x{b:02x}" for b in bytes.fromhex(h)) + "\n"
    save = ("    pushfd\n    push eax\n    lea esp, [esp - 32]\n    movdqu xmmword ptr [esp], xmm0\n"
            "    movdqu xmmword ptr [esp + 16], xmm1\n")
    for name, va, stock, kind, op in HF_SITES:
        mem = name == "e10s"
        text += f"hf_{name}:\n" + (byt(stock) if mem else "") + save
        text += f"    mov eax, {kind}\n    call hf_dx\n    test eax, eax\n    jz .Lr_{name}\n"
        if mem:
            text += f"    movss xmm1, dword ptr [ebp - 0x1c]\n    {op} xmm1, xmm0\n    movss dword ptr [ebp - 0x1c], xmm1\n"
        else:
            text += f"    {op} xmm1, xmm0\n"
        text += f".Lr_{name}:\n    movdqu xmm0, xmmword ptr [esp]\n    mov eax, dword ptr [esp + 32]\n"
        text += ("" if mem else byt(stock))
        text += f"    movdqu xmm1, xmmword ptr [esp + 16]\n    lea esp, [esp + 36]\n    popfd\n    jmp ext_{name}\n"
    sets = [f".set ext_{n}, cave + ({va + len(bytes.fromhex(s)) - code_va})" for n, va, s, _, _ in HF_SITES]
    sets.append(f".set pic1_display, cave + ({HE_DISPLAY - code_va}) - .Lpic1")
    sets.append(f".set pic1_hudui, cave + ({HE_HUDUI - code_va}) - .Lpic1")
    sets.append(f".set pic1_cell, cave + ({cell_va - code_va}) - .Lpic1")
    want = ["hf_dx"] + [f"hf_{n}" for n, _, _, _, _ in HF_SITES]
    code, syms = _clang_text(".intel_syntax noprefix\n.text\ncave:\n" + text + "\n".join(sets) + "\n", want, "hudflights")
    if sorted(syms) != sorted(want) or syms["hf_dx"] != 0:
        raise Refused(f"hudflights: labels {syms}")
    return code, {n: code_va + syms[f"hf_{n}"] for n, _, _, _, _ in HF_SITES}


def adapt_hudflights(data, step):
    """2.2 T25.1 HUD pickup flights and get-flashes (docs/aio/HUD_SURVEY.md "T25.1" E1-E10, C0091) end where hudedges
    draws their element: hudflights_code at .vcsfix+0x1800 over 0xCC (to +0x1FFF; hudmenu's room lowered); each
    HF_SITES span (full stock before-bytes) -> E9 rel32 to its stub + 90 pad. D = halfE_eff/424.15 from hudedges' HUD
    cell (.vfogd+0x60, tag HE_TAG asserted; read at run time: +4 layout, +8 margin) and S, as HE_SRC; D = 0 (stock
    bytes stored) when centred/unknown, at 16:9, margin >= halfE, no S, or an icon counter in edges while paused.
    No reloc field in any written range or the room (asserted), none added; no header change."""
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if not all(n in secs for n in (b".vcsfix", b".vfogd")):
            raise Refused("hudflights: no .vcsfix or .vfogd section")
        _, cvs, cva, _, crp = secs[b".vcsfix"]
        _, dvs, dva, _, drp = secs[b".vfogd"]
        if cvs < HF_CODE_END:
            raise Refused(f"hudflights: .vcsfix VirtualSize {cvs:#x} < {HF_CODE_END:#x}")
        if dvs < HE_CELL_OFF + 0x10 or data[drp + HE_CELL_OFF:drp + HE_CELL_OFF + 4] != struct.pack("<I", HE_TAG):
            raise Refused("hudflights: no HUD cell (hudedges) at .vfogd+0x60")
        code_va = base + cva + HF_CODE_OFF
        code, stub = hudflights_code(code_va, base + dva + HE_CELL_OFF)
        if len(code) > HF_CODE_END - HF_CODE_OFF:
            raise Refused(f"hudflights: code {len(code):#x} B over the room {HF_CODE_END - HF_CODE_OFF:#x}")
        hooks = [(name, va, bytes.fromhex(s), b"\xe9" + struct.pack("<i", stub[name] - (va + 5))
                  + b"\x90" * (len(bytes.fromhex(s)) - 5)) for name, va, s, _, _ in HF_SITES]
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        no_reloc(rel, [(va, len(before)) for _, va, before, _ in hooks]
                 + [(code_va, HF_CODE_END - HF_CODE_OFF)], "hudflights")
        out = _put(data, crp + HF_CODE_OFF, b"\xcc" * len(code), code, "hudflights code room")
        for name, va, before, new in hooks:
            out = _put(out, _v2f(p, va, len(before)), before, new, f"hudflights site {name} {va:#x}")
        return out
    except (SystemExit, ValueError, AssertionError) as e:
        raise Refused(str(e)) from None


VD_NAME_VA, VD_DEFAULT_VA = 0xB5751C, 0xB5752C   # VIBRATE settings row (cookbook C0262): name ptr, default-string ptr
VD_OFF, VD_ON = 0xAD814C, 0xADBAFC               # "0" (stock default) and "1" (SUBTITLES' default string)


def adapt_vibratedefault(data, step):
    """2.5 T33 Vibrate on by default: the VIBRATE settings row's default-string pointer (.data VA 0xB5752C, file
    0x75652C on stock) 0xAD814C "0" -> 0xADBAFC "1"; one dword changed in place, no room, no header change. Asserted
    first: the row's name pointer -> "VIBRATE\\0", the dword == VD_OFF, both strings "0\\0"/"1\\0". The dword keeps its
    stock base reloc (both values are image VAs). Reaches only players with no GameSettings.tdf (C0262)."""
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")

        def at(va, n):
            o = _v2f(p, va, n)
            return data[o:o + n]

        name = struct.unpack("<I", at(VD_NAME_VA, 4))[0]
        if at(name, 8) != b"VIBRATE\0":
            raise Refused(f"vibratedefault: row name {name:#x} is not VIBRATE")
        if (at(VD_OFF, 2), at(VD_ON, 2)) != (b"0\0", b"1\0"):
            raise Refused("vibratedefault: default strings are not \"0\" / \"1\"")
        return _put(data, _v2f(p, VD_DEFAULT_VA, 4), struct.pack("<I", VD_OFF), struct.pack("<I", VD_ON),
                    "vibratedefault default pointer")
    except (SystemExit, ValueError, AssertionError, struct.error) as e:
        raise Refused(str(e)) from None


# 2.7 T6 I9 (docs/aio/evidence/2.7/i9/CAUSE.md "Fix design", cookbook C0303): Evil Vince's offscreen composite quad
# drawn in the House o' Mirrors glass. Three sites, full before-bytes asserted; caves at .vcsfix+0x1F00 over 0xCC.
ME_CODE_OFF, ME_CODE_END = 0x1F00, 0x1F80           # .vcsfix mirrorevil room (hudflights' room lowered to +0x1EFF)
ME_CULL, ME_CULL_BEFORE, ME_CULL_AFTER = 0x48CAD4, bytes.fromhex("b902000000"), bytes.fromhex("b901000000")
ME_PLANE_SITE = 0x4AA6A5                            # in the mirror pass 0x4aa390, edi = mirror view (C0300)
ME_PLANE_BEFORE = bytes.fromhex("8b4704c787e4010000ffffffff")   # mov eax,[edi+4]; mov dword [edi+0x1e4],-1
ME_PLANE_DST, ME_FLAG = 0xB66860, 0xB5A732          # 0x48ca80's mirror plane (nx ny nz d); the mirror-pass flag byte


def mirrorevil_code(code_va, sd_c, rvar):
    """(code, plane cave VA, depth wrapper VA) at code_va. Plane cave (from 0x4AA6A5's call): push ecx; PIC copy of
    the 4 dwords [edi+0x194..0x1a0] to ME_PLANE_DST; pop ecx; the two displaced instructions; ret (flags untouched).
    Wrapper (from spookydepth's site C 0x48CDA6): push eax; pushfd; PIC test of ME_FLAG; set: R (rvar) = 0 as
    spookydepth's own code leaves it, popfd, pop eax, ORIG_C `movss [ebp-0x18],xmm4` (no shift), ret; clear: popfd,
    pop eax, jmp sd_c (spookydepth unchanged). rel32 and call/pop anchors only: no absolute operand, no reloc."""
    c = bytearray(bytes.fromhex("51 e8 00000000 58".replace(" ", "")))   # push ecx; call $+5; pop eax
    c += b"\x8d\x80" + struct.pack("<i", ME_PLANE_DST - (code_va + 6))   # lea eax,[eax+plane-anchor]
    for k in range(4):
        c += b"\x8b\x8f" + struct.pack("<I", 0x194 + 4 * k)              # mov ecx,[edi+0x194+4k]
        c += b"\x89\x08" if k == 0 else bytes((0x89, 0x48, 4 * k))       # mov [eax+4k],ecx
    c += b"\x59" + ME_PLANE_BEFORE + b"\xc3"                             # pop ecx; replay; ret
    c += b"\xcc" * (-len(c) % 0x10)
    wrap = code_va + len(c)
    anchor = wrap + 7
    c += bytes.fromhex("50 9c e8 00000000 58".replace(" ", ""))          # push eax; pushfd; call $+5; pop eax
    c += b"\x80\xb8" + struct.pack("<i", ME_FLAG - anchor) + b"\x00"     # cmp byte [eax+flag-anchor],0
    c += b"\x74\x12"                                                     # je clear
    c += b"\xc7\x80" + struct.pack("<i", rvar - anchor) + bytes(4)       # mov dword [eax+R-anchor],0
    c += bytes.fromhex("9d 58 f30f1165e8 c3".replace(" ", ""))           # popfd; pop eax; ORIG_C; ret
    c += b"\x9d\x58\xe9" + struct.pack("<i", sd_c - (code_va + len(c) + 7))   # clear: popfd; pop eax; jmp sd_c
    return bytes(c), code_va, wrap


def adapt_mirrorevil(data, step):
    """2.7 T6 I9 Evil Vince in the House o' Mirrors glass (docs/aio/evidence/2.7/i9/CAUSE.md, C0303): (a) cull
    0x48CAD4 `b902000000` -> `b901000000` (the composite quad drawn cull NONE in mirror passes, as in the direct view);
    (b) plane 0x4AA6A5 13 B ME_PLANE_BEFORE -> E8 plane cave + nop8 (the mirror view's world plane to 0xB66860 for the
    pass); (c) spookydepth's site C 0x48CDA6 `E8 rel32` (rel32 asserted = spookydepth's entry c at the read VAs) ->
    E8 depth wrapper (no shift while [0xB5A732] is set). Code mirrorevil_code at .vcsfix+0x1F00 over 0xCC (room to
    +0x1F7F). No reloc in any site span or the room, none added; no section, no header change. Follows spookydepth."""
    sd = module("new patches/spookydepth_patch.py")
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        for n in (b".vcsfix", b".vacfix", b".vfogd"):
            if n not in secs:
                raise Refused(f"mirrorevil: no {n.decode()} section")
        _, cvs, cva, _, crp = secs[b".vcsfix"]
        if cvs < ME_CODE_END:
            raise Refused(f"mirrorevil: .vcsfix VirtualSize {cvs:#x} < {ME_CODE_END:#x}")
        _, _, sd_cva, _, _ = secs[sd.CODE_SEC.rstrip(b"\0")]
        _, _, sd_dva, _, _ = secs[sd.DATA_SEC.rstrip(b"\0")]
        rvar = base + sd_dva + sd.DATA_OFF
        _, ent = sd.build_code(base + sd_cva + sd.CODE_OFF, rvar)
        c_before = b"\xe8" + struct.pack("<i", ent["c"] - (sd.SITE_C + 5))
        code_va = base + cva + ME_CODE_OFF
        code, plane, wrap = mirrorevil_code(code_va, ent["c"], rvar)
        if len(code) > ME_CODE_END - ME_CODE_OFF:
            raise Refused(f"mirrorevil: code {len(code):#x} B over the room {ME_CODE_END - ME_CODE_OFF:#x}")
        sites = [("cull", ME_CULL, ME_CULL_BEFORE, ME_CULL_AFTER),
                 ("plane", ME_PLANE_SITE, ME_PLANE_BEFORE,
                  b"\xe8" + struct.pack("<i", plane - (ME_PLANE_SITE + 5)) + b"\x90" * 8),
                 ("depth", sd.SITE_C, c_before, b"\xe8" + struct.pack("<i", wrap - (sd.SITE_C + 5)))]
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        no_reloc(rel, [(va, len(b)) for _, va, b, _ in sites] + [(code_va, ME_CODE_END - ME_CODE_OFF)], "mirrorevil")
        out = _put(data, crp + ME_CODE_OFF, b"\xcc" * len(code), code, "mirrorevil code room")
        for name, va, before, after in sites:
            out = _put(out, _v2f(p, va, len(before)), before, after, f"mirrorevil site {name} {va:#x}")
        return out
    except (SystemExit, ValueError, AssertionError, struct.error) as e:
        raise Refused(str(e)) from None


# 2.7 T17.c3 I9 glow (docs/aio/evidence/2.7/i9/glow/GLOW.md section 5 G1, G2; cookbook C0318): Evil Vince's edge-glow
# chain 0x436f30 (outline and the state-0xA ghost) drawn in the House o' Mirrors glass. Part of the mirrorevil
# component, its own chain step and compare row (unit mirrorglow). Three sites, full before-bytes; caves at
# .vcsfix+0x1E00 over 0xCC (hudflights' room lowered to +0x1DFF).
MG_CODE_OFF, MG_CODE_END = 0x1E00, 0x1F00           # .vcsfix mirrorglow room
MG_GLOW, MG_DRAW, MG_R = 0x436F30, 0x45F670, 0xB65538   # glow chain (thiscall, ret 0xc); quad draw; renderer pointer
MG_CALLS = (0x436E3C, 0x436E4B)                     # the two `call 0x436f30` in the list draw 0x436df0
MG_QUAD = 0x4377DE                                  # `call 0x45f670`, the chain's final additive quad (0x4376a0)
MG_SRC = """\
mg_w:
    call .Lw
.Lw:
    pop eax
    cmp byte ptr [eax + pw_FLAG], 0
    je .Lplain
    cmp dword ptr [ecx + 0x144], 0
    je .Lplain
    mov eax, dword ptr [eax + pw_R]
    push eax
    push dword ptr [eax + 0x254]
    mov dword ptr [eax + 0x254], 1
    push dword ptr [esp + 0x14]
    push dword ptr [esp + 0x14]
    push dword ptr [esp + 0x14]
    call ext_GLOW
    pop edx
    pop eax
    mov dword ptr [eax + 0x254], edx
    ret 0xc
.Lplain:
    jmp ext_GLOW
mg_d:
    push eax
    call .Ld
.Ld:
    pop eax
    cmp byte ptr [eax + pd_FLAG], 0
    je .Ldone
    mov eax, dword ptr [eax + pd_R]
    cmp dword ptr [eax + 0x254], 1
    jne .Ldone
    mov dword ptr [eax + 0x214], 0
    mov byte ptr [eax + 0x20c], 1
.Ldone:
    pop eax
    jmp ext_DRAW
"""


def mirrorglow_code(code_va):
    """(code, wrapper VA, depth cave VA) of MG_SRC assembled by the pinned clang at code_va. Wrapper W (from the two
    0x436f30 calls, ecx = node): [ME_FLAG] set and [ecx+0x144] != 0 (a composite character) -> save the renderer's
    cull [[MG_R]+0x254], set 1 (NONE), call 0x436f30 with its 3 args pushed again, restore, ret 0xc; else jmp 0x436f30.
    Depth cave D (from 0x4377de): [ME_FLAG] set and the cull is 1 (only W's path in a mirror pass, which runs at 2)
    -> ZENABLE off the game's way ([r+0x214] = 0, dirty byte [r+0x20c] = 1; 0x4377eb restores it), eax kept; then
    jmp 0x45f670. Ext targets and PIC operands as .set symbols (C0075): no relocation."""
    sets = [f".set ext_GLOW, cave + ({MG_GLOW - code_va})", f".set ext_DRAW, cave + ({MG_DRAW - code_va})",
            f".set pw_FLAG, cave + ({ME_FLAG - code_va}) - .Lw", f".set pw_R, cave + ({MG_R - code_va}) - .Lw",
            f".set pd_FLAG, cave + ({ME_FLAG - code_va}) - .Ld", f".set pd_R, cave + ({MG_R - code_va}) - .Ld"]
    code, syms = _clang_text(".intel_syntax noprefix\n.text\ncave:\n" + MG_SRC + "\n".join(sets) + "\n",
                             ("mg_w", "mg_d"), "mirrorglow")
    if syms.get("mg_w") != 0 or "mg_d" not in syms:
        raise Refused(f"mirrorglow: labels {syms}")
    return code, code_va, code_va + syms["mg_d"]


def adapt_mirrorglow(data, step):
    """2.7 T17.c3 I9 glow in the House o' Mirrors glass (GLOW.md G1, G2): the two `call 0x436f30` 0x436E3C
    `e8ef000000`, 0x436E4B `e8e0000000` -> E8 wrapper W; 0x4377DE `e88d7e0200` (call 0x45f670) -> E8 depth cave D.
    Code mirrorglow_code at .vcsfix+0x1E00 over 0xCC (room to +0x1EFF). No reloc in any site span or the room, none
    added; no section, no header change. Outside a mirror pass (flag 0) and for non-composite nodes: stock behaviour."""
    try:
        p = pe_info(data)
        base = struct.unpack_from("<I", data, p["opt"] + 28)[0]
        if base != IMAGE_BASE:
            raise Refused(f"ImageBase {base:#x}")
        secs = {s[0]: s for s in p["secs"]}
        if b".vcsfix" not in secs:
            raise Refused("mirrorglow: no .vcsfix section")
        _, cvs, cva, _, crp = secs[b".vcsfix"]
        if cvs < MG_CODE_END:
            raise Refused(f"mirrorglow: .vcsfix VirtualSize {cvs:#x} < {MG_CODE_END:#x}")
        code_va = base + cva + MG_CODE_OFF
        code, wrap, depth = mirrorglow_code(code_va)
        if len(code) > MG_CODE_END - MG_CODE_OFF:
            raise Refused(f"mirrorglow: code {len(code):#x} B over the room {MG_CODE_END - MG_CODE_OFF:#x}")
        rel32 = lambda va, to: b"\xe8" + struct.pack("<i", to - (va + 5))
        sites = [(f"glow call {va:#x}", va, rel32(va, MG_GLOW), rel32(va, wrap)) for va in MG_CALLS]
        sites.append((f"quad {MG_QUAD:#x}", MG_QUAD, rel32(MG_QUAD, MG_DRAW), rel32(MG_QUAD, depth)))
        lc = module("new patches/levelcamfov_patch.py")   # its struct-only base-reloc reader
        rel = lc.relocs(data, lc.PE(data))
        no_reloc(rel, [(va, len(b)) for _, va, b, _ in sites] + [(code_va, MG_CODE_END - MG_CODE_OFF)], "mirrorglow")
        out = _put(data, crp + MG_CODE_OFF, b"\xcc" * len(code), code, "mirrorglow code room")
        for name, va, before, after in sites:
            out = _put(out, _v2f(p, va, len(before)), before, after, f"mirrorglow site {name}")
        return out
    except (SystemExit, ValueError, AssertionError, struct.error) as e:
        raise Refused(str(e)) from None


# ---- PE helpers (struct only) ----

def pe_info(data):
    lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if data[lfanew:lfanew + 4] != b"PE\0\0":
        raise Refused("not a PE file")
    count, optsize = struct.unpack_from("<HxxxxxxxxxxxxH", data, lfanew + 6)
    opt = lfanew + 24
    table = opt + optsize
    secs = []
    for i in range(count):
        at = table + 40 * i
        name = data[at:at + 8].rstrip(b"\0")
        vs, va, rs, rp = struct.unpack_from("<IIII", data, at + 8)
        secs.append((name, vs, va, rs, rp))
    return {"lfanew": lfanew, "count": count, "optsize": optsize, "opt": opt, "table": table, "secs": secs,
            "size_of_headers": struct.unpack_from("<I", data, opt + 60)[0],
            "ndirs": struct.unpack_from("<I", data, opt + 92)[0]}


def free_slots(data):
    """Section-header slots free after the table: zero 40-byte blocks before SizeOfHeaders and the first raw data."""
    p = pe_info(data)
    limit = min([p["size_of_headers"]] + [rp for _, _, _, rs, rp in p["secs"] if rs])
    at, n = p["table"] + 40 * p["count"], 0
    while at + 40 <= limit and not any(data[at:at + 40]):
        at, n = at + 40, n + 1
    return n


def header_move(data, step=None):
    """NT headers + section table to right after the DOS header (0x40), as patch_walkout.py:141-176."""
    p = pe_info(data)
    for i in range(min(p["ndirs"], 16)):
        rva = struct.unpack_from("<I", data, p["opt"] + 96 + 8 * i)[0]
        if rva and rva < p["size_of_headers"]:
            raise Refused(f"data directory {i} lies in the headers")
    if len(data) != max(rp + rs for _, _, _, rs, rp in p["secs"]):
        raise Refused("data after the last section (overlay) is unsupported")
    if p["lfanew"] <= 0x40:
        raise Refused("headers already at 0x40")
    headers = 4 + 20 + p["optsize"] + 40 * p["count"]
    b = bytearray(data)
    block = bytes(b[p["lfanew"]:p["lfanew"] + headers])
    b[0x40:p["size_of_headers"]] = bytes(p["size_of_headers"] - 0x40)
    b[0x40:0x40 + headers] = block
    struct.pack_into("<I", b, 0x3C, 0x40)
    return bytes(b)


def _room_check(data, p):
    """(FileAlignment, SectionAlignment); Refused on an overlay or a file length off FileAlignment."""
    sa, fa = struct.unpack_from("<II", data, p["opt"] + 32)
    if len(data) != max(rp + rs for _, _, _, rs, rp in p["secs"]):
        raise Refused("data after the last section (overlay) is unsupported")
    if len(data) % fa:
        raise Refused(f"file length {len(data):#x} not FileAlignment {fa:#x} aligned")
    return fa, sa


def _align(n, a):
    return (n + a - 1) // a * a


def grow_last(data, name, raw_new, vs_new, fill=b"\xcc"):
    """data with the last section name (by header order and raw end) grown to raw_new raw / vs_new virtual bytes:
    fill appended at EOF, SizeOfImage raised. Refused on overlay, misalignment, a non-last section or a shrink."""
    p = pe_info(data)
    fa, sa = _room_check(data, p)
    hits = [i for i, s in enumerate(p["secs"]) if s[0] == name]
    if len(hits) != 1:
        raise Refused(f"{len(hits)} {name.decode()} sections")
    i = hits[0]
    _, vs, va, rs, rp = p["secs"][i]
    if i != p["count"] - 1 or rp + rs != len(data) or any(sva > va for _, _, sva, _, _ in p["secs"]):
        raise Refused(f"{name.decode()} is not the last section")
    if raw_new % fa:
        raise Refused(f"raw size {raw_new:#x} not FileAlignment {fa:#x} aligned")
    if raw_new <= rs or vs_new < vs or vs_new > raw_new:
        raise Refused(f"{name.decode()} raw {rs:#x}->{raw_new:#x}, VirtualSize {vs:#x}->{vs_new:#x}: shrink or VS > raw")
    b = bytearray(data) + fill * (raw_new - rs)
    at = p["table"] + 40 * i
    struct.pack_into("<I", b, at + 8, vs_new)
    struct.pack_into("<I", b, at + 16, raw_new)
    struct.pack_into("<I", b, p["opt"] + 56, _align(va + vs_new, sa))
    return bytes(b)


def append_section(data, name, flags, size, fill=b"\0"):
    """data with one new section name (flags, VirtualSize size) in the next free header slot, at the next aligned VA
    and at EOF. Refused on overlay, misalignment, no free slot, a duplicate or >8-byte name, or EXECUTE+WRITE."""
    p = pe_info(data)
    fa, sa = _room_check(data, p)
    if len(name) > 8:
        raise Refused(f"section name {name!r} longer than 8 bytes")
    if any(s[0] == name for s in p["secs"]):
        raise Refused(f"{name.decode()} already present")
    if flags & 0x20000000 and flags & 0x80000000:
        raise Refused(f"flags {flags:#x} are both EXECUTE and WRITE")
    if free_slots(data) < 1:
        raise Refused("no free section-header slot")
    va = max(_align(sva + vs, sa) for _, vs, sva, _, _ in p["secs"])
    rs = _align(size, fa)
    b = bytearray(data) + fill * rs
    at = p["table"] + 40 * p["count"]
    b[at:at + 40] = name.ljust(8, b"\0") + struct.pack("<IIII12xI", size, va, rs, len(data), flags)
    struct.pack_into("<H", b, p["lfanew"] + 6, p["count"] + 1)
    struct.pack_into("<I", b, p["opt"] + 56, _align(va + size, sa))
    return bytes(b)


def reserve_room_22(data):
    """Phase 2.2 exe room (docs/aio/EXE_LAYOUT.md): .vcsfix grown to 0x2000 (was 0x1000; 2.2 T22 hudmenu +0x1000..),
    then a 0x5000 .vrdata (R, initialized data), now at RVA 0x8C4000 (was 0x8C3000)."""
    return append_section(grow_last(data, b".vcsfix", 0x2000, 0x2000), b".vrdata", 0x40000040, 0x5000)


ADAPTERS = {"lightning": adapt_lightning, "vinceaudio": adapt_vinceaudio, "smokefix": adapt_smokefix,
            "lighthouse": adapt_lighthouse, "fogsort": adapt_fogsort, "lightglow": adapt_lightglow,
            "spooky": adapt_spooky, "nearplane": adapt_nearplane, "ultrawide": adapt_ultrawide,
            "charmainefix_narration": adapt_charmainefix_narration,
            "charmainefix_timing": adapt_charmainefix_timing, "cutscenewalk": adapt_cutscenewalk,
            "cutscenefix": adapt_cutscenefix, "liveaspect": adapt_liveaspect,
            "fullscreenfill": adapt_fullscreenfill, "levelcamfov": adapt_levelcamfov,
            "bumpercarshadow": adapt_bumpercarshadow, "spookydepth": adapt_spookydepth,
            "cutscenenear": adapt_cutscenenear, "respat": adapt_respat, "framecap": adapt_framecap,
            "crawdad": adapt_crawdad, "mausoleumfog": adapt_mausoleumfog, "hudedges": adapt_hudedges,
            "livesheart": adapt_livesheart, "focuspause": adapt_focuspause, "hudmenu": adapt_hudmenu, "hudflights": adapt_hudflights,
            "vibratedefault": adapt_vibratedefault, "mirrorevil": adapt_mirrorevil,
            "mirrorglow": adapt_mirrorglow, "header_move": header_move}


# ---- ownership ----

def changed(before, after):
    """Sorted file offsets where after differs from before; bytes past len(before) all count."""
    out, n, chunk = [], min(len(before), len(after)), 4096
    for c in range(0, n, chunk):
        if before[c:c + chunk] != after[c:c + chunk]:
            e = min(c + chunk, n)
            out.extend(i for i in range(c, e) if before[i] != after[i])
    out.extend(range(n, len(after)))
    return out


def build_offsets(data):
    """File offsets of the header fields and .reloc bytes the build owns, in image data."""
    p = pe_info(data)
    opt, own = p["opt"], set()
    for at, n in [(p["lfanew"] + 6, 2), (opt + 4, 4), (opt + 56, 4), (opt + 64, 4),
                  (opt + 96, 8 * min(p["ndirs"], 16))]:
        own.update(range(at, at + n))
    for name, _, _, rs, rp in p["secs"]:
        if name == b".reloc":
            own.update(range(rp, rp + rs))
    return own


def ranges(offsets):
    out = []
    for i in offsets:
        if out and out[-1][1] == i:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return out


def stage_name(index, step):
    sets = "".join(step.get("sets") or [])
    return f"{index:02d}-{step['component']}" + (f"-{sets}" if sets else "") + ".exe"


def compose(stock):
    """[(step, stage name, input bytes, output bytes)] for the chain on stock; Refused names the step."""
    steps = json.loads(CHAIN.read_text(encoding="utf-8"))
    if steps.get("schema") != SCHEMA:
        raise Refused(f"{CHAIN.name}: schema {steps.get('schema')}")
    done, data = [], stock

    def record(step, out):
        done.append((step, stage_name(len(done) + 1, step), data, out))
        return out

    for step in steps["steps"]:
        run =ADAPTERS[step["adapter"]]
        try:
            out = run(data, step)
        except Refused as first:
            # measure: does the step need more header slots than this image has?
            try:
                moved = header_move(data)
                trial = run(moved, step)
            except Refused:
                raise Refused(f"{step['component']} {step.get('sets') or ''}: {first}") from None
            need = pe_info(trial)["count"] - pe_info(data)["count"]
            if free_slots(data) >= need:
                raise Refused(f"{step['component']} {step.get('sets') or ''}: {first}") from None
            data = record({"component": "build", "adapter": "header_move",
                           "why": f"{step['component']} adds {need} section(s), {free_slots(data)} slot(s) free"},
                          moved)
            out = trial
        data = record(step, out)
    return done


def set_checksum(data):
    b = bytearray(data)
    pe = pefile.PE(data=bytes(b), fast_load=True)
    struct.pack_into("<I", b, pe.OPTIONAL_HEADER.get_field_absolute_offset("CheckSum"), pe.generate_checksum())
    pe.close()
    return bytes(b)


# ---- layout check (reads only) ----

IMAGE_BASE = 0x400000
FIRST_ADDED_VA = 0x87A000
ADDED = [  # (name, characteristics) in chain order
    (b".vlight", 0x60000020),   # VinceLightningfix/tools/patch_lightning.py:128
    (b".vacfix", 0x60000020),   # Xaudio2 rework/build/patchset/patchset.json:98 (vinceaudio spec)
    (b".vbeam", 0x60000020),    # VinceLighthouseFix/patchset.json:6-8
    (b".vfogz", 0x60000020),    # VinceFogSortFix/patchset.json:9-10
    (b".vfogd", 0xC0000040),    # VinceFogSortFix/patchset.json:62-64
    (b".vwide", 0x60000020),    # ultrawide/ultrawide_patch.py (1.4 T2)
    (b".vnrfix", 0x60000020),   # Charmainefix/tools/patch_narration.py:167-168
    (b".vwalk", 0x60000020),    # Cutscenewalk/tools/patch_walkout.py:173-174
    (b".vcsfix", 0x60000020),   # VinceParticuleoverload/tools/patch_cutscenefix.py:165-166
    (b".vrdata", 0x40000040),   # reserve_room_22 (respat, 2.2 T2; docs/aio/EXE_LAYOUT.md:44)
]


def _imports(data):
    """[(dll, [(name|ordinal, thunk address)])] as pefile parses them."""
    try:
        pe = pefile.PE(data=data, fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        out = [(e.dll, [(i.name if i.name else i.ordinal, i.address) for i in e.imports])
               for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
        pe.close()
        return out
    except pefile.PEFormatError as e:
        raise Refused(f"layout: imports do not parse: {e}") from None


def check_layout(stock, final, done):
    """The final image's layout dict; Refused on any departure from the expected layout."""
    def need(ok, what):
        if not ok:
            raise Refused(f"layout: {what}")

    moves = [s for s, _, _, _ in done if s["adapter"] == "header_move"]
    need(len(moves) == 1, f"{len(moves)} header_move stages")
    s, f = pe_info(stock), pe_info(final)
    need(f["lfanew"] == 0x40, f"e_lfanew {f['lfanew']:#x}")
    need(len(s["secs"]) == 7 and f["count"] == 7 + len(ADDED), f"section count {s['count']} -> {f['count']}")
    for i in range(7):
        need(final[f["table"] + 40 * i:f["table"] + 40 * i + 40] == stock[s["table"] + 40 * i:s["table"] + 40 * i + 40],
             f"stock section header {i} changed")
    flags = [struct.unpack_from("<I", final, f["table"] + 40 * i + 36)[0] for i in range(f["count"])]
    got = [(sec[0], flags[7 + i]) for i, sec in enumerate(f["secs"][7:])]
    need(got == ADDED, f"added sections {[(n.decode(), hex(c)) for n, c in got]}")
    va = FIRST_ADDED_VA
    for name, vs, sva, _, _ in f["secs"][7:]:
        need(sva == va, f"{name.decode()} at {sva:#x}, expected {va:#x}")
        va = (sva + vs + 0xFFF) & ~0xFFF
    size_of_image = struct.unpack_from("<I", final, f["opt"] + 56)[0]
    need(size_of_image == va, f"SizeOfImage {size_of_image:#x}, sections end {va:#x}")
    for d in (1, 12):
        need(final[f["opt"] + 96 + 8 * d:f["opt"] + 104 + 8 * d] == stock[s["opt"] + 96 + 8 * d:s["opt"] + 104 + 8 * d],
             f"data directory {d} changed")
    irva, isize = struct.unpack_from("<II", stock, s["opt"] + 104)
    ioff = next(rp + irva - sva for _, vs, sva, rs, rp in s["secs"] if sva <= irva < sva + max(vs, rs))
    need(final[ioff:ioff + isize] == stock[ioff:ioff + isize], "import descriptor bytes changed")
    need(_imports(final) == _imports(stock), "parsed imports differ from stock")
    need(not any(n in (b".vaudio", b".vstm") for n, *_ in f["secs"]), "a .vaudio/.vstm section is present")
    by = {n: (vs, sva, rs, rp) for n, vs, sva, rs, rp in f["secs"]}
    links = []
    for rel, spec_rel in (("VinceLighthouseFix/install_patch.py", "VinceLighthouseFix/patchset.json"),
                          ("VinceFogSortFix/install_patch.py", "VinceFogSortFix/patchset.json")):
        spec = load_json(spec_rel)
        name = spec["section"]["name"].encode()
        vs, sva, _, rp = by[name]
        placed = IMAGE_BASE + sva
        need(final[rp:rp + vs] == module(rel).payload_at(spec, placed), f"{name.decode()} payload != payload_at")
        if "data" in spec:
            dname = spec["data"]["name"].encode()
            need(by[dname][1] == sva + spec["data"]["rva_offset"], f"{dname.decode()} not at {name.decode()} + rva_offset")
        links.append({"section": name.decode(), "link_va": spec["section"]["link_va"], "placed_va": placed})
    first_raw = min(rp for _, _, _, rs, rp in f["secs"] if rs)
    return {"e_lfanew": f["lfanew"], "size_of_headers": f["size_of_headers"], "slots_used": f["count"],
            "slots_capacity": (min(f["size_of_headers"], first_raw) - f["table"]) // 40,
            "sections": [{"name": n.decode(), "va": sva, "vsize": vs, "raw_ptr": rp, "raw_size": rs, "flags": c}
                         for (n, vs, sva, rs, rp), c in zip(f["secs"], flags)],
            "links": links}


def build_exe(stock_dir, out_dir):
    stock_dir, out_dir = Path(stock_dir).resolve(), Path(out_dir).resolve()
    if out_dir == stock_dir or stock_dir in out_dir.parents:
        raise ValueError("--out must not lie inside the oracle")
    stock = (stock_dir / "Vince.exe").read_bytes()
    done = compose(stock)
    final = set_checksum(done[-1][3])
    layout = check_layout(stock, final, done)
    pin = json.loads(OPTIONS_CHAIN.read_text(encoding="utf-8"))["exe"]["base_sha256"]  # 2.3.1.1 T5; repin re-pins it
    if hashlib.sha256(final).hexdigest() != pin:
        raise Refused(f"composed exe sha256 {hashlib.sha256(final).hexdigest()[:16]} is not aio/options_chain.json "
                      f"exe.base_sha256 {pin[:16]} (a deliberate chain change: build.py repin)")
    stages = out_dir / "stages"
    stages.mkdir(parents=True, exist_ok=True)
    for f in stages.glob("[0-9][0-9]-*.exe"):
        f.unlink()
    build_own, steps = set(), []
    for step, name, before, after in done:
        diff = changed(before, after)
        if step["adapter"] == "header_move":
            mine, theirs = [], diff
        else:
            own = build_offsets(before) | build_offsets(after)
            mine = [i for i in diff if i not in own]
            theirs = [i for i in diff if i in own]
        build_own.update(theirs)
        (stages / name).write_bytes(after)
        steps.append({"component": step["component"], "sets": step.get("sets"), "stage": f"stages/{name}",
                      "sha256": hashlib.sha256(after).hexdigest(), "ranges": ranges(mine)})
        if step.get("unit"):   # 2.7 T17.c3: a step with its own compare row inside its component (mirrorglow)
            steps[-1]["unit"] = step["unit"]
    build_own.update(changed(done[-1][3], final))
    (out_dir / "Vince.exe").write_bytes(final)
    ownership = {"schema": SCHEMA, "oracle_sha256": hashlib.sha256(stock).hexdigest(),
                 "final_sha256": hashlib.sha256(final).hexdigest(), "steps": steps,
                 "build": ranges(sorted(build_own)), "layout": layout}
    (out_dir / "ownership.json").write_text(json.dumps(ownership, indent=1) + "\n", encoding="utf-8")
    return ownership


# ---- dll: the AIO core X3DAudio1_7.dll from the three 1.3 trees (aio/core/core.c) ----

CORE = HERE / "core"
CORE_PIN = HERE / "core_pin.json"  # 2.3.1.1 T5: the release core's sha256 (was test_build.py CORE_SHA256)


def core_pin():
    """The pinned sha256 of the release X3DAudio1_7.dll (aio/core_pin.json)."""
    return json.loads(CORE_PIN.read_text(encoding="utf-8"))["X3DAudio1_7.dll"]["sha256"]


_C = ["--target=i686-pc-windows-msvc", "-O2"]
_FREE = ["-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-mno-stack-arg-probe", "-Wall", "-Wextra"]
VA_FLAGS = _C + _FREE + ["-Werror"]  # "Xaudio2 rework/scripts/build.ps1":95; also core.c
# (tree, sources, its own builder's flags), each compiled with -DVINCE_AIO
DLL_TREES = [
    (ROOT / "VinceFix/release/github-1.3",
     ["dllmain.c", "common.c", "hooks.c", "audio.c", "settings.c", "present.c", "setup_info.c"],
     _C + _FREE),  # build.ps1:15
    (ROOT / "Xaudio2 rework/src/adapter", ["bridge_voice.c", "bridge_engine.c", "bridge_shadow.c", "loader.c"], VA_FLAGS),
    (ROOT / "VinceSteam/src", ["vincesteam.c"],
     _C + ["-msse2", "-fno-math-errno", "-fno-builtin", "-ffreestanding", "-fno-stack-protector",
           "-mno-stack-arg-probe", "-Wall", "-Wextra"]),  # build.sh:18-19
    (CORE, ["core.c", "halo.c", "lightdecay.c", "padart.c", "eyeglow.c", "crashcap.c", "fullscreen.c"], VA_FLAGS),  # halo.c: 1.6 T4; lightdecay.c: 2.5 T14
    # (+ lightdecay_blobs.c); padart.c: 2.5 T36.c2 (+ -DPADART_SLOT_CFA/-DPADART_SLOT_FOPEN from the composed exe);
    # eyeglow.c: 2.7 T16.c2 (no lamp glows in the All-Seeing Eye view); crashcap.c: 2.8 T20.c1 (the newest 3 crash dumps);
    # fullscreen.c: 2.8 T22.c6 (lower same-shape Fullscreen at the native size; checklist item 60)
]
THUNKS = ROOT / "VinceFix/release/github-1.3/thunks.s"
CORE_EXPORTS = {"X3DAudioCalculate": 1, "X3DAudioInitialize": 2}
COMPARE_EXPORTS = ("VinceCompareRequest", "VinceCompareFrame", "VinceCompareState", "VinceCompareInput",
                   "VinceCompareDraw", "VinceCompareOpens", "VinceCompareLive")  # 2.3 T13: added to CORE_EXPORTS in
# the compare variant only (compare.c, docs/aio/COMPARE.md "## Compare exports"); was () at T13.c1; Input and Draw: T14;
# Opens: T15.c1; Live (the vincefix probe): T15.c2
RIG_EXPORTS = ("VinceRigFrame", "VinceRigForeground")  # 2.3.2 T3: the rig variant only (rig.c), on top of CORE_EXPORTS + COMPARE_EXPORTS; T16: VinceRigForeground (a host)
# 2.3 T13: never allowed in the compare variant's import delta (docs/aio/COMPARE.md "## Host"); the rig variant may
# add only aio/core/rig-imports.txt's (2.3.2 T3)
FILE_WRITE_APIS = {"kernel32.dll!CreateFileW", "kernel32.dll!CreateFileA", "kernel32.dll!WriteFile",
                   "kernel32.dll!WritePrivateProfileStringW", "kernel32.dll!WritePrivateProfileStringA",
                   "kernel32.dll!MoveFileW", "kernel32.dll!DeleteFileW", "kernel32.dll!CopyFileW",
                   "kernel32.dll!MoveFileExW", "kernel32.dll!DeleteFileA", "kernel32.dll!CopyFileA",
                   "kernel32.dll!CreateDirectoryW", "kernel32.dll!CreateDirectoryA",
                   "kernel32.dll!SetEndOfFile"}  # 2.3.2 T3 (CORE-7): MoveFileExW .. SetEndOfFile added
LINK_TIMESTAMP = 1794960000  # 2.3.3 T7: 2026-11-18 00:00 UTC, the shipped DLLs' TimeDateStamp (was /Brepro's hash);
# VinceWaterFix/tools/build_native.py and aio/gate.py DLL_TIMESTAMP hold the same value
DLL_CHARS = {"DYNAMIC_BASE": 0x40, "NX_COMPAT": 0x100}
NO_SEH = 0x400


def llvm_version_lines(bin_dir):
    """First --version line of clang and lld-link in bin_dir."""
    out = []
    for tool in ("clang.exe", "lld-link.exe"):
        run = subprocess.run([str(bin_dir / tool), "--version"], capture_output=True, text=True)
        out.append((run.stdout.splitlines() or [""])[0])
    return out


def check_llvm(bin_dir):
    """ValueError unless clang and lld-link are the pinned LLVM (version and commit, aio/toolchain.py)."""
    tc = module("aio/toolchain.py")
    clang, lld = llvm_version_lines(bin_dir)
    for line, need in ((clang, f"clang version {tc.LLVM_VERSION} "), (lld, f"LLD {tc.LLVM_VERSION} ")):
        if need not in line or tc.LLVM_COMMIT not in line:
            raise ValueError(f"LLVM must be {tc.LLVM_VERSION} ({tc.LLVM_COMMIT}); {bin_dir} reports {line!r}")


def _tool(bin_dir, name, args, cwd=None):
    run = subprocess.run([str(bin_dir / name)] + [str(a) for a in args], capture_output=True, text=True, cwd=cwd)
    if run.returncode:
        raise Refused(f"{name} failed ({run.returncode}): {(run.stdout + run.stderr).strip()[-2000:]}")


def allowed_imports(name="imports-allowed.txt"):
    lines = (CORE / name).read_text(encoding="utf-8").splitlines()
    return sorted({ln.split("#", 1)[0].strip() for ln in lines} - {""})


def check_core(data, compare=False, rig=False):
    """Refused unless data is a PE32 DLL with exactly the core's exports, imports-allowed.txt's imports and the flags.
    compare (2.3 T13, the comparison variant): exports CORE_EXPORTS + COMPARE_EXPORTS, imports exactly
    imports-allowed.txt + compare-imports.txt (T13.c2; a subset at T13.c1), no file-write API among the imports outside
    imports-allowed.txt. rig (2.3.2 T3, the rig variant, implies compare): exports + RIG_EXPORTS, imports exactly
    imports-allowed.txt + compare-imports.txt + rig-imports.txt; a file-write API outside imports-allowed.txt only from
    rig-imports.txt (compare-imports.txt still holds none)."""
    compare = compare or rig
    pe = pefile.PE(data=data)

    def need(ok, what):
        if not ok:
            raise Refused("core DLL: " + what)

    need(pe.FILE_HEADER.Machine == 0x14C and pe.FILE_HEADER.Characteristics & 0x2000 and
         pe.OPTIONAL_HEADER.Magic == 0x10B, "not a PE32 x86 DLL")
    chars = pe.OPTIONAL_HEADER.DllCharacteristics
    for name, bit in DLL_CHARS.items():
        need(chars & bit, f"DllCharacteristics {chars:#x} lacks {name}")
    seh_table = bool(getattr(pe, "DIRECTORY_ENTRY_LOAD_CONFIG", None) and
                     getattr(pe.DIRECTORY_ENTRY_LOAD_CONFIG.struct, "SEHandlerTable", 0))
    need(chars & NO_SEH or seh_table, f"DllCharacteristics {chars:#x}: no NO_SEH and no SEHandlerTable")
    exp = getattr(pe, "DIRECTORY_ENTRY_EXPORT", None)
    got = {s.name.decode(): s.ordinal for s in exp.symbols} if exp else {}
    if compare:
        need(set(got) == set(CORE_EXPORTS) | set(COMPARE_EXPORTS) | (set(RIG_EXPORTS) if rig else set()) and
             all(got[k] == v for k, v in CORE_EXPORTS.items()), f"{'rig' if rig else 'compare'} variant exports {got}")
    else:
        need(got == CORE_EXPORTS, f"exports {got}")
    need(all(s.forwarder is None for s in exp.symbols), "an export is a forwarder")
    need(not hasattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT"), "delay-load imports")
    imports = []
    for d in pe.DIRECTORY_ENTRY_IMPORT:
        for i in d.imports:
            need(i.name is not None, f"{d.dll.decode()} import by ordinal")
            imports.append(f"{d.dll.decode().lower()}!{i.name.decode()}")
    want = allowed_imports()
    if compare:
        extra = allowed_imports("compare-imports.txt")
        need(not FILE_WRITE_APIS & set(extra), "compare-imports.txt lists a file-write API")
        rig_extra = set(allowed_imports("rig-imports.txt")) if rig else set()
        delta = set(imports) - set(want) - rig_extra
        need(not delta & FILE_WRITE_APIS, f"compare variant adds a file-write import: {sorted(delta & FILE_WRITE_APIS)}")
        full = set(want) | set(extra) | rig_extra
        need(sorted(imports) == sorted(full), f"compare variant imports differ from imports-allowed.txt + "
             f"compare-imports.txt{' + rig-imports.txt' if rig else ''}: extra {sorted(set(imports) - full)}, missing "
             f"{sorted(full - set(imports))}")
    else:
        need(sorted(imports) == want, f"imports differ from aio/core/imports-allowed.txt: extra "
             f"{sorted(set(imports) - set(want))}, missing {sorted(set(want) - set(imports))}")
    for p in (str(ROOT), str(ROOT).replace("\\", "/")):
        need(p.encode() not in data and p.encode("utf-16-le") not in data, f"holds the path {p}")
    return chars


LIGHTDECAY = "aio/lightdecay.py"   # 2.5 T14: the light PS variant A (cookbook C0247)
_lightdecay = {}   # (input exe sha256s) -> lightdecay_table (fxc compiles once per process)


def lightdecay_exes(out_dir=None):
    """(composed, {frozenset(options): final exe}) for the light decay blobs (2.5 T14): the composed Vince.exe of
    `build.py exe`, found by its pin (options_chain.json copy variant sha256) in out_dir, OUT, then build/aio; the exe
    variants are made from it in memory (variant_exes), each checked against its pin. Refused when none is current."""
    variants = json.loads(OPTIONS_CHAIN.read_text(encoding="utf-8"))["exe"]["variants"]
    pin = next(v["sha256"] for v in variants if v["fn"] == "copy")
    for d in dict.fromkeys(Path(x).resolve() for x in (out_dir, OUT, ROOT / "build" / "aio") if x is not None):
        f = d / "Vince.exe"
        if f.is_file() and hashlib.sha256(data := f.read_bytes()).hexdigest() == pin:
            composed = data
            break
    else:
        raise Refused(f"dll: needs the composed Vince.exe (sha256 {pin[:16]}, `build.py exe`) in --out, {OUT} or "
                      f"build/aio (aio/lightdecay.py builds the light PS blobs from it)")
    exes = {}
    for v, name, _, final in variant_exes(composed, variants):
        if hashlib.sha256(final).hexdigest() != v["sha256"]:
            raise Refused(f"dll: exe variant {name} is not its options_chain.json pin")
        exes[frozenset(v["options"])] = final
    return composed, exes


def lightdecay_table(composed, exes):
    """{sha256 hex of an exe's light PS blob: (PS table index, variant A DXBC)}: lightdecay.by_sha over exes, stock =
    the composed exe (its four slots keep the game's SPDB); cached per composed exe."""
    key = tuple(sorted(hashlib.sha256(x).hexdigest() for x in [composed, *exes.values()]))
    if key not in _lightdecay:
        ld = module(LIGHTDECAY)
        _lightdecay[key] = {h: (ld.SLOTS[off][0], code)
                            for h, (off, code) in sorted(ld.by_sha(list(exes.values()), composed).items())}
    return _lightdecay[key]


def lightb_table(composed, exes):
    """{dev unit: {(kind, index): DXBC}} (2.5 T14.c3; T39.c1 two rows; compare/rig builds only): lightb = lightdecay.build_b
    (variant B, per pixel), lightbv = lightdecay.build_bv (variant BV, per vertex; lightb's before T39.c1), each of every
    exe variant, stock = the composed exe; Refused unless all agree. Cached with lightdecay_table's key."""
    key = ("b",) + tuple(sorted(hashlib.sha256(x).hexdigest() for x in [composed, *exes.values()]))
    if key not in _lightdecay:
        ld = module(LIGHTDECAY)
        out = {}
        for unit, build in (("lightb", ld.build_b), ("lightbv", ld.build_bv)):
            tables = [build(x, composed) for x in exes.values()]
            if any(t != tables[0] for t in tables):
                raise Refused(f"compare: lightdecay.{build.__name__} differs between exe variants")
            out[unit] = tables[0]
        _lightdecay[key] = out
    return _lightdecay[key]


def lightdecay_source(table):
    """The generated C source of lightdecay.c's blobs (build_dll's scratch dir; never committed)."""
    lines = ["/* Generated by aio/build.py dll (2.5 T14) from aio/lightdecay.py by_sha; never edited. */",
             "typedef unsigned int u32; typedef unsigned char u8;",
             "typedef struct { u8 sha[32]; u32 index, len; const u8 *code; } LightBlob;"]
    for n, (h, (index, code)) in enumerate(sorted(table.items())):
        lines.append(f"__attribute__((aligned(16))) static const u8 ld{n}[] = {{")
        for i in range(0, len(code), 32):
            lines.append("    " + ",".join(str(b) for b in code[i:i + 32]) + ",")
        lines.append("};")
    lines.append("const LightBlob lightdecay_blobs[] = {")
    for n, (h, (index, code)) in enumerate(sorted(table.items())):
        lines.append("    {{" + ",".join(str(b) for b in bytes.fromhex(h)) + f"}}, {index}u, {len(code)}u, ld{n}}},")
    lines += ["};", f"const u32 lightdecay_nblobs = {len(table)}u;", ""]
    return "\n".join(lines)


def build_dll(out_dir, compare=False, rig=False):
    """Compile, link and check the core; write <out_dir>/X3DAudio1_7.dll and VinceAIO.ini. (sha256, DllCharacteristics).
    compare (2.3 T13): False = the release core, unchanged; else the compare table's bytes: the core tree gets
    -DVINCE_COMPARE and compiles compare.c and the table as a generated source (compare_table.c in the scratch dir);
    the VinceFix, VinceAudio and VinceSteam trees are compiled as for release; checked by check_core(compare=True).
    rig (2.3.2 T3; needs compare): the core tree also gets -DVINCE_RIG and compiles rig.c; check_core(rig=True); the
    VinceSteam tree also gets -DVINCE_RIG (2.3.2 T8). Every variant: the core tree also compiles lightdecay_blobs.c,
    generated from lightdecay_exes(out_dir) (2.5 T14: needs `build.py exe` first), and padart.c gets the composed exe's
    CreateFileA and fopen import slot RVAs (compare_hook_slots) as -DPADART_SLOT_CFA/-DPADART_SLOT_FOPEN (2.5 T36.c2)."""
    if rig and not compare:
        raise ValueError("build_dll: rig needs the compare table")
    tc = module("aio/toolchain.py")
    bin_dir = tc.LLVM_BIN
    check_llvm(bin_dir)
    composed, exes = lightdecay_exes(out_dir)
    blobs = lightdecay_source(lightdecay_table(composed, exes))   # 2.5 T14
    slot_cfa, slot_fopen = compare_hook_slots(composed)   # 2.5 T36.c2: padart.c's slots, as compare's (C0112)
    padart = [f"-DPADART_SLOT_CFA={slot_cfa:#x}u", f"-DPADART_SLOT_FOPEN={slot_fopen:#x}u"]
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="dll-", dir=SCRATCH))
    try:
        libs = []
        for dll in ("kernel32", "user32", "ole32"):
            libs.append(work / f"{dll}.lib")
            _tool(bin_dir, "llvm-dlltool.exe", ["-m", "i386", "-k", "-d", CORE / f"{dll}.def", "-l", libs[-1]])
        objs = []
        (work / "lightdecay_blobs.c").write_text(blobs, encoding="ascii", newline="\n")
        if compare:
            (work / "compare_table.c").write_text(compare_table_source(compare), encoding="ascii", newline="\n")
        for n, (tree, sources, flags) in enumerate(DLL_TREES):
            extra = (["-DVINCE_COMPARE"] + (["-DVINCE_RIG"] if rig else [])) if compare and tree == CORE else []
            # 2.3.2 T8: the rig variant's vincesteam.c also gets -DVINCE_RIG (its shimmer counters for rig.c)
            rig_vs = ["-DVINCE_RIG"] if rig and tree == ROOT / "VinceSteam/src" else []
            ld = [work / "lightdecay_blobs.c"] if tree == CORE else []   # 2.5 T14
            pa = padart if tree == CORE else []   # 2.5 T36.c2
            for src in sources + ld + (["compare.c"] + (["rig.c"] if rig else []) + [work / "compare_table.c"] if extra else []):
                objs.append(work / f"{n}-{Path(src).stem}.obj")
                _tool(bin_dir, "clang.exe", flags + extra + rig_vs + pa + ["-DVINCE_AIO", "-c", src, "-o", objs[-1]],
                      cwd=tree)
        objs.append(work / "thunks.obj")
        _tool(bin_dir, "clang.exe", ["--target=i686-pc-windows-msvc", "-c", THUNKS, "-o", objs[-1]])
        objs.append(work / "version.res")  # 2.3.3 T7: VERSIONINFO (aio/core/version.rc), llvm-rc from LLVM_BIN
        _tool(bin_dir, "llvm-rc.exe", ["-no-preprocess", "/fo", objs[-1], CORE / "version.rc"])
        dll = work / "X3DAudio1_7.dll"
        # 2.3.3 T7: /timestamp:LINK_TIMESTAMP + /release (PE CheckSum) replace /Brepro
        _tool(bin_dir, "lld-link.exe", ["/dll", "/nodefaultlib", "/entry:DllMain", "/machine:x86", "/subsystem:windows",
                                        f"/timestamp:{LINK_TIMESTAMP}", "/release", f"/def:{CORE / 'exports.def'}",
                                        f"/out:{dll}"] + objs + libs)
        data = dll.read_bytes()
        chars = check_core(data, compare=bool(compare), rig=rig)
        if not compare and hashlib.sha256(data).hexdigest() != core_pin():  # 2.3.1.1 T5
            raise Refused(f"core DLL sha256 {hashlib.sha256(data).hexdigest()} is not aio/core_pin.json's "
                          f"{core_pin()[:16]}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "X3DAudio1_7.dll").write_bytes(data)
    (out_dir / "VinceAIO.ini").write_bytes((CORE / "VinceAIO.ini").read_bytes())
    return hashlib.sha256(data).hexdigest(), chars


WATER_NATIVE = "VinceWaterFix/tools/build_native.py"
WATER_NOTICES = "VinceWaterFix/third_party/minhook/LICENSE.txt"  # as VinceWaterFix/tools/package_aio.py:41-49


def build_water(out_dir=None, compare=False):
    """Build the water d3d11.dll with build_native.build() (pinned LLVM, scratch under SCRATCH, removed after) and
    assert data_chain.json "water" sha256. {name: bytes} of d3d11.dll and VinceWaterFix.NOTICES.txt; written to
    out_dir when given. compare (2.3 T15.c3, build_compare only): the compare variant (VINCE_WATER_COMPARE, one more
    export VinceWaterCompare), not the pinned DLL, so no pin check."""
    pin = json.loads(DATA_CHAIN.read_text(encoding="utf-8"))["water"]
    bin_dir = module("aio/toolchain.py").LLVM_BIN
    check_llvm(bin_dir)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="water-", dir=SCRATCH))
    try:
        data = module(WATER_NATIVE).build(work, bin_dir, compare=compare)
    except subprocess.CalledProcessError as e:
        raise Refused(f"water: {Path(str(e.cmd[0])).name} failed ({e.returncode})")
    except (ValueError, RuntimeError) as e:  # require_toolchain / require_headers (2.3.1.1 T7)
        raise Refused(f"water: {e}") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    got = hashlib.sha256(data).hexdigest()
    if not compare and got != pin["sha256"]:
        raise Refused(f"water d3d11.dll sha256 {got[:16]} is not the pinned {pin['sha256'][:16]} ({pin['reference']})")
    files = {"d3d11.dll": data, "VinceWaterFix.NOTICES.txt": (ROOT / WATER_NOTICES).read_bytes()}
    if out_dir is not None:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        for name, b in files.items():
            (Path(out_dir) / name).write_bytes(b)
    return files


DATA_CHAIN = HERE / "data_chain.json"
HOT = "aio/hot.py"  # parse / Archive.payload: every read bounds-checked, duplicates refused (2.3.1.1 T8, DATA-5)


def hot_table(data):
    """hot.Archive of a PC HOT archive (entries in table order); ValueError on a malformed one."""
    hot = module(HOT)
    try:
        return hot.parse(data)
    except hot.Refused as e:
        raise ValueError(f"HOT archive: {e}") from None


def changed_entries(old, new, depth=0):
    """{nested name: sha256} of the decompressed entries that differ; refuses a changed table (names, order, packing).
    A size may change only with the content, so it shows as a changed (pinned) entry (pupilfix's .anim grows)."""
    a, b = hot_table(old), hot_table(new)
    if [(e.name, bool(e.packed)) for e in a.entries] != [(e.name, bool(e.packed)) for e in b.entries]:
        raise Refused("entry table differs from the input's (names, order, packing)")
    out = {}
    for e in a.entries:
        name = e.name
        try:
            x, y = a.payload(name), b.payload(name)
        except module(HOT).Refused as err:  # bad zlib stream or size
            raise ValueError(f"{name}: {err}") from None
        if x == y:
            continue
        if depth < 2 and x[:4] == y[:4] == b"HOT ":
            out.update({f"{name}/{k}": v for k, v in changed_entries(x, y, depth + 1).items()})
        else:
            out[name] = hashlib.sha256(y).hexdigest()
    return out


def data_rel(rel):
    p = Path(rel)
    if p.is_absolute() or p.drive or ".." in p.parts or not p.parts:
        raise ValueError(f"data_chain.json: path {rel!r} is not relative")
    return p


def run_step(step, data, stock_dir):
    """One data step (aio/data_chain.json or aio/options_chain.json) on its input bytes in memory:
    (output, input sha256, output sha256, changed entries or None, pin text); Refused on any pin miss (ours, the
    chain's ours_zlib, entries, report).
    fn(input, *extra, *args) -> (bytes|None, report), or with "named": fn(input path, input) -> bytes."""
    comp, rel, zv = step["component"], step["input"], zlib.ZLIB_RUNTIME_VERSION
    in_sha = hashlib.sha256(data).hexdigest()
    if in_sha != step["input_sha256"]:
        raise Refused(f"{comp} {rel}: input sha256 {in_sha[:16]} is not the pinned {step['input_sha256'][:16]}")
    report = {}
    if step["fn"] == "copy":
        new = data
    else:
        path, name = step["fn"].rsplit(":", 1)
        try:
            if step.get("named"):
                new = getattr(module(path), name)(rel, data)
            else:
                extra = [(stock_dir / data_rel(x)).read_bytes() for x in step.get("extra", [])]
                result = getattr(module(path), name)(data, *extra, *step.get("args", []))
                new, report = result[0], result[1] if isinstance(result[1], dict) else {}
        except Exception as e:  # a component's own Refused (each loads its own hot.py, so match by name; 2.3.1.1 T7)
            if not any(c.__name__ == "Refused" for c in type(e).__mro__):
                raise
            raise Refused(f"{comp} {rel}: {e}") from None
        if new is None:
            raise Refused(f"{comp} {rel}: the step changed nothing ({report.get('state')})")
    pin, out_sha = step["pin"], hashlib.sha256(new).hexdigest()
    for k, v in pin.get("report", {}).items():
        if report.get(k) != v:
            raise Refused(f"{comp} {rel}: report {k} = {report.get(k)!r}, pinned {v!r} ({pin['reference']})")
    entries = changed_entries(data, new) if new[:4] == b"HOT " else None
    if "entries" in pin and entries != pin["entries"]:
        raise Refused(f"{comp} {rel}: changed entries {entries} are not the pinned {pin['entries']}")
    # whole-file pin on our own bytes under our zlib (2.3.1.1 T8, DATA-3); sha256 is the reference note only
    if "ours" not in pin:
        raise Refused(f"{comp} {rel}: pin has no ours sha256")
    if out_sha != pin["ours"]:
        raise Refused(f"{comp} {rel}: output sha256 {out_sha} is not the pinned ours {pin['ours']}")
    chain = OPTIONS_CHAIN if "options" in step else DATA_CHAIN  # options steps always carry options, data steps never
    want_zv = json.loads(chain.read_text(encoding="utf-8")).get("ours_zlib")
    if zv != want_zv:
        raise Refused(f"{comp} {rel}: zlib runtime {zv} is not {chain.name} ours_zlib {want_zv}")
    if "sha256" not in pin:
        ref = "no reference sha256"
    elif pin["sha256"] == out_sha:
        ref = "= reference"
    else:
        ref = f"reference {pin['sha256'][:8]} differs (reference zlib {pin.get('zlib', 'unrecorded')})"
    result = (f"whole-file ours {out_sha[:8]} (zlib {zv}); {ref}"
              + (f"; entries {len(entries)}" if "entries" in pin else "")
              + "".join(f"; {k}" for k in sorted(pin.get("report", {}))))
    return new, in_sha, out_sha, entries, result


def drop_unheld(out_dir, comps, held):
    """Remove <out>/held/<comp>/ left by an earlier build for each of comps no longer release_held (1.7 T3), and
    <out>/held/ when that leaves it empty."""
    for comp in sorted(set(comps)):
        if held.get(comp) is False and (out_dir / "held" / comp).exists():  # exe variants carry "exe_chain"
            shutil.rmtree(out_dir / "held" / comp)
    if (out_dir / "held").is_dir() and not any((out_dir / "held").iterdir()):
        (out_dir / "held").rmdir()


def build_data(stock_dir, out_dir):
    """Run aio/data_chain.json on the oracle's bytes in memory, assert every pin, then write the outputs and
    ownership-data.json (nothing is written when a step refuses). A step with "over": <component> (2.7 T8) runs on
    that earlier step's output of the same path; its record replaces the earlier one (input_from = that component,
    changed_entries = both, disjoint or refused)."""
    stock_dir, out_dir = Path(stock_dir).resolve(), Path(out_dir).resolve()
    if out_dir == stock_dir or stock_dir in out_dir.parents:
        raise ValueError("--out must not lie inside the oracle")
    chain = json.loads(DATA_CHAIN.read_text(encoding="utf-8"))
    if chain.get("schema") != SCHEMA:
        raise ValueError("data_chain.json: schema")
    held = {c["id"]: bool(c["release_held"]) for c in load_json("aio/components.json")["components"]}
    zv = zlib.ZLIB_RUNTIME_VERSION
    files, records = {}, []
    for step in chain["steps"]:
        comp, rel = step["component"], step["input"]
        if comp not in held:
            raise ValueError(f"data_chain.json: unknown component {comp}")
        dest = (Path("held", comp) if held[comp] else Path()) / data_rel(step["output"])
        base = None
        if "over" in step:  # 2.7 T8: layered on an earlier step's output of the same file; one record per output
            base = next((r for r in records if r["component"] == step["over"] and r["output"] == dest.as_posix()
                         and data_rel(rel) == data_rel(step["output"])), None)
            if base is None:
                raise ValueError(f"data_chain.json: {comp} {rel}: no earlier {step['over']} output to build over")
            data = files[dest.as_posix()]
        else:
            if dest.as_posix() in files:
                raise ValueError(f"data_chain.json: two steps write {dest.as_posix()}")
            src = (ROOT if step.get("from") == "repo" else stock_dir) / data_rel(rel)
            data = src.read_bytes()
        new, in_sha, out_sha, entries, result = run_step(step, data, stock_dir)
        files[dest.as_posix()] = new
        if base is not None:
            if entries is None or base["changed_entries"] is None or set(entries) & set(base["changed_entries"]):
                raise ValueError(f"data_chain.json: {comp} {rel}: changed entries overlap {step['over']}'s")
            records.remove(base)
            records.append(dict(base, component=comp, input_from=step["over"], input_sha256=in_sha,
                                output_sha256=out_sha, changed_entries=sorted(base["changed_entries"] + list(entries)),
                                pin=f"{base['pin']}; over it {comp}: {result}"))
            continue
        records.append({"component": comp, "input": rel, "input_from": step.get("from", "stock"),
                        "input_sha256": in_sha, "output": dest.as_posix(), "output_sha256": out_sha,
                        "changed_entries": sorted(entries) if entries is not None else None,
                        "held": held[comp], "pin": result})
    water, wpin = build_water(), chain["water"]
    for name, new in water.items():
        dest = (Path("held", "water") if held["water"] else Path()) / name
        if dest.as_posix() in files:
            raise ValueError(f"data_chain.json: a step writes the water output {dest.as_posix()}")
        files[dest.as_posix()] = new
        src = WATER_NATIVE if name == "d3d11.dll" else WATER_NOTICES
        records.append({"component": "water", "input": src, "input_from": "repo",
                        "input_sha256": hashlib.sha256((ROOT / src).read_bytes()).hexdigest(),
                        "output": dest.as_posix(), "output_sha256": hashlib.sha256(new).hexdigest(),
                        "changed_entries": None, "held": held["water"],
                        "pin": (f"whole-file {wpin['sha256'][:8]} ({wpin['reference']})" if name == "d3d11.dll"
                                else f"copy of {WATER_NOTICES}")})
    drop_unheld(out_dir, [s["component"] for s in chain["steps"]] + ["water"], held)
    for rel, new in sorted(files.items()):
        (out_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (out_dir / rel).write_bytes(new)
    own = {"schema": SCHEMA, "zlib_runtime_version": zv, "outputs": sorted(records, key=lambda r: r["output"])}
    (out_dir / "ownership-data.json").write_text(json.dumps(own, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return own


OPTIONS_CHAIN = HERE / "options_chain.json"
OPTIONS = ("voodoopowerfix", "firebug", "retexture", "mausoleumfog", "controller")  # set names and file order (new ones last)


def option_set(opts):
    """Canonical [ids] and set name ("none" or ids joined by + in OPTIONS order) of an option list."""
    if len(set(opts)) != len(opts) or not set(opts) <= set(OPTIONS):
        raise ValueError(f"options_chain.json: option set {opts}")
    ids = [o for o in OPTIONS if o in opts]
    return ids, "+".join(ids) or "none"


def pin_ranges(spec, comps):
    """The range pins named by "<component>.<key>[.<key>...][:<range name>]" in aio/components.json."""
    path, _, only = spec.partition(":")
    comp, *keys = path.split(".")
    node = comps[comp]["pins"]
    for k in keys:
        node = node[k]
    got = [r for r in node if not only or r["name"] == only]
    if not got:
        raise ValueError(f"options_chain.json: no range pin {spec}")
    return got


def composed_exe(stock):
    """The composed exe: compose + CheckSum + check_layout as build_exe (in memory)."""
    done = compose(stock)
    composed = set_checksum(done[-1][3])
    check_layout(stock, composed, done)
    return composed


def variant_exes(composed, variants):
    """Yield (variant, set name, fn output, final after CheckSum) per options_chain.json exe variant (copy = composed)."""
    for v in variants:
        name = option_set(v["options"])[1]
        if v["fn"] == "copy":
            applied = composed
        else:
            path, fn = v["fn"].rsplit(":", 1)
            try:
                applied = getattr(module(path), fn)(composed, *v.get("args", []))
            except ValueError as e:
                raise Refused(f"exe {name}: {e}") from None
        yield v, name, applied, set_checksum(applied)


def option_exes(stock, exe, comps):
    """[(variant, final bytes, pin text)]: compose + CheckSum + check_layout as build_exe, then each variant's fn on
    the composed exe; Refused unless the base, apply, final and range pins (aio/components.json) all hold."""
    composed = composed_exe(stock)
    base = hashlib.sha256(composed).hexdigest()
    if base != exe["base_sha256"]:
        raise Refused(f"composed exe sha256 {base[:16]} is not the pinned {exe['base_sha256'][:16]}")
    out = []
    for v, name, applied, final in variant_exes(composed, exe["variants"]):
        got = hashlib.sha256(applied).hexdigest()
        if got != v["apply_sha256"]:
            raise Refused(f"exe {name}: applied sha256 {got[:16]} is not the pinned {v['apply_sha256'][:16]}")
        got = hashlib.sha256(final).hexdigest()
        if got != v["sha256"]:
            raise Refused(f"exe {name}: sha256 {got[:16]} is not the pinned {v['sha256'][:16]}")
        names = []
        for spec in v.get("ranges", []):
            for r in pin_ranges(spec, comps):
                off = int(r["offset"], 16)
                if hashlib.sha256(final[off:off + r["size"]]).hexdigest() != r["sha256"]:
                    raise Refused(f"exe {name}: range {r['name']} is not the pin {spec}")
                names.append(r["name"])
        for spec in v.get("unchanged", []):
            for r in pin_ranges(spec, comps):
                off = int(r["offset"], 16)
                if final[off:off + r["size"]] != composed[off:off + r["size"]]:
                    raise Refused(f"exe {name}: range {r['name']} differs from the composed exe")
                names.append(r["name"] + "=composed")
        out.append((v, final, f"whole-file {got[:8]}" + (f"; ranges {', '.join(names)}" if names else "")))
    return out


def run_new(step):
    """An options_chain.json "new" step (2.5 T11): a file the game does not have, built from source by
    fn(work, LLVM bin, *args) -> bytes (work a scratch dir under SCRATCH, removed after; pinned LLVM, check_llvm).
    (output, output sha256, pin text); Refused unless the output sha256 = pin ours."""
    comp, game = step["component"], step["output"]
    bin_dir = module("aio/toolchain.py").LLVM_BIN
    check_llvm(bin_dir)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="new-", dir=SCRATCH))
    path, name = step["fn"].rsplit(":", 1)
    try:
        new = getattr(module(path), name)(work, bin_dir, *step.get("args", []))
    except subprocess.CalledProcessError as e:
        raise Refused(f"{comp} {game}: {Path(str(e.cmd[0])).name} failed ({e.returncode})") from None
    except (ValueError, RuntimeError) as e:  # require_toolchain / require_headers / pinned sources
        raise Refused(f"{comp} {game}: {e}") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    out_sha = hashlib.sha256(new).hexdigest()
    if out_sha != step["pin"]["ours"]:
        raise Refused(f"{comp} {game}: output sha256 {out_sha} is not the pinned ours {step['pin']['ours']}")
    return new, out_sha, f"whole-file ours {out_sha[:8]} (new file, built from source)"


def option_data(steps, stock_dir, held):
    """Run the options_chain.json data steps in memory: ({(set name, game path): bytes}, [record]). Input: stock,
    the "over" set's output on the same path, or the always-on bytes when the path is an aio/data_chain.json output
    (that step run in memory, C0042 layering); Refused on any pin miss."""
    always = {}
    for s in json.loads(DATA_CHAIN.read_text(encoding="utf-8"))["steps"]:
        always.setdefault(data_rel(s["output"]).as_posix(), s)
    built, records = {}, []
    for step in steps:
        comp = step["component"]
        rel = data_rel(step["output"] if step.get("new") else step["input"]).as_posix()
        if comp not in held:
            raise ValueError(f"options_chain.json: unknown component {comp}")
        ids, name = option_set(step["options"])
        if not ids:
            raise ValueError(f"options_chain.json: {comp} {rel}: a data step needs options")
        if step.get("new"):  # 2.5 T11: no input; a game path stock lacks and no data_chain step writes
            if rel in always or (stock_dir / rel).exists() or "over" in step or "input" in step:
                raise ValueError(f"options_chain.json: {comp} {rel}: a new step's path must be absent from stock "
                                 f"and data_chain, with no input or over")
            new, out_sha, result = run_new(step)
            in_sha, entries, frm = None, None, "new"
        elif "over" in step:
            key = (option_set(step["over"])[1], rel)
            if key not in built:
                raise ValueError(f"options_chain.json: {comp} {rel}: no earlier {key[0]} output to build over")
            data, frm = built[key], key[0]
        elif rel in always:
            a = always[rel]
            src = (ROOT if a.get("from") == "repo" else stock_dir) / data_rel(a["input"])
            data, frm = run_step(a, src.read_bytes(), stock_dir)[0], "always-on"
        else:
            data, frm = (stock_dir / rel).read_bytes(), "stock"
        if not step.get("new"):
            new, in_sha, out_sha, entries, result = run_step(step, data, stock_dir)
        game = data_rel(step["output"]).as_posix()
        if (name, game) in built:
            raise ValueError(f"options_chain.json: two {name} steps write {game}")
        built[(name, game)] = new
        dest = (Path("held", comp) if held[comp] else Path("options", name)) / game
        records.append({"output": dest.as_posix(), "game_path": game, "sha256": out_sha, "options": ids,
                        "component": comp, "input": None if step.get("new") else rel, "input_from": frm,
                        "input_sha256": in_sha,
                        "changed_entries": sorted(entries) if entries is not None else None,
                        "held": held[comp], "pin": result})
    return built, records


def build_options(stock_dir, out_dir):
    """Build every option file of aio/options_chain.json in memory and assert every pin, then replace <out>/options/,
    write held files under <out>/held/<component>/ and <out>/ownership-options.json (nothing when anything refuses)."""
    stock_dir, out_dir = Path(stock_dir).resolve(), Path(out_dir).resolve()
    if out_dir == stock_dir or stock_dir in out_dir.parents:
        raise ValueError("--out must not lie inside the oracle")
    chain = json.loads(OPTIONS_CHAIN.read_text(encoding="utf-8"))
    if chain.get("schema") != SCHEMA:
        raise ValueError("options_chain.json: schema")
    comps = {c["id"]: c for c in load_json("aio/components.json")["components"]}
    held = {k: bool(c["release_held"]) for k, c in comps.items()}
    stock = (stock_dir / "Vince.exe").read_bytes()
    built, records = {}, []
    for v, final, pin in option_exes(stock, chain["exe"], comps):
        ids, name = option_set(v["options"])
        if (name, "Vince.exe") in built:
            raise ValueError(f"options_chain.json: two {name} exe variants")
        built[(name, "Vince.exe")] = final
        records.append({"output": f"options/{name}/Vince.exe", "game_path": "Vince.exe",
                        "sha256": hashlib.sha256(final).hexdigest(), "options": ids, "component": v["component"],
                        "input": "Vince.exe", "input_from": "always-on", "input_sha256": chain["exe"]["base_sha256"],
                        "changed_entries": None, "held": False, "pin": pin})
    data, recs = option_data(chain["steps"], stock_dir, held)
    built.update(data)
    records += recs
    by_key = {(option_set(r["options"])[1], r["game_path"]): r for r in records}
    touch = {}
    for r in records:
        touch.setdefault(r["game_path"], set()).update(r["options"])
    combos = []
    for mask in range(1 << len(OPTIONS)):
        on = [o for i, o in enumerate(OPTIONS) if mask >> i & 1]
        files = []
        for game in sorted(touch):
            ids, name = option_set([o for o in on if o in touch[game]])
            r = by_key.get((name, game))
            if r is None:
                if ids:
                    raise ValueError(f"options_chain.json: combination {option_set(on)[1]} needs {game} "
                                     f"built for {name}: no step")
                continue
            files.append({"game_path": game, "output": r["output"], "sha256": r["sha256"], "owning": ids,
                          "held": r["held"]})
        combos.append({"options": on, "set": option_set(on)[1], "files": files})
    if len({r["output"] for r in records}) != len(records):
        raise ValueError("options_chain.json: two steps write the same output")
    if (out_dir / "options").exists():
        shutil.rmtree(out_dir / "options")
    drop_unheld(out_dir, [r["component"] for r in records], held)
    for r in records:
        dest = out_dir / r["output"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(built[(option_set(r["options"])[1], r["game_path"])])
    own = {"schema": SCHEMA, "zlib_runtime_version": zlib.ZLIB_RUNTIME_VERSION,
           "files": sorted(records, key=lambda r: r["output"]), "combinations": combos}
    (out_dir / "ownership-options.json").write_text(json.dumps(own, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return own


# ---- repin (2.3 T6): the composed-exe pins of C0022/C0068, rewritten in place ----

REPIN_FILES = ("aio/options_chain.json", "aio/components.json", "VoodooPowerFix/vpf_apply.py",
               "aio/core/test/test_halo.py")
PY_COMPOSED = re.compile(r"^(COMPOSED = (['\"]))([0-9a-f]{64})(\2.*?\bwas )", re.M)


def _was(text, start, end, note):
    """text with note inserted after the first "was " in text[start:end] (else " (was <note>)" at end)."""
    i = text.find("was ", start, end)
    if i < 0:
        return text[:end] + f" (was {note.rstrip(', ;')})" + text[end:]
    return text[:i + 4] + note + text[i + 4:]


def _swap(text, pos, key, old, new):
    """Replace the first '"key": "old"' at or after pos; -> (text, end of the new value)."""
    pat = f'"{key}": "{old}"'
    i = text.index(pat, pos)
    rep = f'"{key}": "{new}"'
    return text[:i] + rep + text[i + len(pat):], i + len(rep)


def repin_rewrite(texts, old, new, rows, label):
    """Rewrite the composed-exe pins in texts {rel: text} (REPIN_FILES); rows = [(set name, old apply, old sha,
    new apply, new sha)] in options_chain.json variant order. -> ({rel: new text} for changed files, [change line])."""
    out, lines = {}, []
    moved = old != new
    t = texts["aio/options_chain.json"]
    pos = 0
    if moved:
        t, pos = _swap(t, 0, "base_sha256", old, new)
        lines.append(f"aio/options_chain.json exe.base_sha256: {old} -> {new}")
    else:
        pos = t.index('"base_sha256"')
    for name, oa, os_, na, ns in rows:
        ia = t.index('"apply_sha256": "', pos)
        if (oa, os_) != (na, ns):
            r = t.rfind('"reference": "', pos, ia)
            if r >= 0:
                vs = r + len('"reference": "')
                note = f"{oa[:16]}…" if oa == os_ else f"{oa[:16]}…/{os_[:16]}…"
                t = _was(t, vs, t.index('"', vs), f"{note}, {label}; ")
            t, pos = _swap(t, pos, "apply_sha256", oa, na)
            t, pos = _swap(t, pos, "sha256", os_, ns)
            for k, a, b in (("apply_sha256", oa, na), ("sha256", os_, ns)):
                if a != b:
                    lines.append(f"aio/options_chain.json exe.{name}.{k}: {a} -> {b}")
        else:
            pos = t.index('"sha256": "', ia + 1)
    while moved and f'"input_sha256": "{old}"' in t:
        t, _ = _swap(t, 0, "input_sha256", old, new)
        lines.append(f"aio/options_chain.json steps.input_sha256: {old} -> {new}")
    if t != texts["aio/options_chain.json"]:
        out["aio/options_chain.json"] = t
    if not moved:
        return out, lines
    t = texts["aio/components.json"]
    while f'"input_sha256": "{old}"' in t:
        i = t.index(f'"input_sha256": "{old}"')
        cid = t[t.rfind('"id": "', 0, i) + 7:].split('"', 1)[0]
        a = t.rfind('"apply": "', max(t.rfind('"pins": {', 0, i), 0), i)
        if a >= 0:
            vs = a + len('"apply": "')
            t = _was(t, vs, t.index('"', vs), f"{old[:16]}… ({label}), ")
        t, _ = _swap(t, 0, "input_sha256", old, new)
        lines.append(f"aio/components.json {cid}.pins.input_sha256: {old} -> {new}")
    if t != texts["aio/components.json"]:
        out["aio/components.json"] = t
    for rel in REPIN_FILES[2:]:
        t = texts[rel]
        m = PY_COMPOSED.search(t)
        if m and m.group(3) == old:
            t = t[:m.start(3)] + new + t[m.end(3):m.end(4)] + f"{old[:16]}… ({label}), " + t[m.end(4):]
            out[rel] = t
            lines.append(f"{rel} COMPOSED: {old} -> {new}")
    return out, lines


def repin(stock_dir, dry_run=False):
    """Compose the exe chain (as build_exe), recompute every options_chain.json exe variant (variant_exes) and
    rewrite the composed-exe pins of REPIN_FILES in place (nothing written when dry_run). -> [change line].
    Refused before any read or write (dry runs too) unless aio/toolchain.py check exits 0 (2.3.1.1 T7)."""
    check = subprocess.run([sys.executable, "-I", str(HERE / "toolchain.py"), "check"], capture_output=True, text=True)
    if check.returncode != 0:
        fails = [s for s in check.stdout.splitlines() if s.startswith("FAIL")]
        raise Refused("toolchain check red: " + ("; ".join(fails) or f"exit {check.returncode}"))
    exe = json.loads(OPTIONS_CHAIN.read_text(encoding="utf-8"))["exe"]
    composed = composed_exe((Path(stock_dir) / "Vince.exe").read_bytes())
    old, new = exe["base_sha256"], hashlib.sha256(composed).hexdigest()
    if old != new:  # the variant fns refuse any input but their COMPOSED pin: point the loaded pins at the new exe
        for v in exe["variants"]:
            if v["fn"] != "copy":
                module(v["fn"].rsplit(":", 1)[0])
        for mod in [*_modules.values(), sys.modules.get("vpf_apply")]:
            if getattr(mod, "COMPOSED", None) == old:
                mod.COMPOSED = new
    rows = [(name, v["apply_sha256"], v["sha256"], hashlib.sha256(applied).hexdigest(),
             hashlib.sha256(final).hexdigest()) for v, name, applied, final in variant_exes(composed, exe["variants"])]
    texts = {rel: (ROOT / rel).read_bytes().decode("utf-8") for rel in REPIN_FILES}
    out, lines = repin_rewrite(texts, old, new, rows, f"{_phase()} repin")
    if not dry_run:
        for rel, t in out.items():
            (ROOT / rel).write_bytes(t.encode("utf-8"))
    return lines


# ---- compare: the comparison build (developer-only, 2.3 T13; docs/aio/COMPARE.md, format "## Table format") ----

COMPARE_JSON = HERE / "compare.json"
COMPARE_OUT = ROOT / "build" / "compare"
RIG_OUT = ROOT / "build" / "rig"  # 2.3.2 T3: build_rig
COMPARE_EXCLUDED = ("vinceaudio", "catfix", "noise-overload", "controller", "vibratedefault")   # audio: no row in compare.json, no table rows; controller (2.5 T11): DLL-only option, nothing to toggle; vibratedefault (2.5 T33): a settings default read once at load, nothing to toggle live
COMPARE_MAGIC, COMPARE_VERSION, COMPARE_HEAD = 0x31544356, 6, 272   # 'VCT1'; was 5 (2.5 T14: shader entry unit[3]), 4, 256 B (T15.c2); 3 (T15.c1); 2, 192 B (T13.c2); 1, 128 B (T13.c1)
COMPARE_AREAS_JSON = HERE / "rig_views_targets.json"   # 2.4 T3: the units' areas (list filter, COMPARE.md "## Keys and the list")
COMPARE_AREAS_MAX, COMPARE_AREA_NAME = 64, 32   # names (a unit's mask is a u64), bytes per name
COMPARE_DATA_UNITS_MAX = 4   # T15.c1: units of one data-table file (states 1 << n)
# 2.3.3 T3: dev-only data rows (compare.json "dev": true; no component, compare/rig builds only): the fog zone density
# of config/bumpercarbumpoff.tdf beside row X (bumpercar-fog: its [Distance] block). (on dev units) -> FogZoneDensity
# value (None: no key line, the game's default 1); no dev unit on: the shipped line as it is (2.3.3 T3.1: the shipped
# file carries the developer's pick; was (): None, both: b"2" in T3, when the shipped file had no key). 2.7 T9 (I88)
# shipped 0.5 with dense b"2", light b"0.25"; 2.7 T17 reverted it: 2 shipped again, dense b"4", light b"0.5" (the T12
# state 0.5 = X + light) as before T9
COMPARE_PITFOG_REL, COMPARE_PITFOG_X = "config/bumpercarbumpoff.tdf", "bumpercar-fog"
COMPARE_PITFOG_SHIPPED = "shipped"   # compare_pitfog density: keep the shipped FogZoneDensity line byte-for-byte
COMPARE_PITFOG_DENSITY = {(): COMPARE_PITFOG_SHIPPED, ("pitfog-dense",): b"4", ("pitfog-light",): b"0.5",
                          ("pitfog-dense", "pitfog-light"): None}
COMPARE_KEYS_OEM = {"[": 0xDB, "]": 0xDD, ";": 0xBA, "'": 0xDE, "/": 0xBF, "=": 0xBB, ",": 0xBC, ".": 0xBE, "\\": 0xDC}   # 2.7 T17.c3: VK_OEM_5 `\` (mirrorglow); 2.7 T16.c2: VK_OEM_PERIOD `.` (eyeglow); 2.3.3 T3: VK_OEM_4, VK_OEM_6 (every letter, digit and free F key taken); 2.5 T14: VK_OEM_1; T14.c3: VK_OEM_7; T39.c1: VK_OEM_2 (lightbv); 2.7 T6: VK_OEM_PLUS `=` (mirrorevil, beside `-`, compare.c VK_EVIL); 2.7 T8: VK_OEM_COMMA `,` (pittubes; compare.c list_row has no glyph case for it, the key column shows blank)
COMPARE_PASS, COMPARE_ABSENT = 0xFFFFFFFF, 0x80000000   # data state entry: pass-through; flag: the variant file is absent
COMPARE_HOOKS = (("kernel32.dll", "CreateFileA"), ("api-ms-win-crt-stdio-", "fopen"))   # T15.c1: the exe's import slots the data hook takes
COMPARE_VARIANTS_MAX = 8   # T13.c2: exe variant identities in the header (+88 count, +92 entries of 12 B)
COMPARE_CLASS = {"flip": 0x1, "cell": 0x2, "captured": 0x4, "shader": 0x100, "data": 0x200, "live": 0x400,
                 "water": 0x800, "vslights": 0x1000}   # vslights (2.5 T14.c3): on = compare.c binds PS cb0/cb1 at VS b12/b13
COMPARE_MENU, COMPARE_KEEP_ON, COMPARE_CANNOT = 0x8, 0x10, 0x40   # 0x20 (a half pending T15): retired at T15.c3
COMPARE_OFF_AT_ATTACH = 0x80   # 2.3.3 T3: the dev rows ("dev": true) start off, so a fresh boot shows the shipped file
COMPARE_MENU_UNITS = ("respat", "framecap", "hudmenu")   # G7 (COMPARE.md toggle table rows 18, 19, 25)
COMPARE_KEEP_ON_UNITS = ("cutscenefix",)                 # G9 `!`: F3 leaves it on
# G7 menu test (T13.c1): HUDUI ([0xB63278]) byte +0xF1, set by HUDUI::Pause 0x4E43F0, cleared at 0x4EC840; PauseUI
# (and its Options sub-menu, MENU_LAYOUT.md:13) draws only while it is set (HUD_SURVEY.md:40,76). (pointer RVA, byte
# offset, width, rule 1 = open when the pointer is 0 or the byte is not 0). The front end's Options: no test found.
COMPARE_MENU_TEST = (0xB63278 - IMAGE_BASE, 0xF1, 1, 1)
# Rows the DLL patches at attach (after = captured from memory): VinceSteam vincesteam.c:538-544 (HS_VTABLE 0xAD9440
# slot 7), halo halo.c:174-190 (voodoopowerfix's halo), eyeglow eyeglow.c (2.7 T16.c2: EyeUI's clear call, LightNode::Render's
# prologue); (unit, VA, length)
COMPARE_CAPTURED = [("vincesteam", 0x45E27F, 7), ("vincesteam", 0x4A3DA9, 10), ("vincesteam", 0xAD945C, 4),
                    ("voodoopowerfix", 0x436DF0, 6), ("voodoopowerfix", 0x437890, 9),
                    ("voodoopowerfix", 0x48CA2F, 5), ("voodoopowerfix", 0x48D11A, 5),
                    ("eyeglow", 0x4D5886, 5), ("eyeglow", 0x48F4E0, 5)]
# T15.c2 shader reload (COMPARE.md "## Shader reload"): descriptor tables (RVA, stride, entries; 0x47AFD0's loops) and
# the entries the units switch: (units, kind 0 vertex / 1 pixel, index). Units of build_options' exe variants (firebug,
# voodoopowerfix) carry each variant's bytecode (the entry's bytes are chosen from both states); any other entry is a
# row entry: its unit's rows flip the blob or the entry words.
COMPARE_SHADER_TABLES = ((0xB59558 - IMAGE_BASE, 0x28, 35), (0xB59398 - IMAGE_BASE, 0x10, 27))
COMPARE_SHADERS = [(("spooky",), 0, 22), (("ultrawide",), 0, 4), (("mausoleumfog",), 0, 16), (("mausoleumfog",), 1, 10),
                   (("firebug", "voodoopowerfix", "lightdecay"), 1, 8),
                   (("firebug", "voodoopowerfix", "lightdecay"), 1, 24),
                   (("voodoopowerfix",), 1, 14), (("lightdecay", "lightb", "lightbv"), 1, 4),
                   (("lightdecay", "lightb", "lightbv"), 1, 3),
                   (("lightbv",), 0, 7)]   # 2.5 T14.c3: lightb on PS 4, 3 and VS 7; T39.c1: lightb PS 4/3, lightbv PS 4/3 + VS 7
COMPARE_SHADER_NONE = 0xFFFF   # entry +4/+6: no second/third unit
# 2.5 T14: units the core DLL carries (no exe variant; compare.json "core": true, no component): an entry's state with
# lightdecay on = lightdecay_table's variant A of its bytecode with lightdecay off (lightdecay.c repoints at attach)
COMPARE_CARRIED = ("lightdecay",)
# 2.7 T16.c2: every core DLL row (compare.json "core": true): the carried shader unit, and eyeglow (captured: eyeglow.c's two
# hooks; on at attach when they installed, off = the stock bytes)
COMPARE_CORE = COMPARE_CARRIED + ("eyeglow",)
# 2.5 T14.c3: dev shader units (compare.json "dev": true, no component, no exe variant, off at attach): an entry's state
# with lightb on = lightb_table's variant B of the entry (whatever lightdecay's state). T39.c1: in precedence order, the
# first dev unit on wins (lightbv, the per-vertex BV, over lightb, the per-pixel B); was ("lightb",)
COMPARE_DEV_SHADERS = ("lightbv", "lightb")


def _cmp_rva_off(secs, rva, n):
    """File offset of rva..rva+n inside one section's raw data, else None."""
    for _, _, va, rs, rp in secs:
        if va <= rva and rva + n <= va + rs:
            return rp + rva - va
    return None


def _cmp_relocs(data):
    """Sorted RVAs of data's HIGHLOW base-relocation fields; Refused on any other non-padding type."""
    p = pe_info(data)
    rva, size = struct.unpack_from("<II", data, p["opt"] + 96 + 8 * 5)
    o = _cmp_rva_off(p["secs"], rva, size)
    if o is None:
        raise Refused(f"compare: reloc directory {rva:#x}/{size:#x} outside the raw data")
    out, end = [], o + size
    while o + 8 <= end:
        page, bs = struct.unpack_from("<II", data, o)
        if bs < 8:
            break
        for (e,) in struct.iter_unpack("<H", data[o + 8:o + bs]):
            if e >> 12 == 3:
                out.append(page + (e & 0xFFF))
            elif e >> 12:
                raise Refused(f"compare: base relocation type {e >> 12} at page {page:#x}")
        o += bs
    return sorted(out)


def _cmp_hits(sorted_list, a, z, width=4):
    """Items f of sorted_list with [f, f + width) meeting [a, z)."""
    i = bisect.bisect_left(sorted_list, a - width + 1)
    out = []
    while i < len(sorted_list) and sorted_list[i] < z:
        out.append(sorted_list[i])
        i += 1
    return out


def _cmp_merge(spans):
    out = []
    for a, z in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], z)
        else:
            out.append([a, z])
    return out


def _cmp_covered(merged, a, z):
    """[(s, e)] parts of [a, z) inside the merged sorted spans."""
    i = max(0, bisect.bisect_right([m[0] for m in merged], a) - 1)
    out = []
    for s, e in merged[i:]:
        if s >= z:
            break
        if e > a:
            out.append((max(s, a), min(e, z)))
    return out


def compare_vk(key):
    """Windows virtual-key code of a compare.json key: F1..F12, 0-9, A-Z, [ ]."""
    if re.fullmatch(r"F([1-9]|1[0-2])", key):
        return 0x6F + int(key[1:])
    if re.fullmatch(r"[0-9A-Z]", key):
        return ord(key)
    if key in COMPARE_KEYS_OEM:
        return COMPARE_KEYS_OEM[key]
    raise Refused(f"compare.json: key {key!r}")


def compare_units():
    """compare.json rows, checked: exactly the non-audio components of aio/components.json (plus the dev-only data rows,
    "dev": true, 2.3.3 T3; core rows; sub rows, "sub": <component>, 2.7 T17.c3 = the exe_chain.json steps' "unit"), ids/keys unique, known class words, F1-F3 and the game's/menus' keys unused."""
    rows = json.loads(COMPARE_JSON.read_text(encoding="utf-8"))["rows"]
    comps = [c["id"] for c in load_json("aio/components.json")["components"]]
    ids = [r["id"] for r in rows]
    dev = sorted(r["id"] for r in rows if r.get("dev"))
    want = sorted({u for k in COMPARE_PITFOG_DENSITY for u in k} | set(COMPARE_DEV_SHADERS))   # + lightb (2.5 T14.c3), lightbv (T39.c1)
    if dev != want or set(dev) & set(comps):
        raise Refused(f"compare.json dev rows {dev} are not the pit fog rows and COMPARE_DEV_SHADERS {want}")
    core = sorted(r["id"] for r in rows if r.get("core"))   # 2.5 T14: core DLL rows, no component
    if core != sorted(COMPARE_CORE) or set(core) & set(comps) or set(core) & set(dev):   # 2.7 T16.c2: was COMPARE_CARRIED
        raise Refused(f"compare.json core rows {core} are not COMPARE_CORE {list(COMPARE_CORE)}")
    sub = {r["id"]: r["sub"] for r in rows if r.get("sub")}   # 2.7 T17.c3: a chain step's own row inside its component
    steps = {s["unit"]: s["component"] for s in json.loads(CHAIN.read_text(encoding="utf-8"))["steps"] if s.get("unit")}
    if sub != steps or set(sub) & (set(comps) | set(dev) | set(core)) or not set(sub.values()) <= set(ids):
        raise Refused(f"compare.json sub rows {sub} are not aio/exe_chain.json's step units {steps}")
    if sorted(set(ids) - set(dev) - set(core) - set(sub)) != sorted(set(comps) - set(COMPARE_EXCLUDED)) or len(set(ids)) != len(ids):
        raise Refused(f"compare.json ids differ from aio/components.json less {COMPARE_EXCLUDED}")
    keys = [r["key"] for r in rows]
    if len(set(keys)) != len(keys) or set(keys) & {"F1", "F2", "F3", "F4", "F10", "F12", "W", "A", "S", "D", "Q"}:
        raise Refused("compare.json: a key repeats or is reserved")
    for r in rows:
        compare_vk(r["key"])
        if not set(r["class"].split("+")) <= set(COMPARE_CLASS) or set(r["order"]) - set(ids):
            raise Refused(f"compare.json {r['id']}: class {r['class']!r} or order {r['order']}")
    return rows


def compare_areas(cj):
    """(area names, mask per compare.json row) from rig_views_targets.json (2.4 T3): a unit's areas = the union of
    areas[].area over the records whose compare_unit is it; a name is the part after '/', `area_` dropped (as rig.c's
    area step), lowercased; names sorted. Mask 0 (shown in every area) when a record of it is scope global or has no
    areas, or it has no record."""
    ids = {r["id"]: n for n, r in enumerate(cj)}
    recs = json.loads(COMPARE_AREAS_JSON.read_text(encoding="utf-8"))["components"]
    per, place_less, world = {}, set(), {}
    for rec in recs:
        u = rec.get("compare_unit")
        if u is None:
            continue
        if u not in ids:
            raise Refused(f"rig_views_targets.json {rec['id']}: compare_unit {u!r} is no compare.json row")
        if rec["scope"] == "global" or not rec.get("areas"):
            place_less.add(u)
        for a in rec.get("areas") or []:
            w, _, x = a["area"].partition("/")
            x = x.lower()
            x = x[5:] if len(x) > 5 and x.startswith("area_") else x
            if not x or len(x) >= COMPARE_AREA_NAME or not x.isascii():
                raise Refused(f"rig_views_targets.json {rec['id']}: area {a['area']!r}")
            if world.setdefault(x, w.lower()) != w.lower():
                raise Refused(f"rig_views_targets.json: area {x!r} in worlds {world[x]!r} and {w.lower()!r}")
            per.setdefault(u, set()).add(x)
    names = sorted(world)
    if len(names) > COMPARE_AREAS_MAX:
        raise Refused(f"compare: {len(names)} area names, a mask holds {COMPARE_AREAS_MAX}")
    bit = {x: k for k, x in enumerate(names)}
    masks = [0 if r["id"] in place_less else sum(1 << bit[x] for x in per.get(r["id"], ())) for r in cj]
    return names, masks


def compare_rows(stock, own, stage_dir, units):
    """[row dict] of the exe chain: per step (vinceaudio and header_move skipped), the stage diff over its ownership
    ranges as RVA rows (stock sections: every changed byte; added sections: changed bytes inside an earlier step's range
    whose before bytes are not fill), widened to whole reloc fields of either state; then COMPARE_CAPTURED from the
    oracle. Row: unit, step, rva, before, after (None = captured at attach), relocs before/after (RVAs)."""
    stock_vas = {va for _, _, va, _, _ in pe_info(stock)["secs"]}
    prev, rel_prev, prior, rows = stock, _cmp_relocs(stock), [], []
    for k, st in enumerate(own["steps"], 1):
        after = (stage_dir / st["stage"]).read_bytes()
        if hashlib.sha256(after).hexdigest() != st["sha256"]:
            raise Refused(f"compare: {st['stage']} differs from ownership.json")
        rel_after = _cmp_relocs(after)
        if st["component"] == "build":
            prev, rel_prev = after, rel_after
            continue
        secs, psecs = pe_info(after)["secs"], pe_info(prev)["secs"]
        spans = []   # (rva, end, stock section) of this step's ranges
        for x, z in st["ranges"]:
            for _, _, va, rs, rp in secs:
                a, e = max(x, rp), min(z, rp + rs)
                if a < e:
                    spans.append((va + a - rp, va + e - rp, va in stock_vas))
        if st["component"] in COMPARE_EXCLUDED:
            prior += [[a, e] for a, e, _ in spans]
            prev, rel_prev = after, rel_after
            continue
        if (st.get("unit") or st["component"]) not in units:
            raise Refused(f"compare: chain component {st.get('unit') or st['component']} has no compare.json row")
        merged, keep = _cmp_merge(prior), []
        for a, e, in_stock in spans:
            if in_stock:
                keep.append([a, e])
                continue
            for s, t in _cmp_covered(merged, a, e):
                o = _cmp_rva_off(psecs, s, t - s)
                win = prev[o:o + t - s] if o is not None else b""
                if win.count(0) != len(win) and win.count(0xCC) != len(win):   # a rewrite of earlier bytes
                    keep.append([s, t])
        both = sorted(set(rel_prev) | set(rel_after))
        for f in sorted(set(rel_prev) ^ set(rel_after)):   # a stock-section field that changes state
            if any(va in stock_vas and va <= f < va + rs for _, _, va, rs, _ in secs):
                keep.append([f, f + 4])
        grown = True
        while grown:
            grown, keep = False, _cmp_merge(keep)
            for sp in keep:
                for f in _cmp_hits(both, sp[0], sp[1]):
                    if f < sp[0] or f + 4 > sp[1]:
                        sp[0], sp[1], grown = min(sp[0], f), max(sp[1], f + 4), True
        for a, e in keep:
            ob, oa = _cmp_rva_off(psecs, a, e - a), _cmp_rva_off(secs, a, e - a)
            if ob is None or oa is None:
                raise Refused(f"compare: {st['component']} row {a:#x}+{e - a} outside a section's raw data")
            if prev[ob:ob + e - a] == after[oa:oa + e - a] and not set(_cmp_hits(both, a, e)) & (
                    set(rel_prev) ^ set(rel_after)):
                continue
            rows.append({"unit": units[st.get("unit") or st["component"]], "step": k, "rva": a, "before": prev[ob:ob + e - a],
                         "after": after[oa:oa + e - a], "rb": [f for f in rel_prev if a <= f < e],
                         "ra": [f for f in rel_after if a <= f < e]})
        prior += [[a, e] for a, e, _ in spans]
        prev, rel_prev = after, rel_after
    ssecs, fsecs = pe_info(stock)["secs"], pe_info(prev)["secs"]
    for comp, va, n in COMPARE_CAPTURED:
        rva = va - IMAGE_BASE
        so, fo = _cmp_rva_off(ssecs, rva, n), _cmp_rva_off(fsecs, rva, n)
        if so is None or fo is None or stock[so:so + n] != prev[fo:fo + n]:
            raise Refused(f"compare: captured site {va:#x} is not stock in the composed exe")
        if any(f < rva or f + 4 > rva + n for f in _cmp_hits(rel_prev, rva, rva + n)):
            raise Refused(f"compare: a reloc field crosses captured site {va:#x}")
        rows.append({"unit": units[comp], "step": 0, "rva": rva, "before": stock[so:so + n], "after": None,
                     "rb": [f for f in rel_prev if rva <= f < rva + n], "ra": []})
    rows.sort(key=lambda r: (r["unit"], r["step"], r["rva"]))
    return rows, prev


def compare_cells(final, units):
    """[(unit, rva, width, off, on mode, on)] of the cell units (COMPARE.md toggle table rows 14, 22, 24); on mode 0 =
    write on, 1 = write the value read at attach, 2 = no write (the unit's code keeps it). fogsort's skip byte (one
    fog call skipped, VinceFogSortFix/COMBINED_PATCH.md:36) and mausoleumfog's flag (set every frame by its scan,
    mausoleumfog_code) are working state, not switches: both units are byte flips of their sites."""
    secs = {s[0]: s for s in pe_info(final)["secs"]}
    if b".vfogd" not in secs:
        raise Refused("compare: no .vfogd section")
    _, _, dva, _, drp = secs[b".vfogd"]
    lc = module("new patches/levelcamfov_patch.py")
    for off, tag in ((HE_CELL_VA - IMAGE_BASE - dva, HE_TAG), (HM_FOC_OFF, HM_FOC_TAG)):
        if struct.unpack_from("<I", final, drp + off)[0] != tag:
            raise Refused(f"compare: no cell tag {tag:#x} at .vfogd+{off:#x}")
    he = HE_CELL_VA - IMAGE_BASE
    return [(units["levelcamfov"], dva + lc.FLAG_OFF, 1, 0, 2, 0),   # the letterbox flag: cleared on off
            (units["hudedges"], he + 4, 4, 0, 1, 0), (units["hudedges"], he + 8, 4, 0, 1, 0),   # layout, margin
            (units["focuspause"], dva + HM_FOC_OFF + 4, 4, 0, 1, 0)]   # 0 = pause (stock); on = the attach value
    # (T13.c3: was mode 0, on 1, which left 1 after off->on although the shipped VinceAIO.ini has the cell 0 at attach)


def compare_identity(exe):
    """(SizeOfImage, CheckSum, TimeDateStamp) of an exe: the host identity compare_attach accepts."""
    p = pe_info(exe)
    return (struct.unpack_from("<I", exe, p["opt"] + 56)[0], struct.unpack_from("<I", exe, p["opt"] + 64)[0],
            struct.unpack_from("<I", exe, p["lfanew"] + 8)[0])


def compare_hook_slots(exe):
    """[RVA] of the exe's import slots COMPARE_HOOKS names (dll name prefix, function); Refused when one is missing."""
    pe = pefile.PE(data=exe, fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    out = []
    for dll, fn in COMPARE_HOOKS:
        got = [i.address - pe.OPTIONAL_HEADER.ImageBase for d in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])
               if d.dll.decode().lower().startswith(dll) for i in d.imports if i.name == fn.encode()]
        if len(got) != 1:
            raise Refused(f"compare: Vince.exe imports {dll}*!{fn} {len(got)} times")
        out.append(got[0])
    return out


def compare_data(stock_dir, cj):
    """The data route (2.3 T15.c1, COMPARE.md "## Data route"): every file of aio/data_chain.json and
    options_chain.json a data unit touches (audio excluded), per state of its units (bit k = unit k on) the subset
    served: all on = pass-through (the installed file); else the largest buildable subset of the on units (a step
    layered over another unit's output needs that unit; ties: compare.json order). -> (files, writes, fallbacks):
    files [(game path, [unit index], [None (pass-through) or (variant name, absent)])], writes {(variant, game path):
    bytes or the oracle's Path}, fallbacks [(game path, wanted units, served units)]. Every pin kept (run_step)."""
    import itertools
    units = {r["id"]: n for n, r in enumerate(cj)}
    data_units = {r["id"] for r in cj if "data" in r["class"].split("+")}
    held = {c["id"]: bool(c["release_held"]) for c in load_json("aio/components.json")["components"]}
    always, touch = {}, {}
    for s in json.loads(DATA_CHAIN.read_text(encoding="utf-8"))["steps"]:
        if s["component"] in COMPARE_EXCLUDED:
            continue
        if s["component"] not in data_units:
            raise Refused(f"compare: data_chain.json step of {s['component']}, no data unit in compare.json")
        rel = data_rel(s["output"]).as_posix()
        always.setdefault(rel, []).append(s)   # 2.7 T8: a path's steps in chain order ("over" layers on the one before)
        touch.setdefault(rel, set()).add(s["component"])
    steps = [s for s in json.loads(OPTIONS_CHAIN.read_text(encoding="utf-8"))["steps"]
             if not s.get("new") and s["component"] not in COMPARE_EXCLUDED]  # 2.5 T11: the controller DLLs are not game data; T36.c3: nor its PS sheets (media/ps/, opened by padart.c)
    opt_comp ={s["options"][0]: s["component"] for s in steps if len(s["options"]) == 1}
    comp_opt = {c: o for o, c in opt_comp.items()}
    for s in steps:
        rel = data_rel(s["output"]).as_posix()
        if not set(s["options"]) <= set(opt_comp) or not {opt_comp[o] for o in s["options"]} <= data_units:
            raise Refused(f"compare: options_chain.json {s['component']} {rel}: options {s['options']} map to no data unit")
        touch.setdefault(rel, set()).update(opt_comp[o] for o in s["options"])
    dev = [r["id"] for r in cj if r.get("dev") and "data" in r["class"].split("+")]   # 2.3.3 T3: the pit fog rows, served by compare_pitfog (2.5 T14.c3: data rows only)
    if dev and touch.get(COMPARE_PITFOG_REL) != {COMPARE_PITFOG_X}:
        raise Refused(f"compare: {COMPARE_PITFOG_REL} is touched by {touch.get(COMPARE_PITFOG_REL)}, not {COMPARE_PITFOG_X} alone")
    shared = {rel for rel, us in touch.items() if len(us) > 1}   # only these need built combinations
    if dev:
        touch[COMPARE_PITFOG_REL].update(dev)
    built, _ = option_data([s for s in steps if data_rel(s["output"]).as_posix() in shared], stock_dir, held)
    done = {}

    def content(rel, served):
        opts = [comp_opt[c] for c in served if c in comp_opt]
        if opts:
            return built[(option_set(opts)[1], rel)]
        if served:   # the data_chain.json units alone, their steps in chain order (2.7 T8: "over" on the one before)
            key = (rel, tuple(served))
            if key not in done:
                data = None
                for a in always[rel]:
                    if a["component"] not in served:
                        continue
                    if "over" not in a:
                        data = ((ROOT if a.get("from") == "repo" else stock_dir) / data_rel(a["input"])).read_bytes()
                    data = run_step(a, data, stock_dir)[0]
                done[key] = data
            return done[key]
        p = stock_dir / rel
        return p if p.is_file() else None

    def buildable(rel, served):
        opts = [comp_opt[c] for c in served if c in comp_opt]
        if any(a["over"] not in served for a in always.get(rel, []) if "over" in a and a["component"] in served):
            return False   # 2.7 T8: a layered data step needs the unit it is layered over
        return not opts or ((option_set(opts)[1], rel) in built and (rel not in always or always[rel][0]["component"] in served))

    files, writes, fallbacks = [], {}, []
    for rel in sorted(touch):
        if rel.lower().startswith("vincedata/saves/"):
            raise Refused(f"compare: data table path {rel} is under vincedata/saves/")
        us = sorted(touch[rel], key=units.get)
        if len(us) > COMPARE_DATA_UNITS_MAX:
            raise Refused(f"compare: {rel} has {len(us)} units, the table holds {COMPARE_DATA_UNITS_MAX}")
        entries = []
        if rel == COMPARE_PITFOG_REL and dev:   # 2.3.3 T3: every state a variant (all on = no key line, game default 1)
            shipped = content(rel, [COMPARE_PITFOG_X])
            if hashlib.sha256(shipped).hexdigest() != always[rel][-1]["pin"]["sha256"]:
                raise Refused(f"compare: {rel} is not the pinned shipped file")
            for bits in range(1 << len(us)):
                on = [u for k, u in enumerate(us) if bits >> k & 1]
                name, dens = "+".join(on) or "none", COMPARE_PITFOG_DENSITY[tuple(u for u in on if u in dev)]
                entries.append((name, not on))
                if on:
                    writes[(name, rel)] = compare_pitfog(shipped, COMPARE_PITFOG_X in on, dens)
            if writes[(COMPARE_PITFOG_X, rel)] != shipped:   # was X + pitfog-dense (density 4 shipped until 2.3.3 T3)
                raise Refused(f"compare: {rel} {COMPARE_PITFOG_X} alone differs from the shipped file")
            files.append((rel, [units[u] for u in us], entries))
            continue
        for bits in range(1 << len(us)):
            on = [u for k, u in enumerate(us) if bits >> k & 1]
            if len(on) == len(us):
                entries.append(None)
                continue
            served = next(list(c) for k in range(len(on), -1, -1) for c in itertools.combinations(on, k)
                          if buildable(rel, c))
            if served != on:
                fallbacks.append((rel, on, served))
            name = "+".join(served) or "none"
            src = content(rel, served)
            entries.append((name, src is None))
            if src is not None:
                writes[(name, rel)] = src
        for a in always.get(rel, []):   # 2.7 T8: the layer's base alone = the file we shipped before the layer
            if "over" in a:
                b = next(s for s in always[rel] if s["component"] == a["over"])
                got = writes.get((a["over"], rel))
                if got is None or hashlib.sha256(got).hexdigest() != b["pin"]["ours"]:
                    raise Refused(f"compare: {rel} {a['over']} alone is not its pin ours {b['pin']['ours'][:16]}")
        files.append((rel, [units[u] for u in us], entries))
    return files, writes, fallbacks


def compare_pitfog(src, distance, density):
    """2.3.3 T3: src (the shipped config/bumpercarbumpoff.tdf: one FogZoneDensity key line since T3.1; none in T3)
    without its [Distance] block unless distance, and its FogZoneDensity line per density: COMPARE_PITFOG_SHIPPED kept
    as it is, bytes the value swapped in (same indent and line end), None the line dropped (the game's default 1);
    every other line byte-for-byte. (T3: the key line was inserted before the last `}`; the shipped file had none.)"""
    out, block, found = [], 0, [0, 0]
    for ln in src.splitlines(keepends=True):
        s = ln.strip()
        if s == b"[Distance]":
            found[0] += 1
            block = 0 if distance else 1
        if block:
            if s == b"}":   # the block holds no nested braces: its first `}` closes it
                block = 0
            continue
        if s.startswith(b"FogZoneDensity"):
            found[1] += 1
            if density is None:
                continue
            if density != COMPARE_PITFOG_SHIPPED:
                body = ln.rstrip(b"\r\n")
                ln = body[:len(body) - len(body.lstrip())] + b"FogZoneDensity = " + density + b";" + ln[len(body):]
        out.append(ln)
    if found != [1, 1]:
        raise Refused(f"compare: {COMPARE_PITFOG_REL}: [Distance] blocks, FogZoneDensity lines {found} (want 1, 1)")
    return b"".join(out)


def compare_data_section(files, base):
    """(bytes, counts) of the table's data section at table offset base (4-aligned): files 24 B each (+0 u32 path
    string, +4 u32 first state, +8 u16 unit count, +10 u16 0, +12 u16 units[4], +20 u32 0), states u32 each
    (COMPARE_PASS, or a variant index | COMPARE_ABSENT), variants u32 each (name string), strings (NUL-terminated,
    paths with backslashes; padded to 4). counts: [(count, offset)] x 4 for the header's +192."""
    variants = sorted({e[0] for _, _, es in files for e in es if e})
    strings, at = bytearray(), {}

    def s(x):
        if x not in at:
            at[x] = len(strings)
            strings.extend(x.encode("ascii") + b"\0")
        return at[x]
    file_b, state_b = b"", []
    for rel, us, es in files:
        file_b += struct.pack("<IIHH4HI", s(rel.replace("/", "\\")), len(state_b), len(us), 0,
                              *(us + [0] * (COMPARE_DATA_UNITS_MAX - len(us))), 0)
        state_b += [COMPARE_PASS if e is None else variants.index(e[0]) | (COMPARE_ABSENT if e[1] else 0) for e in es]
    var_b = b"".join(struct.pack("<I", s(v)) for v in variants)
    strings.extend(b"\0" * (-len(strings) % 4))
    parts = [file_b, struct.pack(f"<{len(state_b)}I", *state_b), var_b, bytes(strings)]
    counts, o = [], base
    for p, n in zip(parts, (len(files), len(state_b), len(variants), len(strings))):
        counts.append((n, o))
        o += len(p)
    return b"".join(parts), counts


def _cmp_read(data, rva, n):
    """n bytes of a PE file at rva (inside one section's raw data), else Refused."""
    o = _cmp_rva_off(pe_info(data)["secs"], rva, n)
    if o is None:
        raise Refused(f"compare: {rva + IMAGE_BASE:#x}+{n} outside a section's raw data")
    return data[o:o + n]


def compare_shaders(stock, composed, exes, cj, rows, light=None, light_b=None):
    """The table's shader section (2.3 T15.c2, COMPARE.md "## Shader reload"), from COMPARE_SHADERS: (entries, variants,
    bytes). entries [(kind, index, unit0, unit1, nvar, first variant)]; a row entry (nvar 0) needs rows of its unit on
    the entry words or the blob of either state, none on a vertex entry's element descriptions, and no overlapping
    unit; an exe-variant entry has 1 << units variants (bit k = unit k on), each the entry's bytecode in the variant
    exe of those options (exes: {frozenset(options): final exe}, the composed exe = frozenset()), and must not change
    with any other option. variants [(byte offset, length)]; bytes: the bytecode, equal ones stored once. 2.5 T14: a
    COMPARE_CARRIED unit (lightdecay) is no option: with it on, a state's bytecode is light's variant A ({sha256 of the
    bytecode with it off: (PS index, A)}, lightdecay_table) of the state's bytecode with it off; up to 3 units. 2.5
    T14.c3: a COMPARE_DEV_SHADERS unit (lightb; T39.c1 also lightbv) on = light_b's {unit: {(kind, index): code}}
    (lightb_table) of the first such unit on in COMPARE_DEV_SHADERS order, over any other unit."""
    units = {r["id"]: n for n, r in enumerate(cj)}
    opts = {o for k in exes for o in k} | set(COMPARE_CARRIED) | set(COMPARE_DEV_SHADERS)
    light, light_b = light or {}, light_b or {}
    held = set(COMPARE_CARRIED) | set(COMPARE_DEV_SHADERS)   # units with no exe variant

    def entry(data, kind, index):
        rva, stride, count = COMPARE_SHADER_TABLES[kind]
        if index >= count:
            raise Refused(f"compare: shader entry {kind}/{index} beyond the table ({count})")
        w = struct.unpack_from("<10I" if not kind else "<4I", _cmp_read(data, rva + stride * index, stride))
        return rva + stride * index, w, _cmp_read(data, w[1] - IMAGE_BASE, w[2])
    entries, variants, blob, at = [], [], bytearray(), {}
    for us, kind, index in COMPARE_SHADERS:
        if not set(us) <= set(units):
            raise Refused(f"compare: shader units {us} not in compare.json")
        uu = [units[u] for u in us] + [COMPARE_SHADER_NONE] * (3 - len(us))
        if set(us) <= opts:
            first = len(variants)
            for bits in range(1 << len(us)):
                on = frozenset(u for k, u in enumerate(us) if bits >> k & 1)
                code = entry(exes[on - held], kind, index)[2]
                for k, x in exes.items():
                    if k & set(us) == on - held and entry(x, kind, index)[2] != code:
                        raise Refused(f"compare: shader {kind}/{index} changes with an option outside {us}")
                if on & set(COMPARE_DEV_SHADERS):   # 2.5 T14.c3: lightb's variant B of the entry (T39.c1: lightbv first)
                    dev = next(u for u in COMPARE_DEV_SHADERS if u in on)
                    if (kind, index) not in light_b.get(dev, {}):
                        raise Refused(f"compare: shader {kind}/{index} state {sorted(on)}: no {dev} variant")
                    code = light_b[dev][(kind, index)]
                elif on & set(COMPARE_CARRIED):   # 2.5 T14: lightdecay's variant A of this state's bytecode
                    a = light.get(hashlib.sha256(code).hexdigest())
                    if not kind or a is None or a[0] != index:
                        raise Refused(f"compare: shader {kind}/{index} state {sorted(on)}: no lightdecay variant A")
                    code = a[1]
                if code not in at:
                    at[code] = len(blob)
                    blob += code + b"\0" * (-len(code) % 4)
                variants.append((at[code], len(code)))
            entries.append((kind, index, *uu, 1 << len(us), first))
            continue
        if len(us) != 1 or "flip" not in cj[units[us[0]]]["class"].split("+") or cj[units[us[0]]]["order"] or any(
                us[0] in r["order"] for r in cj):
            raise Refused(f"compare: shader row entry {kind}/{index} needs one flip unit without overlaps ({us})")
        mine = [(r["rva"], r["rva"] + len(r["before"])) for r in rows if r["unit"] == units[us[0]]]
        touch, descs = False, []
        for data in (stock, composed):
            e, w, _ = entry(data, kind, index)
            spans = [(e, e + COMPARE_SHADER_TABLES[kind][1]), (w[1] - IMAGE_BASE, w[1] - IMAGE_BASE + w[2])]
            touch |= any(a < z2 and a2 < z for a, z in mine for a2, z2 in spans)
            if not kind:
                descs.append((w[3] - IMAGE_BASE, w[3] - IMAGE_BASE + 28 * w[4]))
        if not touch or any(a < z2 and a2 < z for a, z in mine for a2, z2 in descs):
            raise Refused(f"compare: shader row entry {kind}/{index}: {us[0]}'s rows "
                          f"{'touch its element descriptions' if touch else 'touch neither its words nor its blob'}")
        entries.append((kind, index, *uu, 0, 0))
    return entries, variants, bytes(blob)


def compare_table(stock, own, stage_dir, composed, variants=(), data=(), exes=None):
    """(compare-table.bin bytes, summary) from build_exe's own and stages; layout: COMPARE.md "## Table format".
    composed: the composed Vince.exe (its identity; the last stage lacks the final CheckSum); variants: the identities
    of build_options' other exe variants (variant_exes), also accepted as hosts; data: compare_data's files (T15.c1);
    exes: {frozenset(options): final exe} of every exe variant, the composed one included, for compare_shaders (T15.c2;
    None: {frozenset(): composed})."""
    cj = compare_units()
    units = {r["id"]: n for n, r in enumerate(cj)}
    rows, final = compare_rows(stock, own, stage_dir, units)
    exes = exes or {frozenset(): composed}
    sh_entries, sh_vars, sh_bytes = compare_shaders(stock, composed, exes, cj, rows,
                                                    lightdecay_table(composed, exes),   # 2.5 T14
                                                    lightb_table(composed, exes))   # 2.5 T14.c3; T39.c1 lightb + lightbv
    cells = sorted(compare_cells(final, units))
    first = {}
    for r in rows:
        if r["step"]:
            first.setdefault(r["unit"], r["step"])
    if list(first.values()) != sorted(first.values()):
        raise Refused("compare: compare.json order differs from the chain order")
    spans = {}
    for r in rows:
        spans.setdefault(r["unit"], []).append([r["rva"], r["rva"] + len(r["before"])])
    spans = {u: _cmp_merge(s) for u, s in spans.items()}
    edges = sorted({(i, j) for i in spans for j in spans if i < j and any(
        _cmp_covered(spans[j], a, z) for a, z in spans[i])})
    for n, r in enumerate(cj):
        got = sorted(cj[j]["id"] for i, j in edges if i == n)
        if got != sorted(r["order"]):
            raise Refused(f"compare: {r['id']} overlaps {got}, compare.json order says {r['order']}")
    head = bytearray(COMPARE_HEAD)
    unit_b, row_b, cell_b, relocs, blob = b"", b"", b"", [], bytearray()
    by_unit = {}
    for n, r in enumerate(rows):
        by_unit.setdefault(r["unit"], []).append(n)
    for n, r in enumerate(cj):
        words = r["class"].split("+")
        flags = sum(COMPARE_CLASS[w] for w in words)
        flags |= COMPARE_MENU * (r["id"] in COMPARE_MENU_UNITS) | COMPARE_KEEP_ON * (r["id"] in COMPARE_KEEP_ON_UNITS)
        flags |= COMPARE_CANNOT * ("reason" in r) | COMPARE_OFF_AT_ATTACH * bool(r.get("dev"))
        mine, cm = by_unit.get(n, []), [c for c in cells if c[0] == n]
        if ("flip" in words or "captured" in words) and not mine or ("cell" in words) != bool(cm):
            raise Refused(f"compare: {r['id']} class {r['class']} has {len(mine)} rows, {len(cm)} cells")
        c0 = cells.index(cm[0]) if cm else 0
        unit_b += struct.pack("<16sHHHHIIII", r["id"].encode(), compare_vk(r["key"]), flags, first.get(n, 0), 0,
                              mine[0] if mine else 0, len(mine), c0, len(cm))
    for r in rows:
        bo = len(blob)
        blob += r["before"]
        ao = 0xFFFFFFFF if r["after"] is None else len(blob)
        if r["after"] is not None:
            blob += r["after"]
        row_b += struct.pack("<IIIIHHIIHH", r["rva"], len(r["before"]), bo, ao, r["unit"], r["step"],
                             len(relocs), len(relocs) + len(r["rb"]), len(r["rb"]), len(r["ra"]))
        relocs += r["rb"] + r["ra"]
    for u, rva, w, off, mode, on in cells:
        cell_b += struct.pack("<HBBIII", u, w, mode, rva, off, on)
    parts = [unit_b, row_b, cell_b, b"".join(struct.pack("<HH", i, j) for i, j in edges),
             b"".join(struct.pack("<I", f) for f in relocs), bytes(blob)]
    counts = [len(cj), len(rows), len(cells), len(edges), len(relocs), len(blob)]
    at, where = COMPARE_HEAD, []
    for p in parts:
        where.append(at)
        at += len(p)
    if len(variants) > COMPARE_VARIANTS_MAX:
        raise Refused(f"compare: {len(variants)} exe variants, the header holds {COMPARE_VARIANTS_MAX}")
    struct.pack_into("<IIII", head, 0, COMPARE_MAGIC, COMPARE_VERSION, COMPARE_HEAD, at)
    struct.pack_into("<III", head, 16, *compare_identity(composed))
    struct.pack_into("<I", head, 88, len(variants))
    for n, ident in enumerate(variants):
        struct.pack_into("<III", head, 92 + 12 * n, *ident)
    for n, (c, w) in enumerate(zip(counts, where)):
        struct.pack_into("<II", head, 28 + 8 * n, c, w)
    struct.pack_into("<IIBB", head, 76, *COMPARE_MENU_TEST)
    body = b"".join(parts)
    body += b"\0" * (-len(body) % 4)
    dsec, dcounts = compare_data_section(list(data), COMPARE_HEAD + len(body))
    for n, cw in enumerate(dcounts):   # T15.c1: +192 files, +200 states, +208 variants, +216 strings; +224 hook slots
        struct.pack_into("<II", head, 192 + 8 * n, *cw)
    struct.pack_into("<II", head, 224, *compare_hook_slots(composed))
    dsec += b"\0" * (-len(dsec) % 4)
    # T15.c2 shader section: +232 entries (16 B), +240 variants (8 B), +248 bytecode bytes (count, offset); 2.5 T14:
    # an entry is kind, index, unit[3], nvar, 2 pad bytes, first variant (was unit[2], ..., a zero word)
    ssec = [b"".join(struct.pack("<BBHHHHxxI", *e) for e in sh_entries),
            b"".join(struct.pack("<II", *v) for v in sh_vars), sh_bytes]
    o = COMPARE_HEAD + len(body) + len(dsec)
    for n, (p, c) in enumerate(zip(ssec, (len(sh_entries), len(sh_vars), len(sh_bytes)))):
        struct.pack_into("<II", head, 232 + 8 * n, c, o)
        o += len(p)
    # 2.4 T3 area section (4-aligned, after the shader section): +256 names (32 B, NUL-padded), +264 u64 mask per unit
    anames, amasks = compare_areas(cj)
    asec = b"\0" * (-o % 4)
    o += len(asec)
    struct.pack_into("<II", head, 256, len(anames), o)
    asec += b"".join(x.encode("ascii").ljust(COMPARE_AREA_NAME, b"\0") for x in anames)
    o = COMPARE_HEAD + len(body) + len(dsec) + sum(map(len, ssec)) + len(asec)
    struct.pack_into("<II", head, 264, len(amasks), o)
    asec += b"".join(struct.pack("<Q", m) for m in amasks)
    at = o + 8 * len(amasks)
    struct.pack_into("<I", head, 12, at)
    table = bytes(head) + body + dsec + b"".join(ssec) + asec
    summary = {"units": len(cj), "rows": len(rows), "cells": len(cells), "edges": [(cj[i]["id"], cj[j]["id"])
               for i, j in edges], "relocs": len(relocs), "blob": len(blob), "size": len(table),
               "cell_units": sorted({cj[c[0]]["id"] for c in cells}), "variants": len(variants),
               "data": [c for c, _ in dcounts], "hook_slots": compare_hook_slots(composed),
               "shaders": [len(sh_entries), len(sh_vars), len(sh_bytes)], "areas": len(anames),
               "place_less": [cj[u]["id"] for u, m in enumerate(amasks) if not m],
               "rows_per_unit": {cj[u]["id"]: (len(v), sum(len(rows[i]["before"]) for i in v))
                                 for u, v in sorted(by_unit.items())}}
    return table, summary


def compare_table_source(table):
    """The generated C source of the table (compiled into the compare variant only)."""
    lines = ["/* Generated by aio/build.py compare (2.3 T13) from compare-table.bin; never edited. */",
             "__attribute__((aligned(16))) const unsigned char compare_table[] = {"]
    for i in range(0, len(table), 24):
        lines.append("    " + ",".join(str(b) for b in table[i:i + 24]) + ",")
    lines += ["};", f"const unsigned int compare_table_len = {len(table)}u;", ""]
    return "\n".join(lines)


def build_compare(stock_dir, out_dir=COMPARE_OUT, rig=False):
    """The comparison build into out_dir: Vince.exe + ownership.json (build_exe; stages only in scratch), the compare
    core X3DAudio1_7.dll + VinceAIO.ini, compare-table.bin, compare-data/ (T15.c1), the water compare variant
    d3d11.dll + VinceWaterFix.NOTICES.txt (T15.c3, build_water compare). Refuses an out dir in the oracle, build/aio or
    build/release. rig (2.3.2 T3): the core is the rig variant (build_dll rig). -> (summary, dll sha256)."""
    out_dir, stock_dir = Path(out_dir).resolve(), Path(stock_dir).resolve()
    for bad in (ROOT / "build" / "aio", ROOT / "build" / "release", stock_dir):
        if out_dir == bad.resolve() or bad.resolve() in out_dir.parents:
            raise ValueError(f"--out must not lie inside {bad}")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="compare-", dir=SCRATCH))
    try:
        own = build_exe(stock_dir, work)
        composed = (work / "Vince.exe").read_bytes()
        chain = json.loads(OPTIONS_CHAIN.read_text(encoding="utf-8"))
        exes = {frozenset(v["options"]): (v, final) for v, _, _, final in variant_exes(composed, chain["exe"]["variants"])}
        variants = [compare_identity(final) for v, final in exes.values()
                    if v["fn"] != "copy"]   # the composed exe is the "copy" variant
        files, writes, fallbacks = compare_data(stock_dir, compare_units())
        table, summary = compare_table((stock_dir / "Vince.exe").read_bytes(), own, work, composed, variants, files,
                                       {k: final for k, (v, final) in exes.items()})
        out_dir.mkdir(parents=True, exist_ok=True)
        for name in ("Vince.exe", "ownership.json"):
            (out_dir / name).write_bytes((work / name).read_bytes())
    finally:
        shutil.rmtree(work, ignore_errors=True)
    digest, _ = build_dll(out_dir, compare=table, rig=rig)
    build_water(out_dir, compare=True)   # T15.c3: VinceWaterCompare (COMPARE.md "## Water")
    (out_dir / "compare-table.bin").write_bytes(table)
    data_dir = out_dir / "compare-data"   # T15.c1: <variant>/<game path>; the oracle's files are copied (dev-only)
    shutil.rmtree(data_dir, ignore_errors=True)
    size = 0
    for (name, rel), src in sorted(writes.items(), key=lambda kv: kv[0]):
        dest = data_dir / name / data_rel(rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(src, Path):
            shutil.copyfile(src, dest)
        else:
            dest.write_bytes(src)
        size += dest.stat().st_size
    summary.update({"data_files": len(writes), "data_bytes": size,
                    "fallbacks": [f"{rel}: {'+'.join(on) or 'none'} serves {'+'.join(served) or 'none'}"
                                  for rel, on, served in fallbacks]})
    return summary, digest


def build_rig(stock_dir, out_dir=RIG_OUT):
    """2.3.2 T3: build_compare's outputs into out_dir with the rig core variant (-DVINCE_COMPARE -DVINCE_RIG, compare.c +
    rig.c; [VinceRig] Script= in VinceAIO.ini runs rig-in/<name> beside the DLL, outputs in rig-out/). -> (summary, sha)."""
    return build_compare(stock_dir, out_dir, rig=True)


RIG_RD_OUT = ROOT / "build" / "rig-rd"  # 2.5 T18.c2: build_rig_rd
RIG_RD_WATER = b"vwd11.dll"  # the water DLL's name in the rig --renderdoc install (C0251: d3d11.dll fails in RenderDoc)


def rename_import(data, old, new):
    """data (a PE) with the one import descriptor whose name string is old (case-insensitive) renamed to new in place
    (same length; PE CheckSum left as is). Refused unless exactly one descriptor has that name."""
    if len(old) != len(new):
        raise ValueError("rename_import: names differ in length")
    p = pe_info(data)
    rva, _ = struct.unpack_from("<II", data, p["opt"] + 96 + 8)   # data directory 1: imports
    at, hits = _cmp_rva_off(p["secs"], rva, 20), []
    while at is not None and data[at:at + 20] != bytes(20):
        off = _cmp_rva_off(p["secs"], struct.unpack_from("<I", data, at + 12)[0], len(old) + 1)
        if off is not None and data[off:off + len(old) + 1].lower() == old.lower() + b"\0":
            hits.append(off)
        at += 20
    if len(hits) != 1:
        raise Refused(f"{len(hits)} import descriptors named {old.decode()}, expected 1")
    out = bytearray(data)
    out[hits[0]:hits[0] + len(new)] = new
    return bytes(out)


def build_rig_rd(stock_dir, out_dir=RIG_RD_OUT):
    """2.5 T18.c2 (rig --renderdoc): build_rig into out_dir, then the water DLL renamed d3d11.dll -> vwd11.dll (no
    d3d11.dll left) and Vince.exe's d3d11.dll import descriptor name edited to vwd11.dll (rename_import), so RenderDoc
    hooks System32's d3d11.dll and the proxy loads beside it (PROOFS.md Proof 1). -> (summary, sha)."""
    summary, digest = build_rig(stock_dir, out_dir)
    out_dir = Path(out_dir).resolve()
    exe = out_dir / "Vince.exe"
    exe.write_bytes(rename_import(exe.read_bytes(), b"d3d11.dll", RIG_RD_WATER))
    os.replace(out_dir / "d3d11.dll", out_dir / RIG_RD_WATER.decode())
    return summary, digest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    exe = sub.add_parser("exe", help="compose the exe chain onto stock")
    exe.add_argument("--stock", type=Path, required=True, help="oracle game folder holding Vince.exe (read only)")
    exe.add_argument("--out", type=Path, default=None, help="default build/aio (<VV_BUILD_ROOT>/aio when set)")
    dll = sub.add_parser("dll", help="build the AIO core X3DAudio1_7.dll")
    dll.add_argument("--out", type=Path, default=OUT)
    dat = sub.add_parser("data", help="build the data outputs of aio/data_chain.json from stock")
    dat.add_argument("--stock", type=Path, required=True, help="oracle game folder (read only)")
    dat.add_argument("--out", type=Path, default=OUT)
    opt = sub.add_parser("options", help="build the option files of aio/options_chain.json from stock")
    opt.add_argument("--stock", type=Path, required=True, help="oracle game folder (read only)")
    opt.add_argument("--out", type=Path, default=OUT)
    rep = sub.add_parser("repin", help="re-pin the composed exe sha and options_chain.json exe variants in place")
    rep.add_argument("--stock", type=Path, required=True, help="oracle game folder holding Vince.exe (read only)")
    rep.add_argument("--dry-run", action="store_true", help="print the changes, write nothing")
    cmp_ = sub.add_parser("compare", help="the developer-only comparison build (2.3 T13, docs/aio/COMPARE.md)")
    cmp_.add_argument("--stock", type=Path, required=True, help="oracle game folder holding Vince.exe (read only)")
    cmp_.add_argument("--out", type=Path, default=COMPARE_OUT, help="default build/compare")
    rig = sub.add_parser("rig", help="the compare build with the rig core variant (2.3.2 T3, aio/core/rig.c)")
    rig.add_argument("--stock", type=Path, required=True, help="oracle game folder holding Vince.exe (read only)")
    rig.add_argument("--out", type=Path, default=None, help="default build/rig (--renderdoc: build/rig-rd)")
    rig.add_argument("--renderdoc", action="store_true", help="the water DLL as vwd11.dll and Vince.exe's d3d11.dll "
                     "import renamed to it, for RenderDoc (2.5 T18.c2)")
    args = parser.parse_args(argv)
    if args.cmd in ("compare", "rig"):
        if not (CORE / "compare.c").is_file():   # 2.8 T6: compare/rig sources are excluded from the public tree
            print(f"build.py {args.cmd}: developer-only (comparison/rig build sources are not in the public tree)")  # 2.8 T6
            return 1   # 2.8 T6
        try:
            if args.cmd == "compare":
                summary, digest = build_compare(args.stock, args.out)
            elif args.renderdoc:
                summary, digest = build_rig_rd(args.stock, args.out or RIG_RD_OUT)
            else:
                summary, digest = build_rig(args.stock, args.out or RIG_OUT)
        except Refused as e:
            print("refused:", e)
            return 1
        except (OSError, ValueError) as e:
            print("error:", e)
            return 2
        print(f"units {summary['units']} rows {summary['rows']} cells {summary['cells']} relocs {summary['relocs']} "
              f"bytes {summary['blob']} table {summary['size']} B")
        print("cell units", " ".join(summary["cell_units"]))
        print("order edges", " ".join(f"{a}<{b}" for a, b in summary["edges"]))
        for u, (n, b) in summary["rows_per_unit"].items():
            print(f"  {u:16} {n:5} rows {b:7} B")
        print("data table: {} files {} states {} variants; hook slots {}; compare-data {} files {} B".format(
            *summary["data"][:3], " ".join(f"{r:#x}" for r in summary["hook_slots"]), summary["data_files"],
            summary["data_bytes"]))
        print("shader table: {} entries {} variants {} bytecode bytes".format(*summary["shaders"]))   # T15.c2
        for f in summary["fallbacks"]:
            print("  fallback", f)
        print(f"X3DAudio1_7.dll ({args.cmd})", digest)
        return 0
    if args.cmd == "repin":
        try:
            lines = repin(args.stock, args.dry_run)
        except Refused as e:
            print("refused:", e)
            return 1
        except (OSError, ValueError) as e:
            print("error:", e)
            return 2
        print("\n".join(lines) if lines else "repin: no changes")
        print("then: release.py zip before gate.py exe (a stale build/release fails test_package/test_setup, C0068)")
        return 0
    if args.cmd == "options":
        try:
            own = build_options(args.stock, args.out)
        except Refused as e:
            print("refused:", e)
            return 1
        except (OSError, ValueError) as e:
            print("error:", e)
            return 2
        print("zlib", own["zlib_runtime_version"])
        for r in own["files"]:
            print(f"{r['output']:80} {r['sha256'][:16]} {r['component']}: {r['pin']}")
        for c in own["combinations"]:
            print(f"combination {c['set']}: {len(c['files'])} files")
        return 0
    if args.cmd == "data":
        try:
            own = build_data(args.stock, args.out)
        except Refused as e:
            print("refused:", e)
            return 1
        except (OSError, ValueError) as e:
            print("error:", e)
            return 2
        print("zlib", own["zlib_runtime_version"])
        for r in own["outputs"]:
            print(f"{r['output']:70} {r['output_sha256'][:16]} {r['component']}: {r['pin']}")
        return 0
    if args.cmd == "dll":
        try:
            digest, chars = build_dll(args.out.resolve())
        except Refused as e:
            print("refused:", e)
            return 1
        except (OSError, ValueError) as e:
            print("error:", e)
            return 2
        print(f"DllCharacteristics {chars:#x}")
        print("X3DAudio1_7.dll", digest)
        print("VinceAIO.ini", hashlib.sha256((CORE / "VinceAIO.ini").read_bytes()).hexdigest())
        return 0
    try:
        own = build_exe(args.stock, args.out or OUT)
    except Refused as e:
        print("refused:", e)
        return 1
    except (OSError, ValueError) as e:
        print("error:", e)
        return 2
    for s in own["steps"]:
        print(f"{s['stage']:40} {s['sha256'][:16]} {len(s['ranges'])} ranges")
    lay = own["layout"]
    print(f"e_lfanew {lay['e_lfanew']:#x}  SizeOfHeaders {lay['size_of_headers']:#x}  "
          f"slots {lay['slots_used']}/{lay['slots_capacity']}")
    for c in lay["sections"]:
        print(f"  {c['name']:8} va {c['va']:#08x} vsize {c['vsize']:#08x} raw {c['raw_ptr']:#08x}/{c['raw_size']:#08x}"
              f" flags {c['flags']:#010x}")
    for k in lay["links"]:
        print(f"  {k['section']:8} link_va {k['link_va']:#x} -> placed {k['placed_va']:#x}")
    print("Vince.exe", own["final_sha256"])
    return 0


if __name__ == "__main__":
    # 2.3 T20: a standalone run holds the shared gate marker (docs/ops/gate_marker.md); none without aio/gate_marker.py
    with gate_marker.held(" ".join(["build.py"] + sys.argv[1:2])) if gate_marker else contextlib.nullcontext():
        sys.exit(main())
