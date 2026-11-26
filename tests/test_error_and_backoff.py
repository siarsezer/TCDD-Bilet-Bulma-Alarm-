import datetime
import logging
import os
import random
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.errors import (
    BrowserSessionError,
    CAT_BROWSER,
    CAT_NETWORK,
    CAT_PARSE,
    CAT_RATE_LIMIT,
    CAT_VERIFICATION,
    NetworkOrServerError,
    PageParseError,
    RateLimitError,
    VerificationRequiredError,
    classify_page_state,
    extract_net_error,
    make_classified_error,
)
from src.human import compute_backoff_sleep
from src.logging_setup import save_debug_snapshot, setup_logging
from src.util import validate_config

TODAY = datetime.date(2026, 11, 26)
STATIONS = {"Eskişehir": 1, "İstanbul(Söğütlüçeşme)": 2}

NORMAL_TCDD_HEAD = """
<html><head>
<title>TCDD Tren Biletleri | Hızlı ve Güvenli Yolculuk</title>
<script id="cf-turnstile-script" src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"></script>
</head>
"""


def make_cfg(**overrides):
    cfg = dict(
        binis_istasyon_adi="Eskişehir",
        inis_istasyon_adi="İstanbul(Söğütlüçeşme)",
        date="2026-12-03",
        check_specific_hour=False,
        hour="10:06",
        sleep_time=60,
        target_wagons=["ekonomi"],
    )
    cfg.update(overrides)
    return SimpleNamespace(**cfg)


# ---------------------------------------------------------------- sayfa sınıflandırma

def test_in_app_captcha_overlay_classified_as_verification():
    html = NORMAL_TCDD_HEAD + """
    <body>
      <input id="fromTrainInput" />
      <div data-captcha-overlay="" style="display: flex;">Güvenlik Doğrulaması</div>
    </body></html>
    """
    cat, _ = classify_page_state(html_source=html, title="TCDD Tren Biletleri")
    assert cat == CAT_VERIFICATION


def test_hidden_overlay_and_turnstile_head_script_do_not_false_trigger():
    html = NORMAL_TCDD_HEAD + """
    <body>
      <input id="fromTrainInput" />
      <div data-captcha-overlay="" style="display: none;">Güvenlik Doğrulaması</div>
    </body></html>
    """
    cat, _ = classify_page_state(html_source=html, title="TCDD Tren Biletleri")
    assert cat == CAT_PARSE  # doğrulama değil; zaman aşımı bayrağıyla birleşirse NETWORK olur

    err = make_classified_error("Sonuç bekleniyor", html_source=html, title="TCDD Tren Biletleri", timeout=True)
    assert isinstance(err, NetworkOrServerError)
    assert err.keep_browser is True


def test_full_page_challenge_classified_as_verification():
    html = '<html><head><title>Just a moment...</title></head><body><div id="challenge-running"></div></body></html>'
    err = make_classified_error("Ana sayfa", html_source=html, title="Just a moment...")
    assert isinstance(err, VerificationRequiredError)
    assert err.category == CAT_VERIFICATION
    assert err.keep_browser is True


def test_rate_limit_429_and_1015_classified_as_rate_limit():
    html = "<html><head><title>Access denied | Error 1015</title></head><body>You are being rate limited</body></html>"
    err = make_classified_error("Sorgu", html_source=html, title="Error 1015")
    assert isinstance(err, RateLimitError)
    assert err.category == CAT_RATE_LIMIT
    assert err.keep_browser is True


def test_chrome_net_errors_and_5xx_classified_as_network():
    assert extract_net_error("unknown error: net::ERR_INTERNET_DISCONNECTED") == "ERR_INTERNET_DISCONNECTED"

    err_net = make_classified_error(
        "Ana sayfa",
        html_source="<html><body>ERR_CONNECTION_TIMED_OUT</body></html>",
        url="chrome-error://chromewebdata/",
    )
    assert isinstance(err_net, NetworkOrServerError)

    err_503 = make_classified_error(
        "Ana sayfa",
        html_source="<html><head><title>503 Service Unavailable</title></head><body>503 Service Unavailable</body></html>",
        title="503 Service Unavailable",
    )
    assert isinstance(err_503, NetworkOrServerError)

    err_blank = make_classified_error("Ana sayfa", html_source="", url="about:blank")
    assert isinstance(err_blank, NetworkOrServerError)


def test_unknown_dom_classified_as_parse_and_only_browser_error_drops_session():
    err = make_classified_error(
        "Ana sayfa",
        html_source="<html><head><title>Yeni Tasarım</title></head><body><main>Farklı yapı</main></body></html>",
        title="Yeni Tasarım",
    )
    assert isinstance(err, PageParseError)
    assert err.keep_browser is True

    browser_err = BrowserSessionError("Oturum koptu")
    assert browser_err.category == CAT_BROWSER
    assert browser_err.keep_browser is False


# ---------------------------------------------------------------- üstel geri çekilme ve soğuma

def test_backoff_normal_when_no_failures():
    rng = random.Random(10)
    vals = [compute_backoff_sleep(rng, base_sleep=60, jitter=0.3, failures=0) for _ in range(100)]
    assert all(60 <= v <= 78 for v in vals)


def test_backoff_exponential_and_capped_for_network_errors():
    rng = random.Random(11)
    assert compute_backoff_sleep(rng, 60, jitter=0, failures=1, category=CAT_NETWORK, max_backoff=900) == 120
    assert compute_backoff_sleep(rng, 60, jitter=0, failures=2, category=CAT_NETWORK, max_backoff=900) == 240
    assert compute_backoff_sleep(rng, 60, jitter=0, failures=3, category=CAT_NETWORK, max_backoff=900) == 480
    assert compute_backoff_sleep(rng, 60, jitter=0, failures=4, category=CAT_NETWORK, max_backoff=900) == 900
    assert compute_backoff_sleep(rng, 60, jitter=0, failures=8, category=CAT_PARSE, max_backoff=900) == 900


def test_cooldown_applied_for_verification_and_rate_limit():
    rng = random.Random(12)
    w1 = compute_backoff_sleep(rng, 60, jitter=0, failures=1, category=CAT_VERIFICATION, max_backoff=900, cooldown=600)
    w2 = compute_backoff_sleep(rng, 60, jitter=0, failures=2, category=CAT_RATE_LIMIT, max_backoff=900, cooldown=600)
    assert w1 == 600
    assert w2 == 900


# ---------------------------------------------------------------- debug rotasyonu ve loglama

def test_debug_snapshot_rotation_keeps_newest_pairs(tmp_path):
    debug_dir = str(tmp_path / "debug")
    os.makedirs(debug_dir, exist_ok=True)
    # Yönetilmeyen manuel dosya silinmemeli
    manual_file = tmp_path / "debug" / "notlar.txt"
    manual_file.write_text("korunmalı", encoding="utf-8")

    base_time = datetime.datetime(2026, 11, 26, 16, 0, 0)
    created = []
    for i in range(5):
        base = save_debug_snapshot(
            debug_dir,
            category="Network",
            png_writer=lambda p: open(p, "wb").write(b"PNG"),
            html_content=f"<html>{i}</html>",
            max_snapshots=3,
            now=base_time + datetime.timedelta(seconds=i * 10),
        )
        created.append(os.path.basename(base))

    files = sorted(os.listdir(debug_dir))
    assert "notlar.txt" in files
    # Son 3 çift (6 dosya) + 1 manuel dosya = 7 dosya kalmalı
    assert len(files) == 7
    for kept in created[-3:]:
        assert f"{kept}.png" in files and f"{kept}.html" in files
    for pruned in created[:2]:
        assert f"{pruned}.png" not in files and f"{pruned}.html" not in files


def test_setup_logging_creates_rotating_utf8_log(tmp_path):
    log_dir = str(tmp_path / "logs")
    log_path = setup_logging(log_dir=log_dir, log_file="test.log")
    logging.info("Türkçe karakter testi: ğüşıöç İSTANBUL")
    for h in list(logging.getLogger().handlers):
        h.flush()
        h.close()
    logging.getLogger().handlers.clear()

    content = open(log_path, "r", encoding="utf-8").read()
    assert "Türkçe karakter testi: ğüşıöç İSTANBUL" in content


# ---------------------------------------------------------------- yeni config doğrulama kuralları

def test_validate_config_enforces_min_sleep_and_backoff_bounds():
    assert any("sleep_time" in e for e in validate_config(make_cfg(sleep_time=15), today=TODAY, stations=STATIONS))
    assert any(
        "max_backoff_seconds" in e
        for e in validate_config(make_cfg(sleep_time=60, max_backoff_seconds=30), today=TODAY, stations=STATIONS)
    )
    assert any(
        "cooldown_seconds" in e
        for e in validate_config(make_cfg(cooldown_seconds=10), today=TODAY, stations=STATIONS)
    )
    assert any(
        "persist_session" in e
        for e in validate_config(make_cfg(persist_session="evet"), today=TODAY, stations=STATIONS)
    )
    assert any(
        "max_debug_snapshots" in e
        for e in validate_config(make_cfg(max_debug_snapshots=0), today=TODAY, stations=STATIONS)
    )
