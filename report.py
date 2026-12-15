# report.py — HTML-отчёт по базе данных птиц
import argparse
import base64
import html
import io
import os
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from db import connect

DEFAULT_OUT = Path("bird_report.html")


def png_to_base64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=120)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def load_data(conn: sqlite3.Connection):
    videos = [dict(r) for r in conn.execute("""
        SELECT v.*, COUNT(d.id) AS det_count
        FROM videos v
        LEFT JOIN detections d ON d.video_id = v.id
        GROUP BY v.id
        ORDER BY v.processed_at
    """)]

    detections = []
    for r in conn.execute("""
        SELECT d.*, v.file_name, v.processed_at
        FROM detections d
        JOIN videos v ON v.id = d.video_id
        ORDER BY v.processed_at, d.timestamp_sec, d.id
    """):
        row = dict(r)
        dt = parse_dt(row.get("processed_at"))
        row["_dt"] = dt
        detections.append(row)

    species_summary = [dict(r) for r in conn.execute("""
        SELECT species, species_ru, COUNT(*) AS total,
               ROUND(AVG(confidence), 3) AS avg_conf,
               ROUND(AVG(detector_conf), 3) AS avg_det_conf,
               COUNT(DISTINCT video_id) AS videos
        FROM detections
        GROUP BY species, species_ru
        ORDER BY total DESC
    """)]

    return videos, detections, species_summary


def build_charts(detections, videos):
    # 1) Детекции по минутам суток (используем время обработки processed_at,
    #    т.к. реальное время съёмки в БД не хранится)
    minute_counts = Counter()
    for d in detections:
        if d["_dt"]:
            minute_counts[d["_dt"].hour * 60 + d["_dt"].minute] += 1

    fig, ax = plt.subplots(figsize=(10, 3.5))
    if minute_counts:
        xs = sorted(minute_counts)
        ys = [minute_counts[x] for x in xs]
        ax.bar(xs, ys, width=2.0, color="#4c78a8")
    ax.set_xlim(0, 24 * 60)
    ax.set_xticks(range(0, 24 * 60 + 1, 120))
    ax.set_xticklabels([f"{m // 60:02d}:00" for m in range(0, 24 * 60 + 1, 120)])
    ax.set_xlabel("Время суток (время обработки видео)")
    ax.set_ylabel("Детекций")
    ax.set_title("Активность по минутам суток")
    ax.grid(axis="y", alpha=0.3)
    chart_minutes = png_to_base64(fig)

    # 2) Тепловая карта: час × день
    hours = list(range(24))
    days = sorted({d["_dt"].date() for d in detections if d["_dt"]})
    grid = [[0] * 24 for _ in days]
    day_index = {day: i for i, day in enumerate(days)}
    for d in detections:
        if d["_dt"]:
            grid[day_index[d["_dt"].date()]][d["_dt"].hour] += 1

    fig, ax = plt.subplots(figsize=(12, max(2.2, 0.5 * len(days) + 1.5)))
    if days:
        im = ax.imshow(grid, aspect="auto", cmap="YlOrRd")
        ax.set_yticks(range(len(days)))
        ax.set_yticklabels([day.strftime("%d.%m.%Y") for day in days])
        ax.set_xticks(hours)
        ax.set_xticklabels([f"{h:02d}" for h in hours])
        for i in range(len(days)):
            for h in hours:
                val = grid[i][h]
                if val:
                    ax.text(h, i, str(val), ha="center", va="center", fontsize=8, color="black")
        fig.colorbar(im, ax=ax, label="Детекций")
    else:
        ax.text(0.5, 0.5, "Нет данных", ha="center", va="center")
        ax.axis("off")
    ax.set_xlabel("Час суток")
    ax.set_ylabel("День")
    ax.set_title("Тепловая карта: час × день")
    chart_heatmap = png_to_base64(fig)

    return chart_minutes, chart_heatmap


def day_summary(detections):
    by_day = defaultdict(list)
    for d in detections:
        if d["_dt"]:
            by_day[d["_dt"].date()].append(d)

    result = []
    for day in sorted(by_day, reverse=True):
        items = by_day[day]
        species = Counter(d.get("species_ru") or d["species"] for d in items)
        minute_counts = Counter(d["_dt"].hour * 60 + d["_dt"].minute for d in items if d["_dt"])
        peak = ""
        if minute_counts:
            peak_min = minute_counts.most_common(1)[0][0]
            peak = f"{peak_min // 60:02d}:{peak_min % 60:02d}"
        result.append({
            "day": day,
            "count": len(items),
            "species": ", ".join(f"{k} — {v}" for k, v in species.most_common()),
            "peak": peak,
        })
    return result


def crop_url(crop_path: str | None, out_path: Path) -> str | None:
    if not crop_path:
        return None
    abs_crop = (Path.cwd() / "debug" / crop_path).resolve()
    if not abs_crop.exists():
        return None
    rel = os.path.relpath(abs_crop, out_path.resolve().parent)
    return Path(rel).as_posix()


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def fmt(v, digits=3):
    if v is None:
        return "—"
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return esc(v)


def build_html(conn, out_path: Path, preset: dict) -> str:
    videos, detections, species_summary = load_data(conn)
    chart_minutes, chart_heatmap = build_charts(detections, videos)
    days = day_summary(detections)

    total_videos = len(videos)
    no_birds = sum(1 for v in videos if v["status"] == "no_birds")
    with_birds = sum(1 for v in videos if v["status"] == "ok")
    errors = sum(1 for v in videos if v["status"] == "error")

    def individual_key(d):
        tid = d.get("track_id")
        if tid is None:
            return (d["video_id"], f"row:{d['id']}")
        return (d["video_id"], int(tid))

    individual_species = {}
    for d in detections:
        key = individual_key(d)
        if key not in individual_species:
            individual_species[key] = d.get("species_ru") or d["species"]
    individuals_total = len(individual_species)
    individuals_by_species = Counter(individual_species.values())

    # --- особи / визиты (треки) ---
    visits_map = defaultdict(list)
    for d in detections:
        visits_map[individual_key(d)].append(d)
    visits = []
    for items in visits_map.values():
        items.sort(key=lambda x: x.get("frame_number") or 0)
        first, last = items[0], items[-1]
        first_ts = first.get("timestamp_sec") or 0.0
        last_ts = last.get("timestamp_sec") or 0.0
        dt = first.get("_dt")
        visits.append({
            "file_name": first["file_name"],
            "track_id": first.get("track_id"),
            "species": first["species"],
            "species_ru": first.get("species_ru") or first["species"],
            "detections": len(items),
            "first_frame": first.get("frame_number"),
            "last_frame": last.get("frame_number"),
            "first_ts": first_ts,
            "last_ts": last_ts,
            "duration": max(0.0, last_ts - first_ts),
            "tod": dt.strftime("%H:%M") if dt else "",
        })
    visits.sort(key=lambda x: (x["file_name"], x["first_frame"] or 0))

    visit_rows = []
    for v in visits:
        track = f"#{v['track_id']}" if v["track_id"] is not None else "—"
        frames = (
            f"{v['first_frame']}–{v['last_frame']}"
            if v["first_frame"] is not None and v["last_frame"] is not None else "—"
        )
        visit_rows.append(
            f'<tr class="visit-row" data-species="{esc(v["species"])}" '
            f'data-video="{esc(v["file_name"])}" data-tod="{esc(v["tod"])}">'
            f'<td>{esc(v["file_name"])}</td>'
            f'<td>{esc(track)}</td>'
            f'<td>{esc(v["species_ru"])}</td>'
            f'<td>{v["detections"]}</td>'
            f'<td>{esc(frames)}</td>'
            f'<td>{v["first_ts"]:.1f}–{v["last_ts"]:.1f} с</td>'
            f'<td>{v["duration"]:.1f} с</td>'
            f'</tr>'
        )
    if not visit_rows:
        visit_rows.append('<tr><td colspan="7">Треков нет</td></tr>')

    # --- строки таблицы детекций ---
    det_rows = []
    for d in detections:
        dt = d["_dt"]
        tod = dt.strftime("%H:%M") if dt else ""
        date_str = dt.strftime("%d.%m.%Y %H:%M:%S") if dt else "—"
        url = crop_url(d.get("crop_path"), out_path)
        thumb = (
            f'<a href="{esc(url)}" target="_blank"><img src="{esc(url)}" loading="lazy" alt="crop"></a>'
            if url else "—"
        )
        species_ru = d.get("species_ru") or d["species"]
        top2 = d.get("top2_species")
        top2_str = f"{esc(top2)} ({fmt(d.get('top2_conf'))})" if top2 else "—"
        if d.get("confidence") is not None and d.get("top2_conf") is not None:
            margin = f"{float(d['confidence']) - float(d['top2_conf']):.2f}"
        else:
            margin = "—"
        ts = fmt(d.get("timestamp_sec"), 1)
        track = f"#{d['track_id']}" if d.get("track_id") is not None else "—"
        det_rows.append(
            f'<tr class="det-row" data-species="{esc(d.get("species"))}" '
            f'data-video="{esc(d["file_name"])}" data-tod="{esc(tod)}">'
            f'<td>{thumb}</td>'
            f'<td>{esc(d["file_name"])}</td>'
            f'<td>{esc(track)}</td>'
            f'<td>{esc(d.get("frame_number"))}</td>'
            f'<td>{ts} с</td>'
            f'<td>{esc(species_ru)}</td>'
            f'<td>{fmt(d.get("confidence"))}</td>'
            f'<td>{top2_str}</td>'
            f'<td>{margin}</td>'
            f'<td>{fmt(d.get("detector_conf"), 2)}</td>'
            f'<td>{esc(date_str)}</td>'
            f'</tr>'
        )
    if not det_rows:
        det_rows.append('<tr><td colspan="11">Детекций нет</td></tr>')

    # --- строки таблицы видео ---
    video_species_map = defaultdict(set)
    for d in detections:
        video_species_map[d["file_name"]].add(d["species"])
    video_rows = []
    for v in videos:
        status = v["status"] or ""
        v_species = " ".join(sorted(video_species_map.get(v["file_name"], ())))
        video_rows.append(
            f'<tr class="video-row" data-status="{esc(status)}" data-video="{esc(v["file_name"])}" '
            f'data-species="{esc(v_species)}">'
            f'<td>{esc(v["file_name"])}</td>'
            f'<td><span class="badge {esc(status)}">{esc(status)}</span></td>'
            f'<td>{esc(v.get("det_count", 0))}</td>'
            f'<td>{esc(v.get("frames_used"))}</td>'
            f'<td>{fmt(v.get("fps"), 1)}</td>'
            f'<td>{fmt(v.get("duration_sec"), 1)}</td>'
            f'<td>{esc(v.get("processed_at"))}</td>'
            f'<td>{esc(v.get("error_msg") or "")}</td>'
            f'</tr>'
        )
    if not video_rows:
        video_rows.append('<tr><td colspan="8">Видео нет</td></tr>')

    # --- сводка по дням ---
    day_rows = []
    for d in days:
        day_rows.append(
            f'<tr><td>{d["day"].strftime("%d.%m.%Y")}</td>'
            f'<td>{d["count"]}</td>'
            f'<td>{esc(d["species"])}</td>'
            f'<td>{esc(d["peak"])}</td></tr>'
        )
    if not day_rows:
        day_rows.append('<tr><td colspan="4">Нет данных</td></tr>')

    species_rows = []
    for s in species_summary:
        sp_ru = s.get("species_ru") or s["species"]
        species_rows.append(
            f'<tr><td>{esc(sp_ru)}</td>'
            f'<td>{individuals_by_species.get(sp_ru, 0)}</td>'
            f'<td>{s["total"]}</td>'
            f'<td>{esc(s["videos"])}</td>'
            f'<td>{fmt(s.get("avg_conf"))}</td>'
            f'<td>{fmt(s.get("avg_det_conf"), 2)}</td></tr>'
        )
    if not species_rows:
        species_rows.append('<tr><td colspan="6">Нет данных</td></tr>')

    # --- справочник временных диапазонов: в HTML фильтруем по времени обработки ---
    species_options = []
    seen_species = sorted({(d["species"], d.get("species_ru") or d["species"]) for d in detections})
    for sp, sp_ru in seen_species:
        species_options.append(f'<option value="{esc(sp)}">{esc(sp_ru)}</option>')

    video_options = []
    for v in videos:
        label = f'{v["file_name"]} ({v["status"]})'
        video_options.append(f'<option value="{esc(v["file_name"])}">{esc(label)}</option>')

    # пресеты из CLI
    presets_attrs = ""
    for key, val in preset.items():
        if val:
            presets_attrs += f' data-preset-{key}="{esc(val)}" '

    html_doc = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Отчёт наблюдения за птицами</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; margin: 24px; color: #1a1a1a; background: #fafafa; }}
  h1 {{ margin: 0 0 4px; font-size: 26px; }}
  h2 {{ margin-top: 28px; font-size: 19px; border-bottom: 1px solid #ddd; padding-bottom: 6px; }}
  .muted {{ color: #666; font-size: 13px; }}
  .cards {{ display: flex; gap: 12px; flex-wrap: wrap; margin: 16px 0; }}
  .card {{ background: #fff; border: 1px solid #e2e2e2; border-radius: 10px; padding: 12px 16px; min-width: 130px; }}
  .card .num {{ font-size: 24px; font-weight: 700; }}
  .card .lbl {{ font-size: 12px; color: #666; }}
  table {{ border-collapse: collapse; width: 100%; background: #fff; font-size: 13px; }}
  th, td {{ border: 1px solid #e2e2e2; padding: 6px 8px; text-align: left; vertical-align: middle; }}
  th {{ background: #f0f2f5; position: sticky; top: 0; }}
  tr:nth-child(even) td {{ background: #fcfcfc; }}
  img {{ max-width: 110px; max-height: 90px; border-radius: 6px; display: block; }}
  .filters {{ display: flex; gap: 14px; flex-wrap: wrap; align-items: end; background: #fff; border: 1px solid #e2e2e2; border-radius: 10px; padding: 12px 16px; }}
  .filters label {{ font-size: 12px; color: #555; display: flex; flex-direction: column; gap: 4px; }}
  select, input {{ padding: 5px 8px; border: 1px solid #ccc; border-radius: 6px; font-size: 13px; }}
  .chart img {{ max-width: 100%; height: auto; border: 1px solid #e2e2e2; background: #fff; border-radius: 8px; }}
  .badge {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; }}
  .badge.ok {{ background: #d9f2dc; color: #176a24; }}
  .badge.no_birds {{ background: #eee; color: #555; }}
  .badge.error {{ background: #fde2e1; color: #a12a24; }}
  .hidden {{ display: none; }}
  .section {{ margin-top: 16px; }}
  .scroll {{ max-height: 560px; overflow: auto; }}
</style>
</head>
<body{presets_attrs}>
  <h1>🐦 Отчёт наблюдения за птицами</h1>
  <div class="muted">Сформирован: {datetime.now().strftime("%d.%m.%Y %H:%M:%S")} · Источник: birds.db</div>

  <div class="cards">
    <div class="card"><div class="num">{total_videos}</div><div class="lbl">всего видео</div></div>
    <div class="card"><div class="num">{with_birds}</div><div class="lbl">с птицами</div></div>
    <div class="card"><div class="num">{no_birds}</div><div class="lbl">без птиц</div></div>
    <div class="card"><div class="num">{errors}</div><div class="lbl">ошибок</div></div>
    <div class="card"><div class="num">{individuals_total}</div><div class="lbl">особей / визитов</div></div>
    <div class="card"><div class="num">{len(detections)}</div><div class="lbl">детекций (кадров)</div></div>
  </div>

  <h2>Сводка по дням</h2>
  <table>
    <tr><th>День</th><th>Детекций</th><th>Виды</th><th>Пик активности</th></tr>
    {''.join(day_rows)}
  </table>
  <div class="muted">Время суток берётся из processed_at (время обработки видео), т.к. реальное время съёмки в БД не хранится.</div>

  <h2>Сводка по видам</h2>
  <table>
    <tr><th>Вид</th><th>Особей</th><th>Детекций (кадров)</th><th>Видео</th><th>Ср. уверенность</th><th>Ср. det_conf</th></tr>
    {''.join(species_rows)}
  </table>

  <h2>Графики активности</h2>
  <div class="chart"><img src="data:image/png;base64,{chart_minutes}" alt="Активность по минутам"></div>
  <div class="chart" style="margin-top:12px"><img src="data:image/png;base64,{chart_heatmap}" alt="Тепловая карта час × день"></div>

  <h2>Фильтры</h2>
  <div class="filters">
    <label>Вид
      <select id="f-species">
        <option value="">все виды</option>
        {''.join(species_options)}
      </select>
    </label>
    <label>Время с (ЧЧ:ММ, время обработки)
      <input id="f-from" type="time" value="">
    </label>
    <label>Время по (ЧЧ:ММ)
      <input id="f-to" type="time" value="">
    </label>
    <label>Видео
      <select id="f-video">
        <option value="">все видео</option>
        <option value="__no_birds__">только видео без птиц</option>
        {''.join(video_options)}
      </select>
    </label>
    <label>Сброс
      <button id="f-reset" type="button">Показать всё</button>
    </label>
  </div>

  <h2>Особи / визиты (треки)</h2>
  <table id="visit-table">
    <thead><tr><th>Видео</th><th>Особь</th><th>Вид</th><th>Детекций</th><th>Кадры</th><th>Время в видео</th><th>Длительность</th></tr></thead>
    <tbody>
    {''.join(visit_rows)}
    </tbody>
  </table>

  <h2>Детекции <span class="muted" id="det-count"></span></h2>
  <div class="scroll">
  <table id="det-table">
    <thead><tr><th>Кроп</th><th>Видео</th><th>Особь</th><th>Кадр</th><th>Время в видео</th><th>Вид</th><th>Conf</th><th>Top2</th><th>Margin</th><th>Det conf</th><th>Обработано</th></tr></thead>
    <tbody>
    {''.join(det_rows)}
    </tbody>
  </table>
  </div>

  <h2>Видео</h2>
  <table id="video-table">
    <thead><tr><th>Файл</th><th>Статус</th><th>Детекций</th><th>Кадров исп.</th><th>FPS</th><th>Длит., с</th><th>Обработано</th><th>Ошибка</th></tr></thead>
    <tbody>
    {''.join(video_rows)}
    </tbody>
  </table>

<script>
(function() {{
  const body = document.body;
  const fSpecies = document.getElementById('f-species');
  const fFrom = document.getElementById('f-from');
  const fTo = document.getElementById('f-to');
  const fVideo = document.getElementById('f-video');
  const detRows = Array.from(document.querySelectorAll('#det-table tbody tr.det-row'));
  const visitRows = Array.from(document.querySelectorAll('#visit-table tbody tr.visit-row'));
  const videoRows = Array.from(document.querySelectorAll('#video-table tbody tr.video-row'));
  const detCount = document.getElementById('det-count');

  // пресеты из CLI
  if (body.dataset.presetSpecies) fSpecies.value = body.dataset.presetSpecies;
  if (body.dataset.presetFrom) fFrom.value = body.dataset.presetFrom;
  if (body.dataset.presetTo) fTo.value = body.dataset.presetTo;
  if (body.dataset.presetVideo) fVideo.value = body.dataset.presetVideo;
  if (body.dataset.presetNoBirds) fVideo.value = '__no_birds__';

  function inRange(tod, from, to) {{
    if (!from && !to) return true;
    if (!tod) return false;
    if (from && to) return tod >= from && tod <= to;
    if (from) return tod >= from;
    return tod <= to;
  }}

  function applyFilters() {{
    const sp = fSpecies.value;
    const from = fFrom.value;
    const to = fTo.value;
    const vid = fVideo.value;
    let visibleDets = 0;

    function matchCommon(row) {{
      let show = true;
      if (sp && row.dataset.species !== sp) show = false;
      if (vid === '__no_birds__') show = false;
      else if (vid && row.dataset.video !== vid) show = false;
      if (!inRange(row.dataset.tod || '', from, to)) show = false;
      return show;
    }}

    detRows.forEach(row => {{
      const show = matchCommon(row);
      row.classList.toggle('hidden', !show);
      if (show) visibleDets++;
    }});

    visitRows.forEach(row => {{
      const show = matchCommon(row);
      row.classList.toggle('hidden', !show);
    }});

    videoRows.forEach(row => {{
      let show = true;
      if (sp) show = (row.dataset.species || '').split(' ').includes(sp);
      if (vid === '__no_birds__') show = show && row.dataset.status === 'no_birds';
      else if (vid) show = show && row.dataset.video === vid;
      row.classList.toggle('hidden', !show);
    }});

    detCount.textContent = '(показано: ' + visibleDets + ')';
  }}

  [fSpecies, fFrom, fTo, fVideo].forEach(el => el.addEventListener('change', applyFilters));
  document.getElementById('f-reset').addEventListener('click', () => {{
    fSpecies.value = ''; fFrom.value = ''; fTo.value = ''; fVideo.value = '';
    applyFilters();
  }});
  applyFilters();
}})();
</script>
</body>
</html>
"""
    return html_doc


def main():
    parser = argparse.ArgumentParser(description="HTML-отчёт по birds.db")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="куда сохранить HTML")
    parser.add_argument("--species", default="", help="предустановленный фильтр по виду (например tit)")
    parser.add_argument("--from", dest="time_from", default="", help="время с (ЧЧ:ММ)")
    parser.add_argument("--to", dest="time_to", default="", help="время по (ЧЧ:ММ)")
    parser.add_argument("--video", default="", help="предустановленный фильтр по имени видео")
    parser.add_argument("--no-birds", action="store_true", help="показать только видео без птиц")
    args = parser.parse_args()

    out_path = Path(args.out)
    if out_path.parent and not out_path.parent.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect()
    try:
        doc = build_html(conn, out_path, {
            "species": args.species,
            "from": args.time_from,
            "to": args.time_to,
            "video": args.video,
            "no-birds": "1" if args.no_birds else "",
        })
    finally:
        conn.close()

    out_path.write_text(doc, encoding="utf-8")
    print(f"Отчёт сохранён: {out_path.resolve()}")


if __name__ == "__main__":
    main()
