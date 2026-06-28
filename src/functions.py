from .scraper import check_empty_seats
from .telegram_notifier import notify_empty_seat
import config
import logging
import datetime
import json
import os


def fetch_and_filter_journeys():
    binis = config.binis_istasyon_adi
    inis = config.inis_istasyon_adi
    date = config.date
    specific_hour = config.hour if config.check_specific_hour else None
    target_wagons = getattr(config, 'target_wagons', [])
    
    logging.info(f"TCDD kontrol ediliyor: {date} {binis} -> {inis}")
    if target_wagons:
        logging.info(f"Hedef vagon türleri: {', '.join(target_wagons)}")
    
    try:
        empty_journeys = check_empty_seats(binis, inis, date, specific_hour, headless=getattr(config, 'headless_browser', True))
        
        if empty_journeys is None:
            logging.error("TCDD'ye erişilemedi veya sonuç alınamadı.")
            return
            
        if not empty_journeys:
            logging.info("Şu an boş yer bulunmuyor.")
            return
            
        for j in empty_journeys:
            # Vagon tipi filtrelemesi uygula
            if target_wagons:
                filtered_wagons = [
                    w for w in j['bos_vagonlar']
                    if any(t.lower() in w.lower().replace("i̇", "i") for t in target_wagons)
                ]
            else:
                filtered_wagons = j['bos_vagonlar']
            
            # Hedef vagon türlerinde boş yer yoksa bu seferi atla
            if not filtered_wagons:
                logging.info(
                    f"{j['trenAdi']} - {j['saat']}: "
                    f"Boş yer var ama hedef vagon türlerinde ({', '.join(target_wagons)}) değil. "
                    f"Mevcut: {j['bos_vagonlar']}"
                )
                continue

            logging.info(f"Boş yer bulundu! {j['trenAdi']} - {j['saat']} - Vagonlar: {filtered_wagons}")
            
            success = notify_empty_seat(
                config.telegram_bot_token,
                config.telegram_chat_id,
                j['trenAdi'],
                date,
                j['saat'],
                binis,
                inis,
                filtered_wagons
            )
    except Exception as e:
        logging.error(f"Sorgulama sırasında hata oluştu: {e}")