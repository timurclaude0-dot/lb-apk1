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

# settings_store.py, мобільна версія
# зберігаю налаштування в джейсон-файлі в теці даних застосунку

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import json
import os

from kivy.app import App

SETTINGS_FILENAME = "settings.json"

DEFAULTS = {
    "theme": "auto",
    # мова: None - ще не обирав, тоді беру мову телефона (build() в main.py)
    "language": None,
    # сила вібрації (амплітуда мотора, 0..1)
    # амплітуда через VibrationEffect (андроїд 8+)
    "vibration": 0.6,
    # перемикач вібрації вкл/викл
    "vibration_enabled": True,
    # чи вже показував екран привітання (він тільки один раз)
    "welcome_shown": False,
    # чи запам'ятовувати рівень "Детально" і який саме (0 слабкий, 1 середній)
    "remember_detail": False,
    "detail_level": 0,
    # чи вже показував навчання на головному екрані
    "tutorial_shown": False,
    # підказку про вимкнені сповіщення показую один раз
    "notify_hint_shown": False,
    # перемикач анімацій у меню
    "animations": True,
}


def _get_settings_path():
    app = App.get_running_app()
    base_dir = app.user_data_dir if app else os.getcwd()
    os.makedirs(base_dir, exist_ok=True)
    return os.path.join(base_dir, SETTINGS_FILENAME)


def _read_file():
    # читаю файл як є, без дефолтів, не забути ф-цію
    # якщо файлу нема або він побитий - повертаю пустий словник
    path = _get_settings_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def load_settings():
    merged = dict(DEFAULTS)
    merged.update(_read_file())

    # якщо в файлі якась дивна мова, вважаю що її не обирали
    if merged["language"] not in ("ua", "en"):
        merged["language"] = None

    return merged


def save_settings(settings):
    # ф-ція збереження, не забути її
    # оновлюю старий файл новими значеннями і пишу назад
    data = _read_file()
    data.update(settings)

    path = _get_settings_path()
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as error:
        print("Не вдалось зберегти налаштування:", error)


def delete_settings():
    # для кнопки "Видалити всі дані", файл стирається цілком
    path = _get_settings_path()
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError as error:
        print("Не вдалось видалити налаштування:", error)

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com