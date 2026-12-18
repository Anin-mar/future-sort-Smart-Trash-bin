# FutureSort Smart Trash Bin
AI-powered smart trash bin classifier with simulated sensor fusion and a 3D Blender (`bpy`) digital twin.

## The Problem (Rethinking Waste)
Single-stream recycling usually fails because of contamination — wet, soiled, or ambiguous items get tossed into clean recycling or organic bins and ruin the entire batch. A naive usual vision-only classifier can misroute uncertain or contaminated items. FutureSort addresses this with a **confidence and contamination gate** that combines visual classification with simulated moisture and weight sensors before deciding whether to route an item left (organic), right (recycling), or into the center **REJECT** chamber. We would measure success by tracking the **contamination interception rate** (percentage of wet/low-confidence items caught by the `REJECT` gate vs. a vision-only baseline) and overall sorting precision.

## How It Works
1. **`classifier.py` (Python):** Analyzes waste images inside `waste_images/`, pairs visual confidence with simulated moisture and weight sensors, and outputs routing decisions to `sort_plan.json`.
   - **Organic (`LEFT`):** Clean organic items above the confidence threshold.
   - **Non-Organic / Recycling (`RIGHT`):** Clean recyclable items above the confidence threshold.
   - **Contaminated (`REJECT`):** Any item flagged for low confidence (`< 0.72`), high moisture (`> 0.65`), or overweight/tangled load (`> 1.20 kg`).
2. **`blender_smart_sort.py` + `futuresort smart trash bin.blend` (Blender 3D Digital Twin):** Reads `sort_plan.json`, animates the motorized tilt-flap to sort each item into the `ORGANIC`, `REJECT`, or `RECYCLING` chamber, and dynamically lights up the center sensor indicator (`FS_AxleBearing`) by status (cyan while scanning, green for organic, blue for recycling, red for reject).

## Repository Files
- `classifier.py` — Standalone Python waste classifier with sensor fusion and JSON export.
- `sort_plan.json` — Generated 6-item routing plan demonstrating `LEFT`, `RIGHT`, and `REJECT` decisions.
- `blender_smart_sort.py` — Blender Python (`bpy`) script driving the 3D Smart Bin animation and `FS_AxleBearing` status LED (a sensor that color changes every different type of rubbish is in).
- `futuresort smart trash bin.blend` — Saved Blender 3D scene of the FutureSort cabinet.

## Sample Output (`sort_plan.json`)
- `apple fruit.jpg` → `organic` → `LEFT` (`conf=0.92`, `moisture=0.36`, `weight=0.24kg`)
- `organic trashes.jpg` → `organic` → `LEFT` (`conf=0.84`, `moisture=0.41`, `weight=0.37kg`)
- `plastic bottle.jpg` → `non_organic` → `RIGHT` (`conf=0.82`, `moisture=0.08`, `weight=0.37kg`)
- `plastic-bags.jpg` → `non_organic` → `RIGHT` (`conf=0.89`, `moisture=0.08`, `weight=0.34kg`)
- `cardboard.jpg` → `contaminated` → `REJECT` (`conf=0.50`, `moisture=0.81`, `weight=1.18kg`)
- `contaminated trashes.jpg` → `contaminated` → `REJECT` (`conf=0.66`, `moisture=0.54`, `weight=0.89kg`)

## How to Run
1. Run `python classifier.py` (uses `Pillow` and `NumPy` if installed; creates sample images in `waste_images/` if empty) to generate `sort_plan.json`.
2. Open `futuresort smart trash bin.blend` in Blender.
3. Run the `blender smart-sort bpy` script in Blender's Text Editor and press **Spacebar** to play the 3D sorting simulation.

## Next Steps
- Replace the lightweight RGB heuristic with a pretrained vision model (e.g., `MobileNetV2` / `YOLO`) trained on labeled waste datasets.
- Deploy to physical hardware (camera + moisture/load-cell sensors + microcontroller-driven tilt flap).
