import logging

import config
from .telegram_notifier import notify_empty_seat
from .util import tr_fold


def filter_wagons(wagons, target_wagons):
    """Boş vagonlardan yalnızca hedef türlere uyanları döndürür. Hedef listesi boşsa hepsini döndürür."""
    if not target_wagons:
        return list(wagons)
    targets = [tr_fold(t) for t in target_wagons]
    return [w for w in wagons if any(t in tr_fold(w["tip"]) for t in targets)]


def process_journeys(journeys, target_wagons, notified, notify):
    """Seferleri filtreler ve yeni açılan yerler için notify(sefer, vagonlar) çağırır.

    notified: {(tren, saat): bildirilen vagon türleri}. Aynı sefer için aynı vagon türleri
    yeniden bildirilmez; yerler dolup tekrar açılırsa yeniden bildirilir.
    Gönderilen bildirim sayısını döndürür.
    """
    sent = 0
    for j in journeys:
        key = (j["trenAdi"], j["saat"])
        wagons = filter_wagons(j["bos_vagonlar"], target_wagons)

        if not wagons:
            notified.pop(key, None)
            if j["bos_vagonlar"]:
                mevcut = ", ".join(w["tip"] for w in j["bos_vagonlar"])
                logging.info(f"{j['trenAdi']} - {j['saat']}: Boş yer var ama hedef vagon türlerinde değil. Mevcut: {mevcut}")
            continue

        types = frozenset(tr_fold(w["tip"]) for w in wagons)
        labels = [f"{w['tip']} {w['koltuk']}".strip() for w in wagons]
        logging.info(f"Boş yer var: {j['trenAdi']} - {j['saat']} - {', '.join(labels)}")

        if notified.get(key) == types:
            logging.info("Bu sefer için bildirim daha önce gönderildi, tekrarlanmıyor.")
            continue
        if notify(j, labels):
            notified[key] = types
            sent += 1
    return sent


def run_check(scraper, notified):
    """Tek bir sorgu yapar. Sorgu tamamlanamazsa scraper.ScrapeError fırlatır."""
    binis = config.binis_istasyon_adi
    inis = config.inis_istasyon_adi
    date = config.date
    specific_hour = config.hour if config.check_specific_hour else None
    target_wagons = getattr(config, "target_wagons", [])

    journeys = scraper.search_journeys(binis, inis, date, specific_hour)

    def notify(journey, labels):
        return notify_empty_seat(
            config.telegram_bot_token, config.telegram_chat_id,
            journey["trenAdi"], date, journey["saat"], binis, inis, labels,
        )

    sent = process_journeys(journeys, target_wagons, notified, notify)
    if not any(filter_wagons(j["bos_vagonlar"], target_wagons) for j in journeys):
        logging.info(f"Şu an boş yer bulunmuyor ({len(journeys)} sefer kontrol edildi).")
    return sent
