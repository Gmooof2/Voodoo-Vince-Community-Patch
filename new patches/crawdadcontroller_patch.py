"""Voodoo Vince Remastered: restore Crawdad Jimmy's RC controller in the "Jimmy lost the race" cutscene.

When Vince beats Jimmy in the fanboat race, the jimmyEvilPlan cutscene in area_crawdadjimmys plays
crawdadJimmy_loseRace (shot "camera_jep02"): Jimmy shakes his fist - he is meant to be shaking his
RC controller. The level ships everything for it (rccontroller_base.gator, crawdadJimmyController.dds,
rccontroller_all.anim), but JimmyEvilPlanCutscene never spawns the controller, in every build including
the Xbox prototype. (The victory dance in jimmysFanboat does spawn one, at 0x5624C0 / 0x562680.)

rccontroller_all.anim only holds the controller's pose relative to Jimmy's left hand (it was parented
to his wristl joint in Maya), and the engine has no "attach to joint", so this patch:

  1. vincedata/levels/bayou/area_crawdadjimmys/modelsAndAnims.hot: replaces rccontroller_all.anim
     with a baked version. Jimmy's skeleton (crawdadjimmy_base.gator) is posed with
     crawdadjimmy_loserace.anim every 1/30 s, the world matrix of wristl becomes the controller's
     "move" node, the hand-local pose of the original anim is kept below it, and the duplicate
     jimmy_b_fr_02 sound event is dropped. Same format and world space as Jimmy's own anims.
  2. Vince.exe (JimmyEvilPlanCutscene):
       0x54AD54 / 0x54AD71  object size 0x88 -> 0x8C, new field +0x88 = controller actor
       0x549BBE  init:      CreateActor(5) with model rccontroller_base, hidden
       0x54A237  shot 1:    show it, play rccontroller_all (in sync with crawdadJimmy_loseRace)
       0x54A2B6  shot 2:    hide it again (the next shot is Vince's line)
       0x5492F4  teardown:  remove the actor (vtable +0x14, as the victory dance does)
     The thunks are position independent (the game uses ASLR) and live in the zero slack at the
     end of .rdata (0xB4DE30..0xB4E000, 328 bytes used), which gets VirtualSize extended and the
     execute flag.
     No new section, and the .text slack / .vwide / .vacfix used by the other patches is untouched.

    python crawdadcontroller_patch.py              apply both parts
    python crawdadcontroller_patch.py --status     show the state
    python crawdadcontroller_patch.py --restore    undo (exe bytes put back, .hot from its backup)
    --exe PATH / --hot PATH                        work on other copies
"""
import argparse
import math
import os
import shutil
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, 'Vince.exe')
HOT = os.path.join(HERE, 'vincedata', 'levels', 'bayou', 'area_crawdadjimmys', 'modelsAndAnims.hot')
TAG = '.before-crawdadcontroller'
IMAGE_BASE = 0x400000

# ---------------------------------------------------------------- game addresses (Steam 1.14.2.0)
G_GAME = 0xB653F4               # [G_GAME]+0x20 = anim manager, +0x30 = model manager
FN_CREATE_ACTOR = 0x4D1B50      # Cutscene::CreateActor(int id)            thiscall, ret 4
FN_STR_CTOR = 0x407E70          # std::string::string(const char*)         thiscall, ret 4
FN_STR_DTOR = 0x407F20          # std::string::~string()                   thiscall
FN_GET_MODEL = 0x4477A0         # ModelMgr::Get(handle* out, string*)      thiscall, ret 8
FN_GET_ANIM = 0x446630          # AnimMgr::Get(handle* out, string*)       thiscall, ret 8
FN_PLAY_ANIM = 0x4388C0         # Actor::PlayAnim(handle*, 0, 0)           thiscall, ret 0xC
FN_SET_FLAGS = 0x429030         # Object::SetFlags(mask, on, recurse)      thiscall, ret 0xC; 2 = hidden
S_MODEL = 0x6E5AE4              # "rccontroller_base" (used by the victory dance)
FIELD = 0x88                    # new member of JimmyEvilPlanCutscene
ACTOR_ID = 5                    # ids 2..4 are taken by Jimmy, the weathervane and Kosmo
ANIM_NAME = b'rccontroller_all\0'

SIZE_SITES = ((0x54AD54, bytes.fromhex('6888000000'), bytes.fromhex('688c000000')),   # push size (operator new)
              (0x54AD71, bytes.fromhex('6888000000'), bytes.fromhex('688c000000')))   # push size (memset)
SITE_INIT = (0x549BBE, bytes.fromhex('c745b800000000'))      # mov dword [ebp-48h], 0     (edi = this)
SITE_SHOW = (0x54A237, bytes.fromhex('8b450885c0'))          # mov eax,[ebp+8] / test eax,eax (esi = this)
SITE_HIDE = (0x54A2B6, bytes.fromhex('8b450885c0'))
SITE_TEAR = (0x5492F4, bytes.fromhex('8b4f7c8b01'))          # mov ecx,[edi+7Ch] / mov eax,[ecx]
CHECKS = ((0x549BB6, bytes.fromhex('e8')), (0x54A22E, bytes.fromhex('e8')),           # sanity: layout as expected
          (0x54A1F9, struct.pack('<BI', 0x68, 0x6E3408)),                             # push "crawdadJimmy_loseRace"
          (0x54A278, struct.pack('<BI', 0x68, 0x6E3430)),                             # push "vince_FR_03_HowsAbout"
          (0x5492F9, bytes.fromhex('ff5014')))

RDATA = b'.rdata\0\0'
SCN_EXEC = 0x20000000


# ================================================================ PE
class PE:
    def __init__(self, data):
        self.d = data
        self.pe = struct.unpack_from('<I', data, 0x3C)[0]
        n = struct.unpack_from('<H', data, self.pe + 6)[0]
        self.so = self.pe + 24 + struct.unpack_from('<H', data, self.pe + 20)[0]
        self.secs = []
        for i in range(n):
            o = self.so + 40 * i
            vs, va, rs, ro = struct.unpack_from('<4I', data, o + 8)
            self.secs.append(dict(name=bytes(data[o:o + 8]), hdr=o, vs=vs, va=va, rs=rs, ro=ro,
                                  ch=struct.unpack_from('<I', data, o + 36)[0]))

    def off(self, va):
        rva = va - IMAGE_BASE
        for s in self.secs:
            if s['va'] <= rva < s['va'] + max(s['vs'], s['rs']):
                return s['ro'] + rva - s['va']
        raise ValueError(hex(va))

    def sec(self, name):
        return next((s for s in self.secs if s['name'] == name), None)


# ================================================================ tiny assembler
class Asm:
    def __init__(self, base):
        self.base, self.c, self.labels, self.fix = base, bytearray(), {}, []

    @property
    def here(self):
        return self.base + len(self.c)

    def b(self, h):
        self.c += bytes.fromhex(h.replace(' ', ''))

    def label(self, n):
        self.labels[n] = self.here

    def call(self, target):                    # call rel32 (absolute game VA)
        self.c.append(0xE8); self.fix.append((len(self.c), 'abs', target)); self.c += b'\0' * 4

    def jz(self, label):                       # jz rel8
        self.c += b'\x74\x00'; self.fix.append((len(self.c) - 1, 'short', label))

    def pic(self, op_modrm, target):           # e.g. '8b83' mov eax,[ebx+disp32]; ebx = this thunk's pc
        self.b(op_modrm); self.fix.append((len(self.c), 'pic', target)); self.c += b'\0' * 4


def build_cave(base):
    """Returns (assembler, entry points). All thunks keep every register (pushad/popad)."""
    a = Asm(base)
    ent = {}

    def get_pc():
        a.b('e8 00000000'); a.b('5b')                          # call $+5 / pop ebx -> ebx = runtime address of the pop

    def string_on_stack(label_or_va):                          # sub esp,20h; std::string at [esp], handle at [esp+18h]
        a.b('83 ec 20')
        a.pic('8d83', label_or_va); a.b('50')                  # lea eax,[ebx+str] / push eax
        a.b('8d 4c 24 04'); a.call(FN_STR_CTOR)                # lea ecx,[esp+4]  (string = old esp)
        a.b('c7 44 24 18 00000000')                            # handle = 0

    def release_and_free(n):
        a.b('8b 44 24 18 85 c0'); a.jz(n)                      # mov eax,[esp+18h] / test
        a.b('f0 ff 08'); a.label(n)                            # lock dec dword [eax]   (handle refcount, as the game does)
        a.b('8b cc'); a.call(FN_STR_DTOR)                      # mov ecx,esp
        a.b('83 c4 20')

    # ---- init: edi = this. replaced: mov dword [ebp-48h], 0
    ent['init'] = a.here
    a.b('60'); get_pc()
    a.b('6a %02x' % ACTOR_ID); a.b('8b cf'); a.call(FN_CREATE_ACTOR)        # push id / mov ecx,edi
    a.b('89 87'); a.c += struct.pack('<I', FIELD)                            # mov [edi+88h], eax
    a.b('85 c0'); a.jz('init_done')
    a.b('8b f0')                                                             # mov esi, eax
    string_on_stack(S_MODEL)
    a.pic('8b83', G_GAME); a.b('8b 48 30')                                   # mov eax,[G_GAME] / mov ecx,[eax+30h]
    a.b('8b c4 50'); a.b('8d 44 24 1c 50')                                   # push &string / push &handle
    a.call(FN_GET_MODEL)
    a.b('8b ce 8b 11 50 ff 52 34')                                           # actor->SetModel(&handle)  (vtable +34h)
    release_and_free('init_rel')
    a.b('6a 00 6a 01 6a 02 8b ce'); a.call(FN_SET_FLAGS)                     # hidden until its shot
    a.label('init_done')
    a.b('61'); a.b('c7 45 b8 00000000'); a.b('c3')

    # ---- shot 1 (crawdadJimmy_loseRace): esi = this. replaced: mov eax,[ebp+8] / test eax,eax
    ent['show'] = a.here
    a.b('60'); get_pc()
    a.b('8b be'); a.c += struct.pack('<I', FIELD)                            # mov edi,[esi+88h]
    a.b('85 ff'); a.jz('show_done')
    a.b('6a 00 6a 00 6a 02 8b cf'); a.call(FN_SET_FLAGS)                     # visible
    string_on_stack('anim_name')
    a.pic('8b83', G_GAME); a.b('8b 48 20')                                   # anim manager
    a.b('8b c4 50'); a.b('8d 44 24 1c 50')
    a.call(FN_GET_ANIM)
    a.b('6a 00 6a 00 50 8b cf'); a.call(FN_PLAY_ANIM)                        # actor->PlayAnim(&handle, 0, 0)
    release_and_free('show_rel')
    a.label('show_done')
    a.b('61'); a.b('8b 45 08 85 c0'); a.b('c3')

    # ---- shot 2: hide again. esi = this
    ent['hide'] = a.here
    a.b('60')
    a.b('8b be'); a.c += struct.pack('<I', FIELD)
    a.b('85 ff'); a.jz('hide_done')
    a.b('6a 00 6a 01 6a 02 8b cf'); a.call(FN_SET_FLAGS)
    a.label('hide_done')
    a.b('61'); a.b('8b 45 08 85 c0'); a.b('c3')

    # ---- teardown: edi = this. replaced: mov ecx,[edi+7Ch] / mov eax,[ecx]
    ent['tear'] = a.here
    a.b('60')
    a.b('8b 8f'); a.c += struct.pack('<I', FIELD)                            # mov ecx,[edi+88h]
    a.b('85 c9'); a.jz('tear_done')
    a.b('c7 87'); a.c += struct.pack('<I', FIELD); a.b('00000000')           # field = 0
    a.b('8b 01 ff 50 14')                                                    # actor->Remove()  (vtable +14h)
    a.label('tear_done')
    a.b('61'); a.b('8b 4f 7c 8b 01'); a.b('c3')

    a.label('anim_name'); a.c += ANIM_NAME
    return a, ent


def assemble(base):
    """Resolve fixups; a PIC operand is relative to the nearest preceding call $+5 / pop ebx."""
    a, ent = build_cave(base)
    pcs = []
    c = a.c
    i = 0
    while True:
        j = c.find(b'\xe8\x00\x00\x00\x00\x5b', i)
        if j < 0:
            break
        pcs.append(base + j + 5); i = j + 1
    out = bytearray(c)
    for pos, kind, t in a.fix:
        if kind == 'abs':
            out[pos:pos + 4] = struct.pack('<i', t - (base + pos + 4))
        elif kind == 'short':
            d = a.labels[t] - (base + pos + 1)
            assert -128 <= d < 128, t
            out[pos] = d & 0xFF
        else:
            pc = max(p for p in pcs if p <= base + pos)
            tgt = a.labels[t] if isinstance(t, str) else t
            out[pos:pos + 4] = struct.pack('<i', tgt - pc)
    return bytes(out), ent


def call5(site, target):
    return b'\xE8' + struct.pack('<i', target - (site + 5))


# ================================================================ exe
def exe_plan(data):
    p = PE(data)
    rd = p.sec(RDATA)
    if rd is None:
        raise SystemExit('no .rdata section?')
    cave_rva = (rd['va'] + 0x477E26 + 15) & ~15          # 16-aligned start after the original .rdata contents
    cave_va = IMAGE_BASE + cave_rva
    code, ent = assemble(cave_va)
    end_rva = cave_rva + len(code)
    assert end_rva <= rd['va'] + rd['rs'], 'cave does not fit'
    sites = [(SITE_INIT, ent['init'], 2), (SITE_SHOW, ent['show'], 0), (SITE_HIDE, ent['hide'], 0),
             (SITE_TEAR, ent['tear'], 0)]
    patches = []                                          # (file offset, original, new)
    for (va, orig), tgt, pad in sites:
        patches.append((p.off(va), orig, call5(va, tgt) + b'\x66\x90' * (pad // 2)))
    for va, orig, new in SIZE_SITES:
        patches.append((p.off(va), orig, new))
    cave_off = rd['ro'] + (cave_rva - rd['va'])
    return p, rd, cave_off, code, end_rva - rd['va'], patches


def exe_state(data):
    p, rd, cave_off, code, vs_new, patches = exe_plan(data)
    for va, b in CHECKS:
        o = p.off(va)
        if data[o:o + len(b)] != b:
            return 'unknown (unexpected bytes at %#x: not the Steam 1.14.2.0 exe?)' % va, None
    cur = [bytes(data[o:o + len(n)]) for o, _, n in patches]
    cave_now = bytes(data[cave_off:cave_off + len(code)])
    if all(c == n for c, (_, _, n) in zip(cur, patches)) and cave_now == code:
        return 'applied', None
    if all(c == o for c, (_, o, _) in zip(cur, patches)) and not any(cave_now):
        return 'original', None
    return 'unknown (partly patched or other bytes at the sites)', None


def exe_apply(path, restore=False):
    data = bytearray(open(path, 'rb').read())
    state, _ = exe_state(data)
    print(f'{path}\n  exe: {state}')
    if state.startswith('unknown'):
        raise SystemExit('  refusing to touch the exe')
    p, rd, cave_off, code, vs_new, patches = exe_plan(data)
    if restore:
        if state == 'original':
            return
        for o, orig, _ in patches:
            data[o:o + len(orig)] = orig
        data[cave_off:cave_off + len(code)] = bytes(len(code))
        if rd['vs'] == vs_new:
            struct.pack_into('<I', data, rd['hdr'] + 8, 0x477E26)
        struct.pack_into('<I', data, rd['hdr'] + 36, rd['ch'] & ~SCN_EXEC)
        open(path, 'wb').write(data)
        print('  exe restored')
        return
    if state == 'applied':
        return
    if rd['vs'] != 0x477E26:
        raise SystemExit(f'  .rdata VirtualSize is {rd["vs"]:#x}, its slack seems to be in use; refusing')
    bk = path + TAG
    if not os.path.exists(bk):
        shutil.copy2(path, bk); print(f'  backup: {bk}')
    for o, orig, new in patches:
        data[o:o + len(new)] = new
    data[cave_off:cave_off + len(code)] = code
    struct.pack_into('<I', data, rd['hdr'] + 8, vs_new)
    struct.pack_into('<I', data, rd['hdr'] + 36, rd['ch'] | SCN_EXEC)
    open(path, 'wb').write(data)
    print(f'  exe patched: {len(code)} bytes of thunks at {IMAGE_BASE + rd["va"] + (cave_off - rd["ro"]):#x}')


# ================================================================ .hot archives
def hot_parse(b):
    assert b[:4] == b'HOT ', 'not a HOT archive'
    ver, ds, ds2, total, nto, count = struct.unpack_from('<6I', b, 4)
    ents = []
    for i in range(count):
        e = list(struct.unpack_from('<8I', b, 0x1C + i * 0x20))
        n0 = nto + e[0]
        name = b[n0:b.index(b'\0', n0)].decode('latin1')
        raw = b[e[6]:e[6] + (e[5] or e[4])]
        ents.append([name, zlib.decompress(raw) if e[5] else bytes(raw), e])
    return dict(ver=ver, ds=ds, ds2=ds2, nto=nto, names=bytes(b[nto:ds]), ents=ents)


def hot_build(h, compress, gap, align):
    out = bytearray(h['ds'])
    out[0:4] = b'HOT '
    out[h['nto']:h['ds']] = h['names']
    for i, (name, data, e) in enumerate(h['ents']):
        blob = zlib.compress(data, 9) if compress else data
        while len(out) % align:
            out.append(0)
        e = list(e)
        e[4], e[5], e[6] = len(data), (len(blob) if compress else 0), len(out)
        struct.pack_into('<8I', out, 0x1C + i * 0x20, *e)
        out += blob + b'\0' * gap
    while len(out) % 4:
        out.append(0)
    struct.pack_into('<6I', out, 4, h['ver'], h['ds'], h['ds2'], len(out), h['nto'], len(h['ents']))
    return bytes(out)


# ================================================================ skeleton / anim math (row vectors, v' = v*M)
def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def local_matrix(v):
    """Engine local transform from the 10 anim channels: scale * Rx * Ry * Rz * translate."""
    _, x, y, z, ax, ay, az, sx, sy, sz = v
    ca, sa, cb, sb, cc, sc = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
    r = [[cb * cc, cb * sc, -sb],
         [sa * sb * cc - ca * sc, sa * sb * sc + ca * cc, sa * cb],
         [ca * sb * cc + sa * sc, ca * sb * sc - sa * cc, ca * cb]]
    s = (sx, sy, sz)
    return [[r[i][0] * s[i], r[i][1] * s[i], r[i][2] * s[i], 0.0] for i in range(3)] + [[x, y, z, 1.0]]


def euler_xyz(m):
    """Inverse of local_matrix's rotation for a unit-scale matrix."""
    sb = max(-1.0, min(1.0, -m[0][2]))
    return math.atan2(m[1][2], m[2][2]), math.asin(sb), math.atan2(m[0][1], m[0][0])


def gator_skeleton(b):
    h = struct.unpack_from('<21I', b, 0)
    n, node_off, name_tab, names = h[8], h[17], h[19], h[20]
    out = []
    for i in range(n):
        parent = struct.unpack_from('<h', b, node_off + i * 0x120 + 2)[0]
        no = names + struct.unpack_from('<I', b, name_tab + 4 * i)[0]
        out.append((b[no:b.index(b'\0', no)].decode(), parent))
    return out


class Anim:
    def __init__(self, b):
        self.length, self.n = struct.unpack_from('<fI', b, 8)
        table = struct.unpack_from('<I', b, 0x1C)[0]
        self.nodes = []
        for k in range(self.n):
            o = table + k * 0x80
            offs = struct.unpack_from('<10I', b, o + 0x50)
            chans = []
            for c in range(10):
                cnt, dv = struct.unpack_from('<If', b, o + 8 * c)
                if cnt:
                    t = struct.unpack_from(f'<{cnt + 1}f', b, offs[c])
                    co = struct.unpack_from(f'<{cnt * 4}f', b, offs[c] + 4 * (cnt + 1))
                    chans.append((cnt, dv, t, co))
                else:
                    chans.append((0, dv, None, None))
            self.nodes.append(chans)

    @staticmethod
    def _eval(ch, t):
        cnt, dv, times, co = ch
        if not cnt:
            return dv
        k = 0
        while k < cnt - 1 and t >= times[k + 1]:
            k += 1
        t0, t1 = times[k], times[k + 1]
        u = 0.0 if t1 <= t0 else min(1.0, max(0.0, (t - t0) / (t1 - t0)))
        a, b, c, d = co[4 * k:4 * k + 4]
        return ((a * u + b) * u + c) * u + d

    def values(self, node, t):
        return [self._eval(ch, t) for ch in self.nodes[node]]


def bake_controller(jimmy_gator, lose_race, ctrl_anim, hand='wristl', fps=30):
    """New rccontroller_all.anim: node 'move' follows Jimmy's hand in world space."""
    skel = gator_skeleton(jimmy_gator)
    jim = Anim(lose_race)
    ctl = Anim(ctrl_anim)
    assert jim.n == len(skel), 'skeleton / anim node count mismatch'
    hi = [nm for nm, _ in skel].index(hand)
    chain = []
    i = hi
    while i >= 0:
        chain.append(i); i = skel[i][1]
    chain.reverse()
    length = jim.length
    nseg = max(1, round(length * fps))
    times = [length * k / nseg for k in range(nseg + 1)]
    samples = []                                  # per time: 9 values (tx ty tz rx ry rz) for node 'move'
    prev = None
    for t in times:
        m = None
        for j in chain:
            lm = local_matrix(jim.values(j, t))
            m = lm if m is None else mat_mul(lm, m)
        rx_, ry_, rz_ = euler_xyz(m)
        if prev:                                  # keep the angles continuous
            rx_ += 2 * math.pi * round((prev[3] - rx_) / (2 * math.pi))
            rz_ += 2 * math.pi * round((prev[5] - rz_) / (2 * math.pi))
        cur = [m[3][0], m[3][1], m[3][2], rx_, ry_, rz_]
        samples.append(cur); prev = cur

    # ---- write ANIM v11
    out = bytearray(0x30)
    node_recs = []
    for k in range(ctl.n):
        rec = []                                  # 10 x (count, default, offset)
        for c in range(10):
            if k == 2 and 1 <= c <= 6:            # move: tx ty tz rx ry rz baked
                vals = [s[c - 1] for s in samples]
                off = len(out)
                out += struct.pack(f'<{nseg + 1}f', *times)
                for q in range(nseg):             # Catmull-Rom cubic per segment, u in [0,1]
                    p0, p1 = vals[q], vals[q + 1]
                    m0 = (vals[q + 1] - vals[q - 1]) / 2 if q > 0 else p1 - p0
                    m1 = (vals[q + 2] - vals[q]) / 2 if q + 2 <= nseg else p1 - p0
                    out += struct.pack('<4f', 2 * p0 - 2 * p1 + m0 + m1, -3 * p0 + 3 * p1 - 2 * m0 - m1, m0, p0)
                rec.append((nseg, vals[0], off))
            else:
                cnt, dv, _, _ = ctl.nodes[k][c]
                assert cnt == 0, 'expected a constant pose in the original rccontroller_all'
                v = 1.0 if (k == 2 and c >= 7) else dv
                rec.append((0, v, 0x30))
        node_recs.append(rec)
    table = len(out)
    for rec in node_recs:
        for cnt, dv, _ in rec:
            out += struct.pack('<If', cnt, dv)
        out += struct.pack('<10I', *[o for _, _, o in rec]) + b'\0' * 8
    struct.pack_into('<4sIfI3I5I', out, 0, b'ANIM', 11, length, ctl.n, 0, 0, 0, table, 0, 0, 0, 0)
    return bytes(out)


def hot_state(path):
    h = hot_parse(open(path, 'rb').read())
    anims = hot_parse(next(d for n, d, e in h['ents'] if n == 'anims.hot'))
    ctl = next(d for n, d, e in anims['ents'] if n == 'rccontroller_all.anim')
    # the shipped anim carries the jimmy_b_fr_02 sound event, the baked one has no events
    return ('original' if b'jimmy_b_fr_02' in ctl else 'applied'), h, anims


def hot_apply(path, restore=False):
    state, h, anims = hot_state(path)
    print(f'{path}\n  modelsAndAnims.hot: {state}')
    bk = path + TAG
    if restore:
        if state == 'original':
            return
        if not os.path.exists(bk):
            raise SystemExit(f'  no backup {bk}; reinstall the file (Steam: verify integrity)')
        shutil.copy2(bk, path)
        print('  .hot restored from backup')
        return
    if state == 'applied':
        return
    models = hot_parse(next(d for n, d, e in h['ents'] if n == 'models.hot'))
    get = lambda arc, name: next(d for n, d, e in arc['ents'] if n == name)
    baked = bake_controller(get(models, 'crawdadjimmy_base.gator'), get(anims, 'crawdadjimmy_loserace.anim'),
                            get(anims, 'rccontroller_all.anim'))
    # rebuild: inner archives are stored (4 zero bytes after each file), the outer one zlib-compressed
    for ent in anims['ents']:
        if ent[0] == 'rccontroller_all.anim':
            ent[1] = baked
    new_anims = hot_build(anims, compress=False, gap=4, align=1)
    for ent in h['ents']:
        if ent[0] == 'anims.hot':
            ent[1] = new_anims
    new = hot_build(h, compress=True, gap=0, align=4)
    # verify before writing
    chk = hot_parse(new)
    chk_a = hot_parse(next(d for n, d, e in chk['ents'] if n == 'anims.hot'))
    assert get(chk_a, 'rccontroller_all.anim') == baked
    assert get(hot_parse(next(d for n, d, e in chk['ents'] if n == 'models.hot')), 'rccontroller_base.gator')
    if not os.path.exists(bk):
        shutil.copy2(path, bk); print(f'  backup: {bk}')
    open(path, 'wb').write(new)
    print(f'  rccontroller_all.anim baked onto Jimmy\'s left hand ({len(baked)} bytes)')


def main():
    ap = argparse.ArgumentParser(description='Restore Crawdad Jimmy\'s RC controller in the lose-race cutscene.')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--status', action='store_true')
    g.add_argument('--restore', action='store_true')
    ap.add_argument('--exe', default=EXE)
    ap.add_argument('--hot', default=HOT)
    args = ap.parse_args()
    if args.status:
        print(f'{args.exe}\n  exe: {exe_state(bytearray(open(args.exe, "rb").read()))[0]}')
        print(f'{args.hot}\n  modelsAndAnims.hot: {hot_state(args.hot)[0]}')
        return
    exe_apply(args.exe, restore=args.restore)
    hot_apply(args.hot, restore=args.restore)
    print('done')


if __name__ == '__main__':
    main()
