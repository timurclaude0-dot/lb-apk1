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

# localization.py
# проста локалізація, словник рядків
# дві мови: українська (за замовчуванням) і англійська
#
# як користуватись:
#   loc = Localization("ua")
#   label.configure(text=loc.t("start_analysis"))
# якщо в рядку є підстановка, передаю іменований аргумент:
#   loc.t("status_done", count=5)

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import locale

from kivy.utils import platform

LANG_UA = "ua"
LANG_EN = "en"

DEFAULT_LANGUAGE = LANG_UA

TEXTS = {
    LANG_UA: {
        # ---- головний екран ----
        "choose_video": "Обрати відео",
        "loading_video": "Завантаження...",
        "no_file_selected": "Спочатку обери відео",
        "clear_all": "Очистити все",
        # короткий підпис на кнопці-кошику зверху
        "clear_short": "Очистити",

        "search_prompt_label": "Кого/що шукати на відео:",
        "prompt_hint": "Наприклад: людина в червоній куртці",
        "report_empty_hint": "Тут з'явиться звіт зі знайденими моментами",
        "word_count": "{count}/{max}",

        "start_analysis": "Почати аналіз",
        "stop_analysis": "Зупинити",

        # ---- режими аналізу ----
        "choose_model_label": "Тип аналізу:",
        "mode_fast": "Швидкий",
        "mode_detail": "Детально",
        # дрібні підписи під назвами режимів
        "mode_fast_hint": "200 кадрів",
        "mode_detail_hint": "точніше",
        "detail_settings_button": "Налаштування",
        "detail_button_summary": "{level} · {count}",

        # ---- вікно "Налаштування" для режиму "Детально" ----
        "detail_settings_title": "Налаштування",
        "detail_frames_upto": "До {count} кадрів",
        "level_light": "Слабкий",
        "level_medium": "Середній",
        "level_high": "Високий",
        "level_max": "Максимальний",
        "level_max_short": "Макс.",
        "detail_locked_message": (
            "Високий і Максимальний недоступні на телефоні через навантаження "
            "на процесор. Скористайтесь десктопною версією LookBack."
        ),
        # короткий підпис під замками на повзунку
        "detail_locked_caption": "Доступно лише в десктоп-версії",
        "remember_settings": "Запам'ятати налаштування",

        # ---- вікно ⓘ про типи аналізу ----
        "mode_info_title": "Тип аналізу",
        "mode_info_body": (
            "Швидкий переглядає 200 кадрів. Підходить, щоб швидко "
            "перевірити відео.\n\n"
            "Детально переглядає більше кадрів (400 або 800) і знаходить "
            "дрібніші моменти, але працює довше. Рівень обирається в "
            "кнопці «Налаштування».\n\n"
            "Рівні Високий і Максимальний є тільки в десктопній версії "
            "LookBack."
        ),
        "got_it": "Зрозуміло",

        # ---- вибір відео ----
        "status_video_open_failed": "Не вдалося відкрити обраний файл. Спробуй ще раз",
        "status_video_too_long": (
            "Відео задовге ({duration}). На телефоні максимум {max}. "
            "Для довших відео є десктопна версія"
        ),
        "duration_unknown_message": (
            "Не вдалось визначити тривалість відео. Продовжити на свій ризик "
            "(токени і нагрів телефону)?"
        ),

        # ---- статуси аналізу ----
        "status_choose_video_first": "Спочатку обери відео",
        "status_choose_mode": "Спершу обери тип аналізу",
        "status_write_query": "Напиши, кого або що шукати",
        "status_cutting_frames": "Нарізаю кадри...",
        # поки йде нарізка і аналіз одночасно, як на десктопі
        "status_cutting_and_analyzing": "Ріжу кадри (нарізано {cut}) і аналізую (готово {done})...",
        # нарізка закінчилась, лишився тільки аналіз
        "status_working": "Аналізую кадри: {done}/{total}...",
        "status_moments_found": "Моментів знайдено: {count}. Зберігаю кадри...",
        "status_done": "Готово! Знайдено моментів: {count}",
        "status_done_partial": (
            "Готово: {count} моментів, але {failed} пачок кадрів не вдалось проаналізувати"
        ),
        # добовий ліміт урвав аналіз, але частина вже є
        "status_done_quota": (
            "Готово частково: {count} моментів. Добовий ліміт Gemini вичерпано, "
            "решту кадрів не проаналізовано"
        ),
        "status_error": "Помилка: {error}",
        "status_cancelled": "Скасовано",

        "nothing_found_list": "Нічого не знайдено",
        "nothing_found_description": "За запитом «{query}» на відео нічого не знайдено.",

        # ---- привітання (показується один раз) ----
        "welcome_title": "Вітаємо у LookBack",
        "welcome_subtitle": "Знаходь потрібні моменти на відео за лічені хвилини",
        "welcome_step_1": "Обери відео з камери спостереження",
        "welcome_step_2": "Напиши, кого або що шукати",
        "welcome_step_3": "Отримай кадри з потрібними моментами",
        "welcome_note": "Усе працює одразу, ключ уже вбудовано. Свій ключ Gemini можна додати в меню.",
        "welcome_start": "Почати",

        # ---- екран власного ключа ----
        "own_key_title": "Власний ключ Gemini",
        "own_key_subtitle": "Він зберігається тільки на цьому пристрої",
        "api_key_placeholder": "Встав свій ключ сюди...",
        "api_key_no_key_hint": "Немає ключа? Дізнатись, як отримати",
        "api_key_submit": "Зберегти і продовжити",
        "api_key_checking": "Перевіряю ключ...",
        "api_key_empty": "Спочатку встав ключ",
        "api_key_invalid": "Ключ недійсний або немає доступу до Gemini API",
        "api_key_network": "Не вдалося перевірити ключ. Перевір інтернет-з'єднання",
        "show": "Показати",
        "hide": "Сховати",
        "back": "Назад",

        # ---- меню ----
        "menu_title": "Меню",
        "menu_theme": "Тема:",
        "menu_language": "Мова:",
        "theme_auto": "Авто",
        "theme_light": "Світла",
        "theme_dark": "Темна",
        "menu_history": "Переглянути історію",
        "menu_about": "Про застосунок",
        "menu_use_own_key": "Використати власний ключ",
        "menu_use_builtin_key": "Повернути вбудований ключ",
        "key_status_builtin": "Ключ: вбудований",
        "key_status_custom": "Ключ: власний",
        "menu_api_tier": "Тип API ключа",
        "tier_free": "Безкоштовний",
        "tier_paid": "Платний",
        "menu_vibration": "Вібрація",
        "menu_vibration_strength": "Сила вібрації",
        "menu_animations": "Анімації",
        "menu_animations_system_off": "Вимкнені в налаштуваннях Android",
        "menu_delete_all": "Видалити всі дані",
        "menu_exit": "Вихід",
        "use_builtin_key_confirm": (
            "Повернутись до вбудованого ключа? Твій ключ буде видалено з цього пристрою."
        ),
        "delete_all_confirm": (
            "Видалити всі дані? Буде стерто історію кадрів, твій ключ, "
            "налаштування і поточний звіт. Цю дію не можна скасувати."
        ),

        # ---- підтвердження ----
        "yes": "Так",
        "no": "Ні",

        # ---- перегляд фото (лайтбокс) ----
        "lightbox_save": "Зберегти",
        "image_saved": "Збережено в галерею",
        "image_save_failed": "Не вдалось зберегти",
        "lightbox_pdf": "PDF",
        "pdf_saved": "PDF збережено",
        "pdf_save_failed": "Не вдалось зберегти PDF",

        # ---- помилки джеміні ейпіай (gemini_tools.GeminiApiError.kind) ----
        "error_network": "Немає з'єднання з інтернетом. Перевір підключення, будь ласка",
        "error_timeout": "Сервер не відповів вчасно. Спробуй ще раз",
        "error_rate_limit": "Забагато запитів. Зачекай трохи і спробуй ще раз",
        "error_quota_daily": "Вичерпано добовий ліміт Gemini. Спробуй завтра або встав власний ключ",
        "error_invalid_key": "Проблема з API-ключем. Перевір його в меню",
        "error_server": "Сервіс Gemini тимчасово недоступний. Спробуй пізніше",
        "error_blocked": "Gemini відмовився аналізувати ці кадри",
        "error_unknown": "Щось пішло не так. Спробуй ще раз",
        "error_video_unreadable": "Не вдалось прочитати відео. Спробуй інший файл або формат",
        "error_bad_request": (
            "Gemini не прийняв запит. Перевір, чи ключ має доступ до моделі, і спробуй ще раз"
        ),

        # ---- історія кадрів (HistoryModal) ----
        "history_title": "Історія",
        "history_delete": "Видалити",
        "history_select_all": "все",
        "history_empty": "Кадрів ще не знайдено",
        "history_delete_confirm": "Видалити {count} кадр(ів)? Цю дію не можна скасувати.",

        # ---- про застосунок (AboutModal) ----
        "about_title": "Про застосунок",
        "about_body": (
            "LookBack допомагає швидко знайти потрібні "
            "моменти на відео з камер спостереження за допомогою "
            "штучного інтелекту.\n\n"
            "Як користуватись:\n\n"
            "1. Натисни «Обрати відео» і вибери запис з пристрою. "
            "На телефоні підтримуються відео до 35 хвилин, для довших "
            "є десктопна версія.\n\n"
            "2. У полі нижче напиши, кого або що потрібно знайти - "
            "наприклад, «людина в червоній куртці» або «собака».\n\n"
            "3. Обери тип аналізу: «Швидкий» переглядає 200 кадрів і підходить "
            "для швидкої перевірки, «Детально» переглядає більше кадрів "
            "(400 або 800) і знаходить дрібніші моменти, але працює довше. "
            "Рівень обирається в кнопці «Налаштування».\n\n"
            "4. Натисни «Почати аналіз» і зачекай - відео нарізається "
            "на кадри, а нейромережа переглядає їх і шукає збіги. "
            "Аналіз можна зупинити кнопкою «Зупинити».\n\n"
            "5. Коли аналіз завершиться, знайдені моменти з'являться "
            "на екрані, а всі попередні можна переглянути в «Меню» -> "
            "«Переглянути історію». Звідти ж кадри можна зберегти в "
            "галерею або видалити.\n\n"
            "Застосунок працює з вбудованим ключем Gemini. Якщо додаси свій "
            "ключ в меню, він зберігається лише на пристрої і ніколи "
            "нікуди не передається окрім прямих запитів до Google Gemini."
        ),
        "about_copyright": "Корпорація Тимур Каленик, 2026",
    },
    LANG_EN: {
        # ---- головний екран ----
        "choose_video": "Choose video",
        "loading_video": "Loading...",
        "no_file_selected": "Choose a video first",
        "clear_all": "Clear all",
        # короткий підпис на кнопці-кошику зверху
        "clear_short": "Clear",

        "search_prompt_label": "Who/what to look for in the video:",
        "prompt_hint": "For example: person in a red jacket",
        "report_empty_hint": "Found moments will appear here",
        "word_count": "{count}/{max}",

        "start_analysis": "Start analysis",
        "stop_analysis": "Stop",

        # ---- режими аналізу ----
        "choose_model_label": "Analysis type:",
        "mode_fast": "Fast",
        "mode_detail": "Detailed",
        # дрібні підписи під назвами режимів
        "mode_fast_hint": "200 frames",
        "mode_detail_hint": "more precise",
        "detail_settings_button": "Settings",
        "detail_button_summary": "{level} · {count}",

        # ---- вікно "Налаштування" для режиму "Детально" ----
        "detail_settings_title": "Settings",
        "detail_frames_upto": "Up to {count} frames",
        "level_light": "Light",
        "level_medium": "Medium",
        "level_high": "High",
        "level_max": "Maximum",
        "level_max_short": "Max",
        "detail_locked_message": (
            "High and Maximum are not available on a phone because of the "
            "processor load. Use the LookBack desktop version."
        ),
        # короткий підпис під замками на повзунку
        "detail_locked_caption": "Desktop version only",
        "remember_settings": "Remember settings",

        # ---- вікно ⓘ про типи аналізу ----
        "mode_info_title": "Analysis type",
        "mode_info_body": (
            "Fast checks 200 frames. Good for a quick look at a video.\n\n"
            "Detailed checks more frames (400 or 800) and finds smaller "
            "moments, but takes longer. You pick the level with the "
            "\u201cSettings\u201d button.\n\n"
            "High and Maximum levels exist only in the LookBack desktop "
            "version."
        ),
        "got_it": "Got it",

        # ---- вибір відео ----
        "status_video_open_failed": "Couldn't open the selected file. Please try again",
        "status_video_too_long": (
            "The video is too long ({duration}). The phone limit is {max}. "
            "Use the desktop version for longer videos"
        ),
        "duration_unknown_message": (
            "Couldn't detect the video length. Continue at your own risk "
            "(tokens and phone heating)?"
        ),

        # ---- статуси аналізу ----
        "status_choose_video_first": "Please choose a video first",
        "status_choose_mode": "Choose the analysis type first",
        "status_write_query": "Write who or what to look for",
        "status_cutting_frames": "Cutting frames...",
        "status_cutting_and_analyzing": "Cutting frames ({cut} cut) and analyzing ({done} done)...",
        "status_working": "Analyzing frames: {done}/{total}...",
        "status_moments_found": "Moments found: {count}. Saving frames...",
        "status_done": "Done! Moments found: {count}",
        "status_done_partial": (
            "Done: {count} moments, but {failed} frame batches couldn't be analyzed"
        ),
        "status_done_quota": (
            "Partly done: {count} moments. The daily Gemini limit is used up, "
            "the remaining frames were not analyzed"
        ),
        "status_error": "Error: {error}",
        "status_cancelled": "Cancelled",

        "nothing_found_list": "Nothing found",
        "nothing_found_description": "Nothing was found in the video for the query \u201c{query}\u201d.",

        # ---- привітання (показується один раз) ----
        "welcome_title": "Welcome to LookBack",
        "welcome_subtitle": "Find the moments you need in a video in minutes",
        "welcome_step_1": "Choose a video from a security camera",
        "welcome_step_2": "Write who or what to look for",
        "welcome_step_3": "Get frames with the moments you need",
        "welcome_note": "Everything works right away, the key is already built in. You can add your own Gemini key in the menu.",
        "welcome_start": "Get started",

        # ---- екран власного ключа ----
        "own_key_title": "Your Gemini key",
        "own_key_subtitle": "It is stored only on this device",
        "api_key_placeholder": "Paste your key here...",
        "api_key_no_key_hint": "No key? Learn how to get one",
        "api_key_submit": "Save and continue",
        "api_key_checking": "Checking key...",
        "api_key_empty": "Please paste your key first",
        "api_key_invalid": "Invalid key or no access to Gemini API",
        "api_key_network": "Couldn't verify the key. Check your internet connection",
        "show": "Show",
        "hide": "Hide",
        "back": "Back",

        # ---- меню ----
        "menu_title": "Menu",
        "menu_theme": "Theme:",
        "menu_language": "Language:",
        "theme_auto": "Auto",
        "theme_light": "Light",
        "theme_dark": "Dark",
        "menu_history": "View history",
        "menu_about": "About the app",
        "menu_use_own_key": "Use your own key",
        "menu_use_builtin_key": "Switch back to the built-in key",
        "key_status_builtin": "Key: built-in",
        "key_status_custom": "Key: your own",
        "menu_api_tier": "API key type",
        "tier_free": "Free",
        "tier_paid": "Paid",
        "menu_vibration": "Vibration",
        "menu_vibration_strength": "Vibration strength",
        "menu_animations": "Animations",
        "menu_animations_system_off": "Turned off in Android settings",
        "menu_delete_all": "Delete all data",
        "menu_exit": "Exit",
        "use_builtin_key_confirm": (
            "Switch back to the built-in key? Your key will be removed from this device."
        ),
        "delete_all_confirm": (
            "Delete all data? This erases your frame history, your key, "
            "settings and the current report. This can't be undone."
        ),

        # ---- підтвердження ----
        "yes": "Yes",
        "no": "No",

        # ---- перегляд фото (лайтбокс) ----
        "lightbox_save": "Save",
        "image_saved": "Saved to gallery",
        "image_save_failed": "Failed to save",
        "lightbox_pdf": "PDF",
        "pdf_saved": "PDF saved",
        "pdf_save_failed": "Failed to save PDF",

        # ---- помилки джеміні ейпіай (gemini_tools.GeminiApiError.kind) ----
        "error_network": "No internet connection. Please check your network",
        "error_timeout": "The server didn't respond in time. Please try again",
        "error_rate_limit": "Too many requests. Wait a bit and try again",
        "error_quota_daily": "The daily Gemini limit is used up. Try tomorrow or add your own key",
        "error_invalid_key": "There's a problem with your API key. Check it in the menu",
        "error_server": "Gemini is temporarily unavailable. Please try again later",
        "error_blocked": "Gemini refused to analyze these frames",
        "error_unknown": "Something went wrong. Please try again",
        "error_video_unreadable": "Couldn't read the video. Try another file or format",
        "error_bad_request": (
            "Gemini rejected the request. Check that your key has access to the model and try again"
        ),

        # ---- історія кадрів (HistoryModal) ----
        "history_title": "History",
        "history_delete": "Delete",
        "history_select_all": "all",
        "history_empty": "No frames found yet",
        "history_delete_confirm": "Delete {count} frame(s)? This can't be undone.",

        # ---- про застосунок (AboutModal) ----
        "about_title": "About the app",
        "about_body": (
            "LookBack helps you quickly find the moments "
            "you need in security camera footage using artificial "
            "intelligence.\n\n"
            "How to use it:\n\n"
            "1. Tap \u201cChoose video\u201d and pick a recording from your "
            "device. Videos up to 35 minutes are supported on a phone; "
            "use the desktop version for longer ones.\n\n"
            "2. In the field below, write who or what you want to find - "
            "for example, \u201cperson in a red jacket\u201d or \u201cdog\u201d.\n\n"
            "3. Pick the analysis type: \u201cFast\u201d checks 200 frames and is good for a "
            "quick look, \u201cDetailed\u201d checks more frames (400 or 800) and "
            "finds smaller moments, but takes longer. You pick the level "
            "with the \u201cSettings\u201d button.\n\n"
            "4. Tap \u201cStart analysis\u201d and wait - the video gets cut "
            "into frames, and the neural network scans them for "
            "matches. You can stop the analysis with the \u201cStop\u201d button.\n\n"
            "5. Once the analysis is done, the found moments appear on the "
            "screen, and all earlier ones are in \u201cMenu\u201d -> "
            "\u201cView history\u201d. From there you can also save frames to "
            "the gallery or delete them.\n\n"
            "The app works with a built-in Gemini key. If you add your own "
            "key in the menu, it is stored only on your device and is "
            "never sent anywhere except in direct requests to Google "
            "Gemini."
        ),
        "about_copyright": "Timur Kalenyk Corporation, 2026",
    },
}


def detect_system_language():
    # ф-ція мови телефона, не забути її
    # українська система дає "ua", будь-яка інша дає "en"
    # на андроїді питаю Locale через джніус, на компі беру мову з пайтона
    language_code = ""

    if platform == "android":
        try:
            from jnius import autoclass

            Locale = autoclass("java.util.Locale")
            language_code = Locale.getDefault().getLanguage()
        except Exception:
            language_code = ""
    else:
        try:
            language_code = locale.getlocale()[0] or ""
        except Exception:
            language_code = ""

    # андроїд дає "uk", пайтон на компі "uk_UA", дивлюсь на початок
    if str(language_code).lower().startswith("uk"):
        return LANG_UA
    return LANG_EN


class Localization:
    # тримає поточну мову і віддає переклад за ключем

    def __init__(self, language=DEFAULT_LANGUAGE):
        self.language = language if language in TEXTS else DEFAULT_LANGUAGE

    def set_language(self, language):
        if language in TEXTS:
            self.language = language

    def t(self, key, **kwargs):
        # беру переклад за ключем, ф-ція така, не забути її
        # якщо є підстановка ({count} і т.д.), іде через format()
        # ключа нема - повертаю сам ключ
        text = TEXTS[self.language].get(key, key)
        if kwargs:
            return text.format(**kwargs)
        return text

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com