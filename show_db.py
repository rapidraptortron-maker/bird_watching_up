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
    SELECT COALESCE(d.species_ru, d.species) AS species_ru,
           COUNT(DISTINCT CASE
               WHEN d.track_id IS NOT NULL THEN v.id || ':' || d.track_id
               ELSE 'row:' || d.id
           END) AS individuals,
           COUNT(*) AS total,
           ROUND(AVG(d.confidence), 3) AS conf
    FROM detections d
    JOIN videos v ON v.id = d.video_id
    GROUP BY COALESCE(d.species_ru, d.species)
    ORDER BY total DESC
"""):
    print(f"  {r['species_ru']:20s} особей={r['individuals']:3d}  "
          f"детекций={r['total']:4d}  ср.уверенность={r['conf']}")

print("\n=== ОСОБИ / ВИЗИТЫ (треки) ===")
rows = list(conn.execute("""
    SELECT v.file_name,
           d.track_id,
           COALESCE(d.species_ru, d.species) AS species_ru,
           COUNT(*) AS detections,
           MIN(d.frame_number) AS first_frame,
           MAX(d.frame_number) AS last_frame,
           MIN(d.timestamp_sec) AS first_ts,
           MAX(d.timestamp_sec) AS last_ts
    FROM detections d
    JOIN videos v ON v.id = d.video_id
    GROUP BY v.id, d.track_id, COALESCE(d.species_ru, d.species)
    ORDER BY v.file_name, first_frame
"""))
if not rows:
    print("  нет данных")
for r in rows:
    track = f"#{r['track_id']}" if r["track_id"] is not None else "без трека"
    first_ts = r["first_ts"] if r["first_ts"] is not None else 0.0
    last_ts = r["last_ts"] if r["last_ts"] is not None else 0.0
    duration = last_ts - first_ts
    if r["first_ts"] is not None and r["last_ts"] is not None:
        time_str = f"t={first_ts:.1f}–{last_ts:.1f}с"
    else:
        time_str = "t=?"
    print(f"  {r['file_name']:16s} особь {track:9s} {r['species_ru']:10s} "
          f"кадры {r['first_frame']}–{r['last_frame']} ({time_str}) "
          f"сидела {duration:.1f}с  детекций={r['detections']}")

print("\n=== ДЕТЕКЦИИ (последние 10) ===")
for r in conn.execute("""
    SELECT v.file_name, d.frame_number, d.timestamp_sec,
           d.species_ru, d.confidence,
           d.top2_species, d.top2_conf, d.detector_conf,
           d.crop_path, d.track_id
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
    track = f"#{r['track_id']}" if r["track_id"] is not None else "n/a"
    print(f"  {r['file_name']} кадр {r['frame_number']} (t={ts}с): "
          f"{r['species_ru']} особь={track} conf={conf:.3f} "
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
