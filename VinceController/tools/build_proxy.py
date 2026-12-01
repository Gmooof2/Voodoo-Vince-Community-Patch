"""Build VinceController's xinput9_1_0.dll (2.5 T11.c2).

Chameleon2606's src/xinput_proxy.c stays verbatim (sha256-pinned); our changes are the exact-match REPLACEMENTS below,
each asserted to match once, applied in memory. Pinned LLVM 23.1.3 and VinceWaterFix's pinned header trees
(build_native.py require_toolchain/require_headers), no CRT: kernel32 only. Exports/ordinals = his src/xinput9_1_0.def
plus OUR_EXPORTS (T36.c2: VinceControllerPadType; T41.c1: VinceControllerPadTypeLive).
--twice builds in two scratch dirs under .run/<phase>/controller/, asserts identical bytes and the pin, deletes the scratch.
"""
import argparse
import hashlib
import importlib.util
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]          # VinceController/
REPO = ROOT.parent
SOURCE = ROOT / "src/xinput_proxy.c"
SOURCE_SHA256 = "751942aeb2444fed9b74e2c7ffbdfb27001044763f3ac1562afa633dda5deac6"   # his release zip
DEF = ROOT / "src/xinput9_1_0.def"
DEF_SHA256 = "bbe9b02caddfd367125684e09f0ae06b294b6f4c56d09985a6a4ffb1a24db7fb"
PROXY_SHA256 = "052a99051a1799cd143ed2eb72efe8d2abf5cf3c19e9e2b49054334b475ed1fa"   # the shipped build (test=False); was 18b429b9… (before 2.8 T3.c1 VERSIONINFO 3.0.0), 29a4b8f2… (before T52.c1 forward-mode merge), 00310c88… (before T44.c3 idle-stick rule), e3d367d5… (before T44.c1 stick hand-over), e1d9a263… (before T41.c1 VinceControllerPadTypeLive), f62efa4f… (before T36.c2 VinceControllerPadType), ed284bd7… (before T33.c1 merge), 78a5f51a… (T11.c2, version.rc 1.0.0)
_SPEC = importlib.util.spec_from_file_location("scratch", ROOT / "tools/scratch.py")   # -I: no sibling import
_SCRATCH = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_SCRATCH)
SCRATCH = _SCRATCH.SCRATCH                          # .run/<phase>/controller (2.7 T2)
LINK_TIMESTAMP = "1794960000"   # = VinceWaterFix/tools/build_native.py, aio/build.py LINK_TIMESTAMP

# (what, old, new): each old must occur exactly once in his source.
REPLACEMENTS = [
    ("no CRT: own mem*/udiv64/path_join instead of stdio/stdarg/string",
     "#include <stdio.h>\n#include <stdarg.h>\n#include <string.h>\n",
     r"""/* VinceController T11: no CRT (kernel32 only); was <stdio.h> <stdarg.h> <string.h>. The compiler may emit
 * memset/memcpy/memcmp calls itself, so they are defined here; volatile keeps them from becoming calls to themselves. */
void *__cdecl memset(void *d, int c, size_t n)
{
    volatile unsigned char *p = (volatile unsigned char *)d;
    while (n--) *p++ = (unsigned char)c;
    return d;
}

void *__cdecl memcpy(void *d, const void *s, size_t n)
{
    volatile unsigned char *p = (volatile unsigned char *)d;
    const volatile unsigned char *q = (const volatile unsigned char *)s;
    while (n--) *p++ = *q++;
    return d;
}

int __cdecl memcmp(const void *a, const void *b, size_t n)
{
    const volatile unsigned char *p = (const volatile unsigned char *)a, *q = (const volatile unsigned char *)b;
    for (; n; n--, p++, q++)
        if (*p != *q) return *p < *q ? -1 : 1;
    return 0;
}

/* VinceController T11: x86 without CRT has no _aulldiv: shift-subtract 64-bit division */
static ULONGLONG udiv64(ULONGLONG n, ULONGLONG d)
{
    ULONGLONG q = 0, r = 0;
    int i;
    for (i = 63; i >= 0; i--) {
        r = (r << 1) | ((n >> i) & 1);
        if (r >= d) { r -= d; q |= 1ULL << i; }
    }
    return q;
}

/* VinceController T11: bounded wide join; 0 when dir is empty (unusable) or the result would not fit */
static int path_join(WCHAR *out, const WCHAR *dir, const WCHAR *name)
{
    int n = 0;
    if (!dir[0]) return 0;
    while (*dir) { if (n >= MAX_PATH - 1) return 0; out[n++] = *dir++; }
    while (*name) { if (n >= MAX_PATH - 1) return 0; out[n++] = *name++; }
    out[n] = 0;
    return 1;
}
"""),
    ("wide proxy dir",
     "static char             g_dir[MAX_PATH];\n",
     "static WCHAR            g_dir[MAX_PATH];   /* VinceController T11: wide (was char); empty = unusable -> forward */\n"),
    ("Log default 0",
     "static int g_log           = 1;\n",
     "static int g_log           = 0;   /* VinceController T11: default off (was 1) */\n"),
    ("stand-down state: XInputGetCapabilitiesEx per SDL_xinput.h",
     "static PFN_XGetDSound real_GetDSound;\n",
     r"""static PFN_XGetDSound real_GetDSound;

/* VinceController T11: Steam stand-down. XInputGetCapabilitiesEx = xinput1_4 ordinal 108, signature and struct
 * per SDL 3.4.20 src/core/windows/SDL_xinput.h (first argument must be 1). */
typedef struct {
    XINPUT_CAPABILITIES Capabilities;
    WORD  VendorId;
    WORD  ProductId;
    WORD  ProductVersion;
    WORD  unk1;
    DWORD unk2;
} XINPUT_CAPABILITIES_EX;
typedef DWORD (WINAPI *PFN_XGetCapsEx)(DWORD, DWORD, DWORD, XINPUT_CAPABILITIES_EX *);
static PFN_XGetCapsEx real_GetCapsEx;
static LONGLONG       g_lastSteamCheck;
"""),
    ("vlog: own bounded formatter, CreateFileW append",
     r"""static void vlog(const char *fmt, ...)
{
    char path[MAX_PATH];
    FILE *f;
    va_list ap;
    SYSTEMTIME t;

    if (!g_log) return;
    _snprintf(path, sizeof(path), "%svince_controller.log", g_dir);
    path[sizeof(path) - 1] = 0;
    f = fopen(path, "a");
    if (!f) return;
    GetLocalTime(&t);
    fprintf(f, "[%02d:%02d:%02d.%03d] ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
    va_start(ap, fmt);
    vfprintf(f, fmt, ap);
    va_end(ap);
    fputc('\n', f);
    fclose(f);
}
""",
     r"""/* VinceController T11: no CRT: bounded formatter (%s %ls %d %u %x %p, l ignored, 0-padded width) and a
 * CreateFileW append; was _snprintf + fopen/vfprintf. */
typedef struct { char *p, *end; } vc_out;

static void out_c(vc_out *o, char c) { if (o->p < o->end) *o->p++ = c; }

static void out_s(vc_out *o, const char *s)
{
    if (!s) s = "(null)";
    while (*s) out_c(o, *s++);
}

static void out_ws(vc_out *o, const WCHAR *s)
{
    int n;
    if (!s) { out_s(o, "(null)"); return; }
    n = WideCharToMultiByte(CP_UTF8, 0, s, -1, o->p, (int)(o->end - o->p), NULL, NULL);
    if (n > 0) { o->p += n - 1; return; }   /* n counts the terminator */
    for (; *s; s++) out_c(o, *s < 0x80 ? (char)*s : '?');
}

static void out_u(vc_out *o, unsigned long v, unsigned long base, int width)
{
    char t[12];
    int n = 0;
    do { t[n++] = "0123456789abcdef"[v % base]; v /= base; } while (v);
    for (; width > n; width--) out_c(o, '0');
    while (n) out_c(o, t[--n]);
}

static void vc_format(vc_out *o, const char *fmt, __builtin_va_list ap)
{
    while (*fmt) {
        int width = 0, wide = 0;
        if (*fmt != '%') { out_c(o, *fmt++); continue; }
        fmt++;
        while (*fmt >= '0' && *fmt <= '9') width = width * 10 + (*fmt++ - '0');
        while (*fmt == 'l') { wide = 1; fmt++; }
        switch (*fmt) {
        case 0: return;
        case 's':
            if (wide) out_ws(o, __builtin_va_arg(ap, const WCHAR *));
            else out_s(o, __builtin_va_arg(ap, const char *));
            break;
        case 'd': {
            long v = __builtin_va_arg(ap, long);
            if (v < 0) { out_c(o, '-'); out_u(o, 0ul - (unsigned long)v, 10, width > 1 ? width - 1 : 0); }
            else out_u(o, (unsigned long)v, 10, width);
            break;
        }
        case 'u': out_u(o, __builtin_va_arg(ap, unsigned long), 10, width); break;
        case 'x': out_u(o, __builtin_va_arg(ap, unsigned long), 16, width); break;
        case 'p': out_u(o, (unsigned long)(ULONG_PTR)__builtin_va_arg(ap, void *), 16, 8); break;
        default: out_c(o, '%'); out_c(o, *fmt); break;
        }
        fmt++;
    }
}

static void vc_appendf(vc_out *o, const char *fmt, ...)
{
    __builtin_va_list ap;
    __builtin_va_start(ap, fmt);
    vc_format(o, fmt, ap);
    __builtin_va_end(ap);
}

static void vlog(const char *fmt, ...)
{
    WCHAR path[MAX_PATH];
    char line[1024];
    vc_out o;
    __builtin_va_list ap;
    SYSTEMTIME t;
    HANDLE f;
    DWORD written;

    if (!g_log || !path_join(path, g_dir, L"vince_controller.log")) return;
    o.p = line;
    o.end = line + sizeof(line) - 2;   /* room for CR LF */
    GetLocalTime(&t);
    vc_appendf(&o, "[%02u:%02u:%02u.%03u] ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
    __builtin_va_start(ap, fmt);
    vc_format(&o, fmt, ap);
    __builtin_va_end(ap);
    *o.p++ = '\r';
    *o.p++ = '\n';
    f = CreateFileW(path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS,
                    FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) return;
    WriteFile(f, line, (DWORD)(o.p - line), &written, NULL);
    CloseHandle(f);
}
"""),
    ("now_ms without _alldiv",
     "    return (c.QuadPart * 1000) / g_qpcFreq;\n",
     "    /* VinceController T11: no CRT, no _alldiv; was (c.QuadPart * 1000) / g_qpcFreq */\n"
     "    return (LONGLONG)udiv64((ULONGLONG)c.QuadPart * 1000, (ULONGLONG)g_qpcFreq);\n"),
    ("load_settings: wide ini path, Log default 0",
     r"""    char ini[MAX_PATH], buf[32];
    _snprintf(ini, sizeof(ini), "%svince_controller.ini", g_dir);
    ini[sizeof(ini) - 1] = 0;

    GetPrivateProfileStringA("Controller", "ButtonLayout", "position", buf, sizeof(buf), ini);
    g_layoutByLabel = (_stricmp(buf, "label") == 0);
    g_swapFace = GetPrivateProfileIntA("Controller", "SwapFaceButtons", 0, ini) != 0;
    g_rumble   = GetPrivateProfileIntA("Controller", "Rumble", 1, ini) != 0;
    g_log      = GetPrivateProfileIntA("Controller", "Log", 1, ini) != 0;
""",
     r"""    /* VinceController T11: wide (was the A functions, _stricmp); unusable path keeps the defaults; Log default 0 (was 1) */
    WCHAR ini[MAX_PATH], buf[32];
    if (!path_join(ini, g_dir, L"vince_controller.ini")) return;

    GetPrivateProfileStringW(L"Controller", L"ButtonLayout", L"position", buf, 32, ini);
    g_layoutByLabel = (lstrcmpiW(buf, L"label") == 0);
    g_swapFace = GetPrivateProfileIntW(L"Controller", L"SwapFaceButtons", 0, ini) != 0;
    g_rumble   = GetPrivateProfileIntW(L"Controller", L"Rumble", 1, ini) != 0;
    g_log      = GetPrivateProfileIntW(L"Controller", L"Log", 0, ini) != 0;
"""),
    ("load_real_xinput: wide System32 paths, LOAD_LIBRARY_SEARCH_SYSTEM32, ordinal 108; test hook",
     r"""    static const char *names[] = { "\\xinput1_4.dll", "\\xinput1_3.dll", "\\xinput9_1_0.dll" };
    char sys[MAX_PATH], path[MAX_PATH];
    HMODULE h = NULL;
    int i;

    if (!GetSystemDirectoryA(sys, sizeof(sys))) return;
    for (i = 0; i < 3 && !h; i++) {
        _snprintf(path, sizeof(path), "%s%s", sys, names[i]);
        path[sizeof(path) - 1] = 0;
        h = LoadLibraryA(path);
        if (h == g_self) { FreeLibrary(h); h = NULL; }
    }
    if (!h) { vlog("Fallback: could not load system XInput"); return; }
""",
     r"""    /* VinceController T11: wide full System32 paths loaded with LOAD_LIBRARY_SEARCH_SYSTEM32 (was LoadLibraryA),
     * same order; host tests (VINCE_CTL_TEST builds only) load the fake named by an environment variable. */
    WCHAR path[MAX_PATH];
    HMODULE h = NULL;
#ifdef VINCE_CTL_TEST
    DWORD n = GetEnvironmentVariableW(L"VINCE_CTL_TEST_XINPUT", path, MAX_PATH);
    if (n && n < MAX_PATH)
        h = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
#else
    static const WCHAR *names[] = { L"\\xinput1_4.dll", L"\\xinput1_3.dll", L"\\xinput9_1_0.dll" };
    WCHAR sys[MAX_PATH];
    UINT n = GetSystemDirectoryW(sys, MAX_PATH);
    int i;

    for (i = 0; n && n < MAX_PATH && i < 3 && !h; i++) {
        if (!path_join(path, sys, names[i])) continue;
        h = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (h == g_self) { FreeLibrary(h); h = NULL; }
    }
#endif
    if (!h) { vlog("Fallback: could not load system XInput"); return; }
"""),
    ("load_real_xinput: XInputGetCapabilitiesEx, log line",
     "    vlog(\"Fallback: using system XInput (%s)\", path);\n",
     "    /* VinceController T11: plus XInputGetCapabilitiesEx by ordinal; loaded first now, so not \"Fallback\" */\n"
     "    real_GetCapsEx = (PFN_XGetCapsEx)GetProcAddress(h, (LPCSTR)(ULONG_PTR)108);\n"
     "    vlog(\"System XInput: %ls (XInputGetCapabilitiesEx %s)\", path, real_GetCapsEx ? \"present\" : \"absent\");\n"),
    ("load_sdl: wide full path, search restricted to the proxy dir + System32",
     r"""    char path[MAX_PATH];
    HMODULE h;

    _snprintf(path, sizeof(path), "%sSDL3.dll", g_dir);
    path[sizeof(path) - 1] = 0;
    h = LoadLibraryExA(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!h) { vlog("Could not load %s (error %lu)", path, GetLastError()); return 0; }
""",
     r"""    /* VinceController T11: wide full path, dependency search restricted to the proxy dir + System32
     * (was LoadLibraryExA, LOAD_WITH_ALTERED_SEARCH_PATH); no usable proxy dir -> no SDL */
    WCHAR path[MAX_PATH];
    char path8[3 * MAX_PATH];
    HMODULE h;

    if (!path_join(path, g_dir, L"SDL3.dll")) { vlog("No usable proxy folder: SDL3.dll not loaded"); return 0; }
    h = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!h) { vlog("Could not load %ls (error %lu)", path, GetLastError()); return 0; }
"""),
    ("load_sdl: wide gamecontrollerdb.txt path, UTF-8 for SDL",
     r"""    _snprintf(path, sizeof(path), "%sgamecontrollerdb.txt", g_dir);
    path[sizeof(path) - 1] = 0;
    if (GetFileAttributesA(path) != INVALID_FILE_ATTRIBUTES) {
        int n = sdl.AddGamepadMappingsFromFile(path);
""",
     r"""    /* VinceController T11: wide path; SDL takes UTF-8 */
    if (path_join(path, g_dir, L"gamecontrollerdb.txt") && GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES &&
        WideCharToMultiByte(CP_UTF8, 0, path, -1, path8, sizeof(path8), NULL, NULL) > 0) {
        int n = sdl.AddGamepadMappingsFromFile(path8);
"""),
    ("ensure_init: system XInput first, Steam stand-down, signal log, decision line",
     r"""        load_settings();
        vlog("---- Vince controller proxy starting (layout=%s, swap=%d, rumble=%d) ----",
             g_layoutByLabel ? "label" : "position", g_swapFace, g_rumble);
        if (load_sdl()) {
            vlog("SDL3 initialised");
            g_initState = 1;
        } else {
            load_real_xinput();
            g_initState = 2;
        }
""",
     r"""        int steam;
        load_settings();
        vlog("---- Vince controller proxy starting (layout=%s, swap=%d, rumble=%d) ----",
             g_layoutByLabel ? "label" : "position", g_swapFace, g_rumble);
        /* VinceController T11: system XInput first; a Steam virtual pad -> forward mode, SDL3.dll never loaded
         * (was: SDL first, system XInput only as the fallback) */
        load_real_xinput();
        steam = steam_pad_user(g_log);
        if (g_log) log_signals();
        if (steam >= 0) {
            vlog("Decision: forward to system XInput (Steam virtual pad on user %d)", steam);
            g_initState = 2;
        } else if (load_sdl()) {
            vlog("SDL3 initialised");
            vlog("Decision: SDL3");
            g_lastSteamCheck = now_ms();
            g_initState = 1;
        } else {
            vlog("Decision: forward to system XInput (SDL3 unavailable)");
            g_initState = 2;
        }
"""),
    ("Steam detection and signal log, before ensure_init",
     "static void ensure_init(void)\n",
     r"""/* VinceController T11: Steam Input's virtual pad as the system XInput reports it (VID 0x28DE PID 0x11FF, SDL's own
 * test). Returns the first such user or -1; logit logs every user's answer (signal log). */
static int steam_pad_user(int logit)
{
    XINPUT_CAPABILITIES_EX caps;
    DWORD u, r;
    int found = -1;

    if (!real_GetCapsEx) {
        if (logit) vlog("Signal: XInputGetCapabilitiesEx unavailable");
        return -1;
    }
    for (u = 0; u < XUSER_MAX_COUNT; u++) {
        memset(&caps, 0, sizeof(caps));
        r = real_GetCapsEx(1, u, 0, &caps);
        if (logit) {
            if (r == ERROR_SUCCESS) vlog("Signal: user %u caps VID %04x PID %04x", u, caps.VendorId, caps.ProductId);
            else vlog("Signal: user %u caps error %u", u, r);
        }
        if (r == ERROR_SUCCESS && caps.VendorId == 0x28DE && caps.ProductId == 0x11FF && found < 0) found = (int)u;
    }
    return found;
}

/* VinceController T11: [slot N] sections in the file SteamVirtualGamepadInfo names; -1 when unreadable */
static int count_slots(const WCHAR *path)
{
    static char buf[65536];
    HANDLE f;
    DWORD got = 0, i;
    int count = 0;

    f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING,
                    FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) return -1;
    if (!ReadFile(f, buf, sizeof(buf), &got, NULL)) got = 0, count = -1;
    CloseHandle(f);
    for (i = 0; i + 5 <= got; i++)
        if (buf[i] == '[' && (buf[i + 1] | 0x20) == 's' && (buf[i + 2] | 0x20) == 'l' &&
            (buf[i + 3] | 0x20) == 'o' && (buf[i + 4] | 0x20) == 't')
            count++;
    return count;
}

/* VinceController T11: Steam signals, Log=1 only; the environment is read here and nowhere else, but for
 * SteamVirtualGamepadInfo read once more by vgi_check (T41, forward mode's PadTypeLive) */
static void log_signals(void)
{
    static const WCHAR *vars[] = {
        L"SteamVirtualGamepadInfo", L"SteamVirtualGamepadInfo_Proton", L"SDL_GAMECONTROLLER_IGNORE_DEVICES",
        L"SDL_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT", L"SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD",
        L"SteamAppId", L"SteamGameId", L"SteamClientLaunch", L"SteamOverlayGameId" };
    static WCHAR val[32768];
    WCHAR mod[MAX_PATH];
    HMODULE m;
    FARPROC own;
    DWORD i, n;

    for (i = 0; i < sizeof(vars) / sizeof(vars[0]); i++) {
        SetLastError(0);
        n = GetEnvironmentVariableW(vars[i], val, 32768);
        if (!n) {
            vlog("Signal: env %ls %s", vars[i], GetLastError() == ERROR_ENVVAR_NOT_FOUND ? "absent" : "empty");
            continue;
        }
        if (n >= 32768) { vlog("Signal: env %ls present, over 32767 chars", vars[i]); continue; }
        if (i == 0) {
            int slots = count_slots(val);
            if (slots < 0) vlog("Signal: SteamVirtualGamepadInfo file unreadable");
            else vlog("Signal: SteamVirtualGamepadInfo file has %d [slot] sections", slots);
        }
        if (n > 200) val[200] = 0;
        vlog("Signal: env %ls = %ls%s", vars[i], val, n > 200 ? " (truncated)" : "");
    }
    vlog("Signal: GameOverlayRenderer.dll %s",
         GetModuleHandleW(L"GameOverlayRenderer.dll") ? "loaded" : "not loaded");
    own = GetProcAddress(g_self, "XInputGetState");
    vlog("Signal: own XInputGetState first byte %02x (%s)", own ? *(const BYTE *)own : 0u,
         own && *(const BYTE *)own == 0xE9 ? "patched" : "not patched");
    if (real_GetState &&
        GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           (LPCWSTR)real_GetState, &m) &&
        (n = GetModuleFileNameW(m, mod, MAX_PATH)) != 0 && n < MAX_PATH)
        vlog("Signal: system XInputGetState %p in %ls", real_GetState, mod);
    else
        vlog("Signal: system XInputGetState %p, owning module unknown", real_GetState);
}

static void ensure_init(void)
"""),
    ("update_pads: re-check Steam every 3 s, one-way switch to forward",
     "    if (t - g_lastUpdate < 2 && g_lastUpdate) return;\n    g_lastUpdate = t;\n",
     r"""    if (g_initState != 1) return;   /* VinceController T11: stood down */
    if (t - g_lastUpdate < 2 && g_lastUpdate) return;
    g_lastUpdate = t;

    /* VinceController T11: Steam Input may start after us: re-check every 3 s; on detection stop rumble, close the
     * pads and switch one-way to forward mode */
    if (t - g_lastSteamCheck >= 3000) {
        int steam;
        g_lastSteamCheck = t;
        steam = steam_pad_user(0);
        if (steam >= 0) {
            for (i = 0; i < XUSER_MAX_COUNT; i++) {
                if (g_slots[i].pad) {
                    sdl.RumbleGamepad(g_slots[i].pad, 0, 0, 0);
                    sdl.CloseGamepad(g_slots[i].pad);
                }
                memset(&g_slots[i], 0, sizeof(g_slots[i]));
            }
            g_initState = 2;
            vlog("Decision: switched to forward mode (Steam virtual pad on user %d)", steam);
            return;
        }
    }
"""),
    ("rumble refresh every 500 ms, 1000 ms each",
     "t - s->vibSentAt > 30000) {\n"
     "                sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 60000);\n",
     "t - s->vibSentAt > 500) {   /* VinceController T11: was 30000 */\n"
     "                /* VinceController T11: 1000 ms (was 60000): a stalled game stops shaking within 1 s */\n"
     "                sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 1000);\n"),
    ("XInputSetState rumble 1000 ms",
     "            sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 60000);\n"
     "            s->vibSentAt = now_ms();\n",
     "            /* VinceController T11: 1000 ms, refreshed by update_pads (was 60000) */\n"
     "            sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 1000);\n"
     "            s->vibSentAt = now_ms();\n"),
    ("XInputGetState: forward after a stand-down inside update_pads",
     "    update_pads();\n    s = &g_slots[dwUserIndex];\n    p = s->pad;\n",
     "    update_pads();\n"
     "    if (g_initState == 2) {   /* VinceController T11: stood down inside update_pads */\n"
     "        LeaveCriticalSection(&g_lock);\n"
     "        return real_GetState ? real_GetState(dwUserIndex, pState) : ERROR_DEVICE_NOT_CONNECTED;\n"
     "    }\n"
     "    s = &g_slots[dwUserIndex];\n    p = s->pad;\n"),
    ("XInputSetState: forward after a stand-down inside update_pads",
     "    update_pads();\n    s = &g_slots[dwUserIndex];\n    if (!s->pad) {\n",
     "    update_pads();\n"
     "    if (g_initState == 2) {   /* VinceController T11: stood down inside update_pads */\n"
     "        LeaveCriticalSection(&g_lock);\n"
     "        return real_SetState ? real_SetState(dwUserIndex, pVibration) : ERROR_DEVICE_NOT_CONNECTED;\n"
     "    }\n"
     "    s = &g_slots[dwUserIndex];\n    if (!s->pad) {\n"),
    ("XInputGetCapabilities: forward after a stand-down inside update_pads",
     "    update_pads();\n    connected = g_slots[dwUserIndex].pad != NULL;\n    LeaveCriticalSection(&g_lock);\n"
     "    if (!connected) return ERROR_DEVICE_NOT_CONNECTED;\n\n    memset(pCaps",
     "    update_pads();\n"
     "    if (g_initState == 2) {   /* VinceController T11: stood down inside update_pads */\n"
     "        LeaveCriticalSection(&g_lock);\n"
     "        return real_GetCaps ? real_GetCaps(dwUserIndex, dwFlags, pCaps) : ERROR_DEVICE_NOT_CONNECTED;\n"
     "    }\n"
     "    connected = g_slots[dwUserIndex].pad != NULL;\n    LeaveCriticalSection(&g_lock);\n"
     "    if (!connected) return ERROR_DEVICE_NOT_CONNECTED;\n\n    memset(pCaps"),
    ("XInputGetDSoundAudioDeviceGuids: forward after a stand-down inside update_pads",
     "    update_pads();\n    connected = g_slots[dwUserIndex].pad != NULL;\n    LeaveCriticalSection(&g_lock);\n"
     "    if (!connected) return ERROR_DEVICE_NOT_CONNECTED;\n\n    if (pRender)",
     "    update_pads();\n"
     "    if (g_initState == 2) {   /* VinceController T11: stood down inside update_pads */\n"
     "        LeaveCriticalSection(&g_lock);\n"
     "        return real_GetDSound ? real_GetDSound(dwUserIndex, pRender, pCapture) : ERROR_DEVICE_NOT_CONNECTED;\n"
     "    }\n"
     "    connected = g_slots[dwUserIndex].pad != NULL;\n    LeaveCriticalSection(&g_lock);\n"
     "    if (!connected) return ERROR_DEVICE_NOT_CONNECTED;\n\n    if (pRender)"),
    ("DllMain: wide module path; truncated -> empty dir (forward mode)",
     r"""        LARGE_INTEGER f;
        char *slash;
""",
     r"""        LARGE_INTEGER f;
        DWORD n, i, cut = 0;   /* VinceController T11: was char *slash */
"""),
    ("DllMain: wide module path, no strrchr",
     r"""        GetModuleFileNameA(hinst, g_dir, sizeof(g_dir));
        slash = strrchr(g_dir, '\\');
        if (slash) slash[1] = 0; else g_dir[0] = 0;
""",
     r"""        /* VinceController T11: wide, no strrchr (was GetModuleFileNameA); a truncated path leaves g_dir empty:
         * no ini, no log, no SDL, forward mode */
        n = GetModuleFileNameW(hinst, g_dir, MAX_PATH);
        if (n >= MAX_PATH) n = 0;
        for (i = 0; i < n; i++) if (g_dir[i] == L'\\') cut = i + 1;
        g_dir[cut] = 0;
"""),
    # T33.c1: every SDL pad merged into XInput user 0 (cookbook C0260); these match the text the T11 entries leave
    ("T33 Slot: per-pad trace counters",
     "    XINPUT_VIBRATION vib;\n    LONGLONG         vibSentAt;\n} Slot;\n",
     "    XINPUT_VIBRATION vib;\n    LONGLONG         vibSentAt;\n"
     "    /* VinceController T33: Log=1 trace: changes and activity in this second, its start (was: none) */\n"
     "    /* VinceController T44: + reads, the second's buttons OR, trigger and stick maxima; active = a clear input\n"
     "     * in the second (was: changes, active = activity, traceAt) */\n"
     "    DWORD            reads;\n    DWORD            changes;\n    WORD             buttons;\n"
     "    BYTE             lt, rt;\n    int              lstick, rstick;\n"
     "    int              active;\n"
     "    /* VinceController T44: per stick (0 left, 1 right) the reference position a clear input moves away from;\n"
     "     * seen = read once since open (was: none) */\n"
     "    SHORT            ref[2][2];\n    int              seen;\n"
     "    LONGLONG         traceAt;\n} Slot;\n"),
    ("T33 merged pad globals",
     "static Slot             g_slots[XUSER_MAX_COUNT];\n",
     r"""static Slot             g_slots[XUSER_MAX_COUNT];
/* VinceController T33: one merged pad on user 0 (was: slot N = user N): its last state and packet, the slot of the
 * pad with the most recent activity (-1 = none open), the vibration the game last set on user 0 */
static XINPUT_GAMEPAD   g_merged;
static DWORD            g_packet;
static int              g_lastUsed = -1;
static XINPUT_VIBRATION g_vib;
/* VinceController T44: the slot each merged stick (0 left, 1 right) comes from, -1 = none yet (was: the larger
 * deflection per read) */
static int              g_owner[2] = { -1, -1 };
"""),
    ("T33 set_last_used, before update_pads",
     "/* Called with g_lock held. Pumps SDL and keeps slot assignment stable. */\n",
     r"""/* VinceController T33: every g_lastUsed change goes through here; Log=1 logs it (was: none) */
static void set_last_used(int slot)
{
    const char *name;

    if (slot == g_lastUsed) return;
    g_lastUsed = slot;
    if (!g_log || slot < 0) return;
    name = sdl.GetGamepadName(g_slots[slot].pad);
    vlog("Trace: last used pad %d %s", slot + 1, name ? name : "(unknown)");
}

/* Called with g_lock held. Pumps SDL and keeps slot assignment stable. */
"""),
    ("T33 update_pads: last used pad closed -> any open pad",
     "            memset(s, 0, sizeof(*s));\n        }\n    }\n",
     r"""            memset(s, 0, sizeof(*s));
        }
    }
    /* VinceController T33: the last used pad closed -> any open pad (was: none) */
    if (g_lastUsed >= 0 && !g_slots[g_lastUsed].pad) {
        for (i = 0; i < XUSER_MAX_COUNT && !g_slots[i].pad; i++)
            ;
        set_last_used(i < XUSER_MAX_COUNT ? i : -1);
    }
"""),
    ("T33 update_pads: a new pad picks up the vibration, first pad = last used",
     "                    vlog(\"Player %d connected: %s\", freeSlot + 1, name ? name : \"(unknown)\");\n",
     r"""                    vlog("Player %d connected: %s", freeSlot + 1, name ? name : "(unknown)");
                    /* VinceController T33: takes the vibration set on user 0 (the refresh below sends it) and is the
                     * last used pad when none is (was: none) */
                    s->vib = g_vib;
                    if (g_lastUsed < 0) set_last_used(freeSlot);
"""),
    ("T33 merge helpers, before XInputGetState",
     "DWORD WINAPI XInputGetState(DWORD dwUserIndex, XINPUT_STATE *pState)\n",
     r"""/* VinceController T33: the game reads only its "active" pad and the higher user wins when two are active
 * (cookbook C0260), so every open SDL pad is merged into user 0 (was: one pad per user). Dead zone and activity
 * test are the game's: an axis at or under 0.25 (8191) counts as 0; activity = buttons changed since the pad's
 * previous read, a trigger past 0x40, or a stick past the dead zone.
 * VinceController T44: hand-over by clear inputs, not levels (was: the activity test above picked g_lastUsed, the
 * larger deflection each stick): a stuck or resting stick (an Xbox pad's right stick resting at 21900) is no input. */
static int dead_zone(int v)
{
    if (v < 0) v = -v;
    return v > 8191 ? v : 0;
}

static int deflection(SHORT x, SHORT y)
{
    int a = dead_zone(x), b = dead_zone(y);
    return a > b ? a : b;
}

/* VinceController T44: one stick's larger raw axis magnitude (was: none) */
static int magnitude(SHORT x, SHORT y)
{
    int a = x < 0 ? -x : x, b = y < 0 ? -y : y;
    return a > b ? a : b;
}

static int any_pad(void)
{
    int i;
    for (i = 0; i < XUSER_MAX_COUNT; i++)
        if (g_slots[i].pad) return 1;
    return 0;
}

/* VinceController T33: one pad's state (was: read inline in XInputGetState for the user's slot) */
static void read_pad(Slot *s, XINPUT_GAMEPAD *out)
{
    SDL_Gamepad *p = s->pad;
    XINPUT_GAMEPAD g;

    memset(&g, 0, sizeof(g));
#define BTN(sdlb, xb) if (sdl.GetGamepadButton(p, sdlb)) g.wButtons |= (xb)
    BTN(SDL_GAMEPAD_BUTTON_DPAD_UP,        XINPUT_GAMEPAD_DPAD_UP);
    BTN(SDL_GAMEPAD_BUTTON_DPAD_DOWN,      XINPUT_GAMEPAD_DPAD_DOWN);
    BTN(SDL_GAMEPAD_BUTTON_DPAD_LEFT,      XINPUT_GAMEPAD_DPAD_LEFT);
    BTN(SDL_GAMEPAD_BUTTON_DPAD_RIGHT,     XINPUT_GAMEPAD_DPAD_RIGHT);
    BTN(SDL_GAMEPAD_BUTTON_START,          XINPUT_GAMEPAD_START);
    BTN(SDL_GAMEPAD_BUTTON_BACK,           XINPUT_GAMEPAD_BACK);
    BTN(SDL_GAMEPAD_BUTTON_LEFT_STICK,     XINPUT_GAMEPAD_LEFT_THUMB);
    BTN(SDL_GAMEPAD_BUTTON_RIGHT_STICK,    XINPUT_GAMEPAD_RIGHT_THUMB);
    BTN(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER,  XINPUT_GAMEPAD_LEFT_SHOULDER);
    BTN(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, XINPUT_GAMEPAD_RIGHT_SHOULDER);
    BTN(SDL_GAMEPAD_BUTTON_SOUTH,          s->faceBit[0]);
    BTN(SDL_GAMEPAD_BUTTON_EAST,           s->faceBit[1]);
    BTN(SDL_GAMEPAD_BUTTON_WEST,           s->faceBit[2]);
    BTN(SDL_GAMEPAD_BUTTON_NORTH,          s->faceBit[3]);
#undef BTN
    g.bLeftTrigger  = trigger_byte(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_LEFT_TRIGGER));
    g.bRightTrigger = trigger_byte(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER));
    g.sThumbLX = sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_LEFTX);
    g.sThumbLY = invert_axis(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_LEFTY));
    g.sThumbRX = sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_RIGHTX);
    g.sThumbRY = invert_axis(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_RIGHTY));
    *out = g;
}

/* VinceController T33: called with g_lock held, after update_pads; 0 when no pad is open. Buttons OR, each trigger
 * the max, each stick whole from the pad with the larger deflection past the dead zone (a tie or no pad past it:
 * g_lastUsed's pad, raw, so one pad reads as before); packet++ when the merged state changes. Log=1: per pad, one
 * Trace line per second when it changed or was active in that second.
 * VinceController T44: each stick whole from its owner g_owner[k] (was: the larger deflection). A clear input: a
 * button newly down, a trigger rising past 0x40, a stick past 0.5 (16383, the game's activity threshold) and more
 * than the dead zone away from its reference (the first read's position, (0,0) once inside the dead zone, the
 * position at its last clear input or while it owns the stick). g_lastUsed = the pad with a clear input (several:
 * g_lastUsed kept if among them, else the lowest slot) (was: any activity, the higher slot). A non-owner's clear
 * input on a stick takes it (several: the lowest slot); else an owner inside the dead zone hands it to g_lastUsed
 * when g_lastUsed's own stick is inside it too (T44.c3; was: always); no or a closed owner: g_lastUsed. One pad: its raw state, as before. Log=1: per open pad one Trace line per
 * second, always, with that second's totals (was: only when it changed or was active).
 * VinceController T52: the rule over g[i] for each have[i], read by the caller (was: merge_pads, over the open SDL
 * pads, read here): SDL mode (fwd 0) via merge_pads, g_lastUsed; forward mode (fwd 1) via fwd_merge, the system
 * XInput users, g_fwdUser (PadTypeLive's user) in g_lastUsed's place. One rule, one state (g_slots, g_owner,
 * g_merged, g_packet: the switch to forward mode is one-way). */
static int merge_core(const XINPUT_GAMEPAD *g, const int *have, int fwd, XINPUT_GAMEPAD *out, DWORD *packet)
{
    XINPUT_GAMEPAD m;
    int defl[XUSER_MAX_COUNT][2], clear[XUSER_MAX_COUNT][2], i, k, o, last = -1, first = -1;
    int cur = fwd ? g_fwdUser : g_lastUsed;   /* VinceController T52 (was: g_lastUsed) */
    LONGLONG t = g_log ? now_ms() : 0;

    for (i = 0; i < XUSER_MAX_COUNT; i++) {
        Slot *s = &g_slots[i];
        int input;

        clear[i][0] = clear[i][1] = 0;
        if (!have[i]) continue;   /* VinceController T52 (was: !s->pad; read_pad(s, &g[i]) after first) */
        if (first < 0) first = i;
        defl[i][0] = deflection(g[i].sThumbLX, g[i].sThumbLY);
        defl[i][1] = deflection(g[i].sThumbRX, g[i].sThumbRY);
        for (k = 0; k < 2; k++) {
            SHORT x = k ? g[i].sThumbRX : g[i].sThumbLX, y = k ? g[i].sThumbRY : g[i].sThumbLY;
            SHORT *ref = s->ref[k];

            if (!s->seen) { ref[0] = x; ref[1] = y; continue; }   /* connected deflected: no clear input */
            if (!defl[i][k]) ref[0] = ref[1] = 0;
            if (magnitude(x, y) > 16383 && (x - ref[0] > 8191 || ref[0] - x > 8191 ||
                                            y - ref[1] > 8191 || ref[1] - y > 8191)) {
                clear[i][k] = 1;
                ref[0] = x;
                ref[1] = y;
            }
        }
        s->seen = 1;
        input = (g[i].wButtons & ~s->last.wButtons) != 0 ||
                (s->last.bLeftTrigger <= 0x40 && g[i].bLeftTrigger > 0x40) ||
                (s->last.bRightTrigger <= 0x40 && g[i].bRightTrigger > 0x40) || clear[i][0] || clear[i][1];
        if (input && (last < 0 || i == cur)) last = i;   /* VinceController T52 (was: g_lastUsed) */
        if (g_log) {
            if (memcmp(&g[i], &s->last, sizeof(g[i])) != 0) s->changes++;
            s->reads++;
            s->buttons |= g[i].wButtons;
            if (g[i].bLeftTrigger > s->lt) s->lt = g[i].bLeftTrigger;
            if (g[i].bRightTrigger > s->rt) s->rt = g[i].bRightTrigger;
            if (defl[i][0] > s->lstick) s->lstick = defl[i][0];
            if (defl[i][1] > s->rstick) s->rstick = defl[i][1];
            if (input) s->active = 1;
        }
        s->last = g[i];
    }
    if (first < 0) return 0;
    /* VinceController T52: cur, have[] (was: g_lastUsed, g_slots[].pad); forward: g_fwdUser, PadTypeLive refreshed */
    if (last < 0) last = cur >= 0 && have[cur] ? cur : first;
    if (!fwd) {
        set_last_used(last);
    } else if (last != g_fwdUser) {
        g_fwdUser = last;
        fwd_refresh();
        if (g_log) vlog("Trace: last used user %d", last);
    }
    cur = last;

    memset(&m, 0, sizeof(m));
    for (i = 0; i < XUSER_MAX_COUNT; i++) {
        if (!have[i]) continue;   /* VinceController T52 (was: !g_slots[i].pad) */
        m.wButtons |= g[i].wButtons;
        if (g[i].bLeftTrigger > m.bLeftTrigger) m.bLeftTrigger = g[i].bLeftTrigger;
        if (g[i].bRightTrigger > m.bRightTrigger) m.bRightTrigger = g[i].bRightTrigger;
    }
    for (k = 0; k < 2; k++) {
        /* VinceController T52: have[], cur (was: g_slots[].pad, g_lastUsed) */
        o = g_owner[k];
        if (o < 0 || !have[o]) o = cur;
        for (i = 0; i < XUSER_MAX_COUNT && !(have[i] && i != o && clear[i][k]); i++)
            ;
        if (i < XUSER_MAX_COUNT) o = i;
        else if (!defl[o][k] && cur != o && !defl[cur][k]) o = cur;   /* T44.c3 (was: no
                                                                    g_lastUsed dead-zone test) */
        g_owner[k] = o;
        if (k == 0) {
            m.sThumbLX = g_slots[o].ref[0][0] = g[o].sThumbLX;
            m.sThumbLY = g_slots[o].ref[0][1] = g[o].sThumbLY;
        } else {
            m.sThumbRX = g_slots[o].ref[1][0] = g[o].sThumbRX;
            m.sThumbRY = g_slots[o].ref[1][1] = g[o].sThumbRY;
        }
    }
    if (memcmp(&m, &g_merged, sizeof(m)) != 0) {
        g_merged = m;
        g_packet++;
    }
    *out = m;
    *packet = g_packet;
    if (g_log) {
        for (i = 0; i < XUSER_MAX_COUNT; i++) {
            Slot *s = &g_slots[i];
            const char *name;

            if (!have[i] || t - s->traceAt < 1000) continue;   /* VinceController T52 (was: !s->pad) */
            name = fwd ? "(system XInput)" : sdl.GetGamepadName(s->pad);   /* T52 (was: SDL's name only) */
            vlog("Trace: pad %d %s reads %u changes %u buttons %04x lt %u rt %u lstick %d rstick %d "
                 "now %d %d %d %d own %s%s %s", i + 1, name ? name : "(unknown)", s->reads, s->changes,
                 s->buttons, s->lt, s->rt, s->lstick, s->rstick, g[i].sThumbLX, g[i].sThumbLY, g[i].sThumbRX,
                 g[i].sThumbRY, g_owner[0] == i ? "L" : "-", g_owner[1] == i ? "R" : "-",
                 s->active ? "used" : "idle");
            s->reads = s->changes = 0;
            s->buttons = 0;
            s->lt = s->rt = 0;
            s->lstick = s->rstick = 0;
            s->active = 0;
            s->traceAt = t;
        }
    }
    return 1;
}

/* VinceController T52: SDL mode: the open pads, read, merged by merge_core (was: the body of merge_core) */
static int merge_pads(XINPUT_GAMEPAD *out, DWORD *packet)
{
    XINPUT_GAMEPAD g[XUSER_MAX_COUNT];
    int have[XUSER_MAX_COUNT], i;

    for (i = 0; i < XUSER_MAX_COUNT; i++)
        if ((have[i] = g_slots[i].pad != NULL) != 0) read_pad(&g_slots[i], &g[i]);
    return merge_core(g, have, 0, out, packet);
}

/* VinceController T52: forward mode with 2+ system XInput users connected (fwd_count; Steam's virtual pad plus a
 * direct pad: the game follows one user, cookbook C0260): u 0 = every connected user merged by merge_core, each read
 * fresh in this call (u 0's own read r, st; the others by real_GetState now, noted by fwd_note: no cached state, no
 * thread, no timer); u 1-3 not connected. A failed read drops the user; under 2 left: r, st as they are (one pad,
 * passed through). Entering merge resets the slots and stick owners; a user's first read in merge sets its last state:
 * no clear input. g_lock held. (was: none) */
static int g_fwdMerging;

static DWORD fwd_merge(DWORD u, DWORD r, XINPUT_STATE *st)
{
    XINPUT_GAMEPAD g[XUSER_MAX_COUNT], m;
    XINPUT_STATE s;
    DWORD ri, packet;
    int have[XUSER_MAX_COUNT], n = 0, i;

    if (u) return ERROR_DEVICE_NOT_CONNECTED;
    EnterCriticalSection(&g_lock);
    if (!g_fwdMerging) {
        memset(g_slots, 0, sizeof(g_slots));
        g_owner[0] = g_owner[1] = -1;
        g_fwdMerging = 1;
    }
    for (i = 0; i < XUSER_MAX_COUNT; i++) {
        have[i] = 0;
        if (i == 0) {
            if (r == ERROR_SUCCESS) have[0] = 1, g[0] = st->Gamepad;
        } else if (g_fwdSeen[i] && real_GetState) {
            memset(&s, 0, sizeof(s));
            ri = real_GetState((DWORD)i, &s);
            fwd_note((DWORD)i, ri, &s);
            if (ri == ERROR_SUCCESS) have[i] = 1, g[i] = s.Gamepad;
        }
        if (!have[i]) continue;
        n++;
        if (!g_slots[i].seen) g_slots[i].last = g[i];
    }
    if (n < 2) {
        g_fwdMerging = 0;
        LeaveCriticalSection(&g_lock);
        return r;
    }
    merge_core(g, have, 1, &m, &packet);
    LeaveCriticalSection(&g_lock);
    st->dwPacketNumber = packet;
    st->Gamepad = m;
    return ERROR_SUCCESS;
}

DWORD WINAPI XInputGetState(DWORD dwUserIndex, XINPUT_STATE *pState)
"""),
    ("T33 XInputGetState locals",
     "    Slot *s;\n    XINPUT_GAMEPAD g;\n    SDL_Gamepad *p;\n",
     "    XINPUT_GAMEPAD g;   /* VinceController T33: was also Slot *s; SDL_Gamepad *p; */\n"
     "    DWORD packet;\n    int ok;\n"),
    ("T33 XInputGetState: user 0 = merged pad, users 1-3 not connected",
     r"""    s = &g_slots[dwUserIndex];
    p = s->pad;
    if (!p) {
        LeaveCriticalSection(&g_lock);
        return ERROR_DEVICE_NOT_CONNECTED;
    }

    memset(&g, 0, sizeof(g));
#define BTN(sdlb, xb) if (sdl.GetGamepadButton(p, sdlb)) g.wButtons |= (xb)
    BTN(SDL_GAMEPAD_BUTTON_DPAD_UP,        XINPUT_GAMEPAD_DPAD_UP);
    BTN(SDL_GAMEPAD_BUTTON_DPAD_DOWN,      XINPUT_GAMEPAD_DPAD_DOWN);
    BTN(SDL_GAMEPAD_BUTTON_DPAD_LEFT,      XINPUT_GAMEPAD_DPAD_LEFT);
    BTN(SDL_GAMEPAD_BUTTON_DPAD_RIGHT,     XINPUT_GAMEPAD_DPAD_RIGHT);
    BTN(SDL_GAMEPAD_BUTTON_START,          XINPUT_GAMEPAD_START);
    BTN(SDL_GAMEPAD_BUTTON_BACK,           XINPUT_GAMEPAD_BACK);
    BTN(SDL_GAMEPAD_BUTTON_LEFT_STICK,     XINPUT_GAMEPAD_LEFT_THUMB);
    BTN(SDL_GAMEPAD_BUTTON_RIGHT_STICK,    XINPUT_GAMEPAD_RIGHT_THUMB);
    BTN(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER,  XINPUT_GAMEPAD_LEFT_SHOULDER);
    BTN(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, XINPUT_GAMEPAD_RIGHT_SHOULDER);
    BTN(SDL_GAMEPAD_BUTTON_SOUTH,          s->faceBit[0]);
    BTN(SDL_GAMEPAD_BUTTON_EAST,           s->faceBit[1]);
    BTN(SDL_GAMEPAD_BUTTON_WEST,           s->faceBit[2]);
    BTN(SDL_GAMEPAD_BUTTON_NORTH,          s->faceBit[3]);
#undef BTN
    g.bLeftTrigger  = trigger_byte(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_LEFT_TRIGGER));
    g.bRightTrigger = trigger_byte(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER));
    g.sThumbLX = sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_LEFTX);
    g.sThumbLY = invert_axis(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_LEFTY));
    g.sThumbRX = sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_RIGHTX);
    g.sThumbRY = invert_axis(sdl.GetGamepadAxis(p, SDL_GAMEPAD_AXIS_RIGHTY));

    if (memcmp(&g, &s->last, sizeof(g)) != 0) {
        s->last = g;
        s->packet++;
    }
    pState->dwPacketNumber = s->packet;
    pState->Gamepad = g;
    LeaveCriticalSection(&g_lock);
    return ERROR_SUCCESS;
}
""",
     r"""    /* VinceController T33: user 0 = every open pad merged (merge_pads), users 1-3 not connected (was: the pad in
     * slot N on user N, read here, packet per slot) */
    ok = dwUserIndex == 0 && merge_pads(&g, &packet);
    LeaveCriticalSection(&g_lock);
    if (!ok) return ERROR_DEVICE_NOT_CONNECTED;
    pState->dwPacketNumber = packet;
    pState->Gamepad = g;
    return ERROR_SUCCESS;
}
"""),
    ("T33 XInputSetState locals",
     "    Slot *s;\n    DWORD ret = ERROR_SUCCESS;\n",
     "    Slot *s;\n    DWORD ret = ERROR_SUCCESS;\n    int i;   /* VinceController T33 (was: none) */\n"),
    ("T33 XInputSetState: user 0 rumbles every open pad, users 1-3 not connected",
     r"""    s = &g_slots[dwUserIndex];
    if (!s->pad) {
        ret = ERROR_DEVICE_NOT_CONNECTED;
    } else if (s->vib.wLeftMotorSpeed != pVibration->wLeftMotorSpeed ||
               s->vib.wRightMotorSpeed != pVibration->wRightMotorSpeed) {
        s->vib = *pVibration;
        if (g_rumble) {
            /* XInput: left = low-frequency motor, right = high-frequency motor */
            /* VinceController T11: 1000 ms, refreshed by update_pads (was 60000) */
            sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 1000);
            s->vibSentAt = now_ms();
        }
    }
""",
     r"""    /* VinceController T33: user 0 rumbles every open pad and is remembered for pads opened later; users 1-3 not
     * connected (was: the pad in slot N on user N) */
    if (dwUserIndex != 0 || !any_pad()) {
        ret = ERROR_DEVICE_NOT_CONNECTED;
    } else {
        g_vib = *pVibration;
        for (i = 0; i < XUSER_MAX_COUNT; i++) {
            s = &g_slots[i];
            if (!s->pad || (s->vib.wLeftMotorSpeed == g_vib.wLeftMotorSpeed &&
                            s->vib.wRightMotorSpeed == g_vib.wRightMotorSpeed))
                continue;
            s->vib = g_vib;
            if (g_rumble) {
                /* XInput: left = low-frequency motor, right = high-frequency motor */
                /* VinceController T11: 1000 ms, refreshed by update_pads (was 60000) */
                sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 1000);
                s->vibSentAt = now_ms();
            }
        }
    }
"""),
    ("T33 XInputGetCapabilities: merged pad on user 0 only",
     "real_GetCaps(dwUserIndex, dwFlags, pCaps) : ERROR_DEVICE_NOT_CONNECTED;\n    }\n"
     "    connected = g_slots[dwUserIndex].pad != NULL;\n",
     "real_GetCaps(dwUserIndex, dwFlags, pCaps) : ERROR_DEVICE_NOT_CONNECTED;\n    }\n"
     "    /* VinceController T33: the merged pad, user 0 only (was: g_slots[dwUserIndex].pad != NULL) */\n"
     "    connected = dwUserIndex == 0 && any_pad();\n"),
    ("T33 XInputGetDSoundAudioDeviceGuids: merged pad on user 0 only",
     "real_GetDSound(dwUserIndex, pRender, pCapture) : ERROR_DEVICE_NOT_CONNECTED;\n    }\n"
     "    connected = g_slots[dwUserIndex].pad != NULL;\n",
     "real_GetDSound(dwUserIndex, pRender, pCapture) : ERROR_DEVICE_NOT_CONNECTED;\n    }\n"
     "    /* VinceController T33: the merged pad, user 0 only (was: g_slots[dwUserIndex].pad != NULL) */\n"
     "    connected = dwUserIndex == 0 && any_pad();\n"),
    # T36.c2: VinceControllerPadType, the pad type the AIO core's padart.c asks for (PlayStation button sheets)
    ("T36 SDL_GetGamepadType typedef",
     "typedef int             (__cdecl *PFN_SDL_AddGamepadMappingsFromFile)(const char *);\n",
     "typedef int             (__cdecl *PFN_SDL_AddGamepadMappingsFromFile)(const char *);\n"
     "typedef int             (__cdecl *PFN_SDL_GetGamepadType)(SDL_Gamepad *);   /* VinceController T36 (was: none) */\n"),
    ("T36 SDL_GetGamepadType in the symbol table",
     "    PFN_SDL_AddGamepadMappingsFromFile AddGamepadMappingsFromFile;\n} sdl;\n",
     "    PFN_SDL_AddGamepadMappingsFromFile AddGamepadMappingsFromFile;\n"
     "    PFN_SDL_GetGamepadType            GetGamepadType;   /* VinceController T36 (was: none) */\n} sdl;\n"),
    ("T36 SDL_GetGamepadType resolved",
     "    LOADSYM(AddGamepadMappingsFromFile,\"SDL_AddGamepadMappingsFromFile\");\n",
     "    LOADSYM(AddGamepadMappingsFromFile,\"SDL_AddGamepadMappingsFromFile\");\n"
     "    LOADSYM(GetGamepadType,            \"SDL_GetGamepadType\");   /* VinceController T36 (was: none) */\n"),
    ("T36 Slot: the pad's SDL type",
     "    LONGLONG         traceAt;\n} Slot;\n",
     "    LONGLONG         traceAt;\n"
     "    int              type;   /* VinceController T36: SDL_GetGamepadType at open (was: none); 0 = unknown */\n"
     "} Slot;\n"),
    ("T36 XInputGetState caller thread",
     "static XINPUT_VIBRATION g_vib;\n",
     "static XINPUT_VIBRATION g_vib;\n"
     "/* VinceController T36: the thread of the last XInputGetState call (0 = none yet), for the PadType log line */\n"
     "static volatile DWORD  g_xinputTid;\n"),
    ("T36 update_pads: a new pad's SDL type",
     "                    if (g_lastUsed < 0) set_last_used(freeSlot);\n",
     "                    if (g_lastUsed < 0) set_last_used(freeSlot);\n"
     "                    s->type = sdl.GetGamepadType(p);   /* VinceController T36 (was: none) */\n"),
    ("T36 XInputGetState: note the caller thread",
     "    ensure_init();\n    if (g_initState == 2)\n        return real_GetState ? real_GetState(dwUserIndex, pState)",
     "    g_xinputTid = GetCurrentThreadId();   /* VinceController T36 (was: none) */\n"
     "    ensure_init();\n    if (g_initState == 2)\n        return real_GetState ? real_GetState(dwUserIndex, pState)"),
    ("T36 VinceControllerPadType, before DllMain",
     "BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved)\n",
     r"""/* VinceController T36: 1 when SDL serves and the reported pad (g_lastUsed, else the first open pad) is a
 * PlayStation pad (SDL_GAMEPAD_TYPE_PS3/PS4/PS5), else 0: forward mode (Steam stand-down, no SDL3.dll), no pad, Xbox,
 * Nintendo, unknown. The XInput exports' lazy init and pad update, then the type cached when the pad opened. The AIO
 * core (aio/core/padart.c) asks when the game opens a button sheet. Log=1: one line per call, with the caller's
 * thread and the last XInputGetState caller's. (was: none) */
enum { SDL_GAMEPAD_TYPE_PS3 = 4, SDL_GAMEPAD_TYPE_PS4 = 5, SDL_GAMEPAD_TYPE_PS5 = 6 };

int WINAPI VinceControllerPadType(void)
{
    int slot = -1, type = -1, ps, i;

    ensure_init();
    if (g_initState == 1) {
        EnterCriticalSection(&g_lock);
        update_pads();
        if (g_initState == 1) {
            if (g_lastUsed >= 0 && g_slots[g_lastUsed].pad) slot = g_lastUsed;
            for (i = 0; slot < 0 && i < XUSER_MAX_COUNT; i++)
                if (g_slots[i].pad) slot = i;
            if (slot >= 0) type = g_slots[slot].type;
        }
        LeaveCriticalSection(&g_lock);
    }
    ps = type == SDL_GAMEPAD_TYPE_PS3 || type == SDL_GAMEPAD_TYPE_PS4 || type == SDL_GAMEPAD_TYPE_PS5;
    vlog("PadType: %d (SDL type %d, pad %d, thread %u, XInputGetState thread %u)", ps, type, slot + 1,
         GetCurrentThreadId(), g_xinputTid);
    return ps;
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved)
"""),
    # T41.c1: VinceControllerPadTypeLive, VinceControllerPadType's answer cached for padart.c's every-frame read
    ("T41 PadTypeLive cache, SDL and forward refresh, before set_last_used",
     "/* VinceController T33: every g_lastUsed change goes through here; Log=1 logs it (was: none) */\n",
     r"""/* VinceController T41: VinceControllerPadTypeLive's cached answer (1 = the reported pad is a PlayStation pad) and
 * what keeps it current. SDL mode: live_sdl() wherever g_lastUsed or a pad's type changes (g_lock held). Forward
 * mode: fwd_note() on every forwarded XInputGetState, integer compares on the packet numbers, and at most every 3 s
 * (g_lock held) the file SteamVirtualGamepadInfo names: mtime and size, read again only when they change. Log=1: one
 * line per change. (was: none)
 * VinceController T52: fwd_note tracks connects only; g_fwdUser moves on clear inputs (merge_core) (was: integer
 * compares on the packet numbers). */
static volatile int g_live;
/* VinceController T52: g_fwdUser = the user of the last clear input (merge_core), else the first connected; its
 * disconnect: the lowest connected (was: the user whose packet last changed, else first connected; g_fwdPacket[]) */
static volatile int g_fwdUser = -1;
static int          g_fwdSeen[XUSER_MAX_COUNT];
static volatile char g_vgiSlot[XUSER_MAX_COUNT]; /* the file's [slot N]: 0 absent, 1 other, 2 PlayStation */
static volatile int g_vgiDone;                  /* env read */
static LONGLONG     g_vgiAt;                    /* last file check, now_ms */
static WCHAR        g_vgiPath[1024];            /* "" = no env, or over 1023 chars */
static FILETIME     g_vgiTime;
static DWORD        g_vgiSize, g_vgiHave;

static int live_set(int v)
{
    if (v == g_live) return 0;
    g_live = v;
    return 1;
}

/* SDL mode, g_lock held: the pad VinceControllerPadType reports (g_lastUsed, else the first open pad) */
static void live_sdl(void)
{
    int slot = -1, type = -1, i;

    if (g_lastUsed >= 0 && g_slots[g_lastUsed].pad) slot = g_lastUsed;
    for (i = 0; slot < 0 && i < XUSER_MAX_COUNT; i++)
        if (g_slots[i].pad) slot = i;
    if (slot >= 0) type = g_slots[slot].type;
    if (live_set(type >= 4 && type <= 6))   /* SDL_GAMEPAD_TYPE_PS3/PS4/PS5 = 4/5/6 */
        vlog("PadTypeLive: %d (SDL pad %d, type %d)", g_live, slot + 1, type);
}

/* forward mode, g_lock held: the last used user's slot (no user yet: the lowest slot in the file) */
static void fwd_refresh(void)
{
    int u = g_fwdUser, i;

    for (i = 0; u < 0 && i < XUSER_MAX_COUNT; i++)
        if (g_vgiSlot[i]) u = i;
    if (live_set(u >= 0 && g_vgiSlot[u] == 2))
        vlog("PadTypeLive: %d (forward user %d, info slot %s)", g_live, u,
             u < 0 || !g_vgiSlot[u] ? "absent" : g_vgiSlot[u] == 2 ? "PlayStation" : "other");
}

static int vgi_lc(char c)
{
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

/* the length of lit (lower case) when p[0..n) starts with it in any case, else 0 */
static DWORD vgi_starts(const char *p, DWORD n, const char *lit)
{
    DWORD j;

    for (j = 0; lit[j]; j++)
        if (j >= n || vgi_lc(p[j]) != lit[j]) return 0;
    return j;
}

/* the file's slots 0..3 in SDL_steam_virtual_gamepad.c's format ("[slot N]", then key=value lines): PlayStation =
 * type=ps3|ps4|ps5 or VID=0x054c; slots over 3 ignored; a malformed section header = no slots */
static void vgi_parse(const char *buf, DWORD got, char *slot)
{
    DWORD i = 0, e, k, m, n;
    int cur = -1;

    for (n = 0; n < XUSER_MAX_COUNT; n++) slot[n] = 0;
    while (i < got) {
        for (e = i; e < got && buf[e] != '\n'; e++)
            ;
        for (k = e; k > i && (buf[k - 1] == '\r' || buf[k - 1] == ' ' || buf[k - 1] == '\t'); k--)
            ;
        while (i < k && (buf[i] == ' ' || buf[i] == '\t')) i++;
        if (i < k && buf[i] == '[') {
            if (!vgi_starts(buf + i, k - i, "[slot ")) goto bad;
            for (n = 0, m = i + 6; m < k && buf[m] >= '0' && buf[m] <= '9' && n < 1000; m++)
                n = n * 10 + (DWORD)(buf[m] - '0');
            if (m == i + 6 || m + 1 != k || buf[m] != ']') goto bad;
            cur = n < XUSER_MAX_COUNT ? (int)n : -1;
            if (cur >= 0 && !slot[cur]) slot[cur] = 1;
        } else if (cur >= 0) {
            if ((m = vgi_starts(buf + i, k - i, "type=")) != 0) {
                if (k - i - m == 3 && vgi_starts(buf + i + m, 3, "ps") && buf[i + m + 2] >= '3' &&
                    buf[i + m + 2] <= '5')
                    slot[cur] = 2;
            } else if ((m = vgi_starts(buf + i, k - i, "vid=")) != 0) {
                if (k - i - m == 6 && vgi_starts(buf + i + m, 6, "0x054c")) slot[cur] = 2;
            }
        }
        i = e + 1;
    }
    return;
bad:
    for (n = 0; n < XUSER_MAX_COUNT; n++) slot[n] = 0;
}

/* forward mode, g_lock held: the env once; the file when its mtime or size changed, checked at most every 3 s
 * unless force; then the cache. Reads only; unreadable, absent or 64 KB and over = no slots */
static void vgi_check(LONGLONG t, int force)
{
    static char buf[65536];
    WIN32_FILE_ATTRIBUTE_DATA fa;
    char slot[XUSER_MAX_COUNT];
    HANDLE f;
    DWORD got = 0, n, i;
    int ok = 0;

    if (!force && g_vgiDone && t - g_vgiAt < 3000) return;
    g_vgiAt = t;
    if (!g_vgiDone) {
        n = GetEnvironmentVariableW(L"SteamVirtualGamepadInfo", g_vgiPath, 1024);
        g_vgiPath[n < 1024 ? n : 0] = 0;
        g_vgiDone = 1;
    }
    if (!g_vgiPath[0] || !GetFileAttributesExW(g_vgiPath, GetFileExInfoStandard, &fa)) {
        for (i = 0; i < XUSER_MAX_COUNT; i++) g_vgiSlot[i] = 0;
        g_vgiHave = 0;
    } else if (!g_vgiHave || fa.ftLastWriteTime.dwLowDateTime != g_vgiTime.dwLowDateTime ||
               fa.ftLastWriteTime.dwHighDateTime != g_vgiTime.dwHighDateTime || fa.nFileSizeLow != g_vgiSize) {
        f = CreateFileW(g_vgiPath, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (f != INVALID_HANDLE_VALUE) {
            ok = ReadFile(f, buf, sizeof(buf), &got, NULL) && got < sizeof(buf) && !fa.nFileSizeHigh;
            CloseHandle(f);
        }
        vgi_parse(buf, ok ? got : 0, slot);
        for (i = 0; i < XUSER_MAX_COUNT; i++) g_vgiSlot[i] = slot[i];
        g_vgiTime = fa.ftLastWriteTime;
        g_vgiSize = fa.nFileSizeLow;
        g_vgiHave = ok;   /* not read: tried again at the next check */
    }
    fwd_refresh();
}

/* forward mode, every forwarded XInputGetState: integer compares; g_lock only on a change or a due file check
 * VinceController T52: a change = u connected or disconnected, its slot reset (a reconnected user's first merged
 * read is no clear input); g_fwdUser never moves on a packet change (was: the user whose packet changed) */
static void fwd_note(DWORD u, DWORD r, const XINPUT_STATE *st)
{
    int changed = 0, i;
    LONGLONG t;

    if (u < XUSER_MAX_COUNT && st) {
        if (r != ERROR_SUCCESS) {
            if (g_fwdSeen[u]) g_fwdSeen[u] = 0, changed = 1;
        } else if (!g_fwdSeen[u]) {
            g_fwdSeen[u] = 1, changed = 1;
        }
    }
    t = now_ms();
    if (changed || !g_vgiDone || t - g_vgiAt >= 3000) {
        EnterCriticalSection(&g_lock);
        if (changed) {   /* VinceController T52 (was: g_fwdUser = -1 on its disconnect, u on the first connect) */
            memset(&g_slots[u], 0, sizeof(g_slots[u]));
            if (g_fwdSeen[u] && g_fwdUser < 0) g_fwdUser = (int)u;
            if (!g_fwdSeen[u] && g_fwdUser == (int)u) {
                for (i = 0; i < XUSER_MAX_COUNT && !g_fwdSeen[i]; i++)
                    ;
                g_fwdUser = i < XUSER_MAX_COUNT ? i : -1;
            }
        }
        vgi_check(t, 0);
        if (changed) fwd_refresh();
        LeaveCriticalSection(&g_lock);
    }
}

/* VinceController T52: forward mode, the system XInput users connected at their last forwarded read (was: none) */
static int fwd_count(void)
{
    return g_fwdSeen[0] + g_fwdSeen[1] + g_fwdSeen[2] + g_fwdSeen[3];
}

/* VinceController T33: every g_lastUsed change goes through here; Log=1 logs it (was: none) */
"""),
    ("T41 set_last_used: refresh PadTypeLive",
     "    g_lastUsed = slot;\n    if (!g_log || slot < 0) return;\n",
     "    g_lastUsed = slot;\n    live_sdl();   /* VinceController T41 (was: none) */\n    if (!g_log || slot < 0) return;\n"),
    ("T41 update_pads: a new pad's type may change PadTypeLive",
     "                    s->type = sdl.GetGamepadType(p);   /* VinceController T36 (was: none) */\n",
     "                    s->type = sdl.GetGamepadType(p);   /* VinceController T36 (was: none) */\n"
     "                    live_sdl();   /* VinceController T41 (was: none) */\n"),
    ("T41 XInputGetState forward: note the packet, check the info file",
     "    ensure_init();\n    if (g_initState == 2)\n"
     "        return real_GetState ? real_GetState(dwUserIndex, pState) : ERROR_DEVICE_NOT_CONNECTED;\n"
     "    if (dwUserIndex >= XUSER_MAX_COUNT || !pState) return ERROR_BAD_ARGUMENTS;\n",
     "    ensure_init();\n"
     "    if (g_initState == 2) {   /* VinceController T41: + fwd_note (was: the forwarded call only) */\n"
     "        DWORD r = real_GetState ? real_GetState(dwUserIndex, pState) : ERROR_DEVICE_NOT_CONNECTED;\n"
     "        fwd_note(dwUserIndex, r, pState);\n"
     "        /* VinceController T52: 2+ users connected: merged on user 0, users 1-3 not connected (was: r) */\n"
     "        if (fwd_count() < 2) g_fwdMerging = 0;\n"
     "        else if (dwUserIndex < XUSER_MAX_COUNT && pState) r = fwd_merge(dwUserIndex, r, pState);\n"
     "        return r;\n"
     "    }\n"
     "    if (dwUserIndex >= XUSER_MAX_COUNT || !pState) return ERROR_BAD_ARGUMENTS;\n"),
    # T52.c1: forward mode, 2+ system XInput users: rumble on user 0 goes to every connected user
    ("T52 XInputSetState forward: user 0 rumbles every connected user while merged",
     "    ensure_init();\n    if (g_initState == 2)\n"
     "        return real_SetState ? real_SetState(dwUserIndex, pVibration) : ERROR_DEVICE_NOT_CONNECTED;\n",
     r"""    ensure_init();
    /* VinceController T52: while merged (fwd_count 2+), user 0 = every connected user, users 1-3 not connected
     * (was: the forwarded call only) */
    if (g_initState == 2 && fwd_count() >= 2 && dwUserIndex < XUSER_MAX_COUNT && pVibration && real_SetState) {
        if (dwUserIndex) return ERROR_DEVICE_NOT_CONNECTED;
        ret = ERROR_DEVICE_NOT_CONNECTED;
        EnterCriticalSection(&g_lock);
        for (i = 0; i < XUSER_MAX_COUNT; i++)
            if (g_fwdSeen[i] && real_SetState((DWORD)i, pVibration) == ERROR_SUCCESS) ret = ERROR_SUCCESS;
        LeaveCriticalSection(&g_lock);
        return ret;
    }
    if (g_initState == 2)
        return real_SetState ? real_SetState(dwUserIndex, pVibration) : ERROR_DEVICE_NOT_CONNECTED;
"""),
    ("T41 VinceControllerPadType forward mode = the info file",
     "    ps = type == SDL_GAMEPAD_TYPE_PS3 || type == SDL_GAMEPAD_TYPE_PS4 || type == SDL_GAMEPAD_TYPE_PS5;\n",
     r"""    ps = type == SDL_GAMEPAD_TYPE_PS3 || type == SDL_GAMEPAD_TYPE_PS4 || type == SDL_GAMEPAD_TYPE_PS5;
    /* VinceController T41: forward mode = the info file's answer, read at once, PadTypeLive's cache (was: 0) */
    if (g_initState == 2) {
        EnterCriticalSection(&g_lock);
        vgi_check(now_ms(), 1);
        slot = g_fwdUser;
        ps = g_live;
        LeaveCriticalSection(&g_lock);
    }
"""),
    ("T41 VinceControllerPadTypeLive, before DllMain",
     "BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved)\n",
     r"""/* VinceController T41: VinceControllerPadType's answer, cached (live_sdl, fwd_note, vgi_check), for the AIO core's
 * padart.c every frame from any thread: no lock, no init, no SDL, no log; 0 before the first XInput call. (was: none) */
int WINAPI VinceControllerPadTypeLive(void)
{
    return g_live;
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved)
"""),
]

KERNEL32 = """CloseHandle@4 CreateFileW@28 DisableThreadLibraryCalls@4 EnterCriticalSection@4 FreeLibrary@4
GetCurrentThreadId@0 GetEnvironmentVariableW@12 GetFileAttributesExW@12 GetFileAttributesW@4 GetLastError@0 GetLocalTime@4 GetModuleFileNameW@12
GetModuleHandleExW@12 GetModuleHandleW@4 GetPrivateProfileIntW@16 GetPrivateProfileStringW@24 GetProcAddress@8
GetSystemDirectoryW@8 InitializeCriticalSection@4 LeaveCriticalSection@4 LoadLibraryExW@12
QueryPerformanceCounter@4 QueryPerformanceFrequency@4 ReadFile@20 SetLastError@4 WideCharToMultiByte@32
WriteFile@20 lstrcmpiW@8""".split()


def _load_native():
    # VinceWaterFix's pinned toolchain and header checks, by path, without touching sys.path (C21).
    path = REPO / "VinceWaterFix/tools/build_native.py"
    spec = importlib.util.spec_from_file_location("vince_water_build_native", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def patched_source():
    """His xinput_proxy.c (sha256 asserted) with every REPLACEMENTS entry applied, each matching exactly once."""
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise ValueError(f"{SOURCE} is not Chameleon2606's pinned source")
    text = data.decode("ascii")
    for what, old, new in REPLACEMENTS:
        if text.count(old) != 1:
            raise ValueError(f"replacement '{what}': expected 1 match, found {text.count(old)}")
        text = text.replace(old, new)
    return text


def exports():
    """[(name, internal, ordinal)] from his .def (sha256 asserted)."""
    data = DEF.read_bytes()
    if hashlib.sha256(data).hexdigest() != DEF_SHA256:
        raise ValueError(f"{DEF} is not Chameleon2606's pinned .def")
    lines = data.decode("ascii").splitlines()
    if lines[:2] != ["LIBRARY xinput9_1_0.dll", "EXPORTS"]:
        raise ValueError("unexpected .def header")
    result = []
    for line in lines[2:]:
        name, eq, internal, ordinal = line.split()
        if eq != "=" or not ordinal.startswith("@"):
            raise ValueError("unexpected .def line: " + line)
        result.append((name, internal, int(ordinal[1:])))
    return result


# T36.c2: our exports beside his .def's (name, internal, ordinal): the pad type aio/core/padart.c asks for
# T41.c1: + VinceControllerPadTypeLive, the cached answer padart.c reads every frame
OUR_EXPORTS = [("VinceControllerPadType", "VinceControllerPadType@0", 100),
               ("VinceControllerPadTypeLive", "VinceControllerPadTypeLive@0", 101)]


def build(work, bin_dir=None, test=False):
    """Build xinput9_1_0.dll with every intermediate under work; return its bytes. Tools from bin_dir (absolute)
    when given, else PATH. test=True (host tests only): -DVINCE_CTL_TEST, system XInput = env VINCE_CTL_TEST_XINPUT."""
    def tool(name):
        return str(Path(bin_dir) / (name + ".exe")) if bin_dir else name

    def run(*arguments):
        subprocess.run(list(map(str, arguments)), check=True)

    native = _load_native()
    native.require_toolchain(tool)
    native.require_headers()
    out = Path(work)
    out.mkdir(parents=True, exist_ok=True)
    source = out / "xinput_proxy.c"
    source.write_text(patched_source(), encoding="ascii", newline="\n")
    sdk = native.ROOT / "build/dependencies/windows-sdk/c/Include/10.0.28000.0"
    flags = ["--target=i686-pc-windows-msvc", "-O2", "-Wall", "-Werror", "-fno-stack-protector"]
    if test:
        flags += ["-DVINCE_CTL_TEST=1"]   # never in the shipped build
    for directory in (native.ROOT / "build/dependencies/msvc-headers", sdk / "um", sdk / "shared", sdk / "ucrt"):
        flags += ["-isystem", str(directory)]
    run(tool("clang"), *flags, "-c", source, "-o", out / "xinput_proxy.obj")
    definition = out / "kernel32.def"
    definition.write_text("LIBRARY kernel32.dll\nEXPORTS\n" + "\n".join(KERNEL32) + "\n")
    run(tool("llvm-dlltool"), "-m", "i386", "-k", "-d", definition, "-l", out / "kernel32.lib")
    run(tool("llvm-rc"), "-no-preprocess", "/fo", out / "version.res", ROOT / "src/version.rc")
    dll = out / "xinput9_1_0.dll"
    # stdcall exports need the explicit decorated form (C0114); names and ordinals = his .def
    run(tool("lld-link"), "/dll", "/nodefaultlib", "/timestamp:" + LINK_TIMESTAMP, "/release", "/machine:x86",
        "/entry:DllMain@12",
        *(f"/export:{name}=_{internal},@{ordinal}" for name, internal, ordinal in exports() + OUR_EXPORTS),
        "/out:" + str(dll), out / "xinput_proxy.obj", out / "version.res", out / "kernel32.lib")
    return dll.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--twice", action="store_true", help="build twice in fresh scratch dirs, assert identical")
    args = parser.parse_args()
    works = [SCRATCH / "build_proxy_a"] + ([SCRATCH / "build_proxy_b"] if args.twice else [])
    try:
        for work in works:
            if work.exists():
                shutil.rmtree(work)
        outputs = [build(work) for work in works]
    finally:
        for work in works:
            shutil.rmtree(work, ignore_errors=True)
    digest = hashlib.sha256(outputs[0]).hexdigest()
    print(f"xinput9_1_0.dll {len(outputs[0])} bytes sha256 {digest}")
    if any(data != outputs[0] for data in outputs):
        raise SystemExit("builds differ")
    if digest != PROXY_SHA256:
        raise SystemExit(f"sha256 differs from the pin {PROXY_SHA256}")


if __name__ == "__main__":
    main()
