import logging
import os
import time

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    InvalidSessionIdException,
    NoSuchElementException,
    NoSuchWindowException,
    SessionNotCreatedException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .errors import (
    BrowserSessionError,
    CAT_VERIFICATION,
    CaptchaRequired,
    ERROR_CLASS_BY_CATEGORY,
    NetworkOrServerError,
    PageParseError,
    RateLimitError,
    ScrapeError,
    VerificationRequiredError,
    classify_page_state,
    extract_net_error,
    make_classified_error,
)
from .human import Humanizer
from .logging_setup import save_debug_snapshot
from .session_provider import fetch_session_cookies
from .util import BASE_DIR, tr_fold

HOME_URL = "https://ebilet.tcddtasimacilik.gov.tr"
DEBUG_DIR = os.path.join(BASE_DIR, "debug")
RESULT_TIMEOUT = 30

CARD_SELECTOR = "#accordionSefer > div.card"
CAPTCHA_SELECTOR = "[data-captcha-overlay]"
LOADING_SELECTOR = ".vld-overlay.is-active"

__all__ = [
    "TCDDScraper",
    "ScrapeError",
    "CaptchaRequired",
    "VerificationRequiredError",
    "RateLimitError",
    "NetworkOrServerError",
    "PageParseError",
    "BrowserSessionError",
]


class TCDDScraper:
    def __init__(
        self,
        headless=True,
        captcha_wait=300,
        on_captcha=None,
        humanize=True,
        persist_session=True,
        profile_dir=".chrome_profile",
        max_debug_snapshots=10,
        auto_refresh_session=False,
        session_timeout=60,
        session_provider=None,
    ):
        self.headless = headless
        self.captcha_wait = captcha_wait
        self.on_captcha = on_captcha
        self.max_debug_snapshots = max_debug_snapshots
        self.auto_refresh_session = auto_refresh_session
        self.session_timeout = session_timeout
        self._session_provider = session_provider

        self._last_query = None
        self._last_date_display = None
        self._force_full_reload = False

        self.driver = self._launch_driver(headless=headless, persist_session=persist_session, profile_dir=profile_dir)
        self.wait = WebDriverWait(self.driver, 15)
        # humanize=False ise eski davranış: JS tıklamaları ve sabit beklemeler.
        self.human = Humanizer(self.driver) if humanize else None

    @staticmethod
    def _build_options(headless, profile_path=None):
        options = Options()
        if headless:
            options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--disable-notifications")
        if profile_path:
            options.add_argument(f"--user-data-dir={profile_path}")
        return options

    def _launch_driver(self, headless, persist_session, profile_dir):
        if persist_session and profile_dir:
            abs_profile = profile_dir if os.path.isabs(profile_dir) else os.path.join(BASE_DIR, profile_dir)
            try:
                os.makedirs(abs_profile, exist_ok=True)
                return webdriver.Chrome(options=self._build_options(headless, abs_profile))
            except (SessionNotCreatedException, WebDriverException) as e:
                logging.warning(
                    f"Kalıcı tarayıcı profili açılamadı ({type(e).__name__}); geçici profil ile devam ediliyor."
                )
        return webdriver.Chrome(options=self._build_options(headless, None))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.quit()

    def is_session_alive(self):
        """Tarayıcı penceresinin ve WebDriver bağlantısının hala aktif olup olmadığını döndürür."""
        if self.driver is None:
            return False
        try:
            handles = self.driver.window_handles
            if not handles:
                return False
            _ = self.driver.current_url
            return True
        except WebDriverException:
            return False

    def quit(self):
        if self.driver:
            try:
                self.driver.quit()
            except WebDriverException:
                pass
            self.driver = None

    # ------------------------------------------------------------------ yardımcılar

    def _safe_url(self):
        try:
            return self.driver.current_url or ""
        except WebDriverException:
            return ""

    def _safe_title(self):
        try:
            return self.driver.title or ""
        except WebDriverException:
            return ""

    def _safe_source(self):
        try:
            return self.driver.page_source or ""
        except WebDriverException:
            return ""

    def _save_debug(self, category="hata"):
        """Hata anındaki ekran görüntüsünü ve sayfa kaynağını zaman damgalı olarak debug/ klasörüne yazar."""
        if not self.is_session_alive():
            return None
        try:
            base = save_debug_snapshot(
                DEBUG_DIR,
                category=category,
                png_writer=self.driver.save_screenshot,
                html_content=self._safe_source(),
                max_snapshots=self.max_debug_snapshots,
            )
            logging.info(f"Hata kaydı oluşturuldu: {os.path.basename(base)}.(png|html)")
            return base
        except Exception as e:
            logging.debug(f"Debug dosyaları yazılamadı: {e}")
            return None

    def _pause(self, seconds):
        """Adımlar arası bekleme; insan modunda seconds ile 1.8 x seconds arasında değişir."""
        if self.human:
            self.human.pause(seconds)
        else:
            time.sleep(seconds)

    def _human_click(self, el):
        """Gerçek fare tıklaması. Öğenin üstünü doğrulama ekranı kapatıyorsa önce onun geçilmesini bekler."""
        if not self.human:
            return False
        if self.human.click(el):
            return True
        if self._handle_captcha():
            return self.human.click(el)
        return False

    def _click(self, el):
        """Gerçek fare tıklaması dener; öğe gizli ya da üstü kapalıysa JS tıklamasına düşer."""
        if not self._human_click(el):
            self.driver.execute_script("arguments[0].click();", el)

    def _wait_cell_ready(self, day_cell, timeout=10):
        """Takvim hücresi yüklenirken ('loading') fareyle tıklanamaz; insan modunda hazır olmasını bekler."""
        if not self.human:
            return
        deadline = time.time() + timeout
        while time.time() < deadline and "loading" in (day_cell.get_attribute("class") or ""):
            time.sleep(0.3)

    def _loading_active(self):
        """TCDD yükleme katmanının (.vld-overlay.is-active) görünür olup olmadığını kontrol eder."""
        try:
            return any(el.is_displayed() for el in self.driver.find_elements(By.CSS_SELECTOR, LOADING_SELECTOR))
        except StaleElementReferenceException:
            return False

    def _overlay_displayed(self):
        try:
            return any(el.is_displayed() for el in self.driver.find_elements(By.CSS_SELECTOR, CAPTCHA_SELECTOR))
        except StaleElementReferenceException:
            return False

    def _captcha_visible(self):
        if self._overlay_displayed():
            return True
        # Tam sayfa doğrulama ekranı kontrolü
        cat, _ = classify_page_state(
            html_source=self._safe_source(),
            title=self._safe_title(),
            url=self._safe_url(),
            has_captcha_overlay=False,
        )
        return cat == CAT_VERIFICATION

    @staticmethod
    def _prepare_cookie(cookie):
        """Sağlayıcıdan gelen çerez sözlüğünü Selenium add_cookie() biçimine normalize eder."""
        if not isinstance(cookie, dict):
            return None
        name = cookie.get("name")
        value = cookie.get("value")
        if not isinstance(name, str) or not name or not isinstance(value, str):
            return None

        allowed_keys = ("name", "value", "domain", "path", "secure", "httpOnly", "expiry", "sameSite")
        prepared = {k: cookie[k] for k in allowed_keys if k in cookie and cookie[k] is not None}

        if "expiry" not in prepared and "expires" in cookie and cookie["expires"] is not None:
            prepared["expiry"] = cookie["expires"]

        if "expiry" in prepared:
            try:
                prepared["expiry"] = int(prepared["expiry"])
            except (TypeError, ValueError):
                prepared.pop("expiry", None)

        if "sameSite" in prepared and prepared["sameSite"] not in ("Strict", "Lax", "None"):
            prepared.pop("sameSite", None)

        return prepared

    def _try_refresh_session(self):
        """VERIFICATION durumunda session_provider üzerinden çerez alıp oturuma enjekte eder ve sayfayı yeniler.

        Oturum yenilendi ve doğrulama ekranı kalktıysa True, aksi halde False döner.
        """
        current_url = self._safe_url()
        target_url = current_url if current_url.startswith(("http://", "https://")) else HOME_URL
        provider = self._session_provider or fetch_session_cookies

        logging.info(
            f"VERIFICATION algılandı; oturum sağlayıcı çağrılıyor "
            f"(url={target_url}, timeout={self.session_timeout}s)..."
        )
        try:
            result = provider(target_url, self.session_timeout)
        except Exception as e:
            logging.warning(f"Oturum sağlayıcı hatası ({type(e).__name__}): {e}")
            return False

        if not isinstance(result, dict) or not result.get("ok"):
            logging.info("Oturum sağlayıcı geçerli çerez döndürmedi (ok=False).")
            return False

        cookies = result.get("cookies")
        if not isinstance(cookies, list) or not cookies:
            logging.warning("Oturum sağlayıcı ok=True döndürdü ancak çerez listesi boş.")
            return False

        injected = 0
        for raw_cookie in cookies:
            prepared = self._prepare_cookie(raw_cookie)
            if not prepared:
                logging.debug(f"Geçersiz çerez kaydı atlandı: {raw_cookie!r}")
                continue
            try:
                self.driver.add_cookie(prepared)
                injected += 1
            except (InvalidSessionIdException, NoSuchWindowException):
                raise
            except WebDriverException as e:
                logging.warning(f"Çerez enjekte edilemedi ({prepared.get('name')}): {e}")

        if injected == 0:
            logging.warning("Hiçbir çerez mevcut Selenium oturumuna enjekte edilemedi.")
            return False

        logging.info(f"{injected} çerez Selenium oturumuna enjekte edildi; sayfa yenileniyor...")
        try:
            self.driver.refresh()
        except (InvalidSessionIdException, NoSuchWindowException):
            raise
        except WebDriverException as e:
            logging.warning(f"Çerez enjeksiyonu sonrası sayfa yenilenemedi: {e}")
            return False

        if not self._captcha_visible():
            logging.info("Oturum yenileme başarılı; doğrulama ekranı kalktı.")
            return True

        logging.warning("Çerez enjeksiyonu ve yenileme sonrası doğrulama ekranı hâlâ görünür.")
        return False

    def _handle_captcha(self):
        """Güvenlik doğrulaması ekrandaysa önce (etkinse) oturum yenilemeyi dener,
        gerekirse kullanıcının tamamlamasını bekler. Doğrulamayı kendisi çözmez.

        Doğrulama geçildiyse True döner.
        """
        if not self._captcha_visible():
            return False

        if self.auto_refresh_session and self._try_refresh_session():
            return True

        if self.headless:
            raise VerificationRequiredError(
                "TCDD güvenlik doğrulaması istiyor. Gizli (headless) modda tamamlanamaz; "
                "config.py içinde headless_browser = False yapın.",
                url=self._safe_url(),
                title=self._safe_title(),
            )

        logging.warning(
            f"TCDD güvenlik doğrulaması istiyor. Açık Chrome penceresinde doğrulamayı tamamlayın "
            f"({self.captcha_wait} sn bekleniyor)..."
        )
        if self.on_captcha:
            self.on_captcha()

        deadline = time.time() + self.captcha_wait
        while time.time() < deadline:
            if not self._captcha_visible():
                logging.info("Güvenlik doğrulaması geçildi, devam ediliyor.")
                return True
            time.sleep(1)

        raise VerificationRequiredError(
            f"Güvenlik doğrulaması {self.captcha_wait} sn içinde tamamlanmadı.",
            url=self._safe_url(),
            title=self._safe_title(),
        )

    def _diagnose_and_raise(self, prefix, timeout=False):
        """Beklenen öğe/sonuç gelmediğinde sayfa durumunu teşhis eder.

        Eğer o sırada doğrulama ekranı çıkmış ve kullanıcı tamamlamışsa True döner (çağıran devam edebilir);
        aksi halde uygun ScrapeError alt sınıfını fırlatır.
        """
        if not self.is_session_alive():
            raise BrowserSessionError(f"{prefix}: Tarayıcı penceresi veya WebDriver oturumu kapandı.")

        if self._handle_captcha():
            return True

        err = make_classified_error(
            prefix,
            html_source=self._safe_source(),
            title=self._safe_title(),
            url=self._safe_url(),
            has_captcha_overlay=self._overlay_displayed(),
            timeout=timeout,
        )
        if isinstance(err, PageParseError):
            self._force_full_reload = True
        raise err

    def _no_journey_message(self):
        if "Sefer Bulunamadı" in self._safe_source():
            return True
        try:
            return any(
                el.is_displayed() and "bulunamadı" in el.text.lower()
                for el in self.driver.find_elements(By.CSS_SELECTOR, ".modal.show .modal-body")
            )
        except StaleElementReferenceException:
            return False

    # ------------------------------------------------------------------ form ve oturum adımları

    def _navigate_to_search_form(self):
        """Mevcut oturumu koruyarak arama formuna ulaşır; yalnızca gerektiğinde tam sayfa yükler."""
        current_url = self._safe_url()
        if not self._force_full_reload and current_url.startswith(HOME_URL):
            self._handle_captcha()
            # 1. Arama formu zaten ekrandaysa sayfayı yeniden yükleme
            form_inputs = [el for el in self.driver.find_elements(By.ID, "fromTrainInput") if el.is_displayed()]
            if form_inputs:
                logging.debug("Mevcut sayfadaki arama formu yeniden kullanılıyor.")
                return

            # 2. Sonuç sayfasındaysak SPA içi router bağlantısıyla (JS paketlerini yeniden indirmeden) dönmeyi dene
            nav_links = [
                el
                for el in self.driver.find_elements(By.CSS_SELECTOR, "a.navbar-brand[href='/'], a.nav-link[href='/']")
                if el.is_displayed()
            ]
            if nav_links:
                try:
                    self._click(nav_links[0])
                    WebDriverWait(self.driver, 6).until(EC.visibility_of_element_located((By.ID, "fromTrainInput")))
                    logging.debug("SPA içi yönlendirme ile arama formuna dönüldü.")
                    return
                except (TimeoutException, WebDriverException):
                    logging.debug("SPA içi yönlendirme zaman aşımına uğradı; tam sayfa yükleniyor.")

        self._force_full_reload = False
        self.driver.get(HOME_URL)
        try:
            self.wait.until(EC.presence_of_element_located((By.ID, "fromTrainInput")))
        except TimeoutException:
            if self._diagnose_and_raise("TCDD ana sayfası yüklenemedi"):
                self.wait.until(EC.presence_of_element_located((By.ID, "fromTrainInput")))

    def _try_refresh_in_place(self, binis, inis, date_str):
        """Aynı rota ve tarih için sonuç ekranındaysak tam form doldurmadan mevcut aramayı yeniler."""
        if self._force_full_reload or self._last_query != (binis, inis, date_str):
            return False
        if not self._safe_url().startswith(HOME_URL):
            return False
        if not self.driver.find_elements(By.CSS_SELECTOR, "#accordionSefer"):
            return False

        search_btns = [
            b for b in self.driver.find_elements(By.ID, "searchSeferButton") if b.is_displayed() and b.is_enabled()
        ]
        if not search_btns:
            return False

        old_cards = self.driver.find_elements(By.CSS_SELECTOR, CARD_SELECTOR)
        logging.info("Mevcut oturum üzerinden sefer listesi yenileniyor...")
        self._click_search()

        # Yenileme isteğinin gerçekten başladığını doğrula (yükleme katmanı, doğrulama veya eski kartların yenilenmesi)
        triggered = False
        probe_deadline = time.time() + 3.0
        while time.time() < probe_deadline:
            if self._loading_active() or self._captcha_visible():
                triggered = True
                break
            if old_cards:
                try:
                    _ = old_cards[0].is_enabled()
                except StaleElementReferenceException:
                    triggered = True
                    break
            time.sleep(0.15)

        if not triggered:
            logging.debug("Yerinde yenileme tetiklenmedi; standart form akışına geçiliyor.")
            return False

        return True

    def set_station(self, input_id, station_name):
        inp = self.wait.until(EC.element_to_be_clickable((By.ID, input_id)))
        existing = (inp.get_attribute("value") or "").strip()
        if existing and tr_fold(station_name) in tr_fold(existing):
            logging.debug(f"{input_id} alanında '{existing}' zaten seçili; korunuyor.")
            return

        if self._human_click(inp):
            self._type_station_human(inp, station_name)
        else:
            # Remove readonly if present (e.g., for toTrainInput)
            self.driver.execute_script("arguments[0].removeAttribute('readonly'); arguments[0].value = '';", inp)
            inp.send_keys(Keys.CONTROL + "a")
            inp.send_keys(Keys.DELETE)

            actions = ActionChains(self.driver)
            actions.move_to_element(inp).click().pause(0.5)
            actions.send_keys(station_name).pause(1.5)
            actions.send_keys(Keys.DOWN).pause(0.5).send_keys(Keys.ENTER)
            actions.perform()
        self._pause(0.5)

        value = inp.get_attribute("value") or ""
        if tr_fold(station_name) not in tr_fold(value):
            self._force_full_reload = True
            raise PageParseError(
                f"İstasyon seçilemedi: '{station_name}' (alandaki değer: '{value}')",
                url=self._safe_url(),
                title=self._safe_title(),
            )

    def _type_station_human(self, inp, station_name):
        """Alan tıklandıktan sonra: gerekirse temizle, tuş tuş yaz, öneri listesinden ilkini seç."""
        self.human.pause(0.3, 0.8)
        if inp.get_attribute("readonly"):
            self.driver.execute_script("arguments[0].removeAttribute('readonly');", inp)
        if inp.get_attribute("value"):
            self.human.clear_field()
            self.human.pause(0.2, 0.5)
        self.human.type_text(station_name)
        self.human.pause(1.4, 2.4)  # öneri listesinin gelmesi
        self.human.press(Keys.DOWN)
        self.human.pause(0.3, 0.8)
        self.human.press(Keys.ENTER)

    def _select_date(self, date_str):
        date_input = self.wait.until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".departureDate input.form-control"))
        )
        current_display = (date_input.get_attribute("value") or "").strip()
        if (
            self._last_query
            and self._last_query[2] == date_str
            and self._last_date_display
            and current_display == self._last_date_display
        ):
            logging.debug(f"Tarih alanı ('{current_display}') zaten seçili; takvim açılmıyor.")
            return

        self._click(date_input)
        self._pause(1)

        target = f"td[data-date='{date_str}']"
        for _ in range(6):  # en fazla 6 ay ileri
            for day_cell in self.driver.find_elements(By.CSS_SELECTOR, target):
                try:
                    if day_cell.is_displayed() and "disabled" not in (day_cell.get_attribute("class") or ""):
                        self._wait_cell_ready(day_cell)
                        self._click(day_cell)
                        self._pause(0.5)
                        self._last_date_display = (date_input.get_attribute("value") or "").strip()
                        return
                except StaleElementReferenceException:
                    pass

            next_btns = [b for b in self.driver.find_elements(By.CSS_SELECTOR, ".next.available") if b.is_displayed()]
            if not next_btns:
                break
            self._click(next_btns[0])
            self._pause(0.5)

        self._force_full_reload = True
        raise PageParseError(
            f"Tarih takvimde seçilemedi: {date_str} (geçmişte ya da henüz satışa açılmamış olabilir)",
            url=self._safe_url(),
            title=self._safe_title(),
        )

    def _click_search(self):
        search_btn = self.wait.until(EC.presence_of_element_located((By.ID, "searchSeferButton")))
        try:
            if not self._human_click(search_btn):
                search_btn.click()
        except ElementClickInterceptedException:
            # Doğrulama ekranı butonun üstünü kapatmış olabilir; geçildikten sonra tekrar tıkla.
            if self._handle_captcha():
                search_btn = self.wait.until(EC.presence_of_element_located((By.ID, "searchSeferButton")))
                if not self._human_click(search_btn):
                    self.driver.execute_script("arguments[0].click();", search_btn)
            else:
                raise

    def _wait_results(self):
        """Sonuç ekranını bekler. 'cards' ya da 'none' döner; sonuç gelmezse sınıflandırılmış hata fırlatır."""
        deadline = time.time() + RESULT_TIMEOUT
        retry_click_at = None
        while time.time() < deadline:
            if self._handle_captcha():
                deadline = time.time() + RESULT_TIMEOUT
                retry_click_at = time.time() + 4
            if not self._loading_active():
                if self.driver.find_elements(By.CSS_SELECTOR, CARD_SELECTOR):
                    return "cards"
                if self._no_journey_message():
                    return "none"
            if retry_click_at and time.time() > retry_click_at:
                retry_click_at = None
                for btn in self.driver.find_elements(By.ID, "searchSeferButton"):
                    if btn.is_displayed():
                        self._click(btn)
            time.sleep(0.5)

        self._diagnose_and_raise(f"{RESULT_TIMEOUT} sn içinde sefer sonuçları gelmedi", timeout=True)
        return "none"

    # ------------------------------------------------------------------ sonuçları okuma

    def _parse_wagons(self, card):
        card_btn = card.find_element(By.CSS_SELECTOR, "h5 > button")
        self._click(card_btn)
        self._pause(1.5)  # collapse animasyonu

        wagons = []
        for w_btn in card.find_elements(By.CSS_SELECTOR, "button.btnTicketType"):
            if not w_btn.find_elements(By.CSS_SELECTOR, "input[name='wagonType']"):
                continue
            w_classes = w_btn.get_attribute("class") or ""
            if "DOLU" in w_btn.text or "disabled" in w_classes:
                continue

            tip = w_btn.find_element(By.CSS_SELECTOR, "span.text-left").get_attribute("textContent").strip()
            seat_els = w_btn.find_elements(By.CSS_SELECTOR, "span.emptySeat")
            koltuk = seat_els[0].get_attribute("textContent").strip() if seat_els else ""
            wagons.append({"tip": tip, "koltuk": koltuk})

        # Detayı kapat (sayfa düzeni bozulmasın)
        self._click(card_btn)
        self._pause(0.5)
        return wagons

    def _parse_cards(self, specific_hour):
        cards = self.driver.find_elements(By.CSS_SELECTOR, CARD_SELECTOR)
        journeys, all_times, parse_errors = [], [], 0

        for card in cards:
            try:
                dep_time = card.find_element(By.CSS_SELECTOR, ".locationTime .textDepartureArea time").text.strip()
                all_times.append(dep_time)
                if specific_hour and specific_hour not in dep_time:
                    continue

                train_name = (
                    card.find_element(By.CSS_SELECTOR, ".seferDepartureArrival p").text.strip().replace("\n", " ")
                )
                is_full = "disabledAccordion" in (card.get_attribute("class") or "")
                wagons = [] if is_full else self._parse_wagons(card)
                journeys.append({"trenAdi": train_name, "saat": dep_time, "bos_vagonlar": wagons})
            except (NoSuchElementException, StaleElementReferenceException) as e:
                parse_errors += 1
                logging.warning(f"Sefer kartı okunamadı: {e.msg}")

        if cards and parse_errors == len(cards):
            self._force_full_reload = True
            raise PageParseError(
                "Hiçbir sefer kartı okunamadı; TCDD sayfa yapısı değişmiş olabilir.",
                url=self._safe_url(),
                title=self._safe_title(),
            )
        if specific_hour and not any(specific_hour in t for t in all_times):
            logging.warning(f"{specific_hour} saatinde sefer listede yok. Listedeki saatler: {', '.join(all_times)}")

        return journeys

    # ------------------------------------------------------------------ ana akış

    def search_journeys(self, binis, inis, date_str, specific_hour=None):
        """Seferleri sorgular (date_str: YYYY-MM-DD).

        Her sefer için {"trenAdi", "saat", "bos_vagonlar": [{"tip", "koltuk"}]} listesi döner;
        dolu seferlerde bos_vagonlar boştur. Sorgu tamamlanamazsa ilgili ScrapeError alt sınıfını fırlatır.
        """
        logging.info(f"Sefer sorgulanıyor: {binis} -> {inis} | {date_str}")
        try:
            return self._search(binis, inis, date_str, specific_hour)
        except (InvalidSessionIdException, NoSuchWindowException) as e:
            detail = (e.msg or "").splitlines()[0] if e.msg else type(e).__name__
            raise BrowserSessionError(f"Tarayıcı oturumu koptu: {detail}") from e
        except ScrapeError as e:
            self._save_debug(e.category.lower())
            raise
        except WebDriverException as e:
            if not self.is_session_alive():
                detail = (e.msg or "").splitlines()[0] if e.msg else type(e).__name__
                raise BrowserSessionError(f"Tarayıcı yanıt vermiyor: {detail}") from e

            detail = (e.msg or "").splitlines()[0] if e.msg else ""
            net_code = extract_net_error(str(e))
            if net_code:
                err = NetworkOrServerError(
                    f"Tarayıcı ağ hatası ({net_code}): {detail}".rstrip(": "),
                    url=self._safe_url(),
                    title=self._safe_title(),
                )
            else:
                cat, reason = classify_page_state(
                    html_source=self._safe_source(),
                    title=self._safe_title(),
                    url=self._safe_url(),
                    has_captcha_overlay=self._overlay_displayed(),
                )
                cls = ERROR_CLASS_BY_CATEGORY.get(cat, ScrapeError)
                err = cls(
                    f"Tarayıcı hatası ({type(e).__name__}): {detail or reason}".rstrip(": "),
                    url=self._safe_url(),
                    title=self._safe_title(),
                )
                if isinstance(err, PageParseError):
                    self._force_full_reload = True

            self._save_debug(err.category.lower())
            raise err from e

    def _search(self, binis, inis, date_str, specific_hour):
        if not self._try_refresh_in_place(binis, inis, date_str):
            self._navigate_to_search_form()

            # Tek Yön seçeneğini açıkça seç
            for radio in self.driver.find_elements(
                By.CSS_SELECTOR, "input[name='radioBtnDirection'][value='false']"
            ):
                if not radio.is_selected():
                    self._click(radio)
                    self._pause(0.4)

            self.set_station("fromTrainInput", binis)
            self.set_station("toTrainInput", inis)
            self._select_date(date_str)

            self._handle_captcha()
            self._click_search()

        outcome = self._wait_results()
        self._last_query = (binis, inis, date_str)
        if outcome == "none":
            logging.warning("Belirtilen kriterlerde sefer bulunamadı.")
            return []

        return self._parse_cards(specific_hour)
