# Vande Bharat – Chenab Bridge Edition · 3D anamorphic LED setup

Blender 4.2 LTS file (it also opens in newer Blender), with the camera calibrated to the LED in the storyboard.

## LED, from the storyboard (slide 2)

| Face | Size | Pixels at P2.5 (assumed) |
|---|---|---|
| LEFT (long) | 7.0 m × 2.5 m | 2800 × 1000 |
| RIGHT (short) | 4.5 m × 2.5 m | 1800 × 1000 |
| Combined canvas | 11.5 m × 2.5 m | **4600 × 1000** (seam at x = 2800) |

The two faces meet at an outside 90° corner. Both faces end before the white pillar.

## Assumptions to confirm before the final render

| Item | Value used | Where to change it |
|---|---|---|
| Pixel pitch | P2.5 mm | `PITCH_MM` |
| LED bottom above the stall floor | 0.50 m | `LED_Z0` |
| Viewer distance from the corner | 8.0 m on the 45° bisector | `VIEW_DIST`, `VIEW_ANGLE` |
| Eye height | 1.65 m | `EYE_H` |

Change the numbers at the top of `build_anamorphic.py` and run it again. Every camera is recomputed from them.

## How the camera works

One fixed eye (sweet spot) is used for both faces. Each face has its own **off-axis camera** placed at that eye. Its image plane is parallel to the face, and its frustum (lens and shift) passes exactly through the face's four corners. The render from each camera is the exact pixel map for that face.

## Files

* `VandeBharat_Anamorphic_LED_L7m_R4p5m.blend`
  * Scene **CONTENT** holds the 3D world (frame box, tunnel, rails, train, title; shot 01 is frames 1–125, 0–5 s at 25 fps) and **both** LED cameras:
    * `CAM_LED_LEFT_7m_2800x1000` needs resolution 2800×1000 and renders to `renders/left/`.
    * `CAM_LED_RIGHT_4p5m_1800x1000` needs resolution 1800×1000 and renders to `renders/right/`.
    * Blender has one resolution per scene. **Whenever you switch camera, set the matching resolution** (Output Properties → Resolution), or the frame won't fit the face. The camera names carry their resolution as a reminder.
    * Easiest way: in the Text Editor, open `1_SET_LEFT_CAMERA.py` or `2_SET_RIGHT_CAMERA.py` and press Run Script. It sets the camera and the resolution together.
    * `3_RENDER_BOTH_FACES.py` (Run Script) renders the full animation of both faces, each at its own resolution.
    * `CAM_VIEWER` is a plain view from the sweet spot, for blocking the animation.
  * Scene **AUDIENCE_PREVIEW** is a stall mock-up. Its screens play the packed LED renders.
    * `CAM_AUDIENCE` looks from the sweet spot.
    * `CAM_OFFAXIS` looks from a wrong spot, to show how the image distorts.
* `renders/` holds the sample frame 112 (4.5 s), rendered before the track and title fix:
  * the face renders
  * the stitched 4600×1000 canvas
  * the audience views
* `build_anamorphic.py` rebuilds the whole file and renders the sample.
* `stitch_canvas.py` joins the two face renders into the processor canvas.

```bash
python build_anamorphic.py out --offaxis      # with the `bpy` 4.2 module, or:
blender -b -P build_anamorphic.py -- out --offaxis
```

## Rules for the remaining shots

* Do not move the LED cameras or the sweet-spot cameras. Change the parameters and rebuild instead.
* Build the depth behind the screens, in the virtual world at x < 0, y > 0.
* Pop-out elements must overlap the frame band, as the train nose does with the bottom lip. They must stay inside the LED area, or they get cut off.
* Keep text away from the corner seam.
* Make the last frame of the loop (32–35 s) match the opening tunnel frame.
