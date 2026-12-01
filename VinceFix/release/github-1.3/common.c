/*
 * The log, file paths and byte helpers that every part of VinceFix uses.
 * Log: VinceFix.log next to this DLL; if that folder is not writable, there is no log. Each line is opened, appended and
 * closed again, so the log is complete even if the game crashes.
 */
#include "vincefix.h"

typedef struct { WORD wYear, wMonth, wDayOfWeek, wDay, wHour, wMinute, wSecond, wMilliseconds; } SYSTEMTIME;
IMPORT void WINAPI GetLocalTime(SYSTEMTIME *time);
IMPORT DWORD WINAPI GetCurrentProcessId(void);
IMPORT DWORD WINAPI GetModuleFileNameW(HMODULE module, WCHAR *buffer, DWORD size);
IMPORT BOOL WINAPI WriteFile(HANDLE file, const void *data, DWORD size, DWORD *written, void *overlapped);

#define FILE_APPEND_DATA 0x4
#define OPEN_ALWAYS 4

static WCHAR g_log_path[520];

/* ---- building a line ---------------------------------------------------------------------------------------------- */

/* The put functions are noinline: inlined, clang unrolls put() into about 33 bytes of code per character of each
   constant string and copies put_dec's 64-bit division loop into every caller (that was most of the DLL's size). */
COLD void put(Line *line, const char *s) { while (*s && line->length < sizeof line->text - 2) line->text[line->length++] = *s++; }
COLD void put_dec(Line *line, unsigned long long v, int width) {
    char digits[24]; int n = 0;
    do { digits[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n < width) digits[n++] = '0';
    while (n && line->length < sizeof line->text - 2) line->text[line->length++] = digits[--n];
}
COLD void put_hex(Line *line, unsigned long long v) {
    char digits[20]; int n = 0;
    do { digits[n++] = "0123456789ABCDEF"[v & 15]; v >>= 4; } while (v);
    put(line, "0x");
    while (n && line->length < sizeof line->text - 2) line->text[line->length++] = digits[--n];
}
COLD void begin(Line *line) {
    SYSTEMTIME t; GetLocalTime(&t);
    line->length = 0;
    put_dec(line, t.wYear, 4); put(line, "-"); put_dec(line, t.wMonth, 2); put(line, "-"); put_dec(line, t.wDay, 2); put(line, " ");
    put_dec(line, t.wHour, 2); put(line, ":"); put_dec(line, t.wMinute, 2); put(line, ":"); put_dec(line, t.wSecond, 2); put(line, ".");
    put_dec(line, t.wMilliseconds, 3); put(line, "  pid "); put_dec(line, GetCurrentProcessId(), 0); put(line, "  ");
}
COLD void put_wide(Line *line, const WCHAR *s) {
    char c[2] = {0, 0};
    for (; *s && line->length < sizeof line->text - 2; s++) { c[0] = *s >= 0x20 && *s < 0x7F ? (char)*s : '?'; put(line, c); }
}
COLD void put_ms(Line *line, DWORD us) { put_dec(line, us / 1000, 0); put(line, "."); put_dec(line, us % 1000 / 10, 2); }

/* ---- writing it --------------------------------------------------------------------------------------------------- */

/* The log, opened (and created if needed) for appending; others may read and write it meanwhile. */
static HANDLE open_log(const WCHAR *path) {
    return CreateFileW(path, FILE_APPEND_DATA, FILE_SHARE_READ_WRITE, 0, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
}

#ifdef VINCE_AIO
/* 2.3.3 T6 (INST-8b): VinceFix.log stays at most VF_LOG_CAP bytes. A line that would take it past the cap (the first
   line of a run included) first trims it in place to its newest lines, at most half the cap, starting just after a
   '\n': read from that offset and written back at 0 through a fixed buffer, then cut there. No other file is made. */
IMPORT BOOL WINAPI ReadFile(HANDLE file, void *data, DWORD size, DWORD *read, void *overlapped);
IMPORT BOOL WINAPI GetFileSizeEx(HANDLE file, long long *size);
IMPORT BOOL WINAPI SetFilePointerEx(HANDLE file, long long distance, long long *moved, DWORD method);
IMPORT BOOL WINAPI SetEndOfFile(HANDLE file);
#define VF_LOG_CAP (1 << 20) /* bytes */
#define GENERIC_WRITE 0x40000000u
static void *g_log_lock; /* SRWLOCK: a trim against the other threads' lines */

static COLD void trim_log(const WCHAR *path) {
    HANDLE f = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ_WRITE, 0, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
    if (f == INVALID_HANDLE) return;
    char buffer[2048];
    DWORD n, written;
    long long size, from, to = 0;
    int found = 0, ok = 1;
    if (!GetFileSizeEx(f, &size) || size <= VF_LOG_CAP / 2) { CloseHandle(f); return; }
    from = size - VF_LOG_CAP / 2 - 1; /* the kept part starts after the first '\n' at or after here */
    while (!found && (ok = SetFilePointerEx(f, from, 0, 0) && ReadFile(f, buffer, sizeof buffer, &n, 0)) && n) {
        for (DWORD i = 0; i < n && !found; i++) if (buffer[i] == '\n') { from += i + 1; found = 1; }
        if (!found) from += n;
    }
    for (; ok; from += n, to += n) {
        ok = SetFilePointerEx(f, from, 0, 0) && ReadFile(f, buffer, sizeof buffer, &n, 0);
        if (!ok || !n) break;
        ok = SetFilePointerEx(f, to, 0, 0) && WriteFile(f, buffer, n, &written, 0) && written == n;
    }
    if (ok && SetFilePointerEx(f, to, 0, 0)) SetEndOfFile(f); /* else (a read or write failed) the file stays as it is */
    CloseHandle(f);
}
#endif

COLD void emit(Line *line) {
    line->text[line->length++] = '\r'; line->text[line->length++] = '\n';
    if (!g_log_path[0]) return;
#ifdef VINCE_AIO
    AcquireSRWLockExclusive(&g_log_lock);
    long long size;
    HANDLE f = open_log(g_log_path);
    if (f != INVALID_HANDLE && GetFileSizeEx(f, &size) && size + line->length > VF_LOG_CAP) trim_log(g_log_path);
#else
    HANDLE f = open_log(g_log_path);
#endif
    if (f != INVALID_HANDLE) { DWORD written; WriteFile(f, line->text, line->length, &written, 0); CloseHandle(f); }
#ifdef VINCE_AIO
    ReleaseSRWLockExclusive(&g_log_lock);
#endif
}
COLD void log_text(const char *text) { Line line; begin(&line); put(&line, text); emit(&line); }

void init_log_path(void) {
    self_dir(g_log_path, 520);
    if (g_log_path[0] && append_name(g_log_path, 520, L"VinceFix.log")) {
        HANDLE f = open_log(g_log_path);
        if (f != INVALID_HANDLE) { CloseHandle(f); return; }
    }
    g_log_path[0] = 0; /* not writable there: no log (1.3 fell back to %TEMP%; removed, S-vincefix-02) */
}
#ifdef VINCE_AIO /* AIO core (aio/core/core.c, 2.3.3 T4): after the stock/unknown Vince.exe line, every later line is dropped */
void log_off(void) { g_log_path[0] = 0; }
#endif

/* ---- paths and bytes ---------------------------------------------------------------------------------------------- */

static unsigned wlen(const WCHAR *s) { unsigned n = 0; while (s[n]) n++; return n; }
int append_name(WCHAR *dir, unsigned capacity, const WCHAR *name) {
    unsigned n = wlen(dir), m = wlen(name);
    if (n + m + 2 > capacity) return 0;
    if (n && dir[n - 1] != L'\\') dir[n++] = L'\\';
    for (unsigned i = 0; i <= m; i++) dir[n + i] = name[i];
    return 1;
}

void self_dir(WCHAR *out, unsigned capacity) {
    DWORD n = GetModuleFileNameW(g_self, out, capacity);
    if (n >= capacity) n = 0;
    while (n && out[n - 1] != L'\\') n--;
    out[n] = 0;
}

void zero(void *p, unsigned n) { for (BYTE *b = p; n; n--) *b++ = 0; }
void copy_bytes(void *to, const void *from, unsigned n) {
    BYTE *t = to;
    const BYTE *f = from;
    while (n--) *t++ = *f++;
}
int same_bytes(const void *a, const void *b, unsigned n) {
    for (const BYTE *x = a, *y = b; n; n--) if (*x++ != *y++) return 0;
    return 1;
}
