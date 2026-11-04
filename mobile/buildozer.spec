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

[app]
title = LookBack
package.name = lookback
package.domain = org.manproject
source.dir = .
source.include_exts = py,kv,png,jpg,atlas
version = 1.0

requirements = python3,kivy,numpy,opencv,pillow,requests,python-dotenv,plyer,pyjnius,fpdf2,fonttools
orientation = portrait
fullscreen = 0
icon.filename = %(source.dir)s/icon.png
icon.adaptive_foreground.filename = %(source.dir)s/icon_fg.png
icon.adaptive_background.filename = %(source.dir)s/icon_bg.png

android.presplash_color = #000000
android.permissions = INTERNET,ACCESS_NETWORK_STATE,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,VIBRATE,FOREGROUND_SERVICE,FOREGROUND_SERVICE_DATA_SYNC,POST_NOTIFICATIONS
services = analysis:service.py:foreground:foregroundServiceType=dataSync
android.service_class_name = org.manproject.lookback.LookBackService
android.add_src = java_src
source.exclude_patterns = apply_patch.py,*.bak_step5
android.api = 35
android.minapi = 24
android.ndk = 27b
android.archs = arm64-v8a

p4a.hook = %(source.dir)s/p4a_hook.py
p4a.branch = develop
p4a.commit = 7af1d1325ef460def993cc7871c43d04bc877a94
[buildozer]
log_level = 2
warn_on_root = 1

# © 2026 Тимур Каленик (Timur Kalenik Corporation) — timurkalenik950@gmail.com
