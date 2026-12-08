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
import threading
import time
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

# ліміт запиту рахую в символах, а не в словах (так простіше і чесніше для токенів)
MAX_CHARS_IN_PROMPT = 200

# довше відео на телефоні не беру, воно гріє процесор. для довгих є десктоп
MAX_VIDEO_DURATION_SEC = 35 * 60

# скільки секунд даю апці закритись самій, якщо при виході ще йде аналіз
# потім завершую процес примусово, щоб не чекати запит до джеміні
EXIT_GRACE_SEC = 3.0

# два режими. модель одна, режим міняє тільки кількість кадрів і "мислення"
MODE_FAST = "fast"
MODE_DETAIL = "detail"

FAST_MODE_FRAMES = 200
FAST_MODE_THINKING_LEVEL = "minimal"
FAST_MODE_MEDIA_RESOLUTION = "MEDIA_RESOLUTION_LOW"

# рівні "Детально": (thinking, кількість кадрів, роздільність)
# "Високий" і "Максимальний" з десктопа на телефоні справжніх нема,
# в вікні налаштувань вони тільки показуються заблокованими
DETAIL_LEVELS = [
    ("minimal", 400, "MEDIA_RESOLUTION_LOW"),   # слабкий
    ("low", 800, "MEDIA_RESOLUTION_LOW"),       # середній
]

# назви всіх чотирьох рівнів для повзунка (ключі локалізації)
# перші два справжні, решта два заблоковані
DETAIL_LEVEL_KEYS = ["level_light", "level_medium", "level_high", "level_max"]

SCREENSHOTS_SUBFOLDER = "screenshots"
HISTORY_META_FILENAME = "meta.json"

# статуси-підказки, їх малюю жовтим, а не сірим
WARNING_STATUS_KEYS = ("status_choose_video_first", "status_choose_mode", "status_write_query",
                       "status_prompt_too_long", "thermal_slow", "thermal_pause")


def get_screenshots_dir(app):
    # ф-ція шляху до теки з кадрами, не забути її
    # шлях збираю тільки тут, щоб не було двох різних місць
    screenshots_dir = os.path.join(app.user_data_dir, SCREENSHOTS_SUBFOLDER)
    os.makedirs(screenshots_dir, exist_ok=True)
    return screenshots_dir


def migrate_legacy_screenshots(app):
    # ф-ція очистки при старті, не забути її (назву лишив, щоб не чіпати build())
    # історія тепер по сесіях (screenshots/<id_сесії>/), уся робота з диском
    # у history_store.py. стару плоску історію (кадри й meta.json прямо в
    # screenshots/) не переношу, а стираю, як і домовились
    # також прибираю теки сесій, що лишились від убитого посеред аналізу застосунку
    screenshots_dir = get_screenshots_dir(app)
    history_store.cleanup_legacy(screenshots_dir)
    # поки сервіс аналізує, теку його сесії стороною не чіпаю
    if not analysis_service.is_job_active(analysis_service.job_dir_for(app.user_data_dir)):
        history_store.cleanup_stale_sessions(screenshots_dir)


def cleanup_cache_folders(screenshots_dir):
    # ф-ція чистки кешу кадрів, не забути її
    # analysis_pipeline робить теку .cache_щось для повних кадрів і в кінці її видаляє
    # але якщо апку вбили посеред аналізу, тека лишається назавжди і їсть пам'ять
    # тому на старті стираю всі такі теки
    for name in os.listdir(screenshots_dir):
        if not name.startswith(".cache_"):
            continue
        folder_path = os.path.join(screenshots_dir, name)
        shutil.rmtree(folder_path, ignore_errors=True)

API_KEY_INSTRUCTIONS_URL = "https://aistudio.google.com/apikey"

# тип ключа лежить в окремому маленькому файлі, щоб не чіпати settings_store
API_TIER_FILENAME = "api_tier.txt"
PICKED_VIDEOS_SUBFOLDER = "picked_videos"


def load_api_tier(user_data_dir):
    # беру тип ключа з файлу. якщо файлу нема, то "free" (з ним менше потоків, безпечніше)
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
    # при виборі відео воно копіюється в picked_videos і саме ніколи не видаляється,
    # тому лишаю тільки ті, що в keep_paths, а решту стираю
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
    # видаляю файл, а якщо не вийшло, не страшно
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
    # це треба робити з юай-потоку, тому через run_on_ui_thread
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
    # кожен віджет спочатку ховаю (opacity 0), а потім по черзі показую
    # з маленькою паузою між ними, тому картки "виринають" одна за одною
    # якщо анімації не подобаються, можна просто не викликати цю ф-цію
    for number, widget in enumerate(widgets):
        widget.opacity = 0
        delay = first_delay + step * number

        def start_fade(dt, target=widget):
            Animation(opacity=1, duration=duration, t="out_quad").start(target)

        Clock.schedule_once(start_fade, delay)


def animate_press(widget):
    Animation.cancel_all(widget, "scale")
    Animation(scale=0.96, duration=0.08, t="out_quad").start(widget)
    # легка вібрація на дотик, вона тут бо animate_press є в on_press
    # кожної кнопки, тож одне місце замість купи викликів
    # тому в кв і в обробниках тапу свій haptic_feedback() на таких кнопках
    # не ставлю, щоб не було подвійної вібрації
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
    # android 13+ (api 33): без POST_NOTIFICATIONS сповіщень нема (сервіс усе одно працює)
    # прошу не при запуску, а коли людина вперше стартує аналіз, тоді зрозуміло навіщо
    if platform != "android":
        return
    try:
        from jnius import autoclass
        if autoclass("android.os.Build$VERSION").SDK_INT < 33:
            return
        from android.permissions import check_permission, request_permissions
        name = "android.permission.POST_NOTIFICATIONS"
        if not check_permission(name):
            request_permissions([name])
    except Exception:
        pass


# ---------------------------------------------------------------------
# свій вибір відео замість плаєр філчузера на андроїді
# плаєр для деяких провайдерів (Файли, гугл драйв) не вміє зробити з
# content:// юарай нормальний шлях і мовчки віддає нан, потім
# os.path.basename(None) і краш. з галереї шлях нормальний, тому там
# працювало
# тому керую інтентом сам і копіюю вміст через контент резолвер у файл
# всередині застосунку, так працює з будь-яким провайдером
# дві точки входу:
# - open_native_video_picker_files() це ACTION_OPEN_DOCUMENT (Файли, драйв)
# - open_native_video_picker_gallery() це ACTION_PICK, одразу галерея
# результат вертається в один обробник _on_activity_result,
# розрізняю по реквест коду
# ---------------------------------------------------------------------
_video_pick_callback = None
REQUEST_CODE_PICK_VIDEO_FILES = 0x4A11
REQUEST_CODE_PICK_VIDEO_GALLERY = 0x4A12


def register_video_picker_listener():
    # реєструю обробник результату інтента, викликати один раз на старті
    if platform != "android":
        return
    try:
        from android import activity
        activity.bind(on_activity_result=_on_activity_result)
    except Exception:
        pass


def _on_activity_result(request_code, result_code, intent):
    global _video_pick_callback
    if request_code not in (REQUEST_CODE_PICK_VIDEO_FILES, REQUEST_CODE_PICK_VIDEO_GALLERY):
        return

    callback = _video_pick_callback
    _video_pick_callback = None
    if callback is None:
        return

    RESULT_OK = -1
    if result_code != RESULT_OK or intent is None:
        Clock.schedule_once(lambda dt: callback(None))
        return

    try:
        uri = intent.getData()
    except Exception:
        uri = None

    if uri is None:
        Clock.schedule_once(lambda dt: callback(None))
        return

    # копіювання велике відео може бути довгим, тому в потоці, щоб не вис інтерфейс
    threading.Thread(target=_copy_uri_to_local_file, args=(uri, callback), daemon=True).start()


def _query_display_name(resolver, uri):
    try:
        from jnius import autoclass
        OpenableColumns = autoclass("android.provider.OpenableColumns")
        cursor = resolver.query(uri, None, None, None, None)
        if cursor is None:
            return None
        try:
            if cursor.moveToFirst():
                index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if index >= 0:
                    name = cursor.getString(index)
                    if name:
                        return name
        finally:
            cursor.close()
    except Exception:
        pass
    return None


def _copy_uri_to_local_file(uri, callback):
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        activity_obj = PythonActivity.mActivity
        resolver = activity_obj.getContentResolver()

        input_stream = resolver.openInputStream(uri)
        if input_stream is None:
            Clock.schedule_once(lambda dt: callback(None))
            return

        app = App.get_running_app()
        cache_dir = os.path.join(app.user_data_dir, "picked_videos")
        os.makedirs(cache_dir, exist_ok=True)

        display_name = _query_display_name(resolver, uri) or f"video_{int(time.time())}.mp4"
        dest_path = os.path.join(cache_dir, display_name)

        with open(dest_path, "wb") as out_file:
            java_buffer = bytearray(65536)
            while True:
                read_count = input_stream.read(java_buffer)
                if read_count == -1:
                    break
                out_file.write(bytes(java_buffer[:read_count]))
        input_stream.close()

        Clock.schedule_once(lambda dt: callback(dest_path))
    except Exception as e:
        print("Помилка копіювання обраного файлу:", e)
        Clock.schedule_once(lambda dt: callback(None))


def _open_android_intent(action, request_code, mime_type, callback, data_uri_builder=None):
    global _video_pick_callback
    _video_pick_callback = callback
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
        _video_pick_callback = None
        callback(None)


def open_native_video_picker_files(callback):
    # загальний системний пікер (Файли, драйв і т.д.), на компі плаєр
    if platform != "android":
        try:
            from plyer import filechooser
            filechooser.open_file(
                on_selection=lambda sel: callback(sel[0] if sel else None),
                filters=[["Video", "*.mp4", "*.avi", "*.mov", "*.mkv"]],
            )
        except Exception:
            callback(None)
        return

    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    _open_android_intent(Intent.ACTION_OPEN_DOCUMENT, REQUEST_CODE_PICK_VIDEO_FILES, "video/*", callback)


def open_native_video_picker_gallery(callback):
    # ACTION_PICK на медіастор, одразу відкриває галерею без вибору провайдера
    if platform != "android":
        # на компі галереї нема, той самий діалог що й для файлів
        open_native_video_picker_files(callback)
        return

    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    MediaStore = autoclass("android.provider.MediaStore$Video$Media")

    def build_uri():
        return MediaStore.EXTERNAL_CONTENT_URI

    _open_android_intent(Intent.ACTION_PICK, REQUEST_CODE_PICK_VIDEO_GALLERY, "video/*", callback, build_uri)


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

        density = activity.getResources().getDisplayMetrics().density
        return top / density, bottom / density, left / density, right / density
    except Exception:
        return 0, 0, 0, 0


def haptic_feedback(amplitude=None, duration_ms=15):
    # ф-ція вібрації, не забути її
    # плаєр вібратор керує тільки часом, а різниця 0.03с і 0.08с не відчутна,
    # тому повзунок "не працював"
    # тут беру андроїд вібратор напряму через пайджніус і на андроїд 8+ (ейпіай 26)
    # ставлю справжню амплітуду через VibrationEffect.createOneShot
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


class ConfirmModal(ModalView):
    # модалка підтвердження "Так / Ні", виїжджає знизу як MenuModal
    # on_confirm викликаю тільки після "Так" і вже після dismiss,
    # щоб дві модалки не закривались одночасно
    # message_color і yes_color читає кв (ConfirmModal), без них вікно падало при відкритті
    # порожній список = звичайні кольори з палітри
    # warning=True робить текст і кнопку "Так" жовтими, для питань "на свій ризик"
    message_text = StringProperty("")
    message_color = ListProperty([])
    yes_color = ListProperty([])

    def __init__(self, message_text="", on_confirm=None, warning=False, **kwargs):
        super().__init__(**kwargs)
        self.message_text = message_text
        self._on_confirm = on_confirm
        if warning:
            self.message_color = [1, 0.85, 0.25, 1]
            self.yes_color = [0.93, 0.68, 0.1, 1]

    def on_open(self):
        target_y = self.y
        self.y = -self.height
        Animation(y=target_y, duration=0.22, t="out_cubic").start(self)

    def confirm(self):
        callback = self._on_confirm
        self.dismiss()
        if callback:
            callback()


class ModeInfoModal(ModalView):
    # вікно з кнопки ⓘ біля "Тип аналізу": пояснює "Швидкий" і "Детально"
    # текст і кнопка "Зрозуміло" в кв, тут тільки виїзд знизу

    def on_open(self):
        target_y = self.y
        self.y = -self.height
        Animation(y=target_y, duration=0.22, t="out_cubic").start(self)


class VibrationSlider(Widget):
    # свій повзунок сили вібрації замість стандартного слайдера ківі
    # у стандартного трек і кружок це текстури з атласу, їх не перефарбуєш,
    # доріжка не по центру, а в світлій темі все губилось на білому
    # тут усе малюю сам на канвасі, тому однаково в обох темах
    min = NumericProperty(0.0)
    max = NumericProperty(1.0)
    value = NumericProperty(0.0)
    thumb_radius = NumericProperty(dp(11))
    track_height = NumericProperty(dp(4))

    # X центру кружка, рахується в _update_thumb_x і йде в кв для малювання
    # окрема властивість, бо виклик методу в кв-виразі не дає автопідписки на перемальовку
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
        # пустий, справжня логіка (збереження + тестова вібрація) підвішується з кв
        pass


class DetailLevelSlider(VibrationSlider):
    # повзунок рівнів "Детально", 4 позиції (0..3)
    # вільні тільки перші allowed_count (слабкий і середній),
    # решта два (високий і максимальний) заблоковані на телефоні
    # малює його правило VibrationSlider в кв, плюс точки-зупинки в правилі DetailLevelSlider
    #
    # поки палець рухається, кружок їде за ним, але далі останнього вільного рівня не пускаю
    # коли палець відпустив: кружок плавно доїжджає до найближчого рівня,
    # а якщо відпустили в заблокованій зоні, кружок "трясеться" і вертається,
    # і шлеться подія on_locked_tap (вікно показує плашку про десктоп)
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
        # плавно доїжджаю до рівня, подію шлю тільки якщо рівень справді змінився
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
    # шлю подію on_pick (головний екран сам вирішує що робити)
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
        # якщо підсвітки ще не було, вона з'являється одразу на місці,
        # а не їде з іншої половини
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
    # меню: панель зліва на всю висоту, всі пункти як на десктопі
    # (раніше це була нижня шторка, а ще раніше SettingsModal)
    # ширину задає кв (до 320dp, не більше 85% екрана), затемнення дає сам ModalView
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, 1)
        self.pos_hint = {'x': 0, 'y': 0}
        self.background_color = (0, 0, 0, 0)
        # тру поки панель виїжджає назад, у цей час касання ігнорую
        self._closing = False

    def on_open(self):
        # панель виїжджає зліва, а не з'являється миттєво
        self._closing = False
        target_x = self.x
        self.x = -self.width
        Animation(x=target_x, duration=0.22, t="out_cubic").start(self)

    def dismiss(self, *args, **kwargs):
        # закриття теж з анімацією: спершу панель їде вліво, потім справжній dismiss
        # (усі self.dismiss() в кнопках меню працюють без змін)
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
        # свайп вліво закриває меню, але не тоді, коли палець почав рух на повзунку
        # (інакше тягнути повзунок вібрації вліво закривало б меню)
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
            # лише явно горизонтальний рух, щоб не ламати вертикальну прокрутку меню
            if dx < -dp(40) and abs(dx) > 2 * abs(dy):
                touch.ud["menu_swipe"] = False
                self.dismiss()
                return True
        return super().on_touch_move(touch)

    def open_history(self):
        # меню під історією закриваю, щоб "Назад" з історії вів на головний екран
        self.dismiss()
        HistoryModal().open()

    def open_about(self):
        AboutModal().open()

    def use_own_key(self):
        # іду на екран власного ключа
        app = App.get_running_app()
        self.dismiss()
        app.open_own_key_screen()

    def use_builtin_key(self):
        # повернення до вбудованого ключа, свій при цьому видаляється,
        # тому питаю підтвердження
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
        # імпульс довший (150мс) ніж на дотик (15мс), інакше різницю амплітуди
        # на повзунку не відчути і він знову здається неробочим
        haptic_feedback(amplitude=value, duration_ms=150)


class DetailSettingsModal(ModalView):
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
        # ширину (до 600dp) дає кв, шторка по центру, а не на весь планшет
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

    def on_open(self):
        target_y = self.y
        self.y = -self.height
        Animation(y=target_y, duration=0.25, t="out_cubic").start(self)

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
        # сильніша вібрація, бо це "ні", потім показую плашку на 4 секунди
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


class AboutModal(ModalView):
    # міні-стаття "Про застосунок": як користуватись + копірайт
    # розмір і шторка такі ж, як у HistoryModal

    def on_open(self):
        target_y = self.y
        self.y = -self.height
        Animation(y=target_y, duration=0.22, t="out_cubic").start(self)


def save_image_android(image_path):
    # зберігаю картинку в галерею через MediaStore (див. пояснення нижче)
    # раніше було shutil.copy у теку з плаєр сторейджпас, а на андроїд 10+
    # (ейпіай 29+) це скопд сторидж: або не пише взагалі, або файл є, але
    # галерея про нього не знає (медіасканер не запускався)
    # правильно: зареєструвати через ContentResolver.insert(MediaStore.Images.Media)
    # і писати байти в отриманий юарай, так файл потрапляє в галерею
    # і на новому андроїді не треба WRITE_EXTERNAL_STORAGE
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
    # те саме що save_image_android, але пдф це не картинка,
    # тому реєструю в MediaStore.Downloads з типом application/pdf
    # файл лягає в Завантаження/LookBack, видно і у Файлах, і в пдф-рідері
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
        # на старому андроїді даунлоудс у медіасторі нема,
        # пишу прямо в публічну теку (права дає WRITE_EXTERNAL_STORAGE)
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


class LightboxModal(ModalView):
    def __init__(self, image_path, description="", time_str="", video_name="",
                 frame_index=None, **kwargs):
        super().__init__(**kwargs)
        self.image_path = image_path
        self.description = description
        # метадані кадру треба тільки для пдф-звіту, у галерею вони не йдуть
        # time_str необов'язковий, без нього ховаю кнопку пдф
        self.time_str = time_str
        self.video_name = video_name
        self.frame_index = frame_index
        self.size_hint = (1, 1)
        self.background_color = (0, 0, 0, 0.9)

        app = App.get_running_app()

        # кнопки напряму в модалвью з pos_hint "злітали" в центр, бо контейнер
        # модалвью не завжди тримає pos_hint як флоутлейаут
        # тому беру явний флоутлейаут, а позицію кнопок рахую руками через
        # self.pos (з урахуванням app.safe_top і app.safe_right)
        root = FloatLayout()

        # auto_bring_to_front у скаттера за замовчуванням тру, і він при
        # кожному дотику (навіть першому зумі) стає поверх усіх, тому "з'їдав"
        # тапи по кнопках Закрити/Зберегти
        # вимикаю, щоб кнопки завжди клікались
        scatter = ScatterLayout(do_rotation=False, auto_bring_to_front=False, size_hint=(1, 1))
        img = AsyncImage(source=image_path, fit_mode="contain", size_hint=(1, 1))
        scatter.add_widget(img)
        root.add_widget(scatter)

        # капсула: напівпрозора темна підкладка під кнопки, бо без неї на
        # світлому фото кнопки губились
        # кнопка пдф має сенс тільки якщо є час кадру, тому ширина капсули
        # рахується: з пдф ширша, без нього як раніше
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

        # підпис з описом від джеміні знизу, для перегляду з історії
        # та сама капсула, що й зверху, бо на світлому фото текст губиться
        # якщо опису нема, блок не показую
        self._description_label = Label(
            text=description, opacity=1 if description else 0,
            size_hint=(0.86, None), size=(0, dp(48)),
            color=(1, 1, 1, 1), font_size="14sp",
            halign="center", valign="middle",
            pos_hint={'center_x': 0.5, 'y': 0.035},
        )
        # ширину тексту беру від ширини блоку, а висоту блоку від тексту,
        # бо раніше було завжди 48dp і довгий опис вилазив за капсулу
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
        # app.safe_top і app.safe_right вже в одиницях dp (див. get_safe_insets),
        # їх додаю напряму, без другого dp(), бо через подвійний dp()
        # капсула з'їжджала з правого верхнього кута
        safe_top = app.safe_top if app else 0
        safe_right = app.safe_right if app else 0
        margin = dp(12)
        margin_top = dp(20)
        self.top_bar.pos = (
            Window.width - self.top_bar.width - margin - safe_right,
            Window.height - self.top_bar.height - margin_top - safe_top,
        )
        self._feedback_label.pos = (
            (Window.width - self._feedback_label.width) / 2,
            Window.height - self.top_bar.height - margin_top - margin * 2,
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
            # пдф спочатку пишу в свою теку (там точно є права),
            # а потім переношу в публічне місце, як зі скріншотами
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


class HistoryDayHeader(Label):
    # заголовок дня в списку сесій ("Сьогодні", "Вчора", "5 грудня 2026")
    pass


class SessionCard(ButtonBehavior, BoxLayout):
    # картка одного аналізу: зліва мініатюра першого кадру, справа запит,
    # під ним "дата час · N кадрів" і назва відео
    # що робити на тап вирішує HistoryModal._on_row_tap(), картка просто кидає on_release
    scale = NumericProperty(1.0)
    record_id = StringProperty("")
    prompt_text = StringProperty("")
    info_text = StringProperty("")
    video_text = StringProperty("")
    thumb_source = StringProperty("")
    is_selected = BooleanProperty(False)
    selection_mode = BooleanProperty(False)


class FrameRow(ButtonBehavior, BoxLayout):
    # рядок кадру всередині сесії: мініатюра, час і опис до 2 рядків
    scale = NumericProperty(1.0)
    record_id = StringProperty("")
    time_text = StringProperty("")
    description_text = StringProperty("")
    thumb_source = StringProperty("")
    is_selected = BooleanProperty(False)
    selection_mode = BooleanProperty(False)


# скільки рядків історії додаю за один кадр екрана, щоб сесія на 100+ кадрів
# не вішала інтерфейс
ROWS_PER_PORTION = 12


class HistoryModal(ModalView):
    # історія по сесіях, читає screenshots/<id_сесії>/meta.json (див. history_store.py)
    #
    # дві розкладки (прапорець wide дає кв за розміром вікна):
    # - вузька (телефон): на весь екран, один список. Спершу картки сесій, згруповані
    #   по днях, тап відкриває сесію (in_session=True), всередині кадри,
    #   "Назад" повертає до сесій
    # - широка (планшет): зліва сесії, справа кадри вибраної сесії (current_session).
    #   in_session тут завжди фолс, а права колонка має свій режим вибору (frame_*)
    #
    # рядки не перебудовую на кожен тап по чекбоксу, тільки міняю is_selected
    # у потрібного рядка, тому прокрутка не стрибає
    # рядки додаю порціями, мініатюри роблю у фоновому потоці
    # лічильники _primary_gen і _frames_gen ростуть при кожному перемальовуванні
    # і при закритті, тому старі фонові результати просто ігнорую *щоб не забути*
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

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # records це те, що зараз у головному списку: сесії або кадри відкритої сесії
        self.records = []
        self.selected_ids = set()
        # відкрита сесія (у широкій розкладці це та, що показана справа)
        self.current_session = None
        self.frame_records = []
        self.frame_selected_ids = set()
        self.screenshots_dir = ""
        # id запису -> віджет рядка, щоб міняти виділення без перебудови
        self._primary_rows = {}
        self._frame_rows = {}
        self._primary_gen = 0
        self._frames_gen = 0
        # (id_сесії, файл кадру) -> шлях мініатюри, яку вже бачив на диску
        self._thumbs = {}
        # on_wide спрацьовує ще під час застосування кв, до цього рядка
        self._ready = True

    def on_open(self):
        self._reload()

    def on_dismiss(self):
        Clock.unschedule(self._clear_export_status)
        # вікно закрили: фонові мініатюри і порції рядків далі не потрібні
        self._primary_gen += 1
        self._frames_gen += 1

    def on_wide(self, instance, value):
        # розкладка змінилась (поворот екрана): починаю з чистого стану
        if not getattr(self, "_ready", False):
            return
        self.in_session = False
        self.current_session = None
        self.selection_mode = False
        self.selected_ids = set()
        self.frame_selection_mode = False
        self.frame_selected_ids = set()
        self._reload()

    def _handle_keyboard(self, window, key, *largs):
        # системна кнопка "Назад" на андроїді (27):
        # спершу знімає режим вибору, потім виходить із сесії до списку,
        # і тільки потім закриває історію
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
        # кнопка "Назад" у шапці: у сесії назад до списку, у списку закриваю історію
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
        # головний список показує кадри тільки у вузькій розкладці всередині сесії
        return (not self.wide) and self.in_session

    def _frames_word(self, count):
        app = App.get_running_app()
        return frames_text(count, app.language)

    def _session_cover(self, session):
        # обкладинка сесії це її перший кадр за часом
        frames = self._sorted_frames(session)
        if not frames:
            return ""
        return frames[0].get("filename", "")

    def _known_thumb(self, session_id, filename):
        # шлях мініатюри, якщо вона вже є на диску (тільки перевірка файлу, без пілоу)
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
        # 64 символи це приблизно 2 рядки картки, тоді "…" видно в кінці
        if prompt:
            return self._short(prompt, 64), info, self._short(video, 40)
        # запиту нема: замість нього назва відео, а нижній рядок порожній
        return self._short(video, 64) or "—", info, ""

    def _group_sessions(self, sessions):
        # сесії вже від нових до старих, вставляю заголовок перед кожним новим днем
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

        # відкриту сесію могли видалити, беру свіжу копію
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

        # текст для порожнього списку: порожня сесія і порожня історія це різні речі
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
        # у широкій розкладці підсвічую сесію, яка відкрита справа
        if self.wide and self.current_session is not None:
            return record_id == self.current_session["id"]
        return False

    def _sync_rows(self, target):
        # оновлюю тільки вигляд готових рядків, без перебудови списку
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
        # перша порція одразу (щоб не блимало), решта по кадру екрана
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
                Clock.schedule_once(add_portion, 0)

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
        # збираю кадри без мініатюри і роблю їх в окремому потоці
        # (старі сесії, створені до мініатюр, отримують їх тут при першому відкритті)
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
            # вікно закрили або відкрили іншу сесію: далі не роблю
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
        # у кеш кладу завжди, а рядок оновлюю тільки якщо він ще з того самого списку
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
        # перемикаю один рядок і міняю тільки його вигляд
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
            # вібрацію тут не роблю, бо рядок уже вібрує через animate_press
            self._toggle_selected("primary", record["id"])
            return

        if self._primary_shows_frames():
            self._open_frame(record)
            return

        # тап по сесії
        if self.wide:
            # справа покажу її кадри, лівий список не перебудовую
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
        self._reload()
        self._scroll_to_top()

    def _on_frame_tap(self, record):
        # тап по кадру в правій колонці (тільки широка розкладка)
        if self.frame_selection_mode:
            self._toggle_selected("frames", record["id"])
            return
        self._open_frame(record)

    def go_back(self):
        # з відкритої сесії назад до списку сесій (вузька розкладка)
        self.in_session = False
        self.current_session = None
        self.selection_mode = False
        self.selected_ids = set()
        self._reload()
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
        # тут вібрація лишається, бо чекбокс "все" не проходить через animate_press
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
        # вібрацію не ставлю: кнопка "Видалити" вже вібрує через animate_press

        # кнопка "Видалити" це і вхід у режим вибору, і підтвердження,
        # залежить від стану
        if not self.selection_mode:
            if not self.records:
                return
            self.selection_mode = True
            self._sync_rows("primary")
            self._refresh_flags()
            return

        if not self.selected_ids:
            # режим вибору, але нічого не позначено, це "скасувати вибір",
            # а не "видалити нуль"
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
            # якщо видалили всі кадри, history_store прибирає і саму сесію,
            # тоді _reload сам поверне до списку сесій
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
        # "PDF сесії": один пдф, по сторінці на кадр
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
            # пдф спочатку пишу в свою теку (там точно є права),
            # а потім переношу в публічне місце, як у LightboxModal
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
    # раніше це був екран першого запуску, тепер ключ вшитий, а цей екран для тих,
    # хто хоче свій
    # can_go_back=False тільки якщо ключа нема зовсім (ні вшитого, ні свого),
    # тоді повертатись нікуди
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

        # запит у мережу тільки в потоці, щоб інтерфейс не вис на секунди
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
    # у списку тільки час, компактний чіп фіксованої висоти
    # опис від ШІ у панелі справа (description_label), там "{час} — {опис}"
    # раніше опис був прямо в списку, але колонка вузька (~40% екрана)
    # і текст ліз по одній літері в рядок
    is_selected = BooleanProperty(False)
    scale = NumericProperty(1.0)
    time_text = StringProperty("")


class ThemeChipButton(Button):
    is_selected = BooleanProperty(False)
    scale = NumericProperty(1.0)


class GhostButton(Button):
    scale = NumericProperty(1.0)
    # accent_color раніше не був property, а тільки кв-атрибутом, і ківі
    # іноді читав його раніше за кв-правило, діставав нан і падав на старті
    # з тайперрор у Color.rgba, тому оголосив явно з нормальним дефолтом
    accent_color = ListProperty([0, 0, 0, 0])


class AccentButton(Button):
    scale = NumericProperty(1.0)
    # danger=True робить кнопку червоною ("Зупинити")
    danger = BooleanProperty(False)
    # highlight=True дає обводку, що пульсує (кнопка "Обрати відео", поки відео нема)
    highlight = BooleanProperty(False)
    # 0..1, фаза пульсу, її крутить on_highlight
    pulse = NumericProperty(0)
    # inactive=True робить кнопку сірою, але тап усе одно працює
    # (disabled не ставлю, бо тап без відео має трусити кнопку "Обрати відео")
    inactive = BooleanProperty(False)
    # зсув кнопки по x, для трясіння
    shake_x = NumericProperty(0)

    def on_highlight(self, instance, value):
        # ківі викликає сам, коли міняється highlight
        # вмикаю або гашу пульс обводки
        Animation.cancel_all(self, "pulse")
        self.pulse = 0
        if value:
            pulse_anim = Animation(pulse=1, duration=0.8, t="in_out_quad")
            pulse_anim += Animation(pulse=0, duration=0.8, t="in_out_quad")
            pulse_anim.repeat = True
            pulse_anim.start(self)


class CloseButton(Button):
    # кнопка закриття лайтбокса
    # хрестик "✕" текстом на деяких андроїд шрифтах рендериться як тофу-прямокутник,
    # тому малюю його двома лініями в канвасі кв-правила, шрифт не потрібен
    scale = NumericProperty(1.0)


class InfoButton(Button):
    # кругла кнопка "i" біля "Тип аналізу", відкриває ModeInfoModal
    # малюю як CloseButton, щоб не залежати від символу "ℹ" у шрифті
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

    # 0..1, наскільки видно галочку біля імені файлу (плавно їде при зміні відео)
    check_reveal = NumericProperty(0)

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
    # плавно доганяє analysis_progress через Animation, тому смужка і цифри
    # течуть, а не стрибають по чекпоінтах
    displayed_progress = NumericProperty(0)

    # лічильник "поколінь" аналізу, *щоб не забути*
    # кожен start_analysis() додає 1 і запам'ятовує своє число
    # потік нарізки/джеміні миттєво не зупинити без переписування
    # video_tools.py і gemini_tools.py, але якщо номер потоку вже не збігається
    # з поточним (натиснув "Очистити все"), результат ігнорується
    # для користувача це як скасування
    _analysis_generation = 0

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.video_path = None
        self.results = []
        self.current_screenshot_index = None
        # екран ініціалізую один раз, див. on_pre_enter
        self._initialized = False
        # вид останнього статусу, щоб плавно гасити текст тільки коли змінився вид
        self._last_status_key = None

    def on_analysis_progress(self, instance, value):
        # ківі викликає сам при зміні analysis_progress
        # замість стрибка плавно анімую displayed_progress до нового значення
        # скидання в 0 (скасування, помилка, "Очистити все") єдиний виняток:
        # там піл ховається одразу, без повільного "здування" смужки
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
        # раніше тут скидалось відео і режим при кожному вході на екран,
        # а тепер після екрана власного ключа це б все стирало
        # тому ініціалізую тільки перший раз, *щоб не забути*
        if self._initialized:
            return
        self._initialized = True

        settings = settings_store.load_settings()
        self.remember_detail = bool(settings.get("remember_detail", False))
        self.detail_level_index = self._saved_detail_level()

        self.refresh_dynamic_texts()

        # аналіз міг іти в сервісі, поки апки не було: підхоплюю його стан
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
    # зона вузька (24dp), а рух має бути явно горизонтальним, щоб не ламати
    # прокрутку і нажимання на головному екрані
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
        # якщо вид той самий (міняються тільки цифри), текст міняю одразу,
        # щоб не блимало, а якщо вид інший, текст плавно гасне і з'являється новий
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
        # усі зміни відео йдуть тільки через неї: has_video керує підсвіткою кнопки,
        # сірою кнопкою аналізу і виглядом надпису (це все в кв)
        self.video_path = path
        self.has_video = bool(path)
        self._update_file_label()
        # галочка виринає, коли відео обрано, і ховається, коли ні
        Animation.cancel_all(self, "check_reveal")
        Animation(check_reveal=1.0 if path else 0.0, duration=0.25, t="out_cubic").start(self)
        self._refresh_preview(path)

    def _update_file_label(self):
        # текст надпису біля кнопки: ім'я файлу або підказка
        app = App.get_running_app()
        if self.video_path:
            self.ids.file_label.text = os.path.basename(self.video_path)
        else:
            self.ids.file_label.text = app.t("no_file_selected")

    def _refresh_preview(self, path):
        # ф-ція прев'ю обраного відео, не забути її
        # кадр з початку відео роблю в потоці, щоб інтерфейс не вис
        # токен росте при кожній зміні відео, тому пізній результат від старого відео ігнорую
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
        # це біжить у потоці, тому інтерфейс тут не чіпаю
        try:
            ok = save_video_preview(video_path, save_path)
        except Exception as error:
            print("Не вдалось зробити прев'ю:", error)
            ok = False
        Clock.schedule_once(lambda dt: self._on_preview_ready(save_path, ok, token))

    def _on_preview_ready(self, save_path, ok, token):
        if token != self._preview_token or not ok:
            # відео вже інше або кадр не вийшов, файл (якщо є) не потрібен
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
        # під час аналізу нове відео не беру, бо старе ще читається
        if self.is_running:
            return
        self._start_video_loading("gallery_btn_text")
        open_native_video_picker_gallery(self._on_video_selected)

    def _start_video_loading(self, active_btn_property):
        # блокую кнопки вибору і пишу "Завантаження..." на натиснутій,
        # поки копіюється файл (для великих відео довго)
        app = App.get_running_app()
        self.ids.choose_gallery_btn.disabled = True
        self.show_status("")
        setattr(self, active_btn_property, app.t("loading_video"))

    def _on_video_selected(self, path):
        # викликається і з нативного пікера (андроїд), і з плаєра (тест на компі),
        # в обох випадках з головного потоку
        # path може бути нан (скасував або провайдер не віддав дані),
        # на цьому раніше падало os.path.basename(None), тепер просто повідомлення
        Clock.schedule_once(lambda dt: self._apply_video_selection(path))

    def _apply_video_selection(self, path):
        app = App.get_running_app()

        self.ids.choose_gallery_btn.disabled = False
        self._reset_choose_buttons_text()

        if not path or not os.path.exists(path):
            self.show_status(app.t("status_video_open_failed"), key="status_video_open_failed")
            return

        # довжину беру з заголовка файлу, це швидко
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
        # поки йде аналіз, екран не гасне (інакше телефон засне і аналіз зупиниться)
        set_keep_screen_on(value and not analysis_service.RUNS_IN_SERVICE)

    def _accept_video(self, path):
        self._set_video_path(path)
        self.show_status("")
        # старі копії відео більше не потрібні, лишається тільки це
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
        # (і при наборі, і при вставці: вставка обрізається до вільного місця)
        room = MAX_CHARS_IN_PROMPT - len(self.ids.prompt_input.text)
        if room <= 0:
            return ""
        return substring[:room]

    def update_word_count(self, text):
        app = App.get_running_app()
        count = len(text)
        self.ids.word_count_label.text = app.t("word_count", count=count, max=MAX_CHARS_IN_PROMPT)
        over_limit = app.palette["danger"]
        muted = app.palette["text_muted"]
        self.ids.word_count_label.color = over_limit if count > MAX_CHARS_IN_PROMPT else muted

    def clear_all(self):
        app = App.get_running_app()

        # якщо зараз іде нарізка або запит до джеміні, збільшую покоління
        # потік допрацює у себе, але коли спробує оновити статус чи показати
        # результат, перевірка покоління його відхилить
        # тому "Очистити все" працює ще й як "Скасувати"
        was_running = self.is_running
        self._analysis_generation += 1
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
        # збільшую покоління, тоді нарізка і запити самі зупиняться (is_cancelled)
        app = App.get_running_app()
        self._analysis_generation += 1
        self._stop_job()
        self.is_running = False
        self.analysis_progress = 0
        self.show_status(app.t("status_cancelled"), key="status_cancelled")

    def start_analysis(self, skip_network_check=False):
        app = App.get_running_app()

        # відео лишається обраним після аналізу, тому для повторного аналізу
        # його не треба вантажити знову
        # але файл міг зникнути (наприклад після перезапуску апки копії чистяться),
        # тоді кажу обрати його знову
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

        # довший за ліміт запит не обрізаю мовчки: аналіз не стартує, показую попередження
        if len(prompt_text) > MAX_CHARS_IN_PROMPT:
            self.show_status(
                app.t("status_prompt_too_long", max=MAX_CHARS_IN_PROMPT),
                key="status_prompt_too_long",
            )
            return

        # мобільна мережа: кадрів іде багато, питаю підтвердження (один раз на запуск)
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

        # для вбудованого ключа тип завжди "free" (він мій, безкоштовний),
        # вибраний тип враховую тільки якщо користувач поставив свій ключ
        api_tier = app.api_tier if app.using_custom_key else "free"

        self.is_running = True
        self.show_status(app.t("status_cutting_frames"), key="status_cutting_frames")
        self.analysis_progress = 5

        # старий звіт стираю одразу, щоб не плутати зі свіжим
        self.has_report = False
        self.results = []
        self.current_screenshot_index = None
        self.ids.report_list.clear_widgets()
        self.ids.description_label.text = ""
        self.ids.screenshot_image.source = ""
        self.ids.screenshot_image.opacity = 0

        generation = self._analysis_generation
        # аналіз іде в foreground-сервісі (service.py), а не в потоці апки:
        # згорнули апку чи вимкнули екран, аналіз живе далі
        self._launch_job(prompt_text, app.loc.language, generation, self.video_path,
                         max_frames, thinking_level, media_resolution, api_tier)

    # ------------------------------------------------------------------
    # фоновий аналіз: роботу робить foreground-сервіс (service.py),
    # тут тільки запуск, скасування і показ стану з status.json за таймером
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
        # старий процес сервісу після зупинки гине не миттєво, а повторний старт у цей
        # момент p4a мовчки ігнорує ("service exists, do not start again")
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
        request_notification_permission()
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
        # (процес вбиваю, бо запит до джеміні може висіти до 2 хвилин)
        self._end_polling()
        job_dir = self._job_dir()
        old_id = (analysis_service.read_job(job_dir) or {}).get("job_id")
        analysis_service.request_cancel(job_dir)
        analysis_service.stop_service()
        self._service_busy_until = time.time() + analysis_service.RESTART_GUARD_SEC

        def cleanup(dt):
            # якщо за цей час уже стартував новий аналіз, його теку не чіпаю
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
            self._job_done(generation)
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

    def _job_done(self, generation):
        app = App.get_running_app()
        job_dir = self._job_dir()
        result = analysis_service.read_result(job_dir)
        if not result:
            self._on_pipeline_error(app.t("status_error", error="result missing"), generation)
            return
        self._show_results(
            result.get("results") or [], result.get("prompt_text") or "", generation,
            int(result.get("failed_batches") or 0), bool(result.get("quota_hit")),
        )
        analysis_service.clear_job(job_dir)

    def _job_failed(self, error, generation):
        if self._is_cancelled(generation):
            return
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
        # чекпойнт є: пропоную продовжити з місця зупинки, а не з нуля
        if analysis_service.can_resume(self._job_dir()):
            ConfirmModal(
                message_text=analysis_service.ui_text("resume_question", language),
                on_confirm=self._resume_job, warning=True,
            ).open()

    def _resume_job(self):
        app = App.get_running_app()
        job_dir = self._job_dir()
        # скільки ще почекати, поки старий процес сервісу точно помре (до prepare_resume,
        # бо він перезаписує status.json разом із finished_at)
        wait = analysis_service.RESTART_GUARD_SEC - analysis_service.seconds_since_finished(job_dir)
        if not analysis_service.prepare_resume(job_dir):
            return
        generation = self._analysis_generation
        self.is_running = True
        self.show_status(app.t("status_cutting_frames"), key="status_cutting_frames")
        self.analysis_progress = 5
        request_notification_permission()
        self._begin_polling(generation)
        self._start_service_later(job_dir, generation, extra_delay=max(0.0, wait))

    def _reattach_job(self):
        # апку відкрили знову, а сервіс міг далі працювати або вже закінчити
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
            self._job_done(generation)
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

    def _show_results(self, results, prompt_text, generation, failed_batches=0, quota_hit=False):
        if self._is_cancelled(generation):
            return

        app = App.get_running_app()

        haptic_feedback_report_ready()

        # звіт є (навіть якщо "нічого не знайдено"), підказку ховаю
        self.has_report = True

        # відео після аналізу НЕ скидаю: воно лишається обраним, щоб можна було
        # запустити аналіз ще раз з іншим запитом без повторного вибору файлу,
        # *щоб не забути* (раніше тут стиралась копія і скидався video_path)

        self.is_running = False

        if quota_hit:
            # добовий ліміт, кажу саме про нього, а не просто "пачки не пройшли"
            status_key = "status_done_quota"
            status_text = app.t(status_key, count=len(results))
        elif failed_batches:
            # частина пачок не пройшла, кажу про це чесно
            status_key = "status_done_partial"
            status_text = app.t(status_key, count=len(results), failed=failed_batches)
        else:
            status_key = "status_done"
            status_text = app.t(status_key, count=len(results))
        self.show_status(status_text, key=status_key)

        self.results = results

        # коротка пауза на 100%, щоб встиг побачити, потім піл ховається
        # інакше прогрес завис би на 100% назавжди
        # перевіряю покоління і is_running, бо якщо за 0.6с запустили новий аналіз,
        # то не можна обнулити його прогрес, щоб не забути цю гонку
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
            # без text_size лейбл не переносить рядки, і в вузькій лівій колонці
            # довгий текст вилазив за скролвью
            # text_size вішаю на ширину колонки, а висоту на texture_size,
            # щоб блок сам розтягувався під кількість рядків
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
            # повний опис від ШІ показується справа після вибору (description_label)
            btn = ReportItemButton(
                time_text=result["time_str"],
                size_hint_y=None,
                height=dp(44),
            )
            btn.bind(on_release=lambda instance, i=index: self.show_result(i))
            self.ids.report_list.add_widget(btn)
            result_buttons.append(btn)

        self.show_result(0)

        # чіпи виринають по черзі, але тільки перші 12, щоб довгий список
        # не з'являвся занадто довго
        fade_in_widgets(result_buttons[:12], first_delay=0.05, step=0.05, duration=0.22)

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
        # current_screenshot_index ставиться в show_result() при виборі пункту,
        # тому тут він завжди той кадр, по якому клікнули
        # індекс може бути нан, тому перевіряю його окремо, інакше results[None] падає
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
    # сила вібрації (амплітуда 0..1), раніше звалось "vibration" і було
    # тривалістю в секундах
    vibration_strength = NumericProperty(0.6)
    vibration_enabled = BooleanProperty(True)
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

    # тру якщо мову обрав сам користувач (кнопки UA/EN в меню)
    # поки фолс, кожен запуск беру мову телефона: українська система дає UA, інша дає EN
    language_manual = False

    def build(self):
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
        self.api_tier = load_api_tier(self.user_data_dir)
        self.using_custom_key = config.is_using_custom_key()
        self.palette = theme.resolve(self.theme_name)
        Window.clearcolor = self.palette["bg"]

        migrate_legacy_screenshots(self)
        # чищу кеш кадрів, який лишився, якщо апку вбили посеред аналізу
        cleanup_cache_folders(get_screenshots_dir(self))
        # копії відео з минулого запуску не потрібні, крім відео аналізу,
        # який іде в сервісі або може бути продовжений
        cleanup_picked_videos(
            self, analysis_service.videos_to_keep(analysis_service.job_dir_for(self.user_data_dir)))
        clear_preview_folder(self)

        Window.bind(size=self._on_window_size)
        self._on_window_size(Window, Window.size)
        Clock.schedule_once(self._update_safe_insets, 0.3)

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
        # захист від подвійного відкриття (кнопка + свайп від краю одночасно)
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
        # після цього апка як щойно встановлена, показую привітання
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

        # скидаю стан апки до заводського (в файл вже нічого не пишу,
        # бо щойно його видалив)
        self.api_tier = "free"
        self.vibration_strength = 0.6
        self.vibration_enabled = True
        self.theme_name = "auto"
        self.palette = theme.resolve("auto")
        Window.clearcolor = self.palette["bg"]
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
        # тап по UA / EN в меню, з цього моменту мова ручна і мову телефона не слухаю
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

    def _persist_settings(self):
        # ф-ція збереження налаштувань, не забути її
        # зберігаю тему, мову, силу вібрації і вібрацію вкл/викл
        # мову пишу тільки якщо її обрав сам користувач, інакше None,
        # щоб далі слідувати мові телефона
        # save_settings() тепер зливає дані зі старим файлом, тому
        # welcome_shown і рівень "Детально" не губляться
        settings_store.save_settings({
            "theme": self.theme_name,
            "language": self.language if self.language_manual else None,
            "vibration": self.vibration_strength,
            "vibration_enabled": self.vibration_enabled,
        })

    def t(self, key, **kwargs):
        return self.loc.t(key, **kwargs)

    # скільки разів уже перечитував відступи, поки getRootWindowInsets() повертав None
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

        # на старті getRootWindowInsets() може віддати None, тоді get_safe_insets()
        # повертає нулі і кнопка "Назад" влазить під статус-бар.
        # на андроїді верхній відступ майже ніколи не нульовий, тому нуль = ще не готово,
        # пробую ще раз (до 15 разів з кроком 0.3с)
        if platform == "android" and top == 0 and self._insets_retries < 15:
            self._insets_retries += 1
            Clock.unschedule(self._update_safe_insets)
            Clock.schedule_once(self._update_safe_insets, 0.3)

    def set_theme(self, theme_name):
        self.theme_name = theme_name
        self.palette = theme.resolve(theme_name)
        Window.clearcolor = self.palette["bg"]
        self._persist_settings()

    def _apply_language(self, language):
        # порядок важливий *щоб не забути*: спочатку self.loc (звичайний
        # об'єкт, кв не перемальовує), і тільки потім self.language (property,
        # її зміна змушує кв перечитати app.t(...) по всьому екрану)
        # якщо навпаки, кв читає тексти ще зі старої мови, і підсвітка кнопки
        # стрибає на нову мову, а тексти лишаються старі, це був баг "інверсії" UA/EN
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
        # ківі викликає при закритті апки, зупиняю аналіз, щоб телефон не грівся
        # потоки джеміні не демонічні, тому пайтон чекав би запит до 120 с
        # якщо аналіз ще йшов, даю 3 с на нормальне закриття, потім вбиваю процес
        # таймер демонічний, тож якщо апка закриється сама, він просто зникне
        was_running = False
        try:
            main_screen = self.root.get_screen("main")
            was_running = main_screen.is_running
            main_screen._analysis_generation += 1
        except Exception:
            pass

        if was_running and not analysis_service.RUNS_IN_SERVICE:
            # тільки десктоп: там аналіз іде потоком у цьому процесі. на андроїді
            # аналіз живе в окремому процесі сервісу і закриття апки його не зупиняє
            analysis_service.request_cancel(analysis_service.job_dir_for(self.user_data_dir))
            killer = threading.Timer(EXIT_GRACE_SEC, lambda: os._exit(0))
            killer.daemon = True
            killer.start()

if __name__ == "__main__":
    LookBackApp().run()

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com
