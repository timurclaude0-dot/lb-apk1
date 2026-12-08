# =============================================================================
# LookBack
# © 2026 Тимур Каленик (Timur Kalenik Corporation) <timurkalenik950@gmail.com>
# Автор: Тимур Каленик. Усі права захищено.
#
# Проєкт створено для конкурсу МАН. Вихідний код відкрито для ознайомлення
# та оцінювання журі. Копіювання, поширення, зміна та використання коду
# (повністю або частково) без письмової згоди автора та без зазначення
# авторства заборонені. Повні умови — у файлі LICENSE.
# =============================================================================

# history_store.py (мобільна версія)
# історія по сесіях, уся робота з диском тут (без ківі)
#
# структура на диску:
#   screenshots/
#       20261103_190812_a1b2c3/   <- одна сесія = один аналіз
#           meta.json             <- дані сесії і список кадрів
#           <uuid>.jpg            <- кадри сесії
#           thumbs/               <- мініатюри кадрів
#       .cache_xxx/               <- тимчасовий кеш (не сесія)
#
# у meta.json: id, found_at, video_name, prompt, status ("running"/"done"/"failed"),
# batches_done, failed_batches, quota_hit, frames_count, frames

import json
import os
import shutil
import uuid
from datetime import datetime

SESSION_META_FILENAME = "meta.json"

# мініатюри кадрів для історії, лежать у <сесія>/thumbs/
THUMBS_DIRNAME = "thumbs"
THUMB_MAX_SIDE = 320
THUMB_QUALITY = 80

STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"


# ---------- шляхи і id ----------

def _is_safe_id(session_id):
    # перевірка id сесії
    if not isinstance(session_id, str):
        return False
    if session_id == "":
        return False
    if os.path.basename(session_id) != session_id:
        return False
    if session_id.startswith("."):
        return False
    return True


def new_session_id():
    # айді сесії: дата, час і кусок юід
    now_text = datetime.now().strftime("%Y%m%d_%H%M%S")
    return now_text + "_" + uuid.uuid4().hex[:6]


def session_dir(screenshots_dir, session_id):
    return os.path.join(screenshots_dir, session_id)


def frame_path(screenshots_dir, session_id, filename):
    return os.path.join(screenshots_dir, session_id, filename)


def _meta_path(sdir):
    return os.path.join(sdir, SESSION_META_FILENAME)


def thumb_path(screenshots_dir, session_id, filename):
    # шлях до мініатюри кадру
    name = os.path.splitext(filename)[0] + ".jpg"
    return os.path.join(screenshots_dir, session_id, THUMBS_DIRNAME, name)


# ---------- мініатюри ----------

def make_thumb(src_path, dst_path):
    # ф-ція мініатюри, повертаю тру якщо вийшло
    try:
        from PIL import Image
    except ImportError:
        return False
    # тимчасовий файл
    tmp_path = dst_path + "." + uuid.uuid4().hex[:8] + ".tmp"
    try:
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        with Image.open(src_path) as img:
            img.thumbnail((THUMB_MAX_SIDE, THUMB_MAX_SIDE))
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(tmp_path, "JPEG", quality=THUMB_QUALITY)
        os.replace(tmp_path, dst_path)
        return True
    except Exception as error:
        print("Не вдалось зробити мініатюру:", error)
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return False


def ensure_thumb(screenshots_dir, session_id, filename):
    # даю шлях до мініатюри, якщо її нема - роблю
    # кликати з фонового потоку *щоб не забути*
    if not _is_safe_id(session_id) or not filename:
        return ""
    dst = thumb_path(screenshots_dir, session_id, filename)
    if os.path.exists(dst):
        return dst
    src = frame_path(screenshots_dir, session_id, filename)
    if not os.path.exists(src):
        return ""
    if make_thumb(src, dst):
        return dst
    return ""


def _list_names(screenshots_dir):
    # список імен у теці, якщо теки нема - порожній список
    try:
        return os.listdir(screenshots_dir)
    except OSError:
        return []


# ---------- читання і запис meta ----------

def _atomic_write_json(path, data):
    # запис джейсона через тимчасовий файл
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp_path, path)


def _read_meta(sdir):
    # читаю meta.json, якщо не вийшло - None
    try:
        with open(_meta_path(sdir), "r", encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    if not meta.get("id"):
        return None
    if not isinstance(meta.get("frames"), list):
        meta["frames"] = []
    return meta


def _is_done(meta):
    # перевірка, що сесія завершена
    if meta is None:
        return False
    return meta.get("status") == STATUS_DONE


# ---------- створення і завершення сесії ----------

def create_session(screenshots_dir, video_name, prompt_text):
    # ф-ція створення сесії, статус "running"
    session_id = new_session_id()
    sdir = session_dir(screenshots_dir, session_id)
    os.makedirs(sdir, exist_ok=True)
    meta = {
        "id": session_id,
        "found_at": datetime.now().isoformat(),
        "video_name": video_name,
        "prompt": prompt_text,
        "status": STATUS_RUNNING,
        "batches_done": 0,
        "failed_batches": 0,
        "quota_hit": False,
        "frames_count": 0,
        "frames": [],
    }
    _atomic_write_json(_meta_path(sdir), meta)
    return meta


def update_progress(screenshots_dir, session_id, batches_done):
    # лічильник оброблених пачок
    if not _is_safe_id(session_id):
        return
    sdir = session_dir(screenshots_dir, session_id)
    meta = _read_meta(sdir)
    if meta is None:
        return
    meta["batches_done"] = int(batches_done)
    _atomic_write_json(_meta_path(sdir), meta)


def _frames_on_disk(sdir, records):
    # лишаю записи, в яких файл кадру є на диску
    frames = []
    for record in records or []:
        filename = record.get("filename", "")
        if filename == "":
            continue
        if os.path.exists(os.path.join(sdir, filename)):
            frames.append(record)
    return frames


def finish_session(screenshots_dir, session_id, records, status=STATUS_DONE,
                   failed_batches=0, quota_hit=False):
    # ф-ція завершення сесії, статус "done"
    # повертаю True, якщо сесія лишилась на диску
    # порожню сесію лишаю, якщо аналіз пройшов до кінця і нічого не знайшов
    if not _is_safe_id(session_id):
        return False
    sdir = session_dir(screenshots_dir, session_id)
    meta = _read_meta(sdir)
    if meta is None:
        shutil.rmtree(sdir, ignore_errors=True)
        return False

    frames = _frames_on_disk(sdir, records)
    nothing_found = (
        status == STATUS_DONE
        and len(records or []) == 0
        and int(failed_batches or 0) == 0
        and not quota_hit
    )
    if len(frames) == 0 and not nothing_found:
        shutil.rmtree(sdir, ignore_errors=True)
        return False

    meta["frames"] = frames
    meta["frames_count"] = len(frames)
    meta["status"] = status
    meta["failed_batches"] = int(failed_batches or 0)
    meta["quota_hit"] = bool(quota_hit)
    _atomic_write_json(_meta_path(sdir), meta)
    return True


# ---------- завантаження ----------

def load_session(screenshots_dir, session_id):
    if not _is_safe_id(session_id):
        return None
    sdir = session_dir(screenshots_dir, session_id)
    if not os.path.isdir(sdir):
        return None
    meta = _read_meta(sdir)
    if not _is_done(meta):
        return None
    return meta


def load_sessions(screenshots_dir):
    # усі завершені сесії, нові зверху
    sessions = []
    for name in _list_names(screenshots_dir):
        if name.startswith(".") or not _is_safe_id(name):
            continue
        sdir = os.path.join(screenshots_dir, name)
        if not os.path.isdir(sdir):
            continue
        meta = _read_meta(sdir)
        if not _is_done(meta):
            continue
        meta["frames_count"] = len(meta["frames"])
        sessions.append(meta)
    sessions.sort(key=lambda m: m.get("found_at", ""), reverse=True)
    return sessions


# ---------- видалення ----------

def delete_session(screenshots_dir, session_id):
    if not _is_safe_id(session_id):
        return
    shutil.rmtree(session_dir(screenshots_dir, session_id), ignore_errors=True)


def _remove_frame_file(sdir, record):
    # видаляю файл кадру
    filename =  record.get("filename", "")
    if filename == "":
        return
    try:
        os.remove(os.path.join(sdir, filename))
    except OSError:
        pass
    # мініатюру теж видаляю
    thumb_name = os.path.splitext(filename)[0] + ".jpg"
    try:
        os.remove(os.path.join(sdir, THUMBS_DIRNAME, thumb_name))
    except OSError:
        pass


def delete_frames(screenshots_dir, session_id, frame_ids):
    # видаляю позначені кадри, без кадрів видаляю й сесію
    # повертаю скільки кадрів лишилось
    if not _is_safe_id(session_id):
        return 0
    sdir = session_dir(screenshots_dir, session_id)
    meta = _read_meta(sdir)
    if meta is None:
        shutil.rmtree(sdir, ignore_errors=True)
        return 0

    frame_ids = set(frame_ids)
    remaining = []
    for record in meta["frames"]:
        if record.get("id") in frame_ids:
            _remove_frame_file(sdir, record)
        else:
            remaining.append(record)

    if len(remaining) == 0:
        shutil.rmtree(sdir, ignore_errors=True)
        return 0

    meta["frames"] = remaining
    meta["frames_count"] = len(remaining)
    _atomic_write_json(_meta_path(sdir), meta)
    return len(remaining)


# ---------- очистка ----------

def cleanup_legacy(screenshots_dir):
    # чистка старої плоскої історії: файли в корені screenshots/
    for name in _list_names(screenshots_dir):
        path = os.path.join(screenshots_dir, name)
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


def cleanup_stale_sessions(screenshots_dir):
    # на старті прибираю незавершені і биті сесії
    # теки .cache_ чистить cleanup_cache_folders у main.py *щоб не забути*
    for name in _list_names(screenshots_dir):
        if name.startswith("."):
            continue
        sdir = os.path.join(screenshots_dir, name)
        if not os.path.isdir(sdir):
            continue
        meta = _read_meta(sdir)
        if not _is_done(meta):
            shutil.rmtree(sdir, ignore_errors=True)

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com
