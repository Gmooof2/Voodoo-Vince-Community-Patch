"""Fetch the pinned SDL3 release source into VinceController/build/dependencies and verify it (2.5 T11).

SDL3-3.4.20.tar.gz and its detached .sig from the GitHub release (tag release-3.4.20). Checks the archive's sha256
pin, then the signature with gpg against third_party/sdl-signing-key.asc, whose fingerprint is pinned below.
Idempotent: present files are re-verified, not re-downloaded. Run with -I (it reads downloaded content).
"""
import hashlib
import importlib.util
from pathlib import Path
import shutil
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
DEPENDENCIES = ROOT / "build/dependencies"
_SPEC = importlib.util.spec_from_file_location("scratch", ROOT / "tools/scratch.py")   # -I: no sibling import
_SCRATCH = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_SCRATCH)
SCRATCH = _SCRATCH.SCRATCH                          # .run/<phase>/controller (2.7 T2)
VERSION = "3.4.20"
BASE = f"https://github.com/libsdl-org/SDL/releases/download/release-{VERSION}/"
ARCHIVE = f"SDL3-{VERSION}.tar.gz"
# sha256 of the archive; same bytes at libsdl.org/release/SDL3-3.4.20.tar.gz (checked 2026-11-25, T11.c1)
ARCHIVE_SHA256 = "f3bb06f55bed9557227a700af2ea62e49497ebdf58037732a731a5fb3ef8581f"
# Sam Lantinga <slouken@libsdl.org>, dsa1024 2001-01-05. Second sources: libsdl.org/release/pubring.gpg (the official
# release key ring), keyserver.ubuntu.com and keys.openpgp.org, same fingerprint (2026-11-25, T11.c1).
KEY = ROOT / "third_party/sdl-signing-key.asc"
KEY_FINGERPRINT = "1528635D8053A57F77D1E08630A59377A7763BE6"
REVISION = "release-3.4.20-0-gf00dc919c"   # the archive's REVISION.txt


def gpg():
    found = shutil.which("gpg")
    if not found and shutil.which("git"):  # Git for Windows: <Git>/cmd/git.exe -> <Git>/usr/bin/gpg.exe
        found = str(Path(shutil.which("git")).resolve().parents[1] / "usr" / "bin" / "gpg.exe")
    if not found or not Path(found).is_file():
        raise RuntimeError("gpg not found (Git for Windows ships it in usr/bin)")
    return found


def gpg_path(path):
    # Git for Windows' gpg is an MSYS program: it reads a drive-letter path as relative; give it /<drive>/<rest>.
    path = Path(path).resolve()
    return "/" + path.drive[0].lower() + path.as_posix()[2:] if "usr" in Path(gpg()).parts else str(path)


def download(name):
    target = DEPENDENCIES / name
    if not target.exists():
        temporary = target.with_suffix(target.suffix + ".download")
        print(f"Downloading {BASE + name}")
        with urllib.request.urlopen(BASE + name, timeout=60) as response, temporary.open("wb") as output:
            while block := response.read(1024 * 1024):
                output.write(block)
        temporary.replace(target)
    return target


def verify_signature(archive, signature):
    """gpg --verify with only the committed key, in a throwaway homedir; require a VALIDSIG from the pinned key."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    home = SCRATCH / "sdl-gpg-home"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir()
    try:
        base = [gpg(), "--homedir", gpg_path(home), "--batch", "--no-autostart"]
        # no check: gpg exits 2 on the key's expired-subkey warning; the fingerprint test decides
        listing = subprocess.run(base + ["--with-colons", "--show-keys", gpg_path(KEY)],
                                 capture_output=True, text=True).stdout
        fingerprints = [line.split(":")[9] for line in listing.splitlines() if line.startswith("fpr:")]
        if not fingerprints or fingerprints[0] != KEY_FINGERPRINT:
            raise ValueError(f"{KEY} is not the pinned key {KEY_FINGERPRINT}: {fingerprints}")
        subprocess.run(base + ["--import", gpg_path(KEY)], capture_output=True)
        result = subprocess.run(base + ["--status-fd", "1", "--verify", gpg_path(signature), gpg_path(archive)],
                                capture_output=True, text=True)
        valid = [line.split()[2] for line in result.stdout.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
        if KEY_FINGERPRINT not in valid:
            raise ValueError(f"No valid signature by {KEY_FINGERPRINT} on {archive}:\n{result.stdout}{result.stderr}")
    finally:
        shutil.rmtree(home, ignore_errors=True)


def verify_archive():
    """Path of the archive after its sha256 pin check (the build calls this; the signature is fetch's check)."""
    archive = DEPENDENCIES / ARCHIVE
    if not archive.is_file() or hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError(f"{archive} is missing or not the pinned archive; run tools/fetch_sdl.py")
    return archive


def main():
    DEPENDENCIES.mkdir(parents=True, exist_ok=True)
    archive = download(ARCHIVE)
    signature = download(ARCHIVE + ".sig")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != ARCHIVE_SHA256:
        archive.unlink()
        raise ValueError(f"Checksum mismatch: {ARCHIVE} is {digest}, pinned {ARCHIVE_SHA256} (deleted)")
    verify_signature(archive, signature)
    print(f"ok {ARCHIVE} sha256 {ARCHIVE_SHA256} signed by {KEY_FINGERPRINT}")


if __name__ == "__main__":
    main()
