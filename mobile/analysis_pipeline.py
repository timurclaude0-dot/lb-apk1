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

"""
analysis_pipeline.py (мобільна версія)

вся робота аналізу в одному місці, щоб main.py лишався тільки інтерфейсом.

схема:
1. нарізка йде в окремому потоці і кладе кадри в чергу
2. джеміні забирає кадри з черги пачками, поки нарізка ще йде
3. знайдені моменти зберігаю як скріншоти (беру з кешу повних кадрів)
4. тимчасову теку з кадрами видаляю в кінці
"""

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import os
import queue
import shutil
import threading
import time
import uuid
from datetime import datetime

import gemini_tools
import thermal_guard
from video_tools import extract_frames, grab_screenshots_batch, format_time

# оновлюю статус під час нарізки раз на стільки кадрів
CUT_STATUS_EVERY_FRAMES = 5

# прогрес оновлюю не частіше цього (3-4 рази на секунду)
PROGRESS_MIN_INTERVAL_SEC = 0.28

# джеміні працює шматками по стільки пачок, після кожного шматка пишу чекпойнт
CHUNK_BATCHES = 3

# наскільки може відрізнятись час кадру при повторній нарізці (сек), щоб чекпойнт був дійсним
ANCHOR_TOLERANCE_SEC = 0.05


class ChunkCheckpoint:
    # прогрес аналізу по шматках. тут у пам'яті, service.py робить підклас,
    # який у persist() пише файл. frame_number тут уже глобальний (по всьому відео)
    def __init__(self):
        self.reset(persist=False)

    def reset(self, persist=True):
        self.frames_done = 0
        self.matches = []
        self.failed_batches = 0
        self.quota_hit = False
        self.complete = False
        self.anchor_ts = None
        if persist:
            self.persist()

    def commit_chunk(self, frames_done, new_matches, failed_batches, quota_hit, complete, anchor_ts):
        self.frames_done = frames_done
        self.matches.extend(new_matches)
        self.failed_batches += failed_batches
        self.quota_hit = self.quota_hit or quota_hit
        self.complete = self.complete or complete or quota_hit
        self.anchor_ts = anchor_ts
        self.persist()

    def persist(self):
        pass

    def dump_state(self):
        return {
            "frames_done": self.frames_done, "matches": self.matches,
            "failed_batches": self.failed_batches, "quota_hit": self.quota_hit,
            "complete": self.complete, "anchor_ts": self.anchor_ts,
        }

    def load_state(self, data):
        self.frames_done = int(data.get("frames_done") or 0)
        self.matches = list(data.get("matches") or [])
        self.failed_batches = int(data.get("failed_batches") or 0)
        self.quota_hit = bool(data.get("quota_hit"))
        self.complete = bool(data.get("complete"))
        self.anchor_ts = data.get("anchor_ts")


def _put_to_queue(target_queue, item, should_stop):
    # кладу в чергу, але стоп не повинен висіти на повній черзі
    while True:
        try:
            target_queue.put(item, timeout=0.3)
            return True
        except queue.Full:
            if should_stop():
                return False


def _save_screenshots(video_path, matches, frames, frames_dir, is_cancelled, pending):
    # ф-ція скріншотів, не забути її
    # беру з кешу повних кадрів, а якщо там нема - читаю з відео
    # у pending пишу (знахідка, час, ім'я файлу, шлях), воно потрібне ще й для прибирання
    to_grab = []
    used_frames = set()

    for match in matches:
        if not (0 <= match.frame_number < len(frames)):
            continue
        if match.frame_number in used_frames:
            continue
        used_frames.add(match.frame_number)

        frame = frames[match.frame_number]
        filename = uuid.uuid4().hex + ".jpg"
        path = os.path.join(frames_dir, filename)
        pending.append((match, frame["timestamp_sec"], filename, path))

        cached = frame.get("full_path")
        if cached and os.path.exists(cached):
            try:
                os.replace(cached, path)
                continue
            except OSError:
                pass
        to_grab.append((frame["timestamp_sec"], path))

    if to_grab:
        grab_screenshots_batch(video_path, to_grab, is_cancelled=is_cancelled)


def _build_results(pending, video_name):
    # з готових скріншотів роблю результати для екрана і записи для історії
    found_at = datetime.now().isoformat()
    results = []
    history_records = []

    for match, timestamp_sec, filename, path in pending:
        if not os.path.exists(path):
            continue
        results.append({
            "time_str": format_time(timestamp_sec),
            "timestamp_sec": timestamp_sec,
            "description": match.description,
            "screenshot_path": path,
            "video_name": video_name,
        })
        history_records.append({
            "id": uuid.uuid4().hex,
            "filename": filename,
            "found_at": found_at,
            "timestamp_sec": timestamp_sec,
            "description": match.description,
            "video_name": video_name,
        })

    results.sort(key=lambda r: r["timestamp_sec"])
    return results, history_records


def run_analysis(video_path, prompt_text, language, max_frames, thinking_level, media_resolution,
                 screenshots_dir, is_cancelled, set_status, set_progress, api_tier="free",
                 model_name=gemini_tools.DEFAULT_MODEL_NAME, session_dir=None,
                 cache_root=None, checkpoint=None, session_factory=None,
                 chunk_batches=CHUNK_BATCHES):
    # ф-ція всього аналізу, не забути її
    #
    # is_cancelled() - тру якщо користувач натиснув "Зупинити"
    # set_status(key, **kwargs) - поставити статус (ключ локалізації)
    # set_progress(value) - поставити прогрес 0..100
    # model_name - модель джеміні (одна на всі режими)
    # cache_root - де робити тимчасову теку повних кадрів (за замовчуванням screenshots_dir)
    # checkpoint - ChunkCheckpoint: звідки продовжити і куди писати прогрес
    # session_factory() - створює сесію історії і віддає її теку, викликаю тільки
    #   перед скріншотами, щоб вбитий аналіз не лишав порожніх сесій
    #
    # повертаю (results, history_records, failed_batches, quota_hit)
    # quota_hit = тру, якщо аналіз урвався через добовий ліміт (звіт неповний)
    # або нан, якщо користувач скасував
    full_res_dir = os.path.join(cache_root or screenshots_dir, ".cache_" + uuid.uuid4().hex)
    os.makedirs(full_res_dir, exist_ok=True)

    # готові кадри лягають у теку сесії, якщо її ще не дали,
    # її створить session_factory перед скріншотами
    frames_dir = session_dir
    if frames_dir:
        os.makedirs(frames_dir, exist_ok=True)

    if checkpoint is None:
        checkpoint = ChunkCheckpoint()

    frames = []
    # черга обмежена: коли аналіз не встигає, нарізка чекає, а не гріє процесор
    frame_queue = queue.Queue(maxsize=gemini_tools.BATCH_SIZE * 2)
    stop_event = threading.Event()   # зупиняє нарізку, якщо джеміні впав або віддав частковий звіт
    state = {"cut": 0.0, "done_frames": checkpoint.frames_done, "best": 0.0,
             "last_status": None, "last_push": 0.0}

    # продовження: перші skip кадрів уже проаналізовані, у чергу їх не кладу
    # (якщо аналіз у чекпойнті вже завершений, не кладу взагалі нічого)
    skip = {"count": 10 ** 9 if checkpoint.complete else max(0, checkpoint.frames_done)}

    def should_stop():
        return is_cancelled() or stop_event.is_set()

    def push_progress():
        # нарізка і аналіз разом дають до 90%, назад бар не повертаю
        if state["cut"] >= 1.0:
            total = max(1, len(frames))
        else:
            total = max_frames
        analysis_fraction = min(1.0, state["done_frames"] / total)
        percent = (state["cut"] + analysis_fraction) / 2 * 90
        state["best"] = max(state["best"], percent)

        now = time.monotonic()
        if now - state["last_push"] >= PROGRESS_MIN_INTERVAL_SEC:
            state["last_push"] = now
            set_progress(state["best"])

    def refresh_status():
        # ф-ція тексту статусу, не забути її
        # поки нарізка йде: "Ріжу кадри (нарізано N) і аналізую (готово M)"
        # коли нарізка закінчилась: "Аналізую кадри: M/N"
        # якщо кадрів ще нема, нічого не міняю
        cut_count = len(frames)
        if cut_count == 0:
            return

        if state["cut"] >= 1.0:
            status = ("status_working", state["done_frames"], cut_count)
        else:
            status = ("status_cutting_and_analyzing", cut_count, state["done_frames"])

        # той самий текст двічі не ставлю
        if status == state["last_status"]:
            return
        state["last_status"] = status

        if status[0] == "status_working":
            set_status("status_working", done=status[1], total=max(status[2], 1))
        else:
            set_status("status_cutting_and_analyzing", cut=status[1], done=status[2])

    def on_frame_ready(frame, index):
        frames.append(frame)
        count = len(frames)

        if count <= skip["count"]:
            # ці кадри проаналізовані в минулому запуску, у чергу не кладу
            # але на останньому з них звіряю час: якщо нарізка вийшла іншою,
            # чекпойнт недійсний, тоді аналізую все заново
            if (count == checkpoint.frames_done and checkpoint.anchor_ts is not None
                    and abs(frame["timestamp_sec"] - checkpoint.anchor_ts) > ANCHOR_TOLERANCE_SEC):
                checkpoint.reset()
                skip["count"] = 0
                for old_frame in list(frames):
                    _put_to_queue(frame_queue, old_frame, should_stop)
        else:
            _put_to_queue(frame_queue, frame, should_stop)

        # перший кадр і потім кожен п'ятий
        if count == 1 or count % CUT_STATUS_EVERY_FRAMES == 0:
            refresh_status()

    def on_cut_progress(fraction):
        state["cut"] = fraction
        push_progress()
        if fraction >= 1.0:
            refresh_status()

    def on_batch_done(done_batches, total_batches, done_frames, total_frames):
        state["done_frames"] = done_frames
        push_progress()
        refresh_status()

    def on_thermal_state(new_state, temp):
        # зміна нагріву: пишу в статус, а коли охололо, повертаю звичайний
        temp_text = round(temp) if temp is not None else "?"
        if new_state == thermal_guard.STATE_SLOW:
            set_status("thermal_slow", temp=temp_text)
        elif new_state == thermal_guard.STATE_PAUSE:
            set_status("thermal_pause", temp=temp_text)
        else:
            state["last_status"] = None
            if frames:
                refresh_status()
            else:
                set_status("status_cutting_frames")

    guard = thermal_guard.ThermalGuard(on_state=on_thermal_state)

    def extraction_worker():
        try:
            extract_frames(
                video_path, max_frames=max_frames, progress_callback=on_cut_progress,
                is_cancelled=should_stop, full_res_dir=full_res_dir, on_frame_ready=on_frame_ready,
                guard=guard,
            )
            # нарізка дійшла до кінця сама, ставлю 100% на випадок якщо не прийшло рівно 1.0
            if not should_stop():
                state["cut"] = 1.0
                refresh_status()
        except Exception as error:  # noqa: BLE001
            # помилку віддаю в чергу, джеміні-частина підніме її нагору
            _put_to_queue(frame_queue, error, should_stop)
        finally:
            _put_to_queue(frame_queue, gemini_tools.STREAM_END, should_stop)

    extraction_thread = threading.Thread(target=extraction_worker, daemon=True)
    extraction_thread.start()

    def take_item():
        # наступний елемент з черги нарізки, None якщо зупинили
        while True:
            try:
                return frame_queue.get(timeout=0.3)
            except queue.Empty:
                if should_stop():
                    return None

    def anchor_for(count):
        # час останнього проаналізованого кадру, по ньому перевіряю чекпойнт
        if 0 < count <= len(frames):
            return frames[count - 1]["timestamp_sec"]
        return None

    def analyze_one_chunk(first):
        # один шматок: гоню кадри в окрему чергу і шлю в джеміні, потім пишу чекпойнт
        batch_size = gemini_tools.BATCH_SIZE
        chunk_frames = max(1, int(chunk_batches)) * batch_size
        start = checkpoint.frames_done
        chunk_queue = queue.Queue(maxsize=batch_size * 2)
        feed = {"taken": 1, "ended": False}

        def feeder():
            # переношу кадри з черги нарізки в чергу шматка
            _put_to_queue(chunk_queue, first, should_stop)
            while feed["taken"] < chunk_frames:
                item = take_item()
                if item is None:
                    break
                if item is gemini_tools.STREAM_END:
                    feed["ended"] = True
                    break
                if isinstance(item, Exception):
                    _put_to_queue(chunk_queue, item, should_stop)
                    feed["ended"] = True
                    break
                if not _put_to_queue(chunk_queue, item, should_stop):
                    break
                feed["taken"] += 1
            _put_to_queue(chunk_queue, gemini_tools.STREAM_END, should_stop)

        def on_chunk_batch_done(done_batches, total_batches, done_frames, total_frames):
            # номери в шматку з нуля, тому додаю start
            on_batch_done(done_batches, total_batches, start + done_frames, total_frames)

        feeder_thread = threading.Thread(target=feeder, daemon=True)
        feeder_thread.start()

        chunk_matches = gemini_tools.find_object_in_frames_streaming(
            chunk_queue, prompt_text, model_name=model_name, language=language,
            progress_callback=on_chunk_batch_done, is_cancelled=is_cancelled,
            thinking_level=thinking_level, max_frames_hint=chunk_frames,
            media_resolution=media_resolution, api_tier=api_tier, guard=guard,
        )
        feeder_thread.join(timeout=5)
        if is_cancelled():
            return   # шматок недороблений, чекпойнт не пишу

        new_matches = [
            {"frame_number": start + m.frame_number, "description": m.description}
            for m in list(chunk_matches)
        ]
        done_total = start + feed["taken"]
        checkpoint.commit_chunk(
            done_total, new_matches,
            int(getattr(chunk_matches, "failed_batches", 0) or 0),
            bool(getattr(chunk_matches, "quota_hit", False)),
            feed["ended"], anchor_for(done_total),
        )

    def analyze_in_chunks():
        # джеміні працює шматками, після кожного повного шматка пишу чекпойнт
        # вбитий шматок робиться наново
        while not should_stop():
            if checkpoint.complete:
                # аналіз завершений (минулим запуском, кінцем потоку або добовим лімітом):
                # чекаю тільки поки нарізка дасть усі проаналізовані кадри,
                # їх час потрібен для скріншотів. кінця нарізки НЕ чекаю:
                # після ліміту вона стоїть на повній черзі, і чекання зависло б
                if len(frames) >= checkpoint.frames_done or not extraction_thread.is_alive():
                    break
                time.sleep(0.2)
                continue

            first = take_item()
            if first is None:
                break
            if first is gemini_tools.STREAM_END:
                checkpoint.commit_chunk(checkpoint.frames_done, [], 0, False, True,
                                        anchor_for(checkpoint.frames_done))
                continue
            if isinstance(first, Exception):
                raise first

            analyze_one_chunk(first)

        # збираю усе з чекпойнта в один список
        result = gemini_tools.GeminiMatches(
            gemini_tools.Match(m["frame_number"], m["description"]) for m in checkpoint.matches
        )
        result.failed_batches = checkpoint.failed_batches
        result.quota_hit = checkpoint.quota_hit
        return result

    pending = []             # (знахідка, час, ім'я файлу, шлях)
    finished_ok = False      # стане тру тільки на успішному кінці
    try:
        try:
            matches = analyze_in_chunks()
        finally:
            # нарізка далі не потрібна: усе готово, помилка, частковий звіт або скасування
            # без цього join чекав би кінця нарізки
            stop_event.set()
            extraction_thread.join()

        if is_cancelled():
            return None

        # відео відкрилось, а кадрів нуль: кодек не підтримується або файл битий
        # без цієї перевірки було б "Нічого не знайдено", хоч відео не прочиталось
        if not frames:
            raise gemini_tools.GeminiApiError("не вдалось прочитати кадри з відео", kind="video_unreadable")

        set_progress(90)
        set_status("status_moments_found", count=len(matches))

        # тека сесії: або дали зверху, або створює session_factory, або screenshots_dir
        if not frames_dir:
            frames_dir = (session_factory() if session_factory else None) or screenshots_dir
        os.makedirs(frames_dir, exist_ok=True)

        _save_screenshots(video_path, matches, frames, frames_dir, is_cancelled, pending)
        if is_cancelled():
            return None   # файли приберуться у finally

        results, history_records = _build_results(pending, os.path.basename(video_path))
        finished_ok = True
        return results, history_records, matches.failed_batches, matches.quota_hit
    finally:
        stop_event.set()
        extraction_thread.join()
        shutil.rmtree(full_res_dir, ignore_errors=True)
        if not finished_ok:
            # скасування або помилка: прибираю скріншоти, які встигли лягти на диск
            for _match, _ts, _name, path in pending:
                try:
                    os.remove(path)
                except OSError:
                    pass

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com