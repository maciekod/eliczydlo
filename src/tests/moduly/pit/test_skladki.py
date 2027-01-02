"""Składki do odliczenia: wartości z przykładów N01-1-2 liczone przez reguły i usługę, odmowy i doradca zdrowotnej.

Reguły liczy się na prawdziwym zbiorze przepisów, a usługę na bazie tymczasowej. Oczekiwane wartości są z opisu kroku,
nie z funkcji testowanej. Zegar stoi na 2.01.2027, tak jak w testach składek ZUS.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.kpir import baza as kpir_baza
from eliczydlo.moduly.kpir import usluga_wpis
from eliczydlo.moduly.kpir.dane_wpis import (
    KolumnaKpir,
    KwotaWpisu,
    OznaczenieWpisu,
    RodzajDowodu,
    RodzajZapisu,
    ZapiszWpis,
    ZrodloWpisu,
)
from eliczydlo.moduly.pit import usluga_skladki
from eliczydlo.moduly.pit.dane_skladki import DaneSpolecznych, DaneZdrowotnej, KodSkladki, ZapiszSkladki
from eliczydlo.moduly.pit.reguly_skladki import ODLICZENIE_SPOLECZNYCH, ODLICZENIE_ZDROWOTNEJ
from eliczydlo.moduly.pit.usluga_kwoty import odliczenie_zdrowotnej_od_danych
from eliczydlo.moduly.rdzen import baza as rdzen_baza
from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.dane_zapisy import NowaWplata
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat, Wspolnik
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.podstawa import Przepisy
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.transakcja import transakcja
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

DZIEN_2026 = date(2026, 12, 31)
ZEGAR = Zegar(datetime(2027, 1, 2, 12, 0, tzinfo=UTC))
NIP_PODMIOTU = "5260250274"
PESEL_WLASCICIELA = "85030700009"
PESEL_WSPOLPRACUJACEJ = "44051401458"
BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)
ROK_2026 = Okres(date(2026, 1, 1), DZIEN_2026)


def _cechy(opodatkowanie: Opodatkowanie) -> Cechy:
    return Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=opodatkowanie, vat=StatusVat.CZYNNY)


SKALA = _cechy(Opodatkowanie.SKALA)
LINIOWY = _cechy(Opodatkowanie.LINIOWY)
JDG_KPIR = SKALA
SPOLKA_KPIR = Cechy(
    forma=Forma.SPOLKA_CYWILNA,
    ksiega=Ksiega.KPIR,
    opodatkowanie=Opodatkowanie.U_WSPOLNIKOW,
    vat=StatusVat.ZWOLNIONY,
)

# Dane z wiersza 2-S1 przykładów: własne 12 000, współpracujący 3 000, zagraniczne 2 000 (w tym wyłączone 1 000),
# zwrócone 500. Pozostałe kwoty zero, a wymiana informacji tak.
S1 = DaneSpolecznych(
    wlasne=Decimal("12000"),
    za_wspolpracujacych=Decimal("3000"),
    zagraniczne=Decimal("2000"),
    zagraniczne_wylaczone=Decimal("1000"),
    wymiana_informacji=True,
    od_dochodu_zwolnionego=Decimal("0"),
    juz_rozliczone=Decimal("0"),
    zwrocone=Decimal("500"),
)


@pytest.fixture(scope="module")
def przepisy() -> Przepisy:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: Przepisy) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "skladki.sqlite")
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=JDG_KPIR),),
    )
    kontekst = replace(kontekst_testowy(conn), firma=firma, zegar=ZEGAR, przepisy=przepisy)
    with transakcja(conn):
        rdzen_baza.wstaw_podmiot(conn, NIP_PODMIOTU, date(2020, 1, 1), ZEGAR.teraz())
    yield kontekst
    conn.close()


def _osoba(k: Kontekst, imie: str, pesel: str, rola: Rola) -> int:
    return zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie=imie,
            nazwisko="Testowa",
            pesel=pesel,
            data_urodzenia=None,
            kobieta=None,
            nip=None,
            rola=rola,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _osoba_wspolnika(conn: sqlite3.Connection, imie: str) -> int:
    # Zapis wspólnika przez usługę wymaga całej spółki, więc osobę i okno wstawia się wprost, jak w testach składek ZUS.
    kursor = conn.execute(
        "INSERT INTO osoba (imie, nazwisko, rola, data_urodzenia, kobieta, utworzono) "
        "VALUES (?, 'Testowa', 'wspolnik', '1980-05-01', 0, '2026-01-01T00:00:00.000Z')",
        (imie,),
    )
    return int(kursor.lastrowid or 0)


def _okno_wspolnika(conn: sqlite3.Connection, osoba_id: int, licznik: int, mianownik: int, od: date) -> int:
    kursor = conn.execute(
        'INSERT INTO wspolnik (nazwa, udzial_licznik, udzial_mianownik, forma, od, "do", utworzono, osoba_id) '
        "VALUES ('Spółka testowa', ?, ?, 'SKALA', ?, NULL, '2026-01-01T00:00:00.000Z', ?)",
        (licznik, mianownik, od.isoformat(), osoba_id),
    )
    return int(kursor.lastrowid or 0)


def _wplata(k: Kontekst, rodzaj: str, data: date, okres: str, kwota: str, osoba_id: int | None = None) -> int:
    return usluga_zapisy.zapisz_wplate(
        k, NowaWplata(rodzaj=rodzaj, data=data, okres=okres, kwota=Decimal(kwota), osoba_id=osoba_id)
    )


def _wpis_kpir(
    dzien: date, kolumna: KolumnaKpir, kwota: str, numer: str, oznaczenie: OznaczenieWpisu
) -> ZapiszWpis:
    return ZapiszWpis(
        data_ujecia=dzien,
        opis=f"Wpis {numer}",
        kwoty=(KwotaWpisu(kolumna, Decimal(kwota)),),
        numer_ksef=None,
        numer_dowodu=numer,
        kontrahent_identyfikator="PL1234567890",
        kontrahent_nazwa=None,
        kontrahent_adres=None,
        w_tym_natura=None,
        opis_br=None,
        uwagi=None,
        oznaczenie=oznaczenie,
        rodzaj_dowodu=RodzajDowodu.FAKTURA,
        zrodlo=ZrodloWpisu.RECZNY,
        zrodlo_id=None,
        kasowa=False,
    )


def _bez_oznaczenia(k: Kontekst, dzien: date, kolumna: KolumnaKpir, kwota: str, numer: str) -> int:
    """Wpis przeniesiony ze starej księgi bez oznaczenia, tak jak w testach KPiR. Zwykły zapis go nie tworzy."""
    naglowek = {
        "rok": dzien.year,
        "lp": kpir_baza.nastepny_lp(k.conn, dzien.year),
        "data_ujecia": dzien.isoformat(),
        "opis": f"Przeniesiony {numer}",
        "rodzaj_zapisu": RodzajZapisu.PIERWOTNY.value,
        "numer_ksef": None,
        "numer_dowodu": numer,
        "kontrahent_identyfikator": None,
        "kontrahent_nazwa": None,
        "kontrahent_adres": None,
        "w_tym_natura_gr": None,
        "opis_br": None,
        "uwagi": "przeniesiony bez oznaczenia",
        "oznaczenie": None,
        "kasowa": 0,
        "rodzaj_dowodu": RodzajDowodu.FAKTURA.value,
        "zrodlo": ZrodloWpisu.RECZNY.value,
        "zrodlo_id": None,
        "czesc": 1,
        "faktura_zakupu_id": None,
        "faktura_sprzedazy_id": None,
    }
    kwoty = [{"kolumna": kolumna.value, "kwota_gr": int(Decimal(kwota) * 100)}]
    with transakcja(k.conn):
        return kpir_baza.dodaj(k.conn, naglowek, kwoty, k.zegar.teraz())


def _spoleczne(przepisy: Przepisy, d: DaneSpolecznych, cechy: Cechy = SKALA) -> Obliczenie:
    return policz(ODLICZENIE_SPOLECZNYCH, d, cechy=cechy, na_dzien=DZIEN_2026, przepisy=przepisy)


def _zdrowotna(
    przepisy: Przepisy, d: DaneZdrowotnej, dzien: date = DZIEN_2026, cechy: Cechy = LINIOWY
) -> Obliczenie:
    return policz(ODLICZENIE_ZDROWOTNEJ, d, cechy=cechy, na_dzien=dzien, przepisy=przepisy)


def _zdrowotna_dane(zaplacone: str, w_kosztach: str = "0", inna: str = "0", zwrocone: str = "0") -> DaneZdrowotnej:
    return DaneZdrowotnej(
        zaplacone=Decimal(zaplacone),
        w_kosztach=Decimal(w_kosztach),
        odliczone_przy_innej_formie=Decimal(inna),
        zwrocone=Decimal(zwrocone),
    )


def test_s1_skala_z_wymiana_tak(przepisy: Przepisy) -> None:
    # 12 000 + 3 000 + (2 000 − 1 000) − 500 = 15 500.
    wynik = _spoleczne(przepisy, S1)
    assert wynik.kwota("odliczenie").wartosc == Decimal("15500")


def test_s2_skala_bez_wymiany_nie_odlicza_zagranicznych(przepisy: Przepisy) -> None:
    # Bez wymiany informacji zagraniczne nie wchodzą: 15 000 − 500 = 14 500.
    wynik = _spoleczne(przepisy, replace(S1, wymiana_informacji=False))
    assert wynik.kwota("odliczenie").wartosc == Decimal("14500")
    assert wynik.kwota("zagraniczne_uznane").wartosc == Decimal("0")


def test_s3_brak_odpowiedzi_o_wymiane_przy_zagranicznych_to_odmowa(przepisy: Przepisy) -> None:
    with pytest.raises(Odmowa) as blad:
        _spoleczne(przepisy, replace(S1, wymiana_informacji=None))
    assert blad.value.kod == "pit.skladki_brak_odpowiedzi"
    assert blad.value.pole == "wymiana_informacji"


def test_s4_liniowy_juz_rozliczone_zeruje_odliczenie(przepisy: Przepisy) -> None:
    dane = DaneSpolecznych(
        wlasne=Decimal("12000"),
        za_wspolpracujacych=Decimal("0"),
        zagraniczne=Decimal("0"),
        zagraniczne_wylaczone=Decimal("0"),
        wymiana_informacji=None,
        od_dochodu_zwolnionego=Decimal("0"),
        juz_rozliczone=Decimal("12000"),
        zwrocone=Decimal("0"),
    )
    assert _spoleczne(przepisy, dane, LINIOWY).kwota("odliczenie").wartosc == Decimal("0")


def test_s5_skala_od_dochodu_zwolnionego_pomniejsza_krajowe(przepisy: Przepisy) -> None:
    dane = DaneSpolecznych(
        wlasne=Decimal("10000"),
        za_wspolpracujacych=Decimal("0"),
        zagraniczne=Decimal("0"),
        zagraniczne_wylaczone=Decimal("0"),
        wymiana_informacji=None,
        od_dochodu_zwolnionego=Decimal("4000"),
        juz_rozliczone=Decimal("0"),
        zwrocone=Decimal("0"),
    )
    assert _spoleczne(przepisy, dane).kwota("odliczenie").wartosc == Decimal("6000")


@pytest.mark.parametrize(
    ("zaplacone", "w_kosztach", "inna", "zwrocone", "dzien", "oczekiwane"),
    [
        ("14099", "0", "0", "0", DZIEN_2026, "14099"),  # 2-Z1
        ("14100", "0", "0", "0", DZIEN_2026, "14100"),  # 2-Z2
        ("14101", "0", "0", "0", DZIEN_2026, "14100"),  # 2-Z3
        ("16000", "0", "0", "0", DZIEN_2026, "14100"),  # 2-Z4
        ("16000", "0", "0", "0", date(2027, 1, 31), "15100"),  # 2-Z5, limit z 2027 r.
        ("20000", "4000", "0", "0", DZIEN_2026, "10100"),  # 2-Z6
        ("6000", "0", "1000", "500", DZIEN_2026, "4500"),  # 2-Z7
    ],
)
def test_zdrowotna_odliczenie_z_limitem(
    przepisy: Przepisy,
    zaplacone: str,
    w_kosztach: str,
    inna: str,
    zwrocone: str,
    dzien: date,
    oczekiwane: str,
) -> None:
    dane = _zdrowotna_dane(zaplacone, w_kosztach, inna, zwrocone)
    assert _zdrowotna(przepisy, dane, dzien).kwota("odliczenie").wartosc == Decimal(oczekiwane)


def test_zdrowotna_w_kosztach_wiecej_niz_zaplacone_to_odmowa(przepisy: Przepisy) -> None:
    # 2-Z8: zapłacone 1 000, w kosztach 1 001.
    with pytest.raises(Odmowa) as blad:
        _zdrowotna(przepisy, _zdrowotna_dane("1000", w_kosztach="1001"))
    assert blad.value.kod == "pit.skladki_wiecej_niz_zaplacone"


def test_zdrowotna_na_skali_to_brak_z_powodem(przepisy: Przepisy) -> None:
    # 2-Z9: na skali składki zdrowotnej nie odlicza się.
    with pytest.raises(Odmowa) as blad:
        _zdrowotna(przepisy, _zdrowotna_dane("14100"), cechy=SKALA)
    assert blad.value.kod == "pit.zdrowotna_na_skali"


def test_zdrowotna_bez_limitu_na_dzien_2028_to_odmowa(przepisy: Przepisy) -> None:
    # 2-Z10: limit na 2028 r. nie jest ogłoszony, więc program nie zgaduje wartości.
    with pytest.raises(Odmowa) as blad:
        _zdrowotna(przepisy, _zdrowotna_dane("100"), dzien=date(2028, 12, 31))
    assert blad.value.kod == "przepisy.brak_wartosci"


def test_u1_wlasne_wspolpracujacy_i_zdrowotna_bez_fp_fs(k: Kontekst) -> None:
    wlasciciel = _osoba(k, "Jan", PESEL_WLASCICIELA, Rola.WLASCICIEL)
    wspolpracujaca = _osoba(k, "Ewa", PESEL_WSPOLPRACUJACEJ, Rola.OSOBA_WSPOLPRACUJACA)
    _wplata(k, "zus_spoleczne", date(2026, 2, 10), "2026-01", "1000.00", wlasciciel)
    _wplata(k, "zus_spoleczne", date(2026, 2, 10), "2026-01", "400.00", wspolpracujaca)
    _wplata(k, "zus_zdrowotna", date(2026, 2, 10), "2026-01", "500.00", wlasciciel)
    _wplata(k, "zus_fp_fs", date(2026, 2, 10), "2026-01", "100.00", wlasciciel)
    spoleczne, zdrowotne = usluga_skladki.dane_skladek(k, ROK_2026, None)
    assert spoleczne.wlasne == Decimal("1000.00")
    assert spoleczne.za_wspolpracujacych == Decimal("400.00")
    assert zdrowotne.zaplacone == Decimal("500.00")


def test_u2_grudniowa_zaleglosc_zaplacona_w_styczniu_wchodzi_do_roku(k: Kontekst) -> None:
    wlasciciel = _osoba(k, "Jan", PESEL_WLASCICIELA, Rola.WLASCICIEL)
    _wplata(k, "zus_spoleczne", date(2026, 1, 20), "2025-12", "1000.00", wlasciciel)
    spoleczne, _ = usluga_skladki.dane_skladek(k, ROK_2026, None)
    assert spoleczne.wlasne == Decimal("1000.00")


def test_u3_spolka_juz_rozliczone_liczy_udzial_wspolnika(k: Kontekst) -> None:
    # Wspólnik ma 1/2, a składki społeczne właściciela w kosztach spółki wynoszą 2 000, więc rozliczone są 1 000.
    osoba = _osoba_wspolnika(k.conn, "Ewa")
    okno = _okno_wspolnika(k.conn, osoba, 1, 2, date(2026, 1, 1))
    wspolnik = Wspolnik(
        id=str(okno),
        nazwa="Spółka testowa",
        udzial_licznik=1,
        udzial_mianownik=2,
        opodatkowanie=Opodatkowanie.U_WSPOLNIKOW,
        okno=Okno(od=date(2026, 1, 1), do=None),
    )
    firma = Firma(
        id="firma-testowa",
        nazwa="Spółka testowa",
        okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=SPOLKA_KPIR),),
        wspolnicy=(wspolnik,),
    )
    k = replace(k, firma=firma)
    with transakcja(k.conn):
        usluga_wpis.dopisz_wpis(
            k,
            _wpis_kpir(
                date(2026, 3, 10),
                KolumnaKpir.POZOSTALE_WYDATKI,
                "2000.00",
                "ZUS W",
                OznaczenieWpisu.SKLADKI_SPOLECZNE_WLASCICIELA,
            ),
        )
    spoleczne, _ = usluga_skladki.dane_skladek(k, ROK_2026, str(okno))
    assert spoleczne.juz_rozliczone == Decimal("1000")


def test_u4_wpis_bez_oznaczenia_to_odmowa(k: Kontekst) -> None:
    _bez_oznaczenia(k, date(2026, 3, 12), KolumnaKpir.POZOSTALE_WYDATKI, "100.00", "PW bez")
    with pytest.raises(Odmowa) as blad:
        usluga_skladki.dane_skladek(k, ROK_2026, None)
    assert blad.value.kod == "kpir.wpis_bez_oznaczenia"


def test_u5_zdrowotna_od_danych_liczy_limit_z_dnia(k: Kontekst) -> None:
    wynik = odliczenie_zdrowotnej_od_danych(
        k, _zdrowotna_dane("16000"), cechy=LINIOWY, dzien=DZIEN_2026
    )
    assert wynik.kwota("odliczenie").wartosc == Decimal("14100")


def test_u6_ujemna_skladka_to_odmowa(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        usluga_skladki.zapisz_skladke(
            k,
            ZapiszSkladki(kod=KodSkladki.ZDROWOTNA_ZWROCONA, miesiac="2026-03", kwota=Decimal("-1"), wspolnik_id=None),
        )
    assert blad.value.kod == "pit.skladki_ujemne"
    assert blad.value.pole == "kwota"


def test_miesiac_zly_format_to_odmowa(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        usluga_skladki.zapisz_skladke(
            k,
            ZapiszSkladki(kod=KodSkladki.ZDROWOTNA_ZWROCONA, miesiac="2026-3", kwota=Decimal("10"), wspolnik_id=None),
        )
    assert blad.value.kod == "pit.miesiac_zly"
    assert blad.value.pole == "miesiac"
