import json
import random
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageDraw
    HAS_IMAGING = True
except ImportError:
    HAS_IMAGING = False


CONFIDENCE_THRESHOLD = 0.72
MOISTURE_LIMIT = 0.65      # Above this -> wet/soiled contamination -> REJECT
WEIGHT_LIMIT_KG = 1.20     # Above this -> heavy/tangled load -> REJECT


def ensure_sample_images(img_dir: Path) -> list[Path]:
    img_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(
        [p for p in img_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
    )
    if existing:
        return existing

    if not HAS_IMAGING:
        return []

    samples = [
        ("banana_peel_01.png", (215, 190, 45)),
        ("plastic_bottle_02.png", (60, 145, 225)),
        ("greasy_box_03.png", (120, 95, 75)),
        ("apple_core_04.png", (185, 55, 50)),
        ("aluminum_can_05.png", (175, 180, 188)),
    ]
    created = []
    for filename, rgb in samples:
        path = img_dir / filename
        img = Image.new("RGB", (224, 224), rgb)
        draw = ImageDraw.Draw(img)
        draw.rectangle([40, 40, 184, 184], outline=(255, 255, 255), width=3)
        img.save(path)
        created.append(path)
    return created


def analyze_image(image_path: Path, rng: random.Random) -> tuple[str, float]:
    if HAS_IMAGING and image_path.exists():
        with Image.open(image_path).convert("RGB") as img:
            arr = np.asarray(img.resize((64, 64)), dtype=np.float32) / 255.0
        mean_r, _, mean_b = arr[:, :, 0].mean(), arr[:, :, 1].mean(), arr[:, :, 2].mean()
        brightness = float(arr.mean())
        warmth = float(mean_r - mean_b)

        if warmth > 0.14 and brightness > 0.25:
            raw_label = "organic"
            confidence = min(0.97, 0.76 + warmth * 0.6)
        elif mean_b >= mean_r - 0.05 and brightness > 0.20:
            raw_label = "non_organic"
            confidence = min(0.96, 0.75 + abs(mean_b - mean_r) * 0.5)
        else:
            raw_label = "contaminated"
            confidence = round(rng.uniform(0.48, 0.69), 2)

        return raw_label, round(float(confidence), 2)

    name = image_path.stem.lower()
    if any(k in name for k in ("banana", "apple", "peel", "core", "food", "organic")):
        return "organic", round(rng.uniform(0.84, 0.96), 2)
    if any(k in name for k in ("bottle", "can", "plastic", "metal", "paper", "glass")):
        return "non_organic", round(rng.uniform(0.82, 0.95), 2)
    return "contaminated", round(rng.uniform(0.45, 0.68), 2)


def simulate_sensors(label: str, rng: random.Random) -> dict:
    if label == "organic":
        moisture = round(rng.uniform(0.35, 0.62), 2)
        weight_kg = round(rng.uniform(0.08, 0.65), 2)
    elif label == "non_organic":
        moisture = round(rng.uniform(0.02, 0.30), 2)
        weight_kg = round(rng.uniform(0.03, 0.55), 2)
    else:
        moisture = round(rng.uniform(0.50, 0.92), 2)
        weight_kg = round(rng.uniform(0.40, 1.55), 2)
    return {"moisture": moisture, "weight_kg": weight_kg}


def fuse_decision(raw_label: str, confidence: float, sensors: dict) -> tuple[str, str, str]:
    moisture = sensors["moisture"]
    weight_kg = sensors["weight_kg"]

    if confidence < CONFIDENCE_THRESHOLD:
        return "contaminated", "REJECT", f"low_confidence({confidence:.2f}<{CONFIDENCE_THRESHOLD})"
    if moisture > MOISTURE_LIMIT:
        return "contaminated", "REJECT", f"high_moisture({moisture:.2f}>{MOISTURE_LIMIT})"
    if weight_kg > WEIGHT_LIMIT_KG:
        return "contaminated", "REJECT", f"overweight_or_tangled({weight_kg:.2f}kg>{WEIGHT_LIMIT_KG}kg)"

    if raw_label == "organic":
        return "organic", "LEFT", "clean_organic"
    if raw_label == "non_organic":
        return "non_organic", "RIGHT", "clean_non_organic"

    return "contaminated", "REJECT", "flagged_contaminated"


def build_sort_plan(
    image_folder: str = "waste_images",
    output_json: str = "sort_plan.json",
    seed: int = 42,
) -> list[dict]:
    base_dir = Path(__file__).resolve().parent
    img_dir = Path(image_folder)
    if not img_dir.is_absolute():
        img_dir = base_dir / img_dir

    out_path = Path(output_json)
    if not out_path.is_absolute():
        out_path = base_dir / out_path

    rng = random.Random(seed)
    images = ensure_sample_images(img_dir)

    if not images:
        raise RuntimeError(
            "No images found and Pillow/NumPy are not installed. "
            "Put .jpg/.png files inside 'waste_images/' or run: pip install pillow numpy"
        )

    plan = []
    for img_path in images:
        raw_label, confidence = analyze_image(img_path, rng)
        sensors = simulate_sensors(raw_label, rng)
        final_label, bin_dir, reason = fuse_decision(raw_label, confidence, sensors)

        plan.append({
            "item": img_path.name,
            "raw_label": raw_label,
            "label": final_label,
            "confidence": confidence,
            "moisture": sensors["moisture"],
            "weight_kg": sensors["weight_kg"],
            "bin": bin_dir,
            "reason": reason,
        })

    with out_path.open("w", encoding="utf-8") as f:
        json.dump(plan, f, indent=2)

    print(f"Wrote {len(plan)} items to {out_path}")
    for entry in plan:
        print(
            f"  - {entry['item']}: {entry['label']} -> {entry['bin']} "
            f"(conf={entry['confidence']}, moisture={entry['moisture']}, weight={entry['weight_kg']}kg, reason={entry['reason']})"
        )
    return plan


if __name__ == "__main__":
    build_sort_plan()
