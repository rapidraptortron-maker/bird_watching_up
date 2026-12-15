# show_db.py
from db import connect

conn = connect()

print("=== ВИДЕО ===")
for r in conn.execute("""
    SELECT file_name, status, frames_used, fps, duration_sec, processed_at
    FROM videos ORDER BY processed_at DESC
"""):
    print(f"  {r['file_name']:20s} {r['status']:10s} "
          f"кадров={r['frames_used']}  fps={r['fps']}  "
          f"длит={r['duration_sec']}  {r['processed_at']}")

print("\n=== ВИДЫ (сводка) ===")
for r in conn.execute("""
    SELECT species_ru, SUM(detections) AS total, ROUND(AVG(max_conf), 3) AS conf
    FROM video_species GROUP BY species_ru ORDER BY total DESC
"""):
    print(f"  {r['species_ru']:20s} встреч={r['total']:4d}  ср.уверенность={r['conf']}")

print("\n=== ДЕТЕКЦИИ (последние 10) ===")
for r in conn.execute("""
    SELECT v.file_name, d.frame_number, d.timestamp_sec,
           d.species_ru, d.confidence,
           d.top2_species, d.top2_conf, d.detector_conf,
           d.crop_path
    FROM detections d JOIN videos v ON v.id = d.video_id
    ORDER BY d.id DESC LIMIT 10
"""):
    conf = r["confidence"]
    top2_conf = r["top2_conf"]
    margin = f"{conf - top2_conf:.2f}" if top2_conf is not None else "n/a"
    top2_str = (
        f"{r['top2_species']}({top2_conf:.3f})"
        if top2_conf is not None else "n/a"
    )
    ts = f"{r['timestamp_sec']:.1f}" if r["timestamp_sec"] is not None else "?"
    det_conf = f"{r['detector_conf']:.2f}" if r["detector_conf"] is not None else "?"
    print(f"  {r['file_name']} кадр {r['frame_number']} (t={ts}с): "
          f"{r['species_ru']} conf={conf:.3f} "
          f"top2={top2_str} margin={margin} "
          f"det_conf={det_conf} crop={r['crop_path']}")

print("\n=== СПОРНЫЕ ДЕТЕКЦИИ (margin < 0.3) ===")
for r in conn.execute("""
    SELECT v.file_name, d.frame_number, d.species_ru,
           d.confidence, d.top2_conf
    FROM detections d JOIN videos v ON v.id = d.video_id
    WHERE d.top2_conf IS NOT NULL
      AND d.confidence - d.top2_conf < 0.3
    ORDER BY d.confidence - d.top2_conf
"""):
    print(f"  {r['file_name']} кадр {r['frame_number']}: "
          f"{r['species_ru']} ({r['confidence']:.2f}) "
          f"vs top2 ({r['top2_conf']:.2f})")

conn.close()