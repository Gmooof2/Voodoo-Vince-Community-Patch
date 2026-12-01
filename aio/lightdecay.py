"""lightdecay.py: light pixel shaders with the Decay falloff, variant A (2.5 T14.c1). Pure: exe bytes in, DXBC out.

    build(exe, stock) -> {slot file offset: DXBC}   for the 4 light PS slots of `exe` (any shipped variant)
    by_sha(exes, stock) -> {sha256 of the slot's blob in the exe: (slot, DXBC)}   one entry per distinct input blob

`stock` = a Vince.exe whose 4 slots still carry the game's SPDB (the oracle or the composed build/aio/Vince.exe):
the VPF / firebug layers recompile slots 34/36 without debug info, so their HLSL is rebuilt from `stock`'s SPDB with the
layers' own text functions (cookbook C0043, C0044), and the candidate whose compile equals the exe's blob byte for byte
is the one changed. A slot that matches no candidate raises.

Change (only text): in Lighting.hlsli `GetAttenuation`, the `color.w == 1` branch returns `_DecayAttenuation(light, d)`:
Decay = factors.w (CPU: point and spot lights carry Decay there, 0x494e30 / 0x492950; directional lights never call
GetAttenuation); Decay == 2 or <= 0 -> the stock `1.0f / (d * d)`; else pow(1/d, Decay) * a smoothstep window, 1 up to
kDecayWindowStart * Range, 0 at Range (Range = sqrt(position.w)). The range test and the color.w != 1 branch are stock.
The game's HLSL is never written to disk here. Siblings are loaded by path (cookbook C0040); sys.path is never edited.

Variant B (2.5 T39.c1, developer-only: compare/rig builds' dev row `lightb`, never the release DLL), per pixel:
    build_b(exe, stock) -> {(1, 3): DXBC, (1, 4): DXBC}   PS 3 WorldPS, PS 4 WorldAlphaTestPS; no VS change.
Only GetAttenuation changes: an early return at the top of its body, color.w == 1 and Decay (factors.w) not 2 and > 0
-> pow(1/d, Decay), no Range test; else (Decay 2 or <= 0, color.w != 1) the stock code, its `d*d < position.w` cut kept.

Variant BV (2.5 T14.c3 "variant B" until T39.c1; dev row `lightbv`, compare/rig builds only), per vertex:
    build_bv(exe, stock) -> {(kind 0 vertex / 1 pixel, table index): DXBC}   VS 7 WorldBasicVS, PS 3 WorldPS, PS 4
    WorldAlphaTestPS (the world path: select sites 0x46FCFB and 0x4A5A5A pair VS 7 with PS 3/4 only).
VS: per vertex, per point/spot light of the vertex's 4 (vLightIndices/vLightTypes into PSLights):
`max(N.L,0) * (N.L > 0 ? (1/d)^Decay : 0) * color.rgb` (the Xbox `lit` term, SHADERS.md Q5), no Range cut, no per-light
saturate; spot: times the PC cone smoothstep; Decay <= 0 -> 2. The sum times gPhongDiffuseColor.rgb, saturated once
(oD0's clamp) -> new interpolant vLightB (TEXCOORD14). The VS reads the PS buffers at VS b12 (PS_CONSTANT_BUFFER) and
b13 (PS_LIGHTS_CONSTS): compare.c binds the game's PSConst/PSLightsConst objects there while the row is on (class
vslights).
PS: the point/spot diffuse adds are dropped (specular, directional, ambient, light map stay per pixel, stock);
`diffuse = min(1, diffuse + vLightB)` before the ambient add.
"""
import hashlib
import importlib.util
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]


def _load_firebug():
    path = ROOT / 'Vincematerialchange' / 'firebug_apply.py'
    mod = sys.modules.get('firebug_apply')
    if mod is not None:
        if Path(getattr(mod, '__file__', '') or '').resolve() != path.resolve():
            raise ImportError(f'firebug_apply already loaded from elsewhere: {getattr(mod, "__file__", None)}')
        return mod
    spec = importlib.util.spec_from_file_location('firebug_apply', path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['firebug_apply'] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        del sys.modules['firebug_apply']
        raise
    return mod


fb = _load_firebug()
vpf, bps, bbs, brs = fb.vpf, fb.bps, fb.bbs, fb.brs
ers = vpf.ers

# file offset -> (PS table 0xB59398 index, PS table name, entry point, VPF slot index or None)
SLOTS = {
    0x51F358: (8, 'Phong', 'PhongPS', 36),              # gLight[4] (cb0)
    0x4ECB20: (24, 'OptimizedPhong', 'OptimizedPhongPS', 34),  # PSLights[128] (cb1)
    0x57CB18: (4, 'World_Alpha_Test', 'WorldAlphaTestPS', None),
    0x5C1B98: (3, 'World', 'WorldPS', None),
}
WORLD_STREAMS = {'ShaderCommon.hlsli': 9, 'Lighting.hlsli': 10, 'PhongCommon.hlsli': 11, 'World.hlsli': 12}
WORLD_MAIN = 8

DECL_ANCHOR = 'float GetAttenuation(LightSource light, float d)'
RETURN_ANCHOR = 'return 1.0f / (d * d);'
WINDOW = '(t * t * (3.0 - 2.0 * t))'  # the edge window factor; the test removes it for its negative control
DECAY_FUNCTION = f'''// Community Patch 2.5 T14 light decay, variant A: Decay = factors.w (point and spot lights).
// Decay 2 or <= 0: the stock inverse square. Else (1/d)^Decay, faded to 0 between kDecayWindowStart*Range and Range.
static const float kDecayWindowStart = 0.75;

float _DecayAttenuation(LightSource light, float d)
{{
	float decay = light.factors.w;
	if (decay == 2.0 || decay <= 0.0)
	{{
		return 1.0f / (d * d);
	}}
	float range = sqrt(light.position.w);
	float t = saturate((range - d) / ((1.0 - kDecayWindowStart) * range));
	return pow(1.0f / d, decay) * {WINDOW};
}}

'''


def _blob(exe, offset):
    """The DXBC container at `offset`, cut to its header size."""
    if exe[offset:offset + 4] != b'DXBC':
        raise ValueError(f'No DXBC at {offset:#x}')
    size, = struct.unpack_from('<I', exe, offset + 24)
    return bytes(exe[offset:offset + size])


def _streams(blob):
    """{PDB stream: HLSL text} of a DXBC with SPDB (same extraction as vpf_apply.slot_texts)."""
    found = next(ers.containers(blob), None)
    if found is None or found[0] != 0 or 'SPDB' not in found[2]:
        raise ValueError('DXBC has no SPDB')
    texts = {}
    for k, data in enumerate(ers.pdb_streams(found[2]['SPDB'])):
        match = vpf.SOURCE_RUN.match(data)
        if match is not None:
            texts[k] = match.group().decode('ascii').replace('\r\n', '\n').replace('\r', '\n')
    return texts


def _world_text(texts):
    """WorldPS / WorldAlphaTestPS source: the main stream with each #include replaced by its stream (guards kept)."""
    for name, k in WORLD_STREAMS.items():
        guard = '__' + re.sub(r'(?<=[a-z])(?=[A-Z])', '_', name.split('.')[0]).upper() + '_HLSLI'
        if f'#define {guard}' not in texts[k]:
            raise ValueError(f'PDB stream {k} is not {name}')

    def expand(text, depth=0):
        if depth > 8:
            raise ValueError('Include depth')
        return re.sub(r'^[ \t]*#include[ \t]+"([^"]+)"[^\n]*',
                      lambda m: expand(texts[WORLD_STREAMS[m.group(1)]], depth + 1), text, flags=re.M)
    return expand(texts[WORLD_MAIN])


def candidates(offset, stock):
    """[(label, text)] the slot's blob may have been compiled from, from `stock`'s SPDB."""
    texts = _streams(_blob(stock, offset))
    index = SLOTS[offset][3]
    if index is None:
        return [('stock', _world_text(texts))]
    plain = bps.source_text(texts, index, corrected=False)
    bead = bbs.bead_source(bps.source_text(texts, index, corrected=True), index)
    return [('stock', plain), ('voodoopowerfix', bead),
            ('firebug', brs.shell_source(plain, index, 'stock')),
            ('voodoopowerfix+firebug', brs.shell_source(bead, index, 'vpf'))]


def change(text):
    """Variant A of one shader text; refuses unless each anchor occurs exactly once."""
    for anchor in (DECL_ANCHOR, RETURN_ANCHOR):
        if text.count(anchor) != 1:
            raise ValueError(f'Anchor {anchor!r}: {text.count(anchor)} occurrences')
    text = text.replace(RETURN_ANCHOR, 'return _DecayAttenuation(light, d);')  # before the insert: it holds the anchor too
    return text.replace(DECL_ANCHOR, DECAY_FUNCTION + DECL_ANCHOR)


_compiled = {}


def compile_ps(text, entry):
    """ps_4_1, no debug (vpf_apply._compile: d3d_tools flags), WARP-validated; cached per (entry, text)."""
    key = (entry, hashlib.sha256(text.encode()).hexdigest())
    if key not in _compiled:
        _compiled[key] = vpf._compile(f'{entry}-lightdecay.hlsl', text, entry)
    return _compiled[key]


def source(exe, offset, stock):
    """(label, unchanged text) of the slot's blob in `exe`. A stock blob (with SPDB) must equal `stock`'s slot; a layered
    blob must equal the compile of exactly one candidate."""
    blob, entry = _blob(exe, offset), SLOTS[offset][2]
    found = candidates(offset, stock)
    if blob == _blob(stock, offset):
        return found[0]
    hits = [(label, text) for label, text in found[1:] if compile_ps(text, entry) == blob]
    if len(hits) != 1:
        raise ValueError(f'Slot {offset:#x}: blob {hashlib.sha256(blob).hexdigest()[:16]} matches {len(hits)} candidates')
    return hits[0]


def build(exe: bytes, stock: bytes) -> dict:
    """{slot file offset: variant A DXBC} for the four light PS slots of `exe`."""
    return {offset: compile_ps(change(source(exe, offset, stock)[1]), SLOTS[offset][2]) for offset in SLOTS}


def by_sha(exes, stock) -> dict:
    """{sha256 hex of a slot's blob: (slot file offset, variant A DXBC)} over `exes`, one entry per distinct blob."""
    table = {}
    for exe in exes:
        for offset in SLOTS:
            key = hashlib.sha256(_blob(exe, offset)).hexdigest()
            if key not in table:
                table[key] = (offset, compile_ps(change(source(exe, offset, stock)[1]), SLOTS[offset][2]))
    return table


# ---- variant B (2.5 T39.c1, developer-only), per pixel ----
B_PS = {3: 0x5C1B98, 4: 0x57CB18}      # PS table index -> SLOTS file offset (WorldPS, WorldAlphaTestPS)
B_BODY_ANCHOR = DECL_ANCHOR + '\n{\n'   # GetAttenuation's opening brace
B_EARLY = 'light.color.w == 1.0 && light.factors.w != 2.0 && light.factors.w > 0.0'   # the test removes it (control)
B_RETURN = (f'\tif ({B_EARLY})\t// Community Patch 2.5 T39 variant B: (1/d)^Decay, no Range cut\n'
            '\t{\n\t\treturn pow(1.0f / d, light.factors.w);\n\t}\n')


def change_b(text):
    """Variant B of WorldPS/WorldAlphaTestPS: GetAttenuation's early pow(1/d, Decay); every stock line kept."""
    return _once(text, B_BODY_ANCHOR, B_BODY_ANCHOR + B_RETURN)


def build_b(exe: bytes, stock: bytes) -> dict:
    """{(1, index): variant B DXBC}: PS 3/4. Their blobs in `exe` must be `stock`'s (no layer changes them)."""
    out = {}
    for index, offset in B_PS.items():
        label, text = source(exe, offset, stock)
        if label != 'stock':
            raise ValueError(f'PS {index}: {label} blob, stock expected')
        out[(1, index)] = compile_ps(change_b(text), SLOTS[offset][2])
    return out


# ---- variant BV (2.5 T14.c3 "variant B"; renamed at T39.c1, developer-only), per vertex ----
B_VS = (7, 'World', 'WorldBasicVS')   # VS table 0xB59558 index, table name, entry; PS 3/4: B_PS above
VS_TABLE, VS_STRIDE = 0xB59558, 0x28
VS_STREAMS = {'ShaderCommon.hlsli': 9, 'World.hlsli': 10}
B_REGISTERS = (('DEF_CONST_BUFFER_BEGIN(PS_CONSTANT_BUFFER, b0)', 'DEF_CONST_BUFFER_BEGIN(PS_CONSTANT_BUFFER, b12)'),
               ('DEF_CONST_BUFFER_BEGIN(PS_LIGHTS_CONSTS, b1)', 'DEF_CONST_BUFFER_BEGIN(PS_LIGHTS_CONSTS, b13)'))
B_STRUCT_ANCHOR = '\tfloat4 vMaterial : TEXCOORD13;      //\n'   # the last member of PS_WORLD_IN (World.hlsli)
B_STRUCT_MEMBER = '\tfloat3 vLightB : TEXCOORD14;\t\t// Community Patch 2.5 T14 variant B: per-vertex point/spot diffuse\n'
B_VS_ENTRY = 'PS_WORLD_IN WorldBasicVS(VS_WORLD_IN in_v)'
B_VS_RETURN = '    return out_v;'
B_PS_DIFFUSE = 'pDiffuse += diffuse;'   # PointLight, SpotLight, PointLight2, SpotLight2 (Lighting.hlsli)
B_PS_AMBIENT = 'diffuse += in_p.vAmbientColor.rgb * gPhongAmbientColor.rgb;'   # WorldPS, WorldAlphaTestPS
B_VS_FUNCTION = '''// Community Patch 2.5 T14 light decay, variant B (developer-only): the Xbox world-chunk diffuse, per vertex.
// Per point/spot light of the vertex's 4: max(N.L,0) * (N.L > 0 ? (1/d)^Decay : 0) * color.rgb; no Range cut, no
// per-light saturate; spot: times the PC cone smoothstep; Decay <= 0 -> 2. Sum * gPhongDiffuseColor.rgb, saturated once.
float3 _LightB(float3 worldPos, float3 worldNormal, int4 lightIndices, int4 lightTypes)
{
	float3 n = normalize(worldNormal);
	float3 sum = float3(0.0, 0.0, 0.0);
	[unroll] for (int i = 0; i < kMaxLight; i++)
	{
		if (lightTypes[i] == kLightTypePoint || lightTypes[i] == kLightTypeSpot)
		{
			LightSource light = PSLights[lightIndices[i]];
			float3 toLight = light.position.xyz - worldPos;
			float d = length(toLight);
			float3 dir = toLight / d;
			float ndl = dot(n, dir);
			float decay = light.factors.w > 0.0 ? light.factors.w : 2.0;
			float term = ndl > 0.0 ? ndl * pow(1.0 / d, decay) : 0.0;
			if (lightTypes[i] == kLightTypeSpot)
			{
				float cosTheta = dot(-light.direction.xyz, dir);
				term = cosTheta > light.factors.y ? term * smoothstep(light.factors.y, light.factors.x, cosTheta) : 0.0;
			}
			sum += term * light.color.rgb;
		}
	}
	return saturate(sum * gPhongDiffuseColor.rgb);
}

'''


def _va_off(exe, va):
    """File offset of image VA `va` (image base 0x400000) through the PE section table."""
    pe, = struct.unpack_from('<I', exe, 0x3C)
    nsec, = struct.unpack_from('<H', exe, pe + 6)
    opt, = struct.unpack_from('<H', exe, pe + 20)
    for k in range(nsec):
        vsize, vaddr, rsize, raw = struct.unpack_from('<4I', exe, pe + 24 + opt + 40 * k + 8)
        if vaddr <= va - 0x400000 < vaddr + max(vsize, rsize):
            return raw + va - 0x400000 - vaddr
    raise ValueError(f'VA {va:#x} in no section')


def vs_blob(exe, index=B_VS[0]):
    """The VS table entry's DXBC in `exe` (entry +4 blob VA, +8 length)."""
    va, size = struct.unpack_from('<2I', exe, _va_off(exe, VS_TABLE + VS_STRIDE * index) + 4)
    blob = _blob(exe, _va_off(exe, va))
    if len(blob) != size:
        raise ValueError(f'VS {index}: entry length {size} != DXBC {len(blob)}')
    return blob


def vs_text(stock):
    """WorldBasicVS source from `stock`'s VS 7 SPDB, includes expanded (guards kept)."""
    texts = _streams(vs_blob(stock))

    def expand(text, depth=0):
        if depth > 8:
            raise ValueError('Include depth')
        return re.sub(r'^[ \t]*#include[ \t]+"([^"]+)"[^\n]*',
                      lambda m: expand(texts[VS_STREAMS[m.group(1)]], depth + 1), text, flags=re.M)
    for name, k in VS_STREAMS.items():
        guard = '__' + re.sub(r'(?<=[a-z])(?=[A-Z])', '_', name.split('.')[0]).upper() + '_HLSLI'
        if f'#define {guard}' not in texts[k]:
            raise ValueError(f'VS PDB stream {k} is not {name}')
    return expand(texts[8])


def _once(text, anchor, new):
    if text.count(anchor) != 1:
        raise ValueError(f'Anchor {anchor!r}: {text.count(anchor)} occurrences')
    return text.replace(anchor, new)


def change_b_vs(text):
    """Variant B of WorldBasicVS: PS buffers at b12/b13, the vLightB output, _LightB before the return."""
    copies = text.count('#define __SHADER_COMMON_HLSLI')   # each #include expands it (guarded): one anchor per copy
    for old, new in B_REGISTERS:
        if text.count(old) != copies or not copies:
            raise ValueError(f'Anchor {old!r}: {text.count(old)} occurrences, {copies} ShaderCommon copies')
        text = text.replace(old, new)
    text = _once(text, B_STRUCT_ANCHOR, B_STRUCT_ANCHOR + B_STRUCT_MEMBER)
    text = _once(text, B_VS_RETURN, '\tout_v.vLightB = _LightB(worldPos, out_v.vNormal, in_v.vLightIndices, '
                                    'in_v.vLightTypes);\n' + B_VS_RETURN)
    return _once(text, B_VS_ENTRY, B_VS_FUNCTION + B_VS_ENTRY)


def change_b_ps(text):
    """Variant B of WorldPS/WorldAlphaTestPS: the vLightB input; no per-pixel point/spot diffuse; vLightB added."""
    text = _once(text, B_STRUCT_ANCHOR, B_STRUCT_ANCHOR + B_STRUCT_MEMBER)
    if text.count(B_PS_DIFFUSE) != 4 or text.count(B_PS_AMBIENT) != 2:
        raise ValueError(f'B anchors: {text.count(B_PS_DIFFUSE)} diffuse adds (4), {text.count(B_PS_AMBIENT)} ambient (2)')
    text = text.replace(B_PS_DIFFUSE, '// ' + B_PS_DIFFUSE + '\t// Community Patch 2.5 T14 variant B: per vertex (vLightB)')
    return text.replace(B_PS_AMBIENT, 'diffuse = min(float3(1.0, 1.0, 1.0), diffuse + in_p.vLightB);\t// variant B\n\t'
                        + B_PS_AMBIENT)


def compile_vs(text, entry):
    """vs_4_1, the same flags as compile_ps; cached per (entry, text). WARP validation: aio/test_lightdecay.py."""
    key = ('vs', entry, hashlib.sha256(text.encode()).hexdigest())
    if key not in _compiled:
        _compiled[key] = vpf.d3d.compile_shader(vpf._Source(f'{entry}-lightdecay-b.hlsl', text), entry, 'vs_4_1')
    return _compiled[key]


def build_bv(exe: bytes, stock: bytes) -> dict:
    """{(kind, index): variant BV DXBC} (build_b until 2.5 T39.c1): VS 7 and PS 3/4. Their blobs in `exe` must be `stock`'s (no layer changes them)."""
    if vs_blob(exe) != vs_blob(stock):
        raise ValueError('VS 7: the exe blob is not stock\'s')
    out = {(0, B_VS[0]): compile_vs(change_b_vs(vs_text(stock)), B_VS[2])}
    for index, offset in B_PS.items():
        label, text = source(exe, offset, stock)
        if label != 'stock':
            raise ValueError(f'PS {index}: {label} blob, stock expected')
        out[(1, index)] = compile_ps(change_b_ps(text), SLOTS[offset][2])
    return out
