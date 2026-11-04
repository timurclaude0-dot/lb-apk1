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

# хук для пітон-фор-андроїд білда
# вставляю windowSplashScreenBackground у тему, яку п4а дає PythonActivity
# (KivySupportCutout), щоб системний сплеш на андроїд 12+ малювався
# з моїм темно-синім фоном, а не з дефолтним темним
# андроїд малює фон адаптивної іконки тільки коли бачить достатній контраст,
# а мій синій надто схожий на дефолтний темний, тому його пропускало
# чіпаю саме windowSplashScreenBackground, а не windowBackground,
# щоб не зачепити свій екран "Loading..." *щоб не забути*
# його малює PythonActivity.java з android.presplash_color, це інший механізм
#
# як підключити в buildozer.spec:
#   p4a.hook = %(source.dir)s/p4a_hook.py

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import re
from os.path import exists, join

# має збігатись з icon_bg.png
SPLASH_BG_COLOR = "#061533"


def _ensure_service_manifest(toolchain):
    # сторож для фонового аналізу: android 14+ вимагає тип foreground-сервісу в маніфесті,
    # а на android.api = 35 сервіс без типу падає при старті. p4a цей тип уже вміє
    # (services = ...:foregroundServiceType=dataSync), тут тільки перевірка і запасна правка,
    # якщо в маніфест щось не потрапило
    manifest_path = join(toolchain._dist.dist_dir, "src", "main", "AndroidManifest.xml")
    if not exists(manifest_path):
        print("[p4a_hook] WARNING: AndroidManifest.xml not found at %s" % manifest_path)
        return

    with open(manifest_path, "r", encoding="utf-8") as f:
        content = f.read()
    original = content

    service_tag = re.search(r'<service\b[^>]*\.ServiceAnalysis"[^>]*?/?>', content)
    if service_tag is None:
        print("[p4a_hook] WARNING: ServiceAnalysis not found in manifest (services = ... in buildozer.spec?)")
    elif "foregroundServiceType" not in service_tag.group(0):
        tag = service_tag.group(0)
        fixed = tag.replace("<service", '<service android:foregroundServiceType="dataSync"', 1)
        content = content.replace(tag, fixed, 1)
        print("[p4a_hook] foregroundServiceType=dataSync added to ServiceAnalysis")

    for permission in ("FOREGROUND_SERVICE", "FOREGROUND_SERVICE_DATA_SYNC", "POST_NOTIFICATIONS"):
        needle = 'android:name="android.permission.%s"' % permission
        if needle not in content:
            content = content.replace(
                "<application", '<uses-permission %s />\n    <application' % needle, 1)
            print("[p4a_hook] uses-permission %s added" % permission)

    if content != original:
        with open(manifest_path, "w", encoding="utf-8") as f:
            f.write(content)


def before_apk_assemble(toolchain):
    # ф-ція хука перед збіркою апк, не забути її
    # дві незалежні правки: маніфест сервісу (вище) і сплеш (нижче)
    _ensure_service_manifest(toolchain)
    _patch_splash(toolchain)


def _patch_splash(toolchain):
    res_dir = join(toolchain._dist.dist_dir, "src", "main", "res")
    strings_xml = join(res_dir, "values", "strings.xml")

    with open(strings_xml, "r", encoding="utf-8") as f:
        content = f.read()

    if "windowSplashScreenBackground" in content:
        return  # вже пропатчено (повторний запуск або інкрементальна збірка)

    patched = re.sub(
        r'(<style name="KivySupportCutout">)',
        r'\1\n        <item name="android:windowSplashScreenBackground">%s</item>' % SPLASH_BG_COLOR,
        content,
        count=1,
    )

    if patched == content:
        print("[p4a_hook] WARNING: KivySupportCutout style not found, nothing patched")
        return

    with open(strings_xml, "w", encoding="utf-8") as f:
        f.write(patched)

    print("[p4a_hook] windowSplashScreenBackground=%s injected into KivySupportCutout" % SPLASH_BG_COLOR)

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com