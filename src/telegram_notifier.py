import requests
import json
import logging

def send_telegram_message(bot_token, chat_id, message):
    if not bot_token or not chat_id or bot_token == "YOUR_TELEGRAM_BOT_TOKEN":
        logging.warning("Telegram ayarları eksik. Bildirim gönderilemedi.")
        return False
        
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML"
    }
    
    try:
        response = requests.post(url, json=payload, timeout=10)
        if response.status_code == 200:
            logging.info("Telegram bildirimi başarıyla gönderildi.")
            return True
        else:
            logging.error(f"Telegram bildirimi başarısız: HTTP {response.status_code} - {response.text}")
            return False
    except Exception as e:
        logging.error(f"Telegram bildirimi gönderilirken hata oluştu: {str(e)}")
        return False

def notify_empty_seat(bot_token, chat_id, train_name, date, time, binis, inis, wagons):
    message = f"🚆 <b>BOŞ KOLTUK BULUNDU!</b> 🚆\n\n"
    message += f"<b>Tren:</b> {train_name}\n"
    message += f"<b>Tarih/Saat:</b> {date} {time}\n"
    message += f"<b>Güzergah:</b> {binis} - {inis}\n\n"
    
    message += "<b>Müsait Vagonlar:</b>\n"
    for wagon in wagons:
        message += f"• Vagon {wagon}\n"
        
    message += f"\n🎟️ Bilet almak için: <a href='https://ebilet.tcddtasimacilik.gov.tr'>TCDD e-Bilet</a>"
    
    return send_telegram_message(bot_token, chat_id, message)
