# -*- coding: utf-8 -*-
"""Checks the translation files (plain Python, no FreeCAD):  python3 tests/check_translations.py

For every resources/translations/PimpMyFreeCAD_<lang>.ts: every message is translated (no unfinished or empty ones),
placeholders such as %s, %d and %.3f appear in the same order as in the English text, a trailing line break is kept,
and the compiled .qm file exists. Exits with 1 on a problem.
"""
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "freecad", "PimpMyFreeCAD", "resources", "translations")
PLACEHOLDER = re.compile(r"%(?:\.\d+)?[sdfi]")

problems = 0
files = sorted(glob.glob(os.path.join(FOLDER, "PimpMyFreeCAD_*.ts")))
if not files:
    print("no translation files in", FOLDER)
    sys.exit(1)
for ts in files:
    name = os.path.basename(ts)
    errors = []
    root = ET.parse(ts).getroot()
    count = 0
    for ctx in root.iter("context"):
        cname = ctx.findtext("name")
        for m in ctx.iter("message"):
            count += 1
            src = m.findtext("source") or ""
            tr = m.find("translation")
            text = (tr.text or "") if tr is not None else ""
            where = "%s: %r" % (cname, src[:60])
            if tr is None or tr.get("type") in ("unfinished", "vanished", "obsolete") or not text.strip():
                errors.append("not translated  " + where)
                continue
            if PLACEHOLDER.findall(src) != PLACEHOLDER.findall(text):
                errors.append("placeholders %s -> %s  %s" % (PLACEHOLDER.findall(src), PLACEHOLDER.findall(text), where))
            if src.endswith("\n") != text.endswith("\n"):
                errors.append("trailing line break  " + where)
    if not os.path.exists(ts[:-3] + ".qm"):
        errors.append("missing compiled file " + os.path.basename(ts[:-3] + ".qm"))
    print("%-28s %4d messages  %s" % (name, count, "ok" if not errors else "%d problem(s)" % len(errors)))
    for e in errors:
        print("    " + e)
    problems += len(errors)
sys.exit(1 if problems else 0)
