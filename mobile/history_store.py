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
# історія по сесіях, уся робота з диском тут (без ківі),
# тому модуль можна імпортувати і з main.py, і з сервісу
#
# структура на диску:
#   screenshots/
#       20261103_190812_a1b2c3/   <- одна сесія = один аналіз
#           meta.json             <- дані сесії і список кадрів
#           <uuid>.jpg            <- кадри сесії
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

STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"


# ---------- шляхи і id ----------

def _is_safe_id(session_id):
    # id стає частиною шляху, тому ніяких слешів і крапки на початку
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
    # за іменем теки видно час, і вони сортуються за часом
    now_text = datetime.now().strftime("%Y%m%d_%H%M%S")
    return now_text + "_" + uuid.uuid4().hex[:6]


def session_dir(screenshots_dir, session_id):
    return os.path.join(screenshots_dir, session_id)


def frame_path(screenshots_dir, session_id, filename):
    return os.path.join(screenshots_dir, session_id, filename)


def _meta_path(sdir):
    return os.path.join(sdir, SESSION_META_FILENAME)


def _list_names(screenshots_dir):
    # список імен у теці, якщо теки нема - порожній список
    try:
        return os.listdir(screenshots_dir)
    except OSError:
        return []


# ---------- читання і запис meta ----------

def _atomic_write_json(path, data):
    # пишу у тимчасовий файл і підміняю одним os.replace, щоб інтерфейс
    # чи сервіс ніколи не побачив наполовину записаний джейсон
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
    # None якщо файлу нема, він побитий або це не словник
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
    # сесія готова, тільки якщо мета є і статус "done"
    if meta is None:
        return False
    return meta.get("status") == STATUS_DONE


# ---------- створення і завершення сесії ----------

def create_session(screenshots_dir, video_name, prompt_text):
    # створюю сесію ДО запуску аналізу, щоб пайплайн (а пізніше сервіс)
    # писав у ту саму теку. статус "running" ховає її зі списку історії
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
    # на майбутнє (крок 5): лічильник оброблених пачок для відновлення
    if not _is_safe_id(session_id):
        return
    sdir = session_dir(screenshots_dir, session_id)
    meta = _read_meta(sdir)
    if meta is None:
        return
    meta["batches_done"] = int(batches_done)
    _atomic_write_json(_meta_path(sdir), meta)


def _frames_on_disk(sdir, records):
    # лишаю тільки ті записи, чий файл кадру реально є на диску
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
    # записую знайдені кадри в мета сесії і ставлю статус "done"
    # повертаю True, якщо сесія лишилась на диску. порожню сесію
    # (нічого не знайдено) видаляю, вона б тільки засмічувала історію
    if not _is_safe_id(session_id):
        return False
    sdir = session_dir(screenshots_dir, session_id)
    meta = _read_meta(sdir)
    if meta is None:
        shutil.rmtree(sdir, ignore_errors=True)
        return False

    frames = _frames_on_disk(sdir, records)
    if len(frames) == 0:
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
    # усі завершені сесії, найновіші зверху. биті і незавершені пропускаю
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
    # видаляю файл кадру, помилки ігнорую
    filename = record.get("filename", "")
    if filename == "":
        return
    try:
        os.remove(os.path.join(sdir, filename))
    except OSError:
        pass


def delete_frames(screenshots_dir, session_id, frame_ids):
    # видаляю позначені кадри сесії. якщо кадрів не лишилось, видаляю й сесію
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
    # одноразова очистка старої плоскої історії: кадри і meta.json лежали
    # прямо в screenshots/. у нову структуру їх не переношу (так і домовились),
    # тому прибираю всі файли в корені. теки (сесії, кеш) не чіпаю
    for name in _list_names(screenshots_dir):
        path = os.path.join(screenshots_dir, name)
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


def cleanup_stale_sessions(screenshots_dir):
    # на старті прибираю теки сесій, які лишились від убитого аналізу
    # ("running", без meta.json чи з побитим). теки з крапкою (.cache_) не чіпаю,
    # їх чистить cleanup_cache_folders у main.py
    # (коли буде фоновий сервіс, "running" тут треба буде не видаляти, а відновлювати)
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