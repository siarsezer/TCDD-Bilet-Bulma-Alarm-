"""Harici oturum çerezi sağlayıcısı.

Doğrulama (VERIFICATION) durumu oluştuğunda `TCDDScraper`, yapılandırmada
`auto_refresh_session = True` ise `fetch_session_cookies(url, timeout)`
fonksiyonunu çağırır ve dönen çerezleri mevcut Selenium oturumuna enjekte eder.
"""

import logging
import requests
from patchright.sync_api import sync_playwright
from pypasser.antibot import cloudflare

logger = logging.getLogger(__name__)


def fetch_session_cookies(url, timeout=60):
    """Hedef URL için oturum çerezlerini alır ve requests ile doğrular.

    Parametreler:
        url (str): Oturum yenilenecek hedef URL.
        timeout (int | float): Sağlayıcı çağrısı için zaman aşımı süresi (saniye).

    Dönüş:
        dict: {
            "cookies": list[dict],  # Selenium driver.add_cookie() uyumlu çerez listesi
            "user_agent": str,      # User-Agent dizesi
            "ok": bool,             # Geçerli oturum verisi döndürüldüyse True
        }
    """
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=False)
            page = browser.new_page()
            page.goto(url, wait_until="commit", timeout=int(timeout * 1000))
            result = cloudflare.solve(page, timeout=timeout)
            browser.close()

        if not result or not getattr(result, "is_solved", False):
            return {"cookies": [], "user_agent": "", "ok": False}

        raw_cookies = result.cookies
        if isinstance(raw_cookies, dict):
            cookie_dict = raw_cookies
            cookies = [{"name": k, "value": v} for k, v in raw_cookies.items()]
        else:
            cookies = list(raw_cookies)
            cookie_dict = {
                c["name"]: c["value"]
                for c in cookies
                if "name" in c and "value" in c
            }

        headers = {"User-Agent": result.user_agent}
        response = requests.get(url, cookies=cookie_dict, headers=headers, timeout=30)
        if response.status_code != 200:
            logger.warning("Çerez doğrulaması başarısız (HTTP %s).", response.status_code)
            return {"cookies": [], "user_agent": result.user_agent, "ok": False}

        return {
            "cookies": cookies,
            "user_agent": result.user_agent,
            "ok": bool(cookies),
        }
    except Exception as exc:
        logger.warning("Oturum çerezi alınamadı: %r", exc)
        return {"cookies": [], "user_agent": "", "ok": False}