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

# extra_strings.py (мобільна версія)
# нові тексти, яких ще нема в localization.py
# install_extra_strings(loc) підмішує їх у loc.t()
# ключі тут мають перевагу над старими

EXTRA_STRINGS = {
    "ua": {
        "choose_model_label": "Тип аналізу:",
        "history_save_all": "Зберегти всі",
        "history_export_pdf": "PDF сесії",
        "history_saving": "Зберігаю кадри: {count}...",
        "history_saved_all": "Збережено в галерею: {count}",
        "history_saved_partial": "Збережено {saved} з {total}",
        "history_save_all_failed": "Не вдалось зберегти кадри",
        "history_pdf_working": "Створюю PDF...",
        "history_pick_session": "Обери сесію зліва",
        "history_session_summary": "{video} · {count} кадр(ів)",
        "history_sessions_title": "Історія аналізів",
        "history_no_sessions": "Ще немає аналізів.\nОбери відео і почни перший",
        "history_session_empty": "За цим запитом нічого не знайдено",
        "history_card_info": "{date} {time} · {frames}",
        "history_today": "Сьогодні",
        "history_yesterday": "Вчора",
        "history_delete_confirm_sessions": (
            "Видалити {count} сесій(ї) разом з усіма кадрами? Цю дію не можна скасувати."
        ),
        "stop_analysis": "Зупинити",
        "status_choose_mode": "Спершу обери тип аналізу",
        "status_prompt_too_long": "Запит задовгий: максимум {max} символів. Скороти його",
        "detail_hint": "{count} кадрів. Більше деталей - у десктопній версії LookBack",
        "status_video_too_long": (
            "Відео задовге ({duration}). На телефоні максимум {max}. "
            "Для довших відео є десктопна версія"
        ),
        "duration_unknown_message": (
            "Не вдалось визначити тривалість відео. Продовжити на свій ризик "
            "(токени і нагрів телефону)?"
        ),
        "status_working": "Аналізую: {done} з {total} кадрів",
        "status_done_partial": (
            "Готово: {count} моментів, але {failed} пачок кадрів не вдалось проаналізувати"
        ),
        # добовий ліміт урвав аналіз, але частина вже є
        "status_done_quota": (
            "Готово частково: {count} моментів. Добовий ліміт Gemini вичерпано, "
            "решту кадрів не проаналізовано"
        ),
        "error_quota_daily": "Вичерпано добовий ліміт Gemini. Спробуй завтра або встав власний ключ",
        "error_blocked": "Gemini відмовився аналізувати ці кадри",
        # тексти для нових видів помилок
        "error_video_unreadable": "Не вдалось прочитати відео. Спробуй інший файл або формат",
        "error_bad_request": (
            "Gemini не прийняв запит. Перевір, чи ключ має доступ до моделі, і спробуй ще раз"
        ),
        # завантаження відео з галереї
        "video_loading_percent": "{name} · {percent}%",
        "video_loading_unknown": "{name} · Завантаження...",
        "status_video_still_loading": "Зачекай, відео ще завантажується",
        "status_video_load_failed": "Не вдалося завантажити відео. Спробуй ще раз",
        # навчання
        "menu_tutorial": "Як користуватися",
        "tutorial_counter": "{step} з {total}",
        "tutorial_step_video": "Обери відео з галереї",
        "tutorial_step_query": "Напиши, що знайти",
        "tutorial_step_mode": "Обери швидкий або детальний аналіз",
        "tutorial_step_start": "Натисни, щоб почати пошук",
        "tutorial_next": "Далі",
        "tutorial_skip": "Пропустити",
        "tutorial_done": "Готово",
        "tutorial_busy": "Навчання можна відкрити після аналізу",
        # підказка про вимкнені сповіщення
        "notify_hint_text": (
            "Сповіщення LookBack вимкнені, тому ти не дізнаєшся, коли аналіз завершиться "
            "у фоні. Аналіз уже йде, а сповіщення можна увімкнути в налаштуваннях."
        ),
        "notify_hint_open": "Налаштування",
        "notify_hint_later": "Пізніше",
    },
    "en": {
        "choose_model_label": "Analysis type:",
        "history_save_all": "Save all",
        "history_export_pdf": "Session PDF",
        "history_saving": "Saving frames: {count}...",
        "history_saved_all": "Saved to gallery: {count}",
        "history_saved_partial": "Saved {saved} of {total}",
        "history_save_all_failed": "Couldn't save the frames",
        "history_pdf_working": "Creating PDF...",
        "history_pick_session": "Pick a session on the left",
        "history_session_summary": "{video} · {count} frame(s)",
        "history_sessions_title": "Analysis history",
        "history_no_sessions": "No analyses yet.\nPick a video and run the first one",
        "history_session_empty": "Nothing was found for this query",
        "history_card_info": "{date} {time} · {frames}",
        "history_today": "Today",
        "history_yesterday": "Yesterday",
        "history_delete_confirm_sessions": (
            "Delete {count} session(s) with all their frames? This can't be undone."
        ),
        "stop_analysis": "Stop",
        "status_choose_mode": "Choose the analysis type first",
        "status_prompt_too_long": "The query is too long: {max} characters max. Shorten it",
        "detail_hint": "{count} frames. For more detail use the LookBack desktop version",
        "status_video_too_long": (
            "The video is too long ({duration}). The phone limit is {max}. "
            "Use the desktop version for longer videos"
        ),
        "duration_unknown_message": (
            "Couldn't detect the video length. Continue at your own risk "
            "(tokens and phone heating)?"
        ),
        "status_working": "Analyzing: {done} of {total} frames",
        "status_done_partial": (
            "Done: {count} moments, but {failed} frame batches couldn't be analyzed"
        ),
        "status_done_quota": (
            "Partly done: {count} moments. The daily Gemini limit is used up, "
            "the remaining frames were not analyzed"
        ),
        "error_quota_daily": "The daily Gemini limit is used up. Try tomorrow or add your own key",
        "error_blocked": "Gemini refused to analyze these frames",
        "error_video_unreadable": "Couldn't read the video. Try another file or format",
        "error_bad_request": (
            "Gemini rejected the request. Check that your key has access to the model and try again"
        ),
        "video_loading_percent": "{name} · {percent}%",
        "video_loading_unknown": "{name} · Loading...",
        "status_video_still_loading": "Wait, the video is still loading",
        "status_video_load_failed": "Couldn't load the video. Please try again",
        "menu_tutorial": "How to use",
        "tutorial_counter": "{step} of {total}",
        "tutorial_step_video": "Choose a video from your gallery",
        "tutorial_step_query": "Describe what to find",
        "tutorial_step_mode": "Choose fast or detailed analysis",
        "tutorial_step_start": "Tap to start the search",
        "tutorial_next": "Next",
        "tutorial_skip": "Skip",
        "tutorial_done": "Done",
        "tutorial_busy": "The tutorial is available after the analysis",
        "notify_hint_text": (
            "LookBack notifications are turned off, so you won't know when a background "
            "analysis finishes. The analysis is already running; you can turn notifications "
            "on in settings."
        ),
        "notify_hint_open": "Settings",
        "notify_hint_later": "Later",
    },
}


# місяці для заголовків днів в історії
MONTHS_UA = [
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
]
MONTHS_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def frames_text(count, language):
    # ф-ція "1 кадр", "2 кадри", "5 кадрів"
    count = int(count)
    if language != "ua":
        if count == 1:
            return "1 frame"
        return str(count) + " frames"
    last_two = count % 100
    last = count % 10
    if 11 <= last_two <= 14:
        word = "кадрів"
    elif last == 1:
        word = "кадр"
    elif 2 <= last <= 4:
        word = "кадри"
    else:
        word = "кадрів"
    return str(count) + " " + word


def day_title(day, today, language):
    # ф-ція заголовка дня: "Сьогодні", "Вчора" або "5 грудня 2026"
    delta = (today - day).days
    if delta == 0:
        return find_extra_text(language, "history_today")
    if delta == 1:
        return find_extra_text(language, "history_yesterday")
    if language == "ua":
        return "%d %s %d" % (day.day, MONTHS_UA[day.month - 1], day.year)
    return "%s %d, %d" % (MONTHS_EN[day.month - 1], day.day, day.year)


def find_extra_text(language, key):
    # беру словник мови, якщо мови нема - беру англійську
    texts = EXTRA_STRINGS.get(language)
    if texts is None:
        texts = EXTRA_STRINGS["en"]
    # якщо ключа нема, поверне None
    return texts.get(key)


def fill_text(text, kwargs):
    # підставляю значення в {count} і таке інше
    if kwargs:
        return text.format(**kwargs)
    return text


def install_extra_strings(loc):
    # ф-ція підміни loc.t, не забути її
    # спершу дивлюсь у EXTRA_STRINGS, якщо ключа там нема, то йду в старий loc.t
    old_t = loc.t

    def new_t(key, **kwargs):
        extra = find_extra_text(loc.language, key)
        if extra is None:
            return old_t(key, **kwargs)
        return fill_text(extra, kwargs)

    loc.t = new_t

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com