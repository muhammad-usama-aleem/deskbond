# Deskbond

Two laptops, one desk, on Ubuntu.

[Deskflow](https://github.com/deskflow/deskflow) already lets one mouse and keyboard cross between computers.
Deskbond adds what was still missing around it: files and pictures on the clipboard, dragging files over the
screen edge, the other laptop's screen in a window, live captions, and a set of optional touches for the GNOME
desktop. Every part has its own switch, and everything that changes how your desktop looks starts **off**.

![The Island, open on its Laptops tab](docs/images/island.png)

> **Status:** built for one pair of laptops, then cleaned up so others can use it. Expect rough edges, and please
> open an issue when you find one. Not affiliated with Deskflow, GNOME, HP or Apple.

## What's in it

| Part | What it does |
|---|---|
| **Clipboard and files** (`clipsync/`) | Copy text, pictures, files or folders on one laptop and paste them on the other. Drag files across the screen edge. A small panel shows progress. Password-manager copies are never sent. |
| **Second screen** (`second-screen/`) | See and control the other laptop's screen in a window. |
| **The Deskbond service** (`hub/`) | Runs behind it all, and does what you switch in Deskbond's window. Restarts Deskflow if it hangs, and lets go of keys that got stuck on the other laptop. |
| **Island** | A live pill in the top bar: music, volume, timer, charger. Point at it for a calendar, media, laptops, file shelf, timer, health, clipboard, notes and phone. |
| **Spotlight** | <kbd>Super</kbd>+<kbd>Space</kbd> searches apps, files, settings and sums, using GNOME's own search. |
| **Desktop widgets** | Clock, calendar, weather and batteries on the wallpaper. |
| **Desktop colours** | Dark, light or automatic, an accent colour, frosted glass. |
| **Screen and look** | Fastest refresh rate on the charger, day and night wallpaper, clipboard history on <kbd>Super</kbd>+<kbd>V</kbd>, touchpad gestures. |
| **Live captions** | Subtitles for whatever either laptop plays, optionally translated to English. Runs on your own NVIDIA card; sound is never saved or sent out. |
| **Phone** (`phone/`) | Calls, messages and screen of an Android phone, over adb. |
| **Keyboard lights** (`lights-driver/`) | Colours and effects for the HP OMEN 16-wf0xxx keyboard (board 8BAB only). |
| **Deskflow patches** (`deskflow/`) | Deskbond's window and tray menu, dragging across the edge, and a fix for a hang after sleep. |

![Deskbond's window](docs/images/window.png)

![Desktop widgets](docs/images/widgets.png)

![Spotlight doing a sum](docs/images/spotlight.png)

All switches, with what each one does: [docs/switches.md](docs/switches.md).

## What you need

- **Ubuntu 24.04 with GNOME 46, on X11** ("Ubuntu on Xorg" on the login screen), on the laptop with the mouse and
  keyboard. Wayland and other GNOME versions don't work yet.
- The other laptop: Ubuntu on X11, reachable with `ssh` **using a key** (no password question).
- [Deskflow from Flathub](https://flathub.org/apps/org.deskflow.deskflow) on both.

You can also use the desktop parts on a single laptop: leave the ssh host empty.

## Install

```sh
git clone https://github.com/muhammad-usama-aleem/deskbond.git
cd deskbond
./install.sh            # asks a few questions; installs on both laptops
```

Then press <kbd>Alt</kbd>+<kbd>F2</kbd>, type `r` and press <kbd>Enter</kbd>, so GNOME finds the add-ons.

`install.sh` needs no root. If a package is missing it tells you the `apt` command and stops. Run it again to
update; your settings are kept. `./install.sh --help` lists its options, such as `--captions` and `--phone`.

**Deskbond's window**, with mouse and keyboard sharing and all the switches, is our build of Deskflow. It keeps Deskflow's settings and app ID, and takes a while to compile (4 jobs at a time, as more ran a 16 GB laptop out of memory):

```sh
flatpak install --user flathub org.flatpak.Builder org.kde.Sdk//6.11
deskflow/build.sh --install
```

Without it everything still works, but you switch parts by editing
`~/.var/app/org.deskflow.deskflow/config/Deskflow/extras.json`, for example `{"island": true}`.

**Keyboard lights** need a kernel driver: read [lights-driver/README.md](lights-driver/README.md) first.

### Add-ons by others

Some switches use other people's GNOME add-ons, which you install yourself:
[Blur my Shell](https://github.com/aunetx/blur-my-shell) (frosted glass),
[Rounded Window Corners Reborn](https://github.com/flexagoon/rounded-window-corners),
[X11 Gestures](https://github.com/JoseExposito/gnome-shell-extension-x11gestures) with
[Touchégg](https://github.com/JoseExposito/touchegg) (touchpad gestures), and hermes83's
[magic lamp](https://github.com/hermes83/compiz-alike-magic-lamp-effect) and
[wobbly windows](https://github.com/hermes83/compiz-windows-effect).
The phone's battery and files use [GSConnect](https://github.com/GSConnect/gnome-shell-extension-gsconnect);
its screen uses [scrcpy](https://github.com/Genymobile/scrcpy).

## Settings

`~/.config/deskbond/config.json` on each laptop (see [config.example.json](config.example.json)):

| Setting | Meaning |
|---|---|
| `here`, `peer` | What the two laptops are called on screen. |
| `ssh_host` | How `ssh` reaches the other laptop. Only on the laptop with the mouse and keyboard. |
| `peer_side` | Which edge leads to it: `left`, `right`, `top` or `bottom`. Used only until the computers are arranged in Deskbond's window; then that counts. |
| `city`, `latitude`, `longitude` | For the weather, sunrise and sunset. Empty: no weather, and day is 06:00 to 18:00. |
| `hindi_as_urdu` | Captions: write speech heard as Hindi in Urdu script. |

After a change: `systemctl --user restart deskbond deskbond-clipsync`.

If the other laptop's address keeps changing, `bin/find-peer` finds it through the Deskflow connection; the top of
that file shows the lines for `~/.ssh/config`.

"Unstick keys by itself" watches Deskflow's log. In Deskflow, switch on logging to a file, with the path
`/run/user/1000/app/org.deskflow.deskflow/deskflow.log` (`id -u` prints your number, if it isn't 1000).

## Privacy

- Between the laptops everything goes over your own ssh connection.
- With a city set and the weather widget on, its position goes to [Open-Meteo](https://open-meteo.com/) every
  30 minutes. Nothing else leaves your computers, except downloads you start yourself.
- Clipboard contents, file names, notes and captions are never written to a log. The clipboard history lives in
  memory only.

## If something is wrong

```sh
journalctl --user -u deskbond -u deskbond-clipsync --since -10min
```

- **The cursor doesn't cross after sleep:** Deskflow 1.27.0 can hang when the other laptop vanished during sleep.
  `deskflow/reconnect-deadlock.patch` fixes it (Deskflow made the same fix after 1.27.0), and the watchdog
  restarts a Deskflow that got stuck.
- **"Not connected":** `ssh -o BatchMode=yes YOUR_HOST true` must work without asking anything.

## Uninstall

`./uninstall.sh` first switches everything off, so GNOME gets back the settings it had, and then removes the files.
`--other-laptop-too` cleans the other laptop as well.

## Tests

See [tests/README.md](tests/README.md). They run on hidden desktops and never touch your own.

## Licence

GPL-2.0-or-later (see [LICENSE](LICENSE)), except:

- `deskflow/*.patch`: GPL-2.0-only with Deskflow's OpenSSL exception, like Deskflow itself.
- `lights-driver/`: GPL-2.0-only. Its firmware calls follow the hp-wmi "multicolor LED support" patch posted to
  platform-driver-x86 and [OmenLinux/omen-rgb-keyboard](https://github.com/OmenLinux/omen-rgb-keyboard).
- `phone/wireplumber/`: MIT, from WirePlumber (see [LICENSES/MIT-wireplumber.txt](LICENSES/MIT-wireplumber.txt)).
