"""Configuración persistente del programa."""
import os
import threading

from . import utils

DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

DEFAULT_CAPTURE_EXT = ("zip rar 7z tar gz bz2 xz iso img bin exe msi apk dmg pdf doc docx xls xlsx "
                       "ppt pptx epub mp3 flac wav m4a mp4 mkv avi mov wmv webm torrent")

DEFAULTS = {
    "base_dir": os.path.join(utils.downloads_dir(), "Velox"),
    "use_category_folders": True,
    "connections": 8,
    "max_concurrent": 3,
    "speed_limit_kbps": 0,          # 0 = sin límite
    "max_retries": 0,               # 0 = reintentar siempre (nunca se pierde la descarga)
    "timeout": 30,
    "user_agent": DEFAULT_UA,
    "show_dialog_on_capture": True,
    "notify_on_complete": True,
    "sound_on_complete": True,
    "clipboard_monitor": False,
    "start_with_windows": False,
    "browser_capture": True,
    "capture_all": True,
    "capture_extensions": DEFAULT_CAPTURE_EXT,
    "min_capture_kb": 0,
    "check_updates": True,          # buscar versiones nuevas en GitHub
    "last_update_check": 0.0,
    "skipped_version": "",
    "extension_ids": "",            # ids de la extensión en los navegadores (separados por comas)
}


class Settings:
    def __init__(self, path=None):
        self.path = path or os.path.join(utils.app_data_dir(), "settings.json")
        self._lock = threading.Lock()
        self._d = dict(DEFAULTS)
        data = utils.read_json(self.path)
        if isinstance(data, dict):
            for k, v in data.items():
                if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
                    self._d[k] = v

    def __getitem__(self, key):
        with self._lock:
            return self._d[key]

    def get(self, key, default=None):
        with self._lock:
            return self._d.get(key, default)

    def all(self):
        with self._lock:
            return dict(self._d)

    def update(self, **kw):
        with self._lock:
            for k, v in kw.items():
                if k in DEFAULTS:
                    self._d[k] = v
            data = dict(self._d)
        utils.write_json_atomic(self.path, data)

    def capture_extensions(self):
        return sorted({e.strip(" .").lower() for e in self["capture_extensions"].replace(",", " ").split() if e.strip(" .")})
