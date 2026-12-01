<img width="1920" height="1080" alt="674037262-bb2d0131-daf7-401c-ad75-d86fe0b4eaf9" src="https://github.com/user-attachments/assets/5168e260-1958-451e-9249-8d5a9427a0ed" />

# Voodoo Vince Remastered: Community Patch

A patch for the Steam version of **Voodoo Vince Remastered** (1.14.2.0, Windows 10 or 11) that brings together
community fixes for performance, sound, crashes, graphics, ultrawide screens and controllers.

**To install, download the release zip** from [Nexus Mods](https://www.nexusmods.com/voodoovinceremastered/mods/9)
or this repository's [Releases](../../releases) page, unzip it into its own folder and run `Install.cmd`. GitHub's
**Code > Download ZIP** is the source code and cannot install the patch. Running `Install.cmd` again changes the
optional parts or uninstalls the patch, putting every original file back.

## What it changes from the unpatched game

In brackets: whether you can turn it off. "Always on" means only uninstalling removes it.

### Performance
- The game runs at your real resolution when Windows display scaling is above 100 %. (Always on.)
- The game's threads are no longer pinned to the first CPU cores, so background programs such as Discord or OBS
  cause less stutter. (Always on.)
- Frames are capped at 60 with steadier pacing; some physics, like the boat race obstacles, breaks above 60. (Off:
  `FrameCap=0` in `VinceAIO.ini`.)

### Sound
- No more stutters from the game asking Windows about the audio device dozens of times a minute. (Always on.)
- Sound keeps playing when you change the audio device. (Always on.)
- The power icon pickup sound plays every time. (Always on.)
- The volume starts at half. (Adjustable: `MasterVolume` in `VinceAIO.ini`, `1.0` is the original volume.)
- The loud Kosmobot fan and the Land o' Rides cat noises are quieter. (Always on.)

### Crashes and cutscenes
- No crash when skipping the end of the Janice boss fight cutscene. (Always on.)
- Charmaine's cut third line in Main Tunnel is back. (Always on.)
- Vince's eyes move again in the first Janice cutscene. (Always on.)
- Vince walks out of warps again. (Always on.)
- Crawdad Jimmy holds his RC controller again after the fanboat race. (Always on.)
- Crash dumps the game leaves in its folder no longer pile up: the newest three are kept. (Always on.)

### Graphics
- A Resolution row in the video options picks the screen size; Fullscreen is exclusive at that size. (Always on.)
- The restored water look, and the puddle in Main Tunnel. (Always on.)
- Crypt City lights glow and the urns reflect properly. (Always on.)
- Heat shimmer over steam and fire is visible. (Off: `[VinceSteam] enabled=0` in `VinceAIO.ini`.)
- Smoke in Kosmo's cabin after hitting the barriers, and the fog at the Crypt City gate, are fixed. (Always on.)
- The bog's lighting is fixed. (Always on.)
- The bumper car pit has thicker fog (twice the game's own) and the prototype's obstacle animations; its posts no
  longer glow cyan. (Always on.)
- Vince's shadow no longer shows under his bumper car. (Always on.)
- Bone Goliath's lightning no longer makes the HUD icons flash at high resolutions. (Always on.)
- The butler ghost's field of view is fixed, and the Zombie Guidance Counselor's ball looks as on the Xbox. (Always
  on.)
- Evil Vince is no longer cut off when he lies defeated, and he shows in the House o' Mirrors mirror during his
  fight. (Always on.)
- Close surfaces such as Vince's pupils no longer flicker in cutscenes. (Always on.)
- Cameras placed in levels, like the harp puzzle's, keep the original Xbox framing. (Always on.)
- Particles are no longer stretched. (Always on.)
- A Vince texture closer to the original Xbox Vince. (Optional at install: `retexture`.)
- New materials for the power icon, power skull and beads, and for the firebug's shell. (Optional at install:
  `voodoopowerfix`, `firebug`.)
- A low green haze in the Gwistlethorpe mausoleum, and training signs that fade smoothly. (Optional at install:
  `mausoleumfog`.)

### Ultrawide
- 21:9 and 32:9 screens are filled, without black bars. (Always on.)
- The HUD and menus stay 16:9 in the middle; the HUD can move out to the screen edges. (A setting: the HUD layout
  and HUD margin rows on the options' Interface page.)
- The picture keeps its shape at once when you change the resolution, display mode or window size. (Always on.)
- Full-screen fades and the pause dim cover the whole screen. (Always on.)

### Controllers
- PlayStation, Nintendo and other controllers work in the game, and the button pictures follow the controller you
  used last (PlayStation or Xbox). (Optional at install: `controller`, on unless you answer `n`.)
- The game's *Vibrate* setting starts on. (A setting: turn it off in the game's options.)

## New in 3.0.0

2.1.0 was never published on Nexus: coming from 2.0.0, its changes are new to you too (see the changelog).

- New optional part `controller`: PlayStation, Nintendo and other controllers through SDL3, by Chameleon2606.
- With several controllers connected, each one takes over at its next clear input; there is no player 2.
- The game's *Vibrate* setting starts on; a game that already saved its settings keeps them.
- Old crash dumps are removed at start; the newest three are kept.
- Fullscreen at a lower resolution with the screen's shape fills the screen after alt-tab or a restart.
- Evil Vince shows in the House o' Mirrors mirror during his fight.
- The bumper car pit posts no longer glow cyan at their tops.
- 281 lights meant to fade gently with distance light characters and objects as on the original Xbox.
- The heat haze over Main Street's gas pipes and rocket flames is visible, and pauses with the game.
- The restored water shows with its surface layer however you reach a level.
- The gas puddle on Main Street shows its reflection again.
- Surround sound (5.1 and 7.1) works again; 2.0.0 had forced stereo.
- The black doorway beside some warps no longer covers the gate in front of it.
- In Crypt City the gate bars, the harp and the lantern glass are no longer washed out by the purple haze.
- In the Gwistlethorpe mausoleum the urn searchlights leave no yellow disc on the mist, and the urn mirrors keep
  their frost.
- With the All-Seeing Eye in use, Crypt City lamp glows no longer show through walls.
- The mausoleum's lantern glass is no longer see-through.
- The bumper cars pit fog is lighter than in 2.0.0.
- The Frame cap row in the options follows a `FrameCap` change made while the game runs.
- With *Pause when unfocused* off, the frame cap also holds while the game is in the background.
- After Steam's *Verify integrity of game files*, the patch steps aside and its log says to run the installer again.
- The logs are kept to a size limit.
- Both DLLs carry version information.
- Installer: an interrupted install finishes or rolls back on the next run.
- Installer: it shows the game folder it found and asks to use it, type another or browse.
- Installer: an upgrade replaces a `VinceAIO.ini` you never edited; an edited one is kept.
- Installer: after Steam's *Verify integrity*, its status says the patch is inactive.
- Installer: a zip unpacked into the game folder is refused, with what to do instead.
- Installer: uninstall names the log files it leaves behind.
- The zip is tidier: `Install.cmd`, `README.md` and `CHANGELOG.md` at the top.

## More

- [Full install guide, options, settings and credits](aio/dist/README.md): the README shipped in the release zip.
- [Changes](CHANGELOG.md) · [Building from source](BUILDING.md) · [Licence](LICENSE) ·
  [Third-party notices](THIRD_PARTY_NOTICES.md)

*Not affiliated with the game's developer or publisher.*
