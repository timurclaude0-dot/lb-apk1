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

# thermal_guard.py - захист від перегріву телефона (крок 6)
# 1. температура батареї через ACTION_BATTERY_CHANGED, опитую раз на кілька секунд
# 2. ThermalGuard: стани ok / slow / pause з гістерезисом
# 3. перевірка мобільної мережі (потрібен ACCESS_NETWORK_STATE)
# 4. тексти для статусів (ua/en)
# пороги в константах нижче

import os
import threading
import time

# ---------- пороги і паузи ----------

BATTERY_SLOW_TEMP_C = 38.0         # з цієї температури працюю повільніше
BATTERY_PAUSE_TEMP_C = 42.0        # з цієї температури пауза з повідомленням
BATTERY_RESUME_TEMP_C = 40.0       # з паузи виходжу, коли охололо до цього
BATTERY_HYSTERESIS_C = 1.0         # запас для slow -> ok
BATTERY_POLL_INTERVAL_SEC = 3.0    # датчик читаю не частіше цього

SLOW_FRAME_DELAY_SEC = 0.15        # пауза на кожен кадр у стані slow
BATCH_PAUSE_SEC = 0.4              # пауза після кожної пачки (стан ok)
BATCH_PAUSE_SLOW_MULTIPLIER = 3.0  # у стані slow пауза між пачками довша в стільки разів
MAX_PAUSE_SEC = 600.0              # максимум у паузі
PAUSE_OVERRIDE_SEC = 120.0         # після MAX_PAUSE_SEC стільки тримаю slow, а не pause

# нижче цієї температури зі slow повертаюсь в ok
SLOW_OFF_TEMP_C = BATTERY_SLOW_TEMP_C - BATTERY_HYSTERESIS_C

STATE_OK = "ok"
STATE_SLOW = "slow"
STATE_PAUSE = "pause"


# ---------- андроїд: батарея і мережа ----------

def _is_android():
    if "ANDROID_ARGUMENT" in os.environ:
        return True
    if "ANDROID_PRIVATE" in os.environ:
        return True
    return False


def _get_context():
    # беру активіті, а якщо її нема - сервіс
    from jnius import autoclass
    try:
        context = autoclass("org.kivy.android.PythonActivity").mActivity
        if context is not None:
            return context
    except Exception:
        pass
    return autoclass("org.kivy.android.PythonService").mService


def read_battery_temp_c():
    # температура батареї в градусах, або None (не андроїд, нема датчика, помилка)
    if not _is_android():
        return None
    try:
        from jnius import autoclass
        IntentFilter = autoclass("android.content.IntentFilter")
        Intent = autoclass("android.content.Intent")
        context = _get_context()
        intent_filter = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
        intent = context.registerReceiver(None, intent_filter)
        if intent is None:
            return None
        # андроїд віддає десяті долі градуса
        raw = intent.getIntExtra("temperature", -1)
        if raw <= 0:
            return None
        return raw / 10.0
    except Exception as error:
        print(f"[log] не вдалось прочитати температуру батареї: {error}")
        return None


def is_mobile_network():
    # True, якщо зараз мобільна мережа (не вайфай і не езернет)
    # при помилці - не мобільна
    if not _is_android():
        return False
    try:
        from jnius import autoclass
        Context = autoclass("android.content.Context")
        NetworkCapabilities = autoclass("android.net.NetworkCapabilities")
        manager = _get_context().getSystemService(Context.CONNECTIVITY_SERVICE)
        network = manager.getActiveNetwork()
        if network is None:
            return False
        caps = manager.getNetworkCapabilities(network)
        if caps is None:
            return False
        if caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI):
            return False
        if caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET):
            return False
        return bool(caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR))
    except Exception as error:
        print(f"[log] не вдалось перевірити тип мережі: {error}")
        return False


# ---------- очікування ----------

def _perf(name, started):
    # заміри для логу, якщо perf_log нема - нічого не пишу
    try:
        import perf_log
        perf_log.since(name, started)
    except Exception:
        pass


def _stopped(is_cancelled):
    # is_cancelled може бути None, тоді стопу нема
    if is_cancelled is None:
        return False
    return is_cancelled()


def _sleep_cancellable(seconds, is_cancelled):
    # сплю шматочками по 0.2 с
    end = time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return
        if _stopped(is_cancelled):
            return
        time.sleep(min(left, 0.2))


# ---------- вибір стану за температурою ----------

def _state_after_pause(temp):
    # з паузи виходжу тільки коли охололо до BATTERY_RESUME_TEMP_C
    if temp > BATTERY_RESUME_TEMP_C:
        return STATE_PAUSE
    if temp >= SLOW_OFF_TEMP_C:
        return STATE_SLOW
    return STATE_OK


def _state_after_slow(temp):
    if temp < SLOW_OFF_TEMP_C:
        return STATE_OK
    return STATE_SLOW


def _state_after_ok(temp):
    if temp >= BATTERY_SLOW_TEMP_C:
        return STATE_SLOW
    return STATE_OK


class ThermalGuard:
    # on_state(new_state, temp_c) викликається тільки при зміні стану,
    # з будь-якого потоку (нарізка або потоки запитів)
    def __init__(self, on_state=None, read_temp=read_battery_temp_c):
        self._on_state = on_state
        self._read_temp = read_temp
        self._lock = threading.Lock()
        self._state = STATE_OK
        self.temp = None
        self._last_poll = None
        self._override_until = 0.0

    def _next_state(self, temp, now):
        if temp >= BATTERY_PAUSE_TEMP_C:
            new_state = STATE_PAUSE
        elif self._state == STATE_PAUSE:
            new_state = _state_after_pause(temp)
        elif self._state == STATE_SLOW:
            new_state = _state_after_slow(temp)
        else:
            new_state = _state_after_ok(temp)

        # після довгої паузи якийсь час pause не ставлю
        if new_state == STATE_PAUSE and now < self._override_until:
            new_state = STATE_SLOW
        return new_state

    def _time_to_poll(self, now):
        if self._last_poll is None:
            return True
        return now - self._last_poll >= BATTERY_POLL_INTERVAL_SEC

    def _call_on_state(self, new_state, temp):
        # викликаю поза локом
        if self._on_state is None:
            return
        try:
            self._on_state(new_state, temp)
        except Exception as error:
            print(f"[log] on_state впав, йду далі: {error}")

    def state(self):
        changed = False
        new_state = None
        temp = None
        with self._lock:
            now = time.monotonic()
            if self._time_to_poll(now):
                self._last_poll = now
                temp = self._read_temp()
                if temp is not None:
                    self.temp = temp
                    new_state = self._next_state(temp, now)
                    if new_state != self._state:
                        self._state = new_state
                        changed = True
            current = self._state
        if changed:
            self._call_on_state(new_state, temp)
        return current

    def _give_up_pause(self):
        # стояв у паузі занадто довго: переходжу в slow і на якийсь час забороняю pause
        changed = False
        with self._lock:
            self._override_until = time.monotonic() + PAUSE_OVERRIDE_SEC
            if self._state == STATE_PAUSE:
                self._state = STATE_SLOW
                changed = True
            temp = self.temp
        if changed:
            self._call_on_state(STATE_SLOW, temp)

    def wait_if_hot(self, is_cancelled=None):
        # стою, поки стан pause. стоп і MAX_PAUSE_SEC виводять з очікування
        started = time.monotonic()
        paused = False
        try:
            while self.state() == STATE_PAUSE:
                paused = True
                if _stopped(is_cancelled):
                    return
                if time.monotonic() - started > MAX_PAUSE_SEC:
                    self._give_up_pause()
                    return
                _sleep_cancellable(1.0, is_cancelled)
        finally:
            if paused:
                _perf("thermal_pause", started)

    def throttle(self, is_cancelled=None):
        # викликати з нарізки на кожен кадр: пауза, якщо гаряче, і гальмо, якщо тепло
        self.wait_if_hot(is_cancelled)
        if self.state() == STATE_SLOW:
            started = time.monotonic()
            _sleep_cancellable(SLOW_FRAME_DELAY_SEC, is_cancelled)
            _perf("thermal_slow", started)

    def batch_pause(self, is_cancelled=None):
        # пауза між пачками, довша, коли тепло
        pause = BATCH_PAUSE_SEC
        if self.state() == STATE_SLOW:
            pause = pause * BATCH_PAUSE_SLOW_MULTIPLIER
        started = time.monotonic()
        _sleep_cancellable(pause, is_cancelled)
        _perf("batch_pause", started)


# ---------- тексти ----------

_TEXTS = {
    "thermal_slow": {
        "ua": "Телефон нагрівся ({temp}°C), працюю повільніше",
        "en": "Phone is warming up ({temp}°C), slowing down",
    },
    "thermal_pause": {
        "ua": "Телефон перегрівся ({temp}°C), пауза, чекаю поки охолоне",
        "en": "Phone is too hot ({temp}°C), paused until it cools down",
    },
    "net_mobile_warning": {
        "ua": "Зараз увімкнена мобільна мережа. Аналіз надсилає багато кадрів і витратить трафік. Продовжити?",
        "en": "You are on mobile data. The analysis uploads many frames and will use your data plan. Continue?",
    },
}


def has_text(key):
    return key in _TEXTS


def text(key, language="ua", **kwargs):
    variants = _TEXTS[key]
    template = variants.get(language)
    if template is None:
        template = variants["ua"]
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return template

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com