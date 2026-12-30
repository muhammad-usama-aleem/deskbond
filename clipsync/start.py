#!/usr/bin/python3
"""Starts clipsync as config.json says (deskbond-clipsync.service, on the laptop that reaches the other one)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub"))
import config  # noqa: E402


def command(cfg):
    """clipsync's command line. The other laptop is on `peer_side`, so drags leave there and arrive opposite."""
    here = [sys.executable, "-I", os.path.join(HERE, "clipsync.py"), "--drag-edge", cfg["peer_side"], "--deskflow-server"]
    there = f".local/share/deskbond/clipsync/run-remote.sh --drag-edge {config.SIDES[cfg['peer_side']]}"
    return here + ["--peer"] + config.ssh(cfg) + [there]


if __name__ == "__main__":
    settings = config.load()
    if not settings["ssh_host"]:
        sys.exit(f"clipsync: no ssh_host in {config.PATH}")
    settings["peer_side"] = config.layout_side() or settings["peer_side"]
    args = command(settings)
    os.execv(args[0], args)
