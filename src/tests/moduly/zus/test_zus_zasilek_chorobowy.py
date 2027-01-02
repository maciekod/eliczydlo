"""Zasiłek chorobowy właściciela na bazie z migracjami: kody odmów i terminy spraw z ZUS.

Zegar stoi na 2.01.2027. Dane są fikcyjne. Oczekiwane daty są z opisu kroku, a nie z funkcji testowanych.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus import usluga_kartoteka, usluga_zasilek_chorobowy
from eliczydlo.moduly.zus.dane_kartoteka import PodstawaZdrowotnej, Skladka, ZapiszOkres, ZmianaPodstawy
from eliczydlo.moduly.zus.dane_zasilek_chorobowy import OdpowiedziZasilku, PrzyczynaZasilku
from eliczydlo.moduly.zus.reguly_zasilek_chorobowy import (
    KOD_BEZ_CHOROBOWEGO,
    KOD_BRAK_ZADLUZENIA,
    KOD_POPRZEDNI_TYTUL,
    KOD_POZA_UBEZPIECZENIEM,
)
from eliczydlo.przepisy.zbior import ZbiorPrzepisow, wczytaj
from eliczydlo.silnik import potwierdzenie
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

WARSZAWA = ZoneInfo("Europe/Warsaw")
ZEGAR = Zegar(datetime(2027, 1, 2, 12, 0, tzinfo=WARSZAWA))
BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)
NIP_WLASCICIELA = "5260250274"
PESEL_WLASCICIELA = "85030700009"
JDG = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
OD = date(2026, 1, 1)
ZAKRES_PELNY = (Skladka.EMERYTALNE, Skladka.RENTOWE, Skladka.WYPADKOWE, Skladka.CHOROBOWE, Skladka.ZDROWOTNE)
ZAKRES_SPOLECZNY = (Skladka.EMERYTALNE, Skladka.RENTOWE)
# Zgłoszenie przed początkiem okresu mieści się w terminie, więc chorobowe zaczyna się od pierwszego dnia.
ZGLOSZONO_W_TERMINIE = date(2025, 12, 30)
# Niezdolność od 1.09.2026, po ośmiu pełnych miesiącach ubezpieczenia od stycznia 2026.
DZIEN_OD = date(2026, 9, 1)
DZIEN_DO = date(2026, 9, 10)


@pytest.fixture(scope="module")
def przepisy() -> ZbiorPrzepisow:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: ZbiorPrzepisow) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "zasilek.sqlite")
    # Kod odmowy i terminy czyta się z prawdziwych przepisów, a testowe przepisy ich nie mają.
    yield replace(kontekst_testowy(conn), przepisy=przepisy, zegar=ZEGAR)
    conn.close()


def _jdg(k: Kontekst) -> tuple[Kontekst, int]:
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=JDG),),
    )
    k = replace(k, firma=firma)
    wlasciciel = zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie="Jan",
            nazwisko="Testowa",
            pesel=PESEL_WLASCICIELA,
            data_urodzenia=None,
            kobieta=None,
            nip=NIP_WLASCICIELA,
            rola=Rola.WLASCICIEL,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )
    return k, wlasciciel


def _okres(osoba_id: int, *, zakres: tuple[Skladka, ...], do: date | None = None) -> ZapiszOkres:
    return ZapiszOkres(
        id=None,
        osoba_id=osoba_id,
        kod_tytulu="0510",
        od=OD,
        do=do,
        zgloszono=ZGLOSZONO_W_TERMINIE,
        zakres=zakres,
        podstawa_zdrowotnej=PodstawaZdrowotnej.DOCHOD,
        zmiana_podstawy=ZmianaPodstawy.BEZ_ZMIAN,
        podstawa_deklarowana=None,
        rezygnacja_z_ulgi=False,
        wspolpracuje_z=None,
    )


def _zapisz_okres(k: Kontekst, p: ZapiszOkres) -> None:
    podglad = usluga_kartoteka.podglad_zapisz_okres(k, p)
    usluga_kartoteka.zapisz_okres(replace(k, potwierdzony_podglad=potwierdzenie.skrot(podglad)), p)


def _odpowiedzi(zadluzenie: Decimal | None = Decimal("0"), poprzednie: int = 0) -> OdpowiedziZasilku:
    return OdpowiedziZasilku(
        przyczyna=PrzyczynaZasilku.CHOROBA,
        bez_wyczekiwania=False,
        poprzednie_dni_ubezpieczenia=poprzednie,
        dni_wykorzystane=0,
        zadluzenie=zadluzenie,
        poprzednia_podstawa=None,
    )


def _odmowa(k: Kontekst, osoba_id: int, do: date, odpowiedzi: OdpowiedziZasilku, od: date = DZIEN_OD) -> Odmowa:
    with pytest.raises(Odmowa) as blad:
        usluga_zasilek_chorobowy.zasilek_chorobowy_wlasciciela(k, osoba_id, od, do, odpowiedzi)
    return blad.value


def test_odmowa_bez_chorobowego_gdy_zgloszenie_bez_skladki(k: Kontekst) -> None:
    k, wlasciciel = _jdg(k)
    _zapisz_okres(k, _okres(wlasciciel, zakres=ZAKRES_SPOLECZNY))
    blad = _odmowa(k, wlasciciel, DZIEN_DO, _odpowiedzi())
    assert blad.kod == KOD_BEZ_CHOROBOWEGO


def test_odmowa_poza_ubezpieczeniem_gdy_chorobowe_konczy_sie_przed_do(k: Kontekst) -> None:
    k, wlasciciel = _jdg(k)
    _zapisz_okres(k, _okres(wlasciciel, zakres=ZAKRES_PELNY, do=date(2026, 8, 31)))
    blad = _odmowa(k, wlasciciel, DZIEN_DO, _odpowiedzi(), od=date(2026, 8, 15))
    assert blad.kod == KOD_POZA_UBEZPIECZENIEM
    assert blad.pole == "do"


def test_odmowa_brak_zadluzenia_gdy_nie_podano_kwoty(k: Kontekst) -> None:
    k, wlasciciel = _jdg(k)
    _zapisz_okres(k, _okres(wlasciciel, zakres=ZAKRES_PELNY))
    blad = _odmowa(k, wlasciciel, DZIEN_DO, _odpowiedzi(zadluzenie=None))
    assert blad.kod == KOD_BRAK_ZADLUZENIA
    assert blad.pole == "odpowiedzi.zadluzenie"


def test_odmowa_poprzedni_tytul_gdy_sa_dni_z_innego_tytulu(k: Kontekst) -> None:
    k, wlasciciel = _jdg(k)
    _zapisz_okres(k, _okres(wlasciciel, zakres=ZAKRES_PELNY))
    blad = _odmowa(k, wlasciciel, DZIEN_DO, _odpowiedzi(poprzednie=10))
    assert blad.kod == KOD_POPRZEDNI_TYTUL
    assert blad.pole == "odpowiedzi.poprzednie_dni_ubezpieczenia"


def test_termin_odwolania_od_2_04_2026_daje_4_05_2026(przepisy: ZbiorPrzepisow) -> None:
    # Miesiąc od 2.04 to sobota 2.05, a 1 i 3 maja są wolne, więc termin przesuwa się na poniedziałek 4.05.
    assert przepisy.termin("zus.odwolanie_miesiac", date(2026, 4, 2)).dzien == date(2026, 5, 4)


def test_termin_splaty_dla_zasilku_od_1_07_2026_daje_1_01_2027(przepisy: ZbiorPrzepisow) -> None:
    assert przepisy.termin("zus.splata_dla_zasilku", date(2026, 7, 1)).dzien == date(2027, 1, 1)
