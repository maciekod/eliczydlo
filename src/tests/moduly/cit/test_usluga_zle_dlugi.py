"""Ulga na złe długi CIT w usłudze: przykłady U1, U3 i U4, zaliczka za styczeń 2026 r. i ponowne zatwierdzenie roku.

Oczekiwane wartości są przepisane z przykładów usługi, a nie liczone przez kod. Kwota odliczona w zeznaniu
i dzień oceny są podawane w teście wprost. Dane są fikcyjne.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from eliczydlo.moduly.cit import usluga_rok
from eliczydlo.moduly.cit import usluga_zle_dlugi as usluga
from eliczydlo.moduly.cit.dane import OpiszRok, RodzajPodatnika, RodzajRoku
from eliczydlo.moduly.cit.dane_roznice import ZrodloPrzychodow
from eliczydlo.moduly.cit.dane_zle_dlugi import UjmijZlyDlug
from eliczydlo.moduly.ksiegi import usluga as ksiegi_usluga
from eliczydlo.moduly.ksiegi.dane_dekret import PozycjaDekretu, RodzajDowodu, Strona, ZapiszDekret
from eliczydlo.moduly.ksiegi.dane_konto import DodajKonto, WczytajPlanWzorcowy
from eliczydlo.moduly.ksiegi.dane_okres import OtworzOkres, RodzajOkresu
from eliczydlo.moduly.ksiegi.dane_rozrachunki import OtworzRozrachunek, RozliczRozrachunek
from eliczydlo.moduly.rdzen import usluga_kontrahent
from eliczydlo.moduly.rdzen.dane_kontrahent import DodajKontrahenta
from eliczydlo.przepisy.zbior import wczytaj as wczytaj_przepisy
from eliczydlo.silnik.baza.odczyt import sql_czynne
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

WARSZAWA = ZoneInfo("Europe/Warsaw")
SPOLKA_CIT = Cechy(Forma.SPOLKA_ZOO, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.CIT, StatusVat.CZYNNY)
PRZEPISY = wczytaj_przepisy()
INNE = ZrodloPrzychodow.INNE
KAPITALOWE = ZrodloPrzychodow.KAPITALOWE
ROK_2026 = Okres(date(2026, 1, 1), date(2026, 12, 31))
ROK_2027 = Okres(date(2027, 1, 1), date(2027, 12, 31))
ROK_2028 = Okres(date(2028, 1, 1), date(2028, 12, 31))
STYCZEN_2026 = Okres(date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    polaczenie = baza_testowa(tmp_path / "zle_dlugi.sqlite")
    yield polaczenie
    polaczenie.close()


def _otworz(k: Kontekst, nazwa: str, od: date, do: date) -> None:
    ksiegi_usluga.otworz_okres(k, OtworzOkres(nazwa, od, do, RodzajOkresu.ZWYKLY, None, None))


def _opisz(k: Kontekst, rok: int) -> None:
    usluga_rok.opisz_rok(
        k,
        OpiszRok(
            rok=date(rok, 6, 1),
            rodzaj_roku=RodzajRoku.ZWYKLY,
            rodzaj_podatnika=RodzajPodatnika.ZWYKLY,
            dzien_rozpoczecia=date(rok, 1, 1),
            numer_roku=1,
        ),
    )


@pytest.fixture
def k(conn: sqlite3.Connection) -> Kontekst:
    firma = Firma(
        id="spolka-zle-dlugi",
        nazwa="Spółka testowa",
        okresy=(OkresCech(okno=Okno(od=date(2025, 1, 1), do=None), cechy=SPOLKA_CIT),),
    )
    kontekst = replace(
        kontekst_testowy(conn),
        firma=firma,
        przepisy=PRZEPISY,
        zegar=Zegar(datetime(2027, 4, 30, 12, 0, tzinfo=WARSZAWA)),
    )
    ksiegi_usluga.wczytaj_plan_wzorcowy(kontekst, WczytajPlanWzorcowy())
    _otworz(kontekst, "2025", date(2025, 1, 1), date(2025, 12, 31))
    _otworz(kontekst, "2026", date(2026, 1, 1), date(2026, 12, 31))
    _otworz(kontekst, "2027", date(2027, 1, 1), date(2027, 12, 31))
    for numer in ("200.A", "200.C"):
        ksiegi_usluga.dodaj_konto(
            kontekst, DodajKonto(numer=numer, nazwa=f"Rozrachunek {numer}", rodzaj=None, typ_salda=None, w_dniu=None)
        )
    _opisz(kontekst, 2026)
    _opisz(kontekst, 2027)
    return kontekst


@pytest.fixture
def kontrahent(k: Kontekst) -> int:
    # Kontrahent niepowiązany, żeby pole `powiazany` nie zatrzymywało ulgi.
    return usluga_kontrahent.dodaj_kontrahenta(
        k,
        DodajKontrahenta(
            nip="5260250274",
            kraj="PL",
            numer_zagraniczny=None,
            nazwa="Kontrahent testowy",
            adres=None,
            powiazany=False,
        ),
    )


def _poz(konto: str, strona: Strona, kwota: str) -> PozycjaDekretu:
    return PozycjaDekretu(konto=konto, strona=strona, kwota=Decimal(kwota))


def _dekret(k: Kontekst, dzien: date, pozycje: tuple[PozycjaDekretu, ...], numer: str) -> int:
    wynik = ksiegi_usluga.zapisz_dekret(
        k,
        ZapiszDekret(
            data_operacji=dzien,
            data_ujecia=dzien,
            rodzaj_dowodu=RodzajDowodu.ZEWNETRZNY_WLASNY,
            numer_dowodu=numer,
            data_dowodu=None,
            opis="Operacja testowa",
            osoba_odpowiedzialna="Anna Testowa",
            pozycje=pozycje,
        ),
    )
    return wynik.id


def _zapis(k: Kontekst, dekret_id: int, konto: str) -> int:
    wiersz = k.conn.execute(
        "SELECT z.id FROM zapis AS z JOIN konto AS kk ON kk.id = z.konto_id WHERE z.dekret_id = ? AND kk.numer = ?",
        (dekret_id, konto),
    ).fetchone()
    return int(wiersz[0])


def _faktura(k: Kontekst, kontrahent: int, dzien: date, termin: date, kwota: str, numer: str) -> int:
    """Należność wierzyciela: Wn 200.A, Ma 700 na całą kwotę transakcji, więc kwota ujęta równa się transakcji."""
    dekret = _dekret(k, dzien, (_poz("200.A", Strona.WN, kwota), _poz("700", Strona.MA, kwota)), numer)
    return ksiegi_usluga.otworz_rozrachunek(
        k, OtworzRozrachunek(zapis_id=_zapis(k, dekret, "200.A"), kontrahent_id=kontrahent, termin=termin)
    )


def _dlug(k: Kontekst, kontrahent: int, dzien: date, termin: date, kwota: str, numer: str) -> int:
    """Zobowiązanie dłużnika: Ma 200.C, strona MA daje dłużnika."""
    dekret = _dekret(k, dzien, (_poz("402", Strona.WN, kwota), _poz("200.C", Strona.MA, kwota)), numer)
    return ksiegi_usluga.otworz_rozrachunek(
        k, OtworzRozrachunek(zapis_id=_zapis(k, dekret, "200.C"), kontrahent_id=kontrahent, termin=termin)
    )


def _wplata_nalenosci(k: Kontekst, dzien: date, kwota: str, numer: str) -> int:
    """Wpłata wierzyciela: Wn 130, Ma 200.A. Zwraca zapis po stronie 200.A, którym rozlicza się należność."""
    dekret = _dekret(k, dzien, (_poz("130", Strona.WN, kwota), _poz("200.A", Strona.MA, kwota)), numer)
    return _zapis(k, dekret, "200.A")


def _zaplata_zobowiazania(k: Kontekst, dzien: date, kwota: str, numer: str) -> int:
    """Zapłata dłużnika: Wn 200.C, Ma 130. Zwraca zapis po stronie 200.C, którym rozlicza się zobowiązanie."""
    dekret = _dekret(k, dzien, (_poz("200.C", Strona.WN, kwota), _poz("130", Strona.MA, kwota)), numer)
    return _zapis(k, dekret, "200.C")


def _rozlicz(k: Kontekst, rozrachunek: int, zapis: int, dzien: date, kwota: str) -> None:
    ksiegi_usluga.rozlicz_rozrachunek(
        k, RozliczRozrachunek(rozrachunek_id=rozrachunek, zapis_id=zapis, dzien=dzien, kwota=Decimal(kwota))
    )


def _ujmij(k: Kontekst, rozrachunek: int, okres: Okres) -> None:
    usluga.ujmij_zly_dlug(
        k,
        UjmijZlyDlug(
            rozrachunek_id=rozrachunek,
            okres=okres,
            zrodlo=INNE,
            postepowanie=False,
            opodatkowana_w_polsce=True,
            w_kosztach_inaczej=False,
            wybrana=True,
            data_dokumentu=None,
            kwota_ujeta=None,
        ),
    )


def _korekta(k: Kontekst, okres: Okres, rok: Okres, dzien_oceny: date, na_zaliczke: bool = False) -> Obliczenie:
    return usluga.korekta_zlych_dlugow(k, okres, rok, dzien_oceny, na_zaliczke, INNE)


def _kwota(obliczenie: Obliczenie, klucz: str) -> Decimal:
    return obliczenie.kwota(klucz).wartosc


def _odlicz(k: Kontekst, rok: Okres, odliczono: str) -> None:
    # Kwota odliczona w zeznaniu podawana wprost. Drugie źródło jest zerowe, bo testy dotyczą wyłącznie przychodów innych.
    usluga.zapisz_rozliczenie_zlych_dlugow(k, rok, {INNE: Decimal(odliczono), KAPITALOWE: Decimal("0")})


def _czynne_wiersze(k: Kontekst, rok: Okres) -> list[tuple[object, ...]]:
    wiersze = k.conn.execute(
        f"SELECT z.etap, z.rozrachunek_id, z.kwota_gr, z.uzyto_gr FROM {sql_czynne('cit_zly_dlug')} AS z "
        "WHERE z.okres_od = ? AND z.okres_do = ? ORDER BY z.etap, z.rozrachunek_id, z.kwota_gr",
        (rok.od.isoformat(), rok.do.isoformat()),
    ).fetchall()
    return [tuple(w) for w in wiersze]


def test_u1_wierzyciel_cala_splata_w_nastepnym_roku_zwraca_odliczone_6000(k: Kontekst, kontrahent: int) -> None:
    # Podstawa roku 6 000, wierzytelność 10 000. W roku 2026 odliczono 6 000, w 2027 r. zapłacono całość.
    rozrachunek = _faktura(k, kontrahent, date(2026, 9, 1), date(2026, 10, 2), "10000", "FV U1")
    _ujmij(k, rozrachunek, ROK_2026)
    assert _kwota(_korekta(k, ROK_2026, ROK_2026, date(2027, 3, 31)), "zmniejszenie") == Decimal("10000")
    _odlicz(k, ROK_2026, "6000")

    _rozlicz(k, rozrachunek, _wplata_nalenosci(k, date(2027, 2, 10), "10000", "WPL U1"), date(2027, 2, 10), "10000")
    wynik = _korekta(k, ROK_2027, ROK_2027, date(2028, 3, 31))
    assert _kwota(wynik, "powrot_wierzyciela") == Decimal("6000")
    assert _kwota(wynik, "zmniejszenie_z_lat") == Decimal("0")


def test_u3_wierzyciel_polowa_splaty_dzieli_powrot_i_reszte(k: Kontekst, kontrahent: int) -> None:
    # Jak U1, ale w 2027 r. zapłacono połowę. Powrót 6 000 × 5 000 / 10 000, reszta 4 000 × 5 000 / 10 000.
    rozrachunek = _faktura(k, kontrahent, date(2026, 9, 1), date(2026, 10, 2), "10000", "FV U3")
    _ujmij(k, rozrachunek, ROK_2026)
    _odlicz(k, ROK_2026, "6000")

    _rozlicz(k, rozrachunek, _wplata_nalenosci(k, date(2027, 2, 10), "5000", "WPL U3"), date(2027, 2, 10), "5000")
    wynik = _korekta(k, ROK_2027, ROK_2027, date(2028, 3, 31))
    assert _kwota(wynik, "powrot_wierzyciela") == Decimal("3000")
    assert _kwota(wynik, "zmniejszenie_z_lat") == Decimal("2000")


def test_u4_dluznik_powrot_ogranicza_odliczenie_do_podstawy_i_przenosi_reszte(k: Kontekst, kontrahent: int) -> None:
    # Dłużnik zwiększył podstawę o 10 000 w 2026 r. W 2027 r. zapłacił całość, a podstawa roku to 6 000.
    # Powrót 10 000 odejmuje się, ale tylko 6 000 mieści się w podstawie. Reszta 4 000 przechodzi na 2028 r.
    rozrachunek = _dlug(k, kontrahent, date(2026, 9, 1), date(2026, 10, 2), "10000", "FV U4")
    _ujmij(k, rozrachunek, ROK_2026)
    assert _kwota(_korekta(k, ROK_2026, ROK_2026, date(2027, 3, 31)), "zwiekszenie") == Decimal("10000")
    _odlicz(k, ROK_2026, "0")

    zaplata = _zaplata_zobowiazania(k, date(2027, 3, 10), "10000", "ZAP U4")
    _rozlicz(k, rozrachunek, zaplata, date(2027, 3, 10), "10000")
    wynik_2027 = _korekta(k, ROK_2027, ROK_2027, date(2028, 3, 31))
    assert _kwota(wynik_2027, "powrot_dluznika") == Decimal("10000")
    _odlicz(k, ROK_2027, "6000")

    wynik_2028 = _korekta(k, ROK_2028, ROK_2028, date(2029, 3, 31))
    assert _kwota(wynik_2028, "zmniejszenie_z_lat") == Decimal("4000")


def test_zaliczka_za_styczen_2026_zmniejsza_o_kwote_ujeta(k: Kontekst, kontrahent: int) -> None:
    # Faktura z 1.10.2025, termin 2.11.2025. Dziewięćdziesiąty dzień wypada 31.01.2026, czyli w ostatnim dniu okresu.
    rozrachunek = _faktura(k, kontrahent, date(2025, 10, 1), date(2025, 11, 2), "10000", "FV ZAL")
    _ujmij(k, rozrachunek, STYCZEN_2026)
    wynik = _korekta(k, STYCZEN_2026, ROK_2026, date(2026, 1, 31), na_zaliczke=True)
    assert _kwota(wynik, "zmniejszenie") == Decimal("10000")


def test_ponowne_zatwierdzenie_nie_dubluje_czynnych_wierszy(k: Kontekst, kontrahent: int) -> None:
    rozrachunek = _faktura(k, kontrahent, date(2026, 9, 1), date(2026, 10, 2), "10000", "FV PON")
    _ujmij(k, rozrachunek, ROK_2026)
    _odlicz(k, ROK_2026, "6000")
    przed = _czynne_wiersze(k, ROK_2026)
    assert przed

    _odlicz(k, ROK_2026, "6000")
    assert _czynne_wiersze(k, ROK_2026) == przed
