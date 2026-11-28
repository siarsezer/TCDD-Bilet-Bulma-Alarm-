# Journey details (check stations.json for valid station names)
binis_istasyon_adi = "Eskişehir"
inis_istasyon_adi = "İstanbul(Söğütlüçeşme)"
date = "2026-12-03"

# If you want to check all journeys in a given date/day, set to False. 
# Else set to True and give a specific valid journey hour.
check_specific_hour = False
hour = "10:06"

# Telegram details (Create a bot via BotFather and get token)
# To get chat_id, send a message to your bot and visit: https://api.telegram.org/bot<TOKEN>/getUpdates
telegram_bot_token = "8930158256:AAE-3l-DEPHbMbKkJ5aCbltOElUoDpEVEAo"
telegram_chat_id = "8409513230"

# Web Scraper Configuration
headless_browser = False

# TCDD güvenlik doğrulaması (Cloudflare) çıkarsa, tarayıcı penceresinde sizin
# tamamlamanız için kaç saniye beklenecek. Doğrulama gizli (headless) modda tamamlanamaz.
captcha_wait_seconds = 300

# Sorgu bu kadar kez üst üste başarısız olursa Telegram'dan uyarı gönderilir.
failure_alert_threshold = 3

# Wait time between checks in seconds
sleep_time = 60 # Increased default sleep time to avoid IP blocks from TCDD

# İnsan benzeri girdi: fare öğelere eğri bir yoldan gider, metin tuş tuş yazılır,
# adımlar arası beklemeler her seferinde değişir. False yapılırsa eski (sabit) davranış.
humanize = True

# Sorgular arası bekleme her turda sleep_time ile sleep_time * (1 + sleep_jitter)
# arasında rastgele seçilir (0.3 -> 60-78 sn). 0 yapılırsa hep sleep_time beklenir.
sleep_jitter = 0.3

# Sadece bu listedeki vagon türlerinde boş yer varsa bildirim gönderilir.
# Örnek: ["ekonomi", "business", "loca", "tekerlekli sandalye"]
# Boş bırakılırsa ([]) tüm vagon türleri için bildirim gönderilir.
target_wagons = ["ekonomi", "business"]

# Oturum yönetimi: True ise çerezleri ve tarayıcı oturumunu yerel profil klasöründe korur.
persist_session = True
browser_profile_dir = ".chrome_profile"

# Doğrulama (VERIFICATION) durumunda harici oturum sağlayıcı (src/session_provider.py)
# ile çerez yenileme denemesi yapılır. Varsayılan sağlayıcı boş bir arayüzdür.
auto_refresh_session = True
session_timeout = 60        # Oturum sağlayıcı çağrısı zaman aşımı süresi (saniye)

# Hata ve hız sınırı geri çekilme (backoff / cooldown) süreleri (saniye)
max_backoff_seconds = 900   # Ardışık ağ/sunucu hatalarında en fazla beklenecek süre (15 dk)
cooldown_seconds = 600      # Doğrulama zaman aşımı veya Rate Limit durumunda soğuma süresi (10 dk)

# debug/ klasöründe saklanacak en fazla hata ekran görüntüsü/HTML çifti sayısı
max_debug_snapshots = 10
