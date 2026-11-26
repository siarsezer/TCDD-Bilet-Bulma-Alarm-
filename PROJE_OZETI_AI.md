# TCDD Bilet Bulma Alarmı: Proje Özeti (AI asistanı için bağlam)

> Bu dosya, projeye erişimi olmayan bir AI asistanına projeyi anlatmak için hazırlandı.
> Kod parçaları kısaltıldı. Gizli bilgiler (Telegram token, chat id) bilerek çıkarıldı.

## 1. Ne yapar?
TCDD e-Bilet sitesinde (https://ebilet.tcddtasimacilik.gov.tr) belirlenen güzergâh ve tarih için
belli aralıklarla sefer arar. Seçilen vagon türlerinden birinde boş koltuk açılınca **Telegram**
üzerinden bildirim gönderir. Site için resmî bir API kullanılmıyor; **Selenium + Chrome** ile gerçek
tarayıcıda formu dolduruyor ve sonuç sayfasındaki DOM'u okuyor.

- Dil: Python 3 (yerelde 3.13). Bağımlılıklar: `requests>=2.31`, `selenium>=4.11`, geliştirme için `pytest>=8`
- Ortam: Windows 11, Chrome. Varsayılan olarak tarayıcı görünür modda (headless değil) çalışıyor.
- Repo: GitHub `siarsezer/TCDD-Bilet-Bulma-Alarm-`, dal `main`. Kod yorumları ve log mesajları Türkçe.
- Testler: 43 test var, hepsi geçiyor (`python -m pytest -q`). Tarayıcı gerektiren kısımlar için test yok, yalnızca saf mantık test ediliyor.

## 2. Dosya yapısı
```
main.py                  Ana döngü: config doğrulama, tur başına sorgu, hata kategorisine göre backoff, Telegram uyarıları
config.py                Kullanıcı ayarları (Python modülü olarak import ediliyor)
stations.json            {"İstasyon Adı": istasyonId}; geçerli istasyon adları bunlar
util/fetch_stations.py   stations.json'u TCDD API'sinden (api-yebsp.../istasyon/istasyonYukle) yeniden üretir
src/scraper.py           TCDDScraper sınıfı (Selenium): form doldurma, sonuç okuma, doğrulama ekranı bekleme (~630 satır)
src/human.py             İnsan benzeri girdi: Bezier fare yolu, değişken tuş aralıkları, backoff hesabı
src/errors.py            Hata sınıfları + sayfa durumunu sınıflandıran classify_page_state()
src/functions.py         run_check(), vagon filtreleme ve tekrar bildirimi önleme mantığı
src/telegram_notifier.py Telegram Bot API sendMessage (HTML parse_mode)
src/util.py              tr_fold() (Türkçe i/İ/ı normalizasyonu), load_stations(), validate_config()
src/logging_setup.py     Konsol + dönen log dosyası (logs/tcdd_alarm.log), debug/ ekran görüntüsü kotası
tests/                   test_logic.py, test_human.py, test_error_and_backoff.py
PyPasser-master/         Üçüncü parti bir CAPTCHA çözücü kütüphanenin indirilmiş kopyası. Projeye BAĞLI DEĞİL, hiçbir yerde import edilmiyor.
```
Gitignore'da olanlar: `debug/`, `logs/`, `.chrome_profile/`, `__pycache__/`, `.venv/`.

## 3. config.py ayarları
| Ayar | Örnek / varsayılan | Açıklama |
|---|---|---|
| `binis_istasyon_adi`, `inis_istasyon_adi` | `"Eskişehir"`, `"İstanbul(Söğütlüçeşme)"` | stations.json'daki adla birebir aynı olmalı |
| `date` | `"2026-12-03"` | YYYY-AA-GG biçiminde, geçmiş tarih olamaz |
| `check_specific_hour`, `hour` | `False`, `"10:06"` | True ise yalnızca o saatteki sefere bakılır |
| `telegram_bot_token`, `telegram_chat_id` | (gizli) | BotFather'dan alınıyor |
| `headless_browser` | `False` | Doğrulama ekranı headless modda tamamlanamaz |
| `captcha_wait_seconds` | `300` | Kullanıcının doğrulamayı elle tamamlaması için beklenen süre |
| `failure_alert_threshold` | `3` | Üst üste bu kadar hata olursa Telegram uyarısı gönderilir |
| `sleep_time` | `60` (en az 30) | Turlar arası bekleme |
| `sleep_jitter` | `0.3` | Bekleme `sleep_time` ile `sleep_time*(1+jitter)` arasında rastgele seçilir |
| `humanize` | `True` | Gerçek fare/klavye simülasyonu. False olursa JS tıklama ve sabit beklemeler |
| `target_wagons` | `["ekonomi","business"]` | Alt dize eşleşmesi, Türkçe harf farkları yok sayılır. `[]` ise tüm vagonlar |
| `persist_session`, `browser_profile_dir` | `True`, `".chrome_profile"` | Çerezler için kalıcı Chrome profili |
| `max_backoff_seconds` | `900` | Ağ/parse hatalarında üstel backoff üst sınırı |
| `cooldown_seconds` | `600` | Rate limit veya doğrulama zaman aşımında soğuma süresi |
| `max_debug_snapshots` | `10` | debug/ klasöründe tutulan PNG+HTML çifti sayısı |

`validate_config()` hatalı ayar bulursa tarayıcı açılmadan program kapanır. Yanlış istasyon adında difflib ile öneri sunar.

## 4. Çalışma akışı
1. `main.py`: logging kurulur, config doğrulanır, sonsuz döngü başlar (`[Tur #N]`).
2. Her turda `TCDDScraper` yoksa ya da oturum ölmüşse yeniden oluşturulur, ardından `run_check(scraper, notified)` çağrılır.
3. `scraper.search_journeys(binis, inis, date, hour)`:
   - **Yerinde yenileme:** Aynı rota ve tarih zaten sonuç ekranındaysa form yeniden doldurulmaz, sadece "Ara" butonuna basılır (`_try_refresh_in_place`).
   - Değilse arama formuna gidilir: önce mevcut sayfa, sonra SPA içi link, en son `driver.get(HOME_URL)`. Ardından "Tek Yön" seçilir, istasyonlar yazılıp öneri listesinden seçilir (↓ + Enter), takvimden tarih seçilir (en fazla 6 ay ileri), Ara'ya basılır.
   - Sonuç beklenir (30 sn): sefer kartları gelir ya da "Sefer Bulunamadı" mesajı çıkar.
   - Kartlar okunur: kalkış saati, tren adı. `disabledAccordion` sınıfı olan kart dolu sayılır. Diğer kartlar açılıp vagon butonları okunur; "DOLU" yazanlar ve `disabled` sınıfı olanlar atlanır.
   - Dönüş biçimi: `[{"trenAdi": str, "saat": "HH:MM", "bos_vagonlar": [{"tip": "Ekonomi", "koltuk": "(5)"}]}]`
4. `process_journeys()`: vagonları filtreler. `notified[(tren, saat)] = frozenset(vagon türleri)` sözlüğüyle aynı müsaitlik için tekrar bildirim gönderilmez. Yer kapanıp yeniden açılırsa ya da yeni bir vagon türü açılırsa tekrar bildirir. Telegram gönderimi başarısız olursa bir sonraki turda yeniden dener.
5. Turlar arası bekleme `compute_backoff_sleep()` ile hesaplanır (bkz. bölüm 5).

## 5. Hata yönetimi (src/errors.py)
`ScrapeError` alt sınıfları "boş yer yok" anlamına gelmez, sorgunun tamamlanamadığını gösterir. Her birinin bir `category` ve `keep_browser` değeri var:

| Kategori | Sınıf | Tarayıcı korunur mu? | Bekleme |
|---|---|---|---|
| VERIFICATION | `VerificationRequiredError` (eski adı `CaptchaRequired`) | evet | cooldown (600 sn ve üstü, ikiye katlanır, max_backoff ile sınırlı) |
| RATE_LIMIT | `RateLimitError` (429 / Cloudflare 1015) | evet | cooldown |
| NETWORK | `NetworkOrServerError` (Chrome ERR_*, 5xx, bakım sayfası, sonuç zaman aşımı) | evet | `sleep_time * 2^min(n,4)`, en fazla max_backoff |
| PARSE | `PageParseError` (DOM beklenen gibi değil) | evet, ama sonraki turda tam sayfa yeniden yüklenir | üstel backoff |
| BROWSER | `BrowserSessionError` (pencere kapandı, oturum koptu) | hayır, yeniden başlatılır | üstel backoff |

`classify_page_state(html, title, url, has_captcha_overlay)` sırasıyla şunlara bakar: ağ hatası, boş sayfa, rate limit, doğrulama, 5xx, parse. TCDD sayfalarının `<head>` bölümünde Turnstile script'i her zaman yüklü olduğu için sadece script'in varlığı doğrulama sayılmaz. Bakılan şeyler görünür `data-captcha-overlay` div'i ve tam sayfa "Just a moment" ekranı.
Hata anında `debug/` klasörüne zaman damgalı PNG ve HTML kaydedilir.

Telegram uyarıları: doğrulama istendiğinde (her seferinde bir kez), rate limit'te, doğrulama zaman aşımında, eşik kadar ardışık hatada ve sistem normale döndüğünde ("✅ normale döndü").

## 6. Güvenlik doğrulaması (CAPTCHA) politikası
Program doğrulamayı **kendisi çözmez**. Doğrulama ekranı çıkınca Telegram'dan haber verir ve kullanıcının açık Chrome penceresinde doğrulamayı elle tamamlamasını bekler (`captcha_wait_seconds`). Headless modda doğrudan `VerificationRequiredError` fırlatır. `human.py` yalnızca girdiyi doğal göstermeye yarar (eğri fare yolu, tuş tuş yazma, log-normal beklemeler). Tıklama noktası `elementFromPoint` ile doğrulanır; öğenin üstü kapalıysa JS click'e düşülür.

## 7. Önemli DOM seçicileri (site değişirse ilk bozulacak yerler)
- Form: `#fromTrainInput`, `#toTrainInput`, `input[name='radioBtnDirection'][value='false']`, `.departureDate input.form-control`, takvimde `td[data-date='YYYY-MM-DD']`, `.next.available`, `#searchSeferButton`
- Sonuç: `#accordionSefer > div.card`, `.locationTime .textDepartureArea time`, `.seferDepartureArrival p`, kart başlığı `h5 > button`
- Vagon: `button.btnTicketType` (içinde `input[name='wagonType']` olmalı), tür adı `span.text-left`, koltuk sayısı `span.emptySeat`
- Durum: yükleniyor `.vld-overlay.is-active`, doğrulama `[data-captcha-overlay]`, sefer yok için "Sefer Bulunamadı" ya da `.modal.show .modal-body`

## 8. Çalıştırma
```powershell
pip install -r requirements-dev.txt
python main.py          # Ctrl+C ile durur
python -m pytest -q
```

## 9. Mevcut durum
- Son commit'ler: "İlk yükleme" ve "fix: dolu vagonların disabled CSS sınıfı kontrolü eklendi".
- Commit'lenmemiş büyük bir yeniden düzenleme var: `errors.py`, `human.py`, `logging_setup.py` ve `tests/` yeni eklendi; scraper, main, util ve functions büyük ölçüde değişti.
- Olası geliştirme alanları: birden fazla tarih veya güzergâh desteği, config'i `.env` ya da ortam değişkenlerine taşıma, scraper için entegrasyon testi, bildirim kanalı çeşitliliği.
