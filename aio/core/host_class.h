/* One host classifier for both shipped DLLs (2.3.3 T4, X3: docs/audit/2.3.1/DEEP_PASS.md:101-115; docs/aio/DLL_LAYOUT.md
 * "Host policy"). Included by aio/core/core.c (X3DAudio1_7.dll) and VinceWaterFix/src/NativeWaterProxy.cpp (d3d11.dll),
 * and by the classifier test. Read only: it never writes, loads or logs; every read stays inside the image's headers and
 * a section the headers declare. C and C++; no SDK headers, no imports.
 *
 * image: a PE image in image layout (the host's GetModuleHandleW(0), or a test's LoadLibraryExW(DONT_RESOLVE) view;
 *   C0110). path: the host's module file name (GetModuleFileNameW(0)), used only for the Vince.exe name; may be 0.
 *
 *   HOST_COMPOSED  the stock header (below) plus the patch's sections after the seven: .vfogd at RVA 0x87E000 holding
 *                  'FCP1' at 0x87E040 (aio/build.py adapt_framecap; every option set, compare and rig exe carries it)
 *   HOST_STOCK     Steam 1.14.2.0's Vince.exe: TimeDateStamp 0x5996a9bb, PE32 i386, SizeOfImage 0x87A000, exactly the
 *                  seven stock sections (names, RVAs, VirtualSizes as VinceWaterFix NativeWaterHooks.cpp SupportedImage)
 *   HOST_VINCE     neither, but the file is named Vince.exe (any case): an unknown build
 *   HOST_TEST      a host linking a section named HOST_TEST_SECTION (aio/core/test/host_mark.h): the test hosts
 *   HOST_OTHER     anything else (rundll32, a sandbox, a tool) */
#ifndef AIO_HOST_CLASS_H
#define AIO_HOST_CLASS_H

#define HOST_OTHER 0
#define HOST_COMPOSED 1
#define HOST_STOCK 2
#define HOST_VINCE 3
#define HOST_TEST 4
#define HOST_TEST_SECTION ".vaitest"

#define HC_STOCK_SIZE 0x87A000u
#define HC_STAMP 0x5996a9bbu
#define HC_MARK_SECTION ".vfogd"
#define HC_MARK_RVA 0x87E000u
#define HC_MARK_CELL 0x87E040u
#define HC_MARK_TAG 0x31504346u /* 'FCP1' */

static unsigned int hc_u32(const unsigned char *p) {
    return (unsigned int)p[0] | (unsigned int)p[1] << 8 | (unsigned int)p[2] << 16 | (unsigned int)p[3] << 24;
}

static int hc_name(const unsigned char *field, const char *want) { /* an 8-byte section name field */
    int i = 0;
    for (; i < 8 && want[i]; i++)
        if (field[i] != (unsigned char)want[i]) return 0;
    return i == 8 || field[i] == 0;
}

static int hc_is_vince(const unsigned short *path) {
    static const char want[] = "vince.exe";
    const unsigned short *base = path;
    int i;
    if (!path) return 0;
    for (; *path; path++)
        if (*path == '\\' || *path == '/' || *path == ':') base = path + 1;
    for (i = 0; want[i]; i++) {
        unsigned short c = base[i];
        if (c >= 'A' && c <= 'Z') c = (unsigned short)(c + 32);
        if (c != (unsigned char)want[i]) return 0;
    }
    return base[i] == 0;
}

static int host_class(const unsigned char *image, const unsigned short *path) {
    static const struct { char name[8]; unsigned int rva, vsize; } stock[7] = {
        {".text", 0x1000, 0x2d4ad8},  {".rdata", 0x2d6000, 0x477e26}, {".data", 0x74e000, 0x99ca4},
        {".gfids", 0x7e8000, 0x2c},   {".tls", 0x7e9000, 0x9},         {".rsrc", 0x7ea000, 0x50848},
        {".reloc", 0x83b000, 0x3e9b8}};
    unsigned int pe, n, opt, size, headers, table, i, header_ok, composed = 0;
    if (!image || image[0] != 'M' || image[1] != 'Z') goto named;
    pe = hc_u32(image + 0x3C);
    if (pe < 0x40 || pe > 0x800 || hc_u32(image + pe) != 0x4550 || (image[pe + 4] | image[pe + 5] << 8) != 0x14C)
        goto named;
    n = image[pe + 6] | image[pe + 7] << 8;
    opt = image[pe + 20] | image[pe + 21] << 8;
    if (opt < 0x60 || (image[pe + 24] | image[pe + 25] << 8) != 0x10B) goto named;
    size = hc_u32(image + pe + 24 + 56);
    headers = hc_u32(image + pe + 24 + 60);
    table = pe + 24 + opt;
    if (n == 0 || n > 96 || headers > 0x1000 || headers > size || table + 40 * n > headers) goto named;
    for (i = 0; i < n; i++) /* the test mark first: a test host is never a game build */
        if (hc_name(image + table + 40 * i, HOST_TEST_SECTION)) return HOST_TEST;
    header_ok = hc_u32(image + pe + 8) == HC_STAMP && n >= 7;
    for (i = 0; header_ok && i < 7; i++) {
        const unsigned char *s = image + table + 40 * i;
        header_ok = hc_name(s, stock[i].name) && hc_u32(s + 12) == stock[i].rva && hc_u32(s + 8) == stock[i].vsize;
    }
    if (header_ok && n == 7 && size == HC_STOCK_SIZE) return HOST_STOCK;
    for (i = 7; header_ok && i < n; i++) {
        const unsigned char *s = image + table + 40 * i;
        unsigned int rva = hc_u32(s + 12), vsize = hc_u32(s + 8);
        if (rva < HC_STOCK_SIZE || rva > size || vsize > size - rva) { header_ok = 0; break; }
        if (hc_name(s, HC_MARK_SECTION) && rva == HC_MARK_RVA && vsize >= HC_MARK_CELL - HC_MARK_RVA + 4)
            composed = hc_u32(image + HC_MARK_CELL) == HC_MARK_TAG;
    }
    if (header_ok && composed) return HOST_COMPOSED;
named:
    return hc_is_vince(path) ? HOST_VINCE : HOST_OTHER;
}

#endif
