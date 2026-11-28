import datetime
import difflib
import json
import os
import re

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIN_SLEEP_TIME = 30


def load_stations():
    with open(os.path.join(BASE_DIR, "stations.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def tr_fold(text):
    """Türkçe büyük/küçük harf ve noktalı/noktasız i farklarını yok sayarak karşılaştırma için sadeleştirir."""
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i")
    return text.lower().replace("̇", "").strip()


def validate_config(cfg, today=None, stations=None):
    """config.py değerlerini kontrol eder. Hata mesajlarının listesini döndürür (boşsa ayarlar geçerli)."""
    errors = []
    today = today or datetime.date.today()
    if stations is None:
        stations = load_stations()

    for label, name in (("binis_istasyon_adi", cfg.binis_istasyon_adi), ("inis_istasyon_adi", cfg.inis_istasyon_adi)):
        if name not in stations:
            close = difflib.get_close_matches(name, stations.keys(), n=3, cutoff=0.5)
            hint = f" Şunu mu demek istediniz: {', '.join(close)}?" if close else ""
            errors.append(f"{label} = '{name}' stations.json içinde yok.{hint}")
    if cfg.binis_istasyon_adi == cfg.inis_istasyon_adi:
        errors.append("Biniş ve iniş istasyonu aynı olamaz.")

    try:
        date = datetime.datetime.strptime(cfg.date, "%Y-%m-%d").date()
        if date < today:
            errors.append(f"date = '{cfg.date}' geçmiş bir tarih (bugün {today.isoformat()}).")
    except (TypeError, ValueError):
        errors.append(f"date = '{cfg.date}' geçersiz. Biçim YYYY-AA-GG olmalı, örn: '2026-12-03'.")

    if cfg.check_specific_hour:
        hour = getattr(cfg, "hour", "")
        if not isinstance(hour, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hour):
            errors.append(f"hour = '{hour}' geçersiz. Biçim SS:DD olmalı, örn: '10:06'.")

    sleep_time = getattr(cfg, "sleep_time", None)
    if isinstance(sleep_time, bool) or not isinstance(sleep_time, (int, float)) or sleep_time < MIN_SLEEP_TIME:
        errors.append(
            f"sleep_time = '{sleep_time}' geçersiz. Sunucu yükünü önlemek için en az {MIN_SLEEP_TIME} saniye olmalı."
        )

    sleep_jitter = getattr(cfg, "sleep_jitter", 0.3)
    if isinstance(sleep_jitter, bool) or not isinstance(sleep_jitter, (int, float)) or not 0 <= sleep_jitter <= 2:
        errors.append(f"sleep_jitter = '{sleep_jitter}' geçersiz. 0 ile 2 arasında bir sayı olmalı, örn: 0.3.")

    max_backoff = getattr(cfg, "max_backoff_seconds", 900)
    min_backoff = sleep_time if (not isinstance(sleep_time, bool) and isinstance(sleep_time, (int, float)) and sleep_time >= MIN_SLEEP_TIME) else MIN_SLEEP_TIME
    if isinstance(max_backoff, bool) or not isinstance(max_backoff, (int, float)) or max_backoff < min_backoff:
        errors.append(f"max_backoff_seconds = '{max_backoff}' geçersiz. En az {min_backoff} olmalı.")

    cooldown = getattr(cfg, "cooldown_seconds", 600)
    if isinstance(cooldown, bool) or not isinstance(cooldown, (int, float)) or cooldown < 60:
        errors.append(f"cooldown_seconds = '{cooldown}' geçersiz. En az 60 saniye olmalı.")

    if not isinstance(getattr(cfg, "humanize", True), bool):
        errors.append("humanize True ya da False olmalı.")

    if not isinstance(getattr(cfg, "persist_session", True), bool):
        errors.append("persist_session True ya da False olmalı.")

    if not isinstance(getattr(cfg, "auto_refresh_session", False), bool):
        errors.append("auto_refresh_session True ya da False olmalı.")

    session_timeout = getattr(cfg, "session_timeout", 60)
    if isinstance(session_timeout, bool) or not isinstance(session_timeout, (int, float)) or session_timeout <= 0:
        errors.append(f"session_timeout = '{session_timeout}' geçersiz. Pozitif bir sayı (saniye) olmalı.")

    max_snapshots = getattr(cfg, "max_debug_snapshots", 10)
    if isinstance(max_snapshots, bool) or not isinstance(max_snapshots, int) or max_snapshots < 1:
        errors.append(f"max_debug_snapshots = '{max_snapshots}' geçersiz. Pozitif bir tam sayı olmalı.")

    target_wagons = getattr(cfg, "target_wagons", [])
    if not isinstance(target_wagons, (list, tuple)) or not all(isinstance(t, str) and t.strip() for t in target_wagons):
        errors.append("target_wagons bir metin listesi olmalı, örn: ['ekonomi', 'business'].")

    return errors
