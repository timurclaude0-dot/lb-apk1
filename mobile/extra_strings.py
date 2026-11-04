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
# install_extra_strings(loc) підмішує їх у loc.t(), тому localization.py не чіпаю
# ключі тут мають перевагу над старими (так перебиваю choose_model_label)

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
    },
}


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