# Changelog

## Unreleased

- **Magic Fillet:** edges that run between many small faces joined smoothly (the rim of a pocket in a rounded body) can be filleted;
  on such edges the calculation can take up to a minute.
- **Magic Fillet:** a fillet as tall as the wall beside it is exact and much faster. Where its edge ends within 0.005 mm of the
  wall's far edge, or within the body's own corner tolerance, the two count as one edge. For a flat floor with walls square to it.

## 0.8.0 (2027-01-01)

- **New tool: Magic Fillet (PartDesign).** Rounds edges with one radius or with a radius that changes along the edge: put points on
  the edge and give each its own radius, with arrows on both faces or in the panel. Edges that run smoothly into each other
  count as one, a *Loop* button selects the whole loop. The faces keep their topological names, so sketches and later steps stay
  attached when the model changes, and patterns copy the fillet.
  Two edges facing each other may meet: half the width gives a full round, more gives a pointed ridge.
  A radius too large for a face keeps the edge where that face ends and stays tangent to the other face; the panel shows the
  largest radius that is tangent to both, with a button to use it. New modules `magicfillet.py` and `magicfillet_gui.py`.
  The fillet is calculated in a process of its own (`magicfillet_worker.py`): a radius on which the geometry kernel crashes or never
  finishes does not take FreeCAD down, and the panel stays usable while it works. A flat face that runs out to nothing at both ends
  (a boss touching the rim of a disc) can be filleted on all its edges at once.
  A boss whose corners or tangent points lie on the rim of its face: the fillet is trimmed by a wall that rises from the rim along
  the upright edges of the boss, so the fillets meet on that edge. Straight, slanted and conical shapes work.
  Outer edges, at any angle: the fillet is made on the extended corner and cut from the body, so a pocket inside the corner or a rounded floor at the
  end of the edge no longer stops it.
  *Only the selected segment*: the fillet stays on the selected edges instead of following the edges that run smoothly on from them.
  *Extended*: the fillet of such an outer edge runs straight on past both ends and cuts the sides too, until the body ends or a wall comes.
  Inner corners on a flat floor that runs out to nothing between two walls, or ends at a hole: the floor is extended, the fillet made there
  and trimmed along the floor's own outline.
  Walls split into several faces by lines (a pocket drawn along other edges): the fillet of a straight corner runs on over the lines.
  A body that FreeCAD calls invalid only because its edge tolerances became too tight is mended in a copy before the calculation.
  Cutting planes: pick one or two planes (flat face, datum or origin plane) and the fillet is made only on one side of the plane, between
  the two, or outside them; the edge stays sharp elsewhere.
  A radius that ends exactly where the face ends (0.6 mm on a 0.6 mm strip) works. Long chains on bodies with many faces no longer
  freeze the panel: a chain of 65 edges on a body with 757 faces took a minute per click.

- **FreeCAD 1.0 and 1.1:** tested on 1.0.0 and 1.1.3. Magic Fillet did not compute and its panel did not open there; both work now.
  The faces of a Magic Fillet get no topological names on these two versions, so later steps can lose their place there.
  A pattern of a Magic Pad cut gave no copies and no message; it now stops with an error, as these versions cannot copy a cut there.
- **README:** Body Sweep needs scipy and shapely, *Up to body* of Magic Pad needs shapely; the tools are in the PartDesign and Part
  toolbars only if you choose so; the matcap is off at every start.

- **Fix (Body Sweep): "Discretization of edge failed"** with a ball, a cone tip or any turned tool that ends on its axis. All three
  methods stopped before they started.
- **Fix (Body Sweep, Exact): small and curved tools lost part of their sweep.** A tool of about a millimetre (turned shapes, boxes with
  rounded edges) could lack up to 40 % of the volume without a message. Small tools are now calculated enlarged, every result is compared
  with the moving tool, and a wrong one is tried again or rejected.
- **Fix (Body Sweep, Exact and Ray-traced): a ball on a 3D curve came out lumpy.** The side is now made on the path itself and its radius is
  measured. New test `tests/fc_bodysweep_exact_shape.py`.
- **Body Sweep, Analytic: balls.** The side is the ball's circle carried along the path, the ends are half balls: open, closed and
  3D paths, paths with corners, twist, World Z and offset, usually in under a second. New module `bodysweep_ball.py`.

- **Rail Pipe and Rail Groove: follow a path you drew.** Select one or two closed profiles and an open sketch or curve: the curve
  becomes the path instead of the guide points. Each profile keeps its place relative to the path (through its centre, a corner or
  beside it) and turns with it; two profiles blend into each other. The path can be set or removed in the panel.
  Sharp corners are mitred, straight pieces get flat faces, and the result is sewn in one piece without booleans. New module
  `pathsweep.py`.
- **Fix (Magic Loft): a loft that turns back on itself (U, ring, coil) folded over in the middle.** Where the guides turn by more than
  100 degrees between two profiles, the profile now turns with them and keeps its thickness. Three or more profiles are sorted
  along the guide. Other lofts keep their shape.

## 0.7.1 (2026-12-25)

- **New tool: Curve on Surface.** Lays the lines and curves of a sketch onto a solid, as a curve that follows both. *Wrap* bends
  the sketch around a cylinder or a wall of cylinders and flat faces at true length; *Project* throws it onto any faces;
  *Section* gives the closed trace of the sketch cutting right through the solid.
- **Fix (Body Sweep, Exact): the calculation never came back** for a cylinder with rounded edges. The new ends of 0.7.0 did not
  recognise a rounded edge, and the fuse used instead hung in FreeCAD's geometry kernel. Rounded edges now get the seamless ends
  too (Exact and Ray-traced), and where the fuse is still needed it runs apart: it can be stopped and ends after two minutes.
- **Analytic: the path may run through the tool.** Turned tools standing across the path (cylinder, cone, hourglass) had to lie
  behind its start, or came out as a staircase of some 200 faces on planar paths. New module `bodysweep_centred.py`.
- **Analytic: rounded edges.** Such tools may have rounded edges and round ends: a drink can sweeps to 14 smooth faces in about a
  second. Without twist, on open paths, with the path through the tool's axis; elsewhere use Exact or Ray-traced.
- **Analytic: turned tools standing square on a flat path, like a milling cutter**, now follow corners and bends tighter than the
  tool, on any flat path, without layers or arc strips: at every height the outline is the path's offset at the tool's radius,
  cut exactly where two sides meet. New module `bodysweep_level.py`. Round edges that FreeCAD stores as free-form surfaces (a
  fillet between a cylinder and a cone) are recognised.
- **Ray-traced and the slice method of Analytic: wrong shapes are no longer passed as valid.** The finished solid is compared
  with the moving tool (`bodysweep_check.py`, about a second); a shape off by more than 4 % of the tool's size (slice method: 1 %)
  is rejected.
- **Messages:** when Ray-traced and then Exact fail, the panel gives the reason of the chosen method, not Exact's advice to use
  Ray-traced; Analytic names corners in a flat path as the reason.

## 0.7.0 (2026-12-24)

- **Body Sweep, Exact and Ray-traced: the ends are part of the solid.** Both methods fused half a tool onto each end; the seam
  stayed visible as a line and an extra face, and the fuse was the slowest step. The sides now start on the tool's own outline and
  the end is the tool's own surface (new module `bodysweep_ends.py`): a cylinder or a box sweeps to 6 faces, a ball to 3.
- **Exact: tools with corners can twist.** The corners come from the tool and stay the same along the path; searched section by
  section they were matched wrongly and the surface folded over itself. A box with 90 degrees of twist takes about a second.
- **Ray-traced: round tools use the shadow caps again** (they always fell back to the slow method and gave some 50 slivers), and
  convex tools are traced against the tool itself, without sections.
- **Body Sweep, Analytic method: 3D paths.** The method worked on planar paths only. On 3D paths it now calculates the
  envelope from formulas (new module `bodysweep_analytic3d.py`): every wall is one continuous surface from the start to the
  end of the path, in a few seconds. It takes prisms along the path (box, L, T, D, stepped ones, with fillets) and turned
  tools (cylinder, hourglass, screw head) behind the start of the path. Other tools, closed paths and bends tighter than the
  tool are refused with the reason. Offset works on 3D paths with Sharp corners.
- The method is now called **Analytic** (was *Analytic (2D paths only)*) and is also selected by itself on 3D paths when the
  tool fits. Saved documents are not affected. Planar paths still use the arc method first; the new one is tried when that
  does not apply.
- **Body Sweep panel: move the tool along the path.** A slider and a play button show the tool on the path, with every
  method, orientation and twist. Only a coarse mesh is drawn, outside the document.
- **Body Sweep panel: preview for the Exact method too.** The swept solid shows see-through by itself, as with Analytic; OK
  makes it the result. OK pressed while a preview is still being calculated is no longer forgotten.
- **Fix (Body Sweep with an Offset, Ray-traced and Exact):** an up-to-date sweep could be taken for outdated and calculated
  again, because the offset tool is not identical to the last digit every time. Sweeps saved with an Offset by earlier
  versions are calculated once more at their next recompute.
- **Body Sweep, Analytic method: Twist and World Z** for turned tools (cylinder, hourglass, screw head) across an open 3D path
  (new module `bodysweep_roll3d.py`). Both are a roll of the tool about the path.
- **Analytic method: Twist and World Z for prisms along the path** (box, octagon, L, T; module `bodysweep_rollprism.py`).
- **Analytic method: tools with flat faces standing in any direction**, also with slanted walls (module `bodysweep_edges3d.py`).
  As long as the tool's contact edges stay the same along the path, every one of them sweeps a single surface: a tool that took
  114 seconds and gave 4958 faces now takes under 2 seconds and gives 18.
- **Analytic method: closed paths** (3D or planar) for turned tools across the path, with Follow path, World Z and whole turns of
  twist (module `bodysweep_closed3d.py`). There are no caps: 4 to 8 surfaces go once round and make a ring, in about a second.
- **Twist of turned tools about ten times faster** (one search per pose, better root finding, no work done twice).
- **Analytic method, planar paths: prisms with slanted walls** (hexagon, octagon) come out with smooth walls. They were cut
  into thin layers, which gave a staircase of hundreds of faces. Tools with level and upright walls still use the arcs.
- **Fix (Body Sweep): tool and path inside a moved Part.** The Part's own position was ignored and the sweep appeared
  somewhere else. If tool, path and bodies to cut lie in one Part, the sweep and the cut are put there too.
- **Fix (Body Sweep slider):** the tool was shown in the wrong place on a closed path whose joint is not at the tool, turned
  the wrong way with a Twist and the Ray-traced method, and followed a support face that this method does not use. The slider
  now shows the motion of the chosen method. The support face can be set with the Exact method only, the one that uses it.
- **Fix (Body Sweep, Exact and Analytic):** a closed path starts at the tool, not at the joint of the curve, as with Ray-traced.
- **Changed (Body Sweep, Exact method): a Twist now turns the tool the same way as with the Ray-traced and Analytic methods.**
  It used to turn the other way. A saved sweep made with the Exact method and a Twist keeps its shape until it is computed
  again; then it turns the other way. Change the sign of the Twist to get the old shape.
- **Fix (Body Sweep, Exact method):** error messages and the progress line appeared in Turkish in every language.
- New tests `tests/fc_bodysweep_analytic3d.py`, `tests/fc_bodysweep_motion.py` and `tests/fc_bodysweep_ends.py`.

## 0.6.0 (2026-12-20)

### Add-on structure (FreeCAD Addon Index review)

- **Modern namespaced layout.** The code moved from the flat `pda_*.py` modules, `Init.py` and `InitGui.py` to the
  package `freecad/PimpMyFreeCAD/` (`init_gui.py` is the GUI entry point, icons are in `resources/icons`). Documents
  saved with earlier versions still open: the small `pda_*.py` modules at the top of the repository point the old
  module names to the new package, and the objects are saved with the new module path from then on. Installing the
  add-on through a symlink or junction in the Mod folder works again for documents saved with this version.
- **Nothing runs when a document is opened or activated.** The automatic repair that re-linked objects by their
  property names is gone (it could take over objects of other add-ons with the same property names, and it marked
  documents as modified on opening). It is replaced by the menu command **Relink objects to Pimp My FreeCAD...**: it
  lists the objects that look like this add-on's objects but are not linked to it (for example old documents opened
  through a symlinked install, or Rail Pipes made with SubD Modeler) and links them only after you confirm, as one
  undo step.
- **Lighter start-up.** No tool module (numpy, geometry code) is imported at start-up or in console sessions; the
  commands are registered when the workbench or the PartDesign / Part toolbars first need them, and no document
  observer stays installed. The matcap look is off every time FreeCAD starts (it is no longer remembered between
  sessions), so nothing of the add-on reaches a document until a tool is used; while a matcap is on, its own observer is
  installed and it is removed again when the matcap is turned off.
- **Command names start with `PimpMyFreeCAD_`** (were `PDA_`). Custom toolbars or keyboard shortcuts made with the old
  names have to be set again.
- **Undo.** Every tool creates its object in one undo step that is rolled back completely if the tool fails, with no
  half-built objects left in the document. For the tools with a task panel (Magic Pad, Magic Loft, Dome, Body Sweep)
  creating the object and the panel are one step, like FreeCAD's own Pad: after OK a single Ctrl+Z removes the new
  feature and shows its sketch again (it used to take two, and Body Sweep left its object in the tree after the first),
  and Cancel removes it completely. Ctrl+Z while the panel of Magic Pad, Dome or Body Sweep is open now works like
  Cancel; before, it undid the panel's changes but left the panel open and no longer recording. Magic Loft keeps its
  own step-by-step undo in the panel. Display and option commands (Matcap, STEP check, options) work while a task panel
  is open.
- **Translations through FreeCAD's own system, and six new languages.** The texts are Qt translations
  (`resources/translations/*.ts` / `.qm`) loaded with FreeCAD's language, so translators can work with Qt Linguist and
  the usual FreeCAD workflow; command names in menus and toolbars are translated like FreeCAD's own commands. Besides
  Turkish, the tools now speak **German, French, Spanish, Russian, Serbian (Latin) and Japanese**. The add-on's own
  `Language` setting is gone: the language follows *Preferences → General → Language*. Fixed a Turkish message that
  showed the guide number, the profile number and the distance in the wrong places.
- **Smaller download, cleaner code.** The README pictures and the SDF prototype scripts moved to the `extras` branch,
  so the Addon Manager no longer downloads about 2.5 MB of files the add-on does not use. Body Sweep keeps its debug
  log in module variables instead of Python's `builtins`, and writes its log file to FreeCAD's per-user cache folder
  instead of a fixed name in the shared temp folder.
- **Tests and CI.** `pyproject.toml` with ruff and bandit settings; a GitHub Actions workflow runs ruff, bandit, the
  translation check, the Body Sweep core test and a headless FreeCAD test (opening a 0.5.x document, building every
  tool, rolling back a failed tool, Relink).
- **Licenses.** `LICENSE-Code` and `LICENSE-Assets` (both MIT, as before).
- **Sketches are hidden however they were picked.** Magic Pad and Magic Loft left the sketch visible when it was picked
  by clicking inside it in the 3D view.
- **The tools are added to the PartDesign and Part toolbars only if you choose so.** The first time you open the Pimp
  My FreeCAD workbench it asks whether its tools should appear in the PartDesign and Part toolbars too; change it any
  time with *Pimp My FreeCAD → Show the tools in the PartDesign and Part toolbars*. Until then the tools are only in
  the Pimp My FreeCAD workbench (earlier versions always added them to PartDesign and Part).
- **Dependencies.** scipy and shapely are optional now (only Body Sweep uses them); Body Sweep says which package is
  missing instead of failing. `package.xml`: name `PimpMyFreeCAD`, raw README link, `pythonmin`.
- The ray-traced Body Sweep worker no longer changes `sys.path` and closes its files.

### Body Sweep

- **Analytic: broader tools and paths.** Tool sections made of straight lines *and circular arcs* (e.g. a D-shaped
  extrusion), conical faces (chamfers) on a revolved tool, and paths made of several lines / arcs, including small or
  sharp corners between them (the tool turns on the spot at a corner). Arcs of the path that are tighter than a round
  tool section are swept as start disc + end disc + circular sector. A positive **Offset** works too (the plain sweep is
  offset afterwards: sweep(offset tool) == offset(sweep)); negative offsets are refused. The method is chosen
  automatically for planar paths, the options it does not use are greyed out, and a transparent orange preview of the
  result appears before OK.

- **New method: Analytic (2D paths only).** The path is cut into G1 circular arcs and each arc is swept exactly by
  revolving the tool's side faces about the arc centre, then the start/end tools are fused. Fast (seconds) and exact
  to the arc-fit tolerance; the result is checked against an independent area-based volume. Works only with planar
  paths (3D paths are refused with a message), a flat-sided or revolved tool (faces perpendicular or parallel to Z,
  Z-axis cylinders), Follow-path orientation, no twist, no offset and no support face.
- **Analytic: Merge wall strips.** Optional: every smooth wall (a run of narrow cylinder strips, one per arc) becomes one
  B-spline face within the Tolerance, so a swept wall has one face instead of dozens (the volume is checked on the mesh).
- **Analytic: tools with curved or slanted faces** (e.g. a horizontal cylinder arm on a vertical cylinder, a T tool) are
  now accepted: the tool is cut into thin Z layers (16 per varying span, `QUANT_LAYERS`) and goes through the fast layer
  pipeline. The curved faces become stair steps, so the result is approximate (T tool on a 780 mm S path with 14 arcs:
  valid solid, 40 s, +0.67 % volume against a Monte Carlo reference). Use a path fit tolerance of about 0.2; 1.0 failed
  in the fuse on that path. The note in the panel says the tool was approximated.
- **Analytic: slice method** (`sweep_slices`) as a last resort for tools the layer method cannot read: the tool is cut by
  planes perpendicular to the path tangent on every arc, each cut is revolved (arc) or extruded (line), and the pieces are
  fused one after the other. Verified on a line + 90 degree arc (-0.09 % against Monte Carlo) but not reliable on long
  chains of near-tangent arcs; it stops when the union loses volume and is limited to 8 arcs.
- **Fix (Analytic): sections made of lines and arcs (e.g. a T section) along a straight path** gave a much too small volume
  (the in-plane extrusion of an arc is an invalid zero-area face that was dropped). They are now strip faces.
- **Ray-traced is 3-5x faster on sections:** the section of every tool copy is cut from the tool's triangle mesh with numpy
  instead of one OpenCascade slice per copy (`FAST_SLICE`; falls back to OCC slicing when the mesh does not close). Same
  results on the 8-tool test bench (same sweeps, same max overshoot 0.13-0.45 mm); T tool on a line + arc: 17.3 s -> 3.3 s.
  New module constants `SECTION_ANGLE_DEG`, `HMAX_BLEN`, `HMIN_DIV` set the section spacing (defaults unchanged).
  Known: a T tool with a 120 mm arm on a tight S path still gives cage folds and falls back to the coarse method (about 40 s);
  fewer sections lower the fold count but do not remove it.
- **Fix (Analytic): the result was placed one path-height too low** (its Placement was dropped by the feature).

### Magic Pad

- **Up to face: an extruded curve surface is extended along its own curvature.** A target made by extruding a
  B-spline (or any) curve was used only as far as it was drawn, so a profile beside it failed with "the target is not
  in front of the profile". The curve now continues from both ends along its end curvature (an arc of at most 90
  degrees, then the tangent line) and the surface runs on in its extrusion direction.
- **A curved face can be a profile.** A cylinder or B-spline face of the Body is padded like a flat one: along the
  normal at its middle, or along any direction chosen with Direction > Custom (an axis, edge or flat face). Taper and
  twist still need a flat profile. Flat walls swept by its curved edges are made true planes, so Refine merges them
  with the neighbouring top / bottom faces (no leftover seam line).

## 0.5.2 (2026-11-26)

### Body Sweep

- **Fix: closed paths (a closed spline, a circle, a chain of edges that ends where it starts).** The ray-traced method
  treated them as open: it put a start and an end cap on top of each other at the seam, the cage did not close and the
  sweep fell back to the Exact method (slow, and the seam came out with patches). On a closed path no caps are made
  now: the sections and the ray-traced cage of the middle part run all the way round and the last row joins the first
  (the path frames are corrected so the seam does not twist). Use a twist of 0 or 360 degrees on closed paths.

### Dome

- **Apply button.** The dome is no longer rebuilt on every change of the height or the options, which made the system
  sluggish on large bodies. Changes are marked in the panel and applied with Apply (or OK).

### Rail Pipe

- **Fix: a closed loop inside a sketch can be a profile on its own.** Clicking the circle inside a square (its line,
  or inside it on FreeCAD 1.1 / 27.1, where sketches have faces) now uses that circle as the profile instead of the
  whole sketch, where it was the square's hole and the pipe failed with "the start and end profiles must have the same
  number of holes". Clicking inside the square uses the square with its hole; selecting the sketch in the tree still
  uses the whole sketch.

### Magic Loft

- **Fix: clicking inside a sketch (FreeCAD 1.1 / 27.1) uses only that region as a profile**, with its holes, instead of
  the whole sketch. Selecting the sketch in the tree still uses all of it.
- **Fix: a loft starting from a whole face of the Body failed with "the boolean with the Body failed"** (for example
  a second Magic Loft continuing from the end face of the first). The 0.5 mm overlap into the Body ran along the
  neighbouring side wall, the fuse left dozens of sliver faces and Refine crashed. The overlap is now used only when it
  stays inside the Body (a sketch in the middle of a face); otherwise the loft starts exactly on the face. If the
  boolean still fails, it is tried once more without the overlap.

### Magic Pad

- **Fix: the arrow could only be grabbed on its lower half.** The grab area now covers the whole arrow, from the knob to
  the tip of the cone.
- **Fix: Up to first face / Up to face stopped too early on curved walls seen from inside** (a sketch inside a hollow
  part, a tube). The cylinder or cone was extended all the way round, and its imaginary half on the profile's side cut
  the feature before the real wall. Only the half the arrow actually hits is extended now.
- **Fix: clicking inside a sketch (FreeCAD 1.1 / 27.1) pads only that region**, with its holes, instead of the whole
  sketch. Selecting the sketch in the tree still pads all of it. A target or direction picked inside a sketch works
  too.
  Several adjacent regions picked together become one profile, without a seam line between them.

## 0.5.1 (2026-11-25)

### Magic Pad

- **Fix: the value box next to the arrow opened black and empty on FreeCAD 27.1 (Qt 6.11).** The number was there but had
  no room to be drawn. The box now shows the value and selects it for typing; lengths with units work too (`1 in`,
  `2 cm`; a plain number is mm). A value that cannot be read keeps the box open with a red frame.
- **New: Offset for the Up to modes** (Up to body, first face, last face, face and shape). Positive goes past the target,
  negative stops before it. The field takes FreeCAD expressions (fx); Magic Pads made with 0.5.0 get it when they are
  edited.

## 0.5.0 (2026-11-24)

### New: Magic Pad

- **Pad and Pocket in one tool.** Select a closed sketch or a flat face of a Body and press **Magic Pad**. Pull the arrow
  out of the solid to add material, push it in to cut; the preview turns green or red as it crosses zero. **Double-click
  the arrow** to flip the direction. The value box next to the arrow takes a typed length; the panel fields take
  FreeCAD expressions (fx).
- **Extent:** Length, Two lengths, Symmetric, Through all, **Up to body** (every point stops where it first meets the
  Body: hollow tubes, seams and profiles wider than the target work; the part that misses is cut off or goes to Length),
  **Up to first face**, **Up to last face**, **Up to face** (planes are extended without limit, cylinders and cones along
  their axis, spheres and tori to the full surface) and **Up to shape** (another solid or Body).
- **Operation:** *Auto* decides add or cut from the direction (into the solid cuts, out of it adds); *Add* and *Cut*
  force it for special cases. The tree icon follows the operation.
- **Taper and twist** in every mode, with profile centre or sketch origin as the axis and optional ease in / out. In the
  Up to modes the twist is completed at the contact. Profiles with holes and several separate regions work.
- **Several faces at once:** select neighbouring flat faces of the Body (Ctrl) and push or pull them together. Each face
  moves along its own normal and the corners between them close sharp, like pushing faces in other CAD systems. *Side
  walls* follow the unselected neighbouring faces (default) or stand perpendicular like a Pad.
- **Part workbench:** Magic Pad also works outside a Body, in the Part way: it makes only the pulled solid, like Extrude
  (add or cut it with Part Fuse / Cut). The solid of the selected face becomes the *Reference* (not changed, not
  hidden; a face of a PartDesign Body uses the whole Body): it gives the outward side and where the Up to modes stop.
  Cut options and Through all are not offered there. Profiles and targets can come from other Bodies.
- **Through all** always goes into the solid (cuts); *Reversed* turns it to the other side. Before, it followed the sign of
  the length and with the default 10 mm went outwards and cut nothing.
- **Direction:** the face normal, the average normal of the selected faces, or a custom direction from a straight edge, a
  flat face or a datum axis (also for sketches). While a target or an axis is being picked the preview is hidden, so the
  faces and edges behind it can be clicked.
- **Fast preview:** no boolean while dragging, only the volume to add or cut; the intersection with the Body is drawn
  when the arrow is released. On a plate with 400 holes a preview update takes about 1 ms (FreeCAD's Pad: 3 s) and the
  final recompute 1.8 s (Pad: 3.3 s).
- **Topological naming:** the plain extrusion keeps FreeCAD's element map; a sketch and a fillet on the top face survive
  length and profile changes. Turning twist or taper on or off rebuilds the side faces and can break fillets attached to
  them (noted in the panel).

### Rail Pipe and Magic Loft

- **Topological naming in Bodies with several solids:** the boolean was done only with the solids the pipe touches and
  the other solids were added back afterwards, so every face name of the result changed and sketches or fillets on
  another solid could break when the pipe reached or left a solid. The boolean now runs on the whole Body like
  FreeCAD's Pad (names identical to FreeCAD's own); only the validity and volume checks are limited to the touched
  solids, so it stays fast.

### Matcap

- *Matcap with FreeCAD lights* did not follow later changes of the light preferences in FreeCAD 26.3: watching the
  preferences failed at start-up (`Object has no onChange attribute`). Fixed.

### Dome

- **Ridge for long, sharp outlines:** a wing-like outline (long, pointed, twisted walls) folded near the tip because all
  patches ran to a single top point. Such outlines now get a curved **ridge** along their middle: the dome is arched
  across *and* along (half-ellipse from the side), stays tangent to the walls (0.03 to 0.2 degrees on the test wing)
  and has no folds. Patches are spaced a bit closer on the slopes near the ends and wider in the middle; each pointed
  end is closed by a single cap patch that continues the slope of the ridge without a kink.
- **Regular outlines unchanged:** circles, slots, rounded rectangles and other outlines that do not fold keep the
  classic single-top dome (few faces, one smooth highlight). The ridge is used only when the classic dome would fold.
- **Faster:** wall normals are cached; the test wing takes 1.5 s for the first dome and 0.75 s when the height changes
  (before about 3.8 s).
- **Tangency lost on twisted / leaning walls fixed:** the knot insertion stopped after 4 tries without recomputing the
  wall row, so the patch got 67 edge poles against 35 middle poles, became invalid and Dome fell back to a free bump. The
  loop now always ends with a matching row (tangent error 0.002 degrees on the test part).

## 0.4.1 (2026-11-22)

### Matcap

- **Matcap with FreeCAD lights** (new check button next to Matcap): the matcap is lit by FreeCAD's headlight, backlight
  and fill light (direction, colour, intensity, on / off) instead of its own studio light; the material's base colour,
  shine, rim and AO are kept. A change in the light preferences rebuilds the texture at once. Zebra, Metal and Draft
  analysis are not affected.

### Tree

- Inputs are nested under the feature in the tree, like Pad / Loft: Magic Loft's profiles and selected guides, Body
  Sweep's path (and support face binder), and Rail Pipe's profiles now also in the Part workbench. Only sketches, 2D
  objects and binders in the same Body (or outside any Body for Part features) are claimed; a solid's face and the swept
  tool Body stay where they are.

### Magic Loft

- **Symmetric guides fixed:** a guide point kept the position along the loft (v) where it was first clicked, so two
  mirror-image points could sit at different v and give non-matching guides (14.7 mm apart in a test). After a drag or a
  typed X / Y / Z the points of a guide are spread by their distances (chord length); absolute positions are kept.
- **Mirror move** for two selected points: the first selected point is the base, the other snaps to its mirror about the
  loft axis in a plane perpendicular to the view (snapped to a global axis within 10 degrees), then they move
  symmetrically. Turned off when the selection changes or the view is rotated.

## 0.4.0 (2026-11-20)

### New: Body Sweep / Body Sweep Cut *(experimental)*

- Sweeps a **solid tool** (any Body or Part solid) along a path and cuts one or more solids with the swept volume, like
  SolidWorks' *Sweep Cut* with a body. A PartDesign Body gets a light *Body Sweep Cut* step, other solids a Part Cut.
- **Orientation:** *Follow path* (rotation-minimizing frame; vertical and 3D paths and helices work) or *World Z up*,
  optional support face. **Twist** -360..360 degrees. **Offset** (clearance, Round or Sharp corners, negative shrinks).
- **Method:** *Ray-traced* (default) builds the swept envelope from sections along the path with start / end caps made of
  the faces hidden from the first / last section plane, without booleans of many copies. It also handles non-convex tools
  (L, T, hammer, hourglass). If it fails it falls back to *Exact* (convex tools, slower); if nothing works a message says
  the shape is outside the tool's limits.
- Runs in a separate process: FreeCAD stays responsive, progress in the panel, *Stop* ends it. A recompute only cuts unless
  the inputs changed. The panel shows an *Experimental tool* notice.
- Test bench `tests/fc_bodysweep_raytraced.py` (inside FreeCAD): 8 tools, 180 degree twist, 0 folds, valid solids and cuts,
  tool at most 0.13-0.45 mm outside the sweep.
- Needs **scipy** and **shapely** in FreeCAD's Python.
- Research on an SDF-based coarse method is documented in `docs/SDF_NOTES.md` (prototype only, not in the add-on).

### Magic Loft

- Profiles with **holes** loft hollow: inner wires of a face and sketch Make Internals are lofted as holes and cut out, like
  Rail Pipe. All profiles must have the same number of holes; end constraints and guides also apply to the hole walls.
- Edit panel **Undo / Redo** (Ctrl+Z, Ctrl+Shift+Z / Ctrl+Y or the panel buttons) for guide points, connectors, constraints,
  profile and guide lists and options.

### Fixes

- Magic Loft / Rail Pipe: handles (seam connectors, guide points) could not be grabbed when the 3D view is taller than wide
  (wide task panel, portrait screen); they were hit-tested ~10 % away from where they are drawn.
- `TypeError: int() argument must be ... not 'StandardButton'` in the Rail Pipe, Magic Loft and Dome task panels on newer
  PySide6 (FreeCAD 27.x) (issue #2).

## 0.3.0 (2026-11-06)

- Rail Pipe / Rail Groove **Curve type**: Hermite (C1), Smooth (C2) or B-spline (control points) guide. **Tension** also works
  with Smooth, and a second end angle, **End pitch**, tilts the free end out of the bend plane.
- Rail Pipe / Rail Groove profiles with **holes**: sketch Make Internals and the inner wires of a face are swept and cut out.
  The profile sketch is nested under the feature in the tree.
- New rotation-minimizing (parallel-transport) loft sweep for 3D guides, for free-end and two-profile pipes. It removes the
  twist and ripples of the Frenet sweep on non-planar guides and passes the strict STEP check. The old sweeps stay as fallback.
- Smooth guide: no end loops or curvature spikes (interpolation without scaling).
- C1-approximated sweeps that miss the tolerance are deferred, and the approximation is capped at 200 segments so a failed
  try no longer takes minutes.
- STEP check: fixed the strict BOPAlgo_InvalidCurveOnSurface warning on Rail Pipe results.

## 0.2.0 (2026-11-02)

- Matcap, Zebra and Draft views: section planes (Sketcher View Section, section tools) now cut the faces too. Only the
  edges were cut, so the whole part stayed on screen.
- Renamed to **Pimp My FreeCAD**, since the tools also work in the Part workbench. Saved documents and settings are not
  affected: the `pda_` modules, command names, the workbench class and `Preferences/Mod/PimpMyPartDesign` keep their names.
- New **STEP check** button: reports whether selected shapes are valid and closed, their tolerances and very short edges, and compares
  them with what a test STEP export reads back. The shapes do not change.
- Magic Loft **Section smoothing**: filters line-to-arc joints in a profile up to a set deviation, against the ripple they cause
  in the surface. Off (0) by default, so saved features keep their shape.
- Magic Loft: when the boolean with the Body fails on a one-piece surface, the surface is rebuilt with more control points. On a
  test file a 48-point surface silently lost the Body in the fuse; 32 and 64 were clean.
- The Matcap button gets **Zebra** reflection stripes and **Draft analysis**: faces coloured by angle to a pull direction (green
  enough draft, yellow too little, red undercut), with direction and minimum draft in a small window.
- New **Matcap** drop-down button: Clay, Plastic, Black plastic, Ceramic or Metal look for Part and PartDesign shapes, or off.
  Display only: nothing is written to the document, the choice comes back after a restart, and off restores the original
  view. Selected and preselected faces keep FreeCAD's highlight colours; edges and points are not affected.

- New **Dome**: select a flat face, set a height, and the face rises into a cap that meets its edges tangent to the
  neighbouring faces; *Reversed* cuts it into the solid instead. On a filleted 80 x 50 top at 4 mm: tangent error 0.0004
  degrees, height 4.0003 mm, first computation 0.4 s, height change 0.1 s, valid STEP. Concave outlines and holes work.
  With walls or chamfers all around it starts along them at their own slope (bullet shape) on outlines visible from their
  centre: 0 degrees on vertical walls, cones and chamfers, about 0.01 degrees on a tapered Pad. Sharp corners run up to the
  top as ridges.
- New **Magic Loft / Magic Loft Cut** (also a standalone solid in the Part workbench, and in its own Body): a loft
  through two or more closed profiles, including non-planar edge loops, with selected guides or automatic guides
  edited on screen, Free / Normal / Tangent ends, connector points and a zebra display. The surface is a low-pole
  B-spline built without OCCT sweeps: a recompute took 40-260 ms on the test shapes, a drag step about 6 ms, and
  Thickness and STEP passed. Known limit: PartDesign Thickness gives no wall on a corner-to-round transition.
- Magic Loft fixes: a Normal / Tangent end on the last profile no longer flings the surface far away (it could reach
  the profile from behind); profiles at 90 degrees keep the same turning sense; Cancel right after the command now
  removes the new feature and brings back Tip and visibility, and Cancel on a re-edit really restores the old values.
- Magic Loft editing: guide points can be multi-selected with Ctrl+click and move or delete together. A dragged green
  connector point snaps to edge ends and edge midpoints of its profile, which are marked during the drag.
- Magic Loft **Guide influence** setting: a moved guide no longer has to pull the surface up like a tent pole. New
  features use 2 x; on a test file the radius at the guide went from 1.6 mm to 4 mm. Saved features keep 1 x.
- The Magic Loft panel's own-Body option now has its own text and setting instead of sharing Rail Pipe's.
- Magic Loft / Rail Pipe booleans now work on copies: an attempt could permanently raise tolerances on the previous
  feature's shape (34 mm at a vertex of a Pad), which broke later attempts and its STEP export. A flat Magic Loft end
  whose face OCCT could not build no longer gets a bulged cap.
- Saved documents keep their parametric chain: with the add-in junctioned into Mod, FreeCAD 26.3 blocked the import of
  pda_magicloft / pda_railpipe on open, so features opened without their code. The modules now load at start-up. The
  repair of such objects never ran (its signal doesn't fire in 26.3); it now runs when a document becomes active, so
  documents already saved in the broken state recover on open.
- Rail Pipe: at some guide positions (12 of 40 on a test file) the last step along the guide rounded just past its
  length. The editing preview then vanished, and the real pipe silently lost its best sweep method. Fixed.
- Rail Pipe on tight bends: when the inner wall grazes the body, the boolean now retries with a tolerance instead of
  failing, and a failed refine no longer stops the other sweep methods. If nothing works and the guide bends tighter
  than the profile radius, the error says so with both radii.
- Rail Pipe / Rail Groove profiles can now be **closed edges**: a circular edge, or several edges that form a closed
  flat loop. Select them on a solid, a Binder or a free face (two loops give two profiles). An edge around a real face
  of a solid acts like that face (the pipe leaves outwards); a hole mouth also leaves outwards, without overlapping
  the hole. In PartDesign, a Rail Pipe whose profiles are on different Bodies or outside a Body gets its own Body.
- **Shell** option for Rail Pipe (task panel *Options*: *Shell* + *Wall thickness*; properties Shell /
  WallThickness): a hollow pipe with open ends. The end profiles are inset by the wall thickness, swept the same
  way along the same guide and cut from the outer pipe, so it doesn't depend on FreeCAD's Thickness (OCCT offset),
  which was unreliable on swept surfaces. motor-test: 2 mm wall, 0.5-1.6 s per pipe. Older pipes get the
  properties when the document is opened.
- Editing a Rail Pipe no longer computes the solid at all: the pipe is drawn as a light translucent mesh of rings
  along the guide (about 18 ms per drag step instead of sweeping and fusing on every move), the profiles are read
  once per edit, and the real pipe is computed once on **OK** (motor-test: 0.5 s). Cancel computes nothing.
- Round Rail Pipes (circle at both ends) are now built as a loft through circle sections placed along the guide
  with our own twist-free frame: r = 20 +- 0.025 mm, surface normals within 0.4 degrees, C2, about 50 control
  rows along the pipe instead of 210. The C1 sweep was accurate in position but its many small patches looked
  blotchy on screen. Thickness works; other profiles keep the C1 sweep.
- New pipes get a finer display tessellation (Deviation 0.05, AngularDeflection 5 degrees); FreeCAD's 28.5 degree
  default drew streaks on curved pipes. For older pipes set these two in the View properties.
- Rail Pipe works with **Thickness** (and other offsets) again: the pipe surface is built C1 (CorrectedFrenet with
  C1 approximation, max degree 3, 1000 segments, 1e-4 tolerance). The exact sweep without C1 left parametric C0
  joints at the guide points and OCCT refused to offset it ("BRep_API: command not done"); the default C1
  approximation was off by up to 4 mm. motor-test pipes: r = 20 +- 0.07 mm, 2 mm Thickness OK on all four.
- Rail Pipe in its own Body (option: checkable button in PartDesign's toolbar and the add-in's menu, also under
  *Options* in the task panel): each new pipe gets a new Body with its profiles bound by SubShapeBinders, so
  pipes no longer recompute and fuse together (motor-test pipe 1: 0.15 s).
- Rail Pipe in the Part workbench (button at the end of the Part Tools toolbar): a standalone Part solid outside any Body, profiles
  from any object read in global coordinates, no boolean (use Part Fuse / Cut). Same on-screen editing.
- A closed wire without a face (e.g. a SubShapeBinder of a sketch) works as a profile.
- Rail Pipe surface: the pipe is now exactly round along its whole length. The sweep first tries CorrectedFrenet
  without C1 approximation (the auxiliary-spine mode tilted the sections in bends: an r=20 pipe varied between
  16.8 and 20.4 mm and looked faceted); a circle end profile gets its seam aligned with the start profile (the
  two circles' seams were turned against each other and the pipe narrowed in the middle, 19.3 mm).
- Rail Pipe speed with several pipes in one Body: the boolean only involves the solids the new pipe really
  touches, and a new pipe that touches nothing no longer counts as a split result (that made every later pipe
  try all sweep modes with full booleans: motor-test pipes 2-4 took 8.6 / 10.6 / 20.5 s, now about 1-2 s).
- Documents made with FcSubDModelerWB's Rail Pipe copy (subd_railpipe) open with this add-in: their Rail Pipe /
  Groove objects are linked to it automatically (same properties); save the document to keep it.
- Renamed to **Pimp My PartDesign** (workbench, toolbar, menu, Addon Manager name). Command names, the `pda_`
  modules and documents made with 0.1.0 are unchanged; the language setting moved to
  `Preferences/Mod/PimpMyPartDesign`.
- Rail Pipe: a profile face that belongs to no solid (SubShapeBinder of a face, a lone face) no longer sends
  the pipe out of its back side: like a sketch, it leaves towards the other profile. A binder or sketch that
  lies on the Body's surface is treated like the Body's own face (outward, end carried into the body, so the
  fuse no longer splits or comes out empty). A single-face object picked in the tree is accepted.

## 0.1.0 (2026-10-29)

First release. Rail Pipe / Rail Groove moved here from FcSubDModelerWB.

- **Rail Pipe / Rail Groove**: PartDesign features (FeatureAdditivePython / FeatureSubtractivePython) that sweep a
  flat face or closed sketch along a guide curve to a second profile or a free end and fuse it into / cut it out
  of the Body. Properties: *GuidePoints*, *Tension*, *EndScale*, *Reversed*.
- On-screen guide editing (double-click): Move gizmo or direct drag, span selection with *Add point* at the
  clicked spot, *Delete point*, *Move neighbors* (cable) with *Elasticity*, X / Y / Z of the selected point,
  native PartDesign preview (green / red, translucent), fast preview while dragging, smooth sweep on release.
- Robust sweep: C1 guide spline, ends carried slightly past body faces, auxiliary spine for a wobble-free seam,
  fallbacks through several frame modes, boolean result checked by volume.
- Buttons in PartDesign's *Part Design Modeling Features* toolbar and a *PartDesign Add-ins* workbench.
  English / Turkish interface.
