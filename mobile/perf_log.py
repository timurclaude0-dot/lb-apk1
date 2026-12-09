# perf_log.py, мобільна версія
# замір часу частин аналізу для логкату
# усі рядки починаються з [perf]

import threading
import time

_lock = threading.Lock()
_totals = {}
_counts = {}

# назви для логу
NAMES = {
    "decode": "декодування",
    "convert": "перетворення (юв->бгр, розмір, поворот)",
    "motion": "сірий кадр і рух",
    "jpeg": "джпег і запис",
    "queue_wait": "нарізка чекає чергу джеміні",
    "gemini_request": "запити джеміні (сума по потоках)",
    "thermal_pause": "пауза через перегрів",
    "thermal_slow": "гальмо через нагрів (на кадр)",
    "batch_pause": "пауза між пачками",
    "screenshots": "повні кадри знахідок",
}


def reset():
    with _lock:
        _totals.clear()
        _counts.clear()


def add(name, seconds):
    with _lock:
        _totals[name] = _totals.get(name, 0.0) + seconds
        _counts[name] = _counts.get(name, 0) + 1


def since(name, started):
    # додаю час від started (time.monotonic()) до зараз
    add(name, time.monotonic() - started)


def report(title, extra=""):
    # один рядок з усіма замірами
    with _lock:
        parts = []
        for name in _totals:
            label = NAMES.get(name, name)
            parts.append("%s=%.2fс (%d)" % (label, _totals[name], _counts[name]))
    line = "[perf] " + title
    if extra:
        line += ": " + extra
    if parts:
        line += " | " + ", ".join(parts)
    print(line, flush=True)
