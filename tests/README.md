# Tests

```sh
tests/run_all.sh /tmp/results unit       # about 15 seconds, no desktop needed
tests/run_all.sh /tmp/results            # everything, about 12 minutes
tests/run_all.sh /tmp/results pill widgets     # only some desktop suites
```

The desktop suites start a real GNOME Shell on a hidden screen (Xvfb), with its own home folder and message
buses: `sudo apt install xvfb xdotool xclip x11-utils`. They run one after another, because each needs many file
watchers. Names, city and other laptop come from `tests/config.json`, never from your own settings.

Some checks need other people's add-ons, unpacked as `tests/addons/blur-my-shell`, `x11gestures`, `magic-lamp` and
`wobbly` (with their schemas compiled: `glib-compile-schemas schemas/`).

`suite_window.py`, `suite_tray.py` and `suite_colours.py` also need our Deskflow build in
`~/.cache/deskflow-build`; run them on their own. `deskflow/reconnect-test/` holds the test for the hang after sleep.
