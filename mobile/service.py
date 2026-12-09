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

# service.py: фоновий аналіз і обмін з main.py
# цей файл і сервіс, і застосунок. main.py бере з нього тільки функції протоколу
# (prepare_job, start_job, read_status)
#
# обмін через файли в теці analysis_job/:
#   job.json        параметри аналізу (пише застосунок)
#   status.json     стан і прогрес (пише сервіс)
#   checkpoint.json щоб продовжити після вбивства процесу
#   result.json     готовий звіт
#   cancel.flag     кнопка "Зупинити"
#   cache/          тимчасові кадри
#
# на десктопі те саме, тільки потоком

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import os

# ківі не розбирає аргументи в сервісі
os.environ.setdefault("KIVY_NO_ARGS", "1")

import json
import shutil
import threading
import time
import traceback
import uuid

# ---------- константи протоколу ----------

JOB_DIRNAME = "analysis_job"
JOB_FILE = "job.json"
STATUS_FILE = "status.json"
CHECKPOINT_FILE = "checkpoint.json"
RESULT_FILE = "result.json"
CANCEL_FILE = "cancel.flag"
LOG_FILE = "service.log"
CACHE_DIRNAME = "cache"

# цей файл пише джава (LookBackService.onTimeout) у filesDir (= ANDROID_PRIVATE)
FGS_TIMEOUT_FLAG = "fgs_timeout.flag"

# ім'я джава-класу, який п4а згенерує з services = analysis:... (package.domain + package.name)
SERVICE_CLASS = "org.manproject.lookback.ServiceAnalysis"
SERVICE_NAME = "analysis"

STATE_QUEUED = "queued"
STATE_RUNNING = "running"
STATE_DONE = "done"
STATE_FAILED = "failed"
STATE_TIMEOUT = "timeout"
STATE_CANCELLED = "cancelled"
TERMINAL_STATES = (STATE_DONE, STATE_FAILED, STATE_TIMEOUT, STATE_CANCELLED)
ACTIVE_STATES = (STATE_QUEUED, STATE_RUNNING)

HEARTBEAT_SEC = 5.0          # як часто сервіс "подає голос" у status.json
STALE_AFTER_SEC = 30.0       # скільки без серцебиття, щоб вважати сервіс мертвим
STATUS_MIN_INTERVAL_SEC = 0.25
WATCH_INTERVAL_SEC = 0.5     # як часто сервіс дивиться на cancel.flag і fgs_timeout.flag
# свій ліміт фонової роботи (андроїд 15 дає датасінк ~6 год на добу)
SOFT_LIMIT_SEC = 5.5 * 3600
# скільки секунд даю старому процесу сервісу померти перед повторним стартом
RESTART_GUARD_SEC = 4.0

# тру, якщо ми на андроїд (там є ця змінна)
RUNS_IN_SERVICE = os.environ.get("ANDROID_ARGUMENT") is not None

# ---------- тексти ----------

TEXTS = {
    "ua": {
        "title": "LookBack",
        "running": "Аналіз відео триває",
        "progress": "Аналіз відео: {pct}%",
        "done_title": "Аналіз завершено",
        "done_partial_title": "Аналіз завершено частково",
        "done_text": "Знайдено моментів: {count}",
        "done_nothing_text": "За запитом нічого не знайдено",
        "stopped_title": "Аналіз зупинено",
        "reason_network": "Немає інтернету",
        "reason_timeout": "Сервер не відповів вчасно",
        "reason_rate_limit": "Забагато запитів до Gemini",
        "reason_quota_daily": "Вичерпано добовий ліміт Gemini",
        "reason_invalid_key": "Проблема з API-ключем",
        "reason_missing_key": "Немає API-ключа",
        "reason_server": "Gemini тимчасово недоступний",
        "reason_blocked": "Gemini відмовився аналізувати кадри",
        "reason_android_timeout": "Android обмежив фонову роботу",
        "reason_unknown": "Сталася помилка",
        "channel_progress": "Хід аналізу",
        "channel_result": "Результат аналізу",
        "channel_result_quiet": "Результат аналізу (без вібрації)",
        "service_died": "Фоновий аналіз несподівано зупинився.",
        "timeout": "Android зупинив фонову роботу за часом.",
        "resume_question": "Аналіз перервано. Продовжити з місця зупинки?",
        "start_failed": "Не вдалося запустити фоновий аналіз.",
    },
    "en": {
        "title": "LookBack",
        "running": "Video analysis in progress",
        "progress": "Analyzing video: {pct}%",
        "done_title": "Analysis complete",
        "done_partial_title": "Analysis partly complete",
        "done_text": "Moments found: {count}",
        "done_nothing_text": "Nothing found for your query",
        "stopped_title": "Analysis stopped",
        "reason_network": "No internet connection",
        "reason_timeout": "The server didn't respond in time",
        "reason_rate_limit": "Too many requests to Gemini",
        "reason_quota_daily": "Daily Gemini limit used up",
        "reason_invalid_key": "Problem with the API key",
        "reason_missing_key": "No API key",
        "reason_server": "Gemini is temporarily unavailable",
        "reason_blocked": "Gemini refused to analyze the frames",
        "reason_android_timeout": "Android limited background work",
        "reason_unknown": "Something went wrong",
        "channel_progress": "Analysis progress",
        "channel_result": "Analysis result",
        "channel_result_quiet": "Analysis result (no vibration)",
        "service_died": "Background analysis stopped unexpectedly.",
        "timeout": "Android stopped the background work because of its time limit.",
        "resume_question": "The analysis was interrupted. Continue from where it stopped?",
        "start_failed": "Could not start the background analysis.",
    },
}


def ui_text(key, language="ua", **kwargs):
    # беру текст потрібної мови, якщо мови нема - беру українську
    table = TEXTS.get(language)
    if table is None:
        table = TEXTS["ua"]
    text = table.get(key)
    if text is None:
        text = TEXTS["ua"].get(key, key)
    if not kwargs:
        return text
    try:
        return text.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return text


def _clamp(value, low, high):
    # тримаю число між low і high
    return max(low, min(high, value))


# ---------- файли: атомарний запис і терпиме читання ----------

def job_dir_for(user_data_dir):
    return os.path.join(user_data_dir, JOB_DIRNAME)


def _path(job_dir, name):
    return os.path.join(job_dir, name)


def _remove_file(path):
    # видаляю файл, якщо його нема - не страшно
    try:
        os.remove(path)
    except OSError:
        pass


def _write_json_file(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass


def atomic_write_json(path, data):
    # пишу у тимчасовий файл, потім os.replace
    tmp_path = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        _write_json_file(tmp_path, data)
        os.replace(tmp_path, path)
        return True
    except OSError:
        _remove_file(tmp_path)
        return False


def read_json(path, default=None):
    # нема файлу або битий джейсон - віддаю default
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return default
    if isinstance(data, dict):
        return data
    return default


# ---------- протокол для застосунку (main.py) ----------

def _make_status(job_id, state, progress, resume_count):
    # початковий status.json
    return {
        "job_id": job_id,
        "state": state,
        "progress": progress,
        "updated_at": time.time(),
        "resume_count": resume_count,
        "status_key": "status_cutting_frames",
        "status_kwargs": {},
    }


def prepare_job(job_dir, spec):
    # новий аналіз: стираю все старе і кладу job.json та початковий статус
    shutil.rmtree(job_dir, ignore_errors=True)
    os.makedirs(job_dir, exist_ok=True)
    spec = dict(spec)
    spec.setdefault("job_id", uuid.uuid4().hex)
    spec["created_at"] = time.time()
    atomic_write_json(_path(job_dir, JOB_FILE), spec)
    status = _make_status(spec["job_id"], STATE_QUEUED, 5.0, 0)
    atomic_write_json(_path(job_dir, STATUS_FILE), status)
    return spec


def prepare_resume(job_dir):
    # продовження: job.json і checkpoint.json лишаю, решту службового чищу
    job = read_json(_path(job_dir, JOB_FILE))
    if not job:
        return None
    old = read_json(_path(job_dir, STATUS_FILE), {}) or {}
    _remove_file(_path(job_dir, CANCEL_FILE))
    _remove_file(_path(job_dir, RESULT_FILE))
    shutil.rmtree(_path(job_dir, CACHE_DIRNAME), ignore_errors=True)
    progress = float(old.get("progress") or 5.0)
    resume_count = int(old.get("resume_count") or 0) + 1
    status = _make_status(job.get("job_id"), STATE_QUEUED, progress, resume_count)
    atomic_write_json(_path(job_dir, STATUS_FILE), status)
    return job


def read_job(job_dir):
    return read_json(_path(job_dir, JOB_FILE))


def read_result(job_dir):
    return read_json(_path(job_dir, RESULT_FILE))


def _status_age(status):
    # скільки секунд минуло з останнього запису статусу
    return time.time() - float(status.get("updated_at") or 0)


def _mark_service_died(job_dir, status, age):
    # сервіс помер (вбили процес, краш у нативному коді): пишу failed з причиною service_died
    now = time.time()
    status["state"] = STATE_FAILED
    status["error"] = {
        "type": "service_died",
        "kind": "service_died",
        "message": "no heartbeat for %d s" % int(age),
    }
    status["updated_at"] = now
    status["finished_at"] = now
    atomic_write_json(_path(job_dir, STATUS_FILE), status)


def read_status(job_dir, repair=True):
    # repair=True: якщо сервіс "активний", але серцебиття давно нема, то він помер
    status = read_json(_path(job_dir, STATUS_FILE))
    if not status:
        return None
    if repair and status.get("state") in ACTIVE_STATES:
        age = _status_age(status)
        if age > STALE_AFTER_SEC:
            _mark_service_died(job_dir, status, age)
    return status


def is_job_active(job_dir):
    status = read_status(job_dir, repair=False)
    if not status:
        return False
    if status.get("state") not in ACTIVE_STATES:
        return False
    return _status_age(status) <= STALE_AFTER_SEC


def checkpoint_frames_done(job_dir):
    data = read_json(_path(job_dir, CHECKPOINT_FILE), {}) or {}
    try:
        return int(data.get("frames_done") or 0)
    except (TypeError, ValueError):
        return 0


def can_resume(job_dir):
    # продовжити можна, якщо є завдання, відео на місці і вже є що не робити заново
    job = read_job(job_dir)
    if not job:
        return False
    if not os.path.exists(job.get("video_path") or ""):
        return False
    status = read_status(job_dir, repair=False) or {}
    if status.get("state") not in (STATE_FAILED, STATE_TIMEOUT):
        return False
    error = status.get("error") or {}
    if error.get("type") == "missing_key":
        return False
    return checkpoint_frames_done(job_dir) > 0


def videos_to_keep(job_dir):
    # які копії відео не чіпати при старті застосунку
    job = read_job(job_dir)
    if not job:
        return []
    status = read_status(job_dir, repair=False) or {}
    keep_states = ACTIVE_STATES + (STATE_FAILED, STATE_TIMEOUT)
    if status.get("state") in keep_states:
        return [job.get("video_path")]
    return []


def seconds_since_finished(job_dir):
    status = read_status(job_dir, repair=False) or {}
    finished = status.get("finished_at")
    if not finished:
        return RESTART_GUARD_SEC
    return max(0.0, time.time() - float(finished))


def request_cancel(job_dir):
    try:
        os.makedirs(job_dir, exist_ok=True)
        with open(_path(job_dir, CANCEL_FILE), "w", encoding="utf-8") as handle:
            handle.write(str(time.time()))
    except OSError:
        pass


def clear_job(job_dir):
    shutil.rmtree(job_dir, ignore_errors=True)


def _start_android_service(job_dir):
    # стартую форграунд-сервіс через пайіус (jnius)
    from jnius import autoclass
    job = read_job(job_dir) or {}
    language = job.get("language") or "ua"
    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Service = autoclass(SERVICE_CLASS)
    title = ui_text("title", language)
    text = ui_text("running", language)
    # "" = стандартна іконка в сповіщенні
    Service.start(PythonActivity.mActivity, "", title, text, job_dir)


def start_job(job_dir):
    # андроїд: стартую форграунд-сервіс, інше: потік у цьому ж процесі
    if RUNS_IN_SERVICE:
        _start_android_service(job_dir)
        return
    thread = threading.Thread(target=run_job, args=(job_dir,), daemon=True)
    thread.start()


def stop_service():
    if not RUNS_IN_SERVICE:
        return
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        autoclass(SERVICE_CLASS).stop(PythonActivity.mActivity)
    except Exception:
        pass


# ---------- запис статусу (в сервісі) ----------

class StatusWriter:
    # один писач на всі потоки сервісу. термінальний стан "липкий":
    # після done/failed/timeout/cancelled решта записів ігнорується
    def __init__(self, job_dir, job):
        self.job_dir = job_dir
        self.path = _path(job_dir, STATUS_FILE)
        self.lock = threading.Lock()
        old = read_json(self.path, {}) or {}
        self.data = {
            "job_id": job.get("job_id"),
            "state": STATE_RUNNING,
            "progress": float(old.get("progress") or 5.0),
            "status_key": "status_cutting_frames",
            "status_kwargs": {},
            "pid": os.getpid(),
            "resume_count": int(old.get("resume_count") or 0),
            "started_at": time.time(),
            "updated_at": time.time(),
        }
        self._last_flush = 0.0
        self.terminal = False
        self._flush(force=True)

    def _flush(self, force=False):
        # пишу на диск, але не частіше ніж раз на STATUS_MIN_INTERVAL_SEC
        now = time.monotonic()
        if not force and now - self._last_flush < STATUS_MIN_INTERVAL_SEC:
            return
        self._last_flush = now
        self.data["updated_at"] = time.time()
        atomic_write_json(self.path, self.data)

    def set_progress(self, value):
        with self.lock:
            if self.terminal:
                return
            value = float(value)
            # прогрес тільки росте, назад не вертаю
            if value > self.data["progress"]:
                self.data["progress"] = value
            self._flush()

    def set_status(self, key, **kwargs):
        with self.lock:
            if self.terminal:
                return
            self.data["status_key"] = key
            self.data["status_kwargs"] = kwargs
            self._flush(force=True)

    def heartbeat(self):
        with self.lock:
            if not self.terminal:
                self._flush(force=True)

    def finish(self, state, **fields):
        # False, якщо вже був термінальний стан
        with self.lock:
            if self.terminal:
                return False
            self.terminal = True
            self.data.update(fields)
            self.data["state"] = state
            self.data["finished_at"] = time.time()
            self._flush(force=True)
            return True

    def current_progress(self):
        return self.data.get("progress", 0.0)


# ---------- чекпойнт по пачках ----------

def _video_fingerprint(job):
    # відбиток відео і запиту для чекпойнта
    path = job.get("video_path") or ""
    try:
        info = os.stat(path)
        size = info.st_size
        mtime = int(info.st_mtime)
    except OSError:
        size = -1
        mtime = -1
    return {
        "video_path": path,
        "size": size,
        "mtime": mtime,
        "prompt_text": job.get("prompt_text"),
        "max_frames": job.get("max_frames"),
        "thinking_level": job.get("thinking_level"),
        "media_resolution": job.get("media_resolution"),
    }


def make_checkpoint(job_dir, job):
    # імпорт пайплайна тут, а не вгорі
    import analysis_pipeline

    class FileCheckpoint(analysis_pipeline.ChunkCheckpoint):
        def __init__(self):
            super().__init__()
            self.path = _path(job_dir, CHECKPOINT_FILE)
            self.fingerprint = _video_fingerprint(job)
            saved = read_json(self.path)
            if saved and saved.get("fingerprint") == self.fingerprint:
                self.load_state(saved)
            else:
                # інше відео/запит/режим або файл битий: починаю заново
                self.reset()

        def persist(self):
            data = self.dump_state()
            data["fingerprint"] = self.fingerprint
            data["saved_at"] = time.time()
            atomic_write_json(self.path, data)

    return FileCheckpoint()


# ---------- лог у файл і в логкат ----------

_log_path = None


def log(message):
    line = "[service %s] %s" % (time.strftime("%H:%M:%S"), message)
    try:
        print(line, flush=True)
    except Exception:
        pass
    if not _log_path:
        return
    try:
        with open(_log_path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def _start_log(job_dir):
    # новий лог на кожен запуск
    global _log_path
    _log_path = _path(job_dir, LOG_FILE)
    try:
        open(_log_path, "w").close()
    except OSError:
        pass


# ---------- сповіщення (тільки андроїд) ----------

# тихий канал для прогресу
PROGRESS_CHANNEL_ID = "lookback_progress"
# канал результату з високою важливістю, старий айді не брати
RESULT_CHANNEL_ID = "lookback_result_v2"
# канал результату без вібрації, коли вібрацію вимкнено в застосунку
QUIET_RESULT_CHANNEL_ID = "lookback_result_quiet"
# старі канали, які видаляю
OLD_CHANNEL_IDS = ["lookback_result"]
# те саме айді, що й у форграунд-сповіщення п4а
PROGRESS_NOTIFICATION_ID = 1
# окреме айді для результату
RESULT_NOTIFICATION_ID = 1001
# біла іконка, її кладе p4a_hook.py в res/drawable
RESULT_ICON_NAME = "ic_stat_lookback"
ACCENT_COLOR = "#2F6FD0"


def _notification_manager(ctx):
    from jnius import autoclass, cast
    Context = autoclass("android.content.Context")
    manager = ctx.getSystemService(Context.NOTIFICATION_SERVICE)
    return cast("android.app.NotificationManager", manager)


def _sdk():
    from jnius import autoclass
    return autoclass("android.os.Build$VERSION").SDK_INT


def result_channel_id(vibration_on=True):
    # канал результату з вібрацією або без
    if vibration_on:
        return RESULT_CHANNEL_ID
    return QUIET_RESULT_CHANNEL_ID


def make_channels(ctx, language):
    # ф-ція створення каналів, не забути її
    # канали є тільки з андроїд 8 (сдк 26)
    if _sdk() < 26:
        return
    from jnius import autoclass
    NotificationChannel = autoclass("android.app.NotificationChannel")
    NotificationManager = autoclass("android.app.NotificationManager")
    Notification = autoclass("android.app.Notification")
    JString = autoclass("java.lang.String")
    nm = _notification_manager(ctx)

    # прогрес: тихо, без звуку і без спливання
    progress = NotificationChannel(
        PROGRESS_CHANNEL_ID, JString(ui_text("channel_progress", language)),
        NotificationManager.IMPORTANCE_LOW)
    progress.setShowBadge(False)
    progress.setSound(None, None)
    progress.enableVibration(False)
    nm.createNotificationChannel(progress)

    # результат: спливає, системний звук і вібрація
    result = NotificationChannel(
        RESULT_CHANNEL_ID, JString(ui_text("channel_result", language)),
        NotificationManager.IMPORTANCE_HIGH)
    result.enableVibration(True)
    result.setShowBadge(True)
    result.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE)
    nm.createNotificationChannel(result)

    # результат без вібрації: спливає і зі звуком
    quiet = NotificationChannel(
        QUIET_RESULT_CHANNEL_ID, JString(ui_text("channel_result_quiet", language)),
        NotificationManager.IMPORTANCE_HIGH)
    quiet.enableVibration(False)
    quiet.setShowBadge(True)
    quiet.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE)
    nm.createNotificationChannel(quiet)

    # старий канал результату більше не потрібен
    for old_id in OLD_CHANNEL_IDS:
        try:
            nm.deleteNotificationChannel(old_id)
        except Exception:
            pass


def _app_context():
    from jnius import autoclass
    return autoclass("org.kivy.android.PythonActivity").mActivity


def notifications_blocked(language, vibration_on=True):
    # тру, якщо сповіщення LookBack або канал результату вимкнені (для main.py)
    if not RUNS_IN_SERVICE:
        return False
    try:
        ctx = _app_context()
        make_channels(ctx, language)
        nm = _notification_manager(ctx)
        if not nm.areNotificationsEnabled():
            return True
        return result_channel_blocked(vibration_on)
    except Exception:
        return False


def result_channel_blocked(vibration_on=True):
    # тру, якщо вимкнений канал результату
    if not RUNS_IN_SERVICE:
        return False
    try:
        if _sdk() < 26:
            return False
        nm = _notification_manager(_app_context())
        channel = nm.getNotificationChannel(result_channel_id(vibration_on))
        # 0 = IMPORTANCE_NONE, канал вимкнений
        return channel is not None and channel.getImportance() == 0
    except Exception:
        return False


def cancel_result_notification():
    # прибираю сповіщення результату, коли звіт уже на екрані (для main.py)
    if not RUNS_IN_SERVICE:
        return
    try:
        _notification_manager(_app_context()).cancel(RESULT_NOTIFICATION_ID)
    except Exception:
        pass


class Notifier:
    def __init__(self, language, vibration=None):
        self.language = language
        # вібрація з job.json, як у налаштуваннях застосунку
        vibration = vibration or {}
        self.vibration_on = bool(vibration.get("enabled", True))
        self.ok = False
        self.finished = False
        self.lock = threading.Lock()
        self._last_percent = -1
        self._last_time = 0.0
        if not RUNS_IN_SERVICE:
            return
        try:
            self._setup_android()
            self.ok = True
        except Exception:
            log("notifier init failed:\n" + traceback.format_exc())

    def _setup_android(self):
        # беру все потрібне з джави
        from jnius import autoclass, cast
        self.autoclass = autoclass
        self.cast = cast
        PythonService = autoclass("org.kivy.android.PythonService")
        self.ctx = PythonService.mService
        if self.ctx is None:
            raise RuntimeError("no service context")
        self.nm = _notification_manager(self.ctx)
        self.sdk = _sdk()
        make_channels(self.ctx, self.language)

    def _t(self, key, **kwargs):
        return ui_text(key, self.language, **kwargs)

    def _open_app_intent(self):
        # інтент як з іконки на робочому столі, друга копія не відкривається
        Intent = self.autoclass("android.content.Intent")
        PendingIntent = self.autoclass("android.app.PendingIntent")
        package = self.ctx.getPackageName()
        intent = self.ctx.getPackageManager().getLaunchIntentForPackage(package)
        if intent is None:
            PythonActivity = self.autoclass("org.kivy.android.PythonActivity")
            intent = Intent(self.ctx, PythonActivity)
            intent.setAction(Intent.ACTION_MAIN)
            intent.addCategory(Intent.CATEGORY_LAUNCHER)
        intent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
        flags = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT
        return PendingIntent.getActivity(self.ctx, 0, intent, flags)

    def _small_icon(self):
        # біла іконка з res/drawable, якщо нема - іконка застосунку
        package = self.ctx.getPackageName()
        icon = self.ctx.getResources().getIdentifier(RESULT_ICON_NAME, "drawable", package)
        if icon == 0:
            icon = self.ctx.getApplicationInfo().icon
        return icon

    def _make_builder(self, channel_id, title, text):
        # спільна частина для сповіщення з прогресом і для фінального
        JString = self.autoclass("java.lang.String")
        Builder = self.autoclass("android.app.Notification$Builder")
        Color = self.autoclass("android.graphics.Color")
        if self.sdk >= 26:
            builder = Builder(self.ctx, channel_id)
        else:
            builder = Builder(self.ctx)
        builder.setSmallIcon(self._small_icon())
        builder.setColor(Color.parseColor(ACCENT_COLOR))
        builder.setContentTitle(JString(title))
        builder.setContentText(JString(text))
        builder.setContentIntent(self._open_app_intent())
        return builder

    def show_progress(self, percent, force=False):
        if not self.ok:
            return
        percent = _clamp(int(percent), 0, 100)
        now = time.monotonic()
        if not force:
            if percent == self._last_percent:
                return
            if now - self._last_time < 2.0:
                return
        with self.lock:
            # після кінця прогрес більше не малюю
            if self.finished:
                return
            self._last_percent = percent
            self._last_time = now
            try:
                title = self._t("title")
                text = self._t("progress", pct=percent)
                builder = self._make_builder(PROGRESS_CHANNEL_ID, title, text)
                builder.setProgress(100, percent, False)
                builder.setOngoing(True)
                builder.setOnlyAlertOnce(True)
                self.nm.notify(PROGRESS_NOTIFICATION_ID, builder.build())
            except Exception:
                log("show_progress failed:\n" + traceback.format_exc())

    def show_result(self, title, text):
        # нове сповіщення результату, яке спливає поверх екрана
        if not self.ok:
            return False
        try:
            # сповіщення вимкнені - нічого не покажеться
            if not self.nm.areNotificationsEnabled():
                return False
            channel_id = result_channel_id(self.vibration_on)
            if self.sdk >= 26:
                channel = self.nm.getNotificationChannel(channel_id)
                if channel is not None and channel.getImportance() == 0:
                    return False
            Notification = self.autoclass("android.app.Notification")
            System = self.autoclass("java.lang.System")
            builder = self._make_builder(channel_id, title, text)
            builder.setAutoCancel(True)
            builder.setCategory(Notification.CATEGORY_STATUS)
            builder.setVisibility(Notification.VISIBILITY_PRIVATE)
            builder.setWhen(System.currentTimeMillis())
            builder.setShowWhen(True)
            if self.sdk < 26:
                # андроїд нижче 8: важливість через пріоритет
                builder.setPriority(Notification.PRIORITY_HIGH)
                if self.vibration_on:
                    builder.setDefaults(Notification.DEFAULT_ALL)
                else:
                    builder.setDefaults(Notification.DEFAULT_SOUND | Notification.DEFAULT_LIGHTS)
            self.nm.notify(RESULT_NOTIFICATION_ID, builder.build())
            log("result notification posted")
            return True
        except Exception:
            log("show_result failed:\n" + traceback.format_exc())
            return False

    def remove_progress(self):
        # прибираю сповіщення прогресу, результат лишається
        if not self.ok:
            return
        with self.lock:
            self.finished = True
            try:
                # 1 = STOP_FOREGROUND_REMOVE
                self.ctx.stopForeground(1)
            except Exception:
                log("stopForeground failed:\n" + traceback.format_exc())
            try:
                self.nm.cancel(PROGRESS_NOTIFICATION_ID)
            except Exception:
                pass

    def stop_service(self):
        # зупиняю сервіс сам
        if not self.ok:
            return
        try:
            self.ctx.stopSelf()
        except Exception:
            log("stopSelf failed:\n" + traceback.format_exc())

    def app_in_foreground(self):
        # тру, якщо застосунок на екрані
        if not self.ok:
            return False
        try:
            return self._check_foreground()
        except Exception:
            return False

    def _check_foreground(self):
        Context = self.autoclass("android.content.Context")
        service = self.ctx.getSystemService(Context.ACTIVITY_SERVICE)
        manager = self.cast("android.app.ActivityManager", service)
        package = self.ctx.getPackageName()
        processes = manager.getRunningAppProcesses()
        if processes is None:
            return False
        for proc in processes.toArray():
            # 100 = IMPORTANCE_FOREGROUND, вимкнений екран дає більше число
            if proc.processName == package and proc.importance <= 100:
                return True
        return False


# ---------- контроль зупинки: скасування, таймаут андроїд 15, власна межа часу ----------

class Control:
    def __init__(self, job_dir):
        self.job_dir = job_dir
        self.cancel_path = _path(job_dir, CANCEL_FILE)
        self.timeout_flag = None
        private = os.environ.get("ANDROID_PRIVATE")
        if private:
            self.timeout_flag = os.path.join(private, FGS_TIMEOUT_FLAG)
        self.started = time.monotonic()
        self.cancelled = threading.Event()
        self.timed_out = threading.Event()
        self.timeout_reason = ""

    def clear_stale_flags(self):
        # чищу прапор таймауту від минулого запуску
        if self.timeout_flag:
            _remove_file(self.timeout_flag)

    def _set_timeout(self, reason):
        # причину пишу тільки перший раз
        if not self.timeout_reason:
            self.timeout_reason = reason
        self.timed_out.set()

    def poll(self):
        if os.path.exists(self.cancel_path):
            self.cancelled.set()
        if self.timeout_flag and os.path.exists(self.timeout_flag):
            self._set_timeout("android_timeout")
        elif time.monotonic() - self.started > SOFT_LIMIT_SEC:
            self._set_timeout("soft_limit")

    def is_cancelled(self):
        # будь-яка причина зупинитись (для analysis_pipeline)
        return self.cancelled.is_set() or self.timed_out.is_set()


# ---------- сам аналіз ----------

def _error_info(error):
    # перетворюю помилку на маленький словник для status.json
    import gemini_tools
    if isinstance(error, gemini_tools.MissingApiKeyError):
        return {"type": "missing_key", "kind": "missing_key", "message": "no API key"}
    if isinstance(error, gemini_tools.GeminiApiError):
        kind = getattr(error, "kind", "unknown")
        return {"type": "gemini", "kind": kind, "message": str(error)}
    message = "%s: %s" % (type(error).__name__, error)
    return {"type": "exception", "kind": "exception", "message": message}


def _timeout_error(reason):
    return {"type": "timeout", "kind": "timeout", "message": reason}


class JobRunner:
    # один запуск аналізу. тримає статус, контроль, сповіщення і дані сесії

    def __init__(self, job_dir, job):
        self.job_dir = job_dir
        self.job = job
        self.language = job.get("language") or "ua"
        self.screenshots_dir = job.get("screenshots_dir")
        self.status = StatusWriter(job_dir, job)
        self.control = Control(job_dir)
        self.notifier = Notifier(self.language, job.get("vibration"))
        self.stop_watch = threading.Event()
        # сповіщення і фінальний статус пишу тільки один потік за раз
        self.finish_lock = threading.Lock()
        self.history_store = None
        self.session_id = None
        self.session_saved = False

    # --- наглядач (серцебиття, cancel.flag, таймаут) ---

    def start_watcher(self):
        thread = threading.Thread(target=self._watch_loop, daemon=True)
        thread.start()

    def _watch_loop(self):
        # працює окремо від основного потоку
        last_beat = 0.0
        while not self.stop_watch.wait(WATCH_INTERVAL_SEC):
            self.control.poll()
            now = time.monotonic()
            if now - last_beat >= HEARTBEAT_SEC:
                last_beat = now
                self.status.heartbeat()
            self.notifier.show_progress(self.status.current_progress())
            self._check_timeout()

    def _check_timeout(self):
        if not self.control.timed_out.is_set():
            return
        if self.control.cancelled.is_set():
            return
        # фіксую таймаут звідси
        self._finish_stopped(STATE_TIMEOUT, _timeout_error(self.control.timeout_reason))

    # --- сповіщення про кінець ---

    def _notify_end(self, title_key, text_key, **kwargs):
        # спливаюче сповіщення тільки коли застосунок не на екрані
        # тру, якщо сповіщення показане
        if self.status.terminal:
            return False
        if self.notifier.app_in_foreground():
            return False
        title = ui_text(title_key, self.language)
        text = ui_text(text_key, self.language, **kwargs)
        return self.notifier.show_result(title, text)

    def _reason_key(self, error):
        # коротка причина зупинки для сповіщення
        if error.get("type") == "timeout":
            return "reason_android_timeout"
        key = "reason_%s" % error.get("kind")
        if key in TEXTS["ua"]:
            return key
        return "reason_unknown"

    def _finish_stopped(self, state, error):
        # помилка або таймаут: "Аналіз зупинено" і причина
        with self.finish_lock:
            notified = self._notify_end("stopped_title", self._reason_key(error))
            if self.status.finish(state, error=error, notified=notified):
                log("%s: %s" % (state, error.get("message")))

    # --- сесія історії ---

    def create_session(self):
        # ф-ція створення сесії для пайплайна
        video_name = os.path.basename(self.job["video_path"])
        created = self.history_store.create_session(
            self.screenshots_dir, video_name, self.job["prompt_text"])
        self.session_id = created["id"]
        return self.history_store.session_dir(self.screenshots_dir, self.session_id)

    def _delete_unsaved_session(self):
        # видаляю незавершену сесію
        if self.history_store is None:
            return
        if not self.session_id:
            return
        if self.session_saved:
            return
        try:
            self.history_store.delete_session(self.screenshots_dir, self.session_id)
        except Exception:
            pass

    # --- запуск пайплайна ---

    def run_pipeline(self):
        import analysis_pipeline
        import history_store
        self.history_store = history_store

        checkpoint = make_checkpoint(self.job_dir, self.job)
        log("start, resume from frame %d" % checkpoint.frames_done)

        job = self.job
        return analysis_pipeline.run_analysis(
            job["video_path"], job["prompt_text"], self.language, job["max_frames"],
            job["thinking_level"], job["media_resolution"], self.screenshots_dir,
            is_cancelled=self.control.is_cancelled,
            set_status=self.status.set_status,
            set_progress=self.status.set_progress,
            api_tier=job.get("api_tier", "free"),
            session_dir=None,
            cache_root=_path(self.job_dir, CACHE_DIRNAME),
            checkpoint=checkpoint,
            session_factory=self.create_session,
        )

    # --- кінець аналізу ---

    def finish_without_result(self):
        # пайплайн повернув None: скасування або таймаут
        if self.control.cancelled.is_set():
            self.status.finish(STATE_CANCELLED)
            log("cancelled")
            return
        if not self.status.terminal:
            self._finish_stopped(STATE_TIMEOUT, _timeout_error(self.control.timeout_reason))

    def write_result(self, results, failed_batches, quota_hit):
        atomic_write_json(_path(self.job_dir, RESULT_FILE), {
            "job_id": self.job.get("job_id"),
            "prompt_text": self.job["prompt_text"],
            "results": results,
            "failed_batches": failed_batches,
            "quota_hit": bool(quota_hit),
            "session_id": self.session_id,
            "session_saved": bool(self.session_saved),
            "finished_at": time.time(),
        })

    def finish_done(self, count, partial):
        self.status.set_progress(100)
        # спершу сповіщення, потім статус (вібрацію дає сам канал)
        title_key = "done_title"
        if partial:
            title_key = "done_partial_title"
        with self.finish_lock:
            if count > 0:
                notified = self._notify_end(title_key, "done_text", count=count)
            else:
                notified = self._notify_end(title_key, "done_nothing_text")
            if not self.status.finish(STATE_DONE, progress=100.0, count=count, notified=notified):
                return
        log("done, %d results, notified %s" % (count, notified))

    def handle_output(self, output):
        if output is None:
            self.finish_without_result()
            return
        results, history_records, failed_batches, quota_hit = output
        self.session_saved = self.history_store.finish_session(
            self.screenshots_dir, self.session_id, history_records,
            failed_batches=failed_batches, quota_hit=quota_hit)
        self.write_result(results, failed_batches, quota_hit)
        # чекпойнт більше не потрібен
        _remove_file(_path(self.job_dir, CHECKPOINT_FILE))
        partial = bool(failed_batches) or bool(quota_hit)
        self.finish_done(len(results), partial)

    def handle_crash(self, error):
        log("job crashed:\n" + traceback.format_exc())
        if self.control.cancelled.is_set():
            self.status.finish(STATE_CANCELLED)
            return
        self._finish_stopped(STATE_FAILED, _error_info(error))

    def cleanup(self):
        self.stop_watch.set()
        self._delete_unsaved_session()
        shutil.rmtree(_path(self.job_dir, CACHE_DIRNAME), ignore_errors=True)
        if self.control.cancelled.is_set():
            _remove_file(_path(self.job_dir, CHECKPOINT_FILE))

    # --- головна ф-ція запуску ---

    def run(self):
        self.control.clear_stale_flags()
        self.notifier.show_progress(self.status.current_progress(), force=True)
        self.start_watcher()
        try:
            output = self.run_pipeline()
            self.handle_output(output)
        except BaseException as error:
            self.handle_crash(error)
            # ctrl+c і sys.exit не ковтаю, пускаю далі
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                raise
        finally:
            self.cleanup()
            # результат уже надіслано, тепер прибираю прогрес і зупиняю сервіс
            self.notifier.remove_progress()
            self.notifier.stop_service()


def run_job(job_dir):
    # точка входу фонового аналізу
    _start_log(job_dir)
    job = read_job(job_dir)
    if not job:
        log("job.json not found in %s" % job_dir)
        return
    runner = JobRunner(job_dir, job)
    runner.run()


def main():
    job_dir = os.environ.get("PYTHON_SERVICE_ARGUMENT")
    if not job_dir:
        print("[service] PYTHON_SERVICE_ARGUMENT is empty, nothing to do")
        return
    run_job(job_dir)


# запуск сервісу, PYTHON_SERVICE_ARGUMENT є тільки в процесі сервісу
if __name__ == "__main__" or os.environ.get("PYTHON_SERVICE_ARGUMENT"):
    main()

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com