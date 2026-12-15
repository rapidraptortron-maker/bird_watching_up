# db.py
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path("birds.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path    TEXT UNIQUE NOT NULL,
    file_name    TEXT NOT NULL,
    processed_at TEXT NOT NULL,
    frames_read  INTEGER,
    frames_used  INTEGER,
    fps          REAL,
    duration_sec REAL,
    status       TEXT NOT NULL,
    error_msg    TEXT
);
CREATE TABLE IF NOT EXISTS detections (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id      INTEGER NOT NULL,
    frame_number  INTEGER NOT NULL,
    timestamp_sec REAL,
    species       TEXT NOT NULL,
    species_ru    TEXT,
    confidence    REAL NOT NULL,
    top2_species  TEXT,
    top2_conf     REAL,
    detector_conf REAL,
    bbox          TEXT,
    bbox_w        INTEGER,
    bbox_h        INTEGER,
    crop_path     TEXT,
    track_id      INTEGER,
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS video_species (
    video_id     INTEGER NOT NULL,
    species      TEXT NOT NULL,
    species_ru   TEXT,
    detections   INTEGER NOT NULL,
    max_conf     REAL NOT NULL,
    PRIMARY KEY (video_id, species),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);
"""


def connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def is_processed(conn: sqlite3.Connection, file_path: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM videos WHERE file_path = ? AND status != 'error'",
        (file_path,),
    ).fetchone()
    return row is not None


def create_video(conn: sqlite3.Connection, file_path: Path) -> int:
    """Создаёт запись (или возвращает id, если уже была запись)."""
    cur = conn.execute(
        """INSERT INTO videos (file_path, file_name, processed_at, status)
           VALUES (?, ?, ?, 'processing')
           ON CONFLICT(file_path) DO UPDATE SET
             processed_at = excluded.processed_at,
             status       = 'processing',
             error_msg    = NULL""",
        (str(file_path.resolve()), file_path.name, datetime.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    # после upsert пригодится выборка id
    row = conn.execute(
        "SELECT id FROM videos WHERE file_path = ?", (str(file_path.resolve()),)
    ).fetchone()
    return row["id"]


def add_detection(
    conn, video_id: int, frame_number: int, timestamp_sec: float,
    species: str, species_ru: str, confidence: float,
    top2_species: str, top2_conf: float, detector_conf: float,
    bbox: str, bbox_w: int, bbox_h: int, crop_path: str,
    track_id: int | None = None,
) -> None:
    conn.execute(
        """INSERT INTO detections
           (video_id, frame_number, timestamp_sec, species, species_ru,
            confidence, top2_species, top2_conf, detector_conf,
            bbox, bbox_w, bbox_h, crop_path, track_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (video_id, frame_number, timestamp_sec, species, species_ru,
         confidence, top2_species, top2_conf, detector_conf,
         bbox, bbox_w, bbox_h, crop_path, track_id),
    )

def add_video_species(conn, video_id: int, species: str, species_ru: str, confidence: float) -> None:
    conn.execute(
        """INSERT INTO video_species (video_id, species, species_ru, detections, max_conf)
           VALUES (?, ?, ?, 1, ?)
           ON CONFLICT(video_id, species) DO UPDATE SET
             detections = detections + 1,
             max_conf   = MAX(max_conf, excluded.max_conf)""",
        (video_id, species, species_ru, confidence),
    )


def finish_video(conn, video_id: int, status: str,
                 frames_read: int, frames_used: int,
                 fps: float, duration_sec: float,
                 error_msg: str | None = None) -> None:
    conn.execute(
        """UPDATE videos
           SET status = ?, frames_read = ?, frames_used = ?,
               fps = ?, duration_sec = ?, error_msg = ?
           WHERE id = ?""",
        (status, frames_read, frames_used, fps, duration_sec, error_msg, video_id),
    )
    conn.commit()