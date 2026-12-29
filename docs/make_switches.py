#!/usr/bin/python3
"""Writes switches.md from the hub's own list, so the two can't differ. Run it after changing CATALOG."""
import os, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp()
os.environ.update(DESKBOND_CONFIG=f"{W}/none", EXTRAS_LIGHTS=W); sys.dont_write_bytecode = True
path = f"{HERE}/../hub/extras.py"; sys.argv = ["extras.py"]; x = types.ModuleType("extras"); x.__file__ = path
exec(compile(open(path, encoding="utf-8").read(), path, "exec"), x.__dict__)
x.CFG.update(here="Desktop", peer="Laptop")
out = ["# The switches", "", "Made by `docs/make_switches.py`. The first column has the names used in `extras.json`.",
       "(Here the two laptops are called Desktop and Laptop.) `true` or `false`, one of the choices, or for `captions` one per laptop: `{\"here\": true, \"peer\": false}`.", ""]
for section in x.build_catalog()["sections"]:
    out += [f"## {section['title']}", "", "| Name | Switch | At first | What it does |", "|---|---|---|---|"]
    for r in section["rows"]:
        first = r.get("default"); first = "locked" if r.get("locked") else "off" if not first or isinstance(first, dict) else "on" if first is True else f"`{first}`"
        choices = " Choices: " + ", ".join(f"`{c['value']}`" for c in r["choices"]) + "." if r.get("choices") else ""
        out.append(f"| `{r['key']}` | {r['label']} | {first} | {r.get('help', '')} {r.get('locked', '')}{choices} |".replace("  ", " "))
    out.append("")
open(f"{HERE}/switches.md", "w", encoding="utf-8").write("\n".join(out))
