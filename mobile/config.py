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

# config.py, мобільна версія
# на андроїді не можна писати файли біля коду (апк тільки для читання)
# тому енв кладу в теку даних застосунку, App.user_data_dir *щоб не забути*
# маку і віндовс воно теж працює, там просто тека в домашній папці
#
# два ключі:
# 1) вшитий (embedded_key.py), працює одразу після встановлення
# 2) свій, його користувач вставляє сам, лежить в енв і має перевагу

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import os
from kivy.app import App

# якщо файлу embedded_key.py нема (наприклад, локальна збірка без ключа),
# просто вважаю що вшитого ключа нема, апка не падає
try:
    from embedded_key import EMBEDDED_API_KEY
except ImportError:
    EMBEDDED_API_KEY = ""

ENV_FILENAME = ".env"


def get_env_path():
    # шлях до енв у теці застосунку, якщо теки нема - створюю
    app = App.get_running_app()
    base_dir = app.user_data_dir if app else os.getcwd()
    os.makedirs(base_dir, exist_ok=True)
    return os.path.join(base_dir, ENV_FILENAME)


def load_custom_api_key():
    # беру СВІЙ ключ з енв, якщо нема - повертаю нон
    path = get_env_path()
    if not os.path.exists(path):
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("GEMINI_API_KEY="):
                    key = line.split("=", 1)[1].strip()
                    return key or None
    except OSError:
        return None

    return None


def has_embedded_key():
    return bool(EMBEDDED_API_KEY.strip())


def load_api_key():
    # ф-ція ключа для аналізу, не забути її
    # спершу свій ключ, якщо його нема - вшитий, якщо нема і його - нон
    custom_key = load_custom_api_key()
    if custom_key:
        return custom_key
    if has_embedded_key():
        return EMBEDDED_API_KEY.strip()
    return None


def is_using_custom_key():
    return load_custom_api_key() is not None


def save_api_key(key):
    # пишу ключ в енв, рівно один рядок як у десктоп версії
    path = get_env_path()
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"GEMINI_API_KEY={key.strip()}\n")


def clear_custom_api_key():
    # прибираю свій ключ, після цього знову працює вшитий
    path = get_env_path()
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError as error:
        print("Не вдалось видалити ключ:", error)

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com