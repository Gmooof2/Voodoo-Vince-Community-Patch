"""VincePitTubesFix, AIO builder (2.7 T8, I22): the bumper-car pit's posts lose their PC-only cyan highlight.

Pure aio/build.py data-chain step: patch_models_hot(data) -> (bytes, report). Stdlib only, writes no files.
carnival/area_bumpercarbumpoff modelsAndAnims.hot -> models.hot -> trapezeplatforms_base.gator: draw record 1 uses
material slot 1 (KomoMasterMetal901.dds, the posts); the PC slot carries specularColor 0x0062bbba at slot +0x24 that
the Xbox slot lacks (docs/aio/evidence/2.7/pit/TUBES.md:14-23, CAUSE.md; cookbook C0307). That dword becomes 0, so
the Phong highlight adds nothing; specularPower (+0x18) and every other byte stay. The model entry is stored raw, so
models.hot changes in those 4 bytes only (spliced in place); the outer archive is repacked by aio/hot.py (models.hot
recompressed, every other entry's stored bytes kept). Runs on gateanim's output (aio/data_chain.json "over"), but
only this model is read and checked: refuses unless it is the pinned retail model; asserts the fixed one.
"""
import hashlib
import importlib.util
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = 'vincedata/levels/carnival/area_bumpercarbumpoff/modelsAndAnims.hot'
INNER = 'models.hot'
MODEL = 'trapezeplatforms_base.gator'
RECORD = 1                      # draw record of the posts (index count 4879)
SLOT = 1                        # its material slot
SLOT_STRIDE = 0x40              # PC gator v0x1d
SPECULAR_COLOR = 0x24           # slot +0x24, ARGB dword
STOCK_COLOR = 0x0062BBBA
RETAIL_SHA256 = 'bd81658699e31d346dc9d7052afd7e52447f4a77f04845f88ba067758dee3bbd'
FIXED_SHA256 = '43d93b1ca85e9d43c50609d365a4a5fb2894d59729cae66dbe03b3e63d7a9d03'   # retail with +0xEAD24 = 0


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


hot = _load('aio_hot', HERE.parent / 'aio' / 'hot.py')


class Refused(hot.Refused):
    """Not the retail trapeze platform model, or the fix did not give the pinned bytes."""


def sha(b):
    return hashlib.sha256(b).hexdigest()


def u32(b, off):
    return struct.unpack_from('<I', b, off)[0]


def color_offset(model):
    """Offset in the model of record RECORD's slot specularColor; Refused unless the layout is the one read in T7."""
    if model[:4] != b'GATR' or u32(model, 4) != 0x1D:
        raise Refused(f'{MODEL}: not a GATR v0x1d model')
    if u32(model, 0x18) != 3 or u32(model, 0x1C) != 3 or (u32(model, 0x40) - u32(model, 0x3C)) // 3 != SLOT_STRIDE:
        raise Refused(f'{MODEL}: unexpected record or slot table')
    rec = u32(model, 0x38) + 0x30 * RECORD
    if struct.unpack_from('<H', model, rec + 0x14)[0] != SLOT:
        raise Refused(f'{MODEL}: record {RECORD} does not use slot {SLOT}')
    return u32(model, 0x3C) + SLOT_STRIDE * SLOT + SPECULAR_COLOR


def patch_models_hot(data):
    outer = hot.parse(data)
    models = outer.payload(INNER)
    inner = hot.parse(models)
    name = next((e.name for e in inner.entries if e.name.lower() == MODEL), None)
    if name is None:
        raise Refused(f'{MODEL} missing')
    e = inner.entry(name)
    if e.packed or e.hdr_size:
        raise Refused(f'{MODEL}: expected a raw entry without a header')
    model = inner.payload(name)
    if sha(model) != RETAIL_SHA256:
        raise Refused(f'{MODEL}: sha256 {sha(model)[:16]} is not the retail {RETAIL_SHA256[:16]}')
    off = color_offset(model)
    if u32(model, off) != STOCK_COLOR:
        raise Refused(f'{MODEL}: slot {SLOT} specularColor is {u32(model, off):#010x}, not {STOCK_COLOR:#010x}')
    fixed = bytearray(model)
    struct.pack_into('<I', fixed, off, 0)
    fixed = bytes(fixed)
    if sha(fixed) != FIXED_SHA256:
        raise Refused(f'{MODEL}: result sha256 {sha(fixed)[:16]} is not the pinned {FIXED_SHA256[:16]}')
    new_models = bytearray(models)
    new_models[e.data_off:e.data_off + len(fixed)] = fixed
    new_models = bytes(new_models)
    check = hot.parse(new_models)
    for x in inner.entries:
        if check.payload(x.name) != (fixed if x.name == name else inner.payload(x.name)):
            raise Refused(f'{INNER} round trip failed: {x.name}')
    return hot.repack(outer, {INNER: new_models}), {'state': 'fixed now', 'model_offset': off}
