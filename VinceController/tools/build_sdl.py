"""Build SDL3.dll (x86) from the verified SDL3 3.4.20 release source with the pinned LLVM (2.5 T11).

Sources: upstream's own Windows build, VisualC/SDL/SDL.vcxproj (its ClCompile list, include dirs, defines) with
SDL's Windows build config (include/build_config/SDL_build_config_windows.h), full feature set. No C runtime: SDL's
own libc (HAVE_LIBC undefined, as CMake's SDL_LIBC=OFF) and src/stdlib/SDL_mslibc.c, /nodefaultlib; import libs from
.def files (inbox Windows DLLs only) with llvm-dlltool. Headers: VinceWaterFix's pinned Microsoft trees
(VinceWaterFix/tools/build_native.py require_headers). Run fetch_sdl.py first. Run with -I.
`--twice`: build in two scratch dirs under .run/<phase>/controller, require identical bytes equal to SDL3_SHA256.
A build equal to SDL3_SHA256 is kept as .run/<phase>/controller/SDL3.dll (test_controller.py's default --sdl).
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
_SPEC = importlib.util.spec_from_file_location("scratch", ROOT / "tools/scratch.py")   # -I: no sibling import
_SCRATCH = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_SCRATCH)
SCRATCH = _SCRATCH.SCRATCH                          # .run/<phase>/controller (2.7 T2)
LINK_TIMESTAMP = 1794960000   # = aio/build.py LINK_TIMESTAMP (2026-11-18 00:00 UTC)
SDL3_SHA256 = "447fedb7330688dc5a838233db47ddcc558a9ab5e50eca58f221d4359b6270ab"   # T11.c1, --twice identical
DLL_CHARS = {"DYNAMIC_BASE": 0x40, "NX_COMPAT": 0x100, "NO_SEH": 0x400}   # as the core DLL (aio/build.py DLL_CHARS)
# Imports by DLL (stdcall names keep @N; llvm-dlltool -k strips it from the import name). Inbox Windows DLLs only.
IMPORTS = {
    "gdi32": """BitBlt@36 ChoosePixelFormat@8 CombineRgn@16 CreateBitmap@20 CreateCompatibleBitmap@12 CreateCompatibleDC@4
    CreateDCW@16 CreateDIBSection@24 CreateFontIndirectW@4 CreateRectRgn@16 CreateSolidBrush@4 DeleteDC@4
    DeleteObject@4 DescribePixelFormat@16 GetDIBits@28 GetDeviceCaps@8 GetICMProfileW@12 GetPixelFormat@4
    GetTextExtentPoint32A@16 GetTextMetricsW@8 SelectObject@8 SetPixel@16 SetPixelFormat@12 SwapBuffers@4""".split(),
    "imm32": """ImmAssociateContext@8 ImmGetCandidateListW@16 ImmGetCompositionFontW@8 ImmGetCompositionStringW@16
    ImmGetContext@4 ImmGetIMEFileNameA@12 ImmNotifyIME@16 ImmReleaseContext@8 ImmSetCandidateWindow@8
    ImmSetCompositionStringW@24 ImmSetCompositionWindow@8""".split(),
    "kernel32": """AddVectoredExceptionHandler@8 AttachConsole@4 CancelIo@4 CloseHandle@4 CompareStringA@24 CopyFileExW@24
    CreateDirectoryW@8 CreateEventW@16 CreateFileA@28 CreateFileW@28 CreatePipe@16 CreateProcessW@40
    CreateSemaphoreW@16 CreateThread@24 DeleteCriticalSection@4 DeleteFileW@4 DeviceIoControl@32
    DuplicateHandle@28 EnterCriticalSection@4 EnumResourceNamesW@16 ExitProcess@4 FileTimeToSystemTime@8
    FindClose@4 FindFirstFileExW@24 FindNextFileW@8 FlushFileBuffers@4 FormatMessageA@28 FormatMessageW@28
    FreeEnvironmentStringsW@4 FreeLibrary@4 GenerateConsoleCtrlEvent@8 GetCommandLineW@0 GetConsoleMode@8
    GetCurrentDirectoryW@8 GetCurrentProcess@0 GetCurrentThread@0 GetCurrentThreadId@0 GetEnvironmentStringsW@0
    GetEnvironmentVariableA@12 GetExitCodeProcess@8 GetFileAttributesExW@12 GetFileSizeEx@8 GetFileTime@16
    GetFileType@4 GetLastError@0 GetLocaleInfoA@16 GetLocaleInfoW@16 GetLogicalDrives@0 GetModuleFileNameW@12
    GetModuleHandleExW@12 GetModuleHandleW@4 GetOverlappedResult@16 GetProcAddress@8 GetProcessHeap@0
    GetStdHandle@4 GetSystemInfo@4 GetSystemPowerStatus@4 GetSystemTimeAsFileTime@4 GetTickCount@0 GlobalAlloc@8
    GlobalFree@4 GlobalLock@4 GlobalMemoryStatusEx@4 GlobalSize@4 GlobalUnlock@4 HeapAlloc@12 HeapFree@12
    InitializeCriticalSectionAndSpinCount@8 IsWow64Process@8 LeaveCriticalSection@4 LoadLibraryA@4
    LoadLibraryExW@12 LoadLibraryW@4 LocalFree@4 MoveFileExW@12 MulDiv@12 MultiByteToWideChar@24
    OutputDebugStringW@4 QueryPerformanceCounter@4 QueryPerformanceFrequency@4 RaiseException@16 ReadFile@20
    RegCloseKey@4 RegOpenKeyExW@20 RegQueryValueExW@24 ReleaseSemaphore@12 RemoveDirectoryW@4
    RemoveVectoredExceptionHandler@4 ResetEvent@4 SetEnvironmentVariableA@8 SetErrorMode@4 SetEvent@4
    SetFilePointer@16 SetFilePointerEx@20 SetHandleInformation@12 SetLastError@4 SetNamedPipeHandleState@16
    SetThreadExecutionState@4 SetThreadPriority@8 Sleep@4 SleepEx@8 SystemTimeToFileTime@8
    SystemTimeToTzSpecificLocalTime@12 TerminateProcess@8 TlsAlloc@0 TlsFree@4 TlsGetValue@4 TlsSetValue@8
    TryEnterCriticalSection@4 VerSetConditionMask@16 VerifyVersionInfoW@16 VirtualAlloc@16 VirtualFree@12
    VirtualQuery@12 WaitForMultipleObjects@16 WaitForSingleObject@8 WaitForSingleObjectEx@12
    WideCharToMultiByte@32 WriteConsoleW@20 WriteFile@20 timeBeginPeriod@4 timeEndPeriod@4""".split(),
    "ole32": """CLSIDFromString@8 CoCreateInstance@20 CoInitializeEx@8 CoTaskMemFree@4 CoUninitialize@0 OleInitialize@4
    OleUninitialize@0 PropVariantClear@4 RegisterDragDrop@8 ReleaseStgMedium@4 RevokeDragDrop@4""".split(),
    "oleaut32": """SysFreeString@4""".split(),
    "setupapi": """CM_Get_Device_IDA@16 CM_Get_Parent@12 CM_Locate_DevNodeA@12 SetupDiDestroyDeviceInfoList@4
    SetupDiEnumDeviceInfo@12 SetupDiGetClassDevsA@16 SetupDiGetDeviceInstanceIdA@20
    SetupDiGetDeviceRegistryPropertyW@28""".split(),
    "shell32": """CommandLineToArgvW@8 DragAcceptFiles@8 DragFinish@4 DragQueryFileW@16 SHBrowseForFolderW@4
    SHGetFolderPathW@20 SHGetPathFromIDListW@8 ShellExecuteW@24 Shell_NotifyIconW@8""".split(),
    "user32": """AdjustWindowRectEx@16 AttachThreadInput@12 BeginPaint@8 CallNextHookEx@16 CallWindowProcW@20
    ChangeDisplaySettingsExW@20 CheckMenuItem@12 ClientToScreen@8 ClipCursor@4 CloseClipboard@0
    CreateIconFromResource@16 CreateIconFromResourceEx@28 CreateIconIndirect@4 CreatePopupMenu@0
    CreateWindowExA@48 CreateWindowExW@48 DefWindowProcW@16 DeleteMenu@12 DestroyCursor@4 DestroyIcon@4
    DestroyMenu@4 DestroyWindow@4 DialogBoxIndirectParamW@20 DispatchMessageW@4 DrawTextW@20 EmptyClipboard@0
    EnableMenuItem@12 EnableWindow@8 EndDialog@8 EndPaint@8 EnumClipboardFormats@4 EnumDisplayDevicesW@16
    EnumDisplayMonitors@16 EnumDisplaySettingsW@12 EnumWindows@8 FillRect@12 FlashWindowEx@4 GetAsyncKeyState@4
    GetClassInfoExW@12 GetClientRect@8 GetClipCursor@4 GetClipboardData@4 GetClipboardFormatNameA@12
    GetClipboardSequenceNumber@0 GetCursorPos@4 GetDC@4 GetDesktopWindow@0 GetDlgItem@8 GetDoubleClickTime@0
    GetFocus@0 GetForegroundWindow@0 GetKeyState@4 GetKeyboardLayout@4 GetKeyboardState@4 GetMenu@4
    GetMenuItemInfoW@16 GetMessageA@16 GetMessageExtraInfo@0 GetMessagePos@0 GetMessageTime@0 GetMessageW@16
    GetMonitorInfoW@8 GetPropW@8 GetQueueStatus@4 GetRawInputBuffer@12 GetRawInputData@20
    GetRawInputDeviceInfoA@16 GetRawInputDeviceList@12 GetSystemMetrics@4 GetUpdateRect@12 GetWindowLongW@8
    GetWindowPlacement@8 GetWindowRect@8 GetWindowTextLengthW@4 GetWindowTextW@12 GetWindowThreadProcessId@8
    InsertMenuW@20 IntersectRect@12 IsClipboardFormatAvailable@4 IsIconic@4 IsWindow@4 IsZoomed@4 KillTimer@8
    LoadCursorW@8 LoadIconW@8 MapVirtualKeyW@8 MessageBoxA@16 MonitorFromPoint@12 MonitorFromWindow@8
    MsgWaitForMultipleObjects@20 OpenClipboard@4 PeekMessageW@20 PostMessageW@16 PostThreadMessageW@16
    PtInRect@12 RegisterClassExA@4 RegisterClassExW@4 RegisterClassW@4 RegisterClipboardFormatW@4
    RegisterDeviceNotificationW@12 RegisterRawInputDevices@12 RegisterWindowMessageA@4 RegisterWindowMessageW@4
    ReleaseCapture@0 ReleaseDC@8 RemovePropW@8 ScreenToClient@8 SendMessageW@16 SetActiveWindow@4 SetCapture@4
    SetClipboardData@8 SetCursor@4 SetCursorPos@8 SetFocus@4 SetForegroundWindow@4 SetLayeredWindowAttributes@16
    SetMenuItemInfoW@16 SetParent@8 SetPropW@12 SetRectEmpty@4 SetTimer@16 SetWindowLongW@12 SetWindowPos@28
    SetWindowRgn@12 SetWindowTextW@8 SetWindowsHookExW@16 ShowWindow@8 SystemParametersInfoA@16
    SystemParametersInfoW@16 ToUnicode@24 TrackMouseEvent@4 TrackPopupMenu@28 TranslateMessage@4
    UnhookWindowsHookEx@4 UnregisterClassA@8 UnregisterClassW@8 UnregisterDeviceNotification@4 ValidateRect@8""".split(),
    "version": """GetFileVersionInfoA@16 GetFileVersionInfoSizeA@8 VerQueryValueA@16""".split(),
}
GUIDS = ("CLSID_TaskbarList", "IID_IAgileObject", "IID_IDropTarget", "IID_IMarshal", "IID_IShellItem",
         "IID_ITaskbarList3", "IID_IUnknown")   # + GUID_NULL (zero): uuid.lib's, which CMake links


def _load(name, path):
    # By path, without touching sys.path (C21).
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build(work, bin_dir):
    """Build SDL3.dll with every intermediate under work (absolute LLVM tools from bin_dir); return its bytes."""
    def tool(name):
        return str(Path(bin_dir) / (name + ".exe"))

    native = _load("build_native", REPO / "VinceWaterFix/tools/build_native.py")
    native.require_toolchain(tool)
    native.require_headers()
    fetch = _load("fetch_sdl", ROOT / "tools/fetch_sdl.py")
    archive = fetch.verify_archive()
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tar:
        tar.extractall(work, filter="data")
    sdl = work / "SDL3-3.4.20"
    if (sdl / "REVISION.txt").read_text().strip() != fetch.REVISION:
        raise ValueError(f"SDL REVISION.txt is not {fetch.REVISION}")
    # The one clang wall in upstream's no-libc source: clang rejects the static const inside the naked
    # _ftoul2_legacy ("non-ASM statement in naked function"; upstream's no-libc build is MSVC-only, CMakeLists.txt
    # `MSVC AND NOT MSVC_CLANG`). Move that line to file scope just above the function; nothing else changes.
    mslibc = sdl / "src/stdlib/SDL_mslibc.c"
    text = mslibc.read_text(encoding="utf-8")
    constant = "    static const Uint64 LLONG_MAX_PLUS_ONE = 0x43e0000000000000ULL;\n"
    function = "void __declspec(naked) _ftoul2_legacy()\n{\n"
    if text.count(constant) != 1 or text.count(function + constant) != 1:
        raise ValueError("SDL_mslibc.c is not the expected 3.4.20 source")
    mslibc.write_text(text.replace(function + constant, constant.strip() + "\n" + function), encoding="utf-8",
                      newline="")
    project = sdl / "VisualC/SDL"
    namespace = {"m": "http://schemas.microsoft.com/developer/msbuild/2003"}
    tree = ET.parse(project / "SDL.vcxproj")
    sources = [(project / item.get("Include").replace("\\", "/")).resolve()
               for item in tree.getroot().iterfind(".//m:ClCompile[@Include]", namespace)]
    # Our SDL_build_config.h, first on the path: upstream's, minus HAVE_LIBC (its windows config defines it to 1 when
    # undefined; -DHAVE_LIBC=0 skips the libc block, the #undef gives SDL's no-libc paths their !defined(HAVE_LIBC)).
    config = work / "config"
    config.mkdir(exist_ok=True)
    (config / "SDL_build_config.h").write_text(
        f'#include "{(sdl / "include/build_config/SDL_build_config.h").as_posix()}"\n#undef HAVE_LIBC\n')
    headers = native.ROOT / "build/dependencies"
    # The SDK's winrt tree (roapi.h, windows.gaming.input.h) is not among water's extracted trees: extract it into
    # work from the same pinned windows-sdk.nupkg (require_headers checked its sha256).
    fetch_headers = _load("fetch_build_headers", REPO / "VinceWaterFix/tools/fetch_build_headers.py")
    fetch_headers.extract(headers / "windows-sdk.nupkg", "c/Include/10.0.28000.0/winrt/", work / "winrt")
    system = [headers / tree for tree in ("msvc-headers",) + native.HEADER_TREES[:3]] + [work / "winrt"]
    # VisualC Release|Win32: DLL_EXPORT;NDEBUG;_WINDOWS, /utf-8 (clang's default), /GS-; CMake no-libc adds
    # /Gs1048576. Its /arch:SSE is not taken: -mno-sse2 breaks clang's MMX intrinsics (SDL_blit_A.c, "requires
    # target feature 'sse2'"); clang's i686-msvc default (pentium4, SSE2) is MSVC's own x86 default, /arch:SSE2.
    # SDL_VENDOR_INFO="libsdl.org" (VisualC/SDL/Directory.Build.props) is left out: this is not a libsdl.org build.
    # -fno-builtin-strlen/wcslen: else clang turns SDL's own string loops back into CRT strlen/wcslen calls.
    flags = ["--target=i686-pc-windows-msvc", "-fms-compatibility-version=19.44", "-O2",
             "-fno-builtin-strlen", "-fno-builtin-wcslen", "-fno-stack-protector", "-mstack-probe-size=1048576", "-nostdlibinc", "-w",
             f"-ffile-prefix-map={work.as_posix()}=.", f"-ffile-prefix-map={work}=.",
             "-DDLL_EXPORT", "-DNDEBUG", "-D_WINDOWS", "-DHAVE_LIBC=0",
             "-I", str(config), "-I", str(sdl / "include"), "-I", str(sdl / "include/build_config"),
             "-I", str(sdl / "src"), "-I", str(sdl / "src/core/windows")]
    for directory in system:
        flags += ["-idirafter", str(directory)]
    objects = work / "obj"
    objects.mkdir(exist_ok=True)
    # No-libc extras CMake adds and VisualC (a libc build) lacks: SDL's libm (src/libm/*.c, CMake's SDL_uclibc static
    # library) and the uuid.lib GUIDs SDL references, defined from the pinned SDK headers by __uuidof (constinit:
    # constant data, no CRT initializer).
    libm = [path.resolve() for path in sorted((sdl / "src/libm").glob("*.c")) if path.resolve() not in sources]
    guids = work / "sdl_guids.cpp"
    guids.write_text("#include <windows.h>\n#include <objidl.h>\n#include <oleidl.h>\n#include <shobjidl.h>\n"
                     'extern "C" {\nextern constinit const GUID GUID_NULL = {};\n' +
                     "".join(f"extern constinit const GUID {name} = __uuidof({name.split('_', 1)[1]});\n"
                             for name in GUIDS) + "}\n")

    def compile_one(source):
        relative = source.relative_to(sdl / "src" if source.is_relative_to(sdl) else work).as_posix()
        target = objects / (relative.replace("/", "__") + ".obj")
        driver = tool("clang++") if source.suffix == ".cpp" else tool("clang")
        language = ["-std=c++20", "-fno-exceptions", "-fno-rtti"] if source.suffix == ".cpp" else ["-std=gnu11"]
        result = subprocess.run([driver, *flags, *language, "-c", str(source), "-o", str(target)],
                                capture_output=True, text=True)
        return target, (f"compile {relative} failed:\n{result.stderr[-2000:]}" if result.returncode else None)

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        results = list(pool.map(compile_one, sources + [guids] + libm))
    errors = [error for _, error in results if error]
    if errors:
        raise RuntimeError(f"{len(errors)} of {len(results)} sources failed:\n" + "\n".join(errors[:4]))
    compiled = [target for target, _ in results[:len(sources) + 1]]
    uclibc = work / "SDL_uclibc.lib"
    subprocess.run([tool("llvm-lib"), "/out:" + str(uclibc), *[str(target) for target, _ in results[len(sources) + 1:]]],
                   check=True)
    # version.rc: preprocess with the pinned clang against the pinned SDK headers, then llvm-rc -no-preprocess.
    rc = work / "version.rc.i"
    subprocess.run([tool("clang"), "--target=i686-pc-windows-msvc", "-nostdlibinc", "-E", "-P", "-xc",
                    "-DRC_INVOKED", "-DNDEBUG", *[a for d in system for a in ("-idirafter", str(d))],
                    str(sdl / "src/core/windows/version.rc"), "-o", str(rc)], check=True)
    resource = work / "version.res"
    subprocess.run([tool("llvm-rc"), "-no-preprocess", "/fo", str(resource), str(rc)], check=True)
    libraries = []
    for library, exports in sorted(IMPORTS.items()):
        definition = work / (library + ".def")
        definition.write_text("LIBRARY " + library + ".dll\nEXPORTS\n" + "\n".join(exports) + "\n")
        target = work / (library + ".lib")
        subprocess.run([tool("llvm-dlltool"), "-m", "i386", "-k", "-d", str(definition), "-l", str(target)], check=True)
        libraries.append(str(target))
    dll = work / "SDL3.dll"
    result = subprocess.run([tool("lld-link"), "/dll", "/nodefaultlib", f"/timestamp:{LINK_TIMESTAMP}", "/release",
                             "/machine:x86", "/subsystem:windows", "/entry:_DllMainCRTStartup@12",
                             "/out:" + str(dll), *map(str, compiled), str(resource), str(uclibc), *libraries],
                            capture_output=True, text=True)
    if result.returncode:
        (work / "link.log").write_text(result.stdout + result.stderr)
        raise RuntimeError(f"link failed ({work / 'link.log'}):\n{(result.stdout + result.stderr)[-3000:]}")
    check_pe(dll)
    return dll.read_bytes()


def check_pe(dll):
    """SafeSEH/NX/ASLR as the core DLL (C0013) and imports from IMPORTS' DLLs only."""
    import pefile
    pe = pefile.PE(data=dll.read_bytes())   # from bytes: a mapped file would block the scratch dir's deletion
    chars = pe.OPTIONAL_HEADER.DllCharacteristics
    missing = [name for name, bit in DLL_CHARS.items() if not chars & bit]
    if missing:
        raise ValueError(f"SDL3.dll DllCharacteristics {chars:#x} lacks {missing}")
    names = {entry.dll.decode().lower() for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])}
    if names != {library + ".dll" for library in IMPORTS}:
        raise ValueError(f"SDL3.dll imports {sorted(names)}, expected {sorted(IMPORTS)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--twice", action="store_true", help="build in two scratch dirs; require identical, pinned")
    parser.add_argument("--keep", action="store_true", help="keep the scratch dirs (diagnosis)")
    args = parser.parse_args()
    bin_dir = _load("toolchain", REPO / "aio/toolchain.py").LLVM_BIN
    digests = []
    kept = None
    for index in range(2 if args.twice else 1):
        work = SCRATCH / f"sdl-build-{index}"
        shutil.rmtree(work, ignore_errors=True)
        start = time.monotonic()
        try:
            data = build(work, bin_dir)
        finally:
            if not args.keep:
                shutil.rmtree(work)
        digests.append(hashlib.sha256(data).hexdigest())
        if digests[-1] == SDL3_SHA256:   # 2.7 T2: the pinned build is kept for the host tests; never a differing one
            kept = data
        print(f"build {index}: SDL3.dll {len(data)} B sha256 {digests[-1]} ({time.monotonic() - start:.0f} s)")
    if kept is not None:
        SCRATCH.mkdir(parents=True, exist_ok=True)
        (SCRATCH / "SDL3.dll").write_bytes(kept)
        print(f"kept {(SCRATCH / 'SDL3.dll').relative_to(REPO).as_posix()}")
    if len(set(digests)) != 1:
        raise SystemExit("FAIL: the two builds differ")
    if digests[0] != SDL3_SHA256:
        raise SystemExit(f"FAIL: sha256 {digests[0]} is not the pin {SDL3_SHA256 or '(unset)'}")
    print(f"ok SDL3.dll {digests[0]}")


if __name__ == "__main__":
    main()
