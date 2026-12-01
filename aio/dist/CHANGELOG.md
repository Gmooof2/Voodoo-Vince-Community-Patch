# Changelog

## 3.0.0 (2026-11-29)

2.1.0 was not published on Nexus: if you come from 2.0.0, its section below is new to you too.

- **Added:** the optional part `controller`, on unless you answer `n`: PlayStation, Nintendo and other controllers work
  in the game through SDL3, by Chameleon2606. With Steam Input on, Steam handles that controller as before, its own
  remapping included; turn Steam Input off for the game to use the part's own support (see the README). Every
  connected controller drives Vince at once, whether Steam Input is on or off for either, with no priority between
  them (no player 2); one controller alone behaves exactly as before. Rumble shakes every connected pad. With `Log=1` in `vince_controller.ini` the log gets one line per pad per second
  while it is used. The button pictures in the menus, the pause screen and the hints follow the controller really
  used last (a button press, a trigger pull or a clear stick move), do not flicker while a second controller lies
  idle, and change mid-game, no restart: PlayStation ones for a PlayStation controller (Steam Input on or off),
  art by Chameleon2606; Xbox ones for any other controller. The pause screen's button help panel stays Xbox.
- **Added:** the crash dumps the game leaves in its folder (`vince_…_crash_<date>.mdmp`) no longer pile up: at each
  start the patch keeps the newest three and removes older ones. Nothing else in the folder is touched.
- **Changed:** with two or more controllers, Steam Input on or off for any of them, each one takes over a stick at
  its next clear input (pushed past halfway or moved anew); a stuck or resting stick cannot hold control.
- **Changed:** the game's *Vibrate* setting starts on (it started off). A game that already saved its settings keeps
  them: turn *Vibrate* on in the options if you played before.
- **Fixed:** Fullscreen at a lower resolution with the screen's shape now fills the screen after alt-tab or a restart
  instead of showing a small centred picture.
- **Fixed:** Evil Vince now shows in the House o' Mirrors mirror during his fight, as his reflection in the glass; the
  game had never drawn him there. His glowing outline shows in the glass too, and so does his green ghost when he
  vanishes, as they do outside the mirror. Always on, nothing to set.
- **Fixed:** the posts in the bumper car pit no longer glow cyan at their tops. The PC version had given their metal a
  cyan shine that the original Xbox never had; they now keep the Xbox's dim metal look. Always on, nothing to set.

- **Fixed:** lights that the game's data sets to fade gently with distance (281 of them, most on Main Street, in the
  Scarehouse, Throttle Up and The Square) now light Vince, the other characters and objects with that gentler
  falloff, as on the original Xbox, dimming smoothly to nothing at the edge of their reach. The PC version had made
  them fade as fast as the steepest lights. Walls and floors keep their built-in lighting, and all other lights look
  exactly as before. Always on, nothing to set.
- **Fixed:** the heat haze over the lit gas pipes on Main Street and over rocket flames is now visible, a slight
  wobble of what is behind the flame, as on the original Xbox. Before, it was drawn without any bend, so it could not
  be seen. The haze now runs on the game's own clock, as on the Xbox: it pauses with the game and no longer drifts
  faster the longer the game has been running.
- **Fixed:** in levels reached in normal play (loading a save, or walking in from another level), the restored
  water in some areas, among them the Unwanted Guests pool, was drawn flat without its pale surface layer, and
  the bathroom mirror in Unwanted Guests still showed the bright turquoise base-game water. Both now show the
  restored water, with its surface layer, however you reach the level.
- **Fixed:** the gas puddle on Main Street's floor shows its reflection again. The patch's mirror fix had drawn the
  puddle's flat texture over it; floor mirrors are now left alone.
- **Fixed:** surround sound is back. 2.0.0 forced stereo output, so 5.1 and 7.1 speakers lost their rear and
  centre channels; the sound now opens at the output device's channel count and keeps it when you switch devices.
- **Fixed:** the black doorway beside some warps, such as at The Docks and on Main Street, no longer covers the gate
  in front of it. 2.0.0 and 2.1.0 drew fog over see-through objects in front of it; the gate bars now show as in the
  base game.
- **Fixed:** in Crypt City the gate bars, the harp and the lantern glass are no longer washed out by the purple haze.
- **Fixed:** once the lantern is lit in the Gwistlethorpe mausoleum, the urn searchlights no longer leave a yellow
  disc on the mist above the crypt wall, and the urn mirrors keep their frost over the reflection instead of turning
  a flat yellow-brown. The beam light was drawn twice each frame; it is now drawn once, at the same brightness on the
  walls and tombs.
- **Fixed:** while the All-Seeing Eye is in use, the Crypt City lamp glows and the blue glows above the urns no longer
  show through walls, and a lamp in plain view keeps its glow while you hold the eye, as on the Xbox; with the eye off
  they glow as before. Always on.
- **Fixed:** the glass of the lantern in the middle of the Gwistlethorpe mausoleum is no longer see-through: the
  floor and its green mist no longer show through it, and it is opaque brown as in the base game and on the Xbox.
- **Changed:** the bumper cars pit fog is lighter than in 2.0.0, at twice the game's own density (the thicker pit fog
  hid the pit below the rim); the fog over the arena stays removed.
- **Fixed:** the Frame cap row in the Options follows a `FrameCap` change made in `VinceAIO.ini` while the game runs,
  so it shows the cap in force.
- **Fixed:** with *Pause when unfocused* off (`PauseWhenUnfocused=0`), the game no longer runs at hundreds of frames
  per second while its window is in the background on a 60 Hz display: the frame cap you set now holds there too.
  In front, nothing changes (on a 60 Hz display VSync still does the capping and the cap stays off).
- **Changed:** after Steam's *Verify integrity of game files* puts the original `Vince.exe` back, the patch steps
  aside (sound and graphics pass straight through) and `VinceFix.log` says to run the installer again, instead of a
  Windows error. The uninstall advice in `VinceAIO.ini` now names the installer.
- **Changed:** the logs are kept to a size limit (`VinceFix.log` and `VinceWater.log` 1 MiB, `VinceAudio.log`
  4 MiB); the newest lines stay.
- **Changed:** both DLLs carry version information (3.0.0) and a valid checksum.
- **Fixed (installer):** an install cut off while writing a file now finishes or rolls back on the next run, and every
  file is checked again just before it is replaced or removed.
- **New (installer):** it shows the game folder it found and asks: Enter uses it, T types another, B opens a folder
  picker. `-GameDir "<game folder>"` still skips the question.
- **Fixed (installer):** an upgrade from 2.0.0 or 2.1.0 replaces a `VinceAIO.ini` you never edited with the new one,
  so the new HUD and focus settings appear; an edited one is kept and the installer lists the lines it lacks.
- **Fixed (installer):** after Steam's *Verify integrity of game files*, the status says the patch is inactive and to
  run Install again (it said "installed").
- **Fixed (installer):** a zip unpacked into the game folder is refused, with what to do instead.
- **Changed (installer):** uninstall names the patch's log files it leaves next to `Vince.exe`, so you can delete
  them by hand.
- **Changed (installer):** the zip is tidier: `Install.cmd`, `README.md` and `CHANGELOG.md` at the top, the patch
  files in `patch`, the licences in `licences`.

## 2.1.0 (not published on Nexus)

- **New: six fixes by Chameleon2606**, built into `Vince.exe`, always on:
  - live aspect: the picture keeps its shape at once after a resolution, display mode or window size change (no
    more trip to the main menu);
  - full-screen fill: full-screen fades and the pause dims cover the whole screen on ultrawide;
  - level camera field of view: cameras placed in levels keep the Xbox's vertical framing outside cutscenes;
  - bumper car shadow: Vince's drop shadow no longer shows under his bumper car;
  - spooky model depth: Evil Vince is no longer cut off by the floor when he lies defeated;
  - cutscene near plane: Vince's pupils no longer flicker through his eyes in far cutscene shots; in play the near
    plane is back to the stock value, so walls near the camera no longer slice.
- **New: Frame cap row in the video menu:** pick Off, 30, 60, 75, 90, 120, 144, 165 or 240 FPS in the game's options;
  it applies at once and is saved as `FrameCap` in VinceAIO.ini, so it stays after a restart.
- **New: Resolution row in the video menu** (by Chameleon2606): pick the screen size in the game's options;
  Fullscreen is exclusive at that size.
- **New: Crawdad Jimmy's RC controller restored** (cut content, by Chameleon2606): he holds it after the fanboat race.
- **New: optional mausoleum haze** (`mausoleumfog`, by Gmooof2): a low green haze over the ground in Gwistlethorpe
  Mausoleum, and training signs that fade in and out smoothly.
- **New: HUD layouts on ultrawide:** the HUD stays centred in the 16:9 area by default at every aspect. In
  `VinceAIO.ini` (`[VinceHud]`), `HudLayout=edges` puts the hearts and the counters in the screen corners (the
  counters' 3D icons stay beside their numbers, also while they slide in and out; while paused the counters keep
  their usual place beside the pause panel; the skull meter's bar stays beside the skull), `HudLayout=wide` also
  moves the help panel out (the pause panel stays centred), and `HudMargin` keeps the HUD 0 to 960 pixels in from the edges. 16:9 is
  unchanged.
- **New: Interface page in the game's options** (after Video, from the main menu or the pause menu): HUD layout,
  HUD margin and Pause when unfocused. HUD layout and HUD margin pick Centred, Edges or Wide and a margin of 0 to 400
  pixels (in steps of 20); the HUD moves at once and both are saved as `HudLayout` and `HudMargin` in VinceAIO.ini,
  so they stay after a restart. The Video page is back to its six rows.
- **New: Pause when unfocused** (on by default, as the original game): turn it off on the Interface page and the
  game keeps running when its window loses focus; saved as `PauseWhenUnfocused` in VinceAIO.ini (`[VinceFocus]`).
  The pause button still pauses. Focus-loss site found by Chameleon2606.
- **New: pickups fly to the moved HUD:** in the Edges and Wide layouts, voodoo dust, beads, clusters, pages, extra
  lives and the bonus bag fly to where their HUD element now sits (and the pickup flashes show there), at any margin;
  Centred and 16:9 are unchanged.
- **Fixed (stock bug):** the lives heart in the pause screen no longer shows its back when you unpause.
- **Credits:** the live aspect, full-screen fill, level camera field of view, bumper car shadow, spooky model
  depth and cutscene near plane fixes, the Resolution option and Crawdad Jimmy's RC controller by
  [Chameleon2606](https://www.nexusmods.com/voodoovinceremastered/mods/7), all included with permission; the
  mausoleum haze by Gmooof2.

## 2.0.0 Voodoo Vince Community Patch (2026-11-02)

VinceFix becomes the Voodoo Vince Community Patch: one installer for all the community fixes, with three
options. The repository's earlier releases (VinceFix 1.2, 1.3) are kept below.

- **New: one package for all the fixes.** VinceFix, VinceAudio, VinceWaterFix, VinceSteam and the other community
  fixes (graphics, sound, crashes, ultrawide; full list in README.md) in one zip, with an installer
  (`installer\Install.cmd`).
- **New: three options** asked at install: `voodoopowerfix` (power icon, power skull and bead materials), `firebug`
  (firebug shell material), `retexture` (updated Vince texture and normal map). Change them any time; only the files
  that differ are rewritten.
- **New: the patch changes game files**, unlike VinceFix 1.3. `Vince.exe` and some `vincedata` files are patched;
  every original is kept in `VinceAIO.backup` and uninstall restores them byte for byte. Every file is hashed before
  and after it is written; anything unrecognised is refused before a byte is written; an interrupted run can be
  finished or rolled back.
- **New: one settings file, `VinceAIO.ini`**, with sections `[VinceFix]`, `[VinceAudio]` and `[VinceSteam]`. The
  settings in an earlier `VinceFix.ini`, `VinceAudio.ini` or `VinceSteam.ini` are carried over once.
- **Upgrades** over VinceFix 1.3, VinceAudio 1.1.0 and 1.3.0, VinceWaterFix v7.10 and 0.7.10.2-experimental;
  uninstall puts the earlier release back.
- **Credits:** Vince retexture by [Chameleon2606](https://www.nexusmods.com/voodoovinceremastered/mods/7), the Janice cutscene pupil fix by
  Chameleon2606 and the ultrawide and particle shape fix by Chameleon2606, all with permission.
- Includes VinceFix's unreleased security fixes (the log stays in the game folder; SafeSEH).
- Steam Voodoo Vince Remastered 1.14.2.0 only; any other `Vince.exe` is refused.

# VinceFix (earlier releases)

## VinceFix 1.3 (2026-10-14)

Frame pacing. The 1.2 fixes are unchanged.

- **New: FrameCap.** VinceFix's own frame cap (`FrameCap=60` by default), spacing frame starts exactly 1/60 s apart like the NVIDIA *Max Frame Rate* cap, on any GPU. Turns itself off on displays of 61 Hz or less.
- **New: FrameCap steps aside by itself** while another limiter (a driver or RTSS cap, or VSync) is waiting inside Present, and comes back when that limiter stops; `HoldFlush=auto` stops flushing meanwhile. Leaving a driver cap on is fine; turning it off is still recommended, because VinceFix's own cap measured best. The log says when FrameCap steps aside and when it is back.
- **New: PresentHold.** Holds each finished frame until a set time after it started, so frames reach the screen evenly spaced (adds a little input latency: +0.75 ms at the median with `auto`, +1.6 ms with a fixed 4 ms hold, on the author's PC). It evens out frame spacing; it does not remove stutter. `PresentHold=auto` (default) measures the game's work per frame and picks the hold itself; `1` to `12` is a fixed hold in ms; `0` is off. Turns itself off on displays of 61 Hz or less, and when no frame cap is running.
- **New: HoldFlush.** Hands the frame's graphics work to the GPU before the hold, so it draws during the hold. `HoldFlush=auto` (default) does this only with FrameCap: measured later (2.3.2, borderless, 120 s captures, the defaults), it made no change in the share of frames shown on time; it makes frames reach the screen about 0.5 ms sooner. With NVIDIA's cap it lowered that share in an early light-load test (97.0 to 93.1 %, one run). `1` always, `0` never. The log's "ran past the hold" counts frames where the work plus the flush outlasted the hold.
- **New: LiveReload.** `LiveReload=1` applies changes to FrameCap, PresentHold and HoldFlush within about a second of saving `VinceFix.ini`, without restarting the game. Default `0`.
- **New: `VinceFix.ini`** in the release, with the `auto` preset as defaults: `FrameCap=60`, `PresentHold=auto`, `HoldFlush=auto`, `LiveReload=0`. Turning the driver or RTSS frame cap off is recommended (FrameCap steps aside if you leave it on).
- **New log lines** on the first frame: `gpu:`, `display:`, `power:` and `os:`, plus a periodic `present hold stats:` line (hold, late frames, flush time, time inside Present) and `settings reloaded:` after a live reload. They contain no user name, PC name or folder paths.
- **The display is checked again** when the game changes resolution (a new swap chain) or its window moves to another monitor, so the 61 Hz rules follow the display; the log says `display: the game's swap chain changed; display rules checked again` or `display: the game window moved to another monitor; display rules checked again`.
- **Latency in the log:** the `present hold stats:` line also reports the latency of the hold: `frame start to real Present`, `hold wait` and `cap wait`.
- **Results** (one PC, RTX 5070 Ti, 1440p 280 Hz G-SYNC, one run per setup, streaming setup, about 8 minutes of the any% route): frames shown within 0.5 ms of 16.7 ms: 69.5 % with stock and the NVIDIA 60 FPS cap; with VinceFix, measured again later (2.3.2, borderless, 120 s captures, the defaults), 64 to 95 % per capture, about 95 % in calm stretches, about the same with the hold off; frames over 21 ms 36 → 8 (the 8 left are the game's own hitches around loading screens; the mid-level stalls that disappeared are credited to VinceFix as a whole, probably the thread unpinning, not confirmed); slowest 1 % from Present to screen 3.29 → 1.85 ms. AMD and Intel are untested.
- **Trust:** the README now lists what VinceFix does and doesn't do, the Windows functions it uses and how to rebuild the DLL and compare its SHA256.
- `PresentHold`, `FrameCap` and `HoldFlush` change frame timing: speedrunners should check their leaderboard's rules first.

## VinceFix 1.2 (2026-10-14)

First public release.

- **New:** caches XAudio2's audio device details. The game asked Windows about the audio device 40 to 70 times a minute, about 1.8 ms each on the main thread. VinceFix now answers from the game's own startup query. It also keeps `xaudio2_7.dll` loaded so the change can't be dropped.
- Thread unpinning, per-monitor DPI awareness and 3D-audio forwarding, unchanged from 1.1.
- `VinceFix.log` reports the audio cache (the vtable it patched and each real query).

## VinceFix 1.1 (not released)

- The game's `SetThreadAffinityMask` import becomes a no-op, so its threads are no longer pinned to CPUs 0 to 4.
- Per-monitor DPI awareness before the game creates its window (native resolution with Windows scaling).
- Forwards `X3DAudioInitialize` / `X3DAudioCalculate` to the real DirectX June 2010 DLL; shows a message and exits if it is missing.
