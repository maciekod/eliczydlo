"""Zwolnienie miesiąca z art. 82 ust. 8 do 9b z danych roku osoby (N07-3-10), na bazie z migracjami.

Oczekiwania są z opisu kroku i z kodów odmów, a nie z funkcji testowanej. Zegar stoi na 2.01.2027. Dane są fikcyjne,
a numer PESEL ma poprawną sumę kontrolną.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from eliczydlo.moduly.place import usluga_osoba
from eliczydlo.moduly.place.dane_osoba import RodzajStatusu, ZapiszStatus
from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus import usluga_zdrowotna_zrodla
from eliczydlo.moduly.zus.dane_zdrowotna import RODZAJ_WPISOW, KodKwoty
from eliczydlo.przepisy.zbior import ZbiorPrzepisow, wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

WARSZAWA = ZoneInfo("Europe/Warsaw")
ZEGAR = Zegar(datetime(2027, 1, 2, 12, 0, tzinfo=WARSZAWA))
BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)
JDG = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
MAJ_2026 = Okres.miesiac(2026, 5)


@pytest.fixture(scope="module")
def przepisy() -> ZbiorPrzepisow:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: ZbiorPrzepisow) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "zdrowotna.sqlite")
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=JDG),),
    )
    yield replace(kontekst_testowy(conn), przepisy=przepisy, zegar=ZEGAR, firma=firma)
    conn.close()


def _wlasciciel(k: Kontekst) -> int:
    return zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie="Jan",
            nazwisko="Testowy",
            pesel="85030700009",
            data_urodzenia=None,
            kobieta=False,
            nip="5260250274",
            rola=Rola.WLASCICIEL,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _status_renty(k: Kontekst, osoba_id: int, od: date, do: date | None, wartosc: str) -> None:
    usluga_osoba.zapisz_status(
        k,
        ZapiszStatus(
            osoba_id=osoba_id,
            rodzaj=RodzajStatusu.EMERYTURA_RENTA,
            od=od,
            do=do,
            wartosc=wartosc,
            podstawa="Test zwolnienia z art. 82 ust. 8.",
        ),
    )


def _zwolniony(k: Kontekst, osoba_id: int, przychod: Decimal | None) -> bool:
    wynik = usluga_zdrowotna_zrodla.zwolnienie_miesiaca(k, osoba_id, MAJ_2026, przychod, kwotowe=False)
    return bool(wynik.ustalenie("zwolnienie").wartosc)


# Status obejmujący cały miesiąc z kwotą świadczenia wpisaną na ten miesiąc zwalnia z art. 82 ust. 8.
def test_renta_z_kwota_za_caly_miesiac_zwalnia(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    _status_renty(k, osoba, date(2026, 5, 1), None, "1")
    usluga_zapisy.wpisz_kwote(
        k, RODZAJ_WPISOW, KodKwoty.SWIADCZENIE.name.lower(), MAJ_2026, Decimal("2500"), "przeniesione", osoba
    )
    assert _zwolniony(k, osoba, Decimal("100")) is True


# Status przerwany na jeden dzień nie pokrywa miesiąca, więc bez kwoty nie ma odmowy, a zwolnienia też nie ma.
def test_status_przerwany_na_jeden_dzien_nie_pokrywa_miesiaca(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    _status_renty(k, osoba, date(2026, 5, 1), date(2026, 5, 14), "1")
    _status_renty(k, osoba, date(2026, 5, 16), date(2026, 5, 31), "1")
    assert _zwolniony(k, osoba, Decimal("100")) is False


# Status obejmujący cały miesiąc bez kwoty świadczenia odmawia kodem zus.zdrowotna_brak_swiadczenia.
def test_status_bez_kwoty_swiadczenia_odmawia(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    _status_renty(k, osoba, date(2026, 5, 1), None, "1")
    with pytest.raises(Odmowa) as blad:
        usluga_zdrowotna_zrodla.zwolnienie_miesiaca(k, osoba, MAJ_2026, Decimal("100"), kwotowe=False)
    assert blad.value.kod == "zus.zdrowotna_brak_swiadczenia"


# Bez statusu nie ma zwolnienia z emerytury, a ocena nie odmawia.
def test_bez_statusu_zwolnienia_nie_ma(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    assert _zwolniony(k, osoba, Decimal("100")) is False
