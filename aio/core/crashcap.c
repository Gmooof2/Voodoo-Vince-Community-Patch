/*
 * AIO core (2.8 T20.c1): caps the game's own crash dumps. steam_api.dll writes vince_<appid>_crash_<date>.mdmp beside
 * Vince.exe on every crash and never removes one (docs/aio/evidence/2.8/crash/FINDINGS.md). Run once from DllMain
 * (core.c step 1, composed Vince.exe or a marked test host only): in the host exe's folder the newest 3 such files
 * (last write time; ties by name) stay and the older ones are deleted.
 * Matched in code, not only by the FindFirstFileW pattern (it also matches 8.3 short names): the name, ASCII case
 * folded, starts "vince_", has "_crash_" after that, ends ".mdmp"; directories and reparse points are skipped.
 * No allocation: pass 1 keeps a top-3 table, pass 2 deletes every match not in it. Every failure is silent: a dump
 * DeleteFileW cannot remove (read-only, open) stays, no retry, no attribute change. One log line, only if one went.
 */
#include "kernel32.h"

void log_text(const char *text); /* VinceFix's log */

#define KEEP 3
#define PATH_CAP 520u
#define NAME_CAP 260u
#define ATTR_SKIP 0x410u /* FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT */

typedef struct { /* WIN32_FIND_DATAW, 592 bytes */
    u32 attr;
    u32 created[2], accessed[2], written[2]; /* FILETIME: low, high */
    u32 size_high, size_low, reserved0, reserved1;
    u16 name[NAME_CAP];
    u16 alt[14];
} FindData;

typedef struct { u32 high, low; u16 name[NAME_CAP]; int used; } Kept;

static u16 fold(u16 c) { return c >= 'A' && c <= 'Z' ? (u16)(c + 32) : c; }

static int at(const u16 *s, u32 i, const char *w) { /* s[i..] starts with w, folded */
    for (; *w; w++, i++) if (fold(s[i]) != (u16)*w) return 0;
    return 1;
}

static int is_dump(const FindData *f) {
    if (f->attr & ATTR_SKIP) return 0;
    u32 n = 0;
    while (n < NAME_CAP && f->name[n]) n++;
    if (n >= NAME_CAP || n < 6 + 7 + 5 || !at(f->name, 0, "vince_") || !at(f->name, n - 5, ".mdmp")) return 0;
    for (u32 i = 6; i + 7 + 5 <= n; i++) if (at(f->name, i, "_crash_")) return 1;
    return 0;
}

static int name_cmp(const u16 *a, const u16 *b) {
    for (; *a && *a == *b; a++, b++) {}
    return (int)*a - (int)*b;
}

static int newer(u32 high, u32 low, const u16 *name, const Kept *k) { /* ties: the smaller name counts as newer */
    if (high != k->high) return high > k->high;
    if (low != k->low) return low > k->low;
    return name_cmp(name, k->name) < 0;
}

static void set(Kept *k, u32 high, u32 low, const u16 *name) { /* field by field: no struct copy (memcpy) */
    k->high = high, k->low = low, k->used = 1;
    for (u32 i = 0; i < NAME_CAP; i++) if (!(k->name[i] = name[i])) break;
}

void crashcap_run(void) {
    u16 path[PATH_CAP];
    u32 n = GetModuleFileNameW(0, path, PATH_CAP), dir = 0;
    if (!n || n >= PATH_CAP) return;
    for (u32 i = 0; i < n; i++) if (path[i] == '\\' || path[i] == '/') dir = i + 1;
    if (!dir) return;
    static const char pattern[] = "vince_*_crash_*.mdmp";
    if (dir + sizeof pattern > PATH_CAP) return;
    for (u32 i = 0; i < sizeof pattern; i++) path[dir + i] = (u16)pattern[i];

    Kept kept[KEEP];
    for (int i = 0; i < KEEP; i++) kept[i].used = 0;
    FindData f;
    void *h = FindFirstFileW(path, &f);
    if (h == (void *)-1) return;
    do { /* pass 1: the newest KEEP matches, newest first */
        if (!is_dump(&f)) continue;
        int slot = KEEP;
        for (int i = KEEP - 1; i >= 0; i--)
            if (!kept[i].used || newer(f.written[1], f.written[0], f.name, &kept[i])) slot = i;
        if (slot == KEEP) continue;
        for (int i = KEEP - 1; i > slot; i--)
            if (kept[i - 1].used) set(&kept[i], kept[i - 1].high, kept[i - 1].low, kept[i - 1].name);
        set(&kept[slot], f.written[1], f.written[0], f.name);
    } while (FindNextFileW(h, &f));
    FindClose(h);
    if (!kept[KEEP - 1].used) return; /* KEEP or fewer: nothing to delete */

    u32 deleted = 0;
    h = FindFirstFileW(path, &f);
    if (h == (void *)-1) return;
    do { /* pass 2: every other match */
        if (!is_dump(&f)) continue;
        int keep = 0;
        for (int i = 0; i < KEEP; i++) if (!name_cmp(f.name, kept[i].name)) keep = 1;
        if (keep) continue;
        u32 i = dir, j = 0; /* path's pattern is spent once FindFirstFileW ran: the folder + this name */
        for (; f.name[j] && i < PATH_CAP - 1; j++, i++) path[i] = f.name[j];
        if (f.name[j]) continue; /* does not fit: left alone */
        path[i] = 0;
        if (DeleteFileW(path)) deleted++;
    } while (FindNextFileW(h, &f));
    FindClose(h);
    if (!deleted) return;
    char line[48], num[12], *p = num + sizeof num;
    *--p = 0;
    do *--p = (char)('0' + deleted % 10); while (deleted /= 10);
    u32 k = 0;
    for (const char *s = "crash dumps: kept 3, deleted "; *s; s++) line[k++] = *s;
    while (*p) line[k++] = *p++;
    line[k] = 0;
    log_text(line);
}
