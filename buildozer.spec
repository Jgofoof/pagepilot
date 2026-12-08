[app]
title = PagePilot
package.name = pagepilot
package.domain = org.pagepilot
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json
source.exclude_dirs = ui,data,logs,.github,.buildozer,bin,tests
source.exclude_patterns = cli.py
version = 0.1.0
requirements = python3,kivy==2.3.0,requests==2.31.0,urllib3==1.26.18,charset-normalizer,idna,certifi
orientation = portrait
fullscreen = 0
android.permissions = INTERNET
android.api = 33
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = False

[buildozer]
log_level = 2
warn_on_root = 1
