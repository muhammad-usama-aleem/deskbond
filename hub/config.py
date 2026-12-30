"""config.py - Deskbond's one settings file, ~/.config/deskbond/config.json (see config.example.json).

Every part reads it when it starts. Whatever is missing or makes no sense falls back to DEFAULTS, one
setting at a time, so a typo in one line never stops the rest."""
import json
import os
import socket
import sys

# The DESKBOND_CONFIG variable is only for tests.
PATH = os.environ.get("DESKBOND_CONFIG") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "deskbond", "config.json")
DEFAULTS = {
    "here": socket.gethostname(),  # what this laptop is called on screen
    "peer": "Other laptop",
    "ssh_host": "",  # how `ssh` reaches the other laptop; empty on the laptop that is reached
    "peer_side": "left",
    "city": "", "latitude": None, "longitude": None,  # for the weather and sunrise; empty: no weather
    "hindi_as_urdu": False,  # captions: write speech heard as Hindi in Urdu script
    "peer_codec": "vp8", "peer_fps": 24, "show_fps": 30, "extend_fps": 30,  # second-screen
    "disabled": ["extend", "show"],  # second-screen modes that stay off
}
SIDES = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}


def _number(low, high):
    return lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high


def _text(v):
    return isinstance(v, str) and 0 < len(v.strip()) <= 60 and v.isprintable()


VALID = {
    "here": _text, "peer": _text, "city": _text,
    # Never something ssh would take for an option.
    "ssh_host": lambda v: _text(v) and not v.startswith("-") and not any(c.isspace() for c in v),
    "peer_side": lambda v: isinstance(v, str) and v in SIDES,
    "latitude": _number(-90, 90), "longitude": _number(-180, 180),
    "hindi_as_urdu": lambda v: isinstance(v, bool),
    "peer_codec": lambda v: v in ("vp8", "h264"),
    "peer_fps": _number(1, 60), "show_fps": _number(1, 60), "extend_fps": _number(1, 60),
    "disabled": lambda v: isinstance(v, list) and all(m in ("view", "show", "extend") for m in v),
}


def load(path=None):
    path = path or PATH
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
    except FileNotFoundError:
        saved = {}
    except (OSError, ValueError) as e:
        print(f"deskbond: can't read {path}, using the defaults: {e}", file=sys.stderr)
        saved = {}
    if not isinstance(saved, dict):
        print(f"deskbond: {path} isn't an object, using the defaults", file=sys.stderr)
        saved = {}
    cfg = dict(DEFAULTS)
    for key, value in saved.items():
        if key not in VALID or value in ("", None):
            continue  # unknown, or left empty on purpose
        if VALID[key](value):
            cfg[key] = value.strip() if isinstance(value, str) else value
        else:
            print(f"deskbond: {key} in {path} makes no sense, using the default", file=sys.stderr)
    if cfg["latitude"] is None or cfg["longitude"] is None:
        cfg["latitude"] = cfg["longitude"] = None  # half a position is none
    return cfg


def layout_side(path=None):
    """The side the other laptop is on in Deskbond's window (Deskflow.conf), or None if that doesn't say: not two
    computers, not next to each other, or arranged elsewhere. It wins over `peer_side`, which install.sh asked for."""
    path = path or os.path.expanduser("~/.var/app/org.deskflow.deskflow/config/Deskflow/Deskflow.conf")
    group, values = "", {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    group = line.strip("[]")
                elif "=" in line:
                    key, value = line.split("=", 1)
                    values[f"{group}/{key}"] = value.strip().strip('"')
        columns = int(values.get("server/gridWidth", 5))
        spots = {value: divmod(int(key.split("\\")[1]) - 1, columns) for key, value in values.items()
                 if key.startswith("internalConfig/screens\\") and key.endswith("\\name") and value}
    except (OSError, ValueError, IndexError, ZeroDivisionError):
        return None
    here = spots.pop(values.get("core/computerName", socket.gethostname()), None)
    if here is None or len(spots) != 1 or values.get("server/externalConfig") == "true":
        return None
    (row, column), = spots.values()
    return {(0, -1): "left", (0, 1): "right", (-1, 0): "top", (1, 0): "bottom"}.get((row - here[0], column - here[1]))


def ssh(cfg, alive=15):
    """The ssh command up to the host, or None on the laptop that doesn't reach out."""
    if not cfg["ssh_host"]:
        return None
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", f"ServerAliveInterval={alive}",
            "-o", "ServerAliveCountMax=3", cfg["ssh_host"]]


def fill(text, cfg):
    """{here} and {peer} in a text, as this laptop's and the other one's names."""
    return text.replace("{here}", cfg["here"]).replace("{peer}", cfg["peer"])


if __name__ == "__main__":  # for shell scripts: config.py NAME prints that setting
    if sys.argv[1:2] and sys.argv[1] in DEFAULTS:
        print(load()[sys.argv[1]])
    else:
        sys.exit("usage: config.py " + "|".join(DEFAULTS))
