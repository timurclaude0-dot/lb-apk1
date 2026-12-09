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

# main.py, мобільна версія на ківі

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import os
import stat
import threading
import time
import uuid
import webbrowser
import shutil
import json
from datetime import datetime
from kivy.uix.modalview import ModalView
from kivy.uix.scatterlayout import ScatterLayout
from kivy.uix.image import AsyncImage
from plyer import storagepath

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.properties import BooleanProperty, DictProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.screenmanager import FadeTransition, Screen, ScreenManager
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.utils import platform

import motion
# анімації слухаються системного налаштування андроїда
motion.install()

import config
import settings_store
import theme
from localization import Localization, detect_system_language
from extra_strings import install_extra_strings, frames_text, day_title
from video_tools import format_time, get_video_duration_sec, save_video_preview
import gemini_tools
import pdf_export
import thermal_guard
import history_store
import service as analysis_service
import tutorial

# ліміт запиту в символах
MAX_CHARS_IN_PROMPT = 200

# максимальна довжина відео на телефоні
MAX_VIDEO_DURATION_SEC = 35 * 60

# скільки секунд даю апці закритись самій, якщо при виході ще йде аналіз
# потім завершую процес примусово
EXIT_GRACE_SEC = 3.0

# два режими, модель одна, режим міняє кількість кадрів і "мислення"
MODE_FAST = "fast"
MODE_DETAIL = "detail"

FAST_MODE_FRAMES = 200
FAST_MODE_THINKING_LEVEL = "minimal"
FAST_MODE_MEDIA_RESOLUTION = "MEDIA_RESOLUTION_LOW"

# рівні "Детально": (thinking, кількість кадрів, роздільність)
# "Високий" і "Максимальний" на телефоні тільки заблоковані
DETAIL_LEVELS = [
    ("minimal", 400, "MEDIA_RESOLUTION_LOW"),   # слабкий
    ("low", 800, "MEDIA_RESOLUTION_LOW"),       # середній
]

# назви всіх чотирьох рівнів для повзунка (ключі локалізації)
# перші два справжні, решта два заблоковані
DETAIL_LEVEL_KEYS = ["level_light", "level_medium", "level_high", "level_max"]

SCREENSHOTS_SUBFOLDER = "screenshots"
HISTORY_META_FILENAME = "meta.json"

# статуси-підказки, малюю жовтим
WARNING_STATUS_KEYS = ("status_choose_video_first", "status_choose_mode", "status_write_query",
                       "status_prompt_too_long", "thermal_slow", "thermal_pause")


def get_screenshots_dir(app):
    # ф-ція шляху до теки з кадрами, не забути її
    screenshots_dir = os.path.join(app.user_data_dir, SCREENSHOTS_SUBFOLDER)
    os.makedirs(screenshots_dir, exist_ok=True)
    return screenshots_dir


def migrate_legacy_screenshots(app):
    # ф-ція очистки при старті, не забути її
    # стару плоску історію стираю (history_store.cleanup_legacy)
    # і теки сесій від убитого аналізу
    screenshots_dir = get_screenshots_dir(app)
    history_store.cleanup_legacy(screenshots_dir)
    # поки сервіс аналізує, сесії не чіпаю
    if not analysis_service.is_job_active(analysis_service.job_dir_for(app.user_data_dir)):
        history_store.cleanup_stale_sessions(screenshots_dir)


def cleanup_cache_folders(screenshots_dir):
    # ф-ція чистки кешу кадрів, не забути її
    # стираю теки .cache_ від убитого аналізу
    for name in os.listdir(screenshots_dir):
        if not name.startswith(".cache_"):
            continue
        folder_path = os.path.join(screenshots_dir, name)
        shutil.rmtree(folder_path, ignore_errors=True)

API_KEY_INSTRUCTIONS_URL = "https://aistudio.google.com/apikey"

# тип ключа лежить в окремому файлі
API_TIER_FILENAME = "api_tier.txt"
PICKED_VIDEOS_SUBFOLDER = "picked_videos"


def load_api_tier(user_data_dir):
    # беру тип ключа з файлу, нема файлу - "free"
    path = os.path.join(user_data_dir, API_TIER_FILENAME)
    try:
        with open(path, "r", encoding="utf-8") as f:
            value = f.read().strip()
    except OSError:
        return "free"
    if value == "paid":
        return "paid"
    return "free"


def save_api_tier(user_data_dir, tier):
    path = os.path.join(user_data_dir, API_TIER_FILENAME)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(tier)
    except OSError as error:
        print("Не вдалось зберегти тип ключа:", error)


def delete_api_tier_file(user_data_dir):
    # для кнопки "Видалити всі дані", файл типу ключа теж стираю
    path = os.path.join(user_data_dir, API_TIER_FILENAME)
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError as error:
        print("Не вдалось видалити тип ключа:", error)


def cleanup_picked_videos(app, keep_paths):
    # ф-ція чистки копій відео, не забути її
    # лишаю копії з keep_paths, решту стираю
    folder = os.path.join(app.user_data_dir, PICKED_VIDEOS_SUBFOLDER)
    if not os.path.isdir(folder):
        return

    keep = []
    for keep_path in keep_paths:
        if keep_path:
            keep.append(os.path.abspath(keep_path))

    for name in os.listdir(folder):
        path = os.path.abspath(os.path.join(folder, name))
        if path in keep:
            continue
        try:
            os.remove(path)
        except OSError:
            pass


PREVIEW_SUBFOLDER = "preview"


def get_preview_dir(app):
    # ф-ція теки прев'ю, не забути її
    preview_dir = os.path.join(app.user_data_dir, PREVIEW_SUBFOLDER)
    os.makedirs(preview_dir, exist_ok=True)
    return preview_dir


def delete_file_quiet(path):
    # видаляю файл
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


def clear_preview_folder(app):
    # на старті стираю прев'ю, що лишились з минулого запуску
    preview_dir = get_preview_dir(app)
    for name in os.listdir(preview_dir):
        delete_file_quiet(os.path.join(preview_dir, name))


def set_keep_screen_on(enabled):
    # ф-ція "екран не гасне", не забути її
    # на андроїд ставлю або знімаю прапорець FLAG_KEEP_SCREEN_ON на вікні
    # через run_on_ui_thread
    if platform != "android":
        return
    try:
        from jnius import autoclass
        from android.runnable import run_on_ui_thread

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        LayoutParams = autoclass("android.view.WindowManager$LayoutParams")

        @run_on_ui_thread
        def apply_flag():
            window = PythonActivity.mActivity.getWindow()
            if enabled:
                window.addFlags(LayoutParams.FLAG_KEEP_SCREEN_ON)
            else:
                window.clearFlags(LayoutParams.FLAG_KEEP_SCREEN_ON)

        apply_flag()
    except Exception as error:
        print("Не вдалось змінити прапорець екрана:", error)


def fade_in_widgets(widgets, first_delay=0.0, step=0.07, duration=0.3):
    # ф-ція плавної появи, не забути її
    # кожен віджет ховаю (opacity 0), а потім по черзі показую
    # якщо у віджета є rise, він ще й трохи піднімається на місце
    for number, widget in enumerate(widgets):
        if not motion.is_on():
            widget.opacity = 1
            continue
        widget.opacity = 0
        if hasattr(widget, "rise"):
            widget.rise = -dp(8)
        delay = first_delay + step * number

        def start_fade(dt, target=widget):
            if hasattr(target, "rise"):
                Animation(opacity=1, rise=0, duration=duration, t="out_cubic").start(target)
            else:
                Animation(opacity=1, duration=duration, t="out_cubic").start(target)

        Clock.schedule_once(start_fade, delay)


def animate_press(widget):
    Animation.cancel_all(widget, "scale")
    Animation(scale=0.96, duration=0.08, t="out_quad").start(widget)
    # легка вібрація на дотик для всіх кнопок з animate_press
    haptic_feedback()


def animate_release(widget):
    Animation.cancel_all(widget, "scale")
    Animation(scale=1.0, duration=0.15, t="out_back").start(widget)


def open_url(url):
    if platform == "android":
        try:
            from jnius import autoclass, cast
            Intent = autoclass("android.content.Intent")
            Uri = autoclass("android.net.Uri")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
            current_activity = cast("android.app.Activity", PythonActivity.mActivity)
            current_activity.startActivity(intent)
        except Exception:
            pass
    else:
        webbrowser.open(url)


def request_android_permissions():
    if platform != "android":
        return
    try:
        from android.permissions import request_permissions, Permission
        request_permissions([
            Permission.READ_EXTERNAL_STORAGE,
            Permission.WRITE_EXTERNAL_STORAGE,
            Permission.INTERNET,
        ])
    except Exception:
        pass


def request_notification_permission():
    # андроїд 13+: дозвіл POST_NOTIFICATIONS для сповіщень
    # прошу на першому старті аналізу
    # тру, якщо системне вікно з дозволом зараз відкрилось
    if platform != "android":
        return False
    try:
        from jnius import autoclass
        if autoclass("android.os.Build$VERSION").SDK_INT < 33:
            return False
        from android.permissions import check_permission, request_permissions
        name = "android.permission.POST_NOTIFICATIONS"
        if not check_permission(name):
            request_permissions([name])
            return True
    except Exception:
        pass
    return False


def open_notification_settings():
    # ф-ція відкриття налаштувань сповіщень LookBack, не забути її
    # вимкнений тільки канал результату - відкриваю сам канал
    if platform != "android":
        return
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Intent = autoclass("android.content.Intent")
        Settings = autoclass("android.provider.Settings")
        Uri = autoclass("android.net.Uri")
        activity = PythonActivity.mActivity
        package = activity.getPackageName()
        sdk = autoclass("android.os.Build$VERSION").SDK_INT
        # канал результату залежить від вібрації в налаштуваннях
        app = App.get_running_app()
        vibration_on = bool(app.vibration_enabled) if app is not None else True
        if sdk >= 26:
            if analysis_service.result_channel_blocked(vibration_on):
                intent = Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                intent.putExtra(Settings.EXTRA_CHANNEL_ID,
                                analysis_service.result_channel_id(vibration_on))
            else:
                intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            intent.putExtra(Settings.EXTRA_APP_PACKAGE, package)
        else:
            # андроїд 7: сторінка застосунку
            intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
            intent.setData(Uri.parse("package:" + package))
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        activity.startActivity(intent)
    except Exception as error:
        print("Не вдалось відкрити налаштування сповіщень:", error)


# ---------------------------------------------------------------------
# свій вибір відео замість плаєр філчузера на андроїді
# керую інтентом сам і копіюю вміст через контент резолвер у файл застосунку
# дві точки входу:
# - open_native_video_picker_files() це ACTION_OPEN_DOCUMENT (Файли, драйв)
# - open_native_video_picker_gallery() це ACTION_PICK, одразу галерея
# результат вертається в один обробник _on_activity_result,
# розрізняю по реквест коду
# обробники в словнику:
# - on_start(name, total) файл обрано, копіювання почалось
# - on_progress(copied, total) скільки вже скопійовано
# - on_done(path, failed) кінець: path є - успіх, path нан і failed фолс - нічого не обрали
# - is_cancelled() тру якщо завантаження вже не треба
# ---------------------------------------------------------------------
_video_pick_handlers = None
REQUEST_CODE_PICK_VIDEO_FILES = 0x4A11
REQUEST_CODE_PICK_VIDEO_GALLERY = 0x4A12

# блок копіювання 4 МБ
COPY_BLOCK_SIZE = 4 * 1024 * 1024


def register_video_picker_listener():
    # реєструю обробник результату інтента, викликати один раз на старті
    if platform != "android":
        return
    try:
        from android import activity
        activity.bind(on_activity_result=_on_activity_result)
    except Exception:
        pass


def _call_later(func, *args):
    # виклик у головному потоці ківі
    if func is None:
        return
    Clock.schedule_once(lambda dt: func(*args))


def _on_activity_result(request_code, result_code, intent):
    global _video_pick_handlers
    if request_code not in (REQUEST_CODE_PICK_VIDEO_FILES, REQUEST_CODE_PICK_VIDEO_GALLERY):
        return

    handlers = _video_pick_handlers
    _video_pick_handlers = None
    if handlers is None:
        return

    # галерею закрили без вибору, це не помилка
    RESULT_OK = -1
    if result_code != RESULT_OK or intent is None:
        _call_later(handlers["on_done"], None, False)
        return

    try:
        uri = intent.getData()
    except Exception:
        uri = None

    if uri is None:
        _call_later(handlers["on_done"], None, True)
        return

    # копіювання в потоці
    threading.Thread(target=_copy_uri_to_local_file, args=(uri, handlers), daemon=True).start()


def _query_name_and_size(resolver, uri):
    # ім'я і розмір файлу від провайдера, розмір -1 якщо невідомий
    name = None
    size = -1
    try:
        from jnius import autoclass
        OpenableColumns = autoclass("android.provider.OpenableColumns")
        cursor = resolver.query(uri, None, None, None, None)
        if cursor is None:
            return name, size
        try:
            if cursor.moveToFirst():
                index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if index >= 0:
                    name = cursor.getString(index)
                index = cursor.getColumnIndex(OpenableColumns.SIZE)
                if index >= 0 and not cursor.isNull(index):
                    size = cursor.getLong(index)
        finally:
            cursor.close()
    except Exception:
        pass
    return name, size


def _clean_file_name(name):
    # чищу ім'я від провайдера, лишаю тільки сам файл без теки
    name = (name or "").replace("\\", "/")
    name = os.path.basename(name).strip()
    if name in ("", ".", ".."):
        return ""
    return name


def _unique_path(folder, name):
    # якщо такий файл вже є (старе відео), додаю _1, _2 ...
    base, ext = os.path.splitext(name)
    path = os.path.join(folder, name)
    number = 1
    while os.path.exists(path):
        path = os.path.join(folder, base + "_" + str(number) + ext)
        number += 1
    return path


def _make_progress_reporter(on_progress):
    # прогрес шлю не частіше ніж раз на 0.1 с
    last_time = [0.0]

    def report(copied, total):
        now = time.time()
        if now - last_time[0] < 0.1:
            return
        last_time[0] = now
        _call_later(on_progress, copied, total)

    return report


def _copy_with_fd(resolver, uri, part_path, total, report, is_cancelled):
    # основний спосіб: беру дескриптор і читаю пайтоном блоками по 4 МБ
    pfd = resolver.openFileDescriptor(uri, "r")
    if pfd is None:
        raise OSError("openFileDescriptor дав None")
    try:
        fd = pfd.detachFd()
    finally:
        try:
            pfd.close()
        except Exception:
            pass

    try:
        src = os.fdopen(fd, "rb")
    except Exception:
        os.close(fd)
        raise

    copied = 0
    with src:
        # розмір від провайдера невідомий, пробую взяти з дескриптора
        if total <= 0:
            try:
                info = os.fstat(src.fileno())
                if stat.S_ISREG(info.st_mode):
                    total = info.st_size
            except OSError:
                pass
        with open(part_path, "wb") as dst:
            while True:
                if is_cancelled():
                    break
                chunk = src.read(COPY_BLOCK_SIZE)
                if not chunk:
                    break
                dst.write(chunk)
                copied += len(chunk)
                report(copied, total)
    return copied


def _copy_with_java(resolver, uri, part_path, total, report):
    # запасний спосіб: копіює сама джава (FileUtils.copy, андроїд 10+)
    # прогрес дивлюсь по розміру .part в окремому потоці
    from jnius import autoclass
    sdk = autoclass("android.os.Build$VERSION").SDK_INT

    input_stream = resolver.openInputStream(uri)
    if input_stream is None:
        raise OSError("openInputStream дав None")

    done = [False]

    def watch():
        while not done[0]:
            time.sleep(0.2)
            try:
                report(os.path.getsize(part_path), total)
            except OSError:
                pass

    output_stream = None
    try:
        if sdk >= 29:
            FileOutputStream = autoclass("java.io.FileOutputStream")
            FileUtils = autoclass("android.os.FileUtils")
            output_stream = FileOutputStream(part_path)
            threading.Thread(target=watch, daemon=True).start()
            copied = FileUtils.copy(input_stream, output_stream)
        else:
            # старий андроїд: цикл через пайджніус, але блоком 1 МБ
            copied = 0
            java_buffer = bytearray(1024 * 1024)
            with open(part_path, "wb") as out_file:
                while True:
                    read_count = input_stream.read(java_buffer)
                    if read_count == -1:
                        break
                    out_file.write(bytes(java_buffer[:read_count]))
                    copied += read_count
                    report(copied, total)
    finally:
        done[0] = True
        if output_stream is not None:
            try:
                output_stream.close()
            except Exception:
                pass
        try:
            input_stream.close()
        except Exception:
            pass
    return copied


def _copy_uri_to_local_file(uri, handlers):
    # працює в потоці
    # пишу в тимчасовий .part, після успіху перейменовую
    # старе відео не чіпаю, .part після помилки видаляю
    is_cancelled = handlers["is_cancelled"]
    part_path = None
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        resolver = PythonActivity.mActivity.getContentResolver()

        name, total = _query_name_and_size(resolver, uri)
        name = _clean_file_name(name) or ("video_" + str(int(time.time())) + ".mp4")
        _call_later(handlers["on_start"], name, total)

        app = App.get_running_app()
        folder = os.path.join(app.user_data_dir, PICKED_VIDEOS_SUBFOLDER)
        os.makedirs(folder, exist_ok=True)
        part_path = os.path.join(folder, "." + uuid.uuid4().hex + ".part")

        report = _make_progress_reporter(handlers["on_progress"])
        started = time.time()
        method = "fd"
        try:
            copied = _copy_with_fd(resolver, uri, part_path, total, report, is_cancelled)
        except Exception as error:
            print("LookBack: openFileDescriptor не спрацював, копіюю через джаву:", error)
            delete_file_quiet(part_path)
            method = "java"
            copied = _copy_with_java(resolver, uri, part_path, total, report)

        if is_cancelled():
            print("LookBack: завантаження відео скасовано")
            return

        seconds = max(time.time() - started, 0.001)
        size_mb = copied / (1024 * 1024)
        print("LookBack: відео скопійовано (%s): %.1f МБ за %.1f с, %.1f МБ/с"
              % (method, size_mb, seconds, size_mb / seconds))

        dest_path = _unique_path(folder, name)
        os.rename(part_path, dest_path)
        part_path = None
        _call_later(handlers["on_done"], dest_path, False)
    except Exception as error:
        print("Помилка копіювання обраного файлу:", error)
        if not is_cancelled():
            _call_later(handlers["on_done"], None, True)
    finally:
        if part_path:
            delete_file_quiet(part_path)


def _open_android_intent(action, request_code, mime_type, handlers, data_uri_builder=None):
    global _video_pick_handlers
    _video_pick_handlers = handlers
    try:
        from jnius import autoclass, cast
        Intent = autoclass("android.content.Intent")
        PythonActivity = autoclass("org.kivy.android.PythonActivity")

        intent = Intent(action)
        if data_uri_builder is not None:
            intent.setData(data_uri_builder())
        else:
            intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.setType(mime_type)

        current_activity = cast("android.app.Activity", PythonActivity.mActivity)
        current_activity.startActivityForResult(intent, request_code)
    except Exception as e:
        print("Не вдалось відкрити пікер файлів:", e)
        _video_pick_handlers = None
        _call_later(handlers["on_done"], None, True)


def _make_handlers(on_done, on_start, on_progress, is_cancelled):
    if is_cancelled is None:
        is_cancelled = lambda: False
    return {
        "on_done": on_done,
        "on_start": on_start,
        "on_progress": on_progress,
        "is_cancelled": is_cancelled,
    }


def open_native_video_picker_files(on_done, on_start=None, on_progress=None, is_cancelled=None):
    # загальний системний пікер (Файли, драйв і т.д.), на компі плаєр
    # на компі файл не копіюю, тому on_start і on_progress не викликаються
    if platform != "android":
        try:
            from plyer import filechooser
            filechooser.open_file(
                on_selection=lambda sel: _call_later(on_done, sel[0] if sel else None, False),
                filters=[["Video", "*.mp4", "*.avi", "*.mov", "*.mkv"]],
            )
        except Exception:
            _call_later(on_done, None, True)
        return

    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    handlers = _make_handlers(on_done, on_start, on_progress, is_cancelled)
    _open_android_intent(Intent.ACTION_OPEN_DOCUMENT, REQUEST_CODE_PICK_VIDEO_FILES, "video/*", handlers)


def open_native_video_picker_gallery(on_done, on_start=None, on_progress=None, is_cancelled=None):
    # ACTION_PICK на медіастор, одразу відкриває галерею без вибору провайдера
    if platform != "android":
        # на компі галереї нема, той самий діалог що й для файлів
        open_native_video_picker_files(on_done, on_start, on_progress, is_cancelled)
        return

    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    MediaStore = autoclass("android.provider.MediaStore$Video$Media")

    def build_uri():
        return MediaStore.EXTERNAL_CONTENT_URI

    handlers = _make_handlers(on_done, on_start, on_progress, is_cancelled)
    _open_android_intent(Intent.ACTION_PICK, REQUEST_CODE_PICK_VIDEO_GALLERY, "video/*", handlers, build_uri)


def get_safe_insets():
    if platform != "android":
        return 0, 0, 0, 0
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        activity = PythonActivity.mActivity
        decor_view = activity.getWindow().getDecorView()
        insets = decor_view.getRootWindowInsets()
        if insets is None:
            return 0, 0, 0, 0

        Build_VERSION = autoclass("android.os.Build$VERSION")
        sdk_int = Build_VERSION.SDK_INT

        top = insets.getSystemWindowInsetTop()
        bottom = insets.getSystemWindowInsetBottom()
        left = insets.getSystemWindowInsetLeft()
        right = insets.getSystemWindowInsetRight()

        if sdk_int >= 28:
            cutout = insets.getDisplayCutout()
            if cutout is not None:
                top = max(top, cutout.getSafeInsetTop())
                bottom = max(bottom, cutout.getSafeInsetBottom())
                left = max(left, cutout.getSafeInsetLeft())
                right = max(right, cutout.getSafeInsetRight())

        # віддаю пікселі *щоб не забути*
        return top, bottom, left, right
    except Exception:
        return 0, 0, 0, 0


def set_status_bar_icons(light_icons, bg_color):
    # ф-ція кольору іконок статус-бару, не забути її
    # світла тема - темні іконки, темна тема - світлі
    # на андроїд 11+ через InsetsController, на старших через SystemUiVisibility
    # до андроїд 15 фон статус-бару ставлю в колір фону
    if platform != "android":
        return
    try:
        from jnius import autoclass
        from android.runnable import run_on_ui_thread

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        AndroidColor = autoclass("android.graphics.Color")
        sdk = autoclass("android.os.Build$VERSION").SDK_INT

        APPEARANCE_LIGHT_STATUS_BARS = 8
        SYSTEM_UI_FLAG_LIGHT_STATUS_BAR = 0x2000

        @run_on_ui_thread
        def apply_icons():
            window = PythonActivity.mActivity.getWindow()
            if sdk < 35:
                red = int(bg_color[0] * 255)
                green = int(bg_color[1] * 255)
                blue = int(bg_color[2] * 255)
                window.setStatusBarColor(AndroidColor.rgb(red, green, blue))
            if sdk >= 30:
                controller = window.getInsetsController()
                if controller is not None:
                    value = 0 if light_icons else APPEARANCE_LIGHT_STATUS_BARS
                    controller.setSystemBarsAppearance(value, APPEARANCE_LIGHT_STATUS_BARS)
            else:
                view = window.getDecorView()
                flags = view.getSystemUiVisibility()
                if light_icons:
                    flags = flags & ~SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                else:
                    flags = flags | SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                view.setSystemUiVisibility(flags)

        apply_icons()
    except Exception as error:
        print("Не вдалось змінити іконки статус-бару:", error)


def haptic_feedback(amplitude=None, duration_ms=15):
    # ф-ція вібрації, не забути її
    # андроїд вібратор через пайджніус, на андроїд 8+ справжня амплітуда
    # через VibrationEffect.createOneShot
    # amplitude 0.0-1.0, якщо нан то з app.vibration_strength
    # duration_ms це довжина одного імпульсу (за замовчуванням легка вібрація на дотик)
    if platform != "android":
        return

    app = App.get_running_app()
    if app is not None and not app.vibration_enabled:
        return

    if amplitude is None:
        amplitude = app.vibration_strength if app is not None else 0.6
    amplitude = max(0.0, min(1.0, amplitude))
    if amplitude <= 0:
        return

    try:
        from jnius import autoclass

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Context = autoclass("android.content.Context")
        BuildVersion = autoclass("android.os.Build$VERSION")

        activity = PythonActivity.mActivity
        vib_service = activity.getSystemService(Context.VIBRATOR_SERVICE)
        if vib_service is None:
            return

        if BuildVersion.SDK_INT >= 26:
            VibrationEffect = autoclass("android.os.VibrationEffect")
            amplitude_int = max(1, min(255, round(amplitude * 255)))
            effect = VibrationEffect.createOneShot(duration_ms, amplitude_int)
            vib_service.vibrate(effect)
        else:
            # на старому андроїді амплітуди нема, тільки час
            vib_service.vibrate(duration_ms)
    except Exception:
        pass


def haptic_feedback_report_ready():
    # довга вібрація (~2 сек), коли звіт готовий
    haptic_feedback(duration_ms=2000)


class SoftModal(ModalView):
    # ф-ція-клас м'якого вікна, не забути її
    # відкриття: затемнення, вікно з'являється і трохи піднімається
    # закриття так само, у зворотний бік
    # soft_rise - на скільки піднімається (0 - тільки поява)
    # soft_offset - поточний зсув вниз, малюється через Translate у кв (SoftModal)
    soft_rise = dp(20)
    soft_offset = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._closing = False

    def on_pre_open(self):
        # стартую разом із затемненням
        self._closing = False
        Animation.cancel_all(self, "opacity", "soft_offset")
        if not motion.is_on():
            self.opacity = 1
            self.soft_offset = 0
            return
        self.opacity = 0
        self.soft_offset = self.soft_rise
        Animation(opacity=1, soft_offset=0, duration=0.22, t="out_cubic").start(self)

    def dismiss(self, *args, **kwargs):
        if kwargs.get("force") or not getattr(self, "_is_open", True) or not motion.is_on():
            return super().dismiss(*args, **kwargs)
        if self._closing:
            return
        self._closing = True
        Animation.cancel_all(self, "opacity", "soft_offset")
        anim = Animation(opacity=0, soft_offset=self.soft_rise * 0.6, duration=0.16, t="in_cubic")
        anim.bind(on_complete=lambda *_: self._finish_soft_dismiss(args, kwargs))
        anim.start(self)

    def _finish_soft_dismiss(self, args, kwargs):
        self._closing = False
        kwargs["animation"] = False
        super().dismiss(*args, **kwargs)

    def on_touch_down(self, touch):
        # поки вікно закривається, дотики ігнорую
        if self._closing:
            return True
        return super().on_touch_down(touch)


class ConfirmModal(SoftModal):
    # модалка підтвердження "Так / Ні", виїжджає знизу як MenuModal
    # on_confirm після "Так" і після dismiss
    # message_color і yes_color для кв (ConfirmModal)
    # порожній список = звичайні кольори з палітри
    # warning=True робить текст і кнопку "Так" жовтими, для питань "на свій ризик"
    message_text = StringProperty("")
    message_color = ListProperty([])
    yes_color = ListProperty([])
    # свої тексти кнопок, порожні = "Так" і "Ні"
    yes_text = StringProperty("")
    no_text = StringProperty("")

    def __init__(self, message_text="", on_confirm=None, warning=False, **kwargs):
        super().__init__(**kwargs)
        self.message_text = message_text
        self._on_confirm = on_confirm
        if warning:
            self.message_color = [1, 0.85, 0.25, 1]
            self.yes_color = [0.93, 0.68, 0.1, 1]

    def confirm(self):
        callback = self._on_confirm
        self.dismiss()
        if callback:
            callback()


class ModeInfoModal(SoftModal):
    # вікно з кнопки ⓘ біля "Тип аналізу": пояснює "Швидкий" і "Детально"
    # текст і кнопка "Зрозуміло" в кв
    pass


class VibrationSlider(Widget):
    # свій повзунок сили вібрації, малюю на канвасі
    min = NumericProperty(0.0)
    max = NumericProperty(1.0)
    value = NumericProperty(0.0)
    thumb_radius = NumericProperty(dp(11))
    track_height = NumericProperty(dp(4))

    # X центру кружка для кв, рахується в _update_thumb_x
    thumb_x = NumericProperty(0.0)

    def __init__(self, **kwargs):
        self.register_event_type("on_value")
        super().__init__(**kwargs)
        self.bind(
            pos=self._update_thumb_x,
            size=self._update_thumb_x,
            value=self._update_thumb_x,
            min=self._update_thumb_x,
            max=self._update_thumb_x,
            thumb_radius=self._update_thumb_x,
        )
        self._update_thumb_x()

    def _update_thumb_x(self, *args):
        span = self.max - self.min
        fraction = 0 if span == 0 else (self.value - self.min) / span
        fraction = min(max(fraction, 0), 1)
        usable_width = max(self.width - 2 * self.thumb_radius, 0)
        self.thumb_x = self.x + self.thumb_radius + fraction * usable_width

    def _value_from_touch_x(self, x):
        usable_width = self.width - 2 * self.thumb_radius
        if usable_width <= 0:
            return self.min
        fraction = (x - self.x - self.thumb_radius) / usable_width
        fraction = min(max(fraction, 0), 1)
        return self.min + fraction * (self.max - self.min)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        touch.grab(self)
        self.value = self._value_from_touch_x(touch.x)
        self.dispatch("on_value", self.value)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return False
        self.value = self._value_from_touch_x(touch.x)
        self.dispatch("on_value", self.value)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        return True

    def on_value(self, *args):
        # пустий, логіка підвішується з кв
        pass


class DetailLevelSlider(VibrationSlider):
    # повзунок рівнів "Детально", 4 позиції (0..3)
    # вільні перші allowed_count (слабкий і середній), решта заблоковані
    # малює його правило VibrationSlider в кв, плюс точки-зупинки в правилі DetailLevelSlider
    #
    # кружок їде за пальцем до останнього вільного рівня
    # відпустив - кружок доїжджає до найближчого рівня
    # у заблокованій зоні кружок трясеться і вертається,
    # і шлеться подія on_locked_tap
    allowed_count = NumericProperty(2)
    # поточний вибраний рівень, ціле число
    level = NumericProperty(0)

    def __init__(self, **kwargs):
        self.register_event_type("on_level_change")
        self.register_event_type("on_locked_tap")
        super().__init__(**kwargs)

    def on_level_change(self, *args):
        pass

    def on_locked_tap(self, *args):
        pass

    def _follow_touch(self, touch):
        raw_value = self._value_from_touch_x(touch.x)
        last_free_level = self.allowed_count - 1
        self.value = min(raw_value, last_free_level)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        touch.grab(self)
        Animation.cancel_all(self, "value")
        self._follow_touch(touch)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return False
        self._follow_touch(touch)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)

        raw_value = self._value_from_touch_x(touch.x)
        target_level = int(round(raw_value))

        if target_level >= self.allowed_count:
            self.dispatch("on_locked_tap")
            self._shake_back()
            return True

        self._snap_to(target_level)
        return True

    def _snap_to(self, target_level):
        # доїжджаю до рівня, подію шлю тільки якщо рівень змінився
        changed = target_level != self.level
        self.level = target_level
        Animation.cancel_all(self, "value")
        Animation(value=target_level, duration=0.18, t="out_cubic").start(self)
        if changed:
            self.dispatch("on_level_change", target_level)

    def _shake_back(self):
        # кружок трохи їде у заблоковану сторону і пружинить назад
        Animation.cancel_all(self, "value")
        push = Animation(value=self.level + 0.22, duration=0.07, t="out_quad")
        back = Animation(value=self.level, duration=0.2, t="out_back")
        (push + back).start(self)


class ToggleSwitch(ButtonBehavior, Widget):
    # свій перемикач вкл/викл, малює кв (ToggleSwitch)
    # knob_pos 0..1 це положення кружка, його плавно анімую при зміні active
    active = BooleanProperty(False)
    knob_pos = NumericProperty(0)

    def on_release(self):
        self.active = not self.active

    def on_active(self, instance, value):
        Animation.cancel_all(self, "knob_pos")
        Animation(knob_pos=1.0 if value else 0.0, duration=0.15, t="out_cubic").start(self)


class ModeSwitch(BoxLayout):
    # перемикач "Швидкий | Детально" з рухомою синьою підсвіткою
    # selected_mode приходить з головного екрана, а коли тапнули по половинці,
    # шлю подію on_pick
    # highlight_pos 0 це ліва половина, 1 права, highlight_alpha 0 це нічого не обрано
    selected_mode = StringProperty("")
    highlight_pos = NumericProperty(0)
    highlight_alpha = NumericProperty(0)

    def __init__(self, **kwargs):
        self.register_event_type("on_pick")
        super().__init__(**kwargs)

    def on_pick(self, *args):
        pass

    def pick(self, mode):
        self.dispatch("on_pick", mode)

    def on_selected_mode(self, instance, value):
        Animation.cancel_all(self)
        if value == "":
            Animation(highlight_alpha=0, duration=0.15).start(self)
            return

        target = 0 if value == MODE_FAST else 1
        # перша підсвітка з'являється одразу на місці
        if self.highlight_alpha < 0.05:
            self.highlight_pos = target
        Animation(highlight_pos=target, highlight_alpha=1, duration=0.22, t="out_cubic").start(self)


class SegmentButton(Button):
    is_selected = BooleanProperty(False)


class MaroonButton(ButtonBehavior, BoxLayout):
    # бордова кнопка "Налаштування" (з'являється при "Детально")
    # справа в ній поточний рівень, типу "Слабкий · 400"
    title_text = StringProperty("")
    summary_text = StringProperty("")
    scale = NumericProperty(1.0)


class MenuIconButton(Button):
    scale = NumericProperty(1.0)


class TrashIconButton(Button):
    scale = NumericProperty(1.0)


class MenuItemButton(Button):
    scale = NumericProperty(1.0)


class MenuModal(ModalView):
    # меню: панель зліва на всю висоту
    # ширину задає кв (до 320dp, не більше 85% екрана)
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, 1)
        self.pos_hint = {'x': 0, 'y': 0}
        self.background_color = (0, 0, 0, 0)
        # тру поки панель виїжджає назад, касання ігнорую
        self._closing = False

    def on_open(self):
        # панель виїжджає зліва
        self._closing = False
        target_x = self.x
        self.x = -self.width
        Animation(x=target_x, duration=0.22, t="out_cubic").start(self)

    def dismiss(self, *args, **kwargs):
        # закриття з анімацією: панель їде вліво, потім dismiss
        if kwargs.get("force") or not getattr(self, "_is_open", True):
            return super().dismiss(*args, **kwargs)
        if self._closing:
            return
        self._closing = True
        anim = Animation(x=-self.width, duration=0.18, t="in_cubic")
        anim.bind(on_complete=lambda *_: self._finish_dismiss(args, kwargs))
        anim.start(self)

    def _finish_dismiss(self, args, kwargs):
        self._closing = False
        super().dismiss(*args, **kwargs)

    def on_touch_down(self, touch):
        if self._closing:
            return True
        # свайп вліво закриває меню, крім руху на повзунку
        on_slider = any(
            isinstance(w, VibrationSlider) and w.collide_point(*touch.pos)
            for w in self.walk(restrict=True)
        )
        touch.ud["menu_swipe"] = self.collide_point(*touch.pos) and not on_slider
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if touch.ud.get("menu_swipe") and not self._closing:
            dx = touch.x - touch.ox
            dy = touch.y - touch.oy
            # тільки горизонтальний рух
            if dx < -dp(40) and abs(dx) > 2 * abs(dy):
                touch.ud["menu_swipe"] = False
                self.dismiss()
                return True
        return super().on_touch_move(touch)

    def open_history(self):
        # закриваю меню і відкриваю історію
        self.dismiss()
        HistoryModal().open()

    def open_about(self):
        AboutModal().open()

    def open_tutorial(self):
        # закриваю меню і запускаю навчання, коли меню вже сховалось
        self.dismiss()
        app = App.get_running_app()
        Clock.schedule_once(lambda dt: app.start_tutorial(force=True), motion.delay(0.3))

    def use_own_key(self):
        # іду на екран власного ключа
        app = App.get_running_app()
        self.dismiss()
        app.open_own_key_screen()

    def use_builtin_key(self):
        # повернення до вбудованого ключа, свій видаляється, питаю підтвердження
        app = App.get_running_app()
        ConfirmModal(
            message_text=app.t("use_builtin_key_confirm"),
            on_confirm=self._do_use_builtin_key,
        ).open()

    def _do_use_builtin_key(self):
        app = App.get_running_app()
        self.dismiss()
        app.switch_to_builtin_key()

    def delete_all(self):
        app = App.get_running_app()
        ConfirmModal(
            message_text=app.t("delete_all_confirm"),
            on_confirm=self._do_delete_all,
        ).open()

    def _do_delete_all(self):
        self.dismiss()
        App.get_running_app().delete_all_data()

    def exit_app(self):
        App.get_running_app().exit_app()

    def test_vibrate(self, instance, value):
        # довший імпульс для тесту вібрації
        haptic_feedback(amplitude=value, duration_ms=150)


class DetailSettingsModal(SoftModal):
    # вікно "Налаштування" для режиму "Детально", відкривається бордовою кнопкою
    # там повзунок з 4 рівнями, але справжніх тільки перші два
    # на заблокованому рівні кружок трясеться і виїжджає плашка про десктоп
    level_title = StringProperty("")
    frames_text = StringProperty("")
    remember = BooleanProperty(False)
    # 0..1, наскільки видно плашку про десктоп
    note_reveal = NumericProperty(0)

    def __init__(self, main_screen, **kwargs):
        super().__init__(**kwargs)
        self.main_screen = main_screen
        # ширину (до 600dp) дає кв, шторка по центру
        self.size_hint = (None, None)
        self.pos_hint = {'center_x': 0.5, 'y': 0}
        self.background_color = (0, 0, 0, 0)

        level = int(main_screen.detail_level_index)
        self.remember = main_screen.remember_detail

        slider = self.ids.level_slider
        slider.allowed_count = len(DETAIL_LEVELS)
        slider.level = level
        slider.value = level
        slider.bind(on_level_change=self._on_level_change, on_locked_tap=self._on_locked_tap)

        self._refresh_texts(level)

    def on_dismiss(self):
        Clock.unschedule(self._hide_note)

    def _refresh_texts(self, level):
        app = App.get_running_app()
        self.level_title = app.t(DETAIL_LEVEL_KEYS[level])
        self.frames_text = app.t("detail_frames_upto", count=DETAIL_LEVELS[level][1])

    def _on_level_change(self, slider, level):
        haptic_feedback(duration_ms=20)
        self.main_screen.select_detail_level(level)
        self._refresh_texts(level)

    def _on_locked_tap(self, slider):
        # сильніша вібрація, плашка на 4 секунди
        haptic_feedback(amplitude=0.9, duration_ms=60)
        Animation.cancel_all(self, "note_reveal")
        Animation(note_reveal=1, duration=0.22, t="out_cubic").start(self)
        Clock.unschedule(self._hide_note)
        Clock.schedule_once(self._hide_note, 4)

    def _hide_note(self, dt):
        Animation.cancel_all(self, "note_reveal")
        Animation(note_reveal=0, duration=0.22, t="out_cubic").start(self)

    def toggle_remember(self):
        haptic_feedback()
        self.remember = not self.remember
        self.main_screen.set_remember_detail(self.remember)


class AboutModal(SoftModal):
    # міні-стаття "Про застосунок": як користуватись + копірайт
    # розмір і шторка такі ж, як у HistoryModal
    pass


def save_image_android(image_path):
    # зберігаю картинку в галерею через MediaStore
    # ContentResolver.insert(MediaStore.Images.Media) і пишу байти в юарай
    # ф-ція спільна для LightboxModal і "Зберегти всі" в історії
    from jnius import autoclass

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    ContentValues = autoclass("android.content.ContentValues")
    MediaStoreImagesMedia = autoclass("android.provider.MediaStore$Images$Media")
    MediaColumns = autoclass("android.provider.MediaStore$MediaColumns")
    BuildVersion = autoclass("android.os.Build$VERSION")

    activity = PythonActivity.mActivity
    resolver = activity.getContentResolver()

    filename = os.path.basename(image_path)

    values = ContentValues()
    values.put(MediaColumns.DISPLAY_NAME, filename)
    values.put(MediaColumns.MIME_TYPE, "image/jpeg")
    if BuildVersion.SDK_INT >= 29:
        values.put(MediaColumns.RELATIVE_PATH, "Pictures/LookBack")

    uri = resolver.insert(MediaStoreImagesMedia.EXTERNAL_CONTENT_URI, values)
    if uri is None:
        raise IOError("MediaStore insert повернув null Uri")

    output_stream = resolver.openOutputStream(uri)
    try:
        with open(image_path, "rb") as source_file:
            data = source_file.read()
        output_stream.write(data)
        output_stream.flush()
    finally:
        output_stream.close()


def save_pdf_android(tmp_path, filename):
    # те саме для пдф: MediaStore.Downloads, тип application/pdf
    # файл лягає в Завантаження/LookBack
    from jnius import autoclass

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    ContentValues = autoclass("android.content.ContentValues")
    MediaColumns = autoclass("android.provider.MediaStore$MediaColumns")
    BuildVersion = autoclass("android.os.Build$VERSION")

    activity = PythonActivity.mActivity
    resolver = activity.getContentResolver()

    values = ContentValues()
    values.put(MediaColumns.DISPLAY_NAME, filename)
    values.put(MediaColumns.MIME_TYPE, "application/pdf")

    if BuildVersion.SDK_INT >= 29:
        MediaStoreDownloads = autoclass("android.provider.MediaStore$Downloads")
        values.put(MediaColumns.RELATIVE_PATH, "Download/LookBack")
        uri = resolver.insert(MediaStoreDownloads.EXTERNAL_CONTENT_URI, values)
    else:
        # на старому андроїді пишу прямо в публічну теку
        downloads_dir = storagepath.get_downloads_dir()
        dest_dir = os.path.join(downloads_dir, "LookBack")
        os.makedirs(dest_dir, exist_ok=True)
        shutil.copy(tmp_path, os.path.join(dest_dir, filename))
        return

    if uri is None:
        raise IOError("MediaStore insert повернув null Uri для PDF")

    output_stream = resolver.openOutputStream(uri)
    try:
        with open(tmp_path, "rb") as source_file:
            data = source_file.read()
        output_stream.write(data)
        output_stream.flush()
    finally:
        output_stream.close()


def save_image_to_gallery(image_path):
    # одна точка збереження кадру: андроїд через MediaStore, на компі в теку Pictures
    if platform == "android":
        save_image_android(image_path)
    else:
        pics_dir = storagepath.get_pictures_dir()
        shutil.copy(image_path, os.path.join(pics_dir, os.path.basename(image_path)))


def save_pdf_to_public(tmp_path, filename):
    # одна точка збереження пдф: андроїд у Завантаження/LookBack, на компі в Documents
    if platform == "android":
        save_pdf_android(tmp_path, filename)
    else:
        docs_dir = storagepath.get_documents_dir()
        shutil.copy(tmp_path, os.path.join(docs_dir, filename))


class LightboxModal(SoftModal):
    # перегляд кадру: тільки плавна поява, без підйому
    soft_rise = 0

    def __init__(self, image_path, description="", time_str="", video_name="",
                 frame_index=None, **kwargs):
        super().__init__(**kwargs)
        self.image_path = image_path
        self.description = description
        # метадані кадру для пдф-звіту
        # без time_str ховаю кнопку пдф
        self.time_str = time_str
        self.video_name = video_name
        self.frame_index = frame_index
        self.size_hint = (1, 1)
        self.background_color = (0, 0, 0, 0.9)

        app = App.get_running_app()

        # явний флоутлейаут, позиції кнопок рахую руками
        # (з урахуванням app.safe_top і app.safe_right)
        root = FloatLayout()

        # auto_bring_to_front вимикаю *щоб не забути*
        scatter = ScatterLayout(do_rotation=False, auto_bring_to_front=False, size_hint=(1, 1))
        img = AsyncImage(source=image_path, fit_mode="contain", size_hint=(1, 1))
        scatter.add_widget(img)
        root.add_widget(scatter)

        # капсула: напівпрозора темна підкладка під кнопки
        # з кнопкою пдф капсула ширша
        show_pdf_btn = bool(self.time_str)
        pdf_btn_width = dp(76)
        bar_width = dp(164) + (pdf_btn_width + dp(6) if show_pdf_btn else 0)

        self.top_bar = BoxLayout(
            orientation="horizontal",
            size_hint=(None, None),
            size=(bar_width, dp(48)),
            spacing=dp(6),
            padding=[dp(6), dp(4)],
        )
        with self.top_bar.canvas.before:
            Color(0, 0, 0, 0.55)
            self._capsule_bg = RoundedRectangle(pos=self.top_bar.pos, size=self.top_bar.size, radius=[dp(24)])
        self.top_bar.bind(pos=self._update_capsule_bg, size=self._update_capsule_bg)

        save_btn = GhostButton(
            text=app.t("lightbox_save") if app else "Зберегти",
            accent_color=(1, 1, 1, 0.16),
            size_hint=(None, None),
            size=(dp(104), dp(40)),
        )
        save_btn.bind(on_release=self.save_to_gallery)
        self.top_bar.add_widget(save_btn)

        if show_pdf_btn:
            pdf_btn = GhostButton(
                text=app.t("lightbox_pdf") if app else "PDF",
                accent_color=(1, 1, 1, 0.16),
                size_hint=(None, None),
                size=(pdf_btn_width, dp(40)),
            )
            pdf_btn.bind(on_release=self.export_to_pdf)
            self.top_bar.add_widget(pdf_btn)

        close_btn = CloseButton(size_hint=(None, None), size=(dp(40), dp(40)))
        close_btn.bind(on_release=self.dismiss)
        self.top_bar.add_widget(close_btn)

        root.add_widget(self.top_bar)

        # підпис з описом від джеміні знизу, в такій самій капсулі
        # якщо опису нема, блок не показую
        self._description_label = Label(
            text=description, opacity=1 if description else 0,
            size_hint=(0.86, None), size=(0, dp(48)),
            color=(1, 1, 1, 1), font_size="14sp",
            halign="center", valign="middle",
            pos_hint={'center_x': 0.5, 'y': 0.035},
        )
        # висота підпису під довжину опису
        self._description_label.bind(
            width=lambda w, v: setattr(w, "text_size", (w.width - dp(24), None)),
            texture_size=lambda w, ts: setattr(w, "height", max(dp(48), ts[1] + dp(20))),
        )
        if description:
            with self._description_label.canvas.before:
                Color(0, 0, 0, 0.55)
                self._description_bg = RoundedRectangle(
                    pos=self._description_label.pos, size=self._description_label.size, radius=[dp(18)]
                )
            self._description_label.bind(
                pos=self._update_description_bg, size=self._update_description_bg
            )
        root.add_widget(self._description_label)

        self._feedback_label = Label(
            text="", opacity=0, size_hint=(None, None), size=(dp(220), dp(40)),
            color=(1, 1, 1, 1), bold=True,
        )
        with self._feedback_label.canvas.before:
            Color(0, 0, 0, 0.6)
            self._feedback_bg = RoundedRectangle(
                pos=self._feedback_label.pos, size=self._feedback_label.size, radius=[dp(18)]
            )
        self._feedback_label.bind(pos=self._update_feedback_bg, size=self._update_feedback_bg)
        root.add_widget(self._feedback_label)

        self.add_widget(root)

        self._reposition_top_bar()
        Window.bind(size=self._reposition_top_bar)
        if app:
            app.bind(safe_top=self._reposition_top_bar, safe_right=self._reposition_top_bar)
        self.bind(on_dismiss=self._unbind_reposition)

    def _update_capsule_bg(self, *args):
        self._capsule_bg.pos = self.top_bar.pos
        self._capsule_bg.size = self.top_bar.size

    def _update_description_bg(self, *args):
        self._description_bg.pos = self._description_label.pos
        self._description_bg.size = self._description_label.size

    def _update_feedback_bg(self, *args):
        self._feedback_bg.pos = self._feedback_label.pos
        self._feedback_bg.size = self._feedback_label.size

    def _reposition_top_bar(self, *args):
        app = App.get_running_app()
        # app.safe_top і app.safe_right вже в пікселях, dp() до них не треба *щоб не забути*
        safe_top = app.safe_top if app else 0
        safe_right = app.safe_right if app else 0
        margin = dp(12)
        margin_top = dp(10)
        self.top_bar.pos = (
            Window.width - self.top_bar.width - margin - safe_right,
            Window.height - self.top_bar.height - margin_top - safe_top,
        )
        self._feedback_label.pos = (
            (Window.width - self._feedback_label.width) / 2,
            Window.height - self.top_bar.height - margin_top - safe_top - margin * 2,
        )

    def _unbind_reposition(self, *args):
        Window.unbind(size=self._reposition_top_bar)
        app = App.get_running_app()
        if app:
            app.unbind(safe_top=self._reposition_top_bar, safe_right=self._reposition_top_bar)

    def save_to_gallery(self, *args):
        app = App.get_running_app()
        try:
            save_image_to_gallery(self.image_path)
            haptic_feedback()
            self._show_feedback(app.t("image_saved") if app else "Saved to gallery")
        except Exception as e:
            print("Помилка збереження:", e)
            self._show_feedback(app.t("image_save_failed") if app else "Failed to save")

    def export_to_pdf(self, *args):
        app = App.get_running_app()
        try:
            # пдф пишу в свою теку і переношу в публічне місце
            tmp_dir = os.path.join(app.user_data_dir, "pdf_exports")
            os.makedirs(tmp_dir, exist_ok=True)
            filename = pdf_export.build_pdf_filename(self.time_str, self.frame_index)
            tmp_path = os.path.join(tmp_dir, filename)

            pdf_export.export_frame_to_pdf(
                output_path=tmp_path,
                image_path=self.image_path,
                time_str=self.time_str,
                description=self.description,
                video_name=self.video_name,
                frame_index=self.frame_index,
            )

            save_pdf_to_public(tmp_path, filename)

            haptic_feedback()
            self._show_feedback(app.t("pdf_saved") if app else "PDF saved")
        except Exception as e:
            print("Помилка експорту в PDF:", e)
            self._show_feedback(app.t("pdf_save_failed") if app else "Failed to save PDF")

    def _show_feedback(self, text):
        self._feedback_label.text = text
        self._feedback_label.opacity = 1
        Animation.cancel_all(self._feedback_label)
        anim = Animation(opacity=1, duration=1.1) + Animation(opacity=0, duration=0.4)
        anim.start(self._feedback_label)


class HistoryThumb(Widget):
    # мініатюра в історії: спершу заглушка, потім картинка плавно з'являється
    source = StringProperty("")
    # 0..1, наскільки видно картинку
    reveal = NumericProperty(0)

    def on_source(self, instance, value):
        Animation.cancel_all(self, "reveal")
        if not value:
            self.reveal = 0
            return
        self.reveal = 0
        Animation(reveal=1, duration=0.2, t="out_quad").start(self)


class HistoryDayHeader(Label):
    # заголовок дня в історії
    pass


class SessionCard(ButtonBehavior, BoxLayout):
    # картка сесії: мініатюра, запит, дата, кількість кадрів, відео
    scale = NumericProperty(1.0)
    record_id = StringProperty("")
    prompt_text = StringProperty("")
    info_text = StringProperty("")
    video_text = StringProperty("")
    thumb_source = StringProperty("")
    is_selected = BooleanProperty(False)
    selection_mode = BooleanProperty(False)


class FrameRow(ButtonBehavior, BoxLayout):
    # рядок кадру в сесії: мініатюра, час, опис
    scale = NumericProperty(1.0)
    record_id = StringProperty("")
    time_text = StringProperty("")
    description_text = StringProperty("")
    thumb_source = StringProperty("")
    is_selected = BooleanProperty(False)
    selection_mode = BooleanProperty(False)


# скільки рядків історії додаю за раз
ROWS_PER_PORTION = 12


class HistoryModal(SoftModal):
    # історія по сесіях (див. history_store.py)
    # телефон: на весь екран, сесії по днях, тап відкриває сесію
    # планшет (wide): зліва сесії, справа кадри вибраної сесії
    # рядки додаю порціями, мініатюри роблю у фоні
    # _primary_gen і _frames_gen - номер поточного списку *щоб не забути*
    selection_mode = BooleanProperty(False)
    has_records = BooleanProperty(False)
    selected_count = NumericProperty(0)
    records_count = NumericProperty(0)
    in_session = BooleanProperty(False)
    session_title = StringProperty("")
    session_prompt = StringProperty("")
    session_info = StringProperty("")
    session_has_frames = BooleanProperty(False)
    primary_empty_text = StringProperty("")
    frames_empty_text = StringProperty("")
    wide = BooleanProperty(False)
    frame_selection_mode = BooleanProperty(False)
    has_frames = BooleanProperty(False)
    frame_selected_count = NumericProperty(0)
    frame_records_count = NumericProperty(0)
    export_visible = BooleanProperty(False)
    export_busy = BooleanProperty(False)
    export_status = StringProperty("")
    # зсув і прозорість списку для переходу в сесію і назад
    list_shift = NumericProperty(0)
    list_alpha = NumericProperty(1)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # головний список: сесії або кадри відкритої сесії
        self.records = []
        self.selected_ids = set()
        # відкрита сесія
        self.current_session = None
        self.frame_records = []
        self.frame_selected_ids = set()
        self.screenshots_dir = ""
        # id запису -> віджет рядка
        self._primary_rows = {}
        self._frame_rows = {}
        self._primary_gen = 0
        self._frames_gen = 0
        # (id_сесії, файл кадру) -> шлях мініатюри
        self._thumbs = {}
        # прапорець для on_wide
        self._ready = True
        # тру поки сесія їде назад вправо
        self._sliding_back = False
        # пауза перед другою порцією рядків, поки йде перехід
        self._portion_wait = 0

    def on_open(self):
        super().on_open()
        self._reload()

    def on_dismiss(self):
        Clock.unschedule(self._clear_export_status)
        # зупиняю фонові мініатюри і порції рядків
        self._primary_gen += 1
        self._frames_gen += 1

    def on_wide(self, instance, value):
        # поворот екрана, все з нуля
        if not getattr(self, "_ready", False):
            return
        Animation.cancel_all(self, "list_shift", "list_alpha")
        self.list_shift = 0
        self.list_alpha = 1
        self._sliding_back = False
        self.in_session = False
        self.current_session = None
        self.selection_mode = False
        self.selected_ids = set()
        self.frame_selection_mode = False
        self.frame_selected_ids = set()
        self._reload()

    def _handle_keyboard(self, window, key, *largs):
        # кнопка "Назад" на андроїді (27): вибір -> сесія -> історія
        if key == 27 and self._is_selecting():
            self._cancel_selection()
            return True
        if key == 27 and self.in_session:
            self.go_back()
            return True
        parent_handler = getattr(super(), "_handle_keyboard", None)
        if parent_handler is not None:
            return parent_handler(window, key, *largs)
        return False

    def header_back(self):
        # кнопка "Назад" у шапці
        if self.in_session:
            self.go_back()
        else:
            self.dismiss()

    # ---------- допоміжне ----------

    def _format_found_at(self, iso_str):
        try:
            dt = datetime.fromisoformat(iso_str)
        except (ValueError, TypeError):
            return "—", "—"
        return dt.strftime("%d.%m.%Y"), dt.strftime("%H:%M")

    @staticmethod
    def _short(text, limit):
        text = (text or "").replace("\n", " ").strip()
        if len(text) <= limit:
            return text
        return text[:limit - 1].rstrip() + "…"

    @staticmethod
    def _sorted_frames(session):
        if not session:
            return []
        frames = list(session.get("frames", []))
        frames.sort(key=lambda r: r.get("timestamp_sec") or 0)
        return frames

    def _primary_shows_frames(self):
        # кадри в головному списку (телефон, всередині сесії)
        return (not self.wide) and self.in_session

    def _frames_word(self, count):
        app = App.get_running_app()
        return frames_text(count, app.language)

    def _session_cover(self, session):
        # обкладинка сесії - перший кадр
        frames = self._sorted_frames(session)
        if not frames:
            return ""
        return frames[0].get("filename", "")

    def _known_thumb(self, session_id, filename):
        # шлях мініатюри, якщо вона вже є
        if not filename:
            return ""
        key = (session_id, filename)
        if key in self._thumbs:
            return self._thumbs[key]
        path = history_store.thumb_path(self.screenshots_dir, session_id, filename)
        if os.path.exists(path):
            self._thumbs[key] = path
            return path
        return ""

    def _session_card_texts(self, session):
        app = App.get_running_app()
        day_text, hour_text = self._format_found_at(session.get("found_at", ""))
        video = (session.get("video_name") or "").strip()
        prompt = (session.get("prompt") or "").strip()
        info = app.t(
            "history_card_info", date=day_text, time=hour_text,
            frames=self._frames_word(len(session.get("frames", []))),
        )
        # запит до 64 символів
        if prompt:
            return self._short(prompt, 64), info, self._short(video, 40)
        # запиту нема - показую назву відео
        return self._short(video, 64) or "—", info, ""

    def _group_sessions(self, sessions):
        # ф-ція групування сесій по днях
        app = App.get_running_app()
        today = datetime.now().date()
        items = []
        last_day = "start"
        for session in sessions:
            try:
                day = datetime.fromisoformat(session.get("found_at", "")).date()
            except (ValueError, TypeError):
                day = None
            if day != last_day:
                if day is None:
                    title = "—"
                else:
                    title = day_title(day, today, app.language)
                items.append(("day", title))
                last_day = day
            items.append(("session", session))
        return items

    # ---------- завантаження і стан ----------

    def _reload(self):
        app = App.get_running_app()
        self.screenshots_dir = get_screenshots_dir(app)
        sessions = history_store.load_sessions(self.screenshots_dir)

        # свіжа копія відкритої сесії
        if self.current_session is not None:
            self.current_session = history_store.load_session(
                self.screenshots_dir, self.current_session["id"]
            )
        if self.current_session is None:
            self.in_session = False

        if self.wide:
            self.in_session = False
            if self.current_session is None and sessions:
                self.current_session = sessions[0]
            self.records = sessions
            self.frame_records = self._sorted_frames(self.current_session)
        elif self.in_session:
            self.records = self._sorted_frames(self.current_session)
            self.frame_records = []
        else:
            self.records = sessions
            self.frame_records = []
            self.current_session = None

        existing_ids = {record["id"] for record in self.records}
        self.selected_ids = {item for item in self.selected_ids if item in existing_ids}
        existing_frame_ids = {record["id"] for record in self.frame_records}
        self.frame_selected_ids = {
            item for item in self.frame_selected_ids if item in existing_frame_ids
        }
        self._refresh_flags()
        self._fill_primary()
        self._fill_frames()

    def _refresh_flags(self):
        app = App.get_running_app()
        self.has_records = bool(self.records)
        self.records_count = len(self.records)
        self.selected_count = len(self.selected_ids)
        self.has_frames = bool(self.frame_records)
        self.frame_records_count = len(self.frame_records)
        self.frame_selected_count = len(self.frame_selected_ids)

        session = self.current_session
        if session is not None:
            day_text, hour_text = self._format_found_at(session.get("found_at", ""))
            self.session_title = day_text + "  " + hour_text
            frames_count = len(session.get("frames", []))
            prompt = (session.get("prompt") or "").strip()
            video = (session.get("video_name") or "").strip()
            self.session_prompt = prompt or video
            parts = []
            if prompt and video:
                parts.append(video)
            parts.append(self._frames_word(frames_count))
            self.session_info = " · ".join(parts)
            self.session_has_frames = frames_count > 0
        else:
            self.session_title = ""
            self.session_prompt = ""
            self.session_info = ""
            self.session_has_frames = False

        # текст для порожнього списку
        if self._primary_shows_frames():
            self.primary_empty_text = app.t("history_session_empty")
        else:
            self.primary_empty_text = app.t("history_no_sessions")
        if session is not None and not self.session_has_frames:
            self.frames_empty_text = app.t("history_session_empty")
        elif session is None and self.records:
            self.frames_empty_text = app.t("history_pick_session")
        else:
            self.frames_empty_text = ""

        selecting = self.frame_selection_mode if self.wide else self.selection_mode
        self.export_visible = session is not None and self.session_has_frames and not selecting

    # ---------- рядки ----------

    def _gen_of(self, target):
        if target == "frames":
            return self._frames_gen
        return self._primary_gen

    def _rows_of(self, target):
        if target == "frames":
            return self._frame_rows
        return self._primary_rows

    def _mode_of(self, target):
        if target == "frames":
            return self.frame_selection_mode
        return self.selection_mode

    def _row_selected(self, record_id, target):
        if target == "frames":
            return self.frame_selection_mode and record_id in self.frame_selected_ids
        if self.selection_mode:
            return record_id in self.selected_ids
        # на планшеті підсвічую відкриту сесію
        if self.wide and self.current_session is not None:
            return record_id == self.current_session["id"]
        return False

    def _sync_rows(self, target):
        # оновлюю виділення в рядках
        mode = self._mode_of(target)
        for record_id, row in self._rows_of(target).items():
            row.selection_mode = mode
            row.is_selected = self._row_selected(record_id, target)

    def _make_row(self, kind, data, target):
        if kind == "day":
            return HistoryDayHeader(text=data)

        if kind == "session":
            title, info, video = self._session_card_texts(data)
            cover = self._session_cover(data)
            row = SessionCard(
                record_id=data["id"],
                prompt_text=title,
                info_text=info,
                video_text=video,
                thumb_source=self._known_thumb(data["id"], cover),
            )
        else:
            session_id = self.current_session["id"]
            timestamp_sec = data.get("timestamp_sec")
            row = FrameRow(
                record_id=data["id"],
                time_text=format_time(timestamp_sec) if timestamp_sec is not None else "—",
                description_text=self._short(data.get("description", ""), 140),
                thumb_source=self._known_thumb(session_id, data.get("filename", "")),
            )

        if target == "frames":
            row.bind(on_release=lambda _row, r=data: self._on_frame_tap(r))
        else:
            row.bind(on_release=lambda _row, r=data: self._on_row_tap(r))
        row.selection_mode = self._mode_of(target)
        row.is_selected = self._row_selected(data["id"], target)
        return row

    def _add_rows_in_portions(self, box, items, gen, target):
        # ф-ція порцій, перша одразу
        rows = self._rows_of(target)
        state = {"index": 0}

        def add_portion(dt):
            if gen != self._gen_of(target):
                return
            start = state["index"]
            for kind, data in items[start:start + ROWS_PER_PORTION]:
                row = self._make_row(kind, data, target)
                if kind != "day":
                    rows[data["id"]] = row
                box.add_widget(row)
            state["index"] = start + ROWS_PER_PORTION
            if state["index"] < len(items):
                # під час переходу решту рядків додаю після анімації
                wait = self._portion_wait
                self._portion_wait = 0
                Clock.schedule_once(add_portion, wait)

        add_portion(0)

    def _fill_primary(self):
        self._primary_gen += 1
        gen = self._primary_gen
        box = self.ids.history_list
        box.clear_widgets()
        self._primary_rows = {}
        if self._primary_shows_frames():
            items = [("frame", record) for record in self.records]
        else:
            items = self._group_sessions(self.records)
        self._add_rows_in_portions(box, items, gen, "primary")
        self._start_thumb_worker(items, gen, "primary")

    def _fill_frames(self):
        # права колонка, тільки в широкій розкладці
        self._frames_gen += 1
        gen = self._frames_gen
        box = self.ids.frames_list
        box.clear_widgets()
        self._frame_rows = {}
        if not self.wide or self.current_session is None:
            return
        items = [("frame", record) for record in self.frame_records]
        self._add_rows_in_portions(box, items, gen, "frames")
        self._start_thumb_worker(items, gen, "frames")

    def _scroll_to_top(self):
        self.ids.history_scroll.scroll_y = 1
        self.ids.frames_scroll.scroll_y = 1

    # ---------- мініатюри у фоні ----------

    def _start_thumb_worker(self, items, gen, target):
        # кадри без мініатюри роблю в окремому потоці
        jobs = []
        for kind, data in items:
            if kind == "day":
                continue
            if kind == "session":
                session_id = data["id"]
                filename = self._session_cover(data)
            else:
                session_id = self.current_session["id"]
                filename = data.get("filename", "")
            if not filename or self._known_thumb(session_id, filename):
                continue
            jobs.append((data["id"], session_id, filename))
        if not jobs:
            return
        threading.Thread(
            target=self._thumb_worker,
            args=(jobs, gen, target, self.screenshots_dir),
            daemon=True,
        ).start()

    def _thumb_worker(self, jobs, gen, target, screenshots_dir):
        for record_id, session_id, filename in jobs:
            # список змінився - зупиняюсь
            if gen != self._gen_of(target):
                return
            path = history_store.ensure_thumb(screenshots_dir, session_id, filename)
            if not path:
                continue
            Clock.schedule_once(
                lambda dt, r=record_id, s=session_id, f=filename, p=path:
                self._on_thumb_ready(gen, target, r, s, f, p)
            )

    def _on_thumb_ready(self, gen, target, record_id, session_id, filename, path):
        # кладу в кеш і оновлюю рядок
        self._thumbs[(session_id, filename)] = path
        if gen != self._gen_of(target):
            return
        row = self._rows_of(target).get(record_id)
        if row is not None:
            row.thumb_source = path

    # ---------- тапи ----------

    def _open_frame(self, record):
        screenshot_path = history_store.frame_path(
            self.screenshots_dir, self.current_session["id"], record["filename"]
        )
        if not os.path.exists(screenshot_path):
            return
        timestamp_sec = record.get("timestamp_sec")
        time_str = format_time(timestamp_sec) if timestamp_sec is not None else ""
        LightboxModal(
            screenshot_path,
            description=record.get("description", ""),
            time_str=time_str,
            video_name=record.get("video_name") or self.current_session.get("video_name", ""),
        ).open()

    def _toggle_selected(self, target, record_id):
        # перемикаю виділення одного рядка
        if target == "frames":
            selected = self.frame_selected_ids
        else:
            selected = self.selected_ids
        if record_id in selected:
            selected.discard(record_id)
        else:
            selected.add(record_id)
        row = self._rows_of(target).get(record_id)
        if row is not None:
            row.is_selected = record_id in selected
        self._refresh_flags()

    def _on_row_tap(self, record):
        if self.selection_mode:
            # режим вибору
            self._toggle_selected("primary", record["id"])
            return

        if self._primary_shows_frames():
            self._open_frame(record)
            return

        # тап по сесії
        if self.wide:
            # справа показую її кадри
            self.current_session = record
            self.frame_selection_mode = False
            self.frame_selected_ids = set()
            self.frame_records = self._sorted_frames(record)
            self._sync_rows("primary")
            self._refresh_flags()
            self._fill_frames()
            self.ids.frames_scroll.scroll_y = 1
            return

        self.current_session = record
        self.in_session = True
        self.selected_ids = set()
        self._portion_wait = motion.delay(0.24)
        self._reload()
        self._portion_wait = 0
        self._scroll_to_top()
        # сесія в'їжджає справа
        Animation.cancel_all(self, "list_shift", "list_alpha")
        if not motion.is_on():
            return
        self.list_shift = self.width * 0.25
        self.list_alpha = 0
        Animation(list_shift=0, list_alpha=1, duration=0.22, t="out_cubic").start(self)

    def _on_frame_tap(self, record):
        # тап по кадру в правій колонці (тільки широка розкладка)
        if self.frame_selection_mode:
            self._toggle_selected("frames", record["id"])
            return
        self._open_frame(record)

    def go_back(self):
        # з відкритої сесії назад: сесія їде вправо, потім список сесій з'являється
        if self._sliding_back:
            return
        if not motion.is_on():
            self._finish_go_back()
            return
        self._sliding_back = True
        Animation.cancel_all(self, "list_shift", "list_alpha")
        anim = Animation(list_shift=self.width * 0.25, list_alpha=0, duration=0.16, t="in_cubic")
        anim.bind(on_complete=lambda *_: self._finish_go_back())
        anim.start(self)

    def _finish_go_back(self):
        self._sliding_back = False
        if not self.in_session:
            return
        if motion.is_on():
            self.list_shift = -dp(16)
            self.list_alpha = 0
            Animation(list_shift=0, list_alpha=1, duration=0.2, t="out_cubic").start(self)
        self.in_session = False
        self.current_session = None
        self.selection_mode = False
        self.selected_ids = set()
        self._portion_wait = motion.delay(0.22)
        self._reload()
        self._portion_wait = 0
        self._scroll_to_top()

    # ---------- вибір і видалення: головний список ----------

    def _is_selecting(self):
        return self.selection_mode or (self.wide and self.frame_selection_mode)

    def _cancel_selection(self):
        self.selection_mode = False
        self.selected_ids = set()
        self.frame_selection_mode = False
        self.frame_selected_ids = set()
        self._sync_rows("primary")
        self._sync_rows("frames")
        self._refresh_flags()

    def toggle_select_all(self):
        # чекбокс "все"
        haptic_feedback()
        if not self.selection_mode:
            self.selection_mode = True
        if self.records and len(self.selected_ids) == len(self.records):
            self.selected_ids = set()
        else:
            self.selected_ids = {record["id"] for record in self.records}
        self._sync_rows("primary")
        self._refresh_flags()

    def request_delete(self):
        # кнопка "Видалити": вхід у режим вибору або підтвердження
        if not self.selection_mode:
            if not self.records:
                return
            self.selection_mode = True
            self._sync_rows("primary")
            self._refresh_flags()
            return

        if not self.selected_ids:
            # нічого не вибрано - виходжу з режиму вибору
            self.selection_mode = False
            self._sync_rows("primary")
            self._refresh_flags()
            return

        app = App.get_running_app()
        count = len(self.selected_ids)
        if self._primary_shows_frames():
            message = app.t("history_delete_confirm", count=count)
        else:
            message = app.t("history_delete_confirm_sessions", count=count)
        ConfirmModal(message_text=message, on_confirm=self._do_delete).open()

    def _do_delete(self):
        ids_to_delete = set(self.selected_ids)
        if self._primary_shows_frames():
            # всі кадри видалили - сесія теж видаляється
            history_store.delete_frames(
                self.screenshots_dir, self.current_session["id"], ids_to_delete
            )
        else:
            for session_id in ids_to_delete:
                history_store.delete_session(self.screenshots_dir, session_id)
            if self.current_session is not None and self.current_session["id"] in ids_to_delete:
                self.current_session = None
        self.selected_ids = set()
        self.selection_mode = False
        self._reload()

    # ---------- вибір і видалення: права колонка (широка розкладка) ----------

    def frames_toggle_select_all(self):
        haptic_feedback()
        if not self.frame_selection_mode:
            self.frame_selection_mode = True
        if self.frame_records and len(self.frame_selected_ids) == len(self.frame_records):
            self.frame_selected_ids = set()
        else:
            self.frame_selected_ids = {record["id"] for record in self.frame_records}
        self._sync_rows("frames")
        self._refresh_flags()

    def frames_request_delete(self):
        if not self.frame_selection_mode:
            if not self.frame_records:
                return
            self.frame_selection_mode = True
            self._sync_rows("frames")
            self._refresh_flags()
            return

        if not self.frame_selected_ids:
            self.frame_selection_mode = False
            self._sync_rows("frames")
            self._refresh_flags()
            return

        app = App.get_running_app()
        message = app.t("history_delete_confirm", count=len(self.frame_selected_ids))
        ConfirmModal(message_text=message, on_confirm=self._do_delete_frames).open()

    def _do_delete_frames(self):
        if self.current_session is not None:
            history_store.delete_frames(
                self.screenshots_dir, self.current_session["id"], set(self.frame_selected_ids)
            )
        self.frame_selected_ids = set()
        self.frame_selection_mode = False
        self._reload()

    # ---------- експорт відкритої сесії ----------

    def _set_export_status(self, text, auto_clear=True):
        Clock.unschedule(self._clear_export_status)
        self.export_status = text
        if text and auto_clear:
            Clock.schedule_once(self._clear_export_status, 4)

    def _clear_export_status(self, dt):
        self.export_status = ""

    def _finish_export(self, text, ok):
        self.export_busy = False
        if ok:
            haptic_feedback()
        self._set_export_status(text)

    def save_all_frames(self):
        # "Зберегти всі": усі кадри відкритої сесії в галерею
        session = self.current_session
        if self.export_busy or session is None:
            return
        app = App.get_running_app()
        paths = []
        for record in self._sorted_frames(session):
            path = history_store.frame_path(self.screenshots_dir, session["id"], record["filename"])
            if os.path.exists(path):
                paths.append(path)
        if not paths:
            return
        self.export_busy = True
        self._set_export_status(app.t("history_saving", count=len(paths)), auto_clear=False)
        threading.Thread(target=self._save_all_worker, args=(paths,), daemon=True).start()

    def _save_all_worker(self, paths):
        app = App.get_running_app()
        saved = 0
        for path in paths:
            try:
                save_image_to_gallery(path)
                saved += 1
            except Exception as error:
                print("Помилка збереження кадру:", error)
        total = len(paths)
        if saved == total:
            text, ok = app.t("history_saved_all", count=saved), True
        elif saved:
            text, ok = app.t("history_saved_partial", saved=saved, total=total), True
        else:
            text, ok = app.t("history_save_all_failed"), False
        Clock.schedule_once(lambda dt: self._finish_export(text, ok))

    def export_session_pdf(self):
        # "пдф сесії": по сторінці на кадр
        session = self.current_session
        if self.export_busy or session is None:
            return
        app = App.get_running_app()
        items = []
        for record in self._sorted_frames(session):
            path = history_store.frame_path(self.screenshots_dir, session["id"], record["filename"])
            if not os.path.exists(path):
                continue
            timestamp_sec = record.get("timestamp_sec")
            items.append({
                "image_path": path,
                "time_str": format_time(timestamp_sec) if timestamp_sec is not None else "—",
                "description": record.get("description", ""),
            })
        if not items:
            return
        day_text, hour_text = self._format_found_at(session.get("found_at", ""))
        self.export_busy = True
        self._set_export_status(app.t("history_pdf_working"), auto_clear=False)
        threading.Thread(
            target=self._pdf_worker,
            args=(items, session.get("video_name", ""), session["id"],
                  day_text + " " + hour_text, app.user_data_dir),
            daemon=True,
        ).start()

    def _pdf_worker(self, items, video_name, session_id, started_text, user_data_dir):
        app = App.get_running_app()
        tmp_path = None
        try:
            # пдф пишу в свою теку і переношу в публічне місце
            tmp_dir = os.path.join(user_data_dir, "pdf_exports")
            os.makedirs(tmp_dir, exist_ok=True)
            filename = pdf_export.build_session_pdf_filename(session_id)
            tmp_path = os.path.join(tmp_dir, filename)
            pdf_export.export_session_to_pdf(
                output_path=tmp_path,
                frames=items,
                video_name=video_name,
                session_started=started_text,
            )
            save_pdf_to_public(tmp_path, filename)
            text, ok = app.t("pdf_saved"), True
        except Exception as error:
            print("Помилка експорту сесії в PDF:", error)
            text, ok = app.t("pdf_save_failed"), False
        finally:
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
        Clock.schedule_once(lambda dt: self._finish_export(text, ok))


class WelcomeScreen(Screen):
    # екран привітання, показується один раз на першому запуску
    # (і ще раз після "Видалити всі дані")
    # елементи плавно виринають по черзі

    def on_pre_enter(self, *args):
        ids = self.ids
        fade_in_widgets(
            [ids.logo, ids.welcome_title, ids.welcome_subtitle,
             ids.steps_card, ids.welcome_note, ids.welcome_btn],
            first_delay=0.1, step=0.09, duration=0.4,
        )


class SetupScreen(Screen):
    # екран власного ключа, відкривається з меню "Використати власний ключ"
    # для тих, хто хоче свій ключ
    # can_go_back=False, якщо ключа нема зовсім
    error_text = StringProperty("")
    is_checking = BooleanProperty(False)
    can_go_back = BooleanProperty(True)

    def reset_form(self):
        self.ids.api_key_input.text = ""
        self.error_text = ""

    def go_back(self):
        App.get_running_app().go_to_main_screen()

    def submit_key(self):
        key = self.ids.api_key_input.text.strip()
        app = App.get_running_app()

        if not key:
            self.error_text = app.t("api_key_empty")
            return

        if self.is_checking:
            return  # вже перевіряю, повторний тап ігнорую

        self.error_text = ""
        self.is_checking = True
        self.ids.submit_btn.disabled = True
        self.ids.submit_btn.text = app.t("api_key_checking")

        # запит у мережу в потоці
        thread = threading.Thread(target=self._check_key_in_background, args=(key,), daemon=True)
        thread.start()

    def _check_key_in_background(self, key):
        result = gemini_tools.check_api_key(key)
        Clock.schedule_once(lambda dt: self._on_key_checked(key, result))

    def _on_key_checked(self, key, result):
        app = App.get_running_app()

        self.is_checking = False
        self.ids.submit_btn.disabled = False
        self.ids.submit_btn.text = app.t("api_key_submit")

        if result == "valid":
            config.save_api_key(key)
            self.error_text = ""
            app.on_custom_key_saved()
        elif result == "invalid":
            self.error_text = app.t("api_key_invalid")
        else:  # network_error
            self.error_text = app.t("api_key_network")

    def toggle_password(self):
        inp = self.ids.api_key_input
        inp.password = not inp.password
        app = App.get_running_app()
        # міняю текст кнопки
        self.ids.eye_btn.text = app.t("hide") if not inp.password else app.t("show")

    def open_instructions(self):
        open_url(API_KEY_INSTRUCTIONS_URL)


class ReportItemButton(ButtonBehavior, BoxLayout):
    # у списку тільки час, опис у панелі справа (description_label)
    is_selected = BooleanProperty(False)
    scale = NumericProperty(1.0)
    time_text = StringProperty("")
    # зсув по y для появи (fade_in_widgets)
    rise = NumericProperty(0)


class ThemeChipButton(Button):
    is_selected = BooleanProperty(False)
    scale = NumericProperty(1.0)


class GhostButton(Button):
    scale = NumericProperty(1.0)
    # accent_color як property з дефолтом
    accent_color = ListProperty([0, 0, 0, 0])


class AccentButton(Button):
    scale = NumericProperty(1.0)
    # danger=True робить кнопку червоною ("Зупинити")
    danger = BooleanProperty(False)
    # highlight=True дає обводку, що пульсує (кнопка "Обрати відео", поки відео нема)
    highlight = BooleanProperty(False)
    # 0..1, фаза пульсу, її крутить on_highlight
    pulse = NumericProperty(0)
    # inactive=True робить кнопку сірою, тап працює
    inactive = BooleanProperty(False)
    # зсув кнопки по x, для трясіння
    shake_x = NumericProperty(0)

    def on_highlight(self, instance, value):
        # ківі викликає сам, коли міняється highlight
        # вмикаю або гашу пульс обводки
        # пульс 2 рази, потім обводка просто світиться
        Animation.cancel_all(self, "pulse")
        self.pulse = 0
        if value and motion.is_on():
            pulse_anim = Animation(pulse=1, duration=0.8, t="in_out_quad")
            pulse_anim += Animation(pulse=0, duration=0.8, t="in_out_quad")
            pulse_anim += Animation(pulse=1, duration=0.8, t="in_out_quad")
            pulse_anim += Animation(pulse=0, duration=0.8, t="in_out_quad")
            pulse_anim.start(self)


class CloseButton(Button):
    # кнопка закриття лайтбокса
    # хрестик малюю двома лініями в канвасі кв
    scale = NumericProperty(1.0)


class InfoButton(Button):
    # кругла кнопка "i" біля "Тип аналізу", відкриває ModeInfoModal
    # малюю як CloseButton
    scale = NumericProperty(1.0)


class MainScreen(Screen):
    gallery_btn_text = StringProperty("")

    # обраний режим ("fast" або "detail"), порожньо якщо ще не обрав
    selected_mode = StringProperty("")
    # рівень в "Детально": 0 це слабкий, 1 це середній
    detail_level_index = NumericProperty(0)
    # текст на бордовій кнопці справа, типу "Слабкий · 400"
    detail_summary_text = StringProperty("")
    # 0..1, наскільки видно бордову кнопку (плавно їде між 0 і 1)
    detail_reveal = NumericProperty(0)
    # чи запам'ятовувати рівень "Детально" між запусками
    remember_detail = BooleanProperty(False)
    # тру поки йде аналіз (тоді кнопка стає "Зупинити")
    is_running = BooleanProperty(False)

    # тру коли відео обрано, від цього в кв залежать: підсвітка кнопки "Обрати відео",
    # сіра кнопка "Почати аналіз" і вигляд надпису біля кнопки
    has_video = BooleanProperty(False)

    # тру поки копіюється нове відео з галереї
    video_loading = BooleanProperty(False)
    # смужка завантаження: скільки готово (0..1), чи розмір невідомий,
    # де бігає шматок при невідомому розмірі (0..1) і наскільки видно смужку
    load_fraction = NumericProperty(0)
    load_unknown = BooleanProperty(False)
    load_sweep = NumericProperty(0)
    load_alpha = NumericProperty(0)
    # блик по тексту статусу під час аналізу: де він (0..1) і чи видно
    shimmer_pos = NumericProperty(0)
    shimmer_alpha = NumericProperty(0)
    # номер завантаження: "Очистити" його збільшує, пізній результат ігнорую
    _load_token = 0
    # ім'я нового файлу і відсотки (-1 якщо розмір невідомий)
    _loading_name = ""
    _loading_percent = -1

    # 0..1, наскільки видно галочку біля імені файлу (плавно їде при зміні відео)
    check_reveal = NumericProperty(0)
    # 0..1, наскільки видно синю рамку поля запиту (коли в ньому курсор)
    prompt_focus = NumericProperty(0)

    # тру коли в статусі підказка (її малюю жовтим)
    status_is_warning = BooleanProperty(False)

    # тру коли внизу є звіт, тоді підказку "Тут з'явиться звіт" ховаю
    has_report = BooleanProperty(False)

    # шлях до прев'ю обраного відео (кадр з початку), порожньо поки прев'ю нема
    preview_path = StringProperty("")
    # лічильник "поколінь" прев'ю: якщо відео вже змінили, пізній результат ігнорую
    _preview_token = 0

    # 0..100, "цільовий" прогрес, ставлю одразу в ключових точках пайплайна
    # напряму не показується, дивись displayed_progress
    analysis_progress = NumericProperty(0)

    # те що реально показує прогрес і відсотки
    # плавно доганяє analysis_progress через Animation
    displayed_progress = NumericProperty(0)

    # лічильник "поколінь" аналізу, *щоб не забути*
    # кожен start_analysis() додає 1 і запам'ятовує своє число
    # результат зі старим номером ігнорую
    _analysis_generation = 0

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.video_path = None
        self.results = []
        self.current_screenshot_index = None
        # екран ініціалізую один раз, див. on_pre_enter
        self._initialized = False
        # вид останнього статусу
        self._last_status_key = None

    def on_analysis_progress(self, instance, value):
        # ківі викликає сам при зміні analysis_progress
        # плавно анімую displayed_progress до нового значення
        # скидання в 0 - одразу, без анімації
        Animation.cancel_all(self, "displayed_progress")
        if value <= 0:
            self.displayed_progress = 0
            return
        Animation(displayed_progress=value, duration=0.45, t="out_quad").start(self)

    def on_selected_mode(self, instance, value):
        # бордова кнопка плавно виїжджає при "Детально" і ховається при іншому
        Animation.cancel_all(self, "detail_reveal")
        target = 1.0 if value == MODE_DETAIL else 0.0
        Animation(detail_reveal=target, duration=0.22, t="out_cubic").start(self)

    def on_detail_level_index(self, instance, value):
        self._update_detail_summary()

    def on_pre_enter(self, *args):
        # ініціалізую тільки перший раз *щоб не забути*
        if self._initialized:
            return
        self._initialized = True

        settings = settings_store.load_settings()
        self.remember_detail = bool(settings.get("remember_detail", False))
        self.detail_level_index = self._saved_detail_level()

        self.refresh_dynamic_texts()

        # підхоплюю стан аналізу з сервісу
        Clock.schedule_once(lambda dt: self._reattach_job(), 0.6)

        ids = self.ids
        fade_in_widgets(
            [ids.header_row, ids.file_card, ids.query_card, ids.start_btn, ids.type_card],
            first_delay=0.05, step=0.07, duration=0.3,
        )

    def _saved_detail_level(self):
        # ф-ція збереженого рівня, не забути її
        # якщо "Запам'ятати налаштування" вимкнено, завжди слабкий (0)
        if not self.remember_detail:
            return 0
        settings = settings_store.load_settings()
        try:
            level = int(settings.get("detail_level", 0))
        except (TypeError, ValueError):
            level = 0
        return max(0, min(level, len(DETAIL_LEVELS) - 1))

    # свайп від лівого краю відкриває меню
    # зона 24dp, рух тільки горизонтальний
    def on_touch_down(self, touch):
        app = App.get_running_app()
        edge = dp(24) + (app.safe_left if app else 0)
        touch.ud["menu_edge"] = touch.x <= edge
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if touch.ud.get("menu_edge"):
            dx = touch.x - touch.ox
            dy = touch.y - touch.oy
            if dx > dp(36) and dx > 2 * abs(dy):
                touch.ud["menu_edge"] = False
                App.get_running_app().open_settings()
                return True
        return super().on_touch_move(touch)

    def refresh_dynamic_texts(self):
        app = App.get_running_app()
        self._update_file_label()

        self._reset_choose_buttons_text()
        self._update_detail_summary()

        text = self.ids.prompt_input.text
        count = len(text)
        self.ids.word_count_label.text = app.t("word_count", count=count, max=MAX_CHARS_IN_PROMPT)

    def _reset_choose_buttons_text(self):
        app = App.get_running_app()
        self.gallery_btn_text = app.t("choose_video")

    def show_status(self, text, key=None):
        # ф-ція статусу, не забути її
        # усі зміни тексту статусу йдуть тільки через неї
        # key це "вид" статусу (ключ локалізації)
        # той самий вид - міняю текст одразу,
        # інший вид - текст гасне і з'являється новий
        label = self.ids.status_label
        same_kind = key is not None and key == self._last_status_key
        self._last_status_key = key
        self.status_is_warning = key in WARNING_STATUS_KEYS

        Animation.cancel_all(label, "opacity")

        if same_kind or not label.text or not text:
            label.text = text
            label.opacity = 1
            return

        def after_fade_out(animation, widget):
            label.text = text
            Animation(opacity=1, duration=0.18).start(label)

        fade_out = Animation(opacity=0, duration=0.1)
        fade_out.bind(on_complete=after_fade_out)
        fade_out.start(label)

    def _set_video_path(self, path):
        # ф-ція зміни відео, не забути її
        # усі зміни відео тільки через неї (has_video для кв)
        self.video_path = path
        self.has_video = bool(path)
        self._update_file_label()
        self._animate_check()
        self._refresh_preview(path)

    def _animate_check(self):
        # галочка видна тільки коли відео є і нічого не вантажиться
        show = bool(self.video_path) and not self.video_loading
        Animation.cancel_all(self, "check_reveal")
        Animation(check_reveal=1.0 if show else 0.0, duration=0.25, t="out_cubic").start(self)

    def _update_file_label(self):
        # текст надпису біля кнопки: ім'я файлу або підказка
        app = App.get_running_app()
        if self.video_loading:
            if self._loading_percent >= 0:
                self.ids.file_label.text = app.t(
                    "video_loading_percent", name=self._loading_name, percent=self._loading_percent)
            else:
                self.ids.file_label.text = app.t("video_loading_unknown", name=self._loading_name)
        elif self.video_path:
            self.ids.file_label.text = os.path.basename(self.video_path)
        else:
            self.ids.file_label.text = app.t("no_file_selected")

    def _refresh_preview(self, path):
        # ф-ція прев'ю обраного відео, не забути її
        # кадр з початку відео роблю в потоці
        # токен росте при кожній зміні відео, старий результат ігнорую
        app = App.get_running_app()
        self._preview_token += 1
        token = self._preview_token

        old_path = self.preview_path
        self.preview_path = ""
        delete_file_quiet(old_path)

        if not path:
            return

        save_path = os.path.join(get_preview_dir(app), f"preview_{int(time.time() * 1000)}.jpg")
        thread = threading.Thread(target=self._make_preview, args=(path, save_path, token), daemon=True)
        thread.start()

    def _make_preview(self, video_path, save_path, token):
        # працює в потоці
        try:
            ok = save_video_preview(video_path, save_path)
        except Exception as error:
            print("Не вдалось зробити прев'ю:", error)
            ok = False
        Clock.schedule_once(lambda dt: self._on_preview_ready(save_path, ok, token))

    def _on_preview_ready(self, save_path, ok, token):
        if token != self._preview_token or not ok:
            # відео вже інше або кадр не вийшов - видаляю файл
            delete_file_quiet(save_path)
            return
        self.preview_path = save_path

    def _shake_choose_button(self):
        # ф-ція трясіння кнопки, не забути її
        # кнопка швидко їде вліво-вправо, як "ні", плюс сильніша вібрація
        button = self.ids.choose_gallery_btn
        Animation.cancel_all(button, "shake_x")
        shake = Animation(shake_x=-dp(8), duration=0.05)
        shake += Animation(shake_x=dp(8), duration=0.08)
        shake += Animation(shake_x=-dp(6), duration=0.08)
        shake += Animation(shake_x=dp(4), duration=0.07)
        shake += Animation(shake_x=0, duration=0.05)
        shake.start(button)
        haptic_feedback(amplitude=0.9, duration_ms=60)

    def choose_video_from_gallery(self):
        # під час аналізу і завантаження нове відео не беру
        # поки галерея відкрита, на екрані нічого не міняю
        if self.is_running or self.video_loading:
            return
        self._load_token += 1
        token = self._load_token
        open_native_video_picker_gallery(
            on_done=lambda path, failed: self._on_video_loaded(path, failed, token),
            on_start=lambda name, total: self._on_video_load_started(name, total, token),
            on_progress=lambda copied, total: self._on_video_load_progress(copied, total, token),
            is_cancelled=lambda: token != self._load_token,
        )

    def _on_video_load_started(self, name, total, token):
        # файл обрано, почалось копіювання: галочку ховаю, пишу ім'я і відсотки
        if token != self._load_token:
            return
        self.video_loading = True
        self._loading_name = name
        self._loading_percent = 0 if total and total > 0 else -1
        self._start_load_bar(not (total and total > 0))
        self.ids.choose_gallery_btn.disabled = True
        self.show_status("")
        self._update_file_label()
        self._animate_check()

    def _on_video_load_progress(self, copied, total, token):
        if token != self._load_token or not self.video_loading:
            return
        if total and total > 0:
            self._loading_percent = max(0, min(99, int(copied * 100 / total)))
            if self.load_unknown:
                self._start_load_bar(False)
            Animation.cancel_all(self, "load_fraction")
            Animation(load_fraction=copied / total, duration=0.2, t="out_quad").start(self)
        else:
            self._loading_percent = -1
        self._update_file_label()

    def _start_load_bar(self, unknown):
        # смужка під іменем файлу: відсотки або шматок, що бігає туди-сюди
        Animation.cancel_all(self, "load_sweep", "load_alpha", "load_fraction")
        self.load_unknown = unknown
        self.load_fraction = 0
        self.load_sweep = 0
        Animation(load_alpha=1, duration=0.2).start(self)
        if unknown and motion.is_on():
            sweep = Animation(load_sweep=1, duration=0.9, t="in_out_sine")
            sweep += Animation(load_sweep=0, duration=0.9, t="in_out_sine")
            sweep.repeat = True
            sweep.start(self)

    def _stop_load_bar(self):
        Animation.cancel_all(self, "load_sweep", "load_alpha", "load_fraction")
        Animation(load_alpha=0, duration=0.2).start(self)

    def _finish_video_loading(self):
        # повертаю екран до старого відео (або до "файл не обрано")
        self.video_loading = False
        self._loading_name = ""
        self._loading_percent = -1
        self._stop_load_bar()
        self.ids.choose_gallery_btn.disabled = False
        self._update_file_label()
        self._animate_check()

    def _on_video_loaded(self, path, failed, token):
        # кінець завантаження, з головного потоку
        app = App.get_running_app()
        if token != self._load_token:
            # завантаження скасоване, видаляю копію з picked_videos
            if path and platform == "android":
                delete_file_quiet(path)
            return
        self._finish_video_loading()
        if not path:
            # закрили галерею без вибору - лишаю старе відео без помилки
            if failed:
                self.show_status(app.t("status_video_load_failed"), key="status_video_load_failed")
            return
        self._apply_video_selection(path)

    def _apply_video_selection(self, path):
        app = App.get_running_app()

        if not path or not os.path.exists(path):
            self.show_status(app.t("status_video_open_failed"), key="status_video_open_failed")
            return

        # довжину беру з заголовка файлу
        try:
            duration_sec = get_video_duration_sec(path)
        except ValueError:
            duration_sec = 0

        if duration_sec and duration_sec > MAX_VIDEO_DURATION_SEC:
            self.show_status(
                app.t(
                    "status_video_too_long",
                    duration=format_time(duration_sec),
                    max=format_time(MAX_VIDEO_DURATION_SEC),
                ),
                key="status_video_too_long",
            )
            cleanup_picked_videos(app, [self.video_path])
            return

        if not duration_sec:
            # довжина невідома, питаю чи продовжувати на свій ризик
            ConfirmModal(
                message_text=app.t("duration_unknown_message"),
                on_confirm=lambda: self._accept_video(path),
                warning=True,
            ).open()
            return

        self._accept_video(path)

    def on_is_running(self, instance, value):
        # ківі сам викликає це, коли міняється is_running
        # поки йде аналіз, екран не гасне
        set_keep_screen_on(value and not analysis_service.RUNS_IN_SERVICE)
        if value:
            self._start_shimmer()
        else:
            self._stop_shimmer()

    def _start_shimmer(self):
        # блик повільно проходить по тексту статусу, поки йде аналіз
        Animation.cancel_all(self, "shimmer_pos", "shimmer_alpha")
        if not motion.is_on():
            self.shimmer_alpha = 0
            return
        self.shimmer_pos = 0
        Animation(shimmer_alpha=1, duration=0.25).start(self)
        sweep = Animation(shimmer_pos=1, duration=1.6, t="in_out_sine")
        sweep += Animation(duration=0.6)
        sweep += Animation(shimmer_pos=0, duration=0)
        sweep.repeat = True
        sweep.start(self)

    def _stop_shimmer(self):
        Animation.cancel_all(self, "shimmer_pos", "shimmer_alpha")
        Animation(shimmer_alpha=0, duration=0.2).start(self)

    def on_enter(self, *args):
        # навчання при першому вході на головний екран
        Clock.unschedule(self._maybe_start_tutorial)
        Clock.schedule_once(self._maybe_start_tutorial, 1.0)

    def _maybe_start_tutorial(self, dt=None):
        if settings_store.load_settings().get("tutorial_shown", False):
            return
        App.get_running_app().start_tutorial()

    def _accept_video(self, path):
        self._set_video_path(path)
        self.show_status("")
        # лишаю тільки копію цього відео
        cleanup_picked_videos(App.get_running_app(), [path])

    def select_mode(self, mode):
        self.selected_mode = mode

    def select_detail_level(self, index):
        self.detail_level_index = index
        # якщо увімкнено "Запам'ятати налаштування", новий рівень одразу в файл
        if self.remember_detail:
            settings_store.save_settings({"detail_level": int(index)})

    def set_remember_detail(self, value):
        self.remember_detail = value
        settings_store.save_settings({
            "remember_detail": bool(value),
            "detail_level": int(self.detail_level_index),
        })

    def _update_detail_summary(self):
        # ф-ція тексту на бордовій кнопці, не забути її
        app = App.get_running_app()
        if app is None or app.loc is None:
            return
        index = int(self.detail_level_index)
        level_name = app.t(DETAIL_LEVEL_KEYS[index])
        frames = DETAIL_LEVELS[index][1]
        self.detail_summary_text = app.t("detail_button_summary", level=level_name, count=frames)

    def open_detail_settings(self):
        DetailSettingsModal(self).open()

    def open_mode_info(self):
        ModeInfoModal().open()

    def prompt_filter(self, substring, from_undo):
        # фільтр для TextInput: поле не приймає символи понад MAX_CHARS_IN_PROMPT
        # (і при наборі, і при вставці)
        room = MAX_CHARS_IN_PROMPT - len(self.ids.prompt_input.text)
        if room <= 0:
            return ""
        return substring[:room]

    def on_prompt_focus_change(self, focused):
        # рамка поля запиту плавно світиться, коли в полі курсор, і гасне, коли нема
        Animation.cancel_all(self, "prompt_focus")
        target = 1.0 if focused else 0.0
        Animation(prompt_focus=target, duration=0.2, t="out_cubic").start(self)

    def update_word_count(self, text):
        app = App.get_running_app()
        count = len(text)
        self.ids.word_count_label.text = app.t("word_count", count=count, max=MAX_CHARS_IN_PROMPT)
        over_limit = app.palette["danger"]
        muted = app.palette["text_muted"]
        self.ids.word_count_label.color = over_limit if count > MAX_CHARS_IN_PROMPT else muted

    def clear_all(self):
        app = App.get_running_app()

        # збільшую покоління, старий потік відкидається
        # "Очистити все" працює ще й як "Скасувати"
        was_running = self.is_running
        self._analysis_generation += 1

        # завантаження відео теж скасовую
        self._load_token += 1
        self._stop_load_bar()
        self.video_loading = False
        self._loading_name = ""
        self._loading_percent = -1
        if was_running:
            self._stop_job()
        else:
            analysis_service.clear_job(self._job_dir())

        self._set_video_path(None)
        self.selected_mode = ""
        self.detail_level_index = self._saved_detail_level()
        cleanup_picked_videos(app, [])
        self.has_report = False
        self.results = []
        self.current_screenshot_index = None

        self.ids.choose_gallery_btn.disabled = False
        self._reset_choose_buttons_text()

        self.ids.file_label.text = app.t("no_file_selected")
        self.ids.prompt_input.text = ""
        if was_running:
            self.show_status(app.t("status_cancelled"), key="status_cancelled")
        else:
            self.show_status("")
        self.ids.report_list.clear_widgets()
        self.ids.description_label.text = ""

        self.ids.screenshot_image.source = ""
        self.ids.screenshot_image.opacity = 0

        self.is_running = False
        self.analysis_progress = 0

    def start_or_stop(self):
        # одна кнопка: коли аналіз іде, вона стає "Зупинити"
        if self.is_running:
            self.cancel_analysis()
        else:
            self.start_analysis()

    def cancel_analysis(self):
        # збільшую покоління, нарізка і запити зупиняються (is_cancelled)
        app = App.get_running_app()
        self._analysis_generation += 1
        self._stop_job()
        self.is_running = False
        self.analysis_progress = 0
        self.show_status(app.t("status_cancelled"), key="status_cancelled")

    def start_analysis(self, skip_network_check=False):
        app = App.get_running_app()

        # поки нове відео вантажиться, аналіз не запускаю
        if self.video_loading:
            self.show_status(app.t("status_video_still_loading"), key="status_video_still_loading")
            return

        # відео лишається обраним після аналізу
        # файл міг зникнути - кажу обрати знову
        if self.video_path and not os.path.exists(self.video_path):
            self._set_video_path(None)

        if not self.video_path:
            self.show_status(app.t("status_choose_video_first"), key="status_choose_video_first")
            self._shake_choose_button()
            return
        if not self.selected_mode:
            self.show_status(app.t("status_choose_mode"), key="status_choose_mode")
            return

        prompt_text = self.ids.prompt_input.text.strip()
        if not prompt_text:
            self.show_status(app.t("status_write_query"), key="status_write_query")
            return

        # запит довший за ліміт - аналіз не стартує, показую попередження
        if len(prompt_text) > MAX_CHARS_IN_PROMPT:
            self.show_status(
                app.t("status_prompt_too_long", max=MAX_CHARS_IN_PROMPT),
                key="status_prompt_too_long",
            )
            return

        # мобільна мережа: питаю підтвердження (один раз на запуск)
        if not skip_network_check and thermal_guard.is_mobile_network():
            ConfirmModal(
                message_text=thermal_guard.text("net_mobile_warning", app.loc.language),
                on_confirm=lambda: self.start_analysis(skip_network_check=True),
                warning=True,
            ).open()
            return

        # параметри беру тут, а не в потоці
        if self.selected_mode == MODE_FAST:
            max_frames = FAST_MODE_FRAMES
            thinking_level = FAST_MODE_THINKING_LEVEL
            media_resolution = FAST_MODE_MEDIA_RESOLUTION
        else:
            thinking_level, max_frames, media_resolution = DETAIL_LEVELS[int(self.detail_level_index)]

        # для вбудованого ключа тип завжди "free",
        # вибраний тип тільки для свого ключа
        api_tier = app.api_tier if app.using_custom_key else "free"

        self.is_running = True
        self.show_status(app.t("status_cutting_frames"), key="status_cutting_frames")
        self.analysis_progress = 5

        # старий звіт стираю одразу
        self.has_report = False
        self.results = []
        self.current_screenshot_index = None
        self.ids.report_list.clear_widgets()
        self.ids.description_label.text = ""
        self.ids.screenshot_image.source = ""
        self.ids.screenshot_image.opacity = 0

        generation = self._analysis_generation
        # аналіз іде в форграунд-сервісі (service.py)
        self._launch_job(prompt_text, app.loc.language, generation, self.video_path,
                         max_frames, thinking_level, media_resolution, api_tier)

    # ------------------------------------------------------------------
    # фоновий аналіз у форграунд-сервісі (service.py),
    # тут запуск, скасування і стан з status.json за таймером
    # ------------------------------------------------------------------
    JOB_POLL_SEC = 0.5
    JOB_START_TIMEOUT_SEC = 25
    _poll_event = None
    _job_generation = 0
    _job_launched_at = 0.0
    _last_job_status = None
    _service_busy_until = 0.0

    def _job_dir(self):
        return analysis_service.job_dir_for(App.get_running_app().user_data_dir)

    def _start_service_later(self, job_dir, generation, extra_delay=0.0):
        # чекаю, поки старий процес сервісу помре, перед новим стартом
        delay = max(extra_delay, self._service_busy_until - time.time(), 0.0)

        def start(dt):
            if self._is_cancelled(generation):
                return
            try:
                analysis_service.start_job(job_dir)
            except Exception as error:
                self._end_polling()
                app = App.get_running_app()
                self._on_pipeline_error(app.t("status_error", error=error), generation)

        Clock.schedule_once(start, delay)

    def _launch_job(self, prompt_text, language, generation, video_path,
                    max_frames, thinking_level, media_resolution, api_tier):
        app = App.get_running_app()
        self._check_notifications()
        spec = {
            "video_path": video_path,
            "prompt_text": prompt_text,
            "language": language,
            "max_frames": max_frames,
            "thinking_level": thinking_level,
            "media_resolution": media_resolution,
            "api_tier": api_tier,
            "screenshots_dir": get_screenshots_dir(app),
            "user_data_dir": app.user_data_dir,
            "vibration": {"enabled": bool(app.vibration_enabled),
                          "strength": float(app.vibration_strength)},
        }
        job_dir = self._job_dir()
        try:
            analysis_service.prepare_job(job_dir, spec)
        except Exception as error:
            self._on_pipeline_error(app.t("status_error", error=error), generation)
            return
        self._begin_polling(generation)
        self._start_service_later(job_dir, generation)

    def _check_notifications(self):
        # ф-ція перевірки сповіщень при старті аналізу
        # сповіщення вимкнені - один раз підказка з кнопкою в налаштування, аналіз іде далі
        if request_notification_permission():
            return
        settings = settings_store.load_settings()
        if settings.get("notify_hint_shown"):
            return
        app = App.get_running_app()
        if not analysis_service.notifications_blocked(app.loc.language, bool(app.vibration_enabled)):
            return
        settings_store.save_settings({"notify_hint_shown": True})
        ConfirmModal(
            message_text=app.t("notify_hint_text"),
            on_confirm=open_notification_settings,
            yes_text=app.t("notify_hint_open"),
            no_text=app.t("notify_hint_later"),
            yes_color=list(app.palette["accent"]),
        ).open()

    def _begin_polling(self, generation):
        self._end_polling()
        self._job_generation = generation
        self._job_launched_at = time.time()
        self._last_job_status = None
        self._poll_event = Clock.schedule_interval(self._poll_job, self.JOB_POLL_SEC)

    def _end_polling(self):
        if self._poll_event is not None:
            self._poll_event.cancel()
        self._poll_event = None

    def _stop_job(self):
        # "Зупинити" / "Очистити все": прапор скасування і зупинка процесу сервісу
        self._end_polling()
        job_dir = self._job_dir()
        old_id = (analysis_service.read_job(job_dir) or {}).get("job_id")
        analysis_service.request_cancel(job_dir)
        analysis_service.stop_service()
        self._service_busy_until = time.time() + analysis_service.RESTART_GUARD_SEC

        def cleanup(dt):
            # теку нового аналізу не чіпаю
            current = (analysis_service.read_job(job_dir) or {}).get("job_id")
            if current == old_id:
                analysis_service.clear_job(job_dir)

        Clock.schedule_once(cleanup, 1.5)

    def _poll_job(self, dt):
        generation = self._job_generation
        if self._is_cancelled(generation):
            self._end_polling()
            return False
        status = analysis_service.read_status(self._job_dir())
        if status is None:
            if time.time() - self._job_launched_at > self.JOB_START_TIMEOUT_SEC:
                self._end_polling()
                self._job_failed({"type": "service_died", "kind": "service_died"}, generation)
                return False
            return None
        self._apply_job_status(status, generation)
        state = status.get("state")
        if state in analysis_service.ACTIVE_STATES:
            return None
        self._end_polling()
        self._service_busy_until = time.time() + analysis_service.RESTART_GUARD_SEC
        if state == analysis_service.STATE_DONE:
            self._job_done(generation, bool(status.get("notified")))
        elif state in (analysis_service.STATE_FAILED, analysis_service.STATE_TIMEOUT):
            self._job_failed(status.get("error") or {}, generation)
        return False

    def _apply_job_status(self, status, generation):
        app = App.get_running_app()
        key = status.get("status_key")
        kwargs = status.get("status_kwargs") or {}
        marker = (key, tuple(sorted(kwargs.items())))
        if key and marker != self._last_job_status:
            self._last_job_status = marker
            if thermal_guard.has_text(key):
                text = thermal_guard.text(key, app.loc.language, **kwargs)
            else:
                text = app.t(key, **kwargs)
            self.show_status(text, key=key)
        progress = status.get("progress")
        if isinstance(progress, (int, float)) and progress > self.analysis_progress:
            self.analysis_progress = progress

    def _job_done(self, generation, notified=False):
        # notified=True: сервіс уже показав сповіщення зі звуком, вдруге не вібрую
        app = App.get_running_app()
        job_dir = self._job_dir()
        result = analysis_service.read_result(job_dir)
        if not result:
            self._on_pipeline_error(app.t("status_error", error="result missing"), generation)
            return
        self._show_results(
            result.get("results") or [], result.get("prompt_text") or "", generation,
            int(result.get("failed_batches") or 0), bool(result.get("quota_hit")),
            vibrate=not notified,
        )
        # звіт на екрані, сповіщення вже не потрібне
        if notified:
            analysis_service.cancel_result_notification()
        analysis_service.clear_job(job_dir)

    def _job_failed(self, error, generation):
        if self._is_cancelled(generation):
            return
        # причина вже на екрані, сповіщення прибираю
        analysis_service.cancel_result_notification()
        app = App.get_running_app()
        language = app.loc.language
        error_type = error.get("type")
        if error_type == "gemini":
            text = app.t("error_%s" % error.get("kind"))
        elif error_type == "missing_key":
            text = app.t("status_error", error="no API key")
        elif error_type == "timeout":
            text = analysis_service.ui_text("timeout", language)
        elif error_type == "service_died":
            text = analysis_service.ui_text("service_died", language)
        else:
            text = app.t("status_error", error=error.get("message") or "unknown")
        self.show_status(text, key="status_error")
        self.is_running = False
        self.analysis_progress = 0
        # чекпойнт є: пропоную продовжити з місця зупинки
        if analysis_service.can_resume(self._job_dir()):
            ConfirmModal(
                message_text=analysis_service.ui_text("resume_question", language),
                on_confirm=self._resume_job, warning=True,
            ).open()

    def _resume_job(self):
        app = App.get_running_app()
        job_dir = self._job_dir()
        # скільки ще почекати старий процес сервісу (до prepare_resume)
        wait = analysis_service.RESTART_GUARD_SEC - analysis_service.seconds_since_finished(job_dir)
        if not analysis_service.prepare_resume(job_dir):
            return
        generation = self._analysis_generation
        self.is_running = True
        self.show_status(app.t("status_cutting_frames"), key="status_cutting_frames")
        self.analysis_progress = 5
        self._check_notifications()
        self._begin_polling(generation)
        self._start_service_later(job_dir, generation, extra_delay=max(0.0, wait))

    def _reattach_job(self):
        # апку відкрили знову, підхоплюю стан сервісу
        if self.is_running:
            return
        job_dir = self._job_dir()
        status = analysis_service.read_status(job_dir)
        job = analysis_service.read_job(job_dir)
        if not status or not job:
            return
        generation = self._analysis_generation
        state = status.get("state")
        try:
            if os.path.exists(job.get("video_path") or ""):
                self._set_video_path(job["video_path"])
            self.ids.prompt_input.text = job.get("prompt_text") or ""
        except Exception:
            pass
        if state in analysis_service.ACTIVE_STATES:
            self.is_running = True
            self.analysis_progress = max(5, status.get("progress") or 0)
            self._apply_job_status(status, generation)
            self._begin_polling(generation)
        elif state == analysis_service.STATE_DONE:
            self._job_done(generation, bool(status.get("notified")))
        elif state in (analysis_service.STATE_FAILED, analysis_service.STATE_TIMEOUT):
            self._job_failed(status.get("error") or {}, generation)
        else:
            analysis_service.clear_job(job_dir)

    def _is_cancelled(self, generation):
        return generation != self._analysis_generation

    def _on_pipeline_error(self, text, generation):
        if self._is_cancelled(generation):
            return
        self.show_status(text, key="status_error")
        self.is_running = False
        self.analysis_progress = 0

    def _show_results(self, results, prompt_text, generation, failed_batches=0, quota_hit=False,
                      vibrate=True):
        if self._is_cancelled(generation):
            return

        app = App.get_running_app()

        if vibrate:
            haptic_feedback_report_ready()

        # звіт є (навіть якщо "нічого не знайдено"), підказку ховаю
        self.has_report = True

        # відео після аналізу лишається обраним *щоб не забути*

        self.is_running = False

        if quota_hit:
            # добовий ліміт
            status_key = "status_done_quota"
            status_text = app.t(status_key, count=len(results))
        elif failed_batches:
            # частина пачок не пройшла
            status_key = "status_done_partial"
            status_text = app.t(status_key, count=len(results), failed=failed_batches)
        else:
            status_key = "status_done"
            status_text = app.t(status_key, count=len(results))
        self.show_status(status_text, key=status_key)

        self.results = results

        # пауза на 100%, потім піл ховається
        # перевіряю покоління і is_running
        self.analysis_progress = 100

        def hide_progress(dt):
            if self._is_cancelled(generation):
                return
            if self.is_running:
                return
            self.analysis_progress = 0

        Clock.schedule_once(hide_progress, 0.6)

        self.ids.report_list.clear_widgets()

        if not results:
            nothing_found_label = Label(
                text=app.t("nothing_found_list"), color=app.palette["text_muted"],
                size_hint_y=None, halign="left", valign="top",
            )
            # text_size на ширину колонки, висота від texture_size
            nothing_found_label.bind(
                width=lambda inst, w: setattr(inst, "text_size", (w, None)),
                texture_size=lambda inst, ts: setattr(inst, "height", ts[1]),
            )
            self.ids.report_list.add_widget(nothing_found_label)
            self.ids.description_label.text = app.t("nothing_found_description", query=prompt_text)
            self.ids.screenshot_image.source = ""
            self.ids.screenshot_image.opacity = 0
            return

        result_buttons = []
        for index, result in enumerate(results):
            # у списку тільки час, фіксована висота
            # опис від ШІ справа після вибору (description_label)
            btn = ReportItemButton(
                time_text=result["time_str"],
                size_hint_y=None,
                height=dp(44),
            )
            btn.bind(on_release=lambda instance, i=index: self.show_result(i))
            self.ids.report_list.add_widget(btn)
            result_buttons.append(btn)

        self.show_result(0)

        # чіпи виринають по черзі, тільки перші 8
        fade_in_widgets(result_buttons[:8], first_delay=0.03, step=0.04, duration=0.2)

    def show_result(self, index):
        if not (0 <= index < len(self.results)):
            return
        self.current_screenshot_index = index
        result = self.results[index]

        children = list(reversed(self.ids.report_list.children))
        for i, child in enumerate(children):
            if isinstance(child, ReportItemButton):
                child.is_selected = (i == index)

        self.ids.description_label.text = f"{result['time_str']} — {result['description']}"

        image = self.ids.screenshot_image
        image.source = result["screenshot_path"]
        image.reload()
        image.opacity = 0
        Animation(opacity=1, duration=0.18).start(image)

    def open_lightbox(self, path):
        # current_screenshot_index ставиться в show_result()
        # індекс може бути нан
        result = None
        index = self.current_screenshot_index
        if self.results and index is not None and 0 <= index < len(self.results):
            result = self.results[index]

        if result:
            LightboxModal(
                path,
                description=result.get("description", ""),
                time_str=result.get("time_str", ""),
                video_name=result.get("video_name", ""),
                frame_index=self.current_screenshot_index + 1,
            ).open()
        else:
            LightboxModal(path).open()


class LookBackApp(App):
    theme_name = StringProperty("auto")
    language = StringProperty("ua")
    palette = DictProperty(theme.DARK)
    # сила вібрації (амплітуда 0..1)
    vibration_strength = NumericProperty(0.6)
    vibration_enabled = BooleanProperty(True)
    # перемикач анімацій у меню і чи увімкнені анімації в андроїді
    animations_enabled = BooleanProperty(True)
    animations_system_on = BooleanProperty(True)
    # тип ейпіай ключа: "free" або "paid" (від нього кількість потоків запитів)
    # має значення тільки для власного ключа
    api_tier = StringProperty("free")
    # тру якщо користувач поставив свій ключ, фолс якщо працює вшитий
    using_custom_key = BooleanProperty(False)

    safe_top = NumericProperty(0)
    safe_bottom = NumericProperty(0)
    safe_left = NumericProperty(0)
    safe_right = NumericProperty(0)

    loc = None

    # тру поки на екрані навчання
    tutorial_open = False

    # тру якщо мову обрав сам користувач (кнопки UA/EN в меню)
    # поки фолс, беру мову телефона
    language_manual = False

    def build(self):
        motion.refresh()
        request_android_permissions()
        register_video_picker_listener()

        settings = settings_store.load_settings()

        saved_language = settings.get("language")
        if saved_language in ("ua", "en"):
            language = saved_language
            self.language_manual = True
        else:
            language = detect_system_language()
            self.language_manual = False

        self.loc = Localization(language)
        # додаткові тексти з extra_strings.py, *щоб не забути*
        install_extra_strings(self.loc)
        self.language = language
        self.theme_name = settings["theme"]
        self.vibration_strength = settings.get("vibration", 0.6)
        self.vibration_enabled = settings.get("vibration_enabled", True)
        self.animations_enabled = bool(settings.get("animations", True))
        motion.set_user(self.animations_enabled)
        self.animations_system_on = motion.system_on()
        self.api_tier = load_api_tier(self.user_data_dir)
        self.using_custom_key = config.is_using_custom_key()
        self.palette = theme.resolve(self.theme_name)
        Window.clearcolor = self.palette["bg"]

        migrate_legacy_screenshots(self)
        # чищу кеш кадрів від убитого аналізу
        cleanup_cache_folders(get_screenshots_dir(self))
        # копії відео з минулого запуску видаляю, крім відео аналізу в сервісі
        cleanup_picked_videos(
            self, analysis_service.videos_to_keep(analysis_service.job_dir_for(self.user_data_dir)))
        clear_preview_folder(self)

        Window.bind(size=self._on_window_size)
        self._on_window_size(Window, Window.size)
        Clock.schedule_once(self._update_safe_insets, 0.3)
        Clock.schedule_once(lambda dt: self.apply_status_bar(), 0.3)

        sm = ScreenManager(transition=FadeTransition(duration=0.18))
        sm.add_widget(WelcomeScreen(name="welcome"))
        sm.add_widget(SetupScreen(name="setup"))
        sm.add_widget(MainScreen(name="main"))

        if not settings.get("welcome_shown", False):
            sm.current = "welcome"
        elif config.load_api_key():
            sm.current = "main"
        else:
            # ключа нема зовсім (ні вшитого, ні свого), повертатись нікуди
            sm.get_screen("setup").can_go_back = False
            sm.current = "setup"

        return sm

    def open_settings(self):
        # захист від подвійного відкриття
        current = getattr(self, "_menu_modal", None)
        if current is not None and getattr(current, "_is_open", False):
            return
        self._menu_modal = MenuModal()
        self._menu_modal.open()

    def open_own_key_screen(self):
        setup_screen = self.root.get_screen("setup")
        setup_screen.can_go_back = True
        setup_screen.reset_form()
        self.root.current = "setup"

    def on_custom_key_saved(self):
        # власний ключ перевірений і збережений
        self.refresh_key_state()
        self.go_to_main_screen()

    def refresh_key_state(self):
        self.using_custom_key = config.is_using_custom_key()

    def switch_to_builtin_key(self):
        # свій ключ стираю, тип ключа знову "free", далі працює вшитий
        config.clear_custom_api_key()
        self.api_tier = "free"
        save_api_tier(self.user_data_dir, "free")
        self.refresh_key_state()

    def finish_welcome(self):
        # кнопка "Почати" на привітанні, більше воно не покажеться
        settings_store.save_settings({"welcome_shown": True})
        if config.load_api_key():
            self.go_to_main_screen()
        else:
            self.root.get_screen("setup").can_go_back = False
            self.root.current = "setup"

    def delete_all_data(self):
        # кнопка "Видалити всі дані" в меню, ф-ція така, не забути її
        # стираю історію кадрів, свій ключ, налаштування, копії відео і поточний звіт
        # після цього показую привітання
        main_screen = self.root.get_screen("main")
        main_screen.clear_all()
        analysis_service.clear_job(analysis_service.job_dir_for(self.user_data_dir))

        screenshots_dir = get_screenshots_dir(self)
        for name in os.listdir(screenshots_dir):
            path = os.path.join(screenshots_dir, name)
            try:
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    os.remove(path)
            except OSError:
                pass
        # історія по сесіях: усе стерто вище разом із теками сесій
        cleanup_picked_videos(self, [])
        config.clear_custom_api_key()
        delete_api_tier_file(self.user_data_dir)
        settings_store.delete_settings()

        # скидаю стан апки до заводського
        self.api_tier = "free"
        self.vibration_strength = 0.6
        self.vibration_enabled = True
        self.animations_enabled = True
        motion.set_user(True)
        self.theme_name = "auto"
        self.palette = theme.resolve("auto")
        Window.clearcolor = self.palette["bg"]
        self.apply_status_bar()
        self.language_manual = False
        self._apply_language(detect_system_language())
        self.refresh_key_state()

        main_screen.remember_detail = False
        main_screen.detail_level_index = 0
        main_screen.refresh_dynamic_texts()

        self.root.current = "welcome"

    def exit_app(self):
        # кнопка "Вихід" в меню
        if platform == "android":
            try:
                from jnius import autoclass
                PythonActivity = autoclass("org.kivy.android.PythonActivity")
                PythonActivity.mActivity.finish()
            except Exception:
                pass
        self.stop()

    def safe_set_language(self, lang):
        # тап по UA / EN в меню, мова стає ручною
        self.language_manual = True
        self.set_language(lang)

    def safe_set_theme(self, theme_val):
        self.set_theme(theme_val)

    def set_api_tier(self, tier):
        self.api_tier = tier
        save_api_tier(self.user_data_dir, tier)

    def toggle_vibration(self, enabled):
        self.vibration_enabled = enabled
        self._persist_settings()

    def save_vibration(self, value):
        self.vibration_strength = value
        self._persist_settings()

    def toggle_animations(self, enabled):
        # перемикач анімацій у меню
        if bool(enabled) == self.animations_enabled:
            return
        self.animations_enabled = bool(enabled)
        motion.set_user(self.animations_enabled)
        self._persist_settings()
        self._restart_loops()

    def _restart_loops(self):
        # блик і смужку завантаження запускаю заново під новий стан анімацій
        if self.root is None:
            return
        main_screen = self.root.get_screen("main")
        if main_screen.is_running:
            main_screen._start_shimmer()
        if main_screen.video_loading and main_screen.load_unknown:
            main_screen._start_load_bar(True)

    def _persist_settings(self):
        # ф-ція збереження налаштувань, не забути її
        # зберігаю тему, мову, силу вібрації і вібрацію вкл/викл
        # мову пишу, тільки якщо її обрав користувач, інакше None
        settings_store.save_settings({
            "theme": self.theme_name,
            "language": self.language if self.language_manual else None,
            "vibration": self.vibration_strength,
            "vibration_enabled": self.vibration_enabled,
            "animations": self.animations_enabled,
        })

    def t(self, key, **kwargs):
        return self.loc.t(key, **kwargs)

    # скільки разів перечитував відступи
    _insets_retries = 0

    def _on_window_size(self, window, size):
        # зміна розміру (поворот екрана) це новий цикл читання відступів
        self._insets_retries = 0
        self._update_safe_insets()

    def _update_safe_insets(self, *args):
        top, bottom, left, right = get_safe_insets()
        self.safe_top = top
        self.safe_bottom = bottom
        self.safe_left = left
        self.safe_right = right

        # на старті getRootWindowInsets() може дати None, тоді пробую ще раз
        # (до 15 разів з кроком 0.3с)
        if platform == "android" and top == 0 and self._insets_retries < 15:
            self._insets_retries += 1
            Clock.unschedule(self._update_safe_insets)
            Clock.schedule_once(self._update_safe_insets, 0.3)

    def set_theme(self, theme_name):
        self.theme_name = theme_name
        self.palette = theme.resolve(theme_name)
        Window.clearcolor = self.palette["bg"]
        self.apply_status_bar()
        self._persist_settings()

    def apply_status_bar(self):
        # іконки статус-бару під поточну тему
        set_status_bar_icons(self.palette["status_bar_light_icons"], self.palette["bg"])

    def on_resume(self):
        # знову ставлю іконки статус-бару і читаю, чи увімкнені анімації
        self.apply_status_bar()
        was_on = motion.is_on()
        motion.refresh()
        self.animations_system_on = motion.system_on()
        if motion.is_on() != was_on:
            self._restart_loops()
        return True

    def start_tutorial(self, force=False, attempt=0):
        # ф-ція навчання, не забути її
        # не під час аналізу, не поверх вікон і не двічі
        # з меню (force) чекаю, поки меню закриється, до 10 спроб
        if self.tutorial_open or self.root is None or self.root.current != "main":
            return
        main_screen = self.root.get_screen("main")
        if main_screen.is_running:
            if force:
                main_screen.show_status(self.t("tutorial_busy"), key="tutorial_busy")
            return
        for child in Window.children:
            if isinstance(child, ModalView):
                if force and attempt < 10:
                    Clock.schedule_once(
                        lambda dt: self.start_tutorial(force=True, attempt=attempt + 1), 0.1)
                return
        settings_store.save_settings({"tutorial_shown": True})
        tutorial.start(main_screen)

    def _apply_language(self, language):
        # порядок важливий *щоб не забути*: спочатку self.loc, потім self.language
        self.loc.set_language(language)
        self.language = language

    def set_language(self, language):
        self._apply_language(language)
        self._persist_settings()

        if self.root:
            try:
                main_screen = self.root.get_screen("main")
                main_screen.refresh_dynamic_texts()
            except Exception:
                pass

    def go_to_main_screen(self):
        self.root.current = "main"

    def on_stop(self):
        # ківі викликає при закритті апки, зупиняю аналіз
        # якщо аналіз ще йшов, даю 3 с на закриття, потім вбиваю процес
        was_running = False
        try:
            main_screen = self.root.get_screen("main")
            was_running = main_screen.is_running
            main_screen._analysis_generation += 1
        except Exception:
            pass

        if was_running and not analysis_service.RUNS_IN_SERVICE:
            # тільки десктоп: аналіз іде потоком у цьому процесі
            analysis_service.request_cancel(analysis_service.job_dir_for(self.user_data_dir))
            killer = threading.Timer(EXIT_GRACE_SEC, lambda: os._exit(0))
            killer.daemon = True
            killer.start()

if __name__ == "__main__":
    LookBackApp().run()

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com