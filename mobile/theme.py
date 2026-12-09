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

# theme.py, мобільна версія
# менеджер теми: авто / світла / темна
# в авто на андроїді беру системну нічну тему (андроїд 10+)
# не вийшло - беру темну

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

from kivy.utils import platform

THEME_AUTO = "auto"
THEME_LIGHT = "light"
THEME_DARK = "dark"

# маски для uiMode з андроїд
UI_MODE_NIGHT_MASK = 0x30
UI_MODE_NIGHT_YES = 0x20

# темна тема - темно-синій
# ключі однакові в обох темах
DARK = {
    # фон екрана
    "bg": (0.055, 0.075, 0.133, 1),
    # картки (файл, запит, тип аналізу, шторки)
    "surface": (0.086, 0.110, 0.188, 1),
    # неактивні кнопки і порожня доріжка прогресу
    "surface_alt": (0.137, 0.169, 0.270, 1),
    # рядки списків (звіт, історія)
    "card": (0.102, 0.129, 0.212, 1),
    # поле вводу в картці, темніше за картку
    "field": (0.055, 0.075, 0.133, 1),
    # тонка лінія-розділювач
    "line": (0.165, 0.200, 0.310, 1),
    "text": (0.910, 0.925, 0.960, 1),
    "text_muted": (0.604, 0.639, 0.737, 1),
    "accent": (0.118, 0.373, 0.682, 1),
    "accent_pressed": (0.090, 0.290, 0.540, 1),
    "danger": (0.850, 0.250, 0.250, 1),
    # бордова кнопка "Налаштування" і текст на ній
    "maroon": (0.478, 0.122, 0.200, 1),
    "maroon_pressed": (0.370, 0.090, 0.160, 1),
    "on_maroon": (0.949, 0.769, 0.804, 1),
    # плашка "недоступно на телефоні"
    "note_bg": (0.165, 0.086, 0.125, 1),
    "note_text": (0.949, 0.769, 0.804, 1),
    # приглушений колір заблокованих підписів
    "locked": (0.604, 0.639, 0.737, 0.45),
    # жовтий для підказок ("Спочатку обери відео")
    "warning": (0.961, 0.725, 0.259, 1),
    # обводка, що пульсує навколо кнопки "Обрати відео"
    "ring": (0.498, 0.753, 1.0, 1),
    "status_bar_light_icons": True,
    # картки в історії і їх рамка (в темній рамки нема)
    "history_card": (0.102, 0.129, 0.212, 1),
    "history_card_border": (0, 0, 0, 0),
    # колір блику по тексту статусу під час аналізу
    "shimmer": (1, 1, 1, 1),
}

# у світлій темі чіпи і картки темніші за bg/surface
LIGHT = {
    "bg": (0.925, 0.935, 0.965, 1),
    "surface": (1, 1, 1, 1),
    "surface_alt": (0.835, 0.860, 0.925, 1),
    "card": (0.905, 0.920, 0.960, 1),
    "field": (0.930, 0.940, 0.970, 1),
    "line": (0.840, 0.865, 0.925, 1),
    "text": (0.070, 0.090, 0.150, 1),
    "text_muted": (0.360, 0.400, 0.500, 1),
    "accent": (0.145, 0.427, 0.741, 1),
    "accent_pressed": (0.090, 0.300, 0.550, 1),
    "danger": (0.750, 0.150, 0.150, 1),
    "maroon": (0.620, 0.160, 0.260, 1),
    "maroon_pressed": (0.500, 0.120, 0.200, 1),
    "on_maroon": (1.0, 0.880, 0.910, 1),
    "note_bg": (0.990, 0.910, 0.930, 1),
    "note_text": (0.550, 0.120, 0.220, 1),
    "locked": (0.360, 0.400, 0.500, 0.45),
    # темно-бурштиновий для підказок
    "warning": (0.690, 0.400, 0.000, 1),
    "ring": (0.145, 0.427, 0.741, 1),
    "status_bar_light_icons": False,
    # білі картки з рамкою
    "history_card": (1, 1, 1, 1),
    "history_card_border": (0.780, 0.810, 0.890, 1),
    "shimmer": (0.145, 0.427, 0.741, 1),
}


def _system_prefers_dark():
    # не андроїд - темна
    if platform != "android":
        return True
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        activity = PythonActivity.mActivity
        config = activity.getResources().getConfiguration()
        night_mode = config.uiMode & UI_MODE_NIGHT_MASK
        return night_mode == UI_MODE_NIGHT_YES
    except Exception:
        return True


def resolve(theme_choice):
    # віддаю словник кольорів для обраної теми
    if theme_choice == THEME_LIGHT:
        return LIGHT
    if theme_choice == THEME_DARK:
        return DARK
    # авто: дивлюсь на системну тему
    if _system_prefers_dark():
        return DARK
    return LIGHT

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com