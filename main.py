import sys
import io
sys.dont_write_bytecode = True
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from src.functions import fetch_and_filter_journeys
import config
import time
import logging

logging.basicConfig(
    format='%(asctime)s %(levelname)s:%(message)s',
    level=logging.INFO,
    datefmt='%I:%M:%S'
)

def main():
    logging.info("TCDD Bilet Bulucu (Selenium) Başlatıldı.")
    try:
        while True:
            logging.info("Sorgu başlatılıyor...")
            fetch_and_filter_journeys()
            logging.info(f"Sorgu tamamlandı. {config.sleep_time} saniye bekleniyor...")
            time.sleep(config.sleep_time)
    except KeyboardInterrupt:
        logging.info("Kullanıcı tarafından durduruldu.")

if __name__ == "__main__":
    main()
