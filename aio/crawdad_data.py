"""I32 crawdad controller, data half (2.2 T4): Crawdad Jimmy's RC controller anim baked onto his left hand.

Pure aio/build.py data-chain step: bake_hot(data) -> (bytes, report). Stdlib only, writes no files.
The script's hot_apply steps (new patches/crawdadcontroller_patch.py:471-506) with its bake_controller (:403-460)
fed the stock models.hot/crawdadjimmy_base.gator, anims.hot/crawdadjimmy_loserace.anim and
anims.hot/rccontroller_all.anim; the archives are parsed and repacked by aio/hot.py (two levels: the stored inner
anims.hot, then the zlib outer), so only anims.hot/rccontroller_all.anim changes and every other entry keeps its
stored bytes. The script's main/hot_apply/exe_apply are never run. Refuses an already-baked input (no jimmy_b_fr_02
sound event in the anim, the script's hot_state test :463-468) and a baked anim that is not 16,568 B.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS, ANIMS = 'models.hot', 'anims.hot'
GATOR, LOSE, CTRL = 'crawdadjimmy_base.gator', 'crawdadjimmy_loserace.anim', 'rccontroller_all.anim'
BAKED_SIZE = 16568


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


hot = _load('aio_crawdad_hot', ROOT / 'aio' / 'hot.py')
cd = _load('aio_crawdad_script', ROOT / 'new patches' / 'crawdadcontroller_patch.py')


class Refused(hot.Refused):
    """Not the stock crawdadjimmys archive, or the bake is not the expected size."""


def bake_hot(data):
    outer = hot.parse(data)
    inner = hot.parse(outer.payload(ANIMS))
    models = hot.parse(outer.payload(MODELS))
    ctrl = inner.payload(CTRL)
    if b'jimmy_b_fr_02' not in ctrl:
        raise Refused(f'{CTRL}: already baked (no jimmy_b_fr_02 sound event)')
    baked = cd.bake_controller(models.payload(GATOR), inner.payload(LOSE), ctrl)
    if len(baked) != BAKED_SIZE:
        raise Refused(f'{CTRL}: baked {len(baked)} B, expected {BAKED_SIZE}')
    new_inner = hot.repack(inner, {CTRL: baked})
    return hot.repack(outer, {ANIMS: new_inner}), {'anim': f'{len(ctrl)} -> {len(baked)} B'}
