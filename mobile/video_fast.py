# video_fast.py, мобільна версія
# швидка нарізка на андроїді через джава клас FrameGrabber (медіакодек + медіаекстрактор)
#
# два способи:
# 1. довге відео (від 90 с) і ключові кадри не рідші за відрізок -
#    стрибаю по ключових кадрах, як відео_фаст на компі
# 2. решта - один прохід підряд без стрибків назад,
#    декодую все, а в бгр переводжу тільки кандидатів
#
# кадр зменшую ще в джаві, під час переводу з юв
# повні кадри тут не зберігаю, їх потім бере save_screenshots_android
# якщо щось не так - кидаю FastPathUnavailable, і відео_тулс бере старий шлях

import os
import time

import cv2
import numpy as np

import perf_log
import video_tools as vt

# False - завжди старий шлях через опенсв (для замірів "до")
FAST_ENABLED = True

# короткі відео - тільки прохід підряд
FAST_MIN_DURATION_SEC = 90.0
# скільки точок перевіряю в одному відрізку
FAST_SEEKS_PER_SEGMENT = 2
# після ключового кадру декодую ще стільки кадрів
FAST_FORWARD_FRAMES = 12
# вікно в секундах, де міряю частоту ключових кадрів
GOP_PROBE_WINDOW_SEC = 40.0
# для скріншотів декодую вперед скільки треба
SCREENSHOT_MAX_FORWARD = 100000


class FastPathUnavailable(Exception):
    pass


def _is_android():
    if "ANDROID_ARGUMENT" in os.environ:
        return True
    if "ANDROID_PRIVATE" in os.environ:
        return True
    return False


def _stopped(is_cancelled):
    if is_cancelled is None:
        return False
    return is_cancelled()


def open_grabber(video_path):
    # ф-ція відкриття декодера, не забути закрити через release()
    if not FAST_ENABLED:
        raise FastPathUnavailable("вимкнено (FAST_ENABLED = False)")
    if not _is_android():
        raise FastPathUnavailable("не андроїд")
    try:
        from jnius import autoclass
        FrameGrabber = autoclass("org.manproject.lookback.FrameGrabber")
        return FrameGrabber(video_path)
    except Exception as error:
        raise FastPathUnavailable("медіакодек не відкрив відео: %s" % error)


def _to_numpy(data, height, width):
    # байти з джави в масив height x width x 3
    size = height * width * 3
    try:
        array = np.frombuffer(data, dtype=np.uint8)
    except (TypeError, ValueError):
        try:
            array = np.frombuffer(bytes(data), dtype=np.uint8)
        except (TypeError, ValueError):
            # список чисел зі знаком
            array = (np.array(list(data), dtype=np.int16) & 0xFF).astype(np.uint8)
    if array.size != size:
        raise ValueError("розмір кадру не той: %d замість %d" % (array.size, size))
    return array.reshape((height, width, 3))


def _small_frame(grabber, angle):
    # зменшений кадр для джеміні з поворотом
    started = time.monotonic()
    data = grabber.smallBgr(vt.GEMINI_FRAME_WIDTH, angle)
    frame = _to_numpy(data, grabber.outHeight, grabber.outWidth)
    frame = vt._apply_manual_rotation(frame, angle)
    perf_log.since("convert", started)
    return frame


def _gray(frame):
    started = time.monotonic()
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    perf_log.since("motion", started)
    return gray


def _video_info(grabber, video_path):
    # фпс і тривалість: спершу з заголовка мп4 (як старий шлях), потім від декодера
    header = vt.read_video_stats_from_mp4(video_path)
    if header is not None:
        fps, _count, duration_sec = header
        return fps, duration_sec

    duration_sec = vt.read_duration_from_mp4(video_path)
    if not duration_sec and grabber.durationUs > 0:
        duration_sec = grabber.durationUs / 1000000.0
    fps = grabber.frameRate
    if not fps or fps <= 0:
        fps = 30.0
    return fps, duration_sec or 0.0


def _throttle(guard, is_cancelled):
    # захист від перегріву на кожному кандидаті
    if guard is not None:
        guard.throttle(is_cancelled)


def _sequential(grabber, picker, angle, fps, duration_sec, max_frames, min_interval_sec,
                progress_callback, is_cancelled, guard):
    # один прохід підряд, кандидат кожен interval_frames-ий кадр
    if duration_sec:
        interval_sec = max(min_interval_sec, duration_sec / (max_frames * vt.CANDIDATE_OVERSAMPLE))
    else:
        interval_sec = min_interval_sec
    # важке відео (хевс і високий фпс) - кандидати рідше, як у старому шляху
    if "hevc" in str(grabber.mime) and fps > vt.HEAVY_CODEC_FPS_THRESHOLD:
        interval_sec = interval_sec * vt.HEAVY_CODEC_INTERVAL_MULTIPLIER
    interval_frames = max(1, round(interval_sec * fps))
    print("[fast] прохід підряд: інтервал=%d кадрів" % interval_frames, flush=True)

    frame_index = 0
    last_percent = -1
    candidates = 0
    while True:
        if _stopped(is_cancelled):
            break

        started = time.monotonic()
        has_frame = grabber.nextFrame()
        perf_log.since("decode", started)
        if not has_frame:
            break

        this_index = frame_index
        frame_index += 1
        if this_index % interval_frames != 0:
            continue

        _throttle(guard, is_cancelled)
        if _stopped(is_cancelled):
            break

        timestamp_sec = grabber.framePtsUs / 1000000.0
        last_percent = vt._report_progress(progress_callback, timestamp_sec, duration_sec, last_percent)

        small = _small_frame(grabber, angle)
        candidates += 1
        picker.add_frame(timestamp_sec, small, None, _gray(small))
        if picker.is_full():
            break

    if not _stopped(is_cancelled):
        picker.flush_best()
    return candidates


def _by_keyframes(grabber, picker, angle, fps, segment_sec, max_frames, progress_callback,
                  is_cancelled, guard):
    # стрибаю по ключових кадрах: у кожному відрізку кілька точок,
    # з них беру найрухливіший кадр
    half_frame_us = int(500000 / fps)
    last_emitted = -1.0
    seen = set()
    candidates = 0
    last_percent = -1

    for segment_index in range(max_frames):
        if _stopped(is_cancelled):
            break
        picker.best.clear()

        for j in range(FAST_SEEKS_PER_SEGMENT):
            if _stopped(is_cancelled):
                break
            _throttle(guard, is_cancelled)
            if _stopped(is_cancelled):
                break

            target = segment_index * segment_sec + (j + 0.5) * segment_sec / FAST_SEEKS_PER_SEGMENT
            started = time.monotonic()
            found = grabber.grabNear(int(target * 1000000), FAST_FORWARD_FRAMES, half_frame_us)
            perf_log.since("decode", started)
            if not found:
                continue

            pts_sec = grabber.framePtsUs / 1000000.0
            key = round(pts_sec, 4)
            # кадр уже брав або він раніше за відданий - пропускаю
            if key in seen or pts_sec <= last_emitted + 0.0001:
                continue
            seen.add(key)

            small = _small_frame(grabber, angle)
            candidates += 1
            score = picker._motion_score(_gray(small))
            if not picker.best or score > picker.best["score"]:
                picker._remember(pts_sec, small, None, score)

        if picker.best and not _stopped(is_cancelled):
            last_emitted = picker.best["timestamp_sec"]
            picker.flush_best()

        if progress_callback is not None:
            percent = int((segment_index + 1) / max_frames * 100)
            if percent != last_percent:
                progress_callback(min(percent, 100) / 100)
                last_percent = percent
        if picker.is_full():
            break
    return candidates


def extract_frames_android(video_path, max_frames=300, min_interval_sec=0.5,
                           progress_callback=None, is_cancelled=None, on_frame_ready=None,
                           frame_count_callback=None, guard=None):
    # ф-ція швидкої нарізки, не забути її
    # колбеки ті самі що в vt.extract_frames
    # повертаю (кадри, назва способу)
    grabber = open_grabber(video_path)
    try:
        angle = vt.read_rotation_from_mp4(video_path)
        fps, duration_sec = _video_info(grabber, video_path)
        if duration_sec:
            segment_sec = duration_sec / max_frames
        else:
            segment_sec = None

        mode = "sequential"
        gop_sec = -1.0
        if duration_sec and duration_sec >= FAST_MIN_DURATION_SEC:
            gop_sec = grabber.estimateGopSec(GOP_PROBE_WINDOW_SEC)
            if 0 < gop_sec <= segment_sec:
                # пробний кадр з середини
                if grabber.grabNear(int(duration_sec * 0.5 * 1000000), 0, 0):
                    mode = "keyframes"
        grabber.rewind()

        print("[fast] нарізка медіакодеком: спосіб=%s кодек=%s %dx%d фпс=%.2f тривалість=%.1fс "
              "відрізок=%s ключові кадри=%.2fс поворот=%d"
              % (mode, grabber.mime, grabber.width, grabber.height, fps, duration_sec,
                 segment_sec, gop_sec, angle), flush=True)

        picker = vt._FramePicker(max_frames, segment_sec, None, on_frame_ready, frame_count_callback)
        if mode == "keyframes":
            candidates = _by_keyframes(grabber, picker, angle, fps, segment_sec, max_frames,
                                       progress_callback, is_cancelled, guard)
        else:
            candidates = _sequential(grabber, picker, angle, fps, duration_sec, max_frames,
                                     min_interval_sec, progress_callback, is_cancelled, guard)

        if not _stopped(is_cancelled) and progress_callback is not None:
            progress_callback(1.0)
        print("[fast] кандидатів=%d кадрів=%d" % (candidates, len(picker.frames)), flush=True)
        return picker.frames, mode
    finally:
        grabber.release()


def _grab_and_save(grabber, timestamp_sec, path, angle, half_frame_us, max_width, quality):
    # кадр точно на timestamp_sec у джпег
    found = grabber.grabNear(int(round(timestamp_sec * 1000000)), SCREENSHOT_MAX_FORWARD, half_frame_us)
    if not found:
        return False
    return bool(grabber.saveJpeg(path, angle, max_width, quality))


def save_screenshots_android(video_path, timestamp_and_path_list, progress_callback=None,
                             is_cancelled=None):
    # ф-ція повних кадрів знахідок через медіакодек, не забути її
    # повертаю сет шляхів, які вдалось зберегти
    grabber = open_grabber(video_path)
    started = time.monotonic()
    saved = set()
    try:
        angle = vt.read_rotation_from_mp4(video_path)
        fps, _duration = _video_info(grabber, video_path)
        half_frame_us = int(500000 / fps)
        targets = sorted(timestamp_and_path_list)
        for i, (timestamp_sec, path) in enumerate(targets):
            if _stopped(is_cancelled):
                break
            if _grab_and_save(grabber, max(0.0, timestamp_sec), path, angle, half_frame_us,
                              vt.FULL_FRAME_MAX_WIDTH, 90):
                saved.add(path)
            if progress_callback is not None:
                progress_callback((i + 1) / len(targets))
    finally:
        grabber.release()
        perf_log.since("screenshots", started)
    return saved


def save_preview_android(video_path, save_path, max_width, target_sec):
    # прев'ю обраного відео через медіакодек
    grabber = open_grabber(video_path)
    try:
        angle = vt.read_rotation_from_mp4(video_path)
        fps, _duration = _video_info(grabber, video_path)
        return _grab_and_save(grabber, target_sec, save_path, angle, int(500000 / fps),
                              max_width, 90)
    finally:
        grabber.release()
