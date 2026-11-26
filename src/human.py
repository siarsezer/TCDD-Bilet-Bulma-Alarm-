"""İnsan benzeri fare/klavye girdisi: eğri fare yolları, değişken tuş aralıkları ve beklemeler.

Yol ve gecikme üretimi saf fonksiyonlardır (rng dışarıdan verilir), tarayıcı olmadan test edilebilir.
"""

import math
import random
import time

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

from .errors import CAT_RATE_LIMIT, CAT_VERIFICATION

_RECT_JS = """
const r = arguments[0].getBoundingClientRect();
return [r.left, r.top, r.width, r.height, window.innerWidth, window.innerHeight];
"""

# Verilen nokta gerçekten bu öğeye (ya da ona bağlı <label>'a) mı denk geliyor?
_HIT_JS = """
const el = arguments[0], t = document.elementFromPoint(arguments[1], arguments[2]);
if (!t) return false;
if (el.contains(t)) return true;
const label = t.closest('label');
return !!label && label.control === el;
"""


# ---------------------------------------------------------------- saf fonksiyonlar

def human_delay(rng, lo, hi):
    """[lo, hi] aralığında, çoğunlukla alt uca yakın, ara sıra uzun (log-normal) bir süre döndürür."""
    if hi <= lo:
        return lo
    return lo + (hi - lo) * min(rng.lognormvariate(0, 0.5) / 3.0, 1.0)


def jittered_sleep(rng, base, jitter):
    """Sorgular arası bekleme: base ile base * (1 + jitter) arasında; base'in altına inmez."""
    if not jitter or jitter <= 0:
        return base
    return rng.uniform(base, base * (1 + jitter))


def compute_backoff_sleep(
    rng,
    base_sleep,
    jitter=0.3,
    failures=0,
    category=None,
    max_backoff=900,
    cooldown=600,
):
    """Sorgu sonucuna göre bir sonraki tur için beklenecek süreyi (saniye) hesaplar.

    - Başarılı sorgu (failures <= 0): normal jittered_sleep(base_sleep, jitter)
    - RATE_LIMIT veya VERIFICATION: en az cooldown (örn. 600 sn) tabanlı soğuma süresi
    - NETWORK / PARSE / BROWSER: base_sleep * 2^min(failures, 4), max_backoff ile sınırlı
    """
    if failures <= 0:
        return jittered_sleep(rng, base_sleep, jitter)

    if category in (CAT_RATE_LIMIT, CAT_VERIFICATION):
        floor = max(cooldown, base_sleep)
        ceiling = max(max_backoff, floor)
        wait = min(ceiling, floor * (2 ** min(failures - 1, 2)))
        return jittered_sleep(rng, wait, jitter)

    wait = min(max_backoff, base_sleep * (2 ** min(failures, 4)))
    return jittered_sleep(rng, wait, jitter)


def _clamp(value, lo, hi):
    return max(lo, min(hi, value))


def target_point(rng, rect):
    """Öğenin içinde, merkeze yakın ama her seferinde farklı bir nokta (kutunun %20-%80'i)."""
    left, top, width, height = rect
    fx = _clamp(rng.gauss(0.5, 0.12), 0.2, 0.8)
    fy = _clamp(rng.gauss(0.5, 0.12), 0.2, 0.8)
    return left + width * fx, top + height * fy


def bezier_path(rng, start, end, viewport=None):
    """start -> end arası eğri fare yolu: [(x, y, süre_ms), ...]. Son nokta tam olarak end'dir.

    Kübik Bezier eğrisi, başta/sonda yavaşlama ve ±1 px titreme kullanır.
    viewport=(genişlik, yükseklik) verilirse noktalar pencere içine kırpılır.
    """
    (x0, y0), (x3, y3) = start, end
    dist = math.hypot(x3 - x0, y3 - y0)
    if dist < 1:
        return [(int(round(x3)), int(round(y3)), rng.randint(20, 60))]

    steps = int(_clamp(dist / rng.uniform(18, 35), 8, 40))
    # Kontrol noktaları: doğrunun 1/3 ve 2/3'ünde, dikey yönde rastgele sapmış.
    nx, ny = -(y3 - y0) / dist, (x3 - x0) / dist
    bend1 = rng.uniform(-0.25, 0.25) * dist
    bend2 = rng.uniform(-0.25, 0.25) * dist
    x1, y1 = x0 + (x3 - x0) / 3 + nx * bend1, y0 + (y3 - y0) / 3 + ny * bend1
    x2, y2 = x0 + 2 * (x3 - x0) / 3 + nx * bend2, y0 + 2 * (y3 - y0) / 3 + ny * bend2

    total_ms = rng.uniform(350, 900) * (1 + dist / 1500)
    points = []
    for i in range(1, steps + 1):
        t = i / steps
        t = t * t * (3 - 2 * t)  # başta ve sonda yavaşla
        u = 1 - t
        x = u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3
        y = u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3
        if i < steps:
            x += rng.uniform(-1, 1)
            y += rng.uniform(-1, 1)
        else:
            x, y = x3, y3
        if viewport:
            x = _clamp(x, 0, viewport[0] - 1)
            y = _clamp(y, 0, viewport[1] - 1)
        duration = max(8, int(total_ms / steps * rng.uniform(0.6, 1.4)))
        points.append((int(round(x)), int(round(y)), duration))
    return points


def mouse_path(rng, start, end, viewport=None):
    """bezier_path gibi; uzun mesafelerde ara sıra hedefi biraz aşıp geri düzeltir."""
    dist = math.hypot(end[0] - start[0], end[1] - start[1])
    if dist > 200 and rng.random() < 0.15:
        over = rng.uniform(8, 25)
        ox = end[0] + (end[0] - start[0]) / dist * over
        oy = end[1] + (end[1] - start[1]) / dist * over
        if viewport:
            ox = _clamp(ox, 0, viewport[0] - 1)
            oy = _clamp(oy, 0, viewport[1] - 1)
        first = bezier_path(rng, start, (ox, oy), viewport)
        return first + bezier_path(rng, first[-1][:2], end, viewport)
    return bezier_path(rng, start, end, viewport)


def key_timings(rng, text):
    """Her karakter için (basılı tutma_sn, sonraki tuşa kadar bekleme_sn) listesi."""
    timings = []
    for ch in text:
        hold = rng.uniform(0.04, 0.12)
        gap = human_delay(rng, 0.06, 0.22)
        if ch == " " or rng.random() < 0.06:  # kelime arası / ara sıra duraksama
            gap += rng.uniform(0.15, 0.45)
        timings.append((hold, gap))
    return timings


def scroll_chunks(rng, delta):
    """delta pikseli, 80-160 px'lik tekerlek adımlarına böler (işaret korunur, toplam = delta)."""
    delta = int(delta)
    sign = 1 if delta >= 0 else -1
    remaining = abs(delta)
    chunks = []
    while remaining > 0:
        step = min(remaining, rng.randint(80, 160))
        chunks.append(sign * step)
        remaining -= step
    return chunks


# ---------------------------------------------------------------- tarayıcı sürücüsü

class Humanizer:
    def __init__(self, driver, rng=None):
        self.driver = driver
        self.rng = rng or random.Random()
        self._pos = None  # son bilinen fare konumu (pencere koordinatı)

    def pause(self, lo, hi=None):
        time.sleep(human_delay(self.rng, lo, lo * 1.8 if hi is None else hi))

    def _rect(self, el):
        left, top, width, height, vw, vh = self.driver.execute_script(_RECT_JS, el)
        return (left, top, width, height), (vw, vh)

    def scroll_to(self, el):
        """Öğe pencerenin orta bandında değilse tekerlekle, parça parça kaydırır."""
        rect, (vw, vh) = self._rect(el)
        center_y = rect[1] + rect[3] / 2
        if vh * 0.15 <= center_y <= vh * 0.85:
            return
        target_y = vh * self.rng.uniform(0.4, 0.6)
        for chunk in scroll_chunks(self.rng, center_y - target_y):
            ActionChains(self.driver).scroll_by_amount(0, chunk).perform()
            time.sleep(self.rng.uniform(0.02, 0.09))
        self.pause(0.15, 0.4)

    def move_to(self, el):
        """Fareyi öğenin içindeki rastgele bir noktaya eğri bir yoldan götürür.

        Nokta görünür ve gerçekten bu öğeye aitse (x, y) döner; değilse (öğe gizli,
        pencere dışında ya da üstü başka bir şeyle kapalı) None döner ve fare oynatılmaz.
        """
        self.scroll_to(el)
        rect, viewport = self._rect(el)
        if rect[2] < 2 or rect[3] < 2:
            return None
        x, y = target_point(self.rng, rect)
        if not (0 <= x < viewport[0] and 0 <= y < viewport[1]):
            return None
        if not self.driver.execute_script(_HIT_JS, el, x, y):
            return None

        if self._pos is None:
            self._pos = (self.rng.uniform(0, viewport[0] - 1), self.rng.uniform(0, viewport[1] - 1))
        chain = ActionChains(self.driver)
        pointer = chain.w3c_actions.pointer_action.source
        for px, py, duration in mouse_path(self.rng, self._pos, (x, y), viewport):
            pointer.create_pointer_move(duration=duration, x=px, y=py, origin="viewport")
        chain.perform()
        self._pos = (int(round(x)), int(round(y)))
        return self._pos

    def click(self, el):
        """Öğeye gidip gerçek fare tıklaması yapar. Tıklayamadıysa False döner (çağıran yedeğe düşebilir)."""
        if self.move_to(el) is None:
            return False
        self.pause(0.08, 0.3)
        hold = self.rng.uniform(0.04, 0.12)
        ActionChains(self.driver).click_and_hold().pause(hold).release().perform()
        return True

    def type_text(self, text):
        """Odaktaki alana metni tuş tuş, değişken aralıklarla yazar."""
        chain = ActionChains(self.driver)
        for ch, (hold, gap) in zip(text, key_timings(self.rng, text)):
            chain.key_down(ch).pause(hold).key_up(ch).pause(gap)
        chain.perform()

    def press(self, key):
        hold = self.rng.uniform(0.04, 0.12)
        ActionChains(self.driver).key_down(key).pause(hold).key_up(key).perform()

    def clear_field(self):
        """Odaktaki alanı Ctrl+A, Delete ile temizler."""
        hold = self.rng.uniform(0.05, 0.15)
        ActionChains(self.driver).key_down(Keys.CONTROL).pause(hold).send_keys("a").pause(hold).key_up(
            Keys.CONTROL
        ).perform()
        self.pause(0.05, 0.2)
        self.press(Keys.DELETE)
