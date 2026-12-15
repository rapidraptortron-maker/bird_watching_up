# prepare_dataset.py — синхронизация my_training_data/<класс>/ -> my_dataset/{train,val}/<класс>/
import hashlib
import shutil
from pathlib import Path

import cv2

SRC = Path("my_training_data")
DST = Path("my_dataset")
MIN_SIDE = 16


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def main() -> None:
    seen = {}
    for p in sorted(DST.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
            seen.setdefault(md5(p), p)

    total_added = 0
    for class_dir in sorted(p for p in SRC.iterdir() if p.is_dir()):
        cls = class_dir.name
        files = sorted(p for p in class_dir.rglob("*") if p.is_file())
        added_train = added_val = skipped_dup = skipped_bad = 0
        valid = []

        for f in files:
            if f.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
                skipped_bad += 1
                continue
            h = md5(f)
            if h in seen:
                skipped_dup += 1
                continue
            im = cv2.imread(str(f))
            if im is None or min(im.shape[0], im.shape[1]) < MIN_SIDE:
                skipped_bad += 1
                continue
            valid.append((f, h))

        for i, (f, h) in enumerate(valid):
            split = "val" if i % 5 == 4 else "train"
            out_dir = DST / split / cls
            out_dir.mkdir(parents=True, exist_ok=True)
            dst = out_dir / f"{cls}_{i:04d}{f.suffix.lower()}"
            shutil.copy2(f, dst)
            seen[h] = dst
            total_added += 1
            if split == "val":
                added_val += 1
            else:
                added_train += 1

        print(
            f"{cls:12s} files={len(files):3d} added: train={added_train:3d} val={added_val:2d} "
            f"dup={skipped_dup} bad={skipped_bad}"
        )

    print(f"\nВсего добавлено: {total_added}")
    print("\nИтог по датасету:")
    for split in ("train", "val"):
        for cls_dir in sorted((DST / split).iterdir()):
            if cls_dir.is_dir():
                n = len([p for p in cls_dir.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}])
                print(f"  {split:5s} {cls_dir.name:12s} {n}")


if __name__ == "__main__":
    main()
