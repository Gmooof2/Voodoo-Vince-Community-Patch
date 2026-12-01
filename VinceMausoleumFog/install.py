"""Install or remove a VinceMausoleumFog build in a Voodoo Vince Remastered (Steam 1.14.2.0) folder.

install.py install --game <game folder> --build <.run/haze-0.8>
install.py remove  --game <game folder>

A build holds Vince.exe (patched FogZone shaders), the mausoleum's world.hot (the ground-haze box) and
settings.tdf (wider training-sign fade); a build without settings.tdf gets the stock one.
install checks every file it replaces is stock or one of our builds (then a stock backup must exist), keeps
the stock file as <name>.mausoleumfog-backup, and writes each new file through a temp file.
remove puts the backups back.
"""
import argparse
import hashlib
import os
from pathlib import Path

FILES = {
    Path('Vince.exe'): 'f7e08e9bae9656de98b75fffc74bfc5960af8648f0a947ac65343934e5a35489',
    Path('vincedata/levels/cryptcity/area_gwistlethorpemausoleum/world.hot'):
        'ae8f36720cd83d705f2f1f28f13b4b6241b9f1d6f0a698ddc3249eaf2f6df415',
    Path('vincedata/settings.tdf'): 'f17521ec2cbabe6931a0bb8bae76aa00d31fe53a167e1b513986f83ea5db6595',
}
BACKUP = '.mausoleumfog-backup'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    temp = path.with_name(path.name + '.mausoleumfog-tmp')
    temp.write_bytes(data)
    try:
        os.replace(temp, path)
    except PermissionError:
        temp.unlink()
        raise SystemExit(f'{path} is in use; close the game and run this again')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('action', choices=['install', 'remove'])
    ap.add_argument('--game', required=True, type=Path)
    ap.add_argument('--build', type=Path)
    args = ap.parse_args()

    if args.action == 'remove':
        for rel, stock in FILES.items():
            target = args.game / rel
            backup = target.with_name(target.name + BACKUP)
            if not backup.exists():
                print(f'{rel}: no backup, left as is')
                continue
            if sha(backup) != stock:
                raise SystemExit(f'{backup} is not the stock file; left alone')
            write(target, backup.read_bytes())
            backup.unlink()
            print(f'{rel}: restored stock')
        return

    if args.build is None:
        raise SystemExit('install needs --build')
    missing = [str(rel) for rel in list(FILES)[:2] if not (args.build / rel).exists()]
    if missing:
        raise SystemExit(f'{args.build} is not a complete build (missing {", ".join(missing)}); '
                         f'make one with build.py (nothing was changed)')
    exe = args.game / 'Vince.exe'
    try:
        open(exe, 'r+b').close()  # a running game holds Vince.exe without write sharing
    except PermissionError:
        raise SystemExit('Vince.exe is in use; close the game and run this again (nothing was changed)')
    plan = []
    for rel, stock in FILES.items():
        target = args.game / rel
        backup = target.with_name(target.name + BACKUP)
        current = sha(target)
        if not (args.build / rel).exists():  # older builds: no settings.tdf, so put stock back
            if current == stock:
                continue
            if not (backup.exists() and sha(backup) == stock):
                raise SystemExit(f'{target} is not stock ({current}) and there is no stock backup; nothing changed')
            plan.append((rel, target, backup, backup.read_bytes(), False))
            continue
        new = (args.build / rel).read_bytes()
        if current == stock:
            plan.append((rel, target, backup, new, True))
        elif backup.exists() and sha(backup) == stock:
            plan.append((rel, target, backup, new, False))
        else:
            raise SystemExit(f'{target} is not stock ({current}) and there is no stock backup; nothing changed')
    for rel, target, backup, new, keep in plan:
        if keep:
            backup.write_bytes(target.read_bytes())
        write(target, new)
        print(f'{rel}: installed from {args.build.name}')


if __name__ == '__main__':
    main()
