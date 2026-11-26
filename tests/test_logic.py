import datetime
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.functions import filter_wagons, process_journeys
from src.telegram_notifier import build_empty_seat_message
from src.util import load_stations, tr_fold, validate_config

TODAY = datetime.date(2026, 11, 26)
STATIONS = {"Eskişehir": 1, "İstanbul(Söğütlüçeşme)": 2, "Ankara Gar": 3}


def make_cfg(**overrides):
    cfg = dict(
        binis_istasyon_adi="Eskişehir",
        inis_istasyon_adi="İstanbul(Söğütlüçeşme)",
        date="2026-12-03",
        check_specific_hour=True,
        hour="10:06",
        sleep_time=60,
        target_wagons=["ekonomi"],
    )
    cfg.update(overrides)
    return SimpleNamespace(**cfg)


def check(**overrides):
    return validate_config(make_cfg(**overrides), today=TODAY, stations=STATIONS)


def wagon(tip, koltuk="(5)"):
    return {"tip": tip, "koltuk": koltuk}


def journey(*wagons, saat="10:06"):
    return {"trenAdi": "YHT 81001", "saat": saat, "bos_vagonlar": list(wagons)}


# ---------------------------------------------------------------- tr_fold

def test_tr_fold_handles_turkish_i():
    assert tr_fold("EKONOMİ") == "ekonomi"
    assert tr_fold("YATAKLI") == tr_fold("yataklı")
    assert tr_fold("ESKİŞEHİR , ESKİŞEHİR").startswith(tr_fold("Eskişehir"))


# ---------------------------------------------------------------- validate_config

def test_valid_config_has_no_errors():
    assert check() == []


def test_real_stations_file_contains_default_route():
    stations = load_stations()
    assert "Eskişehir" in stations and "İstanbul(Söğütlüçeşme)" in stations


def test_past_date_rejected():
    assert any("geçmiş" in e for e in check(date="2026-07-16"))


def test_today_is_allowed():
    assert check(date="2026-11-26") == []


def test_bad_date_format_rejected():
    assert any("geçersiz" in e for e in check(date="16.07.2026"))


def test_unknown_station_rejected_with_suggestion():
    errors = check(binis_istasyon_adi="Eskisehir")
    assert len(errors) == 1 and "Eskişehir" in errors[0]


def test_same_stations_rejected():
    assert any("aynı" in e for e in check(inis_istasyon_adi="Eskişehir"))


def test_bad_hour_rejected_only_when_used():
    assert any("hour" in e for e in check(hour="10.06"))
    assert check(hour="10.06", check_specific_hour=False) == []


def test_bad_sleep_time_and_wagons_rejected():
    assert any("sleep_time" in e for e in check(sleep_time=0))
    assert any("target_wagons" in e for e in check(target_wagons="ekonomi"))


# ---------------------------------------------------------------- filter_wagons

def test_filter_matches_turkish_uppercase():
    wagons = [wagon("EKONOMİ"), wagon("BUSİNESS"), wagon("YATAKLI"), wagon("TEKERLEKLİ SANDALYE")]
    assert [w["tip"] for w in filter_wagons(wagons, ["ekonomi", "yataklı"])] == ["EKONOMİ", "YATAKLI"]


def test_empty_target_returns_all():
    wagons = [wagon("EKONOMİ"), wagon("LOCA")]
    assert filter_wagons(wagons, []) == wagons


# ---------------------------------------------------------------- process_journeys

def run(journeys, notified, target=("ekonomi",), ok=True):
    calls = []

    def notify(j, labels):
        calls.append((j["saat"], labels))
        return ok

    sent = process_journeys(journeys, list(target), notified, notify)
    return sent, calls


def test_notifies_once_for_same_availability():
    notified = {}
    sent, calls = run([journey(wagon("EKONOMİ", "(5)"))], notified)
    assert sent == 1 and calls == [("10:06", ["EKONOMİ (5)"])]
    # Koltuk sayısı değişse de aynı vagon türü için tekrar bildirilmez
    sent, calls = run([journey(wagon("EKONOMİ", "(3)"))], notified)
    assert sent == 0 and calls == []


def test_notifies_again_after_seats_disappear_and_return():
    notified = {}
    run([journey(wagon("EKONOMİ"))], notified)
    run([journey()], notified)
    sent, _ = run([journey(wagon("EKONOMİ"))], notified)
    assert sent == 1


def test_notifies_when_new_wagon_type_opens():
    notified = {}
    run([journey(wagon("EKONOMİ"))], notified, target=("ekonomi", "business"))
    sent, calls = run([journey(wagon("EKONOMİ"), wagon("BUSİNESS"))], notified, target=("ekonomi", "business"))
    assert sent == 1 and len(calls[0][1]) == 2


def test_non_target_wagons_do_not_notify():
    sent, calls = run([journey(wagon("LOCA"))], {})
    assert sent == 0 and calls == []


def test_failed_notification_is_retried():
    notified = {}
    sent, _ = run([journey(wagon("EKONOMİ"))], notified, ok=False)
    assert sent == 0 and notified == {}
    sent, _ = run([journey(wagon("EKONOMİ"))], notified)
    assert sent == 1


# ---------------------------------------------------------------- telegram mesajı

def test_message_content_and_escaping():
    msg = build_empty_seat_message("YHT <1>", "2026-12-03", "10:06", "A&B", "C", ["EKONOMİ (5)"])
    assert "YHT &lt;1&gt;" in msg and "A&amp;B - C" in msg
    assert "• Vagon EKONOMİ (5)" in msg and "2026-12-03 10:06" in msg
