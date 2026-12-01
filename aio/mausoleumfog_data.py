"""I33 mausoleum haze, data half (2.2 T7): the groundhaze fog box in Gwistlethorpe Mausoleum's world.hot and the
training-sign fade in settings.tdf, as the installer option `mausoleumfog` (aio/options_chain.json).

Pure aio/build.py data-chain steps, stdlib only, writes no files:
  world(data, bottom, top, strength, margin=4.0, first=False) -> (bytes, report)
  settings(data, near, far) -> (bytes, report)
VinceMausoleumFog/build_fog.py is loaded by path and its read_hot/write_hot/haze_box/add_haze are reused; its main()
is never run. world replays main()'s steps and asserts (build_fog.py:115-130, including the data.hot layout
self-check :121); settings repeats its sign regex (:139-144). A failed assert (an input that is not the expected
archive, or a world.hot that already has the groundhaze box) raises Refused.
"""
import re
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _module():
    import importlib.util
    spec = importlib.util.spec_from_file_location('aio_mausoleumfog_script', ROOT / 'VinceMausoleumFog' / 'build_fog.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fog = _module()


class Refused(ValueError):
    """The input is not the archive or settings file build_fog.py expects."""


def world(data, bottom, top, strength, margin=4.0, first=False):
    args = types.SimpleNamespace(bottom=float(bottom), top=float(top), strength=float(strength), margin=float(margin))
    try:
        outer = fog.read_hot(data)
        assert [e[0] for e in outer] == [b'data.hot', b'verts.hot'], [e[0] for e in outer]
        inner_hot = outer[0][4]
        inner = fog.read_hot(inner_hot)
        assert [e[0] for e in inner] == [b'collision.bsp', b'index.tdf', b'zone0004.fld'], [e[0] for e in inner]
        assert fog.write_hot(inner_hot, [e[4] for e in inner]) == inner_hot, 'data.hot layout not understood'
        assert fog.write_hot(data, [e[4] for e in outer]) == data, 'world.hot layout not understood'
        verts = outer[1][4]
        if verts[:4] == b'HOT ':
            assert fog.write_hot(verts, [e[4] for e in fog.read_hot(verts)]) == verts, 'verts.hot layout not understood'
        box = fog.haze_box(args)
        text = fog.add_haze(inner[1][4], box, last=not first)
        new_data = fog.write_hot(inner_hot, [inner[0][4], text, inner[2][4]])
        built = fog.write_hot(data, [new_data, outer[1][4]])
        check = fog.read_hot(built)
        assert check[1][4] == outer[1][4] and check[0][4] == new_data
        assert [e[4] for e in fog.read_hot(new_data)] == [inner[0][4], text, inner[2][4]]
    except AssertionError as e:
        raise Refused(f'world.hot: {e or "build_fog.py assert"}') from None
    return built, {'box': f'y {args.bottom:g}..{args.top:g}, strength {args.strength:g}, margin {args.margin:g}',
                   'index.tdf': f'{len(inner[1][4])} -> {len(text)} B'}


def settings(data, near, far):
    near, far = float(near), float(far)
    if not 0 < near < far:
        raise Refused(f'settings.tdf: sign fade {near}..{far}')
    for key, value in ((b'TRAININGSIGN_MIN_VISIBLE_DIST', near), (b'TRAININGSIGN_MAX_VISIBLE_DIST', far)):
        data, n = re.subn(rb'(?m)^(' + key + rb' = )[-0-9.]+;$', rb'\g<1>%f;' % value, data)
        if n != 1:
            raise Refused(f'settings.tdf: {key.decode()} matched {n} lines')
    return data, {'signs': f'{near:g} -> {far:g}'}
