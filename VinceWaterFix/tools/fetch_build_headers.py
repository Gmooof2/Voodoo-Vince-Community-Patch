"""Fetch pinned official Microsoft headers into build/dependencies.

For the LLVM-only Windows build; unnecessary with a normal installed MSVC SDK.
No system installation or PATH changes. Downloads remain local build inputs and
are never included by package_patch.py. Requires network access and Python3.10+.
Writes tools/header_manifest.json after extraction; `--manifest` rewrites it from the trees on disk, no fetch.
"""
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = ROOT / "build/dependencies"
PACKAGES = (
    ("windows-sdk.nupkg",
     "https://api.nuget.org/v3-flatcontainer/microsoft.windows.sdk.cpp/10.0.28000.2705/microsoft.windows.sdk.cpp.10.0.28000.2705.nupkg",
     "a74ca8f9af98bd61925d9e2932ad98f746306123167b8f0bba99cd9ea9f03807"),
    ("crt-headers.vsix",
     "https://download.visualstudio.microsoft.com/download/pr/c610cd8c-801b-44b8-a80a-82cc382aeb43/852382a9aa73502b7849c1bcadfb603ba7175c4e8b60e6aba03c7de711d4ece5/Microsoft.VC.14.44.17.14.CRT.Headers.base.vsix",
     "852382a9aa73502b7849c1bcadfb603ba7175c4e8b60e6aba03c7de711d4ece5"),
)


def fetch(name, url, expected):
    target = DEPENDENCIES / name
    if not target.exists():
        temporary = target.with_suffix(target.suffix + ".download")
        print(f"Downloading official Microsoft package: {name}")
        with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as output:
            while block := response.read(1024 * 1024):
                output.write(block)
        if hashlib.sha256(temporary.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Checksum mismatch: {temporary}")
        temporary.replace(target)
    if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Existing package checksum mismatch: {target}")
    return target


def extract(package, prefix, output):
    count = 0
    with zipfile.ZipFile(package) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.filename.startswith(prefix):
                continue
            relative = PurePosixPath(member.filename[len(prefix):])
            if not relative.parts or relative.is_absolute() or any(part in {"..", "."} or ":" in part for part in relative.parts):
                raise ValueError("Unsafe package member path")
            target = output.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(member))
            count += 1
    if not count:
        raise ValueError("Pinned package layout did not contain expected headers")
    print(f"Extracted {count} header inputs: {output}")


def write_manifest():
    # tools/header_manifest.json (generated): build_native.tree_digest of each tree the compiler reads (2.3.1.1 T7).
    spec = importlib.util.spec_from_file_location("build_native", ROOT / "tools/build_native.py")
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    manifest = {tree: native.tree_digest(DEPENDENCIES / tree) for tree in native.HEADER_TREES}
    native.HEADER_MANIFEST.write_bytes((json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    print(f"Wrote {native.HEADER_MANIFEST}")


def main():
    if sys.argv[1:] == ["--manifest"]:  # rewrite the manifest from the trees on disk, no fetch
        write_manifest()
        return
    DEPENDENCIES.mkdir(parents=True, exist_ok=True)
    sdk, vc = [fetch(*package) for package in PACKAGES]
    sdk_output = DEPENDENCIES / "windows-sdk/c/Include/10.0.28000.0"
    for directory in ("um", "shared", "ucrt"):
        extract(sdk, f"c/Include/10.0.28000.0/{directory}/", sdk_output / directory)
    extract(vc, "Contents/VC/Tools/MSVC/14.44.35207/include/", DEPENDENCIES / "msvc-headers")
    write_manifest()


if __name__ == "__main__":
    main()
