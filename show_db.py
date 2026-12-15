# show_db.py
from db import connect

conn = connect()

print("=== ВИДЕО ===")
for r in conn.execute("""
    SELECT file_name, status, frames_used, processed_at
    FROM videos ORDER BY processed_at DESC
"""):
    print(f"  {r['file_name']:40s} {r['status']:10s} кадров={r['frames_used']}  {r['processed_at']}")

print("\n=== ВИДЫ (сводка) ===")
for r in conn.execute("""
    SELECT species_ru, SUM(detections) AS total, ROUND(AVG(max_conf), 3) AS conf
    FROM video_species GROUP BY species_ru ORDER BY total DESC
"""):
    print(f"  {r['species_ru']:20s} встреч={r['total']:4d}  ср.уверенность={r['conf']}")

print("\n=== ДЕТЕКЦИИ (последние 10) ===")
for r in conn.execute("""
    SELECT v.file_name, d.frame_number, d.species_ru, d.confidence
    FROM detections d JOIN videos v ON v.id = d.video_id
    ORDER BY d.id DESC LIMIT 10
"""):
    print(f"  {r['file_name']} кадр {r['frame_number']}: {r['species_ru']} ({r['confidence']:.2f})")

conn.close()