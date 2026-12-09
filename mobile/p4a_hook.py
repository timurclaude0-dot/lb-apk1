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
# вставляю windowSplashScreenBackground у тему KivySupportCutout
# сплеш на андроїд 12+ з моїм темно-синім фоном
# екран "Loading..." не чіпаю, його малює PythonActivity.java з android.presplash_color *щоб не забути*
#
# як підключити в buildozer.spec:
#   p4a.hook = %(source.dir)s/p4a_hook.py

__author__ = "Тимур Каленик (Timur Kalenik)"
__email__ = "timurkalenik950@gmail.com"
__copyright__ = "© 2026 Тимур Каленик (Timur Kalenik Corporation)"
__license__ = "Усі права захищено; див. файл LICENSE"

import re
from os import makedirs
from os.path import exists, join

# має збігатись з icon_bg.png
SPLASH_BG_COLOR = "#061533"


def _ensure_service_manifest(toolchain):
    # перевірка типу форграунд-сервісу в маніфесті (андроїд 14+)
    # якщо типу нема - дописую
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


# біла іконка сповіщення (рамка і об'єктив як у лого), прозорий фон
# назва файлу = RESULT_ICON_NAME у service.py
NOTIFICATION_ICON_NAME = "ic_stat_lookback"
NOTIFICATION_ICON_XML = """<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="24dp"
    android:height="24dp"
    android:viewportWidth="24"
    android:viewportHeight="24">
    <path
        android:strokeColor="#FFFFFFFF"
        android:strokeWidth="1.8"
        android:strokeLineCap="round"
        android:strokeLineJoin="round"
        android:pathData="M3,8V5.5A2.5,2.5 0,0 1,5.5,3H8M16,3h2.5A2.5,2.5 0,0 1,21,5.5V8M21,16v2.5A2.5,2.5 0,0 1,18.5,21H16M8,21H5.5A2.5,2.5 0,0 1,3,18.5V16" />
    <path
        android:strokeColor="#FFFFFFFF"
        android:strokeWidth="1.8"
        android:pathData="M12,6.9A5.1,5.1 0,1 1,11.99,6.9Z" />
    <path
        android:fillColor="#FFFFFFFF"
        android:pathData="M12,9.6A2.4,2.4 0,1 1,11.99,9.6Z" />
</vector>
"""


def _add_notification_icon(toolchain):
    # кладу іконку сповіщення в res/drawable
    drawable_dir = join(toolchain._dist.dist_dir, "src", "main", "res", "drawable")
    makedirs(drawable_dir, exist_ok=True)
    path = join(drawable_dir, NOTIFICATION_ICON_NAME + ".xml")
    with open(path, "w", encoding="utf-8") as f:
        f.write(NOTIFICATION_ICON_XML)
    print("[p4a_hook] notification icon written to %s" % path)


def before_apk_assemble(toolchain):
    # ф-ція хука перед збіркою апк, не забути її
    # три правки: маніфест сервісу, сплеш і іконка сповіщення
    _ensure_service_manifest(toolchain)
    _patch_splash(toolchain)
    _add_notification_icon(toolchain)


def _patch_splash(toolchain):
    res_dir = join(toolchain._dist.dist_dir, "src", "main", "res")
    strings_xml = join(res_dir, "values", "strings.xml")

    with open(strings_xml, "r", encoding="utf-8") as f:
        content = f.read()

    if "windowSplashScreenBackground" in content:
        return  # вже пропатчено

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