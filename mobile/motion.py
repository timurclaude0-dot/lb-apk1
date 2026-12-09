# motion.py, мобільна версія
# чи можна анімувати: якщо в андроїді анімації вимкнені, тут теж вимикаю
# install() робить усі Animation миттєвими, коли анімації вимкнені

from kivy.animation import Animation
from kivy.utils import platform

STATE = {"on": True}

_kivy_animation_init = Animation.__init__


def is_on():
    return STATE["on"]


def read_system_setting():
    # тру якщо в андроїді анімації увімкнені
    # дивлюсь "Масштаб тривалості аніматора", 0 це вимкнено
    if platform != "android":
        return True
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        SettingsGlobal = autoclass("android.provider.Settings$Global")
        resolver = PythonActivity.mActivity.getContentResolver()
        scale = SettingsGlobal.getFloat(resolver, SettingsGlobal.ANIMATOR_DURATION_SCALE, 1.0)
        return scale > 0
    except Exception as error:
        print("Не вдалось прочитати налаштування анімацій:", error)
        return True


def refresh():
    STATE["on"] = read_system_setting()
    return STATE["on"]


def _animation_init(self, **kwargs):
    # анімації вимкнені - тривалість 0, усе стає на місце одразу
    if not STATE["on"]:
        kwargs.pop("d", None)
        kwargs["duration"] = 0
    _kivy_animation_init(self, **kwargs)


def install():
    Animation.__init__ = _animation_init


def delay(seconds):
    # затримка для Clock: без анімацій 0
    if STATE["on"]:
        return seconds
    return 0
