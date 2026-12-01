# Building the Voodoo Vince Community Patch

Players never build: they download the release zip and run its installer. This page is for anyone who wants to
rebuild that zip from source and check it. Every command below runs from the root of this tree, in a Windows
command prompt or PowerShell; `PY` stands for your Python 3.15.0 (step 1 makes it the Python of a fresh venv).

## What you need

- **Your own copy of Voodoo Vince Remastered, version 1.14.2.0, from Steam** (Steam build 2049258). The build reads
  the stock game files and writes every patch as a change against them; no game file is in this repository. Your
  game folder is only read, never written. Check it before you start:
  - `version.txt` in the game folder reads `1 1.14.2.0`;
  - `Vince.exe` has sha256 `f7e08e9bae9656de98b75fffc74bfc5960af8648f0a947ac65343934e5a35489`
    (PowerShell: `Get-FileHash "<your game folder>\Vince.exe"`).

  `aio/stock_manifest.json` lists the size and sha256 of every stock file the build reads; steps 2 and 5 check each
  of them and refuse a modified or other-version game folder. Use a clean install (Steam's "Verify integrity of game
  files" restores one).
- **Windows 10 or 11, 64-bit.**
- **The pinned toolchain** (`aio/toolchain.py`). Other versions build different bytes, and the build refuses them:
  - Python 3.15.0, 64-bit, from python.org (https://www.python.org/downloads/release/python-3150/, "Windows
    installer (64-bit)"). Its bundled zlib-ng 1.3.1 (`zlib.ZLIB_RUNTIME_VERSION` `1.3.1.zlib-ng`) is pinned too:
    the release's compressed archives depend on it.
  - LLVM 23.1.3 (commit `0d261d1ca552c95a8f007e061c787ac7132fbcbc`), the `LLVM-23.1.3-win64.exe` installer from
    https://github.com/llvm/llvm-project/releases/tag/llvmorg-23.1.3, installed at its default
    location (`C:\Program Files\LLVM\bin\clang.exe`) and added to PATH, with that `clang` first on PATH. Its
    `llvm-rc.exe` (pinned by sha256, `LLVM_RC_SHA256`) compiles the DLLs' version resources.
  - The Windows 10 SDK 10.0.26100 (https://developer.microsoft.com/windows/downloads/windows-sdk/; the "Windows SDK
    for Desktop C++ x64 Apps" feature is enough). It provides `fxc.exe` 10.0.26100.9457 and the
    `d3dcompiler_47.dll` 10.0.26100.9457 beside it, both in
    `C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\` (`FXC`, `D3DCOMPILER_FXC`).
  - Windows' own `C:\Windows\System32\d3dcompiler_47.dll`, version 10.0.26100.9974: the water shaders compile with
    it. Windows Update services this file, so its version depends on your Windows build; another version is a
    `FAIL d3dcompiler` and may compile different shader bytes.
  - The Python packages of `aio/requirements.txt` (pefile 2024.8.26, unicorn 2.1.4, capstone 5.0.9), from PyPI
    wheels (step 1).
  - Git for Windows (https://git-scm.com/download/win) to get this tree; its `usr\bin\gpg.exe` checks the SDL
    source's signature in step 4 (any `gpg` on PATH is used first).
  - Network access once, for steps 1, 3 and 4.

## Steps

1. Make a venv from your Python 3.15.0 and install the pinned packages into it:
   `<your Python 3.15.0> -m venv <venv folder>`, then, with `PY` = `<venv folder>\Scripts\python.exe`:
   `PY -m pip install --only-binary=:all: -r aio/requirements.txt`
   Then `PY aio/toolchain.py check` prints `ok` or `FAIL` for each pin (`info` lines are not pins) and exits 0 only
   when all hold; step 5 runs it again and refuses on any `FAIL`.
2. Restore the files derived from game data. A few sources (two compiled shaders, a shader-patching script, two skin
   textures, the cabin smoke patch set, the stereo music script and four mausoleum fog shader files) contain bytes of
   the game's own files, so they ship as `<file>.vvd` deltas that only rebuild against your own Steam 1.14.2.0 copy:
   `PY -I aio/release.py restore --stock "<your game folder>"`
   It prints `restored 11 files`; a wrong game version is refused. Step 5 also runs it when a file is missing; run it
   yourself before any other `aio/build.py` command.
3. Fetch the pinned Microsoft header packages the water DLL and SDL3 compile against (about 160 MB download,
   310 MB on disk, checked by sha256, never redistributed here):
   `PY VinceWaterFix/tools/fetch_build_headers.py`
4. Fetch SDL 3.4.20's release source for the controller option (checked by sha256 and by its gpg signature against
   the committed `VinceController/third_party/sdl-signing-key.asc`):
   `PY -I VinceController/tools/fetch_sdl.py`
   It prints `ok SDL3-3.4.20.tar.gz sha256 f3bb06f5… signed by 1528635D…`. Step 5 builds SDL3.dll from it.
5. Build and pack the release:
   `PY -I aio/release.py zip --stock "<your game folder>"`
   The zip is `build/release/VoodooVinceCommunityPatch-<version>.zip`; the command prints its path, size and
   sha256. It takes about four minutes.

To build one part at a time with `aio/build.py`, build the exe before the DLL: the core DLL
(`X3DAudio1_7.dll`) carries the light shaders made from the patched `Vince.exe`, so `PY -I aio/build.py dll` reads
the `Vince.exe` that `PY -I aio/build.py exe --stock "<your game folder>"` wrote and refuses when there is none.
Step 5 does both in that order.

Scratch files go under `.run/` and `build/`, and the downloads under `VinceWaterFix/build/` and
`VinceController/build/`; all are ignored by git.

## What a matching sha256 proves

The build is deterministic: no clock, path or machine name enters the zip. When the sha256 step 5 prints equals the
published release's, the published zip is exactly what this source tree builds from a stock Steam 1.14.2.0 game
with the pinned toolchain: nothing was added to it or changed in it after the build, byte for byte.

It does not prove more than that. It says nothing about whether the source itself is safe (read it for that); the
game folder is checked only for the files `aio/stock_manifest.json` lists, so a match does not mean the rest of your
install is unmodded; and it vouches for the toolchain only as far as `aio/toolchain.py check` pins it. A different
sha256 means a different source, game files or toolchain: start with `PY aio/toolchain.py check`.
