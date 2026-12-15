import math
import os
import cv2
from pathlib import Path
from ultralytics import YOLO
from db import (
    connect, init_db, is_processed, create_video,
    add_detection, add_video_species, finish_video,
)

DEFAULT_FPS = 30.0


def find_classifier_weights() -> Path:
    """Берёт самый свежий обученный классификатор из runs/classify/my_models/."""
    candidates = list(Path("runs/classify/my_models").glob("*/weights/best.pt"))
    if not candidates:
        raise FileNotFoundError(
            "Не найден обученный классификатор в runs/classify/my_models/*/weights/best.pt"
        )
    return max(candidates, key=lambda p: p.stat().st_mtime)


def get_video_fps(cap: cv2.VideoCapture) -> float:
    """Возвращает адекватный fps или DEFAULT_FPS (защита от nan/0/мусора)."""
    raw_fps = cap.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(raw_fps) or not (0.5 <= raw_fps <= 240.0):
        return DEFAULT_FPS
    return float(raw_fps)


detector = YOLO("yolov8n.pt")
classifier = YOLO(str(find_classifier_weights()))

translations = {
    "tit": "Синица",
    "sparrow": "Воробей",
    "bullfinch": "Снегирь",
    "crow": "Ворона",
    "pigeon": "Голубь",
    "woodpecker": "Дятел",
}


def analyze_full(video_path: Path, conn, video_id: int) -> str:
    print(f"\nАнализируем: {video_path.name}...")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("Не удалось открыть видео")

    # метаданные видео — нужны для timestamp_sec и duration_sec
    fps = get_video_fps(cap)
    frame_total = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0))
    duration_sec = frame_total / fps if fps else 0.0
    # ~2 анализируемых кадра в секунду независимо от fps (15 при 30 fps, 5 при 10 fps)
    frame_step = max(1, round(fps / 2))

    # сбрасываем трекер, чтобы треки не переходили из прошлого видео
    if detector.predictor is not None:
        detector.predictor.trackers = []
    track_map = {}  # сырой id трекера -> локальный id (1..N) внутри видео

    Path("debug/crops").mkdir(parents=True, exist_ok=True)
    Path("debug/first_frames").mkdir(parents=True, exist_ok=True)
    first_frame_saved = False

    frame_count = 0
    used_frames = 0
    found_species = set()

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            # сохраняем первый кадр видео — для диагностики «no_birds»
            if not first_frame_saved:
                cv2.imwrite(
                    f"debug/first_frames/{video_path.stem}.jpg", frame
                )
                first_frame_saved = True

            frame_count += 1
            # трекер обновляем на каждом кадре, чтобы не терять короткие визиты,
            # а классификатор/БД/кропы — только на каждом frame_step-м кадре
            results = detector.track(
                frame, persist=True, tracker="botsort.yaml",
                conf=0.25, verbose=False,
            )
            if frame_count % frame_step != 0:
                continue
            used_frames += 1

            for r in results:
                for box in r.boxes:
                    if int(box.cls) != 14:       # класс «bird» в COCO
                        continue

                    raw_track_id = int(box.id.item()) if box.id is not None else None
                    if raw_track_id is None:
                        track_id = None
                    elif raw_track_id not in track_map:
                        track_map[raw_track_id] = len(track_map) + 1
                        track_id = track_map[raw_track_id]
                    else:
                        track_id = track_map[raw_track_id]

                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    bird_crop = frame[y1:y2, x1:x2]
                    if bird_crop.size == 0:
                        continue

                    detector_conf = float(box.conf.item())

                    cls_results = classifier(bird_crop, verbose=False)
                    probs = cls_results[0].probs
                    top1 = probs.top1
                    conf = float(probs.top1conf.item())
                    if conf <= 0.5:
                        continue

                    names_cls = cls_results[0].names
                    top5 = probs.top5
                    top5conf = probs.top5conf.tolist()

                    species = names_cls[top1]
                    if species == "unknown":
                        # негативный класс: ложное срабатывание детектора
                        continue
                    species_ru = translations.get(species, species)
                    if len(top5) > 1:
                        top2_species = names_cls[top5[1]]
                        top2_conf = float(top5conf[1])
                    else:
                        # в модели всего один класс — второго места нет
                        top2_species = None
                        top2_conf = None
                    found_species.add(species)

                    timestamp_sec = frame_count / fps
                    bbox_w = x2 - x1
                    bbox_h = y2 - y1

                    crop_rel = (
                        f"crops/{video_path.stem}"
                        f"_f{frame_count}_conf{conf:.2f}.jpg"
                    )
                    cv2.imwrite(f"debug/{crop_rel}", bird_crop)

                    add_detection(
                        conn, video_id, frame_count, timestamp_sec,
                        species, species_ru, conf,
                        top2_species, top2_conf, detector_conf,
                        f"{x1},{y1},{x2},{y2}", bbox_w, bbox_h,
                        crop_rel, track_id,
                    )
                    add_video_species(conn, video_id, species, species_ru, conf)
    finally:
        cap.release()

    status = "ok" if found_species else "no_birds"
    finish_video(
        conn, video_id, status, frame_count, used_frames,
        fps, duration_sec,
    )

    if not found_species:
        print("  ❌ ПТИЦ НЕ НАЙДЕНО")
    else:
        species_str = ", ".join(translations.get(s, s) for s in found_species)
        print(f"  ✅ ЕСТЬ ПТИЦА! Вид: {species_str}")
    return status


if __name__ == "__main__":
    conn = connect()
    init_db(conn)

    video_folder = Path("./data")
    files = list(video_folder.glob("*.AVI")) + list(video_folder.glob("*.mp4"))

    if not files:
        print("В папке data нет видеофайлов!")
    else:
        print(f"Найдено видео: {len(files)}")

    for f in files:
        if is_processed(conn, str(f.resolve())):
            print(f"⏭  Пропускаю (уже обработано): {f.name}")
            continue

        video_id = create_video(conn, f)
        try:
            analyze_full(f, conn, video_id)
        except Exception as e:
            print(f"  ⚠️ Ошибка: {e}")
            finish_video(
                conn, video_id, "error", 0, 0, 0.0, 0.0, str(e),
            )

    conn.close()