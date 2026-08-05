import time
import logging
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys

# Set up logging
logging.basicConfig(
    format='%(asctime)s %(levelname)s:%(message)s',
    level=logging.INFO,
    datefmt='%I:%M:%S'
)

class TCDDScraper:
    @staticmethod
    def _find_chromedriver():
        """ChromeDriver yolunu bul. Önce cache'e bak, bulamazsa webdriver-manager kullan."""
        import os
        import glob
        
        # 1. Cache'teki en son ChromeDriver'ı bul (lock almadan)
        wdm_dir = os.path.join(os.path.expanduser("~"), ".wdm", "drivers", "chromedriver", "win64")
        if os.path.isdir(wdm_dir):
            # Sürüm klasörlerini bul ve en yenisini seç
            versions = sorted(glob.glob(os.path.join(wdm_dir, "*")), key=os.path.getmtime, reverse=True)
            for ver_dir in versions:
                exe = os.path.join(ver_dir, "chromedriver-win64", "chromedriver.exe")
                if os.path.isfile(exe):
                    logging.info(f"Cache'ten ChromeDriver kullanılıyor: {exe}")
                    return exe
        
        # 2. Cache'te bulunamadı — stale lock'u sil ve webdriver-manager'a düş
        lock_file = os.path.join(os.path.expanduser("~"), ".wdm", ".wdm-lock-chromedriver-win64")
        if os.path.exists(lock_file):
            try:
                os.remove(lock_file)
                logging.info("Stale lock dosyası silindi.")
            except OSError:
                pass
        
        from webdriver_manager.chrome import ChromeDriverManager
        return ChromeDriverManager().install()

    def __init__(self, headless=True):
        options = Options()
        if headless:
            options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--disable-notifications")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
        
        # B. Gereksiz Dosyaları Yüklememek
        prefs = {"profile.managed_default_content_settings.images": 2, "profile.managed_default_content_settings.stylesheet": 2}
        options.add_experimental_option("prefs", prefs)
        
        # Suppress webdriver manager logs
        import os
        os.environ['WDM_LOG'] = '0'
        
        # ChromeDriver'ı bul — lock timeout sorununu önlemek için
        # önce cache'teki driver'ı doğrudan kullanmayı dene
        chromedriver_path = self._find_chromedriver()
        service = Service(chromedriver_path)
        self.driver = webdriver.Chrome(service=service, options=options)
        self.wait = WebDriverWait(self.driver, 15)
        
    def __enter__(self):
        return self
        
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.quit()
        
    def quit(self):
        if self.driver:
            self.driver.quit()
            
    def set_station(self, input_id, station_name):
        inp = self.wait.until(EC.element_to_be_clickable((By.ID, input_id)))
        
        # Remove readonly if present (e.g., for toTrainInput)
        self.driver.execute_script("arguments[0].removeAttribute('readonly')", inp)
        
        # Clear using JS just in case
        self.driver.execute_script("arguments[0].value = '';", inp)
        inp.send_keys(Keys.CONTROL + "a")
        inp.send_keys(Keys.DELETE)
        
        # ActionChains ile klavye simülasyonu
        from selenium.webdriver.common.action_chains import ActionChains
        actions = ActionChains(self.driver)
        
        # Click the input to focus
        actions.move_to_element(inp).click()
        actions.pause(0.5)
        
        # Type the station name
        actions.send_keys(station_name)
        actions.pause(1.5)
        
        # Press DOWN then ENTER
        actions.send_keys(Keys.DOWN)
        actions.pause(0.5)
        actions.send_keys(Keys.ENTER)
        actions.perform()
        
        time.sleep(0.5)

    def search_journeys(self, binis, inis, date_str, specific_hour=None):
        """
        date_str: YYYY-MM-DD
        """
        logging.info(f"TCDD'ye bağlanılıyor... ({binis} -> {inis} | {date_str})")
        self.driver.get("https://ebilet.tcddtasimacilik.gov.tr")
        
        try:
            # Sayfanın tam yüklenmesini bekle (Dinamik bekleme)
            self.wait.until(EC.presence_of_element_located((By.ID, "fromTrainInput")))
            
            # 0. Tek Yön seçeneğini açıkça seç
            try:
                one_way_radio = self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='radioBtnDirection'][value='false']")))
                self.driver.execute_script("arguments[0].click();", one_way_radio)
                time.sleep(0.5)
            except Exception as e:
                logging.debug(f"Tek Yön seçimi hatası (Yoksayılıyor): {e}")

            # 1. İstasyonları gir
            self.set_station("fromTrainInput", binis)
            self.set_station("toTrainInput", inis)
            
            # 2. Tarihi gir
            # DatePicker'ı aç
            date_input = self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".departureDate input.form-control")))
            self.driver.execute_script("arguments[0].click();", date_input)
            time.sleep(1)
            
            # Hedef tarihi seç
            # date_str format is already YYYY-MM-DD
            target_date_selector = f"td[data-date='{date_str}']"
            
            # Aradığımız tarih görünene kadar ileri tuşuna bas (gerekirse)
            max_months_to_check = 6
            date_selected = False
            for _ in range(max_months_to_check):
                try:
                    # Tarih hücresini bulmaya çalış
                    day_cell = self.driver.find_element(By.CSS_SELECTOR, target_date_selector)
                    if day_cell.is_displayed() and "disabled" not in day_cell.get_attribute("class"):
                        self.driver.execute_script("arguments[0].click();", day_cell)
                        date_selected = True
                        break
                except:
                    pass
                    
                # Bulunamadıysa veya tıklanamıyorsa sonraki aya geç
                try:
                    next_btn = self.driver.find_element(By.CSS_SELECTOR, ".next.available")
                    if next_btn.is_displayed():
                        self.driver.execute_script("arguments[0].click();", next_btn)
                        time.sleep(0.5)
                    else:
                        break
                except:
                    break
                    
            if not date_selected:
                logging.warning(f"Belirtilen tarih seçilemedi: {date_str}")
                return None
                
            time.sleep(0.5)
            
            # 3. Yolcu sayısını kontrol et (Zaten 1 varsayılan, ama emin olmak için menüyü açıp kapatmıyoruz, sadece değeri loglayabiliriz)
            # Pas geçiyoruz çünkü varsayılan 1 ve HTML input type=number min=1.
            
            # 4. Ara butonuna tıkla
            search_btn = self.wait.until(EC.element_to_be_clickable((By.ID, "searchSeferButton")))
            search_btn.click()
            
            # 5. Sonuçların yüklenmesini bekle
            # C. Sabit Beklemeleri Dinamik Beklemelere Çevirmek
            try:
                WebDriverWait(self.driver, 30).until(
                    lambda d: d.find_elements(By.CSS_SELECTOR, "#accordionSefer > div.card") or \
                              ("Sefer Bulunamadı" in d.page_source) or \
                              any(el.is_displayed() and "bulunamadı" in el.text.lower() for el in d.find_elements(By.CSS_SELECTOR, ".modal.show .modal-body"))
                )
            except Exception as e:
                logging.debug(f"Loading timeout: {e}")
            
            # Sayfa kaynağını debug için kaydet
            self.driver.save_screenshot("debug_results.png")
            with open("debug_results.html", "w", encoding="utf-8") as f:
                f.write(self.driver.page_source)
            
            # Hata modalı kontrolü
            if "Sefer Bulunamadı" in self.driver.page_source or \
               any(el.is_displayed() and "bulunamadı" in el.text.lower() for el in self.driver.find_elements(By.CSS_SELECTOR, ".modal.show .modal-body")):
                logging.warning("Belirtilen kriterlerde sefer bulunamadı.")
                return []
                
            # 6. Seferleri parse et
            journeys = []
            sefer_cards = self.driver.find_elements(By.CSS_SELECTOR, "#accordionSefer > div.card:not(.disabledAccordion)")
            if not sefer_cards:
                logging.info("Uygun (boş koltuğu olan) sefer kartı bulunamadı veya tüm seferler dolu.")
                return []
                
            logging.info(f"Boş koltuğu olabilecek sefer kartı sayısı: {len(sefer_cards)}")
            
            for card in sefer_cards:
                try:
                    # Tren Adı
                    train_name_el = card.find_element(By.CSS_SELECTOR, ".seferDepartureArrival p")
                    train_name = train_name_el.text.strip().replace('\n', ' ')
                    
                    # Saatler
                    dep_time_el = card.find_element(By.CSS_SELECTOR, ".locationTime .textDepartureArea time")
                    dep_time = dep_time_el.text.strip()
                    
                    # A. Saat filtrelemesi mantığı (Sadece istenilen seferi parse et)
                    if specific_hour and specific_hour not in dep_time:
                        continue
                    
                    # Detayları (vagonları) okumak için kartı genişlet
                    card_btn = card.find_element(By.CSS_SELECTOR, "h5 > button")
                    self.driver.execute_script("arguments[0].click();", card_btn)
                    
                    # Collapse animasyonunun bitmesini bekle
                    time.sleep(1.5)
                    
                    # Vagonları parse et
                    wagons = []
                    wagon_btns = card.find_elements(By.CSS_SELECTOR, "button.btnTicketType")
                    
                    for w_btn in wagon_btns:
                        try:
                            # Sadece vagon tipini belirten radio butonları al
                            if not w_btn.find_elements(By.CSS_SELECTOR, "input[name='wagonType']"):
                                continue
                                
                            w_text = w_btn.text.strip()
                            w_classes = w_btn.get_attribute("class") or ""
                            if "DOLU" in w_text or "disabled" in w_classes:
                                continue
                                
                            vagon_tip_el = w_btn.find_element(By.CSS_SELECTOR, "span.text-left")
                            vagon_tip = vagon_tip_el.get_attribute("textContent").strip()
                            
                            empty_seat_el = w_btn.find_elements(By.CSS_SELECTOR, "span.emptySeat")
                            seat_info = empty_seat_el[0].get_attribute("textContent").strip() if empty_seat_el else ""
                            
                            wagons.append(f"{vagon_tip} {seat_info}".strip())
                        except Exception as inner_e:
                            logging.debug(f"Vagon detay parse hatasi: {inner_e}")
                            
                    journey = {
                        "trenAdi": train_name,
                        "saat": dep_time,
                        "bos_vagonlar": wagons
                    }
                    journeys.append(journey)
                    
                    # Detayı kapat (sayfa düzeni bozulmasın)
                    self.driver.execute_script("arguments[0].click();", card_btn)
                    time.sleep(0.5)
                    
                except Exception as e:
                    logging.debug(f"Kart parse edilirken hata: {e}")
                    
            return journeys
            
        except Exception as e:
            logging.exception("Arama sırasında hata")
            self.driver.save_screenshot("error_screenshot.png")
            return None

def check_empty_seats(binis, inis, date, specific_hour=None, headless=True):
    with TCDDScraper(headless=headless) as scraper:
        journeys = scraper.search_journeys(binis, inis, date, specific_hour)
        
        if journeys is None:
            return None
            
        empty_journeys = []
        for j in journeys:
            if specific_hour and specific_hour not in j["saat"]:
                continue
                
            if len(j["bos_vagonlar"]) > 0:
                empty_journeys.append(j)
                
        return empty_journeys
