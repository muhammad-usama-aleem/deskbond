# omen-lights

**Only for board 8BAB** (`cat /sys/class/dmi/id/board_name`). On any other board it refuses to load.

The four keyboard light zones of the HP OMEN 16-wf0xxx (board 8BAB) on Linux, and nothing else. Hotkeys,
fans and performance modes stay with the kernel's own `hp_wmi`.

- The firmware ignores being told to switch the light on or off, so only the light key (Fn+F4) does that.
- `driver/`: the kernel module. `try.sh` tries it without installing, `install.sh` / `uninstall.sh` (with sudo).
- `vmtest/`: tests it in virtual machines against pretend firmwares. Needs `iasl` and a kernel image unpacked in
  `vmtest/x/`; then `build_firmware.sh` and `run.sh`.
- Colours and effects: Deskflow → Extras → Keyboard lights, and the Island's Lights tab (`hub/lights.py`).

If the laptop ever doesn't start because of it: in the boot menu (hold Shift or tap Esc), press `e`, add
`modprobe.blacklist=omen_lights` to the line that begins with `linux`, press Ctrl+X, then run `uninstall.sh`.
