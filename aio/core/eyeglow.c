/*
 * AIO core (2.7 T16.c2): no lamp glows in the All-Seeing Eye ("X-ray") view, always on: no option, no ini key, no key.
 * Cause (docs/aio/evidence/2.7/xray/CAUSE.md, cookbook C0315): EyeUI::Render 0x4D5860 clears depth+stencil (call
 * 0x460620 at 0x4D5886) and is entry 0 of the main view's type-3 list [view+0x154]; lightglow sends LightNode (type 9)
 * down that list, so every lamp glow after it drew through walls. Stock draws no glows there at all.
 * Two hooks, run once from DllMain (core.c step 6, after lightdecay), halo.c's pattern (byte gate, trampoline, rollback):
 * - 0x4D5886 E8 -> eg_clear_entry (2.8 T18.c1): first the LightNodes after EyeUI in [view+0x154] drawn through the
 *   trampoline (eg_pre: before the clear, so walls hide them and plain-view lamps keep them, as on the Xbox), then
 *   eg_clear: the game's clear, then stamp = the game frame [[0xB653F4]+0x60] (inc 0x48DE0C, once per tick).
 * - 0x48F4E0 E9 -> eg_light (LightNode::Render, thiscall, ret 4): returns without drawing while the stamp is this frame
 *   and neither mirror flag is set ([0xB5A732] mirror view C0225, [0xB65540] the flag EyeUI::Render itself skips on);
 *   else the trampoline (the 5 prologue bytes 55 8B EC 6A FF, then E9 to 0x48F4E5).
 * Mirror renders (0x4AA390 via 0x4A97D0, called at 0x4A37B7) run inside the view render before the type-3 loop
 * (0x4A3E4F), so a stamp set this frame never reaches them; the first frame after the eye goes has a new frame number.
 * The compare build captures both sites as the core row eyeglow (aio/build.py COMPARE_CAPTURED): off = stock bytes.
 */
#include "kernel32.h"

void *memcpy(void *d, const void *s, unsigned n);  /* vincesteam.c */
extern unsigned long g_exe_base;                   /* VinceFix: Vince.exe's load address, set by core.c step 3 */
void log_text(const char *text);                   /* VinceFix's log */
int pickup_memory_ok(const void *p, u32 n, int write); /* halo.c */

static u32 R(u32 va) { return (u32)g_exe_base + va - 0x400000u; }

static const u8 EG_CLEAR[5] = {0xE8, 0x95, 0xAD, 0xF8, 0xFF}; /* 0x4D5886: call 0x460620 */
static const u8 EG_LIGHT[5] = {0x55, 0x8B, 0xEC, 0x6A, 0xFF};  /* 0x48F4E0: push ebp; mov ebp,esp; push -1 */

typedef u32 (__thiscall *EgClear)(u8 *, u32, u32, u32, u32);
typedef void (__thiscall *EgLight)(u8 *, void *);
static EgLight g_egLight; /* the trampoline */
static u32 g_egStamp, g_egStamped;

static int eg_frame(u32 *f) {
    u8 *game = *(u8 **)R(0xB653F4);
    if (!game) return 0;
    *f = *(u32 *)(game + 0x60);
    return 1;
}
/* 2.8 T18.c1: the lamps after EyeUI in the list, drawn before the clear as the Xbox does (CAUSE.md "Xbox draw order",
 * docs/aio/evidence/2.8/xray/DESIGN.md). Only when the stack proves the caller is the type-3 loop: then ebx = the view,
 * esi = EyeUI, edi = its index (EyeUI::Render 0x4D5860 touches none of them before 0x4D5886). sp = the hook's esp:
 * [0] 0x4D588B, [1..4] the clear's args, [5] the loop's esi (idx*0x4C), [6] 0x4A3E63, [7] the matrix 0xB5A5E8. */
static void eg_pre(u8 *view, u8 *eyeui, u32 idx, const u32 *sp) {
    u8 *list, *node;
    u32 n, i;
    if (*(volatile u8 *)R(0xB5A732) || *(volatile u8 *)R(0xB65540) || !g_egLight) return; /* mirror: as before */
    if (!pickup_memory_ok(sp, 32, 0) || sp[0] != R(0x4D588B) || sp[6] != R(0x4A3E63) || sp[7] != R(0xB5A5E8) ||
        sp[5] != idx * 0x4Cu || !pickup_memory_ok(view + 0x154, 8, 0)) return;
    list = *(u8 **)(view + 0x154);
    n = (u32)(*(u8 **)(view + 0x158) - list) / 0x4Cu;
    if (!list || n > 4096 || idx >= n || !pickup_memory_ok(list, n * 0x4Cu, 0) || *(u8 **)(list + idx * 0x4C + 0x2C) != eyeui)
        return;
    for (i = idx + 1; i < n; i++) {   /* the loop 0x4A3E4F..0x4A3E64: ecx = [entry+0x2C], push 0xB5A5E8, [vt+0x1C] */
        u8 **vt;
        node = *(u8 **)(list + i * 0x4C + 0x2C);
        if (!pickup_memory_ok(node, 8, 0) || *(u32 *)(node + 4) != 9) continue;
        vt = *(u8 ***)node;
        if (!pickup_memory_ok(vt + 7, 4, 0) || (u32)vt[7] != R(0x48F4E0)) continue;
        g_egLight(node, (void *)R(0xB5A5E8));
    }
}
static u32 __fastcall eg_clear(u8 *renderer, void *unused, u32 a, u32 b, u32 c, u32 d) {
    u32 r = ((EgClear)R(0x460620))(renderer, a, b, c, d), f;
    (void)unused;
    if (eg_frame(&f)) g_egStamp = f, g_egStamped = 1;
    return r;
}
u32 __cdecl eg_clear_c(u8 *view, u8 *eyeui, u32 idx, const u32 *sp, u8 *renderer);
u32 __cdecl eg_clear_c(u8 *view, u8 *eyeui, u32 idx, const u32 *sp, u8 *renderer) {
    eg_pre(view, eyeui, idx, sp);
    return eg_clear(renderer, 0, sp[1], sp[2], sp[3], sp[4]);
}
/* The hook target at 0x4D5886: hands ebx, esi, edi, esp and ecx (the renderer) to eg_clear_c; ret 16 as 0x460620. */
__attribute__((naked)) static void eg_clear_entry(void) {
    __asm__("movl %esp, %eax\n\t"
            "pushl %ecx\n\t"
            "pushl %eax\n\t"
            "pushl %edi\n\t"
            "pushl %esi\n\t"
            "pushl %ebx\n\t"
            "calll _eg_clear_c\n\t"
            "addl $20, %esp\n\t"
            "retl $16\n\t");
}
static void __fastcall eg_light(u8 *node, void *unused, void *m) {
    u32 f;
    (void)unused;
    if (g_egStamped && eg_frame(&f) && f == g_egStamp && !*(volatile u8 *)R(0xB5A732) && !*(volatile u8 *)R(0xB65540))
        return; /* EyeUI cleared depth this frame in this (main) view: a glow now would show through walls */
    g_egLight(node, m);
}

static void eg_rel(u8 *b, u32 from, u32 to) {
    u32 rel = to - from - 5;
    b[1] = (u8)rel, b[2] = (u8)(rel >> 8), b[3] = (u8)(rel >> 16), b[4] = (u8)(rel >> 24);
}
/* Refuses unless site holds before (halo.c patch). */
static int eg_patch(u8 *site, const u8 *before, const u8 *after) {
    u32 old, i;
    if (!pickup_memory_ok(site, 5, 0)) return 0;
    for (i = 0; i < 5; i++) if (site[i] != before[i]) return 0;
    if (!VirtualProtect(site, 5, 0x40, &old)) return 0;
    memcpy(site, after, 5);
    VirtualProtect(site, 5, old, &old);
    FlushInstructionCache(GetCurrentProcess(), site, 5);
    return 1;
}
static int eg_install(void) {
    u8 *clear = (u8 *)R(0x4D5886), *light = (u8 *)R(0x48F4E0), *tramp, hookClear[5], hookLight[5];
    u32 old, i;
    if (!pickup_memory_ok(clear, 5, 0) || !pickup_memory_ok(light, 5, 0)) return 0;
    for (i = 0; i < 5; i++) if (clear[i] != EG_CLEAR[i] || light[i] != EG_LIGHT[i]) return 0;
    tramp = (u8 *)VirtualAlloc(0, 16, 0x3000, 4); /* MEM_COMMIT|MEM_RESERVE, PAGE_READWRITE */
    if (!tramp) return 0;
    memcpy(tramp, EG_LIGHT, 5); tramp[5] = 0xE9; eg_rel(tramp + 5, (u32)tramp + 5, (u32)light + 5);
    if (!VirtualProtect(tramp, 16, 0x20, &old)) { VirtualFree(tramp, 0, 0x8000); return 0; } /* PAGE_EXECUTE_READ */
    FlushInstructionCache(GetCurrentProcess(), tramp, 16);
    g_egLight = (EgLight)tramp;
    hookClear[0] = 0xE8; eg_rel(hookClear, (u32)clear, (u32)eg_clear_entry);
    hookLight[0] = 0xE9; eg_rel(hookLight, (u32)light, (u32)eg_light);
    /* Every failure path rolls back first, then frees the trampoline block. */
    if (!eg_patch(clear, EG_CLEAR, hookClear)) { g_egLight = 0; VirtualFree(tramp, 0, 0x8000); return 0; }
    if (!eg_patch(light, EG_LIGHT, hookLight)) {
        eg_patch(clear, hookClear, EG_CLEAR);
        g_egLight = 0; VirtualFree(tramp, 0, 0x8000); return 0;
    }
    return 1;
}

void eyeglow_attach(void) {
    log_text(eg_install() ? "eyeglow: lamp glows hidden in the eye view, hooks ready" :
             "eyeglow: compatibility check failed; hooks disabled");
}
