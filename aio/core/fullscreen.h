/* AIO core (2.8 T22.c6): fullscreen.c's pure parts, also built by aio/core/test/fullscreen_test.c. No imports, no
   globals: the gate arithmetic and the re-activation retry's state machine. */
#ifndef AIO_FULLSCREEN_H
#define AIO_FULLSCREEN_H

/* Gate G's size test: w x h has the native nw x nh shape within 0.5 % (|w*nh - h*nw| <= h*nw / 200) and is narrower
   than it. Any zero size: no. Sizes are below 2^16, so the 64-bit products cannot overflow; no division. */
static inline int fs_same_shape_lower(unsigned w, unsigned h, unsigned nw, unsigned nh) {
    if (!w || !h || !nw || !nh || w >= nw || w > 0xFFFFu || h > 0xFFFFu || nw > 0xFFFFu || nh > 0xFFFFu) return 0;
    long long a = (long long)w * nh, b = (long long)h * nw, d = a > b ? a - b : b - a;
    return d * 200 <= b;
}

/* The retry after a re-activation SetFullscreenState(TRUE) that returned DXGI_STATUS_MODE_CHANGE_IN_PROGRESS: a try at
   most every FS_RETRY_GAP (in the caller's ticks, set at arm), at most FS_RETRY_TRIES tries, only while the game window
   is in front (else cancelled). */
#define FS_RETRY_TRIES 5
#define FS_IN_PROGRESS 0x087A0008u /* DXGI_STATUS_MODE_CHANGE_IN_PROGRESS */
typedef struct { int armed; unsigned tries; long long due, gap; } FsRetry;
enum { FS_IDLE, FS_WAIT, FS_TRY, FS_CANCEL };

static inline void fs_retry_arm(FsRetry *r, long long now, long long gap) {
    r->armed = 1, r->tries = 0, r->gap = gap, r->due = now + gap;
}
/* What to do this frame: FS_IDLE (not armed), FS_WAIT, FS_TRY (counted; the last try disarms) or FS_CANCEL (the
   game window is not in front: disarmed). */
static inline int fs_retry_step(FsRetry *r, long long now, int foreground) {
    if (!r->armed) return FS_IDLE;
    if (!foreground) { r->armed = 0; return FS_CANCEL; }
    if (now < r->due) return FS_WAIT;
    r->due = now + r->gap;
    if (++r->tries >= FS_RETRY_TRIES) r->armed = 0;
    return FS_TRY;
}
/* A try's SetFullscreenState result: anything but IN_PROGRESS (done or failed) disarms. */
static inline void fs_retry_result(FsRetry *r, unsigned hr) {
    if (hr != FS_IN_PROGRESS) r->armed = 0;
}

#endif
