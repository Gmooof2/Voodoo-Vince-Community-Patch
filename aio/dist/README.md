# Voodoo Vince Remastered: Community Patch

A patch for **Voodoo Vince Remastered** that brings together community fixes for graphics, sound, frame pacing,
crashes and a few look-and-feel touches. Pick optional extras at install, change them later, or remove the patch and
get the original game back exactly as it was.

> **Requires:** the **Steam** version **1.14.2.0** (the current one) on Windows 10 or 11. Any other version is refused
> before anything is written. On Windows 10 before version 1803 the frame cap and the frame pacing hold stay off (Windows
> lacks the precise timer they need); everything else works.

---

## What it fixes

### Performance
- Runs at your real resolution when Windows scaling is above 100 %.
- Threads are no longer pinned to the first CPU cores causing stuttering when background applications are running (Discord and OBS a particular example).
- A 60 fps cap with an enhanced frame limiter gives steadier frame pacing (some physics breaks above 60 like the boat race obstacles).

### Sound
- Stereo fix, and audio device caching fixing stutters.
- Surround output (5.1 and 7.1) works again: the sound opens at your output device's channel count.
- Sound survives an audio device change and no longer cuts out.
- The power icon pickup sound plays every time again (it used to fail some of the time).
- Volume is set to half by default (adjustable in `VinceAIO.ini`, see Settings).
- The loud Kosmobot fan and the Land o' Rides cat noises are turned down.

### Crashes and cutscenes
- No crash when skipping the end of the Janice bossfight cutscene.
- Charmaine's cut third line in Main Tunnel restored.
- Vince's eye animation in the first Janice cutscene (pupil fix by **Chameleon2606**).
- Vince walks out of warps again.
- Crawdad Jimmy's RC controller is back in his hand after the fanboat race, cut content restored (by
  **Chameleon2606**).

### Graphics
- A Resolution row in the video menu picks the screen size, and Fullscreen is exclusive at that size (by
  **Chameleon2606**).
- Updated Vince texture and normal map to resemble the Xbox Original Vince (optional, see below).
- Water shader and visuals restored, plus the puddle in the main tunnel.
- Crypt City lights glow, and the urns reflect properly.
- Heat shimmer over steam and fire, including the propeller room.
- Smoke in Kosmo's cabin after hitting the barriers, and the fog at the Crypt City gate.
- Lightmap fix in the bog.
- Bumper car fog increased, with obstacle animations from the prototype restored.
- The posts in the bumper car pit no longer glow cyan at the top: they keep the dim metal look of the original Xbox.
- Vince's shadow no longer shows under his bumper car (by **Chameleon2606**).
- Bone Goliath (dino boss) lightning no longer makes the UI icons flash at higher resolutions.
- Butler ghost field of view fixed; the Zombie Guidance Counselor's ball look from the Xbox.
- Evil Vince is no longer cut off when he lies defeated in the House o' Mirrors (by **Chameleon2606**).
- Evil Vince shows in the House o' Mirrors mirror during his fight, with his glowing outline, and his green ghost
  when he vanishes.
- Camera near plane raised from the stock 0.01 to 0.05 during cutscenes only, which stops surfaces that sit very
  close together, like Vince's pupils, from flickering. In play it stays at the stock 0.01, so the camera doesn't cut
  into nearby walls (by **Chameleon2606**).
- Cameras placed in levels, like the harp puzzle's, keep the original Xbox framing outside cutscenes (by
  **Chameleon2606**).
- Particle texture stretch fixed.

### Ultrawide
- 21:9 and 32:9 screens fill without black bars. The HUD and menus stay 16:9 in the middle by default; the HUD can
  move out to the screen edges instead: the HUD layout and HUD margin rows on the Interface page of the game's
  options, saved to `VinceAIO.ini` (`HudLayout`, `HudMargin`, see Settings).
- The picture keeps its shape straight away when you change the resolution, display mode or window size.
- Full-screen fades and the pause dim cover the whole screen.
- By **Chameleon2606**.

---

## Install

1. **Close the game.**
2. **Unzip** `VoodooVinceCommunityPatch-3.0.0.zip` into its own folder, not the game folder. **Keep this folder**, as
   you need it to change options or uninstall.
3. In that folder, **double-click `Install.cmd`**. It shows the Steam game folder it found: press Enter to use it,
   `T` to type another folder, or `B` to browse to it. To find the folder, right-click the game in Steam and choose
   **Manage → Browse local files**.
4. Type `I` and press Enter, then answer `y` or `n` for each optional part.
5. Wait for `Installed set ...`, press any key, and play.

### Optional parts

| Option | What it adds |
| --- | --- |
| `voodoopowerfix` | New materials for the power icon, power skull and beads. |
| `firebug` | New material for the firebug's shell. |
| `retexture` | Updated Vince texture and normal map by **[Chameleon2606](https://www.nexusmods.com/voodoovinceremastered/mods/7)**. |
| `mausoleumfog` | A low green haze over the ground in Gwistlethorpe Mausoleum, and training signs that fade in and out smoothly. By **Gmooof2**. |
| `controller` | On unless you answer `n`. PlayStation, Nintendo and other controllers work in the game without Steam Input, by **[Chameleon2606](https://www.nexusmods.com/voodoovinceremastered/mods/7)** (with SDL3). The in-game button pictures follow the controller you really used last (a button press, a trigger pull or a clear stick move), change mid-game when you pick up another one, and do not flicker while a second controller lies idle: PlayStation pictures for a PlayStation controller (sheets prepared by **Chameleon2606**; the button symbols are Sony's art), with Steam Input on or off; Xbox pictures for any other. The button help panel on the pause screen stays Xbox. |

To use a PlayStation controller through this part, turn Steam Input off for the game: in Steam, right-click Voodoo
Vince, choose *Properties*, then *Controller*, and set *Override for Vince* to *Disable Steam Input*. With Steam Input on, Steam handles that controller as before, its own
remapping included.

With two or more controllers connected, either one can be picked up at any time, whether Steam Input is on or off
for either of them. One controller alone behaves exactly as before.

With the part on, every connected controller drives Vince at the same time, with no priority between them; there is
no player 2. Rumble follows the game's own *Vibrate* setting, which now starts on. If you played before installing
this version, the game keeps your saved setting: turn *Vibrate* on in the game's options if you want rumble.

### If Windows blocks the installer

- **"Windows protected your PC":** click **More info**, then **Run anyway**.
- **No such button (Smart App Control):** right-click the zip, open *Properties*, tick **Unblock**, click OK, and unzip again.

The installer is a plain-text PowerShell script you can read. It needs no administrator rights, never goes online,
never writes to the registry, and only writes inside the game folder. It reads one registry value, where Steam is
installed, and Steam's list of game libraries, to find the game.

`Install.cmd` starts PowerShell with `-ExecutionPolicy Bypass` because Windows' default policy refuses an unsigned
script unzipped from a download. It applies to that one PowerShell window only and changes no Windows setting.

---

## Change, check or uninstall

Run `Install.cmd` again. Its first lines show what is installed, then:

- `C`: change options (only files that differ are rewritten)
- `U`: uninstall (every original file comes back byte for byte)
- `Q`: quit

---

## Settings

`VinceAIO.ini`, next to `Vince.exe`, is read when the game starts. Every line is explained inside. The main settings:

| Setting | Default | Effect |
| --- | --- | --- |
| `[VinceFix] FrameCap` | `60` | Frame cap. `0` turns it off. It steps aside on its own while a driver or RTSS cap is active. |
| `[VinceAudio] MasterVolume` | `0.5` | Overall volume, from `0` to `1`. `1.0` is the original game volume. |
| `[VinceSteam] enabled` | on | Heat shimmer. Set to `0` to turn it off. |
| `[VinceHud] HudLayout` | `centred` | HUD on wide screens: `centred` (the 16:9 middle), `edges` (corner HUD at the screen edges) or `wide` (edges, plus the pause and help panels). |
| `[VinceHud] HudMargin` | `0` | With `edges` or `wide`: pixels the HUD keeps in from the screen edges, `0` to `960`. The HUD layout and HUD margin rows on the options' Interface page change and save both (the rows step the margin by 20 up to 400). |
| `[VinceFocus] PauseWhenUnfocused` | `1` | `1` pauses the game when its window loses focus (as the original game); `0` keeps it running. The Interface page's Pause when unfocused row changes and saves it. |

Several parts of the patch read this one file, each in its own way. If you edit it by hand, keep to these rules and
every part reads it the same:

- One setting per line, as `Name=value`, under its `[Section]` line.
- Numbers only where the file shows a number (`enabled=1`, not `enabled=on`); `HudLayout` takes one of its words.
- Nothing after the value: put a comment on its own line, starting with `;`.
- Save it as ANSI or UTF-8 (Notepad's default), not as Unicode (UTF-16), and keep it short (under 4 KB; it ships at
  under 2 KB).

Your edits are kept when you change options or reinstall. An edited `VinceAIO.ini` stays in place after uninstall.
On an upgrade, a `VinceAIO.ini` you never edited is replaced by the new version's; an edited one is kept, and the
installer lists the new lines it lacks so you can add them.

---

## What it changes

The patch replaces `Vince.exe` and some game data files, and adds `X3DAudio1_7.dll`, `d3d11.dll`, `VinceAIO.ini` and
`config/bumpercarbumpoff.tdf`. The `controller` part adds `xinput9_1_0.dll`, `SDL3.dll` and the PlayStation button
sheets in `vincedata/media/ps`.

While the game runs, the patch writes its log files next to `Vince.exe`: `VinceFix.log` and `VinceWater.log` (each
kept under 1 MiB), `VinceAudio.log` (under 4 MiB) and `VinceSteam.log` (a few lines each time the game starts). The
`controller` part writes `vince_controller.log` only if you set `Log=1` in a `vince_controller.ini` of your own.
Uninstall leaves the log files in place; delete them by hand if you like.

The originals are saved in `VinceAIO.backup`, with a record in `VinceAIO.receipt.json`. **Leave both alone**, because
uninstall needs them. Every file is checked before and after it is written.

- If the installer is interrupted, run it again to finish (`I`) or roll back (`U`).
- After Steam's *Verify integrity of game files*, run `I` again with the same answers to repair the install.

### Upgrading from earlier patches

It upgrades over **VinceFix 1.3**, **VinceAudio 1.1.0 and 1.3.0**, **VinceWaterFix v7.10 and 0.7.10.2-experimental**,
and the `VinceSteam.ini` from VinceSteam AIO v7. There is no need to remove them first. Their settings carry over into
`VinceAIO.ini`, and uninstall restores the earlier release.

---

## Troubleshooting

If the installer refuses, it names the file and changes nothing. Common causes:

| Problem | Fix |
| --- | --- |
| The game is running | Close it. |
| The patch was unzipped into the game folder | Unzip it into a folder of its own and run `Install.cmd` there. Then delete `patch`, `licences`, `Install.cmd`, `README.md` and `CHANGELOG.md` from the game folder. |
| An older VinceFix (1.0 to 1.2) or another mod's file is present | Delete the named file (and its `.ini`), or uninstall that mod, then run again. |
| Different game version, or a file changed by another mod | In Steam, use *Verify integrity of game files*, then run again. |

---

## If the game crashes

After a crash the game leaves a file named `vince_…_crash_<date>.mdmp` in the game folder, beside `Vince.exe`. The
patch keeps the newest three of these files and removes older ones the next time the game starts.

For a bug report, send the newest one together with `VinceFix.log`. A dump may hold file paths from your PC, your
Windows user name among them, so think about who you send it to.

If no dump appeared, open Windows *Event Viewer* > *Windows Logs* > *Application* and look for source
`Application Error`, Event ID 1000: it holds the crash line.

Uninstalling the patch leaves the dumps in place (they are the game's own files); delete them by hand if you like.

---

## Command line

Run these from the zip folder:

```bash
Install.cmd status
Install.cmd install -Options firebug,retexture,mausoleumfog
Install.cmd change -Options voodoopowerfix
Install.cmd uninstall
```

- Use `-Options none` to install with no optional parts.
- Add `-GameDir "<game folder>"` to name the game folder yourself; `Install.cmd -GameDir "<game folder>"` also skips
  the menu's game-folder question.
- Exit codes: `0` done, `1` refused, `2` bad input.

---

## Credits and licence

- Vince retexture, Janice cutscene pupil fix, the ultrawide fix with its particle shape fix, the live aspect fix, the
  full-screen fill fix, the level camera field of view fix, the bumper car shadow fix, the Evil Vince depth fix and
  the cutscene near plane fix, the Resolution option, Crawdad Jimmy's RC controller, the controller patch and the
  PlayStation button sheets by **[Chameleon2606](https://www.nexusmods.com/voodoovinceremastered/mods/7)**, all
  included with his permission, under the MIT licence; he also found the spot in the game that *Pause when unfocused*
  switches. The PlayStation button symbols on those sheets are Sony's art, shipped as they are and not under the MIT
  licence.
- SDL3 (Simple DirectMedia Layer, by Sam Lantinga), used by the controller part: zlib licence.
- MinHook (Tsuda Kageyu) and the Hacker Disassembler Engine (Vyacheslav Patkov), used by `d3d11.dll`: 2-clause BSD
  licence.
- The patch is MIT-licensed (Gmooof2; Chameleon2606's parts MIT with his permission), except the PlayStation button
  symbols and the game's own files. See [LICENSE](LICENSE).
- A few small values were read from the original Xbox prototype of the game; they belong with the game to its owners
  (see the notices).
- Third-party parts and their licences are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Full licence
  texts are in the `licences` folder.
- Changes are listed in [CHANGELOG.md](CHANGELOG.md).

*Not affiliated with the game's developer or publisher.*
