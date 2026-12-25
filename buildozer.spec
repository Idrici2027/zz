[app]

title = Z
package.name = z
package.domain = org.agentz
source.dir = .
source.include_exts = py,md,ttf,txt
source.exclude_dirs = .git,.venv,venv,tests,tools,bin,.buildozer,__pycache__
version = 0.1.0
requirements = python3==3.12.3,hostpython3==3.12.3,kivy==2.3.1,pyjnius,android,openssl,certifi
orientation = portrait
fullscreen = 0

# SDL2 references BLUETOOTH_CONNECT (introduced in API 31); keep API 27 as the install minimum.
android.api = 31
android.minapi = 27
android.ndk = 28c
# Galaxy J7 Prime (SM-G610F) runs a 32-bit Android system on a 64-bit CPU.
# cryptography is not packaged: AES-GCM uses the Android platform cipher.
android.archs = armeabi-v7a
android.permissions = INTERNET, READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE
android.allow_backup = False
# Use the Kivy-2.3.1-compatible p4a revision with the tracked pip/venv compatibility patch.
p4a.branch = develop
p4a.commit = 58d21141f17c889bf8585f5665921d72028f8831
p4a.source_dir = .buildozer/android/platform/p4a-source

# Keep p4a-generated native glue as packaging infrastructure only.
# Kivy is a UI/runtime dependency, not an AI or agent framework.

[buildozer]
log_level = 2
warn_on_root = 1
