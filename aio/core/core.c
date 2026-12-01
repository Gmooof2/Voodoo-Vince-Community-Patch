/*
 * AIO core: X3DAudio1_7.dll for Voodoo Vince Remastered (32-bit), built by `aio/build.py dll` from the three 1.3 trees
 * compiled with -DVINCE_AIO (their own DllMains, duplicate CRT stubs and exports compiled out):
 *   VinceFix   (VinceFix/release/github-1.3): log, DPI, thread unpinning, present hold; X3DAudio exports (thunks.s),
 *              forwarded to the system xaudio2_9.dll, else the system X3DAudio1_7.dll (audio.c)
 *   VinceAudio (Xaudio2 rework/src/adapter): create(), the one CoCreateInstance dispatcher on Vince.exe +0x2D63D0
 *   VinceSteam (VinceSteam/src): the heat shimmer install()
 * This file is the one DllMain; order: docs/aio/DLL_LAYOUT.md "Recommended target layout" 1. No LoadLibrary under the loader lock: the
 * forwarding targets and the XAudio2 backend load later, on first use. Each subsystem keeps its own log; the settings
 * are one VinceAIO.ini next to this DLL (1.4 T7), a section per subsystem ([VinceFix], [VinceAudio], [VinceSteam]).
 * 2.2 T3 (I31): the composed Vince.exe's Frame cap row cell (tag 'FCP1' at RVA 0x87E040) goes to VinceFix, which fills it
 * and writes the row's changes to [VinceFix] FrameCap.
 * 2.2 T21: the HUD cell (tag 'HUD1' at RVA 0x87E060, aio/build.py hudedges) gets [VinceHud] HudLayout and HudMargin.
 * 2.2 T22: its +0xC gets hud_save, which the HUD rows (aio/build.py hudmenu; 2.3 T11: on the Interface page) call to keep
 *   them in the ini.
 * 2.3 T11: the focus cell (tag 'FOC1' at RVA 0x87E070, aio/build.py focuspause) gets [VinceFocus] PauseWhenUnfocused;
 * its +0xC gets focus_save.
 * 2.3.3 T4 (X3): DllMain classifies the host first (host_class.h); only a composed Vince.exe or a marked test host
 * (aio/core/test/host_mark.h) runs the patch; stock and unknown Vince.exe log one line; anything else gets nothing.
 */
#include "kernel32.h"
#include "host_class.h"

#define DLL_PROCESS_ATTACH 1
#define AIO_HOST_SIZE 0x87A000u /* SizeOfImage of the AIO Vince.exe and up (VinceAudio loader.c:24) */
#define COCREATE_SLOT 0x2D63D0u /* the dispatcher's import slot (VinceAudio loader.c:30) */
#define FRAMECAP_CELL 0x87E040u /* RVA of I31's RW cell, .vfogd+0x40 (aio/build.py adapt_framecap, 2.2 T3) */
#define FRAMECAP_TAG 0x31504346u /* 'FCP1' */
#define HUD_CELL 0x87E060u /* RVA of hudedges' RW cell, .vfogd+0x60 (2.2 T21): +4 layout, +8 margin, +0xC save cb (T22) */
#define HUD_TAG 0x31445548u /* 'HUD1' */
#define HUD_MARGIN_MAX 960u /* virtual px; the exe takes layout > 2 as centred and margin > 960 as 0 */
#define FOCUS_CELL 0x87E070u /* RVA of focuspause's RW cell, .vfogd+0x70 (2.3 T11): +4 mode, +0xC save cb */
#define FOCUS_TAG 0x31434F46u /* 'FOC1' */

/* VinceFix (vincefix.h) */
extern void *g_self;
extern unsigned long g_exe_base;
void init_log_path(void);
void log_text(const char *text);
void log_off(void); /* common.c, VINCE_AIO: drops every later line */
void set_dpi_awareness(void);
void unpin_threads(void);
void setup_present_hold(void);
void vincefix_set_ini(const u16 *path); /* settings.c, VINCE_AIO */
void vincefix_set_menu(u32 *cell); /* settings.c, VINCE_AIO: the Frame cap row's cell */
/* VinceAudio (bridge_engine.c, loader.c) */
void va_set_module(void *module);
int va_install(void *image);
void va_read_ini(const u16 *path); /* bridge_engine.c, VINCE_AIO: MasterVolume, read once */
/* VinceSteam (vincesteam.c) */
void vincesteam_attach(const u16 *ini);
/* Halo (halo.c, 1.6 T4) */
void halo_attach(u8 *image);
void lightdecay_attach(u8 *image, u32 size); /* lightdecay.c (2.5 T14) */
void eyeglow_attach(void); /* eyeglow.c (2.7 T16.c2) */
void padart_attach(u8 *image, u32 size); /* padart.c (2.5 T36.c2) */
void padart_frame_attach(void);          /* padart.c (2.5 T41.c2): its live swap's frame point */
void fullscreen_attach(void), fullscreen_frame_attach(void); /* fullscreen.c (2.8 T22.c6) */
void crashcap_run(void);                 /* crashcap.c (2.8 T20.c1): the game's old crash dumps */
#ifdef VINCE_COMPARE
/* Comparison build only (2.3 T13, compare.c; docs/aio/COMPARE.md "## Host") */
int compare_attach(u8 *image, u32 size, const u16 *ini);
#endif

/* <this DLL's folder>VinceAIO.ini in ini[cap]; "" when the name fails, is truncated or has no folder (then every
   subsystem runs on its defaults). */
static void ini_path(void *module, u16 *ini, u32 cap) {
    static const char name[] = "VinceAIO.ini";
    u32 n = GetModuleFileNameW(module, ini, cap);
    if (n >= cap) n = 0;
    while (n && ini[n - 1] != '\\') n--;
    if (n + sizeof name > cap) n = 0;
    if (n) for (u32 i = 0; i < sizeof name; i++) ini[n + i] = (u16)name[i];
    else ini[0] = 0;
}

static int same_text(const char *a, const char *b, int fold) {
    for (;; a++, b++) {
        char x = *a, y = *b;
        if (fold && x >= 'A' && x <= 'Z') x = (char)(x + 32);
        if (fold && y >= 'A' && y <= 'Z') y = (char)(y + 32);
        if (x != y) return 0;
        if (!x) return 1;
    }
}

static int same_wide(const u16 *a, const char *b) { /* b lower-case ASCII; a folded */
    for (;; a++, b++) {
        u16 x = *a;
        if (x >= 'A' && x <= 'Z') x = (u16)(x + 32);
        if (x != (u8)*b) return 0;
        if (!x) return 1;
    }
}

/* Pure: [VinceHud] HudLayout and HudMargin text ("" = not set) -> out[0] layout (0 centred, 1 edges, 2 wide), out[1]
   margin (0..960). Strict: anything else is 0. Returns bit 1 when HudLayout fell back, bit 2 when HudMargin did. */
static int hud_parse(const u16 *layout, const u16 *margin, u32 *out) {
    static const char *const names[] = {"centred", "edges", "wide", "centered"};
    int bad = 0;
    out[0] = 0, out[1] = 0;
    if (*layout) {
        bad |= 1;
        for (u32 i = 0; i < 4; i++)
            if (same_wide(layout, names[i])) { out[0] = i == 3 ? 0 : i; bad &= ~1; break; }
    }
    if (*margin) {
        u32 v = 0;
        const u16 *p = margin;
        for (; *p >= '0' && *p <= '9' && v <= HUD_MARGIN_MAX; p++) v = v * 10 + (u32)(*p - '0');
        if (*p || v > HUD_MARGIN_MAX) bad |= 2;
        else out[1] = v;
    }
    return bad;
}

static const char *const hud_shown[] = {"centred", "edges", "wide"};

/* One VinceFix log line "hud: layout X, margin N<notes><tail>" for v[0] layout (0..2), v[1] margin. */
static void hud_log(const u32 *v, int bad, const char *tail) {
    char line[160], *p = line, d[12], *q = d + 12;
    const char *parts[] = {"hud: layout ", hud_shown[v[0]], ", margin ", 0,
                           bad & 1 ? "; HudLayout not understood, centred used" : "",
                           bad & 2 ? "; HudMargin not 0-960, 0 used" : "", tail};
    u32 m = v[1];
    *--q = 0;
    do *--q = (char)('0' + m % 10); while (m /= 10);
    parts[3] = q;
    for (u32 i = 0; i < 7; i++)
        for (const char *s = parts[i]; *s; s++) *p++ = *s;
    *p = 0;
    log_text(line);
}

static u32 *g_hud_cell;      /* set once in DllMain, before the menu can call hud_save */
static u16 g_hud_ini[520];   /* DllMain's VinceAIO.ini path, kept for hud_save ("" = none) */

/* 2.2 T22: the HUD cell's +0xC. The exe's HUD layout / HUD margin rows store +4 / +8, then call this on the game's menu
   thread: keep both in [VinceHud] when VinceAIO.ini is there (never creates it, as VinceFix settings.c menu_cap). */
static void __stdcall hud_save(void) {
    u32 v[2] = {g_hud_cell[1], g_hud_cell[2]};
    if (v[0] > 2) v[0] = 0;               /* the exe draws layout > 2 as centred */
    if (v[1] > HUD_MARGIN_MAX) v[1] = 0;  /* and margin > 960 as 0 */
    if (g_hud_ini[0] && GetFileAttributesW(g_hud_ini) != 0xFFFFFFFFu) {
        u16 text[12], *p = text + 11;
        u32 n = v[1];
        *p = 0;
        do *--p = (u16)('0' + n % 10); while (n /= 10);
        u16 name[8];
        u32 i = 0;
        for (const char *s = hud_shown[v[0]]; *s; s++) name[i++] = (u16)*s;
        name[i] = 0;
        WritePrivateProfileStringW(L"VinceHud", L"HudLayout", name, g_hud_ini);
        WritePrivateProfileStringW(L"VinceHud", L"HudMargin", p, g_hud_ini);
    }
    hud_log(v, 0, " (Interface menu)");   /* was " (video menu)" before 2.3 T11 */
}

/* The HUD cell's +4 and +8 from <ini> [VinceHud] (defaults when the path is ""), one VinceFix log line; +0xC = hud_save. */
static void hud_fill(u32 *cell, const u16 *ini) {
    u16 layout[16] = {0}, margin[16] = {0};
    if (ini[0]) {
        GetPrivateProfileStringW(L"VinceHud", L"HudLayout", L"", layout, 16, ini);
        GetPrivateProfileStringW(L"VinceHud", L"HudMargin", L"", margin, 16, ini);
    }
    u32 v[2];
    int bad = hud_parse(layout, margin, v);
    cell[1] = v[0];
    cell[2] = v[1];
    hud_log(v, bad, "");
    for (u32 i = 0; i < 520 && (g_hud_ini[i] = ini[i]); i++) {}
    g_hud_cell = cell;
    cell[3] = (u32)hud_save;
}

static u32 *g_focus_cell;    /* set once in DllMain, before the menu can call focus_save */

/* One VinceFix log line "focus: pause when unfocused on|off<note><tail>" for mode (1 = keep running, else pause). */
static void focus_log(u32 mode, int bad, const char *tail) {
    char line[128], *p = line;
    const char *parts[] = {"focus: pause when unfocused ", mode == 1 ? "off" : "on",
                           bad ? "; PauseWhenUnfocused not 0 or 1, 1 used" : "", tail};
    for (u32 i = 0; i < 4; i++)
        for (const char *s = parts[i]; *s; s++) *p++ = *s;
    *p = 0;
    log_text(line);
}

/* 2.3 T11: the focus cell's +0xC. A menu row stores +4, then calls this: keep it in [VinceFocus] when VinceAIO.ini is
   there (never creates it, as hud_save). */
static void __stdcall focus_save(void) {
    u32 mode = g_focus_cell[1] == 1 ? 1 : 0;   /* the exe pauses on any mode but 1 */
    if (g_hud_ini[0] && GetFileAttributesW(g_hud_ini) != 0xFFFFFFFFu)
        WritePrivateProfileStringW(L"VinceFocus", L"PauseWhenUnfocused", mode ? L"0" : L"1", g_hud_ini);
    focus_log(mode, 0, " (menu)");
}

/* The focus cell's +4 from <ini> [VinceFocus] PauseWhenUnfocused: "0" -> 1 (keep running), "1", missing or anything
   else -> 0 (pause, stock; anything else logged); one VinceFix log line; +0xC = focus_save. After hud_fill (its path). */
static void focus_fill(u32 *cell, const u16 *ini) {
    u16 text[16] = {0};
    if (ini[0]) GetPrivateProfileStringW(L"VinceFocus", L"PauseWhenUnfocused", L"", text, 16, ini);
    u32 mode = text[0] == '0' && !text[1];
    int bad = text[0] && !mode && !(text[0] == '1' && !text[1]);
    cell[1] = mode;
    focus_log(mode, bad, "");
    for (u32 i = 0; i < 520 && (g_hud_ini[i] = ini[i]); i++) {}
    g_focus_cell = cell;
    cell[3] = (u32)focus_save;
}

/* Read only: the RVA of the host's ole32!CoCreateInstance import slot (by name, through the import directory), 0 if none. */
static u32 cocreate_slot(const u8 *image, u32 pe) {
    u32 dir = *(const u32 *)(image + pe + 24 + 96 + 8); /* data directory 1 */
    if (!dir) return 0;
    /* IMAGE_IMPORT_DESCRIPTOR: OriginalFirstThunk, TimeDateStamp, ForwarderChain, Name, FirstThunk */
    for (const u32 *d = (const u32 *)(image + dir); d[3]; d += 5) {
        if (!d[0] || !same_text((const char *)(image + d[3]), "ole32.dll", 1)) continue;
        const u32 *names = (const u32 *)(image + d[0]);
        for (u32 i = 0; names[i]; i++)
            if (!(names[i] & 0x80000000u) && same_text((const char *)(image + names[i] + 2), "CoCreateInstance", 0))
                return d[4] + 4 * i;
    }
    return 0;
}

int WINAPI DllMain(void *module, u32 reason, void *reserved) {
    (void)reserved;
    if (reason != DLL_PROCESS_ATTACH) return 1;
    g_self = module; /* the forwarders' self check (audio.c load_system) */
    DisableThreadLibraryCalls(module);
    /* 0. the host (2.3.3 T4, X3; host_class.h): only a composed Vince.exe or a marked test host runs the patch; the
       forwarders work for every host, and DllMain never returns 0 */
    {
        u16 host[520];
        u32 n = GetModuleFileNameW(0, host, 520);
        int kind = host_class(GetModuleHandleW(0), n && n < 520 ? host : 0);
        if (kind == HOST_OTHER) return 1; /* no log, no DPI, no import patch */
        if (kind == HOST_STOCK || kind == HOST_VINCE) {
            init_log_path();
            log_text(kind == HOST_STOCK ? "stock Vince.exe: patch inactive, run the installer"
                                        : "unknown Vince.exe: patch inactive, run the installer");
            log_off(); /* the one line: later ones (the forwarders' "forwarding to", 2.3.3 T4.c4) are dropped */
            return 1;
        }
    }
    /* 1. VinceFix's log */
    u16 ini[520]; /* VinceAIO.ini, handed to each subsystem before it runs */
    ini_path(module, ini, 520);
    init_log_path();
    log_text("VinceFix 1.3 loaded"); /* also the install.ps1 marker */
    crashcap_run(); /* 2.8 T20.c1 (crashcap.c): the newest 3 vince_*_crash_*.mdmp beside the exe stay, older ones go */
    /* 2. DPI awareness, before the game creates its window */
    set_dpi_awareness();
    /* 3. the host: PE32 check, thread unpinning (VinceFix's install_hooks without its CoCreateInstance hook) */
    u8 *image = GetModuleHandleW(0);
    u32 pe = 0, size = 0;
    if (*(const u16 *)image == 0x5A4D) pe = *(const u32 *)(image + 0x3C);
    if (!pe || *(const u32 *)(image + pe) != 0x4550 || *(const u16 *)(image + pe + 24) != 0x10B) {
        log_text("hook: host is not a PE32 image; not installed");
    } else {
        g_exe_base = (unsigned long)image;
        size = *(const u32 *)(image + pe + 24 + 56);
        unpin_threads();
    }
    /* 4. the CoCreateInstance dispatcher: VinceAudio's create() (XAudio2 2.7 -> VinceAudio, all else -> ole32) */
    if (size >= AIO_HOST_SIZE && cocreate_slot(image, pe) != COCREATE_SLOT) {
        log_text("core: Vince.exe's ole32!CoCreateInstance import slot is not at +0x2D63D0; not loaded");
        return 1; /* was 0; 2.3.3 T4: forward only from here (a failed DllMain would fail the game's start) */
    }
    va_set_module(module);
    va_read_ini(ini); /* [VinceAudio] MasterVolume, logged by every create() */
    if (!va_install(image)) { /* refusal kept (loader.c:25-29): wrong code at +0x5CDBF */
        log_text("core: VinceAudio refused this Vince.exe (+0x5CDBF); not loaded");
        return 1; /* was 0; 2.3.3 T4: forward only from here */
    }
    /* 5. VinceSteam */
    if (size >= AIO_HOST_SIZE) vincesteam_attach(ini);
    else log_text("core: host SizeOfImage is below 0x87A000; VinceSteam not installed");
    /* 6. halo (1.6): VoodooPowerFix's legacy pickup halo, only when SpookyPS9 is VoodooPowerFix's (C0033: AIO host only) */
    if (size >= AIO_HOST_SIZE) halo_attach(image);
    /* and the light decay (2.5 T14, lightdecay.c): the 4 light PS entries at variant A, before 0x47AFD0 creates them */
    if (size >= AIO_HOST_SIZE) lightdecay_attach(image, size);
    /* and no lamp glows in the All-Seeing Eye view (2.7 T16.c2, eyeglow.c): two byte-gated hooks, always on */
    if (size >= AIO_HOST_SIZE) eyeglow_attach();
    /* and the PlayStation button sheets (2.5 T36.c2, padart.c): the exe's CreateFileA/fopen slots, before any sheet opens */
    if (size >= AIO_HOST_SIZE) padart_attach(image, size);
    /* 7. VinceFix's present hold, frame cap and live reload ([VinceFix] of VinceAIO.ini), and the video menu's Frame cap row */
    vincefix_set_ini(ini);
    /* and hudedges' layout and margin (2.2 T21), before the game draws its first HUD */
    if (size >= HUD_CELL + 16 && *(const u32 *)(image + HUD_CELL) == HUD_TAG) hud_fill((u32 *)(image + HUD_CELL), ini);
    /* and focuspause's mode (2.3 T11) */
    if (size >= FOCUS_CELL + 16 && *(const u32 *)(image + FOCUS_CELL) == FOCUS_TAG) focus_fill((u32 *)(image + FOCUS_CELL), ini);
    if (size >= FRAMECAP_CELL + 16 && *(const u32 *)(image + FRAMECAP_CELL) == FRAMECAP_TAG) vincefix_set_menu((u32 *)(image + FRAMECAP_CELL));
    if (g_exe_base) setup_present_hold();
    /* and padart's live sheet swap (2.5 T41.c2): VinceFix's Present call -> padart_present (before compare re-points it) */
    if (size >= AIO_HOST_SIZE) padart_frame_attach();
    /* and Fullscreen at a lower same-shape size fills the screen (2.8 T22.c6, fullscreen.c): 3 call sites, then the
       re-activation retry on VinceFix's Present call (after padart's, before compare re-points it) */
    if (size >= AIO_HOST_SIZE) { fullscreen_attach(); fullscreen_frame_attach(); }
#ifdef VINCE_COMPARE
    if (!compare_attach(image, size, ini)) log_text("compare: off (compare_attach refused or not built yet)");
#endif
    return 1;
}
