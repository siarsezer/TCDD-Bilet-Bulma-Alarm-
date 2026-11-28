import datetime
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

from selenium.common.exceptions import WebDriverException

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src.errors import VerificationRequiredError
from src.scraper import CAPTCHA_SELECTOR, HOME_URL, TCDDScraper
from src.session_provider import fetch_session_cookies
from src.util import validate_config

TODAY = datetime.date(2026, 11, 26)
STATIONS = {"Eskişehir": 1, "İstanbul(Söğütlüçeşme)": 2}

CHALLENGE_HTML = (
    '<html><head><title>Just a moment...</title></head>'
    '<body><div id="challenge-running"></div></body></html>'
)
NORMAL_HTML = (
    '<html><head><title>TCDD Tren Biletleri</title></head>'
    '<body><input id="fromTrainInput" /></body></html>'
)


def make_cfg(**overrides):
    cfg = dict(
        binis_istasyon_adi="Eskişehir",
        inis_istasyon_adi="İstanbul(Söğütlüçeşme)",
        date="2026-12-03",
        check_specific_hour=False,
        hour="10:06",
        sleep_time=60,
        target_wagons=["ekonomi"],
        auto_refresh_session=False,
        session_timeout=60,
    )
    cfg.update(overrides)
    return SimpleNamespace(**cfg)


def make_mock_driver(
    *,
    page_source=CHALLENGE_HTML,
    title="Just a moment...",
    url="https://ebilet.tcddtasimacilik.gov.tr/",
    overlay_visible=False,
):
    driver = MagicMock()
    driver.page_source = page_source
    driver.title = title
    driver.current_url = url
    driver.window_handles = ["win-1"]

    state = {"overlay_visible": overlay_visible}

    def find_elements(by, selector):
        if selector == CAPTCHA_SELECTOR and state["overlay_visible"]:
            el = MagicMock()
            el.is_displayed.return_value = True
            return [el]
        return []

    driver.find_elements.side_effect = find_elements
    driver._state = state
    return driver


def make_scraper(driver, **kwargs):
    defaults = dict(
        headless=True,
        captcha_wait=5,
        humanize=False,
        persist_session=False,
        auto_refresh_session=True,
        session_timeout=45,
    )
    defaults.update(kwargs)
    with patch.object(TCDDScraper, "_launch_driver", return_value=driver):
        return TCDDScraper(**defaults)


# ---------------------------------------------------------------- session_provider arayüzü

def test_fetch_session_cookies_contract():
    fake_result = MagicMock(
        is_solved=True,
        cookies={"cf_clearance": "test_token"},
        user_agent="TestAgent/1.0",
    )
    fake_response = MagicMock(status_code=200)

    with (
        patch("src.session_provider.sync_playwright"),
        patch("src.session_provider.cloudflare.solve", return_value=fake_result),
        patch("src.session_provider.requests.get", return_value=fake_response),
    ):
        res = fetch_session_cookies("https://ebilet.tcddtasimacilik.gov.tr", 30)
        res_default = fetch_session_cookies("https://ebilet.tcddtasimacilik.gov.tr")

    assert set(res.keys()) == {"cookies", "user_agent", "ok"}
    assert res["ok"] is True
    assert res["cookies"] == [{"name": "cf_clearance", "value": "test_token"}]
    assert res["user_agent"] == "TestAgent/1.0"
    assert res_default == res


# ---------------------------------------------------------------- config ve validate_config

def test_validate_config_auto_refresh_session_and_session_timeout():
    assert validate_config(make_cfg(auto_refresh_session=True, session_timeout=30), today=TODAY, stations=STATIONS) == []
    assert validate_config(make_cfg(auto_refresh_session=False, session_timeout=12.5), today=TODAY, stations=STATIONS) == []

    for bad_bool in ("evet", 1, 0, None):
        errs = validate_config(make_cfg(auto_refresh_session=bad_bool), today=TODAY, stations=STATIONS)
        assert any("auto_refresh_session" in e for e in errs), f"Beklenen hata yok: {bad_bool!r}"

    for bad_timeout in (0, -10, True, False, "60", None):
        errs = validate_config(make_cfg(session_timeout=bad_timeout), today=TODAY, stations=STATIONS)
        assert any("session_timeout" in e for e in errs), f"Beklenen hata yok: {bad_timeout!r}"

    assert isinstance(config.auto_refresh_session, bool)
    assert not isinstance(config.session_timeout, bool) and config.session_timeout > 0
    assert validate_config(config, today=TODAY, stations=STATIONS) == []


# ---------------------------------------------------------------- scraper VERIFICATION -> oturum yenileme

def test_verification_full_page_injects_cookies_and_refreshes():
    driver = make_mock_driver()

    def clear_on_refresh():
        driver.page_source = NORMAL_HTML
        driver.title = "TCDD Tren Biletleri"

    driver.refresh.side_effect = clear_on_refresh

    cookies = [
        {"name": "cf_clearance", "value": "tok123", "domain": ".tcddtasimacilik.gov.tr", "path": "/"},
        {"name": "JSESSIONID", "value": "sid456"},
    ]
    mock_provider = MagicMock(return_value={"cookies": cookies, "user_agent": "Mozilla/5.0", "ok": True})

    scraper = make_scraper(driver, headless=True, auto_refresh_session=True, session_timeout=45)
    with patch("src.scraper.fetch_session_cookies", mock_provider):
        assert scraper._handle_captcha() is True

    mock_provider.assert_called_once_with("https://ebilet.tcddtasimacilik.gov.tr/", 45)
    assert driver.add_cookie.call_args_list == [call(cookies[0]), call(cookies[1])]
    driver.refresh.assert_called_once_with()


def test_verification_in_app_overlay_triggers_session_refresh():
    driver = make_mock_driver(
        page_source=NORMAL_HTML,
        title="TCDD Tren Biletleri",
        overlay_visible=True,
    )

    def clear_overlay():
        driver._state["overlay_visible"] = False

    driver.refresh.side_effect = clear_overlay

    mock_provider = MagicMock(
        return_value={"cookies": [{"name": "session_tok", "value": "abc"}], "user_agent": "UA", "ok": True}
    )
    scraper = make_scraper(
        driver,
        headless=True,
        auto_refresh_session=True,
        session_timeout=20,
        session_provider=mock_provider,
    )

    assert scraper._handle_captcha() is True
    mock_provider.assert_called_once_with("https://ebilet.tcddtasimacilik.gov.tr/", 20)
    driver.add_cookie.assert_called_once_with({"name": "session_tok", "value": "abc"})
    driver.refresh.assert_called_once_with()


def test_verification_provider_ok_false_does_not_inject_and_raises_in_headless():
    driver = make_mock_driver()
    mock_provider = MagicMock(return_value={"cookies": [], "user_agent": "", "ok": False})
    scraper = make_scraper(driver, headless=True, auto_refresh_session=True, session_provider=mock_provider)

    try:
        scraper._handle_captcha()
        assert False, "VerificationRequiredError bekleniyordu"
    except VerificationRequiredError:
        pass

    mock_provider.assert_called_once()
    driver.add_cookie.assert_not_called()
    driver.refresh.assert_not_called()


def test_verification_provider_empty_cookies_does_not_refresh():
    driver = make_mock_driver()
    mock_provider = MagicMock(return_value={"cookies": [], "user_agent": "Mozilla/5.0", "ok": True})
    scraper = make_scraper(driver, headless=True, auto_refresh_session=True, session_provider=mock_provider)

    try:
        scraper._handle_captcha()
        assert False, "VerificationRequiredError bekleniyordu"
    except VerificationRequiredError:
        pass

    driver.add_cookie.assert_not_called()
    driver.refresh.assert_not_called()


def test_verification_provider_exception_falls_back_cleanly():
    driver = make_mock_driver()
    mock_provider = MagicMock(side_effect=RuntimeError("sağlayıcı erişilemiyor"))
    scraper = make_scraper(driver, headless=True, auto_refresh_session=True, session_provider=mock_provider)

    try:
        scraper._handle_captcha()
        assert False, "VerificationRequiredError bekleniyordu"
    except VerificationRequiredError:
        pass

    driver.add_cookie.assert_not_called()
    driver.refresh.assert_not_called()


def test_verification_still_visible_after_refresh_falls_back():
    driver = make_mock_driver()
    mock_provider = MagicMock(
        return_value={"cookies": [{"name": "cf_clearance", "value": "stale"}], "user_agent": "", "ok": True}
    )
    scraper = make_scraper(driver, headless=True, auto_refresh_session=True, session_provider=mock_provider)

    try:
        scraper._handle_captcha()
        assert False, "VerificationRequiredError bekleniyordu"
    except VerificationRequiredError:
        pass

    driver.add_cookie.assert_called_once_with({"name": "cf_clearance", "value": "stale"})
    driver.refresh.assert_called_once_with()


def test_auto_refresh_disabled_skips_provider():
    driver = make_mock_driver()
    mock_provider = MagicMock(
        return_value={"cookies": [{"name": "cf_clearance", "value": "tok"}], "user_agent": "", "ok": True}
    )
    scraper = make_scraper(driver, headless=True, auto_refresh_session=False)

    with patch("src.scraper.fetch_session_cookies", mock_provider):
        try:
            scraper._handle_captcha()
            assert False, "VerificationRequiredError bekleniyordu"
        except VerificationRequiredError:
            pass

    mock_provider.assert_not_called()
    driver.add_cookie.assert_not_called()
    driver.refresh.assert_not_called()


def test_cookie_normalization_and_partial_add_cookie_failure():
    driver = make_mock_driver()

    def clear_on_refresh():
        driver.page_source = NORMAL_HTML
        driver.title = "TCDD Tren Biletleri"

    driver.refresh.side_effect = clear_on_refresh

    def add_cookie_side_effect(c):
        if c["name"] == "bad_domain":
            raise WebDriverException("invalid cookie domain")

    driver.add_cookie.side_effect = add_cookie_side_effect

    raw_cookies = [
        {"value": "missing_name"},
        "not_a_dict",
        {"name": "bad_domain", "value": "v1", "expires": 1893456000.9, "sameSite": "no_restriction"},
        {"name": "sid", "value": "xyz", "path": "/", "sameSite": "Lax", "extraField": "ignored"},
    ]
    mock_provider = MagicMock(return_value={"cookies": raw_cookies, "user_agent": "", "ok": True})
    scraper = make_scraper(driver, headless=True, auto_refresh_session=True, session_provider=mock_provider)

    assert scraper._handle_captcha() is True
    assert driver.add_cookie.call_args_list == [
        call({"name": "bad_domain", "value": "v1", "expiry": 1893456000}),
        call({"name": "sid", "value": "xyz", "path": "/", "sameSite": "Lax"}),
    ]
    driver.refresh.assert_called_once_with()


def test_fallback_home_url_when_current_url_non_http():
    driver = make_mock_driver(url="about:blank", overlay_visible=True)

    def clear_overlay():
        driver._state["overlay_visible"] = False
        driver.page_source = NORMAL_HTML
        driver.title = "TCDD Tren Biletleri"

    driver.refresh.side_effect = clear_overlay

    mock_provider = MagicMock(
        return_value={"cookies": [{"name": "tok", "value": "1"}], "user_agent": "", "ok": True}
    )
    scraper = make_scraper(
        driver,
        headless=True,
        auto_refresh_session=True,
        session_timeout=30,
        session_provider=mock_provider,
    )

    assert scraper._handle_captcha() is True
    mock_provider.assert_called_once_with(HOME_URL, 30)


def test_diagnose_and_raise_recovers_via_session_refresh():
    driver = make_mock_driver()

    def clear_on_refresh():
        driver.page_source = NORMAL_HTML
        driver.title = "TCDD Tren Biletleri"

    driver.refresh.side_effect = clear_on_refresh

    mock_provider = MagicMock(
        return_value={"cookies": [{"name": "cf_clearance", "value": "fresh"}], "user_agent": "", "ok": True}
    )
    scraper = make_scraper(driver, headless=True, auto_refresh_session=True, session_provider=mock_provider)

    assert scraper._diagnose_and_raise("Ana sayfa yüklenemedi") is True
    driver.add_cookie.assert_called_once_with({"name": "cf_clearance", "value": "fresh"})
    driver.refresh.assert_called_once_with()