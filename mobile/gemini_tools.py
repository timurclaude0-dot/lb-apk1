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

# gemini_tools.py, мобільна версія
# запити до джеміні без офіційної бібліотеки, просто рікуестс до рест ейпіай
# бо пайдентік_кор не збирається під арм64
#
# як працює:
# 1. нарізка кладе кадри в чергу, збираю з них пачки і шлю в джеміні
# 2. кілька пачок летять разом (2 безкоштовний ключ, 3 платний)
# 3. якщо 429, усі потоки чекають разом (_RateGate)
# 4. пачка впала через вміст - ділю навпіл один раз, не вийшло - пропускаю
# 5. ключ недійсний - стопаю все одразу
# 6. добовий ліміт: якщо щось уже проаналізовано, віддаю частковий звіт
# 7. інтернету нема: після 3 пачок підряд з помилкою мережі стопаю все

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import base64
import json
import math
import queue
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import config

# кадрів в одній пачці
BATCH_SIZE = 30

# скільки пачок на потік можуть чекати, більше з черги не беру
MAX_PENDING_BATCHES_PER_WORKER = 2

# пачок одночасно, на телефоні менше ніж на десктопі
MAX_PARALLEL_FREE = 2
MAX_PARALLEL_PAID = 3

DEFAULT_MODEL_NAME = "gemini-3.5-flash-lite"
DEFAULT_PROMPT_LANGUAGE = "ua"
DEFAULT_THINKING_LEVEL = "minimal"
DEFAULT_MEDIA_RESOLUTION = "MEDIA_RESOLUTION_LOW"

API_URL_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
CONNECT_TIMEOUT_SEC = 10
REQUEST_TIMEOUT_SEC = 120

# скільки разів ще пробую пачку при мережі, таймауті, 5хх
MAX_RETRIES = 3
RETRY_BACKOFF_BASE_SEC = 1.5

# скільки пачок підряд мають впасти через мережу, щоб вирішити що інтернету нема
NETWORK_FAILURES_TO_STOP = 3

# 429: якщо джеміні не сказав скільки чекати, то 20с, 40с, 80с
RATE_LIMIT_MAX_RETRIES = 5
RATE_LIMIT_BACKOFF_BASE_SEC = 20.0
RATE_LIMIT_MAX_COOLDOWN_SEC = 120.0

# ці помилки є сенс повторювати
RETRYABLE_ERROR_KINDS = {"rate_limit", "server", "timeout", "network"}

# ці стопають весь аналіз
FATAL_ERROR_KINDS = {"invalid_key", "quota_daily"}

# ці помилки зазвичай через вміст кадрів, пачку ділю навпіл
SPLIT_ON_ERROR_KINDS = {"blocked", "unknown"}

# мітка "кадрів більше нема", її кладе нарізка
STREAM_END = object()


class Match:
    # одна знахідка: номер кадру і опис
    def __init__(self, frame_number, description):
        self.frame_number = frame_number
        self.description = description


class GeminiMatches(list):
    # список знахідок + скільки пачок і кадрів не вдалось
    # quota_hit = тру, якщо аналіз урвався через добовий ліміт
    failed_batches = 0
    failed_frames = 0
    quota_hit = False


SYSTEM_PROMPTS = {
    "ua": (
        "Ти - система відеоспостереження. Знайди на кадрах нижче наступний об'єкт:\n"
        "{user_prompt}\n\n"
        "Правила відповіді:\n"
        "- Якщо об'єкта на кадрі нема - просто не включай цей кадр у відповідь.\n"
        "- Опис - 3-6 слів, лише суть (що це і де), українською мовою, без вступних "
        "фраз на кшталт \"на цьому кадрі видно\" і без домислів."
    ),
    "en": (
        "You are a video surveillance system. Find the following object in the frames below:\n"
        "{user_prompt}\n\n"
        "Response rules:\n"
        "- If the object is not present in a frame, simply do not include that frame in the response.\n"
        "- Description - 3-6 words, just the essence (what it is and where), in English, without "
        "introductory phrases like \"this frame shows\" and without speculation."
    ),
}

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "matches": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "frame_number": {"type": "INTEGER"},
                    "description": {"type": "STRING"},
                },
                "required": ["frame_number", "description"],
            },
        }
    },
    "required": ["matches"],
}


class MissingApiKeyError(Exception):
    # кидаю якщо ключа нема
    pass


class GeminiApiError(Exception):
    # помилка джеміні, мережі або читання відео
    # kind - код причини, по ньому main.py бере текст для людини:
    # network, timeout, rate_limit, quota_daily, invalid_key, server, blocked,
    # bad_request, video_unreadable, unknown
    # retry_after - скільки сек просить почекати джеміні (для 429)
    def __init__(self, message, kind="unknown", retry_after=0):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after


# ---------------------------------------------------------------------------
# дрібні помічники
# ---------------------------------------------------------------------------

def _sleep_cancellable(seconds, is_cancelled):
    # сплю маленькими кроками, щоб стоп спрацював одразу
    end = time.time() + seconds
    while time.time() < end:
        if is_cancelled is not None and is_cancelled():
            return
        time.sleep(0.2)


class _RateGate:
    # шлагбаум, не забути його
    # 1) один потік спіймав 429 - чекають усі
    # 2) один потік спіймав фатальну помилку - решта більше не шлють запити
    # 3) пачки підряд падають через мережу - теж ставлю фатальну помилку
    def __init__(self):
        self.lock = threading.Lock()
        self.pause_until = 0.0
        self.fatal = None
        self.network_failures = 0

    def pause(self, seconds):
        # подовжую спільну паузу, коротшою не роблю
        with self.lock:
            self.pause_until = max(self.pause_until, time.time() + seconds)

    def set_fatal(self, error):
        with self.lock:
            if self.fatal is None:
                self.fatal = error

    def note_success(self):
        # успішний запит скидає лічильник мережевих збоїв
        with self.lock:
            self.network_failures = 0

    def note_network_failure(self, error):
        # пачка впала через мережу, коли таких 3 підряд - інтернету нема
        with self.lock:
            self.network_failures += 1
            if self.network_failures >= NETWORK_FAILURES_TO_STOP and self.fatal is None:
                self.fatal = error

    def network_is_down(self):
        with self.lock:
            return self.fatal is not None and self.fatal.kind == "network"

    def wait(self, is_cancelled=None):
        # чекаю поки закінчиться пауза, а якщо є фатальна помилка - кидаю її
        while True:
            with self.lock:
                fatal = self.fatal
                left = self.pause_until - time.time()
            if fatal is not None:
                raise GeminiApiError(str(fatal), kind=fatal.kind)
            if left <= 0:
                return
            if is_cancelled is not None and is_cancelled():
                return
            time.sleep(min(left, 0.5))


def _parse_rate_limit(response):
    # з 429 дістаю скільки чекати і чи це добовий ліміт
    delay = 0.0
    is_daily = False
    try:
        error_obj = response.json().get("error", {})
        message = str(error_obj.get("message", "")).lower()
        for item in error_obj.get("details", []):
            if "retryDelay" in item:
                delay = float(str(item["retryDelay"]).rstrip("s"))
            for violation in item.get("violations", []):
                if "perday" in str(violation.get("quotaId", "")).lower():
                    is_daily = True
        if "per day" in message or "daily" in message:
            is_daily = True
    except Exception:
        pass
    return delay, is_daily


def _rate_limit_pause(error, failure_index):
    # скільки чекати після 429: що сказав джеміні, або 20с, 40с, 80с
    if error.retry_after:
        pause = error.retry_after + 1
    else:
        pause = RATE_LIMIT_BACKOFF_BASE_SEC * (2 ** failure_index)
    return min(pause, RATE_LIMIT_MAX_COOLDOWN_SEC)


# ---------------------------------------------------------------------------
# перевірка ключа
# ---------------------------------------------------------------------------

def check_api_key(api_key):
    # перевіряю ключ запитом списку моделей, квоту не їсть
    # повертаю "valid", "invalid" або "network_error"
    try:
        response = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": api_key},
            timeout=15,
        )
    except requests.exceptions.RequestException:
        return "network_error"

    if response.status_code == 200:
        return "valid"
    if response.status_code in (400, 401, 403):
        return "invalid"
    return "network_error"


def _get_api_key():
    api_key = config.load_api_key()
    if not api_key:
        raise MissingApiKeyError("GEMINI_API_KEY не знайдено.")
    return api_key


# ---------------------------------------------------------------------------
# один запит і одна пачка
# ---------------------------------------------------------------------------

def _raise_http_error(response):
    # дивлюсь на код відповіді і кидаю помилку потрібного виду
    code = response.status_code
    text = f"Gemini API помилка {code}: {response.text[:300]}"

    if code == 429:
        delay, is_daily = _parse_rate_limit(response)
        if is_daily:
            raise GeminiApiError(text, kind="quota_daily")
        # якщо сервер сам сказав скільки чекати (заголовок), довіряю йому
        header_delay = response.headers.get("Retry-After")
        if header_delay is not None:
            try:
                delay = max(delay, float(header_delay))
            except ValueError:
                pass
        raise GeminiApiError(text, kind="rate_limit", retry_after=delay)

    if code in (401, 403):
        raise GeminiApiError(text, kind="invalid_key")
    if code == 400 and "API key" in response.text:
        raise GeminiApiError(text, kind="invalid_key")
    if code >= 500:
        raise GeminiApiError(text, kind="server")
    if code >= 400:
        # решта 4хх: повтор і ділення не допоможуть
        raise GeminiApiError(text, kind="bad_request")
    raise GeminiApiError(text, kind="unknown")


def _parse_answer(result):
    # з відповіді джеміні дістаю список знахідок
    # 200 але без результату, мабуть фільтр безпеки
    block_reason = result.get("promptFeedback", {}).get("blockReason")
    if block_reason:
        raise GeminiApiError(f"Gemini заблокував запит: {block_reason}", kind="blocked")

    candidates = result.get("candidates") or []
    if not candidates:
        raise GeminiApiError(f"Gemini не повернув відповідь: {json.dumps(result)[:300]}", kind="blocked")

    try:
        text_answer = candidates[0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as error:
        raise GeminiApiError(f"Дивна структура відповіді: {json.dumps(result)[:300]}", kind="unknown") from error

    try:
        data = json.loads(text_answer)
    except json.JSONDecodeError as error:
        raise GeminiApiError(f"Невалідний джейсон: {text_answer[:300]}", kind="unknown") from error

    matches = []
    for item in data.get("matches", []):
        try:
            matches.append(Match(int(item["frame_number"]), str(item["description"])))
        except (KeyError, TypeError, ValueError):
            # зіпсований запис пропускаю, решту зберігаю
            continue
    return matches


def _send_batch_request(session, url, api_key, payload):
    # один запит до джеміні
    try:
        response = session.post(
            url, params={"key": api_key}, json=payload,
            timeout=(CONNECT_TIMEOUT_SEC, REQUEST_TIMEOUT_SEC),
        )
    except requests.exceptions.Timeout as error:
        raise GeminiApiError(f"Timeout: {error}", kind="timeout") from error
    except requests.exceptions.RequestException as error:
        raise GeminiApiError(f"Network error: {error}", kind="network") from error

    if response.status_code != 200:
        _raise_http_error(response)

    try:
        result = response.json()
    except ValueError as error:
        raise GeminiApiError(f"Відповідь не джейсон: {response.text[:300]}", kind="unknown") from error

    return _parse_answer(result)


def _remap_local_frame_numbers(matches, index_offset, batch_size):
    # переводжу номери з пачки (0..batch_size-1) у загальні
    # якщо джеміні вигадав номер поза пачкою, викидаю такий збіг
    remapped = []
    for match in matches:
        if 0 <= match.frame_number < batch_size:
            match.frame_number += index_offset
            remapped.append(match)
    return remapped


def _analyze_batch(session, api_key, batch, index_offset, user_prompt, model_name, language,
                   thinking_level, media_resolution, gate, is_cancelled):
    # одна пачка кадрів
    # джеміні нумерує кадри з нуля всередині пачки, загальні номери рахую через index_offset
    system_prompt = SYSTEM_PROMPTS.get(language, SYSTEM_PROMPTS[DEFAULT_PROMPT_LANGUAGE])
    parts = [{"text": system_prompt.format(user_prompt=user_prompt)}]

    for i, frame in enumerate(batch):
        parts.append({"text": f"Кадр номер {i}:"})
        parts.append({
            "inline_data": {
                "mime_type": "image/jpeg",
                "data": base64.b64encode(frame["jpg_bytes"]).decode("ascii"),
            }
        })

    # в джеміні 3.x нема температури, є thinkingConfig.thinkingLevel (вкладений!)
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "response_mime_type": "application/json",
            "response_schema": RESPONSE_SCHEMA,
            "thinkingConfig": {"thinkingLevel": thinking_level},
            "mediaResolution": media_resolution,
        },
    }
    url = API_URL_TEMPLATE.format(model=model_name)

    other_failures = 0       # таймаут, мережа, 5хх
    rate_limit_failures = 0  # 429
    while True:
        # чекаю якщо йде спільна пауза, або виходжу якщо є фатальна помилка
        gate.wait(is_cancelled)
        if is_cancelled is not None and is_cancelled():
            return []

        try:
            matches = _send_batch_request(session, url, api_key, payload)
            gate.note_success()
            return _remap_local_frame_numbers(matches, index_offset, len(batch))
        except GeminiApiError as error:
            if error.kind in FATAL_ERROR_KINDS:
                # кажу решті потоків зупинитись
                gate.set_fatal(error)
                raise

            if error.kind == "rate_limit":
                rate_limit_failures += 1
                if rate_limit_failures > RATE_LIMIT_MAX_RETRIES:
                    raise
                gate.pause(_rate_limit_pause(error, rate_limit_failures - 1))
                continue

            if error.kind not in RETRYABLE_ERROR_KINDS or other_failures >= MAX_RETRIES:
                if error.kind == "network":
                    # всі повтори пройшли, записую в шлагбаум
                    gate.note_network_failure(error)
                raise

            pause = RETRY_BACKOFF_BASE_SEC * (2 ** other_failures) * random.uniform(1.0, 1.3)
            other_failures += 1
            _sleep_cancellable(pause, is_cancelled)


def _run_batch(session, api_key, batch, index_offset, user_prompt, model_name, language,
               thinking_level, media_resolution, gate, is_cancelled, can_split=True):
    # ф-ція пачки із захистом, не забути її
    # повертаю (знахідки, скільки кадрів впало, остання помилка)
    # одна погана пачка не забирає з собою результати решти
    try:
        matches = _analyze_batch(session, api_key, batch, index_offset, user_prompt, model_name,
                                 language, thinking_level, media_resolution, gate, is_cancelled)
        return matches, 0, None
    except GeminiApiError as error:
        if error.kind in FATAL_ERROR_KINDS:
            raise

        # заблокована або дивна пачка: ділю навпіл один раз, може один кадр поганий
        if can_split and error.kind in SPLIT_ON_ERROR_KINDS and len(batch) > 1:
            half = len(batch) // 2
            first = _run_batch(session, api_key, batch[:half], index_offset, user_prompt, model_name,
                               language, thinking_level, media_resolution, gate, is_cancelled, False)
            second = _run_batch(session, api_key, batch[half:], index_offset + half, user_prompt, model_name,
                                language, thinking_level, media_resolution, gate, is_cancelled, False)
            last_error = second[2] or first[2]
            return first[0] + second[0], first[1] + second[1], last_error

        # решта помилок після повторів: пропускаю пачку
        return [], len(batch), error


def _run_batch_paced(session, api_key, batch, index_offset, user_prompt, model_name, language,
                     thinking_level, media_resolution, gate, is_cancelled, guard):
    # ф-ція пачки із захистом від перегріву, не забути її
    # перед пачкою чекаю якщо телефон гарячий, після пачки роблю паузу
    if guard is not None:
        guard.wait_if_hot(is_cancelled)
        if is_cancelled is not None and is_cancelled():
            return [], 0, None

    result = _run_batch(session, api_key, batch, index_offset, user_prompt, model_name, language,
                        thinking_level, media_resolution, gate, is_cancelled)

    if guard is not None:
        guard.batch_pause(is_cancelled)
    return result


# ---------------------------------------------------------------------------
# головна ф-ція: беру кадри з черги і шлю пачками
# ---------------------------------------------------------------------------

def _collect_done(pending, matches, stats):
    # забираю результати готових пачок, повертаю скільки закінчилось
    # недійсний ключ вилетить саме тут
    # добовий ліміт не кидаю, а пишу в stats["quota_error"], щоб віддати частковий звіт
    finished = 0
    for item in list(pending):
        future, batch_size = item
        if not future.done():
            continue
        pending.remove(item)

        # скасований фьючер не має результату
        if future.cancelled():
            continue

        stats["done_batches"] += 1
        stats["done_frames"] += batch_size
        finished += 1

        try:
            batch_matches, failed_frames, last_error = future.result()
        except GeminiApiError as error:
            if error.kind != "quota_daily":
                raise
            if stats["quota_error"] is None:
                stats["quota_error"] = error
            stats["failed_batches"] += 1
            stats["failed_frames"] += batch_size
            stats["last_error"] = error
            continue

        matches.extend(batch_matches)
        if failed_frames > 0:
            stats["failed_batches"] += 1
            stats["failed_frames"] += failed_frames
            stats["last_error"] = last_error
        if failed_frames < batch_size:
            stats["ok_batches"] += 1
    return finished


def find_object_in_frames_streaming(frame_queue, user_prompt, model_name=DEFAULT_MODEL_NAME,
                                    language=DEFAULT_PROMPT_LANGUAGE, progress_callback=None,
                                    is_cancelled=None, thinking_level=DEFAULT_THINKING_LEVEL,
                                    max_frames_hint=None, media_resolution=DEFAULT_MEDIA_RESOLUTION,
                                    api_tier="free", guard=None):
    # ф-ція потокового аналізу, не забути її
    #
    # frame_queue - сюди нарізка кладе кадри (дікт), потім STREAM_END
    #   якщо в нарізці помилка, вона кладе в чергу саму помилку
    # progress_callback(done_batches, total_batches, done_frames, total_frames)
    # max_frames_hint - скільки кадрів чекаю всього, для прогресу
    # api_tier - "free" або "paid", від цього кількість потоків
    api_key = _get_api_key()
    session = requests.Session()
    gate = _RateGate()
    matches = GeminiMatches()

    if api_tier == "paid":
        workers = MAX_PARALLEL_PAID
    else:
        workers = MAX_PARALLEL_FREE

    stats = {
        "sent": 0,            # скільки кадрів уже відправив
        "ended": False,       # чи нарізка закінчилась
        "done_batches": 0,
        "done_frames": 0,
        "ok_batches": 0,
        "failed_batches": 0,
        "failed_frames": 0,
        "last_error": None,
        "quota_error": None,  # добовий ліміт, якщо спрацював
    }

    pending = []              # пари (фьючер, розмір пачки)
    current_batch = []
    executor = ThreadPoolExecutor(max_workers=workers)

    def send_batch(batch):
        # шлю пачку в окремий потік
        future = executor.submit(
            _run_batch_paced, session, api_key, batch, stats["sent"], user_prompt, model_name, language,
            thinking_level, media_resolution, gate, is_cancelled, guard,
        )
        pending.append((future, len(batch)))
        stats["sent"] += len(batch)

    def report_progress():
        if progress_callback is None:
            return
        if stats["ended"]:
            total_frames = stats["sent"]
        else:
            total_frames = max(stats["sent"], max_frames_hint or 0)
        total_batches = max(1, math.ceil(total_frames / BATCH_SIZE))
        progress_callback(stats["done_batches"], total_batches, stats["done_frames"], total_frames)

    def cancelled():
        return is_cancelled is not None and is_cancelled()

    def must_stop():
        # треба зупинитись раніше часу: добовий ліміт або інтернет зник
        return stats["quota_error"] is not None or gate.network_is_down()

    try:
        # 1) беру кадри з черги, набралась пачка - шлю
        while not stats["ended"]:
            if cancelled() or must_stop():
                break

            if _collect_done(pending, matches, stats):
                report_progress()
                if must_stop():
                    break

            # забагато пачок чекає: нових кадрів не беру, нарізка сама пригальмує
            if len(pending) >= workers * MAX_PENDING_BATCHES_PER_WORKER:
                time.sleep(0.1)
                continue

            try:
                item = frame_queue.get(timeout=0.3)
            except queue.Empty:
                continue

            if item is STREAM_END:
                stats["ended"] = True
            elif isinstance(item, Exception):
                raise item
            else:
                current_batch.append(item)
                if len(current_batch) >= BATCH_SIZE:
                    send_batch(current_batch)
                    current_batch = []

        # 2) нарізка все, шлю залишок і чекаю решту пачок
        if stats["ended"] and current_batch and not cancelled() and not must_stop():
            send_batch(current_batch)
            current_batch = []

        while pending and not cancelled() and not must_stop():
            if _collect_done(pending, matches, stats):
                report_progress()
            time.sleep(0.2)

        # 3) зупинка раніше часу: забираю пачки які вже встигли закінчитись
        # роблю це до shutdown, бо після нього непочаті фьючери скасовані
        if must_stop() and not cancelled():
            _collect_done(pending, matches, stats)
    finally:
        # не чекаю потоки що летять і нових не запускаю
        executor.shutdown(wait=False, cancel_futures=True)

    if cancelled():
        return matches

    if must_stop():
        # усе що не проаналізовано рахую як втрачене
        stats["failed_frames"] += len(current_batch) + sum(size for _, size in pending)
        stats["failed_batches"] += (1 if current_batch else 0) + len(pending)

        # нічого не вдалось проаналізувати - це помилка, а не порожній звіт
        if stats["ok_batches"] == 0:
            if stats["quota_error"] is not None:
                raise stats["quota_error"]
            if stats["last_error"] is not None:
                raise stats["last_error"]
            raise GeminiApiError("немає з'єднання з інтернетом", kind="network")

        if stats["quota_error"] is not None:
            matches.quota_hit = True

    matches.failed_batches = stats["failed_batches"]
    matches.failed_frames = stats["failed_frames"]

    # жодна пачка не пройшла - показую помилку, а не пустий звіт
    if stats["ok_batches"] == 0 and stats["last_error"] is not None:
        raise stats["last_error"]

    return matches

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com