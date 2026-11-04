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

# pdf_export.py
# пдф-звіт по одному знайденому кадру: скріншот, час у відео (ЧЧ:ММ:СС),
# опис від джеміні і номер кадру, якщо він відомий
# окремий модуль, без ківі, щоб легко тестити і використати ще раз
# (наприклад потім "вся історія одним пдф")
#
# раніше був репортлаб, але його сі-розширення (_rl_accel) не збирається
# під андроїд на новому пайтоні (п4а тягне 3.14, а воно лізе у внутрішню
# структуру кадру, яку прибрали ще в 3.11+)
# ефпдф2 чистий пайтон, без сі-коду, тому збирається нормально *щоб не забути*

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import os
import shutil
import tempfile
from datetime import datetime

from fpdf import FPDF
from PIL import Image

# вбудовані шрифти ефпдф (Helvetica і т.д.) без кирилиці, текст просто не
# з'явиться в пдф, тому шукаю системний ттф-шрифт з кирилицею
# на андроїді завжди є Roboto, на компі майже завжди є DejaVuSans
# якщо нічого не знайшов, лишаюсь на Helvetica (латиниця й цифри
# покажуться, кирилиця ні, але апка не впаде)
_FONT_CANDIDATES = [
    ("/system/fonts/Roboto-Regular.ttf", "/system/fonts/Roboto-Bold.ttf"),
    ("/system/fonts/DroidSans.ttf", "/system/fonts/DroidSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]


def _find_cyrillic_font():
    # ф-ція пошуку шрифту, не забути її
    # повертаю (шлях регуляр, шлях болд) першого знайденого або (None, None)
    for regular_path, bold_path in _FONT_CANDIDATES:
        if os.path.exists(regular_path):
            if os.path.exists(bold_path):
                return regular_path, bold_path
            return regular_path, regular_path
    return None, None


PAGE_W = 210.0  # А4, мм
PAGE_H = 297.0
MARGIN = 18.0


def _wrap_text(text, pdf, max_width):
    # розбиваю текст на рядки, щоб кожен влазив у max_width
    # мульті-селл теж так вміє, але руками мені легше тримати висоту рядка
    words = text.split()
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if pdf.get_string_width(candidate) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def export_frame_to_pdf(
    output_path,
    image_path,
    time_str,
    description,
    video_name="",
    frame_index=None,
):
    # роблю один пдф зі скріном кадру і даними
    # output_path це куди зберегти (повний шлях з .pdf)
    # image_path це джпг/пнг скріншота
    # time_str це таймкод у відео, "ЧЧ:ММ:СС" (див. video_tools.format_time)
    # description це опис від джеміні
    # video_name це назва відеофайлу (необов'язково)
    # frame_index це номер кадру в списку знахідок, з 1 (необов'язково)
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=MARGIN)
    pdf.set_margins(MARGIN, MARGIN, MARGIN)
    pdf.add_page()

    regular_path, bold_path = _find_cyrillic_font()
    if regular_path:
        pdf.add_font("Report", "", regular_path)
        pdf.add_font("Report", "B", bold_path)
        font_name = "Report"
    else:
        font_name = "Helvetica"

    content_width = PAGE_W - 2 * MARGIN

    # заголовок
    pdf.set_font(font_name, "B", 16)
    pdf.cell(content_width, 9, "LookBack - звіт по кадру", new_x="LMARGIN", new_y="NEXT")

    pdf.set_draw_color(190, 190, 190)
    y = pdf.get_y() + 2
    pdf.line(MARGIN, y, PAGE_W - MARGIN, y)
    pdf.set_y(y + 6)

    # дані: час, кадр, відео, коли створено звіт
    pdf.set_font(font_name, "", 11)
    meta_lines = [f"Час у відео: {time_str}"]
    if frame_index is not None:
        meta_lines.append(f"Кадр №: {frame_index}")
    if video_name:
        meta_lines.append(f"Відео: {video_name}")
    meta_lines.append(f"Звіт створено: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    for line in meta_lines:
        pdf.cell(content_width, 6, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # картинка
    if image_path and os.path.exists(image_path):
        try:
            with Image.open(image_path) as img:
                img_w, img_h = img.size
            aspect = img_h / float(img_w)

            max_img_w = content_width
            max_img_h = PAGE_H * 0.55  # щоб картинка не з'їла місце під опис
            draw_w = max_img_w
            draw_h = draw_w * aspect
            if draw_h > max_img_h:
                draw_h = max_img_h
                draw_w = draw_h / aspect

            x = MARGIN + (content_width - draw_w) / 2
            pdf.image(image_path, x=x, y=pdf.get_y(), w=draw_w, h=draw_h)
            pdf.set_y(pdf.get_y() + draw_h + 8)
        except Exception:
            pdf.set_font(font_name, "", 10)
            pdf.cell(content_width, 10, "[не вдалось завантажити зображення]", new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font(font_name, "", 10)
        pdf.cell(content_width, 10, "[зображення відсутнє]", new_x="LMARGIN", new_y="NEXT")

    # опис від ШІ
    pdf.set_font(font_name, "B", 12)
    pdf.cell(content_width, 7, "Опис (Gemini):", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(font_name, "", 11)
    description = description or "-"
    for paragraph in description.splitlines() or [description]:
        for line in _wrap_text(paragraph, pdf, content_width):
            pdf.cell(content_width, 6, line, new_x="LMARGIN", new_y="NEXT")

    pdf.output(output_path)
    return output_path


# ---------------------------------------------------------------------------
# пдф по цілій сесії: одна сторінка на кадр, той самий вигляд, що й у звіті
# по одному кадру (export_frame_to_pdf вище лишається без змін)
# ---------------------------------------------------------------------------

# довшу сторону картинки зменшую до цього, інакше пдф на десятки сторінок
# з повнорозмірними кадрами з'їсть пам'ять телефона
SESSION_IMAGE_MAX_SIDE = 1400


def _shrink_image_for_pdf(image_path, tmp_dir, index):
    # повертаю шлях до картинки, яку можна класти в пдф: оригінал, якщо він
    # уже невеликий джпг, або зменшену копію в tmp_dir
    try:
        with Image.open(image_path) as img:
            width, height = img.size
            longest = max(width, height)
            if longest <= SESSION_IMAGE_MAX_SIDE and (img.format or "").upper() == "JPEG":
                return image_path
            scale = min(1.0, SESSION_IMAGE_MAX_SIDE / float(longest))
            prepared = img.convert("RGB")
            if scale < 1.0:
                prepared = prepared.resize(
                    (max(1, int(width * scale)), max(1, int(height * scale))), Image.LANCZOS
                )
            out_path = os.path.join(tmp_dir, "page_%d.jpg" % index)
            prepared.save(out_path, "JPEG", quality=85)
            return out_path
    except Exception:
        return image_path


def _render_session_page(pdf, font_name, image_path, time_str, description,
                         video_name, number, total, session_started):
    content_width = PAGE_W - 2 * MARGIN
    pdf.add_page()

    pdf.set_font(font_name, "B", 16)
    pdf.cell(content_width, 9, "LookBack - звіт по сесії", new_x="LMARGIN", new_y="NEXT")

    pdf.set_draw_color(190, 190, 190)
    y = pdf.get_y() + 2
    pdf.line(MARGIN, y, PAGE_W - MARGIN, y)
    pdf.set_y(y + 6)

    pdf.set_font(font_name, "", 11)
    meta_lines = ["Кадр: %d з %d" % (number, total), "Час у відео: %s" % time_str]
    if video_name:
        meta_lines.append("Відео: %s" % video_name)
    if session_started:
        meta_lines.append("Сесія: %s" % session_started)
    meta_lines.append("Звіт створено: %s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    for line in meta_lines:
        pdf.cell(content_width, 6, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    if image_path and os.path.exists(image_path):
        try:
            with Image.open(image_path) as img:
                img_w, img_h = img.size
            aspect = img_h / float(img_w)

            max_img_h = PAGE_H * 0.55
            draw_w = content_width
            draw_h = draw_w * aspect
            if draw_h > max_img_h:
                draw_h = max_img_h
                draw_w = draw_h / aspect

            x = MARGIN + (content_width - draw_w) / 2
            pdf.image(image_path, x=x, y=pdf.get_y(), w=draw_w, h=draw_h)
            pdf.set_y(pdf.get_y() + draw_h + 8)
        except Exception:
            pdf.set_font(font_name, "", 10)
            pdf.cell(content_width, 10, "[не вдалось завантажити зображення]", new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font(font_name, "", 10)
        pdf.cell(content_width, 10, "[зображення відсутнє]", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(font_name, "B", 12)
    pdf.cell(content_width, 7, "Опис (Gemini):", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(font_name, "", 11)
    description = description or "-"
    for paragraph in description.splitlines() or [description]:
        for line in _wrap_text(paragraph, pdf, content_width):
            pdf.cell(content_width, 6, line, new_x="LMARGIN", new_y="NEXT")


def export_session_to_pdf(output_path, frames, video_name="", session_started=""):
    # один пдф на всю сесію, по сторінці на кадр
    # frames це список словників у потрібному порядку:
    #   {"image_path": ..., "time_str": "ЧЧ:ММ:СС", "description": ...}
    # session_started це готовий текст дати сесії (необов'язково)
    if not frames:
        raise ValueError("немає кадрів для експорту")

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=MARGIN)
    pdf.set_margins(MARGIN, MARGIN, MARGIN)

    regular_path, bold_path = _find_cyrillic_font()
    if regular_path:
        pdf.add_font("Report", "", regular_path)
        pdf.add_font("Report", "B", bold_path)
        font_name = "Report"
    else:
        font_name = "Helvetica"

    parent_dir = os.path.dirname(os.path.abspath(output_path)) or None
    tmp_dir = tempfile.mkdtemp(prefix="pdf_pages_", dir=parent_dir)
    try:
        total = len(frames)
        for number, item in enumerate(frames, start=1):
            page_image = _shrink_image_for_pdf(item.get("image_path"), tmp_dir, number)
            _render_session_page(
                pdf, font_name, page_image,
                item.get("time_str", ""), item.get("description", ""),
                video_name, number, total, session_started,
            )
        pdf.output(output_path)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return output_path


def build_session_pdf_filename(session_id):
    # ім'я без конфліктів: id сесії + мітка створення
    safe_id = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in str(session_id))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return "report_session_%s_%s.pdf" % (safe_id, stamp)


def build_pdf_filename(time_str, frame_index=None):
    # ім'я файлу без конфліктів: час + номер кадру (якщо є) + мітка створення,
    # щоб повторний експорт того ж кадру не перезаписав старий файл
    safe_time = time_str.replace(":", "-")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if frame_index is not None:
        return f"report_{safe_time}_frame{frame_index}_{stamp}.pdf"
    return f"report_{safe_time}_{stamp}.pdf"

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com