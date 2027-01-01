# Pimp My FreeCAD

Extra modeling tools for FreeCAD's **PartDesign** and **Part** workbenches. In a Body they are real PartDesign steps (like
Pad or Pocket): they recompute with the Body, later steps (fillets, pockets) build on them and the result exports to STEP.
Magic Pad is Pad and Pocket in one tool with a draggable arrow, Magic Fillet rounds edges with one or a changing radius. Rail Pipe and Magic Loft also make standalone solids in the Part workbench. The tools are in a small *Pimp My FreeCAD*
workbench. They can also appear in PartDesign's and Part's own toolbars: this is off by default, and the workbench asks once,
the first time you open it.

Requires **FreeCAD 1.0 or newer** (developed on 26.3, tested on 1.0.0 and 1.1.3). It needs numpy, which FreeCAD normally
includes. **Body Sweep** (experimental) also needs **scipy** and **shapely**, and Magic
Pad's *Up to body* mode needs **shapely**. Everything else works without them.

## Rail Pipe / Rail Groove

<p>
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/rail-pipe-manifold.webp" width="49%" alt="Four Rail Pipes joining a motor body to a collector">
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/rail-pipe-edit.webp" width="49%" alt="Editing a Rail Pipe guide on screen with the Move gizmo">
</p>

Sweeps a profile along a guide curve and adds it to the Body (**Rail Pipe**) or cuts it out (**Rail Groove**).

- **Profiles:** select one or two **flat faces**, **closed edges** (a circular edge or a closed flat loop) or
  **closed sketches** (click a sketch edge or pick the
  sketch in the tree). Two profiles: the start profile blends into the end profile. One profile: the pipe ends
  free; *EndScale* sizes the free end. An empty Body works too (the pipe becomes its first solid).
- **Draw your own path:** add an open sketch or curve to the selection and the profiles follow it instead of the guide points.
  Each profile keeps its place relative to the path (through its centre, a corner or beside it). Sharp corners are mitred,
  straight pieces get flat faces. Set or remove it under *Path* in the panel.
- **Guide curve:** leaves the start profile perpendicular and (with two profiles) enters the end profile
  perpendicular, passing through *GuidePoints*. *Tension* (0 smooth .. 1 straight between points) tightens it;
  uneven point spacing does not make it bulge. *Reversed* flips the start direction.
- **Edit on screen:** double-click the feature. The previous solid stays visible and the pipe is drawn as a light
  green (pipe) or red (groove) translucent mesh around the yellow guide curve. No solid is computed while you
  edit, so dragging stays fluid (~20 ms per step); the real, smooth pipe is computed once when you press **OK**.
  - Click a yellow point and move it with the **Move gizmo** (arrows: along X / Y / Z, squares: in a plane, cube:
    in the screen plane) or drag the point itself. The white end points belong to the profiles and stay put.
  - Click the curve to pick a span: *Add point* puts a point exactly where you clicked. *Delete point* removes the
    selected one.
  - *Move neighbors*: the guide follows the dragged point like a cable; *Elasticity* 0 = chain (lengths kept) ..
    1 = rubber band.
  - The task panel also has the selected point's X / Y / Z, *Tension*, *End scale* and *Reversed*.
  - **OK** computes the pipe and keeps the changes as one undo step, **Cancel** reverts them.
  - *Shell* (under *Options*) makes the pipe hollow with open ends and the given *Wall thickness*. Use this
    instead of PartDesign Thickness, which is unreliable on swept surfaces.
- **Several pipes, faster:** with *Rail Pipe in its own Body* switched on (checkable button next to Rail Groove,
  also under *Options* in the task panel) each new pipe gets its own Body; its profiles are bound with
  SubShapeBinders, so the pipes don't recompute and fuse together on every change. Fuse the Bodies later if you
  need one solid.
- **Part workbench:** the Rail Pipe button is at the end of the Part Tools toolbar. There the pipe is a standalone solid
  outside any Body (profiles can be faces or sketches of any object, read in global coordinates); add it to or
  cut it from a shape with Part Fuse / Cut. Editing on screen works the same way.

Limits of this first version: the profile is the start face's / sketch's outer outline (holes are ignored), no
scale per guide point yet.

## Magic Loft / Magic Loft Cut

<p>
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/magic-loft-star.png" width="49%" alt="Magic Loft from a circle through star-shaped sections">
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/magic-loft-zebra.png" width="49%" alt="Magic Loft with automatic guides and zebra stripes">
</p>

A clean loft through two or more closed profiles, added to the Body (**Magic Loft**) or cut out (**Magic Loft Cut**).
It builds one low-pole surface instead of a dense sweep: fast, and made to take PartDesign Thickness and export to STEP.

- **Profiles:** select flat faces, closed sketches, Binders or closed edge loops; a loop may be **non-planar** (a parting
  line, for example). They are ordered automatically; *Up* / *Down* change the order. Seams and corners are matched
  automatically. For a section in the middle, select one more profile.
- **Guides:** open sketches or curves in the selection become guides, and each separate open chain in a sketch is one
  guide. A guide must touch every profile, otherwise the feature reports which one is how far away. With
  **Draw ready guides** on, automatic guides appear instead (4 by default, *Number of guides* changes it and rebuilds
  them); the selected guides stay in the list, unused, until you switch it off.
- **Start / end constraints:** *Free*, *Normal to profile* or *Tangent to face* per end, with a strength. An end on a
  solid's face starts as Normal, a sketch end as Free.
- **Edit on screen:** double-click the feature (the panel also opens right after creating one). Move the yellow points
  of the automatic guides with the Move gizmo, add and delete points, use *Move neighbors* (one point at a time).
  Ctrl+click selects several points, which move and delete together. **Mirror move** (two points selected): the first
  selected point is the base, the other snaps to its mirror about the loft axis in a plane perpendicular to the view, and
  from then on they move symmetrically; changing the selection or rotating the view turns it off. After a move the points
  of a guide are spread along it by their distances (chord length), so symmetric points give symmetric guides. Drag the green **connector** dots to fix a twist;
  they snap to edge ends and midpoints (hidden with selected guides, which set the matching themselves). While dragging you see a
  light mesh; on release the real surface; *Zebra* shows reflection stripes on it. The solid is computed on **OK**.
- **Guide influence:** how far a guide acts sideways. A larger value lifts a broader area instead of a narrow ridge
  (new features start at 2 x; features saved earlier keep 1 x, so their shape doesn't change until you raise it).
- **Part workbench:** a standalone solid outside any Body. *New Magic Lofts in their own Body* in the panel works like Rail Pipe's own
  option, but is set separately.

Limits: a **corner-to-round** transition (hexagon to circle) gets no wall from PartDesign Thickness and no error from it;
the feature warns about it. Cut the inside with a Magic Loft Cut from inset profiles instead. Close loft, a centerline,
curvature (G2) ends and open profiles are not available.

**Section smoothing:** a line-to-arc joint is tangent, but its curvature jumps, and the one-piece surface ripples around it (Zebra
shows this as corners in the stripes). *Section smoothing* in the panel filters such a profile, up to the deviation you set. At 0 the
sketch is followed exactly. Circles, single curves and profiles with sharp corners do not change.

## Magic Pad

Pad and Pocket in one tool. Select a closed sketch (holes and several separate regions are fine) or a flat face of a
Body and press **Magic Pad**. Pull the arrow out of the solid to add material, push it into the solid to cut: the preview
is green or red and changes colour as it crosses zero. **Double-click the arrow** to flip the direction. Click the orange
value next to the arrow to type a length; the panel fields take FreeCAD expressions (fx).

- **Extent:** *Length*, *Two lengths*, *Symmetric*, *Through all*, *Up to body*, *Up to first face*, *Up to last face*,
  *Up to face* and *Up to shape*. For the last two press *Select...* and click the face or solid in the 3D view.
- **Up to body** stops every point where it first meets the Body, so a pad from a sketch to a hollow tube, onto a seam or
  with a profile wider than the target works. The part of the profile that misses is cut off or goes to *Length*.
  *Up to shape* does the same with another solid or Body.
- **Up to face** extends the chosen face: a plane without limit, a cylinder or cone along its axis, a sphere or torus to
  the full surface. *Up to first face* finds the first face hit, *Up to last face* goes through the Body to where it
  leaves it last.
- **Operation:** *Auto* adds or cuts by direction; choose *Add* or *Cut* when the direction does not tell it right.
- **Taper and twist** work in every mode (twist around the profile centre or the sketch origin, optional ease in / out).
- **Several faces:** select neighbouring flat faces (Ctrl) to push or pull them together; each moves along its own normal
  and the corners close sharp. *Side walls* follow the neighbouring faces or stand perpendicular like a Pad.
- **Direction:** face normal, the average of the selected faces, or a custom straight edge, flat face or datum axis.
- **Part workbench:** outside a Body, Magic Pad makes only the pulled solid, like Extrude; add or cut it with Part Fuse /
  Cut. The solid of the selected face is its *Reference* (not changed): the outward side and the Up to modes use it.
- **Fast:** while you drag there is no boolean, only the volume to add or cut; the lines where it meets the Body appear
  when you release the arrow. The solid is computed on **OK**, one undo step.

Limits: twist and taper rebuild the side faces, so turning them on or off can break fillets and sketches attached to
those faces. The boolean still runs in FreeCAD's process; a separate safe worker is planned.

## Magic Fillet

<p>
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/magic-fillet-cutting-planes.png" width="80%" alt="Magic Fillet with a changing radius between two cutting planes, with its panel">
</p>

Rounds edges of a Body, with one radius or with a radius that changes along the edge. Press **Magic Fillet** and click the
edges in the 3D view, or select edges or faces first. Edges that run smoothly into each other count as one.

- **Arrows:** one on each side of the edge, at the place where the ball touches the face. Drag either one, click the orange
  value to type a radius, or use the panel field (it takes FreeCAD expressions, fx).
- **Changing radius:** double-click the edge to put a radius point there and drag its arrow; drag the point to slide it along
  the edge. Between the points the radius changes smoothly, without overshooting.
- **Loop:** a small button next to the edge you clicked selects the whole loop, then the loop of the other face. The panel
  lists every edge; Delete removes the selected ones.
- **Radius larger than the face:** the edge where the shorter face ends stays where it is, the ball touches it and stays
  tangent to the other face. If the next face turns towards the ball, or the face runs on smoothly, the ball rolls on to it.
  *Largest smooth radius* in the panel is the limit up to which both faces are tangent, *Apply* sets it.
- **Corner on the rim:** where a boss reaches the rim of the face it stands on, with a corner or a tangent point, that face is
  taken as if it went on and the fillet is trimmed by a wall that rises from the rim along the upright edges of the boss, straight
  or slanted. The fillets meet exactly on the upright edge.
- **Extended corner:** on an outer edge the two faces are taken as if they went on. A pocket or groove inside the rounded corner does
  not matter as long as the ball still touches both faces somewhere, and a floor at the end of the edge, also a rounded one, is
  extended and ends the fillet.
- **Only the selected segment:** a fillet normally follows the edges that run smoothly on from the one you clicked. With this box ticked
  it stays on the edges in the list and ends square at their ends. *Extended* next to it lets the fillet of an outer edge run straight on past
  both ends, so it also cuts the rounded sides, until the body ends or a wall comes. It needs at least one flat face at the edge.
- **Cutting planes:** *Pick plane* takes a flat face, a datum plane or an origin plane. With one plane the fillet is made on one side
  of it, with two planes between them, and the edge stays sharp outside; *Other side* swaps that. Only the part of the body between the
  planes is calculated, so a difficult place outside cannot spoil the result. When a plane moves, the fillet follows.
- **Floor that runs out:** in an inner corner whose flat floor narrows to nothing, or stops at a hole, the fillet is trimmed by walls
  that rise along the floor's outline.
- **Two edges facing each other:** half the width gives a full round, more gives a pointed ridge.
- **Difficult places:** edges that run out to nothing against a round wall, the seam line of a cylinder in the way, and inner
  corners around a rib are solved without FreeCAD's fillet where that one fails.
- **Later steps:** the new faces take their names from the edges and the others keep theirs, so sketches and later steps stay
  attached when the model changes. Linear and Polar Pattern and Mirrored copy the fillet.

Limits: a changing radius only works up to the largest smooth radius, and not on edges that run out. Edges that are partly
inner and partly outer along one smooth chain, and seams of cones, are not supported. A new step inserted before the fillet can
detach steps after it. On FreeCAD 1.0 and 1.1 the new faces get no topological names, so later steps can lose their place there when
the model changes. The fillet is calculated in a separate process, so a radius
that crashes or hangs the geometry kernel does not close FreeCAD; it gives a message or the best valid result, sometimes after up to
a minute. A result whose strict check did not finish is reported in the Report view and cannot be patterned by itself.

## Dome

<p>
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/dome-bullet.png" width="32%" alt="Dome on a cylinder end, bullet shape">
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/dome-d-shape.png" width="32%" alt="Dome on a D-shaped Pad with sharp corners">
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/dome-slot.png" width="32%" alt="Dome on a rounded slot outline">
</p>

Raises a flat face into a cap that runs tangent into the faces around it, like the Dome command in other CAD systems.
Select one flat face of a Body and press **Dome**. The panel has *Height*, *Reversed* (cut into the solid) and *Tangent to
steep walls*, and the real solid updates as you change them. **OK** keeps it as one undo step; **Cancel** reverts it and
removes a new feature. The panel shows the measured tangent error.

- **Walls all around** (a plain or tapered Pad, a chamfer, a cylinder end): the dome starts along the walls at their own
  slope and rises to the top like a bullet, with an exact height. The error is 0 degrees on vertical walls, cones and flat
  chamfers, and about 0.01 degrees on a 12 degree tapered Pad with a curved outline. Sharp corners run up to the top as
  ridges. It needs every neighbour at least 30 degrees from the face, an outline fully visible from its centre and no holes.
  With *Tangent to steep walls* off you get a smooth bump instead, with a free slope at the walls.
- **Filleted top edges:** the neighbour is horizontal, so the surface starts flat and rises in a gentle S (under 0.01
  degrees). Curved, concave and sharp-cornered outlines and faces with holes work; the dome returns to the face level at
  every hole.
- **Long, sharp outlines** (a wing section): instead of one top point the dome follows a curved ridge along the middle
  of the outline, arched across and along, tangent to the walls and without folds; each pointed end is closed by one cap
  patch. Regular outlines (circle, slot, rounded rectangle) keep the classic single-top dome.

Limits:
- **Mixed edges and holes next to steep walls:** when only some neighbours are steep, or the face has a hole, those edges
  are not tangent. The edge stays sharp and the panel counts it.
- **Too tall on leaning walls:** when the walls would pass the centre before the top, the dome falls back to the smooth bump.
  On a chamfered 80 x 50 top at 60 mm that is 3 degrees off; on a tapered Pad at 400 mm the edges are not tangent.
- **Tapered Pads and STEP:** a tapered Pad with a curved outline came back from STEP with 3 of its 10 faces and no solid,
  with or without a dome. The tapered Pad itself causes this; check the export.
- **Filleted curved edges:** the edge between the dome and its neighbour can fail OCCT's strict BOP check, although the solid
  is valid and exports to STEP. Booleans away from the rim worked in every test.
- **Thickness:** PartDesign Thickness works on smooth outlines. It failed or left the part unchanged on outlines with sharp
  corners.
- **Collisions:** a smooth bump that runs into another part of the solid falls back to a real boolean, which takes seconds.
- **Not available:** a peak moved off-centre with a point, and domes on curved faces.

## Body Sweep / Body Sweep Cut *(experimental)*

<p>
  <img src="https://raw.githubusercontent.com/sedatkrn/PimpMyFreeCAD/extras/images/body-sweep-analytic.png" width="80%" alt="Body Sweep with the Analytic method: a live preview of the swept volume through a block, built from 5 arcs in 0.3 s">
</p>

Sweeps a **solid tool** (any Body or Part solid) along a path and cuts one or more solids with the volume it sweeps, like
SolidWorks' *Sweep Cut* with a body. Select the tool, the path (edges, a wire or a sketch) and the solids to cut, then press the
button. A PartDesign Body gets a light *Body Sweep Cut* step, other solids a Part Cut.

- **Orientation:** *Follow path* turns the tool with the path without twisting (rotation-minimizing frame, so vertical and 3D
  paths and helices work); *World Z up* keeps it upright. **Twist** goes from -360 to 360 degrees.
- **Method:** *Ray-traced* (default) builds the swept envelope without booleans of many copies: rays from
  outside find the surface, and the ends are the tool's own faces that look away from the path. It also handles non-convex tools (L, T,
  hourglass). If it fails it falls back to the exact method, so most shapes finish; if none works, a message says the shape is
  outside the tool's limits. Ray-traced runs in a separate process: FreeCAD stays
  responsive and *Stop* ends it. *Exact* is for convex tools: exact sections along the path, more where the shape changes.
  Both take seconds for most tools, with or without a twist, and give one surface per side of the tool. A path shorter
  than the tool is the weak spot of both.
- **Analytic:** computes the swept surfaces directly from formulas, in seconds. It is selected by itself when the path and
  the tool fit, and otherwise says why it does not apply (it does not fall back). Takes no support face; *Twist* and
  *World Z up* work on open paths with turned tools (cylinders, cones) across the path and with flat-sided prisms along it. Closed
  paths work with turned tools across the path.
  - *2D (planar) paths:* the path is cut into circular arcs and each one is swept exactly by revolving the tool's faces.
    For tools with flat or Z-axis round faces.
  - *3D paths:* every wall is one continuous surface from start to end, calculated from the envelope formulas. For prisms
    along the path (box, L, T, D and stepped ones like a hammer, also with fillets) and for turned tools (cylinder,
    hourglass, screw head) that lie behind the start of the path. The path must be smooth, without bends tighter
    than the tool. Not supported yet: tools with holes, prisms at an angle to the path, turned tools with a flat shoulder,
    and Offset with Round corners (Sharp works). Convex corners of the walls carry a 0.01 mm chamfer.
- **Move the tool along the path:** a slider and a play button show the tool travelling along the path, with its real
  orientation and twist, also inside the block. It is only a picture made from a coarse mesh; nothing is computed or changed.
- **Preview:** with *Analytic* and *Exact* the swept solid appears see-through by itself and follows every change of the
  inputs; *Stop* ends a long calculation. Press OK to make it the result and cut the bodies. *Ray-traced* waits for *Compute*.
- **Offset:** clearance. The swept volume grows by this much on every side, so a channel can be wider than the part that runs
  through it (Round or Sharp corners; negative shrinks).
- Experimental: rings with through-holes and very thin or odd shapes may fall back to a coarser result or fail. Cylinders, boxes
  and hourglass-like tools are the tested cases. Needs scipy and shapely.

## Curve on Surface

Lays the lines and curves of a sketch onto a solid: the result is a curve that lies exactly on the surface and follows the sketch
and the solid when they change. Select the sketch (or some of its edges), then the solid or its faces, and press the button.

- **Wrap** bends the sketch around a cylinder, or around a wall of cylinders and flat faces, like a label: every length stays as
  drawn, and the curve runs on from face to face. The sketch plane must be parallel to the axis; it may stand off the solid,
  touch it or pass through it. On a cylinder the sketch touches where the cylinder is nearest to it; on other walls the
  sketch's origin stays straight across from its place.
- **Project** throws the sketch straight onto any faces, along its normal. Seen from the front it looks as drawn; on slopes it is
  longer than the sketch. Parts beyond the faces are left out, and the panel says so.
- **Trace of a cut** (*Section*): the sketch cuts right through the solid like a knife, along its normal. The trace runs round the
  front, the sides and the back: a closed curve, if the sketch is as wide as the solid or wider. If it ends inside the solid the
  trace stays open and the panel says so. A closed sketch gives one closed curve on the front and one on the back.
- **Other side of the solid** (Wrap and Project) puts the curve on the far side.
- Wrap is chosen by itself where it fits. The curve can serve as a path or guide for other tools.

## Matcap

The *Matcap* drop-down button shows Part and PartDesign shapes in a Clay, Plastic, Black plastic, Ceramic or Metal look, or turns
the look off. It is display only: the document does not change and STEP export is not affected. It is off every time FreeCAD
starts, so the add-on never touches a document's scene graph on its own. A matcap replaces the object's own colour;
selected and preselected faces still show FreeCAD's highlight colours. Meshes are not included.

*Matcap with FreeCAD lights* (a check button next to it) lights the matcap with FreeCAD's own headlight, backlight and fill
light (direction, colour, intensity, on / off, from Preferences > Display > 3D View) instead of the matcap's studio light.
A change in those settings updates the look at once. Zebra, Metal and Draft analysis are not affected.

The same button has two analysis views. *Zebra* shows reflection stripes, which break at a kink. *Draft analysis* opens a small
window for the pull direction and minimum draft, and colours faces by their angle: green has enough draft, yellow too little, red
is an undercut.

## STEP check

Select one or more shapes and press *STEP check*. The window reports whether each is valid and closed, its largest tolerance, very
short edges, and what comes back after a test export: solids, faces, edges, volume and bounding box. The shapes do not change, and the
temporary STEP file is deleted. A strict-check warning can appear on a sound solid that still exports correctly.

## FreeCAD 1.0 and 1.1

The tools work the same as on 26.3, with one exception: Linear and Polar Pattern cannot copy a **Magic Pad cut** or a
**Magic Fillet on outer edges** by itself. The pattern then stops with *Shape of additive/subtractive feature is empty*. Pads and
fillets on inner edges can be patterned.

## Installation

**Addon Manager (custom repository)**
1. *Edit → Preferences → Addon Manager Options → Custom repositories*, add
   `https://github.com/sedatkrn/PimpMyFreeCAD` with branch `main`.
2. Find **Pimp My FreeCAD**, install, restart FreeCAD.

**Manual:** clone or unzip this repository into FreeCAD's user `Mod` folder and restart FreeCAD:
- Windows: `%APPDATA%\FreeCAD\<version>\Mod\PimpMyFreeCAD`
- Linux: `~/.local/share/FreeCAD/<version>/Mod/PimpMyFreeCAD`
- macOS: `~/Library/Application Support/FreeCAD/<version>/Mod/PimpMyFreeCAD`

**Tools in the PartDesign and Part toolbars:** the first time you open the Pimp My FreeCAD workbench it asks whether
its tools should also appear in the PartDesign and Part toolbars. Change it later with *Pimp My FreeCAD → Show the
tools in the PartDesign and Part toolbars* (takes effect when you switch workbenches).

**Upgrading from 0.5.x:** documents made with earlier versions open as before and are saved in the new format. The
command names now start with `PimpMyFreeCAD_`, so custom toolbars or shortcuts made with the old `PDA_` names have to
be set again. If objects of an old document open without their shape (for example when the add-on folder is a
symlink), use *Pimp My FreeCAD → Relink objects to Pimp My FreeCAD...*: it lists them and links them after you
confirm.

## Language

The tools follow FreeCAD's language (*Preferences → General → Language*): English, **Turkish, German, French,
Spanish, Russian, Serbian (Latin) and Japanese**. Translations are welcome: see
[freecad/PimpMyFreeCAD/resources/translations](freecad/PimpMyFreeCAD/resources/translations/README.md).

## For developers

[docs/OCCT_NOTES.md](docs/OCCT_NOTES.md) collects the OCCT / FreeCAD lessons behind Rail Pipe (sweep frames,
continuity, booleans, fast on-screen previews). Rail Pipe started in
[FcSubDModelerWB](https://github.com/sedatkrn/FcSubDModelerWB), where its guide curve mirrors the SubD modeler's
Rail bridge.

## License

MIT — see [LICENSE-Code](LICENSE-Code) for the code and [LICENSE-Assets](LICENSE-Assets) for the icons and pictures. Code comments are mostly in Turkish (the author's language); the user interface and
documentation are in English.

---

### Türkçe

FreeCAD **PartDesign** ve **Part** için ek araçlar. Body içinde Pad / Pocket gibi gerçek bir adım olarak çalışırlar;
araçlar küçük bir *Pimp My FreeCAD* workbench'indedir. İstenirse PartDesign ve Part araç çubuklarında da görünürler: bu
varsayılan olarak kapalıdır, workbench ilk açıldığında bir kez sorulur. **Body Sweep** (deneysel) ek olarak scipy ve
shapely, Magic Pad'in *Gövdeye kadar* modu shapely paketini ister.

**Rail Pipe / Rail Groove:** bir ya da iki profil (Body'nin düz yüzü ya da kapalı sketch) seçip düğmeye basın.
Profil, yüzlerden dik çıkan bir kılavuz eğri boyunca süpürülür ve Body'ye eklenir (Pipe) ya da oyulur (Groove).
Seçime açık bir sketch ya da eğri de eklerseniz profiller onu izler: yola göre durdukları yeri korurlar, keskin
köşeler gönye olur, düz parçaların yüzleri düz kalır.
Özelliğe çift tıklayınca kılavuz ekranda düzenlenir: sarı noktayı gizmo ile ya da doğrudan sürükleyin, eğriye
tıklayıp *Nokta ekle* ile tam tıkladığınız yere nokta koyun, *Komşular da gelsin* ile kılavuz kablo gibi gelir.
Önizleme PartDesign'daki gibi yeşil / kırmızı yarı saydamdır. **Tamam** tek geri alma adımıdır, **İptal** geri alır.

**Sihirli Loft (Magic Loft) / Sihirli Loft Oyma:** iki ya da daha fazla kapalı profil seçin (düz yüz, kapalı sketch,
Binder, düzlemsel olmayabilen kapalı kenar halkası); seçimdeki açık eğriler rehber olur. *Hazır rehber çiz* açıkken
otomatik rehberler oluşur ve ekranda düzenlenir, seçili rehberler saklanır ama kullanılmaz. Uçlar *Serbest*, *Profile
dik* ya da *Yüzeye teğet* olabilir. Yeşil connector noktaları burulmayı düzeltir, *Zebra* yüzey kalitesini gösterir. İki nokta seçiliyken *Simetrik taşı*: ilk seçilen
nokta bazdır, öteki bakışa dik ve loft ekseninden geçen düzleme göre onun aynasına oturur, sonra ikisi simetrik hareket eder;
seçim değişince ya da görünüm döndürülünce kapanır.
Köşeliden yuvarlağa geçişte PartDesign Thickness et vermez; içini Sihirli Loft Oyma ile boşaltın.

**Kesit yumuşatma:** doğru-yay birleşimi teğettir ama eğriliği bir anda değişir; tek parça yüzey orada dalgalanır (Zebra'da şeritlerde
köşe olarak görünür). Paneldeki *Kesit yumuşatma* böyle bir kesiti verdiğiniz sapma kadar süzer; 0 sketch'i tam izler. Daire, tek eğri ve
köşeli kesit değişmez.

**STEP kontrolü:** şekilleri seçip düğmeye basın. Pencere geçerlilik, kapalılık, en büyük tolerans, çok kısa kenarlar ve deneme aktarımından
dönen katı, yüz, kenar, hacim ve sınır kutusunu raporlar. Şekiller değişmez, geçici dosya silinir.

**Sihirli Pad (Magic Pad):** Pad ve Pocket tek araçta. Body'nin kapalı bir sketch'ini ya da düz yüzünü seçip düğmeye basın;
oku katının dışına çekmek ekler, içine itmek keser (önizleme yeşil / kırmızı). Yönü çevirmek için oka çift tıklayın; okun
yanındaki turuncu değere tıklayıp uzunluk yazabilirsiniz, paneldeki alanlar FreeCAD ifadelerini (fx) kabul eder. Modlar:
Uzunluk, İki uzunluk, Simetrik, Sonuna kadar, Gövdeye kadar (her nokta gövdeye ilk değdiği yerde durur; içi boş tüp ve
geniş profil de olur), İlk yüze kadar, Son yüze kadar, Yüze kadar (seçilen yüz uzatılır) ve Şekle kadar (başka bir katı ya da
gövde). *İşlem* Otomatik yöne göre ekler ya da keser; gerekirse Ekle / Kes seçilir. Eğim (taper) ve burulma (twist) her modda
çalışır. Komşu birkaç yüz birlikte seçilip itilebilir (her biri kendi normaliyle, köşeler keskin birleşir); yön yüz normali,
yüzlerin ortalaması ya da seçilen bir kenar / yüz / eksen olabilir. Sürüklerken boolean yapılmaz, katı **Tamam**'da hesaplanır.

**Magic Fillet:** Body'nin kenarlarını tek yarıçapla ya da kenar boyunca değişen yarıçapla yuvarlatır. Düğmeye basıp kenarlara
tıklayın ya da önce seçin. Kenarın iki yüzünde birer ok var, topun yüze değdiği yerde; hangisini çekerseniz yarıçap değişir. Kenara
çift tıklayınca oraya bir yarıçap noktası konur. Kenarın yanında çıkan *Loop* düğmesi bütün halkayı seçer. Yarıçap yüze sığmazsa önce
biten yüzün kenarı yerinde kalır, top ona dokunur, öteki yüze teğet kalır; yüz yumuşakça sürüyorsa top da yuvarlanmaya devam eder.
Paneldeki *En büyük teğet yarıçap* iki yüze birden teğet kalan sınırı gösterir, *Uygula* onu verir. Karşılıklı iki kenarda genişliğin
yarısı yarım daire, fazlası sivri sırt yapar. Yüz adları korunur; Linear / Polar Pattern ve Mirrored fillet'i kopyalar. *Yalnız seçili
parça* işaretliyse fillet teğet komşulara geçmez, yalnız listedeki kenarlarda kalır; *Uzatılmış* da işaretliyse dış kenarın
iki ucundan düz devam edip yanları da keser. *Kesme düzlemleri* fillet'i iki düzlemin arasında ya da tek düzlemin bir yanında bitirir, dışarıda kenar keskin kalır; *Öteki yan* tersine
çevirir. Değişken yarıçap şimdilik en büyük teğet yarıçapa kadar çalışır.

**Kubbe (Dome):** bir Body'nin düz yüzünü seçip düğmeye basın, *Yükseklik* verin; yüz, kenarlarda komşu yüzlere teğet bir
kubbeye dönüşür, *Ters* katının içine oyar. Çevresi duvarsa kubbe duvarın kendi eğimiyle teğet başlar (mermi biçimi; eğimli
Pad ve pah da olur), keskin köşeler tepeye sırt olarak gider. Fillet'li kenarda düz başlar; iç bükey çizgi ve delikli yüz de çalışır. Kanat kesiti
gibi uzun ve sivri profillerde tek tepe yerine ortadan geçen eğri bir mahya kullanılır: kubbe enine ve boyuna kemerlidir,
duvara teğettir, katlanmaz; sivri uçlar tek bir kapak yamasıyla kapanır. Düzgün profiller klasik tek tepeli kubbede kalır.

**Body Sweep / Body Sweep Cut (deneysel):** bir katı aleti (Body ya da Part) yol boyunca süpürür ve süpürdüğü hacimle bir ya da
birkaç katıyı keser (SolidWorks'teki gövdeli *Sweep Cut* gibi). Aleti, yolu (kenar, wire ya da sketch) ve kesilecek katıları seçip
düğmeye basın. *Yönelim:* *Yolu izle* (burulmasız, dikey ve 3B yollar, helis çalışır) ya da *Dünya Z*; *Burulma* -360..360 derece.
*Yöntem:* *Işın izlemeli* (varsayılan) çok kopya boolean'ı olmadan zarfı kurar; başlangıç ve bitiş kapaklarını ilk / son kesit
düzleminden görünmeyen yüzlerden yapar, dışbükey olmayan aletlerle (L, T, kum saati) de çalışır. Başarısız olursa Tam yönteme düşer;
hiçbiri olmazsa şeklin aracın sınırları dışında olduğunu söyler. *Tam* yöntem yavaştır (dakikalar), dışbükey aletler içindir.
Hesap ayrı süreçte yapılır, FreeCAD donmaz, *Durdur* keser. *Ofset* boşluk verir: süpürülen hacim her yönde o kadar büyür.
Delikli halkalar ve çok ince şekiller başarısız olabilir.

**Yüzeye Eğri (Curve on Surface):** sketch'teki çizgi ve eğrileri katının yüzeyine yapışık bir eğri yapar; sketch ya da katı
değişince eğri de değişir. Sketch'i, sonra katıyı ya da yüzlerini seçip düğmeye basın. *Sar:* sketch silindirin ya da silindir ve
düz yüzlerden oluşan duvarın çevresine etiket gibi sarılır, bütün uzunluklar çizildiği gibi kalır, eğri yüzden yüze sürer; sketch
düzlemi eksene paralel olmalıdır. *İzdüşüm:* sketch kendi normali boyunca herhangi bir yüzeye dümdüz düşürülür; yüzeyin dışında
kalan parçalar atılır ve panel bunu yazar. *Kesim izi:* sketch katıyı bıçak gibi boydan boya keser; ön, yanlar ve arka boyunca
dönen iz, sketch katı genişliğinde ya da daha genişse kapalı bir eğridir. *Katının öbür tarafı* eğriyi arkaya alır.

**Matcap:** açılır düğmeden Part ve PartDesign şekilleri için Kil, Plastik, Siyah plastik, Seramik ya da Metal görünümünü seçin
veya kapatın. Yalnız görünümdür, belge ve STEP değişmez; FreeCAD her açıldığında kapalı başlar. Nesnenin kendi rengi görünmez, seçim
ve ön seçim renkleri görünür. Mesh nesneleri kapsam dışıdır. *Matcap FreeCAD ışıklarıyla* düğmesi açıkken matcap, FreeCAD'in ana, arka ve
dolgu ışığıyla (Tercihler > Görüntü > 3B Görünüm) aydınlatılır; ayar değişince görünüm hemen güncellenir. Aynı düğmede iki analiz görünümü var: *Zebra* yansıma şeritlerini gösterir,
*Kalıp açısı analizi* açılma yönü ve en küçük açı penceresini açar; yeşil açı yeterli, sarı az, kırmızı ters açıdır.
