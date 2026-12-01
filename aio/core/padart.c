/*
 * AIO core (2.5 T36.c2): PlayStation button sheets by pad type (option `controller`). Run once from DllMain (core.c,
 * after lightdecay; AIO host only). Takes Vince.exe's CreateFileA and fopen import slots (cookbook C0112: the slot's old
 * value is kept and every call goes through it, so this DLL imports no open function); the slot RVAs come from the
 * composed exe's imports at build time (aio/build.py build_dll: -DPADART_SLOT_CFA / -DPADART_SLOT_FOPEN).
 * A read-only open (CreateFileA: no write-type access, OPEN_EXISTING, no delete-on-close; fopen: no w, a or + in the
 * mode) of a path ending media\<sheet>.xpr (either slash, any case, "media" a whole path part; sheet = hints,
 * main_white, menus, pausecounters) asks XINPUT9_1_0.dll's VinceControllerPadType (the controller proxy,
 * VinceController/tools/build_proxy.py); on 1 it opens media\ps\<sheet>.xpr (the same path with ps\ inserted, built by
 * aio/build.py options from Chameleon2606's art), and when that open fails the call passes on untouched. No proxy, no
 * export, an answer of 0 or any other path: the call passes on untouched. One VinceFix log line per sheet open with the
 * path as given, the export's answer and the thread id. Runs on any thread; allocates nothing; never writes a file.
 * 2.5 T41.c2, live: padart_frame_attach (core.c, after VinceFix's setup_present_hold) re-points VinceFix's Present call
 * (+0x641DD `push eax; call rel32`, as compare.c) at padart_present, which runs padart_frame and then VinceFix's
 * held_present. padart_frame (Present = the render thread) calls XINPUT9_1_0.dll's VinceControllerPadTypeLive (resolved
 * once, re-resolved every 256 frames while absent; absent = open-time choice only); when its answer (0/1) differs from
 * the set a loaded sheet shows, it finds that sheet's texture anew (the UI font map at VA 0xB63254, a std::map<string,
 * Font*>: node +0x10 key, +0x28 Font*; Font +0x8C texture wrapper; wrapper +0x1C ok, +0x20 inner; inner +4
 * ID3D11Texture2D, +0x24/+0x28 w/h; made at 0x483500 USAGE_DEFAULT R8G8B8A8 1 mip), reads media\<sheet>.xpr or
 * media\ps\<sheet>.xpr through the held CreateFileA (read only; w, h from the file's header must equal the texture's
 * desc, size = 26 + w*h*4 + table), swaps bytes 0 and 2 of each pixel as the loader 0x4777A0 does, and writes it with
 * UpdateSubresource. A failed swap logs why and leaves that sheet as it is. File reads and the VirtualAlloc'd pixel
 * buffer (freed at once) only on a change; no reference is held between frames. The export answers 0 until the game's
 * first XInputGetState (T41.c1): a 0 counts only once the answer has been 1 or has changed, so the open-time choice
 * stays until then. A sheet the game opens again records its new path and set, and the next frame reconciles it.
 */
#include "kernel32.h"

void log_text(const char *text);                       /* VinceFix's log */
int pickup_memory_ok(const void *p, u32 n, int write); /* halo.c: committed, accessible (writable when write) */
extern void *g_self;                                   /* core.c: this DLL */
__declspec(dllimport) void *WINAPI GetProcAddress(void *, const char *);
__declspec(dllimport) u32 WINAPI GetCurrentThreadId(void);
__declspec(dllimport) int WINAPI ReadFile(void *, void *, u32, u32 *, void *);
__declspec(dllimport) int WINAPI CloseHandle(void *);
__declspec(dllimport) int WINAPI GetFileSizeEx(void *, long long *);

#if !defined(PADART_SLOT_CFA) || !defined(PADART_SLOT_FOPEN)
#error "aio/build.py build_dll passes the exe's CreateFileA and fopen import slot RVAs"
#endif

#define PA_PATH 520u
#define PA_WRITE_TYPES 0x520D0116u /* write-type access bits, = compare.c D_WRITE */
#define PA_OPEN_EXISTING 3u
#define PA_DELETE_ON_CLOSE 0x04000000u

typedef void *(WINAPI *CreateFileAFn)(const char *, u32, u32, void *, u32, u32, void *);
typedef void *(__cdecl *FopenFn)(const char *, const char *);
typedef int(WINAPI *PadTypeFn)(void);
typedef long(WINAPI *PresentFn)(void *, u32, u32);

#define PA_PRESENT_RVA 0x641DDu /* VinceFix's `push eax; call rel32` (present.c PRESENT_SITE_PATCH) = compare.c's */
#define PA_FONTS_RVA 0x763254u  /* VA 0xB63254: the UI font map {head, size} (getter 0x4D74B0, lookup 0x4D7530) */
#define PA_MAX_SIDE 4096u       /* bound on a sheet's w and h */
#define PA_MAX_TABLE 0x100000u  /* bound on a sheet's glyph table */

static CreateFileAFn g_cfa;
static FopenFn g_fopen;
static const char *const g_sheets[4] = {"hints", "main_white", "menus", "pausecounters"};
static char g_path[4][PA_PATH]; /* each sheet's path as the game last opened it (the stock path) */
static int g_shown[4] = {-1, -1, -1, -1}; /* the set each sheet shows: -1 not opened, 0 stock, 1 ps */
static int g_dirty;                       /* a sheet opened since the last frame */
static int g_live = -1;                   /* the live answer padart_frame last read */
static int g_trusted;                     /* that answer has been 1 or has changed (not the pre-poll 0) */
static PadTypeFn g_live_fn;
static u32 g_live_wait;
static PresentFn g_held_present;
static u8 *g_image; /* Vince.exe's image (padart_attach) */
static u32 g_size;

static char lower(char c) { return c >= 'A' && c <= 'Z' ? (char)(c + 32) : c; }
static int is_sep(char c) { return c == '\\' || c == '/'; }

/* 1 when path[at..] starts with word (case-insensitive). */
static int word_at(const char *path, u32 at, const char *word) {
    for (u32 i = 0; word[i]; i++)
        if (lower(path[at + i]) != word[i]) return 0;
    return 1;
}

/* The path with ps\ after its media part in out (PA_PATH chars) when it ends <sep or start>media<sep><sheet>.xpr:
   1 + the sheet's index in g_sheets; else 0. */
static int ps_path(const char *path, char *out) {
    u32 n = 0;
    while (path[n])
        if (++n >= PA_PATH - 4) return 0;
    for (u32 k = 0; k < 4; k++) {
        u32 m = 0;
        while (g_sheets[k][m]) m++;
        if (n < 6 + m + 4) continue;
        u32 at = n - (6 + m + 4); /* start of "media" */
        if ((at && !is_sep(path[at - 1])) || !word_at(path, at, "media") || !is_sep(path[at + 5]) ||
            !word_at(path, at + 6, g_sheets[k]) || !word_at(path, at + 6 + m, ".xpr"))
            continue;
        u32 o = 0;
        for (u32 i = 0; i < at + 6; i++) out[o++] = path[i];
        out[o++] = 'p', out[o++] = 's', out[o++] = path[at + 5];
        for (u32 i = at + 6; i <= n; i++) out[o++] = path[i];
        return (int)k + 1;
    }
    return 0;
}

/* XINPUT9_1_0.dll's VinceControllerPadType(); -1 when that module or export is absent. */
static int pad_type(void) {
    void *x = GetModuleHandleW((const u16 *)L"XINPUT9_1_0.dll");
    PadTypeFn f = x ? (PadTypeFn)GetProcAddress(x, "VinceControllerPadType") : 0;
    return f ? f() : -1;
}

/* "padart: <api> <path> -> <ps|stock> (<why>, thread <id>)" */
static void decision_log(const char *api, const char *path, int type, int ps, int missing) {
    char line[PA_PATH + 160], d[12];
    u32 n = 0, v = GetCurrentThreadId(), k = 0;
    const char *parts[] = {"padart: ", api, " ", path, ps ? " -> ps (" : " -> stock (",
                           type < 0 ? "no VinceControllerPadType" : type ? "PadType 1" : "PadType 0",
                           missing ? ", ps file did not open" : "", ", thread "};
    for (u32 i = 0; i < 8; i++)
        for (const char *s = parts[i]; *s && n < sizeof line - 16; s++) line[n++] = *s;
    do d[k++] = (char)('0' + v % 10); while (v /= 10);
    while (k) line[n++] = d[--k];
    line[n++] = ')';
    line[n] = 0;
    log_text(line);
}

/* A sheet open (k = ps_path's answer - 1) chose set ps: keeps its path and the set for padart_frame. */
static void opened(int k, const char *path, int ps) {
    __atomic_store_n(&g_shown[k], -1, __ATOMIC_SEQ_CST); /* the frame skips it while the path changes */
    u32 i = 0;
    for (; path[i] && i < PA_PATH - 1; i++) g_path[k][i] = path[i];
    g_path[k][i] = 0;
    __atomic_store_n(&g_shown[k], ps, __ATOMIC_SEQ_CST);
    __atomic_store_n(&g_dirty, 1, __ATOMIC_SEQ_CST);
}

static void *WINAPI hook_create_file(const char *path, u32 access, u32 share, void *sa, u32 disp, u32 flags, void *tmpl) {
    char ps[PA_PATH];
    int k;
    if (path && !(access & PA_WRITE_TYPES) && disp == PA_OPEN_EXISTING && !(flags & PA_DELETE_ON_CLOSE) &&
        (k = ps_path(path, ps) - 1) >= 0) {
        int type = pad_type();
        if (type == 1) {
            void *h = g_cfa(ps, access, share, sa, disp, flags, tmpl);
            decision_log("CreateFileA", path, type, h != (void *)-1, h == (void *)-1);
            if (h != (void *)-1) { opened(k, path, 1); return h; }
        } else {
            decision_log("CreateFileA", path, type, 0, 0);
        }
        void *h = g_cfa(path, access, share, sa, disp, flags, tmpl);
        if (h != (void *)-1) opened(k, path, 0);
        return h;
    }
    return g_cfa(path, access, share, sa, disp, flags, tmpl);
}

static void *__cdecl hook_fopen(const char *path, const char *mode) {
    char ps[PA_PATH];
    int ro = mode != 0, k;
    for (const char *m = mode; ro && *m; m++) ro = *m != 'w' && *m != 'a' && *m != '+';
    if (path && ro && (k = ps_path(path, ps) - 1) >= 0) {
        int type = pad_type();
        if (type == 1) {
            void *f = g_fopen(ps, mode);
            decision_log("fopen", path, type, f != 0, f == 0);
            if (f) { opened(k, path, 1); return f; }
        } else {
            decision_log("fopen", path, type, 0, 0);
        }
        void *f = g_fopen(path, mode);
        if (f) opened(k, path, 0);
        return f;
    }
    return g_fopen(path, mode);
}

/* ---- live (2.5 T41.c2): the render thread follows VinceControllerPadTypeLive ---- */

#define VT(o, i) ((*(void ***)(o))[i])
typedef struct { u32 w, h, mips, array, format, samples, quality, usage, bind, cpu, misc; } TexDesc;

static u32 rd(const u8 *p, u32 at) { return *(const u32 *)(p + at); }

/* line + s from n (bounded); the new length. */
static u32 add(char *line, u32 n, u32 cap, const char *s) {
    while (s && *s && n < cap - 12) line[n++] = *s++;
    return n;
}
static u32 add_dec(char *line, u32 n, u32 v) {
    char d[12];
    u32 k = 0;
    do d[k++] = (char)('0' + v % 10); while (v /= 10);
    while (k) line[n++] = d[--k];
    return n;
}

/* "padart: live <sheet> -> <ps|stock> (<path>, thread <id>)", or "padart: live <sheet> stays <set> (<why>[, <path>])" */
static void live_log(u32 k, int set, int ok, const char *why, const char *path) {
    char line[PA_PATH + 200];
    u32 n = add(line, 0, sizeof line, "padart: live ");
    n = add(line, n, sizeof line, g_sheets[k]);
    n = add(line, n, sizeof line, ok ? (set ? " -> ps (" : " -> stock (") : set ? " stays stock (" : " stays ps (");
    if (!ok) n = add(line, n, sizeof line, why), n = add(line, n, sizeof line, path ? ", " : "");
    n = add(line, n, sizeof line, path);
    if (ok) n = add(line, n, sizeof line, ", thread "), n = add_dec(line, n, GetCurrentThreadId());
    line[n++] = ')';
    line[n] = 0;
    log_text(line);
}

/* The ID3D11Texture2D of the UI font named g_sheets[k] in the game's font map, or 0; *iw, *ih its inner w/h. */
static void *sheet_texture(u32 k, u32 *iw, u32 *ih) {
    const u8 *map = g_image + PA_FONTS_RVA;
    if (!g_image || PA_FONTS_RVA + 8 > g_size || !pickup_memory_ok(map, 8, 0)) return 0;
    const u8 *head = (const u8 *)rd(map, 0), *stack[40];
    u32 sp = 0, seen = 0, size = rd(map, 4);
    if (!head || size > 256 || !pickup_memory_ok(head, 0x10, 0)) return 0;
    if ((const u8 *)rd(head, 4) != head) stack[sp++] = (const u8 *)rd(head, 4); /* the root */
    while (sp && seen++ < 512) {
        const u8 *node = stack[--sp];
        if (node == head || !pickup_memory_ok(node, 0x2C, 0) || node[0xD]) continue;
        for (u32 side = 0; side <= 8; side += 8) /* _Left +0, _Right +8 */
            if ((const u8 *)rd(node, side) != head && sp < 40) stack[sp++] = (const u8 *)rd(node, side);
        u32 len = rd(node, 0x20), cap = rd(node, 0x24), m = 0;
        const char *key = cap >= 16 ? (const char *)rd(node, 0x10) : (const char *)(node + 0x10);
        while (g_sheets[k][m]) m++;
        if (len != m || !pickup_memory_ok(key, len, 0)) continue;
        u32 i = 0;
        while (i < m && lower(key[i]) == g_sheets[k][i]) i++;
        if (i != m) continue;
        const u8 *font = (const u8 *)rd(node, 0x28), *wrap, *inner;
        if (!font || !pickup_memory_ok(font, 0x98, 0) || !(wrap = (const u8 *)rd(font, 0x8C)) ||
            !pickup_memory_ok(wrap, 0x2C, 0) || !wrap[0x1C] || !(inner = (const u8 *)rd(wrap, 0x20)) ||
            !pickup_memory_ok(inner, 0x30, 0))
            return 0;
        void *tex = (void *)rd(inner, 4);
        if (!tex || !pickup_memory_ok(tex, 4, 0) || !pickup_memory_ok(*(void **)tex, 4 * 11, 0)) return 0;
        *iw = rd(inner, 0x24), *ih = rd(inner, 0x28);
        return tex;
    }
    return 0;
}

/* Puts set (0 stock, 1 ps) into sheet k's texture; 1 done, else 0 after logging why. */
static int swap_sheet(u32 k, int set) {
    char ps[PA_PATH];
    const char *path = g_path[k];
    if (set) {
        if (!ps_path(g_path[k], ps)) { live_log(k, set, 0, "no ps path", g_path[k]); return 0; }
        path = ps;
    }
    u32 iw = 0, ih = 0;
    void *tex = sheet_texture(k, &iw, &ih);
    if (!tex) { live_log(k, set, 0, "texture not found", 0); return 0; }
    TexDesc d;
    ((void(WINAPI *)(void *, TexDesc *))VT(tex, 10))(tex, &d); /* ID3D11Texture2D::GetDesc */
    if (d.format != 28u || d.usage != 0u || d.mips != 1u || d.array != 1u || d.w != iw || d.h != ih || !d.w ||
        !d.h || d.w > PA_MAX_SIDE || d.h > PA_MAX_SIDE) {
        live_log(k, set, 0, "texture is not a DEFAULT R8G8B8A8 sheet", 0);
        return 0;
    }
    void *h = g_cfa(path, 0x80000000u, 1u, 0, PA_OPEN_EXISTING, 0x80u, 0); /* GENERIC_READ, FILE_SHARE_READ */
    if (h == (void *)-1) { live_log(k, set, 0, "file did not open", path); return 0; }
    u8 hdr[26];
    u32 got = 0, px = d.w * d.h * 4;
    long long fsize = 0;
    const char *why = 0;
    if (!ReadFile(h, hdr, 26, &got, 0) || got != 26 || !GetFileSizeEx(h, &fsize)) why = "header did not read";
    else if (*(u16 *)(hdr + 0x14) != d.w || *(u16 *)(hdr + 0x16) != d.h || rd(hdr, 4) > PA_MAX_TABLE ||
             fsize != 26 + (long long)px + rd(hdr, 4))
        why = "file is not a sheet of the texture's size";
    u8 *buf = why ? 0 : VirtualAlloc(0, px, 0x3000u, 0x04u); /* MEM_COMMIT|MEM_RESERVE, PAGE_READWRITE */
    if (!why && !buf) why = "no memory";
    if (!why && (!ReadFile(h, buf, px, &got, 0) || got != px)) why = "pixels did not read";
    CloseHandle(h);
    if (!why) {
        for (u32 i = 0; i < px; i += 4) { /* the loader's A8R8G8B8 -> R8G8B8A8: bytes 0 and 2 swap */
            u8 t = buf[i];
            buf[i] = buf[i + 2], buf[i + 2] = t;
        }
        void *dev = 0, *ctx = 0;
        ((void(WINAPI *)(void *, void **))VT(tex, 3))(tex, &dev); /* ID3D11DeviceChild::GetDevice */
        if (dev) ((void(WINAPI *)(void *, void **))VT(dev, 40))(dev, &ctx); /* GetImmediateContext */
        if (ctx) /* UpdateSubresource(tex, 0, no box, pixels, row pitch, depth pitch) */
            ((void(WINAPI *)(void *, void *, u32, const void *, const void *, u32, u32))VT(ctx, 48))(
                ctx, tex, 0, 0, buf, d.w * 4, px);
        else why = "no device context";
        if (ctx) ((u32(WINAPI *)(void *))VT(ctx, 2))(ctx);
        if (dev) ((u32(WINAPI *)(void *))VT(dev, 2))(dev);
    }
    if (buf) VirtualFree(buf, 0, 0x8000u); /* MEM_RELEASE */
    if (why) { live_log(k, set, 0, why, path); return 0; }
    live_log(k, set, 1, 0, path);
    return 1;
}

/* Once per frame on the render thread: one export call when nothing changed. */
static void padart_frame(void) {
    PadTypeFn f = g_live_fn;
    if (!f) {
        if (g_live_wait++ & 255) return;
        void *x = GetModuleHandleW((const u16 *)L"XINPUT9_1_0.dll");
        if (!x || !(f = (PadTypeFn)GetProcAddress(x, "VinceControllerPadTypeLive"))) return;
        g_live_fn = f;
    }
    int v = f();
    if (v != 0 && v != 1) return;
    if (v == g_live && !__atomic_load_n(&g_dirty, __ATOMIC_SEQ_CST)) return;
    /* T41.c1: the export answers 0 until the game's first XInputGetState. Until the answer has been 1 or has changed,
       a 0 is stale: the open-time choice stays (a PlayStation-only start shows no Xbox flash). */
    if (v == 1 || (g_live >= 0 && v != g_live)) g_trusted = 1;
    g_live = v;
    if (!g_trusted) return;
    __atomic_store_n(&g_dirty, 0, __ATOMIC_SEQ_CST);
    for (u32 k = 0; k < 4; k++) {
        int s = __atomic_load_n(&g_shown[k], __ATOMIC_SEQ_CST);
        if (s >= 0 && s != v && swap_sheet(k, v)) __atomic_compare_exchange_n(&g_shown[k], &s, v, 0,
                                                                          __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    }
}

static long WINAPI padart_present(void *swapchain, u32 sync, u32 flags) {
    padart_frame();
    return g_held_present(swapchain, sync, flags);
}

/* Keeps an import slot's value in *held, then points the slot at hook (one aligned store); 0 leaves it. */
static int slot_take(u8 *image, u32 size, u32 rva, void *hook, void **held) {
    void **slot = (void **)(image + rva);
    u32 old;
    if (rva < 0x1000u || rva & 3 || rva + 4 > size || !pickup_memory_ok(slot, 4, 0) || !*slot) return 0;
    if (!VirtualProtect(slot, 4, 0x40u, &old)) return 0;
    *held = *slot;
    __atomic_store_n(slot, hook, __ATOMIC_SEQ_CST);
    VirtualProtect(slot, 4, old, &old);
    return 1;
}

void padart_attach(u8 *image, u32 size) {
    if (!slot_take(image, size, PADART_SLOT_CFA, (void *)hook_create_file, (void **)&g_cfa)) {
        log_text("padart: Vince.exe's CreateFileA import slot is not usable; PlayStation sheets off");
        return;
    }
    if (!slot_take(image, size, PADART_SLOT_FOPEN, (void *)hook_fopen, (void **)&g_fopen)) {
        void **slot = (void **)(image + PADART_SLOT_CFA); /* put CreateFileA back: both or neither */
        u32 old;
        if (VirtualProtect(slot, 4, 0x40u, &old)) {
            __atomic_store_n(slot, (void *)g_cfa, __ATOMIC_SEQ_CST);
            VirtualProtect(slot, 4, old, &old);
        }
        log_text("padart: Vince.exe's fopen import slot is not usable; PlayStation sheets off");
        return;
    }
    g_image = image, g_size = size;
    log_text("padart: on (CreateFileA and fopen import slots taken; media\\ps\\ sheets for a PlayStation pad)");
}

/* 2.5 T41.c2: after VinceFix's setup_present_hold (core.c step 7): VinceFix's Present call (+0x641DD, a call into this
   DLL) -> padart_present, which runs padart_frame and then that call's old target. DllMain only (the game is not
   running yet). Without padart on or that call, the sheets keep the open-time choice. */
void padart_frame_attach(void) {
    u8 *site = g_image + PA_PRESENT_RVA;
    const u8 *self = (const u8 *)g_self;
    u32 self_size = self ? rd(self, rd(self, 0x3C) + 0x50) : 0, old;
    if (!g_image) return;
    if (PA_PRESENT_RVA + 6 > g_size || !pickup_memory_ok(site, 6, 0) || site[0] != 0x50 || site[1] != 0xE8 ||
        (u32)site + 6 + rd(site, 2) - (u32)self >= self_size) {
        log_text("padart: live swap off (VinceFix's Present call at +0x641DD is not there; open-time choice only)");
        return;
    }
    g_held_present = (PresentFn)((u32)site + 6 + rd(site, 2));
    u32 rel = (u32)padart_present - ((u32)site + 6);
    if (!VirtualProtect(site + 2, 4, 0x40u, &old)) {
        log_text("padart: live swap off (the Present call is not writable; open-time choice only)");
        return;
    }
    for (u32 i = 0; i < 4; i++) site[2 + i] = (u8)(rel >> (8 * i));
    VirtualProtect(site + 2, 4, old, &old);
    FlushInstructionCache(GetCurrentProcess(), site + 2, 4);
    log_text("padart: live swap on (VinceFix's Present call at +0x641DD; follows VinceControllerPadTypeLive)");
}
