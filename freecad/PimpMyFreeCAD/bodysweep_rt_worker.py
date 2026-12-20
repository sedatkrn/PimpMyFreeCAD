# Worker for the experimental ray-traced sweep: run with FreeCAD's own freecadcmd so a long OCC call cannot freeze the GUI.
# usage: freecadcmd bodysweep_rt_worker.py <workdir>   (reads in.json, tool.brep, path.brep; writes out.brep / out.json)
import importlib.util
import json
import os
import sys
import traceback

import FreeCAD as App  # noqa: F401  (FreeCAD must be initialised before Part)
import Part


def _load_raytraced():
    """bodysweep_raytraced'i bu dosyanin yanindan yukle (sys.path'e dokunmadan; modulun paket ici bagimliligi yok)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bodysweep_raytraced.py")
    spec = importlib.util.spec_from_file_location("pimpmyfreecad_bodysweep_raytraced_worker", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


work = os.environ.get("PDA_RT_WORK") or sys.argv[-1]
res = {"ok": False, "error": "", "warnings": []}
try:
    rbs = _load_raytraced()
    with open(os.path.join(work, "in.json"), encoding="utf-8") as f:
        prm = json.load(f)
    if not rbs.HAVE_SHAPELY:
        raise RuntimeError("shapely is required for the Raytraced method")
    tool = Part.read(os.path.join(work, "tool.brep"))
    path = Part.read(os.path.join(work, "path.brep"))
    sol, info = rbs.build(tool, path, twist_deg=prm["twist_deg"], mode=prm["mode"], method="fast")
    sol.exportBrep(os.path.join(work, "out.brep"))
    res.update(ok=True, warnings=info.get("warnings", []), method=info.get("method"))
except Exception as ex:
    if ex.__class__.__name__ == "BodySweepError":
        res["error"] = str(ex)
        res["code"] = "outside_limits"
    else:
        res["error"] = "Body Sweep (experimental): %s" % ex
    res["trace"] = traceback.format_exc()[-1500:]
with open(os.path.join(work, "out.json"), "w", encoding="utf-8") as f:
    json.dump(res, f)
