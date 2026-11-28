import sys
import io

sys.dont_write_bytecode = True
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import html
import logging
import random
import time

import config
from src.errors import (
    CATEGORY_LABELS_TR,
    CAT_BROWSER,
    CAT_RATE_LIMIT,
    CAT_VERIFICATION,
    ScrapeError,
)
from src.functions import run_check
from src.human import compute_backoff_sleep
from src.logging_setup import setup_logging
from src.scraper import TCDDScraper
from src.telegram_notifier import send_telegram_message
from src.util import validate_config


def send_alert(text):
    return send_telegram_message(config.telegram_bot_token, config.telegram_chat_id, text)


def main():
    log_path = setup_logging()

    errors = validate_config(config)
    if errors:
        logging.error("config.py içinde düzeltilmesi gereken ayarlar var:")
        for err in errors:
            logging.error(f"  - {err}")
        return 1

    headless = getattr(config, "headless_browser", False)
    captcha_wait = getattr(config, "captcha_wait_seconds", 300)
    alert_threshold = getattr(config, "failure_alert_threshold", 3)
    humanize = getattr(config, "humanize", True)
    sleep_jitter = getattr(config, "sleep_jitter", 0.3) if humanize else 0
    max_backoff = getattr(config, "max_backoff_seconds", 900)
    cooldown = getattr(config, "cooldown_seconds", 600)
    persist_session = getattr(config, "persist_session", True)
    profile_dir = getattr(config, "browser_profile_dir", ".chrome_profile")
    auto_refresh_session = getattr(config, "auto_refresh_session", False)
    session_timeout = getattr(config, "session_timeout", 60)
    max_debug_snapshots = getattr(config, "max_debug_snapshots", 10)
    rng = random.Random()

    state = {"captcha_alerted": False}

    def on_captcha():
        if not state["captcha_alerted"]:
            state["captcha_alerted"] = True
            send_alert(
                "⚠️ <b>TCDD güvenlik doğrulaması istiyor.</b>\n"
                f"Bilgisayardaki Chrome penceresinde doğrulamayı tamamlayın ({captcha_wait} sn bekleniyor)."
            )

    logging.info(f"TCDD Bilet Bulucu Başlatıldı (log dosyası: {log_path}).")
    scraper = None
    notified = {}
    failures = 0
    failure_alerted = False
    rate_limit_alerted = False
    check_no = 0

    try:
        while True:
            check_no += 1
            t0 = time.monotonic()
            category = None
            logging.info(f"[Tur #{check_no}] Sorgu başlatılıyor...")

            try:
                if scraper is None or not scraper.is_session_alive():
                    if scraper is not None:
                        scraper.quit()
                    scraper = TCDDScraper(
                        headless=headless,
                        captcha_wait=captcha_wait,
                        on_captcha=on_captcha,
                        humanize=humanize,
                        persist_session=persist_session,
                        profile_dir=profile_dir,
                        max_debug_snapshots=max_debug_snapshots,
                        auto_refresh_session=auto_refresh_session,
                        session_timeout=session_timeout,
                    )

                run_check(scraper, notified)
                elapsed = time.monotonic() - t0
                logging.info(f"[Tur #{check_no}] Sorgu tamamlandı (süre={elapsed:.1f}s).")

                if failure_alerted or rate_limit_alerted:
                    send_alert("✅ <b>TCDD sorgusu normale döndü.</b>\nBilet kontrolleri kaldığı yerden devam ediyor.")

                failures = 0
                failure_alerted = False
                rate_limit_alerted = False
                state["captcha_alerted"] = False

            except Exception as e:
                elapsed = time.monotonic() - t0
                failures += 1

                if isinstance(e, ScrapeError):
                    category = e.category
                    keep_browser = e.keep_browser
                    ctx_parts = []
                    if e.url:
                        ctx_parts.append(f"url={e.url}")
                    if e.title:
                        ctx_parts.append(f"title='{e.title[:60]}'")
                    ctx = f" ({', '.join(ctx_parts)})" if ctx_parts else ""
                    logging.error(
                        f"[Tur #{check_no}] [{category}] Sorgu başarısız "
                        f"(ardışık={failures}, süre={elapsed:.1f}s): {e}{ctx}"
                    )
                else:
                    category = CAT_BROWSER
                    keep_browser = False
                    logging.exception(
                        f"[Tur #{check_no}] [UNEXPECTED] Beklenmeyen hata "
                        f"(ardışık={failures}, süre={elapsed:.1f}s)"
                    )

                # Oturumu koru: yalnızca tarayıcı gerçekten çöktüğünde kapatıp yeniden aç
                if scraper is not None:
                    if not keep_browser or not scraper.is_session_alive():
                        logging.warning("Tarayıcı oturumu kapandı/geçersiz; sonraki turda yeniden başlatılacak.")
                        scraper.quit()
                        scraper = None
                    else:
                        logging.info("Mevcut tarayıcı oturumu ve çerezler korunuyor.")

                # Hata kategorisine göre kontrollü bildirim
                if category == CAT_RATE_LIMIT:
                    if not rate_limit_alerted:
                        rate_limit_alerted = send_alert(
                            "⏳ <b>TCDD hız sınırı (Rate Limit) algılandı.</b>\n"
                            f"Oturum korunarak ~{cooldown // 60} dk soğuma süresine geçiliyor."
                        )
                elif category == CAT_VERIFICATION:
                    if not failure_alerted:
                        failure_alerted = send_alert(
                            "⏸️ <b>Güvenlik doğrulaması süresi içinde tamamlanmadı.</b>\n"
                            f"Tarayıcı açık bırakıldı; ~{cooldown // 60} dk soğuma sonrası tekrar denenecek."
                        )
                elif failures >= alert_threshold and not failure_alerted:
                    cat_label = CATEGORY_LABELS_TR.get(category, category)
                    failure_alerted = send_alert(
                        f"⚠️ <b>TCDD sorgusu {failures} kez üst üste başarısız oldu.</b>\n"
                        f"<b>Kategori:</b> {html.escape(cat_label)}\n"
                        f"<b>Son hata:</b> {html.escape(str(e))[:300]}"
                    )

            wait_s = compute_backoff_sleep(
                rng,
                config.sleep_time,
                jitter=sleep_jitter,
                failures=failures,
                category=category,
                max_backoff=max_backoff,
                cooldown=cooldown,
            )
            if failures == 0:
                logging.info(f"Sonraki sorgu için {wait_s:.0f} saniye bekleniyor...")
            elif category in (CAT_VERIFICATION, CAT_RATE_LIMIT):
                logging.info(f"[{category}] Soğuma süresi: {wait_s:.0f} saniye ({wait_s / 60:.1f} dk) bekleniyor...")
            else:
                logging.info(f"[{category}] Geri çekilme (backoff): {wait_s:.0f} saniye bekleniyor...")
            time.sleep(wait_s)

    except KeyboardInterrupt:
        logging.info("Kullanıcı tarafından durduruldu.")
    finally:
        if scraper is not None:
            scraper.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
