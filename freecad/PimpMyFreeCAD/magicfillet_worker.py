# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Magic Fillet: the calculation in a process of its own. Copyright (c) 2026 Sedat Kuran - MIT License
"""Some radii make OCCT crash or never come back. The fillet is therefore calculated in a freecadcmd that stays open and waits
for work: a crash or an endless loop ends that process, not FreeCAD. The step it happened in is then left out.

As a script (environment variable PMF_FILLET_WORK: folder for the shapes) it reads one JSON line per job from stdin and
answers with lines that start with MARK. Its messages for one job:
    way k       the k-th way of magicfillet.solve starts
    have        a valid result is saved, its strict check comes next (this check is what often hangs)
    done        finished; found: is there a result, strict: does it pass the strict check"""
import json
import os
import sys
import time

MARK = "@PMF "
START = 60.0                               # s: FreeCAD acilisi (yavas bilgisayar, cok eklenti)
WAY = 25.0                                 # s: tek bir yol
CHECK = 8.0                                # s: siki denetim; buyuk govdede yuz basina 0.04 s daha
TOTAL = 60.0                               # s: butun yollar birlikte
IDLE = 300.0                               # s: is gelmezse surec kapanir


# ------------------------------------------------------------------ FreeCAD tarafi
def _exe():
    base = os.path.dirname(sys.executable)
    for n in ("freecadcmd", "FreeCADCmd", "FreeCADCmd.exe", "freecadcmd.exe"):
        q = os.path.join(base, n)
        if os.path.exists(q):
            return q
    return None


class Client(object):
    """Hesap surecinin sahibi. Ayni anda tek is: start(), sonra bitene kadar poll() ya da wait()."""

    def __init__(self):
        self.proc = self.lines = self.work = None
        self.off = _exe() is None                          # surec acilamiyor: hesap FreeCAD'in icinde yapilir
        self.job = None

    # --- surec ---
    def _open(self):
        import atexit
        import queue
        import subprocess  # nosec B404  (FreeCAD's own freecadcmd on this file, argument list, no shell)
        import tempfile
        import threading
        if self.work is None:
            self.work = tempfile.mkdtemp(prefix="pmf_fillet_")
            atexit.register(self.close)
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}       # Windows: konsol penceresi acilmasin
        self.proc = subprocess.Popen([_exe(), os.path.abspath(__file__)], cwd=self.work,  # nosec B603
                                     env=dict(os.environ, PMF_FILLET_WORK=self.work, PYTHONIOENCODING="utf-8"),
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kw)
        self.lines = queue.Queue()
        self.sent = None                                   # surecin elindeki govde
        self.ready, self.since = False, time.monotonic()

        def pump(out, q):
            for raw in iter(out.readline, b""):
                i = raw.find(MARK.encode())
                if i >= 0:
                    try:
                        q.put(json.loads(raw[i + len(MARK):].decode("utf-8")))
                    except ValueError:
                        pass
            q.put(None)                                    # surec bitti
        threading.Thread(target=pump, args=(self.proc.stdout, self.lines), daemon=True).start()

    def warm(self):
        """Panel acilirken: ilk hesap surecin acilmasini beklemesin."""
        if not self.off and (self.proc is None or self.proc.poll() is not None):
            try:
                self._open()
            except Exception:
                self.off = True

    def kill(self):
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(5)
            except Exception:
                pass
            for f in (self.proc.stdin, self.proc.stdout):
                try:
                    f.close()
                except Exception:
                    pass
        self.proc = self.lines = None

    def close(self):
        import shutil
        self.kill()
        if self.work is not None:
            shutil.rmtree(self.work, ignore_errors=True)
            self.work = None

    # --- is ---
    def change(self, base, res, inner=None, hist=None):
        """magicfillet._change ayri surecte: (eklenen, alinan). Bitmezse None; surec yoksa "off"."""
        import Part
        if self.job is not None:
            self.kill()
        self.job = {"base": base, "skip": [], "t0": time.monotonic(), "trouble": False, "jobs": [], "res": res, "inner": inner, "hist": hist,
                    "check": CHECK + 0.04 * len(base.Faces)}
        self._send()
        got = self.wait()
        if got == "off" or got[0] is None:
            return "off" if got == "off" else None
        out = []
        for k in got[0]:
            x = Part.Shape()
            if k:
                x.importBinary(os.path.join(self.work, k))
            out.append(x if k else None)
        return out

    def start(self, base, jobs):
        """jobs: [(Chain, Law)]. Suren is varsa birakilir; surec onunla mesgulse kapatilip yenisi acilir."""
        if self.job is not None:
            self.kill()
        self.job = {"base": base, "skip": [], "t0": time.monotonic(), "trouble": False,
                    "check": CHECK + 0.04 * len(base.Faces),
                    "jobs": [{"items": [[int(i), bool(f)] for i, f, _s, _n in ch.items], "closed": bool(ch.closed),
                              "pts": [[float(s), float(r)] for s, r in law.pts], "radius": float(law.radius), "cut": ch.cut, "extend": bool(ch.extend), "stops": list(ch.stops)}
                             for ch, law in jobs]}
        self._send()

    def _send(self):
        j = self.job
        j.update(way=None, have=False, step=time.monotonic(), sent=False)
        self.warm()

    def _hand_over(self):
        """Surec hazir: govde (degistiyse) ve is gonderilir."""
        j = self.job
        if self.sent is None or not (self.sent.isSame(j["base"]) and self.sent.isEqual(j["base"])):
            j["base"].exportBinary(os.path.join(self.work, "base.bin"))
            self.sent = j["base"]
        if "res" in j:
            j["res"].exportBinary(os.path.join(self.work, "res.bin"))
        self.proc.stdin.write((json.dumps({"jobs": j["jobs"], "skip": j["skip"], "change": "res" in j, "inner": j.get("inner"),
                                          "hist": j.get("hist")}) + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        j.update(sent=True, step=time.monotonic())

    def poll(self):
        """Is suruyorsa None; bittiyse (sonuc, sorun mu cikti). sonuc: (sekil, gecmisi, siki denetim) ya da None; siki
        denetim: True / False, bitmediyse None. "off": surec hic acilamadi, hesap FreeCAD'in icinde yapilmali."""
        import queue
        j = self.job
        if j is None:
            return None
        if self.off:
            self.job = None
            return "off"
        dead = self.proc is None
        while not dead:
            try:
                m = self.lines.get_nowait()
            except queue.Empty:
                break
            if m is None:
                dead = True
                break
            j["step"] = time.monotonic()
            if m["say"] == "ready":
                self.ready = True
            elif m["say"] == "way":
                j["way"] = m["k"]
            elif m["say"] == "have":
                j["have"], j["fresh"] = True, True
            elif m["say"] == "done":
                self.job = None
                if "res" in j:
                    return m.get("parts"), False
                return (self._read(m["strict"]) if m["found"] else None), j["trouble"]
        now = time.monotonic()
        if not self.ready:
            if dead or now - self.since > START:           # acilirken kapandi ya da hic acilmadi
                self.kill()
                self.off, self.job = True, None
                return "off"
            return None
        if not dead and not j["sent"]:
            try:
                self._hand_over()
            except (OSError, ValueError):
                dead = True
        if not dead and now - j["step"] <= (j.get("check", CHECK) if j["have"] or "res" in j else WAY):
            return None
        # coktu ya da takildi: eldeki gecerli sonuc alinir, yoksa o yol atlanip bastan
        self.kill()
        if not j["sent"]:                                  # bosta beklerken kapanmis
            self._send()
            return None
        j["trouble"] = True
        if j["have"]:
            self.job = None
            return self._read(None), True
        if j["way"] is None or now - j["t0"] > TOTAL:
            self.job = None
            return None, True
        j["skip"].append(j["way"])
        self._send()
        return None

    def early(self):
        """Siki denetimi suren gecerli sonuc: her sonuc bir kez verilir, yoksa None."""
        j = self.job
        if j is None or not j.pop("fresh", False):
            return None
        try:
            return self._read(None)
        except Exception:                                  # tam o anda yenisi yaziliyor olabilir
            return None

    def wait(self):
        while True:
            r = self.poll()
            if r is not None:
                return r
            time.sleep(0.005)

    def _read(self, strict):
        import Part
        s = Part.Shape()
        s.importBinary(os.path.join(self.work, "out.bin"))
        with open(os.path.join(self.work, "out.json"), encoding="utf-8") as f:
            return s, {k: (v[0], v[1]) for k, v in json.load(f).items()}, strict


client = Client()


# ------------------------------------------------------------------ hesap sureci
def _say(**m):
    os.write(1, ("\n%s%s\n" % (MARK, json.dumps(m))).encode("utf-8"))        # tek parca: OCCT'nin yazilari araya girmesin


class _Watch(object):
    """magicfillet.solve'a verilir: hangi yolda oldugunu bildirir, gecerli sonucu denetimden once kaydeder."""

    def __init__(self, work, skip):
        self.work, self.skip = work, skip

    def way(self, k):
        _say(say="way", k=k)

    def keep(self, res):
        for name in ("out.bin", "out.json"):               # once yana yazilir: FreeCAD yarim dosya okumasin
            q = os.path.join(self.work, name)
            if name == "out.bin":
                res[0].exportBinary(q + ".new")
            else:
                with open(q + ".new", "w", encoding="utf-8") as f:
                    json.dump(res[1], f)
            os.replace(q + ".new", q)

    def have(self, res):
        self.keep(res)
        _say(say="have")


def _main(work):
    import threading
    import FreeCAD as App  # noqa: F401  (FreeCAD must be initialised before Part)
    import Part
    import freecad
    freecad.__path__.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))       # bu eklentinin kendisi
    from freecad.PimpMyFreeCAD import magicfillet as mf
    last = [time.monotonic(), False]                       # son isin ani, simdi mesgul mu

    def idle():
        while True:
            time.sleep(5)
            if not last[1] and time.monotonic() - last[0] > IDLE:
                os._exit(0)
    threading.Thread(target=idle, daemon=True).start()
    base = stamp = None
    _say(say="ready")
    while True:
        raw = sys.stdin.readline()
        if not raw:                                        # FreeCAD kapandi
            os._exit(0)
        if not raw.strip():
            continue
        last[1] = True
        res = strict = parts = None
        try:
            p = json.loads(raw)
            f = os.path.join(work, "base.bin")
            now = os.stat(f).st_mtime_ns
            if now != stamp:
                base, stamp = Part.Shape(), now
                base.importBinary(f)
            if p["change"]:
                res = Part.Shape()
                res.importBinary(os.path.join(work, "res.bin"))
                got = []
                for name, x in zip(("up.bin", "down.bin"), mf._change(base, res, p.get("inner"), p.get("hist"))):
                    if x is not None:
                        x.exportBinary(os.path.join(work, name))
                    got.append(name if x is not None else "")
                last[:] = [time.monotonic(), False]
                _say(say="done", found=True, strict=None, parts=got)
                continue
            jobs = []
            for j in p["jobs"]:
                ch = mf.Chain(base, [tuple(x) for x in j["items"]], j["closed"])
                ch.cut = tuple(tuple(tuple(h) for h in r) for r in j.get("cut", ()))
                ch.extend = j.get("extend", False)           # (FreeCAD may still run the panel of an older version)
                ch.stops = tuple(j.get("stops", (False, False)))
                jobs.append((ch, mf.Law(ch, [tuple(x) for x in j["pts"]], j["radius"])))
            w = _Watch(work, p["skip"])
            res = mf.solve(base, jobs, watch=w)
            if res is not None:
                w.keep(res)
                strict = res[2]
        except Exception:
            res = None
        last[:] = [time.monotonic(), False]
        _say(say="done", found=res is not None, strict=strict, parts=parts)


if os.environ.get("PMF_FILLET_WORK") and __name__ != "freecad.PimpMyFreeCAD.magicfillet_worker":
    _main(os.environ["PMF_FILLET_WORK"])
