/*
 * AIO core (2.8 T22.c6): Fullscreen at a lower resolution with the screen's shape fills the screen (checklist item 60;
 * cause and prototype P4: docs/aio/evidence/2.8/fullscreen/TRACE.md, cookbook C0335). AIO host only, always on.
 * Three call sites, each `mov ecx,[eax]; call [ecx+N]` (8B 08 FF 51 N, after the pushed args; full before-bytes from the
 * pushes compared, all or none patched) -> `call rel32` to a stdcall helper with the method's own arguments:
 * - 0x4627A0 (Apply, SetFullscreenState slot 10, 0x4627A2): pass-through; only refreshes the native size first.
 * - 0x4627C4 (Apply, ResizeTarget slot 14, 0x4627C6): under gate G the game's DXGI_MODE_DESC is copied with only
 *   Width/Height set to native (refresh 6000/100, format, scanline, scaling 0 kept as the game gave them).
 * - 0x466ADA (re-activation, SetFullscreenState slot 10, 0x466ADC): called through; under G, hr 0 -> ResizeTarget
 *   {native, 6000/100, swap chain format, scanline 1, scaling 0}; hr 0x087A0008 (MODE_CHANGE_IN_PROGRESS) -> a retry
 *   from the Present path: SetFullscreenState(TRUE, NULL) every >= 500 ms, at most 5 tries, only while the game
 *   window is in front and the game's fullscreen setting [0xB58EBC] is 1, then the same ResizeTarget.
 * G: the swap chain is fullscreen (ResizeTarget: GetFullscreenState TRUE) or being set fullscreen (TRUE), and its mode
 * (ResizeTarget: the given desc; SetFullscreenState: GetDesc's buffers) has the native shape within 0.5 % and is
 * narrower (fullscreen.h fs_same_shape_lower). Native = the containing output's DesktopCoordinates, read only while
 * GetFullscreenState says windowed (at each hooked call and every FS_REFRESH_FRAMES frames from the Present path),
 * never the mode list's largest entry; none read yet -> G is false. Windowed ResizeTarget (0x462808/0x462831),
 * Borderless, native and other shapes: the game's arguments, untouched. Any COM failure: the game's call as it was.
 * Our own COM calls go through the vtable, never through these sites; a busy count keeps nested hooked calls (DXGI's
 * window messages) plain pass-throughs. The Present path (fullscreen_frame_attach, after padart's: VinceFix's Present
 * call -> fs_present -> its old target) allocates nothing: a flag test per frame, the retry is a few integers.
 */
#include "kernel32.h"
#include "fullscreen.h"

void log_text(const char *text);                       /* VinceFix's log */
typedef struct { char text[800]; unsigned length; } Line; /* VinceFix's vincefix.h:63-70 */
void begin(Line *line);
void put(Line *line, const char *s);
void put_dec(Line *line, unsigned long long v, int width);
void put_hex(Line *line, unsigned long long v);
void emit(Line *line);
int pickup_memory_ok(const void *p, u32 n, int write); /* halo.c */
extern unsigned long g_exe_base;                       /* VinceFix: Vince.exe's load address (core.c step 3) */
extern void *g_self;                                   /* core.c: this DLL */
__declspec(dllimport) int WINAPI QueryPerformanceCounter(long long *);
__declspec(dllimport) int WINAPI QueryPerformanceFrequency(long long *);
__declspec(dllimport) void *WINAPI GetForegroundWindow(void);

#define SLOT_RELEASE 2
#define SLOT_SET_FULLSCREEN 10 /* IDXGISwapChain (VinceFix vincefix.h:135-136) */
#define SLOT_GET_FULLSCREEN 11
#define SLOT_GET_DESC 12
#define SLOT_RESIZE_TARGET 14
#define SLOT_CONTAINING_OUTPUT 15
#define SLOT_OUTPUT_DESC 7     /* IDXGIOutput::GetDesc */
#define FS_RETRY_MS 500
#define FS_REFRESH_FRAMES 256  /* the Present path's native refresh while windowed */
#define FS_PRESENT_RVA 0x641DDu /* VinceFix's `push eax; call rel32` (present.c PRESENT_SITE_PATCH), as padart.c */
#define FS_SETTING_VA 0xB58EBCu /* the game's fullscreen setting, tested before 0x466ADC (cmp [0xB58EBC], 1) */

typedef struct { u32 width, height, refresh_num, refresh_den, format, scanline, scaling; } ModeDesc; /* DXGI_MODE_DESC */
typedef struct { ModeDesc buffer; u32 sample_count, sample_quality, usage, buffer_count; void *window;
                 int windowed; u32 effect, flags; } SwapDesc;                                   /* DXGI_SWAP_CHAIN_DESC */
typedef struct { u16 device_name[32]; int left, top, right, bottom; int attached; u32 rotation; void *monitor; } OutDesc;
_Static_assert(sizeof(ModeDesc) == 28 && sizeof(SwapDesc) == 60 && sizeof(OutDesc) == 92, "DXGI 32-bit layouts");

typedef long (WINAPI *SetFsFn)(void *, int, void *);
typedef long (WINAPI *GetFsFn)(void *, int *, void **);
typedef long (WINAPI *GetDescFn)(void *, void *);
typedef long (WINAPI *ResizeTargetFn)(void *, const ModeDesc *);
typedef long (WINAPI *GetOutFn)(void *, void **);
typedef u32 (WINAPI *ReleaseFn)(void *);
typedef long (WINAPI *PresentFn)(void *, u32, u32);
static void *method(void *object, unsigned slot) { return (*(void ***)object)[slot]; }

static u32 g_native_w, g_native_h; /* 0 until read while windowed */
static int g_busy;                 /* our own calls in flight: hooked calls inside them pass through */
static long long g_retry_gap;      /* FS_RETRY_MS in QPC ticks; 0 = no retry */
static PresentFn g_fs_next;        /* the Present call's old target */
/* The re-activation hook (window thread) asks the Present path (render thread): 1 arm, 2 cancel. */
static int g_retry_req;
static void *g_retry_sc, *g_retry_window;
static FsRetry g_retry;            /* render thread only */
static u32 g_frames;

static u32 R(u32 va) { return (u32)g_exe_base + va - 0x400000u; }

static void fs_log(const char *what, u32 a, u32 b, long hr) {
    Line line; begin(&line);
    put(&line, "fullscreen: "); put(&line, what);
    if (a) { put(&line, " "); put_dec(&line, a, 0); put(&line, "x"); put_dec(&line, b, 0); }
    put(&line, ", hr "); put_hex(&line, (u32)hr);
    emit(&line);
}

/* GetFullscreenState: -1 failed, 0 windowed (then native = the containing output's desktop size, re-read), 1 fullscreen. */
static int fs_state(void *sc) {
    int fs = 0;
    void *out = 0;
    OutDesc d;
    if (((GetFsFn)method(sc, SLOT_GET_FULLSCREEN))(sc, &fs, 0) < 0) return -1;
    if (fs) return 1;
    if (((GetOutFn)method(sc, SLOT_CONTAINING_OUTPUT))(sc, &out) < 0 || !out) return 0;
    long hr = ((GetDescFn)method(out, SLOT_OUTPUT_DESC))(out, &d);
    ((ReleaseFn)method(out, SLOT_RELEASE))(out);
    if (hr >= 0 && d.right > d.left && d.bottom > d.top) {
        __atomic_store_n(&g_native_w, (u32)(d.right - d.left), __ATOMIC_RELAXED);
        __atomic_store_n(&g_native_h, (u32)(d.bottom - d.top), __ATOMIC_RELAXED);
    }
    return 0;
}

/* 1 when the caller may run our logic (and must call fs_leave), 0 inside one of our own calls (pass-through). */
static int fs_enter(void) {
    if (!__atomic_fetch_add(&g_busy, 1, __ATOMIC_SEQ_CST)) return 1;
    __atomic_fetch_sub(&g_busy, 1, __ATOMIC_SEQ_CST);
    return 0;
}
static void fs_leave(void) { __atomic_fetch_sub(&g_busy, 1, __ATOMIC_SEQ_CST); }

/* After a SetFullscreenState(TRUE) of ours or the game's under G: the native mode at the game's 60 Hz. */
static long fs_native_target(void *sc, u32 format) {
    ModeDesc m = {__atomic_load_n(&g_native_w, __ATOMIC_RELAXED), __atomic_load_n(&g_native_h, __ATOMIC_RELAXED),
                  6000, 100, format, 1, 0};
    return ((ResizeTargetFn)method(sc, SLOT_RESIZE_TARGET))(sc, &m);
}

/* G for a swap chain being set fullscreen: its buffers' size; also its format and window. */
static int fs_gate_buffers(void *sc, SwapDesc *d) {
    u32 nw = __atomic_load_n(&g_native_w, __ATOMIC_RELAXED), nh = __atomic_load_n(&g_native_h, __ATOMIC_RELAXED);
    if (((GetDescFn)method(sc, SLOT_GET_DESC))(sc, d) < 0) return 0;
    return fs_same_shape_lower(d->buffer.width, d->buffer.height, nw, nh);
}

/* 0x4627A0: Apply's SetFullscreenState; the swap chain is still windowed here when coming from windowed. */
static long WINAPI fs_apply_set(void *sc, int fullscreen, void *target) {
    if (sc && fs_enter()) { fs_state(sc); fs_leave(); }
    return ((SetFsFn)method(sc, SLOT_SET_FULLSCREEN))(sc, fullscreen, target);
}

/* 0x4627C4: Apply's ResizeTarget(&mode_vector[index]). */
static long WINAPI fs_apply_target(void *sc, const ModeDesc *mode) {
    ResizeTargetFn resize = (ResizeTargetFn)method(sc, SLOT_RESIZE_TARGET);
    if (!sc || !mode || !fs_enter()) return resize(sc, mode);
    u32 nw = __atomic_load_n(&g_native_w, __ATOMIC_RELAXED), nh = __atomic_load_n(&g_native_h, __ATOMIC_RELAXED);
    if (fs_state(sc) == 1 && fs_same_shape_lower(mode->width, mode->height, nw, nh)) {
        ModeDesc m = *mode;
        m.width = nw, m.height = nh;
        long hr = resize(sc, &m);
        fs_log("Apply: ResizeTarget at native", nw, nh, hr);
        if (hr >= 0) { fs_leave(); return hr; }
    }
    fs_leave();
    return resize(sc, mode); /* not G, or ours failed: the game's call as it was */
}

/* 0x466ADA: the re-activation SetFullscreenState(TRUE, NULL) when the game's setting is Fullscreen. */
static long WINAPI fs_activate(void *sc, int fullscreen, void *target) {
    SetFsFn set = (SetFsFn)method(sc, SLOT_SET_FULLSCREEN);
    if (!sc || fullscreen != 1 || !fs_enter()) return set(sc, fullscreen, target);
    SwapDesc d;
    int gate = fs_state(sc) >= 0 && fs_gate_buffers(sc, &d);
    long hr = set(sc, fullscreen, target);
    if (gate && hr == 0)
        fs_log("re-activation: ResizeTarget at native", g_native_w, g_native_h, fs_native_target(sc, d.buffer.format));
    if (gate && (u32)hr == FS_IN_PROGRESS && g_retry_gap) {
        g_retry_sc = sc, g_retry_window = d.window;
        __atomic_store_n(&g_retry_req, 1, __ATOMIC_RELEASE);
        fs_log("re-activation in progress: retry armed", 0, 0, hr);
    } else {
        __atomic_store_n(&g_retry_req, 2, __ATOMIC_RELEASE); /* the game's own call settled it */
    }
    fs_leave();
    return hr;
}

/* Render thread, before VinceFix's Present: the retry, else every FS_REFRESH_FRAMES frames the windowed native size. */
static __attribute__((noinline)) void fs_frame(void *sc) {
    int req = __atomic_exchange_n(&g_retry_req, 0, __ATOMIC_ACQUIRE);
    long long now = 0;
    if (req == 2) g_retry.armed = 0;
    if (req == 1) { QueryPerformanceCounter(&now); fs_retry_arm(&g_retry, now, g_retry_gap); }
    if (!g_retry.armed) {
        if (g_frames % FS_REFRESH_FRAMES == 0 && fs_enter()) { fs_state(sc); fs_leave(); }
        return;
    }
    if (sc != g_retry_sc) { g_retry.armed = 0; return; }
    QueryPerformanceCounter(&now);
    int front = GetForegroundWindow() == g_retry_window && *(const u32 *)R(FS_SETTING_VA) == 1;
    int step = fs_retry_step(&g_retry, now, front);
    if (step == FS_CANCEL) fs_log("retry cancelled (game window not in front or not Fullscreen)", 0, 0, 0);
    if (step != FS_TRY || !fs_enter()) return;
    SwapDesc d;
    long hr = ((SetFsFn)method(sc, SLOT_SET_FULLSCREEN))(sc, 1, 0);
    fs_retry_result(&g_retry, (u32)hr);
    fs_log("retry: SetFullscreenState(TRUE)", 0, 0, hr);
    if (hr == 0 && fs_gate_buffers(sc, &d))
        fs_log("retry: ResizeTarget at native", g_native_w, g_native_h, fs_native_target(sc, d.buffer.format));
    fs_leave();
}

static long WINAPI fs_present(void *sc, u32 sync, u32 flags) {
    if (++g_frames % FS_REFRESH_FRAMES == 0 || g_retry.armed || __atomic_load_n(&g_retry_req, __ATOMIC_RELAXED))
        fs_frame(sc);
    return g_fs_next(sc, sync, flags);
}

/* ---- at load (DllMain, core.c step 6/7; the game is not running yet) ---------------------------------------------- */

static const struct { u32 va, len, at; u8 before[7]; void *hook; } FS_SITES[3] = {
    {0x46279F, 6, 1, {0x50, 0x8B, 0x08, 0xFF, 0x51, 0x28}, (void *)fs_apply_set},          /* push eax; mov ecx,[eax]; call [ecx+0x28] */
    {0x4627C2, 7, 2, {0x52, 0x50, 0x8B, 0x08, 0xFF, 0x51, 0x38}, (void *)fs_apply_target}, /* push edx; push eax; ...; call [ecx+0x38] */
    {0x466AD9, 6, 1, {0x50, 0x8B, 0x08, 0xFF, 0x51, 0x28}, (void *)fs_activate},           /* push eax; ...; call [ecx+0x28] */
};

static int fs_write(u8 *at, const u8 *bytes) {
    u32 old, i;
    if (!VirtualProtect(at, 5, 0x40u, &old)) return 0;
    for (i = 0; i < 5; i++) at[i] = bytes[i];
    VirtualProtect(at, 5, old, &old);
    FlushInstructionCache(GetCurrentProcess(), at, 5);
    return 1;
}

/* The three call sites, all or none (each compared from its pushes); a log line either way. */
void fullscreen_attach(void) {
    u32 i, k;
    for (i = 0; i < 3; i++) {
        const u8 *site = (const u8 *)R(FS_SITES[i].va);
        if (!pickup_memory_ok(site, FS_SITES[i].len, 0)) break;
        for (k = 0; k < FS_SITES[i].len && site[k] == FS_SITES[i].before[k]; k++) {}
        if (k < FS_SITES[i].len) break;
    }
    if (i < 3) { log_text("fullscreen: compatibility check failed (SetFullscreenState/ResizeTarget calls); off"); return; }
    for (i = 0; i < 3; i++) {
        u8 *at = (u8 *)R(FS_SITES[i].va) + FS_SITES[i].at, call[5];
        u32 rel = (u32)FS_SITES[i].hook - ((u32)at + 5);
        call[0] = 0xE8;
        for (k = 0; k < 4; k++) call[1 + k] = (u8)(rel >> (8 * k));
        if (!fs_write(at, call)) {
            while (i--) fs_write((u8 *)R(FS_SITES[i].va) + FS_SITES[i].at, FS_SITES[i].before + FS_SITES[i].at);
            log_text("fullscreen: a call site is not writable; off");
            return;
        }
    }
    log_text("fullscreen: on (Apply SetFullscreenState/ResizeTarget 0x4627A2/0x4627C6, re-activation 0x466ADC)");
}

/* After padart_frame_attach: VinceFix's Present call (+0x641DD, a call into this DLL) -> fs_present -> its old target.
   Without it the re-activation retry is off (the hooks above still run). */
void fullscreen_frame_attach(void) {
    u8 *site = (u8 *)R(0x400000u + FS_PRESENT_RVA);
    const u8 *self = (const u8 *)g_self;
    u32 self_size = self ? *(const u32 *)(self + *(const u32 *)(self + 0x3C) + 0x50) : 0, old, i;
    long long frequency = 0;
    QueryPerformanceFrequency(&frequency);
    if (!pickup_memory_ok(site, 6, 0) || site[0] != 0x50 || site[1] != 0xE8 ||
        (u32)site + 6 + *(const u32 *)(site + 2) - (u32)self >= self_size || frequency < 1000 || frequency > 0xFFFFFFFFll) {
        log_text("fullscreen: retry off (VinceFix's Present call at +0x641DD is not there)");
        return;
    }
    g_fs_next = (PresentFn)((u32)site + 6 + *(const u32 *)(site + 2));
    u32 rel = (u32)fs_present - ((u32)site + 6);
    if (!VirtualProtect(site + 2, 4, 0x40u, &old)) { log_text("fullscreen: retry off (the Present call is not writable)"); return; }
    for (i = 0; i < 4; i++) site[2 + i] = (u8)(rel >> (8 * i));
    VirtualProtect(site + 2, 4, old, &old);
    FlushInstructionCache(GetCurrentProcess(), site + 2, 4);
    g_retry_gap = (long long)((u32)frequency / 1000u) * FS_RETRY_MS;
    log_text("fullscreen: retry on (VinceFix's Present call at +0x641DD)");
}
