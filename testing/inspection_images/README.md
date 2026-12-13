# FleetPass Four-Side Vehicle Inspection Testing Dataset

This dataset provides clean, damaged, pickup baseline, and return comparison test imagery for validating FleetPass's OpenCV visual comparison pipeline and manual admin review workflow.

All assets are **synthetically generated from the existing local studio vehicle images** in `frontend/public/vehicles/` (originals remain completely untouched).

## Directory Structure

- `clean/{front,rear,left,right}/` — Clean undamaged baseline views for each side.
- `damaged/{scratches,dents,paint_scuffs,bumper_damage}/` — Synthetic damage overlays (door scratches, front panel dents, colored paint scuffs, rear bumper fractures).
- `pickup/{front,rear,left,right}/` — Pickup baseline photographs.
- `return/{front,rear,left,right}/` — Paired return scenarios including clean return, four-side damage overlays, ambient brightness change, and wrong-vehicle mismatch (`return_front_wrong_vehicle_suv.jpg`).
- `manifest.json` — Scenario mapping and expected comparison assertions.
- Archive: `../inspection_images_dataset.zip`

## Known Computer Vision Limitations (Hackathon Documentation)

- FleetPass uses OpenCV structural/edge/histogram difference heuristics (`ai_inspection_service.py`), **not** a fine-tuned automotive neural damage classifier.
- Strong sunlight shifts, reflections, wet panels, or camera angle offsets (`bright_lighting_variation`) can raise pixel-difference scores and trigger false positives.
- Therefore, **customers are never automatically billed** by CV output alone: all elevated scores or mismatches route into `requires_manual_review = True` for authorized Fleet Admin inspection before any deposit retention or damage charge is applied.
