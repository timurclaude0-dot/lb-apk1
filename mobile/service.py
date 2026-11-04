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

# сервіс не має вікна й аргументів командного рядка, ківі не повинен їх розбирати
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
# андроїд 15 дає датасінк ~6 год на добу, свій запобіжник ставлю трохи раніше
SOFT_LIMIT_SEC = 5.5 * 3600
# скільки секунд даю старому процесу сервісу померти перед повторним стартом
RESTART_GUARD_SEC = 4.0

# тру, якщо ми на андроїд (там є ця змінна)
RUNS_IN_SERVICE = os.environ.get("ANDROID_ARGUMENT") is not None

# ---------- тексти (щоб сервіс не залежав від localization.py) ----------

TEXTS = {
    "ua": {
        "title": "LookBack",
        "running": "Аналіз відео триває",
        "progress": "Аналіз відео: {pct}%",
        "done_title": "Звіт готовий",
        "done_text": "Знайдено моментів: {count}. Натисніть, щоб переглянути.",
        "failed_title": "Аналіз не завершено",
        "failed_text": "Сталася помилка. Відкрийте застосунок, щоб продовжити.",
        "timeout_title": "Аналіз призупинено",
        "timeout_text": "Android обмежує фонову роботу в часі. Відкрийте застосунок, щоб продовжити.",
        "channel_progress": "Хід аналізу",
        "channel_result": "Результат аналізу",
        "service_died": "Фоновий аналіз несподівано зупинився.",
        "timeout": "Android зупинив фонову роботу за часом.",
        "resume_question": "Аналіз перервано. Продовжити з місця зупинки?",
        "start_failed": "Не вдалося запустити фоновий аналіз.",
    },
    "en": {
        "title": "LookBack",
        "running": "Video analysis in progress",
        "progress": "Analyzing video: {pct}%",
        "done_title": "Report ready",
        "done_text": "Moments found: {count}. Tap to view.",
        "failed_title": "Analysis did not finish",
        "failed_text": "An error occurred. Open the app to continue.",
        "timeout_title": "Analysis paused",
        "timeout_text": "Android limits background work time. Open the app to continue.",
        "channel_progress": "Analysis progress",
        "channel_result": "Analysis result",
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
    # пишу у тимчасовий файл у тій самій теці, потім os.replace (атомарно на одній
    # файловій системі). читач бачить або старий файл, або новий, але ніколи половину
    tmp_path = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        _write_json_file(tmp_path, data)
        os.replace(tmp_path, path)
        return True
    except OSError:
        _remove_file(tmp_path)
        return False


def read_json(path, default=None):
    # нема файлу, битий джейсон, не словник: віддаю default, а не падаю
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
    # "" = стандартна іконка застосунку в сповіщенні п4а (потім замінюю своєю)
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
    # по цьому відбитку розумію, що це те саме відео і той самий запит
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
    # імпорт тут, а не вгорі, щоб main.py не тягнув пайплайн, коли йому треба тільки протокол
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


# ---------- лог у файл (у логкат теж, через print) ----------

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


# ---------- сповіщення (тільки андроїд, помилки сповіщень ніколи не валять аналіз) ----------

PROGRESS_CHANNEL_ID = "lookback_progress"
RESULT_CHANNEL_ID = "lookback_result"
# п4а ставить форграунд-сповіщення з id = номер сервісу (у нас один сервіс, тому 1)
# те саме id, щоб мій текст із прогресом замінив його, а не плодив друге
PROGRESS_NOTIFICATION_ID = 1
RESULT_NOTIFICATION_ID = 2


class Notifier:
    def __init__(self, language, vibration):
        self.language = language
        self.vibration = vibration or {}
        self.ok = False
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
        # беру все потрібне з джави. якщо контексту нема, ok лишається False
        from jnius import autoclass, cast
        self.autoclass = autoclass
        self.cast = cast
        PythonService = autoclass("org.kivy.android.PythonService")
        self.ctx = PythonService.mService
        if self.ctx is None:
            raise RuntimeError("no service context")
        Context = autoclass("android.content.Context")
        manager = self.ctx.getSystemService(Context.NOTIFICATION_SERVICE)
        self.nm = cast("android.app.NotificationManager", manager)
        self.sdk = autoclass("android.os.Build$VERSION").SDK_INT
        self._make_channels()

    def _t(self, key, **kwargs):
        return ui_text(key, self.language, **kwargs)

    def _make_channels(self):
        # канали потрібні тільки з андроїд 8 (sdk 26)
        if self.sdk < 26:
            return
        NotificationChannel = self.autoclass("android.app.NotificationChannel")
        NotificationManager = self.autoclass("android.app.NotificationManager")
        JString = self.autoclass("java.lang.String")

        progress = NotificationChannel(
            PROGRESS_CHANNEL_ID, JString(self._t("channel_progress")),
            NotificationManager.IMPORTANCE_LOW)
        progress.setShowBadge(False)
        self.nm.createNotificationChannel(progress)

        result = NotificationChannel(
            RESULT_CHANNEL_ID, JString(self._t("channel_result")),
            NotificationManager.IMPORTANCE_DEFAULT)
        # вібрацію роблю сама (з силою з налаштувань застосунку), канал мовчить
        result.enableVibration(False)
        result.setSound(None, None)
        self.nm.createNotificationChannel(result)

    def _open_app_intent(self):
        Intent = self.autoclass("android.content.Intent")
        PendingIntent = self.autoclass("android.app.PendingIntent")
        PythonActivity = self.autoclass("org.kivy.android.PythonActivity")
        intent = Intent(self.ctx, PythonActivity)
        intent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
        flags = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT
        return PendingIntent.getActivity(self.ctx, 0, intent, flags)

    def _make_builder(self, channel_id, title, text):
        # спільна частина для сповіщення з прогресом і для фінального
        JString = self.autoclass("java.lang.String")
        Builder = self.autoclass("android.app.Notification$Builder")
        if self.sdk >= 26:
            builder = Builder(self.ctx, channel_id)
        else:
            builder = Builder(self.ctx)
        builder.setSmallIcon(self.ctx.getApplicationInfo().icon)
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

    def show_final(self, title_key, text_key, **kwargs):
        if not self.ok:
            return
        try:
            title = self._t(title_key)
            text = self._t(text_key, **kwargs)
            builder = self._make_builder(RESULT_CHANNEL_ID, title, text)
            builder.setAutoCancel(True)
            self.nm.notify(RESULT_NOTIFICATION_ID, builder.build())
        except Exception:
            log("show_final failed:\n" + traceback.format_exc())

    def _do_vibrate(self, duration_ms):
        amplitude = _clamp(float(self.vibration.get("strength", 0.6)), 0.0, 1.0)
        if amplitude <= 0:
            return
        Context = self.autoclass("android.content.Context")
        vibrator = self.ctx.getSystemService(Context.VIBRATOR_SERVICE)
        if vibrator is None:
            return
        if self.sdk >= 26:
            VibrationEffect = self.autoclass("android.os.VibrationEffect")
            amp = _clamp(round(amplitude * 255), 1, 255)
            vibrator.vibrate(VibrationEffect.createOneShot(duration_ms, amp))
        else:
            vibrator.vibrate(duration_ms)

    def vibrate(self, duration_ms=2000):
        # так само, як haptic_feedback у main.py, але з параметрами з job.json
        if not self.ok:
            return
        if not self.vibration.get("enabled", True):
            return
        try:
            self._do_vibrate(duration_ms)
        except Exception:
            log("vibrate failed:\n" + traceback.format_exc())

    def app_in_foreground(self):
        # якщо застосунок на екрані, людина і так бачить результат, не смикаю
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
        for proc in manager.getRunningAppProcesses().toArray():
            # 100 = IMPORTANCE_FOREGROUND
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
        # прапор таймауту від попереднього запуску не повинен зупинити новий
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
        # це віддаю в analysis_pipeline: будь-яка причина зупинитись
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
        # основний потік може сидіти в запиті до джеміні, тому фіксую таймаут
        # одразу звідси: чекпойнти попередніх пачок уже на диску
        error = _timeout_error(self.control.timeout_reason)
        if self.status.finish(STATE_TIMEOUT, error=error):
            log("timeout (%s), stopping" % self.control.timeout_reason)
            self.notifier.show_final("timeout_title", "timeout_text")

    # --- сесія історії ---

    def create_session(self):
        # ф-ція для пайплайна, він викликає її, коли готовий писати кадри
        video_name = os.path.basename(self.job["video_path"])
        created = self.history_store.create_session(
            self.screenshots_dir, video_name, self.job["prompt_text"])
        self.session_id = created["id"]
        return self.history_store.session_dir(self.screenshots_dir, self.session_id)

    def _delete_unsaved_session(self):
        # сесія, яка не дійшла до кінця, не лишається на диску (як було в main.py)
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
            error = _timeout_error(self.control.timeout_reason)
            self.status.finish(STATE_TIMEOUT, error=error)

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

    def finish_done(self, count):
        self.status.set_progress(100)
        if not self.status.finish(STATE_DONE, progress=100.0, count=count):
            return
        log("done, %d results" % count)
        if not self.notifier.app_in_foreground():
            self.notifier.show_final("done_title", "done_text", count=count)
            self.notifier.vibrate()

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
        self.finish_done(len(results))

    def handle_crash(self, error):
        log("job crashed:\n" + traceback.format_exc())
        if self.control.cancelled.is_set():
            self.status.finish(STATE_CANCELLED)
            return
        if self.status.finish(STATE_FAILED, error=_error_info(error)):
            if not self.notifier.app_in_foreground():
                self.notifier.show_final("failed_title", "failed_text")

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


def run_job(job_dir):
    # точка входу всього фонового аналізу. завжди закінчується термінальним статусом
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


# п4а запускає точку входу сервісу як __main__, а змінна PYTHON_SERVICE_ARGUMENT
# є тільки в процесі сервісу, тому звичайний import service у застосунку нічого не запускає
if __name__ == "__main__" or os.environ.get("PYTHON_SERVICE_ARGUMENT"):
    main()

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com