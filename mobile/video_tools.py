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

# video_tools.py (мобільна версія)
# нарізка відео на кадри для джеміні і збереження скріншотів
#
# як працює на телефоні:
# 1. читаю відео підряд в одному потоці, без стрибків
# 2. ділю відео на однакові відрізки, з кожного беру один найрухливіший кадр
# 3. готовий кадр віддаю одразу (on_frame_ready), поки нарізка ще йде
# 4. перед кожним кадром дивлюсь на is_cancelled
# 5. фпс і тривалість беру з заголовка мп4
# 6. таймкод беру з самого відео (CAP_PROP_POS_MSEC)

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import os
import statistics
import struct
import time
import uuid
from collections import deque

import cv2

import perf_log

# ширина кадру для джеміні
GEMINI_FRAME_WIDTH = 512

# повний кадр для скріншота до 1920 по ширині
FULL_FRAME_MAX_WIDTH = 1920

# якість джпег для джеміні і для повних кадрів
GEMINI_JPEG_PARAMS = [cv2.IMWRITE_JPEG_QUALITY, 72]
FULL_JPEG_PARAMS = [cv2.IMWRITE_JPEG_QUALITY, 90]

# відсоток пікселів, який вважаю рухом (для відео без тривалості)
MOTION_THRESHOLD_PERCENT = 2.0

# скільки останніх кандидатів беру для фонового рівня руху
MOTION_BASELINE_WINDOW = 20

# кандидатів беру в 3 рази більше, ніж кадрів у підсумку
CANDIDATE_OVERSAMPLE = 3

# важке відео = хевс + високий фпс, там кандидатів беру рідше
HEAVY_CODEC_FPS_THRESHOLD = 30
HEAVY_CODEC_INTERVAL_MULTIPLIER = 2.5
HEVC_FOURCC_CODES = {"hvc1", "hev1", "HEVC", "H265", "x265"}

# помилки, які можуть бути при читанні мп4
READ_ERRORS = (OSError, struct.error, ValueError)


# ---------- мп4: читаю коробки напряму ----------
# мп4 це коробки (бокс). в кожної: розмір (4 байти), назва (4 байти), дані
# коробки лежать одна в одній. мені треба:
# moov -> trak -> tkhd (поворот) і moov -> mvhd (тривалість)
# moov -> trak -> mdia -> minf -> stbl -> stts (справжні кадри і фпс)
# поворот читаю сам

def _file_size(file):
    file.seek(0, 2)
    return file.tell()


def _read_number(data, start, size, signed=False):
    # число з байтів, старший байт спершу
    return int.from_bytes(data[start: start + size], byteorder="big", signed=signed)


def _read_box_header(file, offset):
    # заголовок однієї коробки: (назва, розмір, де починаються дані)
    file.seek(offset)
    header = file.read(8)
    if len(header) < 8:
        return None

    size = _read_number(header, 0, 4)
    box_type = header[4:8]
    data_start = offset + 8

    if size == 1:
        # розмір не влазить в 4 байти, він далі, ще 8 байтів
        big_size_bytes = file.read(8)
        if len(big_size_bytes) < 8:
            return None
        size = _read_number(big_size_bytes, 0, 8)
        data_start = offset + 16
    elif size == 0:
        # 0 це до кінця файлу
        size = _file_size(file) - offset

    return box_type, size, data_start


def _find_box(file, box_type, start, end):
    # шукаю коробку box_type серед сусідів у [start, end)
    # повертаю (початок_даних, розмір_даних) або None
    offset = start
    while offset < end:
        header = _read_box_header(file, offset)
        if header is None:
            return None

        found_type, box_size, data_start = header
        if box_size <= 0:
            return None

        if found_type == box_type:
            return data_start, box_size - (data_start - offset)

        offset += box_size
    return None


def _child_range(file, box_type, start, end):
    # ф-ція шукає коробку і віддає (де починається, де закінчується), не забути її
    location = _find_box(file, box_type, start, end)
    if location is None:
        return None
    data_start, data_size = location
    return data_start, data_start + data_size


def _read_range(file, data_range):
    # читаю дані коробки за її діапазоном
    file.seek(data_range[0])
    return file.read(data_range[1] - data_range[0])


# матриця повороту, числа у фікс-поінт 16.16 (1.0 це 0x10000)
_ONE = 0x10000

_ROTATION_MATRIX_TO_ANGLE = {
    (_ONE, 0, 0, _ONE): 0,
    (0, _ONE, -_ONE, 0): 90,
    (-_ONE, 0, 0, -_ONE): 180,
    (0, -_ONE, _ONE, 0): 270,
}


def _read_tkhd_fields(file, data_start, data_size):
    # з ткхд беру ширину, висоту і матрицю (a, b, c, d)
    file.seek(data_start)
    payload = file.read(data_size)
    if len(payload) < 1:
        return None

    version = payload[0]

    # розмір полів з датами залежить від версії коробки
    if version == 1:
        time_fields_size = 8 + 8 + 4 + 4 + 8
    else:
        time_fields_size = 4 + 4 + 4 + 4 + 4

    fixed_block_size = 8 + 2 + 2 + 2 + 2
    matrix_offset = 4 + time_fields_size + fixed_block_size
    matrix_end = matrix_offset + 36

    if len(payload) < matrix_end + 8:
        return None

    # зі знаком, бо в матриці є -1.0
    a = _read_number(payload, matrix_offset, 4, signed=True)
    b = _read_number(payload, matrix_offset + 4, 4, signed=True)
    c = _read_number(payload, matrix_offset + 12, 4, signed=True)
    d = _read_number(payload, matrix_offset + 16, 4, signed=True)

    width = _read_number(payload, matrix_end, 4)
    height = _read_number(payload, matrix_end + 4, 4)

    return width, height, a, b, c, d


def _find_video_trak_range(file, moov_start, moov_end):
    # шукаю трак відео, в нього ширина і висота не нульові (в аудіо нулі)
    offset = moov_start
    while offset < moov_end:
        trak_location = _find_box(file, b"trak", offset, moov_end)
        if trak_location is None:
            return None

        trak_start, trak_size = trak_location
        trak_end = trak_start + trak_size

        tkhd_location = _find_box(file, b"tkhd", trak_start, trak_end)
        if tkhd_location is not None:
            fields = _read_tkhd_fields(file, tkhd_location[0], tkhd_location[1])
            if fields is not None and fields[0] != 0 and fields[1] != 0:
                return trak_start, trak_end

        offset = trak_end
    return None


def _rotation_of_trak(file, trak):
    # кут за матрицею з ткхд цього трака
    tkhd_location = _find_box(file, b"tkhd", trak[0], trak[1])
    if tkhd_location is None:
        return 0
    fields = _read_tkhd_fields(file, tkhd_location[0], tkhd_location[1])
    if fields is None:
        return 0
    _width, _height, a, b, c, d = fields
    return _ROTATION_MATRIX_TO_ANGLE.get((a, b, c, d), 0)


def read_rotation_from_mp4(video_path):
    # кут повороту відео (0, 90, 180, 270), якщо щось не так то 0
    try:
        with open(video_path, "rb") as file:
            moov = _child_range(file, b"moov", 0, _file_size(file))
            if moov is None:
                return 0
            trak = _find_video_trak_range(file, moov[0], moov[1])
            if trak is None:
                return 0
            return _rotation_of_trak(file, trak)
    except READ_ERRORS:
        return 0


def _duration_from_mvhd(payload):
    # тривалість в секундах з даних мвхд
    if len(payload) < 20:
        return None

    if payload[0] == 1:
        timescale = _read_number(payload, 20, 4)
        duration = _read_number(payload, 24, 8)
    else:
        timescale = _read_number(payload, 12, 4)
        duration = _read_number(payload, 16, 4)

    if timescale <= 0:
        return None
    return duration / timescale


def read_duration_from_mp4(video_path):
    # тривалість з коробки мвхд, в секундах, або None якщо не вдалось
    try:
        with open(video_path, "rb") as file:
            moov = _child_range(file, b"moov", 0, _file_size(file))
            if moov is None:
                return None
            mvhd = _child_range(file, b"mvhd", moov[0], moov[1])
            if mvhd is None:
                return None
            return _duration_from_mvhd(_read_range(file, mvhd))
    except READ_ERRORS:
        return None


def _read_mdhd_timescale(file, mdia_start, mdia_end):
    # з мдхд беру таймскейл (скільки одиниць часу в секунді)
    mdhd = _child_range(file, b"mdhd", mdia_start, mdia_end)
    if mdhd is None:
        return None

    payload = _read_range(file, mdhd)
    if len(payload) < 20:
        return None

    if payload[0] == 1:
        if len(payload) < 24:
            return None
        return _read_number(payload, 20, 4)
    return _read_number(payload, 12, 4)


def _find_stts(file, mdia):
    # іду вглиб: mdia -> minf -> stbl -> stts
    start, end = mdia
    for name in (b"minf", b"stbl", b"stts"):
        found = _child_range(file, name, start, end)
        if found is None:
            return None
        start, end = found
    return start, end


def _stts_totals(payload):
    # сттс це список пар (скільки кадрів, скільки триває кожен)
    # повертаю (всього кадрів, всього часу в одиницях) або None
    if len(payload) < 8:
        return None

    entry_count = _read_number(payload, 4, 4)
    total_samples = 0
    total_delta = 0
    for i in range(entry_count):
        pos = 8 + i * 8
        if pos + 8 > len(payload):
            break
        sample_count = _read_number(payload, pos, 4)
        sample_delta = _read_number(payload, pos + 4, 4)
        total_samples += sample_count
        total_delta += sample_count * sample_delta

    if total_samples <= 0 or total_delta <= 0:
        return None
    return total_samples, total_delta


def _read_stats(file):
    moov = _child_range(file, b"moov", 0, _file_size(file))
    if moov is None:
        return None

    trak = _find_video_trak_range(file, moov[0], moov[1])
    if trak is None:
        return None

    mdia = _child_range(file, b"mdia", trak[0], trak[1])
    if mdia is None:
        return None

    timescale = _read_mdhd_timescale(file, mdia[0], mdia[1])
    if not timescale:
        return None

    stts = _find_stts(file, mdia)
    if stts is None:
        return None

    totals = _stts_totals(_read_range(file, stts))
    if totals is None:
        return None
    total_samples, total_delta = totals

    duration_sec = total_delta / timescale
    fps = total_samples / duration_sec

    # відсікаю явне сміття
    if fps < 1 or fps > 240:
        return None
    return fps, total_samples, duration_sec


def read_video_stats_from_mp4(video_path):
    # ф-ція читає з заголовка мп4 справжній фпс, кількість кадрів і тривалість відеотрека
    # повертаю (фпс, кількість_кадрів, тривалість_сек) або None
    try:
        with open(video_path, "rb") as file:
            return _read_stats(file)
    except READ_ERRORS:
        return None


# ---------- відкриття відео, фпс і тривалість ----------

def _open_video(video_path):
    # ф-ція відкриття відео, не забути її
    # авто-поворот опенсв вимикаю, кручу сам по мп4
    # нема такої властивості - йду далі
    video = cv2.VideoCapture(video_path)
    try:
        video.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
    except Exception:
        pass
    return video


def _resolve_fps(video, video_path):
    # повертаю (фпс, тривалість, кількість кадрів)
    # спершу дані з заголовка мп4
    header_stats = read_video_stats_from_mp4(video_path)
    if header_stats is not None:
        fps, frame_count, duration_sec = header_stats
        return fps, duration_sec, frame_count

    # запасний шлях (не мп4 або заголовок битий): фпс від опенсв,
    # кількість кадрів перевіряю
    raw_fps = video.get(cv2.CAP_PROP_FPS) or 25.0

    raw_count = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
    if 0 < raw_count < 100000000:
        total_frame_count = raw_count
    else:
        total_frame_count = 0

    duration_sec = read_duration_from_mp4(video_path)
    if not duration_sec:
        if raw_fps > 0:
            duration_sec = total_frame_count / raw_fps
        else:
            duration_sec = 0

    return raw_fps, duration_sec, total_frame_count


def get_video_duration_sec(video_path):
    # ф-ція тривалості для перевірки ліміту при виборі файлу, не забути її
    # 0.0 якщо тривалість невідома
    header_stats = read_video_stats_from_mp4(video_path)
    if header_stats is not None:
        return header_stats[2]

    duration_sec = read_duration_from_mp4(video_path)
    if duration_sec:
        return duration_sec

    video = _open_video(video_path)
    if not video.isOpened():
        raise ValueError(f"Не вдалось відкрити відео: {video_path}")
    _fps, duration_sec, _count = _resolve_fps(video, video_path)
    video.release()
    return duration_sec or 0.0


# ---------- дрібні помічники ----------

def format_time(seconds):
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def resize_frame(frame, max_width=1024):
    height, width = frame.shape[:2]
    if width <= max_width:
        return frame
    scale = max_width / width
    return cv2.resize(frame, (max_width, int(height * scale)))


def _stopped(is_cancelled):
    # is_cancelled може бути None, тоді стопу нема
    if is_cancelled is None:
        return False
    return is_cancelled()


def _apply_manual_rotation(frame, angle):
    # кут з метаданих це повернути за годинниковою стрілкою
    if angle == 90:
        return cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
    if angle == 180:
        return cv2.rotate(frame, cv2.ROTATE_180)
    if angle == 270:
        return cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return frame


def _resize_then_rotate(frame, angle, max_width):
    # спершу зменшую, потім кручу
    # для 90 і 270 обмежую висоту
    if not angle:
        return resize_frame(frame, max_width=max_width)

    height, width = frame.shape[:2]
    if angle in (90, 270):
        limit_side = height
    else:
        limit_side = width

    if limit_side > max_width:
        scale = max_width / limit_side
        frame = cv2.resize(frame, (int(width * scale), int(height * scale)))
    return _apply_manual_rotation(frame, angle)


def _prepare_frames(frame, angle, keep_full):
    # повертаю (кадр_для_джеміні, повний_кадр)
    # повний кадр теж зменшую до 1920
    # маленький для джеміні роблю вже з повного
    if keep_full:
        full_frame = _resize_then_rotate(frame, angle, FULL_FRAME_MAX_WIDTH)
        small_frame = resize_frame(full_frame, max_width=GEMINI_FRAME_WIDTH)
        return small_frame, full_frame
    return _resize_then_rotate(frame, angle, GEMINI_FRAME_WIDTH), None


def _write_image(path, frame):
    # пишу кадр у файл через імкодінг + тофайл (кирилиця в шляху)
    try:
        ok, buffer = cv2.imencode(".jpg", frame, FULL_JPEG_PARAMS)
        if not ok:
            return False
        buffer.tofile(path)
        return os.path.exists(path)
    except Exception as error:
        print(f"[log] не вдалось зберегти кадр {path}: {error}")
        return False


def _save_full_frame(full_res_dir, frame):
    # зберігаю повний кадр у теку кешу, повертаю шлях або None
    # звідси потім беру скріншот
    if not full_res_dir or frame is None:
        return None
    path = os.path.join(full_res_dir, f"{uuid.uuid4().hex}.jpg")
    if _write_image(path, frame):
        return path
    return None


def _read_fourcc(video):
    # назва кодека (наприклад hvc1), порожній рядок якщо не вдалось
    fourcc_int = int(video.get(cv2.CAP_PROP_FOURCC))
    if fourcc_int <= 0:
        return ""
    try:
        name = struct.pack("<I", fourcc_int).decode("ascii", errors="ignore")
        return name.strip("\x00")
    except (struct.error, UnicodeDecodeError):
        return ""


def _is_heavy_video(video, fps):
    # важке = хевс + фпс вище порогу. якщо кодек не визначився, то не важке
    return _read_fourcc(video) in HEVC_FOURCC_CODES and fps > HEAVY_CODEC_FPS_THRESHOLD


def _motion_percent(prev_gray, current_gray):
    # відсоток пікселів, що помітно змінились між двома кадрами (0..100)
    diff = cv2.absdiff(prev_gray, current_gray)
    _, diff_mask = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
    changed_pixels = cv2.countNonZero(diff_mask)
    total_pixels = diff_mask.shape[0] * diff_mask.shape[1]
    return changed_pixels / total_pixels * 100


def _frame_time_sec(video, frame_index, fps):
    # ф-ція часу кадру, не забути її
    # беру час з самого відео, а не "номер / фпс"
    # викликати одразу після grab() або read()
    # опенсв часу не дав - стара формула
    try:
        msec = video.get(cv2.CAP_PROP_POS_MSEC)
    except Exception:
        msec = 0
    if msec and msec > 0:
        return msec / 1000.0
    return frame_index / fps


def _notify(on_frame_ready, frame_dict, index):
    # помилка в колбеку не зупиняє нарізку
    if on_frame_ready is None:
        return
    try:
        on_frame_ready(frame_dict, index)
    except Exception as error:
        print(f"[log] on_frame_ready впав, йду далі: {error}")


# ---------- вибір кращих кадрів ----------

class _FramePicker:
    # збирає найкращі кадри і тримає стан між кадрами
    def __init__(self, max_frames, segment_sec, full_res_dir, on_frame_ready,
                 frame_count_callback):
        self.max_frames = max_frames
        self.segment_sec = segment_sec
        self.full_res_dir = full_res_dir
        self.on_frame_ready = on_frame_ready
        self.frame_count_callback = frame_count_callback
        self.frames = []
        self.best = {}                # найкращий кадр поточного відрізка
        self.current_segment = -1
        self.prev_gray = None         # попередній кандидат
        self.last_kept_gray = None    # останній взятий кадр (для відео без тривалості)
        self.baseline = deque(maxlen=MOTION_BASELINE_WINDOW)
        # скільки кадрів уже віддав швидкий шлях до цього
        self.already = 0

    def is_full(self):
        return len(self.frames) + self.already >= self.max_frames

    def _remember(self, timestamp_sec, gemini_frame, full_frame, score):
        # копія кадру
        self.best.clear()
        self.best["score"] = score
        self.best["timestamp_sec"] = timestamp_sec
        self.best["frame"] = gemini_frame.copy()
        if full_frame is not None:
            self.best["full"] = full_frame.copy()
        else:
            self.best["full"] = None

    def _save_best(self):
        started = time.monotonic()
        ok, buffer = cv2.imencode(".jpg", self.best["frame"], GEMINI_JPEG_PARAMS)
        if not ok:
            perf_log.since("jpeg", started)
            return
        frame_dict = {
            "timestamp_sec": self.best["timestamp_sec"],
            "jpg_bytes": buffer.tobytes(),
            "full_path": _save_full_frame(self.full_res_dir, self.best["full"]),
        }
        perf_log.since("jpeg", started)
        self.frames.append(frame_dict)
        count = len(self.frames) + self.already
        _notify(self.on_frame_ready, frame_dict, count - 1)
        if self.frame_count_callback is not None:
            self.frame_count_callback(count)

    def flush_best(self):
        # кладу найкращий кадр відрізка в підсумок і одразу віддаю в on_frame_ready
        if self.best and not self.is_full():
            self._save_best()
        self.best.clear()

    def _motion_score(self, gray):
        # рух відносно попереднього кандидата, мінус фоновий рівень
        if self.prev_gray is None:
            motion = 0.0
        else:
            motion = _motion_percent(self.prev_gray, gray)
        self.prev_gray = gray

        if self.baseline:
            score = motion - statistics.median(self.baseline)
        else:
            score = motion
        self.baseline.append(motion)
        return score

    def _add_by_segment(self, timestamp_sec, gemini_frame, full_frame, gray):
        # min(...) для межі останнього відрізка
        segment_index = min(int(timestamp_sec // self.segment_sec), self.max_frames - 1)

        if segment_index != self.current_segment:
            self.flush_best()
            if self.is_full():
                return
            self.current_segment = segment_index

        score = self._motion_score(gray)
        if not self.best or score > self.best["score"]:
            self._remember(timestamp_sec, gemini_frame, full_frame, score)

    def _add_by_motion(self, timestamp_sec, gemini_frame, full_frame, gray):
        # тривалість невідома: беру кадри з рухом, без відрізків
        if self.last_kept_gray is not None:
            motion = _motion_percent(self.last_kept_gray, gray)
            if motion < MOTION_THRESHOLD_PERCENT:
                return
        self._remember(timestamp_sec, gemini_frame, full_frame, 0.0)
        self.flush_best()
        self.last_kept_gray = gray

    def add_frame(self, timestamp_sec, gemini_frame, full_frame, gray):
        if self.segment_sec:
            self._add_by_segment(timestamp_sec, gemini_frame, full_frame, gray)
        else:
            self._add_by_motion(timestamp_sec, gemini_frame, full_frame, gray)


# ---------- головна нарізка ----------

def _calc_intervals(video, fps, duration_sec, max_frames, min_interval_sec):
    # повертаю (кожен який кадр брати кандидатом, довжина відрізка в секундах)
    # якщо тривалість відома, ділю відео на max_frames однакових відрізків
    # і з кожного беру один кадр
    if duration_sec:
        interval_sec = max(min_interval_sec, duration_sec / (max_frames * CANDIDATE_OVERSAMPLE))
        segment_sec = duration_sec / max_frames
    else:
        interval_sec = min_interval_sec
        segment_sec = None

    if _is_heavy_video(video, fps):
        interval_sec = interval_sec * HEAVY_CODEC_INTERVAL_MULTIPLIER

    interval_frames = max(1, round(interval_sec * fps))
    return interval_frames, segment_sec


def _report_progress(progress_callback, timestamp_sec, duration_sec, last_percent):
    # кажу прогрес тільки коли змінився цілий відсоток, повертаю новий last_percent
    if progress_callback is None or not duration_sec:
        return last_percent
    percent = int(timestamp_sec / duration_sec * 100)
    if percent == last_percent:
        return last_percent
    progress_callback(min(percent, 100) / 100)
    return percent


def extract_frames(video_path, max_frames=300, min_interval_sec=0.5, progress_callback=None,
                   is_cancelled=None, full_res_dir=None, on_frame_ready=None,
                   frame_count_callback=None, guard=None):
    # ф-ція нарізки відео на кадри для джеміні, не забути її
    #
    # progress_callback(fraction) - прогрес від 0 до 1
    # is_cancelled() - True якщо треба зупинитись (перевіряю перед кожним кадром)
    # full_res_dir - тека для повних кадрів, звідти потім беру скріншоти
    # on_frame_ready(frame, index) - викликається щойно кадр готовий
    # frame_count_callback(count) - скільки кадрів уже є
    # guard - захист від перегріву (thermal_guard), може бути None
    #
    # на андроїді спершу швидкий шлях через медіакодек (video_fast.py)
    # не вийшло - старий шлях через опенсв з того місця, де зупинився швидкий
    import video_fast

    started = time.monotonic()
    emitted = {"count": 0, "last_ts": None}

    def counting_on_frame(frame, index):
        emitted["count"] += 1
        emitted["last_ts"] = frame["timestamp_sec"]
        _notify(on_frame_ready, frame, index)

    fast_frames = []
    try:
        fast_frames, mode = video_fast.extract_frames_android(
            video_path, max_frames=max_frames, min_interval_sec=min_interval_sec,
            progress_callback=progress_callback, is_cancelled=is_cancelled,
            on_frame_ready=counting_on_frame, frame_count_callback=frame_count_callback,
            guard=guard,
        )
        if emitted["count"] > 0 or _stopped(is_cancelled):
            perf_log.report("нарізка", "спосіб=%s кадрів=%d час=%.1fс"
                            % (mode, emitted["count"], time.monotonic() - started))
            return fast_frames
        print("[fast] медіакодек не дав жодного кадру, беру старий шлях", flush=True)
    except video_fast.FastPathUnavailable as error:
        print("[fast] швидкий шлях недоступний: %s" % error, flush=True)
    except Exception as error:
        print("[fast] швидкий шлях впав після %d кадрів: %s" % (emitted["count"], error), flush=True)
        if _stopped(is_cancelled):
            return fast_frames

    old_frames = _extract_frames_opencv(
        video_path, max_frames=max_frames, min_interval_sec=min_interval_sec,
        progress_callback=progress_callback, is_cancelled=is_cancelled,
        full_res_dir=full_res_dir, on_frame_ready=on_frame_ready,
        frame_count_callback=frame_count_callback, guard=guard,
        skip_until_sec=emitted["last_ts"], already_count=emitted["count"],
    )
    perf_log.report("нарізка", "спосіб=opencv кадрів=%d час=%.1fс"
                    % (emitted["count"] + len(old_frames), time.monotonic() - started))
    return list(fast_frames) + old_frames


def _extract_frames_opencv(video_path, max_frames=300, min_interval_sec=0.5, progress_callback=None,
                           is_cancelled=None, full_res_dir=None, on_frame_ready=None,
                           frame_count_callback=None, guard=None, skip_until_sec=None,
                           already_count=0):
    # старий шлях через опенсв
    # skip_until_sec - кадри до цього часу вже віддані, їх пропускаю
    # already_count - скільки кадрів уже віддано
    video = _open_video(video_path)
    if not video.isOpened():
        raise ValueError(f"Не вдалось відкрити відео: {video_path}")

    manual_rotation = read_rotation_from_mp4(video_path)
    fps, duration_sec, _total_frame_count = _resolve_fps(video, video_path)
    interval_frames, segment_sec = _calc_intervals(
        video, fps, duration_sec, max_frames, min_interval_sec)

    print(f"[log] нарізка: фпс={fps:.2f} тривалість={duration_sec:.1f}с "
          f"інтервал={interval_frames} кадрів, відрізок={segment_sec}")

    if full_res_dir:
        os.makedirs(full_res_dir, exist_ok=True)

    picker = _FramePicker(max_frames, segment_sec, full_res_dir, on_frame_ready,
                          frame_count_callback)
    picker.already = already_count
    keep_full = full_res_dir is not None
    frame_index = 0
    last_percent = -1

    while not picker.is_full():
        # перевірка скасування перед кожним кадром
        if _stopped(is_cancelled):
            break

        started = time.monotonic()
        grabbed = video.grab()
        perf_log.since("decode", started)
        if not grabbed:
            break

        this_index = frame_index
        frame_index += 1

        # grab() на кожен кадр, retrieve() тільки для кандидатів
        if this_index % interval_frames != 0:
            continue

        # захист від перегріву на кожному кандидаті
        if guard is not None:
            guard.throttle(is_cancelled)
            if _stopped(is_cancelled):
                break

        # час беру одразу після grab()
        timestamp_sec = _frame_time_sec(video, this_index, fps)
        if skip_until_sec is not None and timestamp_sec <= skip_until_sec:
            continue

        started = time.monotonic()
        success, frame = video.retrieve()
        if not success:
            perf_log.since("convert", started)
            continue

        last_percent = _report_progress(
            progress_callback, timestamp_sec, duration_sec, last_percent)

        gemini_frame, full_frame = _prepare_frames(frame, manual_rotation, keep_full)
        perf_log.since("convert", started)
        started = time.monotonic()
        gray = cv2.cvtColor(gemini_frame, cv2.COLOR_BGR2GRAY)
        perf_log.since("motion", started)

        picker.add_frame(timestamp_sec, gemini_frame, full_frame, gray)
        if picker.is_full():
            break

    if not _stopped(is_cancelled):
        # останній відрізок ще не збережений
        picker.flush_best()
        if progress_callback is not None:
            progress_callback(1.0)

    video.release()
    return picker.frames


# ---------- прев'ю обраного відео ----------

# ширина прев'ю
PREVIEW_WIDTH = 640

# з якої секунди беру кадр для прев'ю
PREVIEW_SECOND = 1.0


def _skip_and_read(video, frames_to_skip):
    # листаю підряд, без стрибків
    # повертаю кадр або None
    grabbed = 0
    for _ in range(frames_to_skip + 1):
        if not video.grab():
            break
        grabbed += 1

    if grabbed != frames_to_skip + 1:
        return None
    success, frame = video.retrieve()
    if not success:
        return None
    return frame


def _read_first_frame(video_path):
    # запасний варіант: просто перший кадр
    video = _open_video(video_path)
    success, frame = video.read()
    video.release()
    if not success:
        return None
    return frame


def save_video_preview(video_path, save_path, max_width=PREVIEW_WIDTH):
    # ф-ція прев'ю, не забути її
    # беру один кадр з початку відео, кручу по мп4 і пишу в джпег
    # повертаю True, якщо файл вийшов
    # для коротких відео беру кадр з 10% часу
    folder = os.path.dirname(save_path)
    if folder:
        os.makedirs(folder, exist_ok=True)

    # на андроїді спершу медіакодек
    import video_fast
    try:
        target_sec = PREVIEW_SECOND
        duration_sec = get_video_duration_sec(video_path)
        if duration_sec and duration_sec * 0.1 < target_sec:
            target_sec = duration_sec * 0.1
        if video_fast.save_preview_android(video_path, save_path, max_width, target_sec):
            return True
    except video_fast.FastPathUnavailable:
        pass
    except Exception as error:
        print("[fast] прев'ю медіакодеком не вийшло: %s" % error, flush=True)

    video = _open_video(video_path)
    if not video.isOpened():
        return False

    manual_rotation = read_rotation_from_mp4(video_path)
    fps, duration_sec, _count = _resolve_fps(video, video_path)

    target_sec = PREVIEW_SECOND
    if duration_sec and duration_sec * 0.1 < target_sec:
        target_sec = duration_sec * 0.1
    frames_to_skip = max(0, int(target_sec * fps))

    frame = _skip_and_read(video, frames_to_skip)
    video.release()

    if frame is None:
        # не вийшло - пробую перший кадр
        frame = _read_first_frame(video_path)
        if frame is None:
            return False

    preview = _resize_then_rotate(frame, manual_rotation, max_width)
    return _write_image(save_path, preview)


# ---------- скріншоти ----------

def _advance_to_time(video, target_time, half_frame, fps, frame_index, current_time,
                     is_cancelled):
    # листаю кадри підряд, поки час кадру не дійде до цілі
    # повертаю (вдалось, frame_index, current_time)
    while current_time < target_time - half_frame:
        # стоп перевіряю раз на 200 кадрів
        if frame_index % 200 == 0 and _stopped(is_cancelled):
            return False, frame_index, current_time
        if not video.grab():
            return False, frame_index, current_time
        current_time = _frame_time_sec(video, frame_index, fps)
        frame_index += 1
    return True, frame_index, current_time


def grab_screenshots_batch(video_path, timestamp_and_path_list, progress_callback=None,
                           is_cancelled=None):
    # ф-ція для кадрів, яких нема в кеші, не забути її
    # на андроїді беру медіакодеком, що не вийшло - старим шляхом
    import video_fast
    saved = set()
    try:
        saved = video_fast.save_screenshots_android(
            video_path, timestamp_and_path_list, progress_callback, is_cancelled)
    except video_fast.FastPathUnavailable:
        pass
    except Exception as error:
        print("[fast] повні кадри медіакодеком не вийшли: %s" % error, flush=True)

    left = []
    for timestamp_sec, path in timestamp_and_path_list:
        if path not in saved:
            left.append((timestamp_sec, path))
    if left and not _stopped(is_cancelled):
        started = time.monotonic()
        saved = saved | _grab_screenshots_opencv(video_path, left, progress_callback, is_cancelled)
        perf_log.since("screenshots", started)
    return saved


def _grab_screenshots_opencv(video_path, timestamp_and_path_list, progress_callback=None,
                             is_cancelled=None):
    # старий шлях, один прохід по відео вперед
    # timestamp_and_path_list це список пар (час_сек, шлях_файлу)
    # кадр шукаю за часом, а не за номером
    # повертаю сет шляхів, які вдалось зберегти
    video = _open_video(video_path)
    manual_rotation = read_rotation_from_mp4(video_path)
    fps, _duration_sec, _count = _resolve_fps(video, video_path)

    targets = []
    for timestamp_sec, path in timestamp_and_path_list:
        targets.append((max(0.0, timestamp_sec), path))
    targets.sort()

    # пів кадру запасу на округлення
    half_frame = 0.5 / fps
    saved = set()
    frame_index = 0
    current_time = -1.0   # час останнього прочитаного кадру

    for i, (target_time, save_path) in enumerate(targets):
        if _stopped(is_cancelled):
            break

        ok, frame_index, current_time = _advance_to_time(
            video, target_time, half_frame, fps, frame_index, current_time, is_cancelled)
        if not ok:
            break

        success, frame = video.retrieve()
        if success:
            frame = _apply_manual_rotation(frame, manual_rotation)
            if _write_image(save_path, frame):
                saved.add(save_path)

        if progress_callback is not None:
            progress_callback((i + 1) / len(targets))

    video.release()
    return saved

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com