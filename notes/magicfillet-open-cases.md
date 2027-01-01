# Magic Fillet: status and next steps (1 Jan 2027)

`main` holds everything below. No release yet.

## Rules in the code now

| Rule | Where | What it does |
|---|---|---|
| Edge kept | `_held`, `_swallow` | the face ends at the same width along the edge: its far edge stays, the ball touches it |
| Three edges | `_three`, `_ringed` | boss with a corner on the rim: a wall rises from the rim along the upright edges and trims the foot fillet |
| Extended corner | `_wedge`, `_corner`, `_cornered` | outer edges: fillet on the extended corner, cut from the body; pockets inside do not matter while the ball still touches both faces |
| Start and end planes | `_between` | floor, cap or round wall at the end of the edge ends the fillet; nothing behind it is touched |
| Just under the limit | `_just_under` | radius exactly as wide as the face: 0.1 % smaller |

The calculation runs in `magicfillet_worker.py`, a process of its own.

## Done on 1 Jan 2027: cutting planes chosen by the user (author's idea)

- One or two planes (flat face, datum or origin plane), properties `CutPlanes` and `CutOtherSide`. One plane: the side of the clicked
  place, otherwise of the longer part. Two planes: between them. *Other side* swaps both.
- `_windowed` in `magicfillet.py`: the part of the body between the planes is cut out, filleted there, and the change is put on the body.
- The planes are endless: on a closed loop they also cut the edge on the opposite side.
- Tried on 24 edges of the difficult models: all pass the strict check, three of them have no fillet at all without the planes.

- Later the same day: *Only the selected segment* and *Extended* (`_segment`, `_extended`, `_long_tool`), floors that run out to nothing
  (`_outlined`), corners whose walls are split by lines (`_profiled`, solved in the cross-section).

## Next: who tightens the tolerances

A body made with Magic Fillet became invalid in memory: edge tolerances of 1e-7 where the saved one has 1e-4, "Unorientable shape" on 11
faces. It starts at a Magic Fillet step, not at the Pocket after it. `_mended` opens the tolerance in a copy before the calculation, so Magic
Fillet works on such a body; the cause is not found. Tried without effect: booleans, slice, fix, sew, tessellate, offset, a Pocket.

## Also: names on FreeCAD 1.0 and 1.1

`Shape.mapShapes` gives no names there, so the faces of a Magic Fillet have none (FreeCAD's own fillet has them). Another way is needed.

## Still open

- First preview: the strips at the ends do not follow the start and end planes, the real faces come some seconds later.
- Disc: the rim alone, without the foot, gives no result on both sides.
- Large bodies (757 faces): most of the time goes into the strict check, 3.7 mm took about 20 s on the test machine.
- Extended corner on a chain of several edges needs one flat face with the others at right angles to it.
- Idea: run several methods at the same time in separate processes.

---

The first notes of the day, most of them solved since:

# Magic Fillet: open cases (31 Dec 2026)

Found by hand testing on FreeCAD 26.3 with `main` at `3d10824`. No code has been changed yet.
The model files stay on the author's computer, in `test-betikleri/magicfillet/sivri-uc-31-aralik`.

## 1. Edge that runs out at a tangent point

A disc (R60) carries a slot-shaped boss (end radius 25) that touches the rim from inside at (60, 0) and (-60, 0), so the flat
face between them narrows to nothing.

- **Rim alone or foot of the boss alone:** no result, OCCT fails too.
- **Wanted:** the foot of the boss stays fixed, the ball touches it and stays tangent to the disc wall. The strip narrows to the
  tangent point. With face width `w` and radius `r`, the depth on the wall is `sqrt(2*r*w - w*w)`. For 7.87 mm the narrowing
  starts about 26 mm before the point.
- **Preview is wrong here:** `_held_arc` is only used where the face has the same width along the edge (`Frame.even`), so the
  arc is cut off instead.
- **Largest smooth radius is misleading:** it looks at the middle of the edge only (4.74 mm here).

## 2. Rim and foot together

| Case | Result |
|---|---|
| One side, 3 to 7.87 mm | valid, strict check clean |
| Both sides in one fillet | 4.74 and 6 mm: valid with a flaw; 3 and 7.87 mm: no result |
| One side after the other, 5 mm | works in either order |
| One side after the other, 4.29 mm | works with the -Y side first, no result with the +Y side first |

- FreeCAD crashed on the second side. A headless run crashed inside OCCT, in `ChFi3d_Builder::PerformIntersectionAtEnd`.
- **Order of the edges matters:** rim first (what selecting the face gives) is 1.3 mm3 from the expected volume, foot first
  9.3 mm3.
- **Works in a prototype:** make each side on the original body, cut both at the plane through the tangent points and join the
  halves. Clean at 4.29 and 6 mm.
- The tips stay loose: vertex tolerance 0.46 to 0.76 mm.
- A simplified disc and slot built from scratch does not show the 4.29 mm failure. The original model is needed.

## 3. Triangle whose corners lie on the rim

A tapered triangular boss stands on an R30 cylinder, its three corners exactly on the rim.

- **Foot edges:** 1, 2.89 and 7 mm are clean. 7.2 and 10 mm ended in heap corruption inside the process. 7.37 and 7.95 mm did not
  finish in 20 s, but those runs were forked, so the wait may come from the test itself. 15 mm gives an invalid solid.
- **Preview:** at 2.89 mm only 4 of 25 sections are drawn, at 7 mm all of them.
- **Side faces selected (foot, upright and top edges):** the result ties itself to the old sharp corner on the rim and curls there.
- **Rule to add (author's idea):** round the corner first, then run the foot around the rounded corner. The foot then stays inside
  the rim: 29.75 of 30 mm at a radius of 2, 29.12 at 7. Vertex tolerance at the corners is 0.0001 mm.
- **Prototype:** round the uprights and top on the boss alone, fillet the foot on a wide plate, cut the plate away and join the
  boss to the body. Valid single solid at 2, 2.89, 5 and 7 mm. The strict check still reports a flaw that comes from the foot.

## 4. Body valid on disk, invalid in memory

During the session four torus faces of an earlier fillet became invalid in the open document, while the saved file was fine. Magic
Fillet then refused every radius. The cause is not known. Heap corruption in OCCT (case 3) is a suspect, not proven.

## 5. Flat face drawn as a loose rectangle

Display only, the solid is valid. Near a tangent point the chords of the two arcs cross and the face cannot be meshed. It depends on
the exact split of the arcs: Deviation 0.01 fixed it once, and 0.05 was fine on another run.

## Order of work

1. Run risky fillets in a separate process, so a kernel crash does not take FreeCAD down.
2. Give OCCT the edges in the better order, and try the other order when one fails.
3. Both sides at once, with the halves method.
4. Corner first, then the foot around it.
5. Single edge that narrows to a point, with a correct preview.
6. Say so when the body underneath is invalid, tighten loose tips, refine the display when a face is not meshed.
