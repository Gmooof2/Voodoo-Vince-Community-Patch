"""Chameleon2606's PlayStation button sheets (2.5 T36.c2) for option `controller`: vincedata/media/ps/<name>.xpr.

His four sheets (hints, main_white, menus, pausecounters) are the stock media/<name>.xpr with the button pictures
redrawn, same length. Source pin: his zip "Playstation Buttons 8 1 2026-10-13T00-27Z XTcZt5txM.zip", 525,431 B,
sha256 19ddbb0ed9921914016dc7a2c20deefcbeb0cfe0c0016165cbce6295d689844a (given by the developer 2026-11-26).
The repo holds only a compact delta per sheet: VinceController/art/ps/<name>.xor.z = zlib(his bytes XOR stock bytes)
(his bytes, permission confirmed 2026-11-25). apply(stock, name) rebuilds his file from the stock oracle in memory;
every input, delta and output sha256 is asserted. The AIO core's padart.c opens these instead of the stock sheets when
the proxy's VinceControllerPadType says a PlayStation pad is in use.

    python -I VinceController/tools/ps_sheets.py --make <his media dir> <stock media dir>   (writes the deltas)
"""
import argparse
import hashlib
from pathlib import Path
import zlib

ART = Path(__file__).resolve().parents[1] / "art/ps"
# name: (stock input sha256, delta file sha256, his output sha256)
SHEETS = {
    "hints": ("6d1c3ce034c47089dc8e74456231196e76c2d40ecdb8188f007e44671aef8d79",
              "1738187601965e4d64f2519a02011dd5e6ec51f3465b203437a2e9f1d2dd5d6c",
              "905ffe79507a2ba26ae2d2c36a28b0c8987ff024c04202e6abc6383912560297"),
    "main_white": ("5807ef289f6f3ca2cb1fea57e5a2376d6e85859df980e8422931c59174ff3db2",
                   "4653e2372064d331c8aa0cc7431eb4b306ff739eb17962c902898f101981d92f",
                   "68f50921426bf938a3aeaef908cef5a3609befdb8cf471f7fd782d74e9cb92eb"),
    "menus": ("8f1cfae40a315d8b377ddc8f9cfffeccfbe167dd739bd87d70b7a0ffaccc6469",
              "20333afac5306057eef1101c677562c0caed8f970c1dbe77c74fdbd8746440b8",
              "d1a0b1520038250b52f6c8a56463b0c0c8245781b58df1480af7d2b83895781e"),
    "pausecounters": ("9feca2c09dfc27a09dd7c88c3f89cb4c385c3a99c9932f0a586212a248e9782e",
                      "13cd83e7916f48b047463fde816eb6b1a307e3e3ba5679bbe6b4aecd124e1e05",
                      "d371b4804c5c41ca3434e2db9a32854462c2edd3a63e24a4f8000d58884a6e9a"),
}   # zip members vincedata/media/<name>.xpr; sha256s re-hashed from the zip and the oracle (2.5 T36.c2)


class Refused(Exception):
    pass


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def apply(data, name):
    """(his <name>.xpr, report) from the stock media/<name>.xpr bytes; Refused on any sha256 miss."""
    stock_sha, delta_sha, out_sha = SHEETS[name]
    if _sha(data) != stock_sha:
        raise Refused(f"{name}.xpr: input sha256 {_sha(data)[:16]} is not stock {stock_sha[:16]}")
    packed = (ART / f"{name}.xor.z").read_bytes()
    if _sha(packed) != delta_sha:
        raise Refused(f"{name}.xor.z: sha256 {_sha(packed)[:16]} is not the pinned {delta_sha[:16]}")
    delta = zlib.decompress(packed)
    if len(delta) != len(data):
        raise Refused(f"{name}.xor.z: {len(delta)} B, stock is {len(data)} B")
    out = (int.from_bytes(data, "little") ^ int.from_bytes(delta, "little")).to_bytes(len(data), "little")
    if _sha(out) != out_sha:
        raise Refused(f"{name}.xpr: output sha256 {_sha(out)[:16]} is not his {out_sha[:16]}")
    return out, {"sheet": name}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--make", nargs=2, metavar=("HIS", "STOCK"), required=True, type=Path)
    args = parser.parse_args()
    his_dir, stock_dir = args.make
    ART.mkdir(parents=True, exist_ok=True)
    for name, (_, _, out_sha) in SHEETS.items():
        his, stock = (his_dir / f"{name}.xpr").read_bytes(), (stock_dir / f"{name}.xpr").read_bytes()
        if _sha(his) != out_sha or len(his) != len(stock):
            raise SystemExit(f"{name}.xpr: not his pinned file, or a length unlike stock")
        delta = (int.from_bytes(his, "little") ^ int.from_bytes(stock, "little")).to_bytes(len(his), "little")
        packed = zlib.compress(delta, 9)
        (ART / f"{name}.xor.z").write_bytes(packed)
        print(f"{name}: stock {_sha(stock)} delta {len(packed)} B {_sha(packed)} his {out_sha}")


if __name__ == "__main__":
    main()
