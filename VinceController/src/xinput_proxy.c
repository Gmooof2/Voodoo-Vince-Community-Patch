/*
 * xinput9_1_0.dll proxy for Voodoo Vince Remastered
 *
 * Replaces the game's XInput with SDL3 gamepad input, so PlayStation,
 * Nintendo, 8BitDo and other generic controllers work natively.
 *
 * - SDL3.dll is loaded at runtime from the same folder as this DLL.
 * - If SDL3.dll is missing or fails to initialise, every call is forwarded
 *   to the real system XInput so Xbox controllers keep working.
 * - Optional settings: vince_controller.ini (same folder).
 * - Optional extra mappings: gamecontrollerdb.txt (same folder).
 */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>

/* ------------------------------------------------------------------ */
/* XInput definitions (kept local so we don't depend on SDK headers)   */
/* ------------------------------------------------------------------ */

#define XUSER_MAX_COUNT 4

#define XINPUT_GAMEPAD_DPAD_UP        0x0001
#define XINPUT_GAMEPAD_DPAD_DOWN      0x0002
#define XINPUT_GAMEPAD_DPAD_LEFT      0x0004
#define XINPUT_GAMEPAD_DPAD_RIGHT     0x0008
#define XINPUT_GAMEPAD_START          0x0010
#define XINPUT_GAMEPAD_BACK           0x0020
#define XINPUT_GAMEPAD_LEFT_THUMB     0x0040
#define XINPUT_GAMEPAD_RIGHT_THUMB    0x0080
#define XINPUT_GAMEPAD_LEFT_SHOULDER  0x0100
#define XINPUT_GAMEPAD_RIGHT_SHOULDER 0x0200
#define XINPUT_GAMEPAD_A              0x1000
#define XINPUT_GAMEPAD_B              0x2000
#define XINPUT_GAMEPAD_X              0x4000
#define XINPUT_GAMEPAD_Y              0x8000

#define XINPUT_DEVTYPE_GAMEPAD    0x01
#define XINPUT_DEVSUBTYPE_GAMEPAD 0x01

typedef struct {
    WORD  wButtons;
    BYTE  bLeftTrigger;
    BYTE  bRightTrigger;
    SHORT sThumbLX;
    SHORT sThumbLY;
    SHORT sThumbRX;
    SHORT sThumbRY;
} XINPUT_GAMEPAD;

typedef struct {
    DWORD          dwPacketNumber;
    XINPUT_GAMEPAD Gamepad;
} XINPUT_STATE;

typedef struct {
    WORD wLeftMotorSpeed;
    WORD wRightMotorSpeed;
} XINPUT_VIBRATION;

typedef struct {
    BYTE             Type;
    BYTE             SubType;
    WORD             Flags;
    XINPUT_GAMEPAD   Gamepad;
    XINPUT_VIBRATION Vibration;
} XINPUT_CAPABILITIES;

/* ------------------------------------------------------------------ */
/* SDL3 definitions (verified against SDL 3.4.20 headers)              */
/* ------------------------------------------------------------------ */

typedef unsigned int SDL_JoystickID;
typedef struct SDL_Gamepad SDL_Gamepad;
typedef unsigned char sdlbool; /* C bool in SDL3 ABI = 1 byte */

#define SDL_INIT_GAMEPAD 0x00002000u

enum {
    SDL_GAMEPAD_BUTTON_SOUTH = 0,
    SDL_GAMEPAD_BUTTON_EAST,
    SDL_GAMEPAD_BUTTON_WEST,
    SDL_GAMEPAD_BUTTON_NORTH,
    SDL_GAMEPAD_BUTTON_BACK,
    SDL_GAMEPAD_BUTTON_GUIDE,
    SDL_GAMEPAD_BUTTON_START,
    SDL_GAMEPAD_BUTTON_LEFT_STICK,
    SDL_GAMEPAD_BUTTON_RIGHT_STICK,
    SDL_GAMEPAD_BUTTON_LEFT_SHOULDER,
    SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER,
    SDL_GAMEPAD_BUTTON_DPAD_UP,
    SDL_GAMEPAD_BUTTON_DPAD_DOWN,
    SDL_GAMEPAD_BUTTON_DPAD_LEFT,
    SDL_GAMEPAD_BUTTON_DPAD_RIGHT
};

enum {
    SDL_GAMEPAD_AXIS_LEFTX = 0,
    SDL_GAMEPAD_AXIS_LEFTY,
    SDL_GAMEPAD_AXIS_RIGHTX,
    SDL_GAMEPAD_AXIS_RIGHTY,
    SDL_GAMEPAD_AXIS_LEFT_TRIGGER,
    SDL_GAMEPAD_AXIS_RIGHT_TRIGGER
};

enum {
    SDL_GAMEPAD_BUTTON_LABEL_UNKNOWN = 0,
    SDL_GAMEPAD_BUTTON_LABEL_A,
    SDL_GAMEPAD_BUTTON_LABEL_B,
    SDL_GAMEPAD_BUTTON_LABEL_X,
    SDL_GAMEPAD_BUTTON_LABEL_Y,
    SDL_GAMEPAD_BUTTON_LABEL_CROSS,
    SDL_GAMEPAD_BUTTON_LABEL_CIRCLE,
    SDL_GAMEPAD_BUTTON_LABEL_SQUARE,
    SDL_GAMEPAD_BUTTON_LABEL_TRIANGLE
};

typedef sdlbool         (__cdecl *PFN_SDL_Init)(unsigned int);
typedef sdlbool         (__cdecl *PFN_SDL_SetHint)(const char *, const char *);
typedef const char *    (__cdecl *PFN_SDL_GetError)(void);
typedef void            (__cdecl *PFN_SDL_PumpEvents)(void);
typedef void            (__cdecl *PFN_SDL_FlushEvents)(unsigned int, unsigned int);
typedef void            (__cdecl *PFN_SDL_free)(void *);
typedef SDL_JoystickID *(__cdecl *PFN_SDL_GetGamepads)(int *);
typedef SDL_Gamepad *   (__cdecl *PFN_SDL_OpenGamepad)(SDL_JoystickID);
typedef void            (__cdecl *PFN_SDL_CloseGamepad)(SDL_Gamepad *);
typedef sdlbool         (__cdecl *PFN_SDL_GamepadConnected)(SDL_Gamepad *);
typedef short           (__cdecl *PFN_SDL_GetGamepadAxis)(SDL_Gamepad *, int);
typedef sdlbool         (__cdecl *PFN_SDL_GetGamepadButton)(SDL_Gamepad *, int);
typedef int             (__cdecl *PFN_SDL_GetGamepadButtonLabel)(SDL_Gamepad *, int);
typedef sdlbool         (__cdecl *PFN_SDL_RumbleGamepad)(SDL_Gamepad *, unsigned short, unsigned short, unsigned int);
typedef const char *    (__cdecl *PFN_SDL_GetGamepadName)(SDL_Gamepad *);
typedef int             (__cdecl *PFN_SDL_AddGamepadMappingsFromFile)(const char *);

static struct {
    PFN_SDL_Init                      Init;
    PFN_SDL_SetHint                   SetHint;
    PFN_SDL_GetError                  GetError;
    PFN_SDL_PumpEvents                PumpEvents;
    PFN_SDL_FlushEvents               FlushEvents;
    PFN_SDL_free                      free;
    PFN_SDL_GetGamepads               GetGamepads;
    PFN_SDL_OpenGamepad               OpenGamepad;
    PFN_SDL_CloseGamepad              CloseGamepad;
    PFN_SDL_GamepadConnected          GamepadConnected;
    PFN_SDL_GetGamepadAxis            GetGamepadAxis;
    PFN_SDL_GetGamepadButton          GetGamepadButton;
    PFN_SDL_GetGamepadButtonLabel     GetGamepadButtonLabel;
    PFN_SDL_RumbleGamepad             RumbleGamepad;
    PFN_SDL_GetGamepadName            GetGamepadName;
    PFN_SDL_AddGamepadMappingsFromFile AddGamepadMappingsFromFile;
} sdl;

/* ------------------------------------------------------------------ */
/* State                                                               */
/* ------------------------------------------------------------------ */

typedef struct {
    SDL_Gamepad     *pad;
    SDL_JoystickID   id;
    WORD             faceBit[4];   /* XInput bit for SDL SOUTH/EAST/WEST/NORTH */
    XINPUT_GAMEPAD   last;
    DWORD            packet;
    XINPUT_VIBRATION vib;
    LONGLONG         vibSentAt;
} Slot;

static HMODULE          g_self;
static CRITICAL_SECTION g_lock;
static volatile LONG    g_initState;   /* 0 = not yet, 1 = SDL ok, 2 = fallback */
static Slot             g_slots[XUSER_MAX_COUNT];
static LONGLONG         g_lastUpdate, g_qpcFreq;
static char             g_dir[MAX_PATH];

/* settings */
static int g_layoutByLabel = 0;   /* 0 = by position (default), 1 = by printed label */
static int g_rumble        = 1;
static int g_log           = 1;
static int g_swapFace      = 0;   /* manual A<->B, X<->Y swap */

/* fallback: real system XInput */
typedef DWORD (WINAPI *PFN_XGetState)(DWORD, XINPUT_STATE *);
typedef DWORD (WINAPI *PFN_XSetState)(DWORD, XINPUT_VIBRATION *);
typedef DWORD (WINAPI *PFN_XGetCaps)(DWORD, DWORD, XINPUT_CAPABILITIES *);
typedef DWORD (WINAPI *PFN_XGetDSound)(DWORD, GUID *, GUID *);
static PFN_XGetState  real_GetState;
static PFN_XSetState  real_SetState;
static PFN_XGetCaps   real_GetCaps;
static PFN_XGetDSound real_GetDSound;

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */

static void vlog(const char *fmt, ...)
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

static LONGLONG now_ms(void)
{
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    return (c.QuadPart * 1000) / g_qpcFreq;
}

static void load_settings(void)
{
    char ini[MAX_PATH], buf[32];
    _snprintf(ini, sizeof(ini), "%svince_controller.ini", g_dir);
    ini[sizeof(ini) - 1] = 0;

    GetPrivateProfileStringA("Controller", "ButtonLayout", "position", buf, sizeof(buf), ini);
    g_layoutByLabel = (_stricmp(buf, "label") == 0);
    g_swapFace = GetPrivateProfileIntA("Controller", "SwapFaceButtons", 0, ini) != 0;
    g_rumble   = GetPrivateProfileIntA("Controller", "Rumble", 1, ini) != 0;
    g_log      = GetPrivateProfileIntA("Controller", "Log", 1, ini) != 0;
}

static void load_real_xinput(void)
{
    static const char *names[] = { "\\xinput1_4.dll", "\\xinput1_3.dll", "\\xinput9_1_0.dll" };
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
    real_GetState  = (PFN_XGetState)GetProcAddress(h, "XInputGetState");
    real_SetState  = (PFN_XSetState)GetProcAddress(h, "XInputSetState");
    real_GetCaps   = (PFN_XGetCaps)GetProcAddress(h, "XInputGetCapabilities");
    real_GetDSound = (PFN_XGetDSound)GetProcAddress(h, "XInputGetDSoundAudioDeviceGuids");
    vlog("Fallback: using system XInput (%s)", path);
}

#define LOADSYM(field, name) \
    if (!(sdl.field = (void *)GetProcAddress(h, name))) { vlog("SDL3.dll missing export %s", name); return 0; }

static int load_sdl(void)
{
    char path[MAX_PATH];
    HMODULE h;

    _snprintf(path, sizeof(path), "%sSDL3.dll", g_dir);
    path[sizeof(path) - 1] = 0;
    h = LoadLibraryExA(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!h) { vlog("Could not load %s (error %lu)", path, GetLastError()); return 0; }

    LOADSYM(Init,                      "SDL_Init");
    LOADSYM(SetHint,                   "SDL_SetHint");
    LOADSYM(GetError,                  "SDL_GetError");
    LOADSYM(PumpEvents,                "SDL_PumpEvents");
    LOADSYM(FlushEvents,               "SDL_FlushEvents");
    LOADSYM(free,                      "SDL_free");
    LOADSYM(GetGamepads,               "SDL_GetGamepads");
    LOADSYM(OpenGamepad,               "SDL_OpenGamepad");
    LOADSYM(CloseGamepad,              "SDL_CloseGamepad");
    LOADSYM(GamepadConnected,          "SDL_GamepadConnected");
    LOADSYM(GetGamepadAxis,            "SDL_GetGamepadAxis");
    LOADSYM(GetGamepadButton,          "SDL_GetGamepadButton");
    LOADSYM(GetGamepadButtonLabel,     "SDL_GetGamepadButtonLabel");
    LOADSYM(RumbleGamepad,             "SDL_RumbleGamepad");
    LOADSYM(GetGamepadName,            "SDL_GetGamepadName");
    LOADSYM(AddGamepadMappingsFromFile,"SDL_AddGamepadMappingsFromFile");

    /* The game owns the window, not SDL: always accept controller input. */
    sdl.SetHint("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1");

    if (!sdl.Init(SDL_INIT_GAMEPAD)) {
        vlog("SDL_Init failed: %s", sdl.GetError());
        return 0;
    }

    _snprintf(path, sizeof(path), "%sgamecontrollerdb.txt", g_dir);
    path[sizeof(path) - 1] = 0;
    if (GetFileAttributesA(path) != INVALID_FILE_ATTRIBUTES) {
        int n = sdl.AddGamepadMappingsFromFile(path);
        vlog("Loaded %d extra mappings from gamecontrollerdb.txt", n);
    }
    return 1;
}

static void ensure_init(void)
{
    if (g_initState) return;
    EnterCriticalSection(&g_lock);
    if (!g_initState) {
        load_settings();
        vlog("---- Vince controller proxy starting (layout=%s, swap=%d, rumble=%d) ----",
             g_layoutByLabel ? "label" : "position", g_swapFace, g_rumble);
        if (load_sdl()) {
            vlog("SDL3 initialised");
            g_initState = 1;
        } else {
            load_real_xinput();
            g_initState = 2;
        }
    }
    LeaveCriticalSection(&g_lock);
}

static WORD label_to_bit(int label)
{
    switch (label) {
    case SDL_GAMEPAD_BUTTON_LABEL_A: case SDL_GAMEPAD_BUTTON_LABEL_CROSS:    return XINPUT_GAMEPAD_A;
    case SDL_GAMEPAD_BUTTON_LABEL_B: case SDL_GAMEPAD_BUTTON_LABEL_CIRCLE:   return XINPUT_GAMEPAD_B;
    case SDL_GAMEPAD_BUTTON_LABEL_X: case SDL_GAMEPAD_BUTTON_LABEL_SQUARE:   return XINPUT_GAMEPAD_X;
    case SDL_GAMEPAD_BUTTON_LABEL_Y: case SDL_GAMEPAD_BUTTON_LABEL_TRIANGLE: return XINPUT_GAMEPAD_Y;
    default: return 0;
    }
}

static void setup_face_map(Slot *s)
{
    static const WORD posBits[4] = { XINPUT_GAMEPAD_A, XINPUT_GAMEPAD_B, XINPUT_GAMEPAD_X, XINPUT_GAMEPAD_Y };
    int i;
    for (i = 0; i < 4; i++) {
        WORD bit = 0;
        if (g_layoutByLabel)
            bit = label_to_bit(sdl.GetGamepadButtonLabel(s->pad, SDL_GAMEPAD_BUTTON_SOUTH + i));
        s->faceBit[i] = bit ? bit : posBits[i];
    }
    if (g_swapFace) {
        for (i = 0; i < 4; i++) {
            WORD b = s->faceBit[i];
            if      (b == XINPUT_GAMEPAD_A) b = XINPUT_GAMEPAD_B;
            else if (b == XINPUT_GAMEPAD_B) b = XINPUT_GAMEPAD_A;
            else if (b == XINPUT_GAMEPAD_X) b = XINPUT_GAMEPAD_Y;
            else if (b == XINPUT_GAMEPAD_Y) b = XINPUT_GAMEPAD_X;
            s->faceBit[i] = b;
        }
    }
}

/* Called with g_lock held. Pumps SDL and keeps slot assignment stable. */
static void update_pads(void)
{
    LONGLONG t = now_ms();
    SDL_JoystickID *ids;
    int count = 0, i, j;

    if (t - g_lastUpdate < 2 && g_lastUpdate) return;
    g_lastUpdate = t;

    sdl.PumpEvents();
    sdl.FlushEvents(0, 0xFFFFFFFFu); /* we poll state; discard queued events */

    /* drop disconnected pads */
    for (i = 0; i < XUSER_MAX_COUNT; i++) {
        Slot *s = &g_slots[i];
        if (s->pad && !sdl.GamepadConnected(s->pad)) {
            vlog("Player %d disconnected", i + 1);
            sdl.CloseGamepad(s->pad);
            memset(s, 0, sizeof(*s));
        }
    }

    /* add new pads into free slots */
    ids = sdl.GetGamepads(&count);
    if (ids) {
        for (j = 0; j < count; j++) {
            int known = 0, freeSlot = -1;
            for (i = 0; i < XUSER_MAX_COUNT; i++) {
                if (g_slots[i].pad && g_slots[i].id == ids[j]) known = 1;
                if (!g_slots[i].pad && freeSlot < 0) freeSlot = i;
            }
            if (!known && freeSlot >= 0) {
                SDL_Gamepad *p = sdl.OpenGamepad(ids[j]);
                if (p) {
                    Slot *s = &g_slots[freeSlot];
                    const char *name = sdl.GetGamepadName(p);
                    memset(s, 0, sizeof(*s));
                    s->pad = p;
                    s->id = ids[j];
                    setup_face_map(s);
                    vlog("Player %d connected: %s", freeSlot + 1, name ? name : "(unknown)");
                }
            }
        }
        sdl.free(ids);
    }

    /* XInput vibration is "set and hold"; SDL rumble has a duration, so refresh it. */
    if (g_rumble) {
        for (i = 0; i < XUSER_MAX_COUNT; i++) {
            Slot *s = &g_slots[i];
            if (s->pad && (s->vib.wLeftMotorSpeed || s->vib.wRightMotorSpeed) && t - s->vibSentAt > 30000) {
                sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 60000);
                s->vibSentAt = t;
            }
        }
    }
}

static SHORT invert_axis(short v)
{
    return (v == -32768) ? 32767 : (SHORT)-v;
}

static BYTE trigger_byte(short v)
{
    if (v <= 0) return 0;
    return (BYTE)((v * 255 + 16383) / 32767);
}

/* ------------------------------------------------------------------ */
/* Exports                                                             */
/* ------------------------------------------------------------------ */

DWORD WINAPI XInputGetState(DWORD dwUserIndex, XINPUT_STATE *pState)
{
    Slot *s;
    XINPUT_GAMEPAD g;
    SDL_Gamepad *p;

    ensure_init();
    if (g_initState == 2)
        return real_GetState ? real_GetState(dwUserIndex, pState) : ERROR_DEVICE_NOT_CONNECTED;
    if (dwUserIndex >= XUSER_MAX_COUNT || !pState) return ERROR_BAD_ARGUMENTS;

    EnterCriticalSection(&g_lock);
    update_pads();
    s = &g_slots[dwUserIndex];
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

DWORD WINAPI XInputSetState(DWORD dwUserIndex, XINPUT_VIBRATION *pVibration)
{
    Slot *s;
    DWORD ret = ERROR_SUCCESS;

    ensure_init();
    if (g_initState == 2)
        return real_SetState ? real_SetState(dwUserIndex, pVibration) : ERROR_DEVICE_NOT_CONNECTED;
    if (dwUserIndex >= XUSER_MAX_COUNT || !pVibration) return ERROR_BAD_ARGUMENTS;

    EnterCriticalSection(&g_lock);
    update_pads();
    s = &g_slots[dwUserIndex];
    if (!s->pad) {
        ret = ERROR_DEVICE_NOT_CONNECTED;
    } else if (s->vib.wLeftMotorSpeed != pVibration->wLeftMotorSpeed ||
               s->vib.wRightMotorSpeed != pVibration->wRightMotorSpeed) {
        s->vib = *pVibration;
        if (g_rumble) {
            /* XInput: left = low-frequency motor, right = high-frequency motor */
            sdl.RumbleGamepad(s->pad, s->vib.wLeftMotorSpeed, s->vib.wRightMotorSpeed, 60000);
            s->vibSentAt = now_ms();
        }
    }
    LeaveCriticalSection(&g_lock);
    return ret;
}

DWORD WINAPI XInputGetCapabilities(DWORD dwUserIndex, DWORD dwFlags, XINPUT_CAPABILITIES *pCaps)
{
    int connected;

    ensure_init();
    if (g_initState == 2)
        return real_GetCaps ? real_GetCaps(dwUserIndex, dwFlags, pCaps) : ERROR_DEVICE_NOT_CONNECTED;
    if (dwUserIndex >= XUSER_MAX_COUNT || !pCaps) return ERROR_BAD_ARGUMENTS;

    EnterCriticalSection(&g_lock);
    update_pads();
    connected = g_slots[dwUserIndex].pad != NULL;
    LeaveCriticalSection(&g_lock);
    if (!connected) return ERROR_DEVICE_NOT_CONNECTED;

    memset(pCaps, 0, sizeof(*pCaps));
    pCaps->Type = XINPUT_DEVTYPE_GAMEPAD;
    pCaps->SubType = XINPUT_DEVSUBTYPE_GAMEPAD;
    pCaps->Gamepad.wButtons = 0xF3FF;
    pCaps->Gamepad.bLeftTrigger = 0xFF;
    pCaps->Gamepad.bRightTrigger = 0xFF;
    pCaps->Gamepad.sThumbLX = (SHORT)0xFFC0;
    pCaps->Gamepad.sThumbLY = (SHORT)0xFFC0;
    pCaps->Gamepad.sThumbRX = (SHORT)0xFFC0;
    pCaps->Gamepad.sThumbRY = (SHORT)0xFFC0;
    pCaps->Vibration.wLeftMotorSpeed = 0xFFFF;
    pCaps->Vibration.wRightMotorSpeed = 0xFFFF;
    return ERROR_SUCCESS;
}

DWORD WINAPI XInputGetDSoundAudioDeviceGuids(DWORD dwUserIndex, GUID *pRender, GUID *pCapture)
{
    int connected;

    ensure_init();
    if (g_initState == 2)
        return real_GetDSound ? real_GetDSound(dwUserIndex, pRender, pCapture) : ERROR_DEVICE_NOT_CONNECTED;
    if (dwUserIndex >= XUSER_MAX_COUNT) return ERROR_BAD_ARGUMENTS;

    EnterCriticalSection(&g_lock);
    update_pads();
    connected = g_slots[dwUserIndex].pad != NULL;
    LeaveCriticalSection(&g_lock);
    if (!connected) return ERROR_DEVICE_NOT_CONNECTED;

    if (pRender)  memset(pRender, 0, sizeof(GUID));
    if (pCapture) memset(pCapture, 0, sizeof(GUID));
    return ERROR_SUCCESS;
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        LARGE_INTEGER f;
        char *slash;

        g_self = hinst;
        DisableThreadLibraryCalls(hinst);
        InitializeCriticalSection(&g_lock);
        QueryPerformanceFrequency(&f);
        g_qpcFreq = f.QuadPart ? f.QuadPart : 1;

        GetModuleFileNameA(hinst, g_dir, sizeof(g_dir));
        slash = strrchr(g_dir, '\\');
        if (slash) slash[1] = 0; else g_dir[0] = 0;
    }
    /* No SDL work here: DllMain runs under the loader lock. */
    return TRUE;
}
