"""Konsol + dönen dosya loglaması ve kotalı debug ekran görüntüsü/HTML kaydı."""

import datetime
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import sys

from .util import BASE_DIR

DEFAULT_LOG_DIR = os.path.join(BASE_DIR, "logs")
_SNAPSHOT_RE = re.compile(r"^(\d{8}_\d{6}(?:_\d+)?)_[a-z0-9_]+\.(png|html)$", re.IGNORECASE)


def setup_logging(
    log_dir=None,
    log_file="tcdd_alarm.log",
    max_bytes=2_000_000,
    backup_count=3,
    level=logging.INFO,
):
    """Kök logger'ı hem stdout hem de dönen dosya (RotatingFileHandler) ile yapılandırır."""
    log_dir = log_dir or DEFAULT_LOG_DIR
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, log_file)

    fmt = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)

    # Önceki handler'ları temizle (tekrarlı çağrılarda çift satır oluşmasın)
    for h in list(root.handlers):
        root.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(fmt)
    root.addHandler(console_handler)

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    return log_path


def _sanitize_slug(category):
    slug = re.sub(r"[^a-z0-9_]+", "_", (category or "error").lower()).strip("_")
    return slug or "error"


def prune_debug_snapshots(debug_dir, max_snapshots=10):
    """Zaman damgalı debug çiftlerinden en yeni max_snapshots adedini tutup eskileri siler."""
    if max_snapshots < 1 or not os.path.isdir(debug_dir):
        return []

    groups = {}
    for fname in os.listdir(debug_dir):
        match = _SNAPSHOT_RE.match(fname)
        if not match:
            continue
        stem = os.path.splitext(fname)[0]
        groups.setdefault(stem, []).append(os.path.join(debug_dir, fname))

    sorted_stems = sorted(groups.keys(), reverse=True)
    removed = []
    for old_stem in sorted_stems[max_snapshots:]:
        for path in groups[old_stem]:
            try:
                os.remove(path)
                removed.append(path)
            except OSError:
                pass
    return removed


def save_debug_snapshot(
    debug_dir,
    category,
    png_writer=None,
    html_content=None,
    max_snapshots=10,
    now=None,
):
    """Hata anındaki PNG ve HTML çıktısını zaman damgalı kaydeder ve eski kayıtları temizler.

    Kaydedilen dosya taban adını (uzantısız yol) döndürür.
    """
    os.makedirs(debug_dir, exist_ok=True)
    now = now or datetime.datetime.now()
    ts = now.strftime("%Y%m%d_%H%M%S")
    slug = _sanitize_slug(category)

    stem = f"{ts}_{slug}"
    counter = 1
    while (
        os.path.exists(os.path.join(debug_dir, f"{stem}.png"))
        or os.path.exists(os.path.join(debug_dir, f"{stem}.html"))
    ):
        stem = f"{ts}_{counter:02d}_{slug}"
        counter += 1

    base_path = os.path.join(debug_dir, stem)
    if png_writer is not None:
        png_writer(f"{base_path}.png")
    if html_content is not None:
        with open(f"{base_path}.html", "w", encoding="utf-8") as f:
            f.write(html_content)

    prune_debug_snapshots(debug_dir, max_snapshots=max_snapshots)
    return base_path
