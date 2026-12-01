"""Build a complete, installable VinceMausoleumFog build in one step: build_fog.py, then patch_exe.py.

usage: build.py --out <dir> --stock <game folder> [--preset demo|demo-proto]

Presets (the settings that looked right in game):
  demo  haze band -5.7..-4.7, strength 4, training signs fade from 1 to 4 (tune-n look lowered 0.1 and
        thicker further out, developer 2026-11-04)
  demo-proto  the same data with the Xbox prototype's haze maths (even density at every height, linear
        build-up capped at 1, no distance ramp) for a softer, longer fade
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRESETS = {  # build_fog.py arguments, patch_exe.py arguments
    'demo': (['--bottom', '-5.7', '--top', '-4.7', '--strength', '4', '--sign-near', '1', '--sign-far', '4'], []),
}
PRESETS['demo-proto'] = (PRESETS['demo'][0], ['--proto'])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--stock', type=Path, required=True, help='game folder (read only)')
    ap.add_argument('--preset', choices=sorted(PRESETS), default='demo')
    args = ap.parse_args()

    fog_args, exe_args = PRESETS[args.preset]
    for script, extra in (('build_fog.py', fog_args), ('patch_exe.py', exe_args)):
        cmd = [sys.executable, '-I', str(HERE / script), '--stock', str(args.stock), '--out', str(args.out), *extra]
        if subprocess.run(cmd).returncode:
            sys.exit(f'{script} failed; {args.out} is incomplete, do not install it')
    print(f'build complete: install with  python -I install.py install --game "<game folder>" --build {args.out}')


if __name__ == '__main__':
    main()
