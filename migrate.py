# migrate.py — запустить ОДИН раз для обновления существующей БД
from db import connect

MIGRATIONS = [
    "ALTER TABLE videos ADD COLUMN fps REAL",
    "ALTER TABLE videos ADD COLUMN duration_sec REAL",
    "ALTER TABLE detections ADD COLUMN timestamp_sec REAL",
    "ALTER TABLE detections ADD COLUMN crop_path TEXT",
    "ALTER TABLE detections ADD COLUMN top2_species TEXT",
    "ALTER TABLE detections ADD COLUMN top2_conf REAL",
    "ALTER TABLE detections ADD COLUMN detector_conf REAL",
    "ALTER TABLE detections ADD COLUMN bbox_w INTEGER",
    "ALTER TABLE detections ADD COLUMN bbox_h INTEGER",
    "ALTER TABLE detections ADD COLUMN track_id INTEGER",
]

conn = connect()
for sql in MIGRATIONS:
    try:
        conn.execute(sql)
        print("ok:", sql.split("ADD COLUMN ")[1])
    except Exception as e:
        if "duplicate column" in str(e).lower():
            print("уже есть:", sql.split("ADD COLUMN ")[1])
        else:
            raise
conn.commit()
conn.close()
print("\nМиграция завершена.")