# Journey details (check stations.json for valid station names)
binis_istasyon_adi = "Eskişehir"
inis_istasyon_adi = "İstanbul(Söğütlüçeşme)"
date = "2026-07-16"

# If you want to check all journeys in a given date/day, set to False. 
# Else set to True and give a specific valid journey hour.
check_specific_hour = True
hour = "10:06"

# Telegram details (Create a bot via BotFather and get token)
# To get chat_id, send a message to your bot and visit: https://api.telegram.org/bot<TOKEN>/getUpdates
telegram_bot_token = "8930158256:AAE-3l-DEPHbMbKkJ5aCbltOElUoDpEVEAo"
telegram_chat_id = "8409513230"

# Web Scraper Configuration
headless_browser = False

# Wait time between checks in seconds
sleep_time = 60 # Increased default sleep time to avoid IP blocks from TCDD

# Sadece bu listedeki vagon türlerinde boş yer varsa bildirim gönderilir.
# Örnek: ["ekonomi", "business", "loca", "tekerlekli sandalye"]
# Boş bırakılırsa ([]) tüm vagon türleri için bildirim gönderilir.
target_wagons = ["ekonomi", "business"]