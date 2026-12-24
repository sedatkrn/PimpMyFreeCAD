# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, Exact method: joining the tube and its end pieces. Copyright (c) 2026 Sedat Kuran - MIT License
"""The one boolean the Exact method still needs, for tools whose ends cannot be built into the sides. On some shapes OCC never
comes back from it and cannot be interrupted, so it runs in a freecadcmd of its own, which can be stopped.

As a script (environment variable PMF_FUSE_WORK: folder with sol.brep, p0.brep ... and in.json) it writes out.brep."""
import json
import os

import FreeCAD as App  # noqa: F401  (FreeCAD must be initialised before Part)
import Part


def glue(sol, pieces, fuzzy, log=None):
    """One solid, or None. A fuzzy fuse sometimes gives an invalid shape without a word: the result is checked and other
    fuzzy values are tried."""
    want = sol.Volume + sum(q.Volume for q in pieces)
    for fz in (fuzzy, 0.01, 1e-3, 0.0):
        try:
            r = sol.fuse(pieces, fz) if fz > 0 else sol.fuse(pieces)
            try:
                r = r.removeSplitter()
            except Exception:
                pass
            if r.Solids and len(r.Solids) == 1:
                r = r.Solids[0]
        except Exception:
            continue
        if r.isValid() and r.Solids and 0.9 * sol.Volume <= r.Volume <= 1.001 * want:
            return r
        if log:
            log("uc parcalari birlesimi gecersiz (fuzzy %s), yeniden deneniyor" % fz)
    return None


def glue_apart(exe, sol, pieces, fuzzy, cancelled=lambda: False, timeout=120.0, log=None):
    """glue() in a process of its own: a solid, or None after the time limit or when asked to stop."""
    import shutil
    import subprocess  # nosec B404  (FreeCAD's own freecadcmd on this file, argument list, no shell)
    import tempfile
    import time
    work = tempfile.mkdtemp(prefix="pmf_fuse_")
    try:
        sol.exportBrep(os.path.join(work, "sol.brep"))
        for i, q in enumerate(pieces):
            q.exportBrep(os.path.join(work, "p%d.brep" % i))
        with open(os.path.join(work, "in.json"), "w", encoding="utf-8") as f:
            json.dump({"n": len(pieces), "fuzzy": fuzzy}, f)
        proc = subprocess.Popen([exe, os.path.abspath(__file__)], env=dict(os.environ, PMF_FUSE_WORK=work),  # nosec B603
                                cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.time()
        while proc.poll() is None:
            if cancelled() or time.time() - t0 > timeout:
                proc.kill()
                proc.wait()
                if log:
                    log("uc parcalari birlesimi durduruldu (%d s)" % (time.time() - t0))
                return None
            time.sleep(0.1)
        out = os.path.join(work, "out.brep")
        if not os.path.exists(out):
            return None
        r = Part.read(out)
        return r.Solids[0] if len(r.Solids) == 1 else r
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _main(work):
    with open(os.path.join(work, "in.json"), encoding="utf-8") as f:
        p = json.load(f)
    sol = Part.read(os.path.join(work, "sol.brep")).Solids[0]
    r = glue(sol, [Part.read(os.path.join(work, "p%d.brep" % i)) for i in range(p["n"])], p["fuzzy"])
    if r is not None:
        r.exportBrep(os.path.join(work, "out.tmp"))
        os.replace(os.path.join(work, "out.tmp"), os.path.join(work, "out.brep"))


if os.environ.get("PMF_FUSE_WORK"):
    _main(os.environ["PMF_FUSE_WORK"])
