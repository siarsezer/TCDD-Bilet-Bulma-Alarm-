"""Yapılandırılmış hata sınıfları ve sayfa durumu teşhis yardımcıları.

Doğrulama ekranı (CAPTCHA/Turnstile), hız sınırı (HTTP 429 / Rate Limit),
ağ/sunucu hataları, sayfa ayrıştırma (DOM) hataları ve tarayıcı oturum kopmaları
birbirinden ayrılarak oturumun gereksiz yere kapatılması önlenir.
"""

import re

CAT_VERIFICATION = "VERIFICATION"
CAT_RATE_LIMIT = "RATE_LIMIT"
CAT_NETWORK = "NETWORK"
CAT_PARSE = "PARSE"
CAT_BROWSER = "BROWSER"

CATEGORY_LABELS_TR = {
    CAT_VERIFICATION: "Güvenlik Doğrulaması",
    CAT_RATE_LIMIT: "Hız Sınırı (Rate Limit)",
    CAT_NETWORK: "Bağlantı / Sunucu Hatası",
    CAT_PARSE: "Sayfa Yapısı / Ayrıştırma Hatası",
    CAT_BROWSER: "Tarayıcı Oturum Hatası",
}

_CHROME_NET_ERRORS = (
    "ERR_INTERNET_DISCONNECTED",
    "ERR_CONNECTION_TIMED_OUT",
    "ERR_CONNECTION_RESET",
    "ERR_CONNECTION_REFUSED",
    "ERR_CONNECTION_CLOSED",
    "ERR_CONNECTION_ABORTED",
    "ERR_NAME_NOT_RESOLVED",
    "ERR_NETWORK_CHANGED",
    "ERR_ADDRESS_UNREACHABLE",
    "ERR_SSL_PROTOCOL_ERROR",
    "ERR_TIMED_OUT",
    "DNS_PROBE_FINISHED",
)

_RATE_LIMIT_MARKERS = (
    "error 1015",
    "you are being rate limited",
    "429 too many requests",
    "too many requests",
    "çok fazla istek",
    "istek sınırı",
)

_CHALLENGE_TITLE_MARKERS = (
    "just a moment",
    "bir dakika lütfen",
    "attention required",
    "security check",
    "güvenlik kontrolü",
)

_CHALLENGE_HTML_MARKERS = (
    'id="challenge-running"',
    'id="challenge-error-title"',
    'id="cf-challenge-running"',
    "cf-browser-verification",
    "/cdn-cgi/challenge-platform/",
)

_SERVER_ERROR_MARKERS = (
    "502 bad gateway",
    "503 service unavailable",
    "504 gateway time-out",
    "504 gateway timeout",
    "500 internal server error",
    "error 520",
    "error 521",
    "error 522",
    "error 523",
    "error 524",
    "bakım çalışması",
    "sistem bakımda",
)

# TCDD'nin uygulama içi doğrulama katmanı (<div data-captcha-overlay ...>)
# display: none olmayan açık bir overlay etiketi arar.
_VISIBLE_OVERLAY_RE = re.compile(
    r"<div\b[^>]*\bdata-captcha-overlay\b(?![^>]*display\s*:\s*none)[^>]*>",
    re.IGNORECASE,
)


class ScrapeError(Exception):
    """Sorgu tamamlanamadı. 'Boş yer yok' anlamına gelmez."""

    category = CAT_PARSE
    keep_browser = True

    def __init__(self, message, *, category=None, keep_browser=None, url=None, title=None):
        super().__init__(message)
        if category is not None:
            self.category = category
        if keep_browser is not None:
            self.keep_browser = keep_browser
        self.url = url
        self.title = title


class VerificationRequiredError(ScrapeError):
    """TCDD veya koruma katmanı güvenlik doğrulaması istedi ve süre içinde tamamlanmadı."""

    category = CAT_VERIFICATION
    keep_browser = True


# Geriye dönük uyumluluk
CaptchaRequired = VerificationRequiredError


class RateLimitError(ScrapeError):
    """Sunucu hız sınırı / geçici erişim kısıtlaması (HTTP 429 / 1015) uyguladı."""

    category = CAT_RATE_LIMIT
    keep_browser = True


class NetworkOrServerError(ScrapeError):
    """Ağ bağlantısı koptu, sunucu 5xx hatası döndü ya da yanıt zaman aşımına uğradı."""

    category = CAT_NETWORK
    keep_browser = True


class PageParseError(ScrapeError):
    """Sayfa yüklendi ancak beklenen TCDD form/sefer öğeleri okunamadı."""

    category = CAT_PARSE
    keep_browser = True


class BrowserSessionError(ScrapeError):
    """Tarayıcı penceresi kapandı veya WebDriver oturumu koptu; yeniden başlatılmalı."""

    category = CAT_BROWSER
    keep_browser = False


ERROR_CLASS_BY_CATEGORY = {
    CAT_VERIFICATION: VerificationRequiredError,
    CAT_RATE_LIMIT: RateLimitError,
    CAT_NETWORK: NetworkOrServerError,
    CAT_PARSE: PageParseError,
    CAT_BROWSER: BrowserSessionError,
}


def extract_net_error(text):
    """Metin içinde bilinen bir tarayıcı ağ hata kodu varsa döndürür, yoksa None."""
    if not text:
        return None
    upper = text.upper()
    for code in _CHROME_NET_ERRORS:
        if code in upper:
            return code
    if "NET::ERR_" in upper:
        match = re.search(r"NET::(ERR_[A-Z0-9_]+)", upper)
        if match:
            return match.group(1)
    return None


def classify_page_state(html_source="", title="", url="", has_captcha_overlay=False):
    """Sayfa kaynağını, başlığını ve URL'sini inceleyerek (kategori, açıklama) döndürür.

    Normal TCDD sayfalarında <head> içinde Cloudflare Turnstile script'i her zaman
    yüklü olduğundan, salt script varlığı doğrulama engeli sayılmaz; gerçek overlay
    veya tam sayfa geçiş ekranı kontrol edilir.
    """
    src = html_source or ""
    lower_src = src.lower()
    lower_title = (title or "").lower()
    lower_url = (url or "").lower()

    # 1. Tarayıcı ağ hatası sayfası
    net_code = extract_net_error(src) or extract_net_error(url)
    if lower_url.startswith("chrome-error://") or net_code:
        detail = f" ({net_code})" if net_code else ""
        return CAT_NETWORK, f"Tarayıcı ağ bağlantısı hatası algılandı{detail}."

    # 2. Boş sayfa / tamamlanmamış yükleme
    stripped = re.sub(r"\s+", "", lower_src)
    if lower_url == "about:blank" or stripped in ("", "<html><head></head><body></body></html>"):
        return CAT_NETWORK, "Sayfa boş döndü (bağlantı tamamlanamadı)."

    # 3. Hız sınırı (HTTP 429 / Error 1015)
    if any(m in lower_src or m in lower_title for m in _RATE_LIMIT_MARKERS):
        return CAT_RATE_LIMIT, "Sunucu hız sınırı / geçici erişim kısıtlaması (Rate Limit) algılandı."
    if "access denied" in lower_title and "cloudflare" in lower_src:
        return CAT_RATE_LIMIT, "Erişim kısıtlaması (Access Denied) sayfası algılandı."

    # 4. Güvenlik doğrulaması (uygulama içi modal veya tam sayfa geçiş ekranı)
    if has_captcha_overlay or _VISIBLE_OVERLAY_RE.search(src):
        return CAT_VERIFICATION, "TCDD güvenlik doğrulaması ekranı açık."

    has_tcdd_app = ("fromtraininput" in lower_src) or ("accordionsefer" in lower_src)
    if not has_tcdd_app:
        if any(m in lower_title for m in _CHALLENGE_TITLE_MARKERS) or any(
            m in lower_src for m in _CHALLENGE_HTML_MARKERS
        ):
            return CAT_VERIFICATION, "Tam sayfa güvenlik doğrulaması ekranı algılandı."

        # 5. Sunucu 5xx / bakım sayfası
        for marker in _SERVER_ERROR_MARKERS:
            if marker in lower_src or marker in lower_title:
                return CAT_NETWORK, f"TCDD sunucu/bakım hatası algılandı ({marker})."

    # 6. Sayfa yüklü ama beklenen öğe yok / yapı uyumsuzluğu
    return CAT_PARSE, "Sayfa yüklendi ancak beklenen TCDD öğeleri bulunamadı."


def make_classified_error(prefix, html_source="", title="", url="", has_captcha_overlay=False, timeout=False):
    """Sayfa durumunu sınıflandırıp uygun ScrapeError alt sınıfı örneğini oluşturur."""
    category, reason = classify_page_state(
        html_source=html_source,
        title=title,
        url=url,
        has_captcha_overlay=has_captcha_overlay,
    )
    # Zaman aşımında beklenen TCDD uygulaması zaten ekrandaysa (ör. sonuç XHR'ı geciktiyse)
    # bunu DOM bozulması değil ağ/yanıt gecikmesi olarak sınıflandır.
    if timeout and category == CAT_PARSE:
        lower_src = (html_source or "").lower()
        if "fromtraininput" in lower_src or "accordionsefer" in lower_src:
            category = CAT_NETWORK
            reason = "TCDD sunucusundan sefer yanıtı süresi içinde gelmedi."

    cls = ERROR_CLASS_BY_CATEGORY.get(category, ScrapeError)
    msg = f"{prefix}: {reason}" if prefix else reason
    return cls(msg, url=url or None, title=title or None)
