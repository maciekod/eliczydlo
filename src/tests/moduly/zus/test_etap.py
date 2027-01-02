"""Zmiana etapu składek właściciela i okresy z ulgami (N07-1-10).

Oczekiwane wartości są z przykładów E-01 do E-09 kroku 10, a nie z funkcji testowanych. Zegar stoi na 2.01.2027.
Dane są fikcyjne, a numery PESEL i NIP mają poprawne sumy kontrolne.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus import usluga_etap, usluga_kartoteka
from eliczydlo.moduly.zus.dane_etap import Etap, PokazPodleganie, ZmienEtap
from eliczydlo.moduly.zus.dane_kartoteka import PodstawaZdrowotnej
from eliczydlo.moduly.zus.dane_tytul import RodzajRenty
from eliczydlo.moduly.zus.operacje_etap import OPERACJE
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
JDG = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
SPOLKA_CYWILNA = Cechy(
    forma=Forma.SPOLKA_CYWILNA,
    ksiega=Ksiega.KPIR,
    opodatkowanie=Opodatkowanie.SKALA,
    vat=StatusVat.CZYNNY,
)
PESEL_WLASCICIELA, NIP_WLASCICIELA = "85030700009", "5260250274"
PESEL_WSPOLPRACUJACEJ, NIP_WSPOLPRACUJACEJ = "44051401359", "1234563218"


@pytest.fixture(scope="module")
def przepisy() -> ZbiorPrzepisow:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: ZbiorPrzepisow) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "etap.sqlite")
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=JDG),),
    )
    yield replace(kontekst_testowy(conn), przepisy=przepisy, zegar=ZEGAR, firma=firma)
    conn.close()


def _osoba(k: Kontekst, imie: str, pesel: str, nip: str, rola: Rola) -> int:
    return zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie=imie,
            nazwisko="Testowa",
            pesel=pesel,
            data_urodzenia=None,
            kobieta=False,
            nip=nip,
            rola=rola,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _wlasciciel(k: Kontekst) -> int:
    return _osoba(k, "Jan", PESEL_WLASCICIELA, NIP_WLASCICIELA, Rola.WLASCICIEL)


def _zmiana(
    osoba_id: int,
    etap: Etap,
    od: date,
    *,
    zgloszono: date | None = None,
    chorobowe: bool = False,
    podstawa: PodstawaZdrowotnej | None = PodstawaZdrowotnej.DOCHOD,
    poczatek: date = date(2026, 10, 1),
    renta: str | None = "0",
    rodzaj_renty: RodzajRenty | None = None,
    niepelnosprawnosc: str | None = "0",
    wspolpracuje_z: int | None = None,
) -> ZmienEtap:
    return ZmienEtap(
        osoba_id=osoba_id,
        etap=etap,
        od=od,
        zgloszono=zgloszono,
        chorobowe=chorobowe,
        podstawa_zdrowotnej=podstawa,
        poczatek_dzialalnosci=poczatek,
        pierwsza_dzialalnosc=True,
        koniec_poprzedniej=None,
        byly_pracodawca=False,
        rolnik_art_5a=False,
        emerytura_renta=renta,
        rodzaj_renty=rodzaj_renty,
        niepelnosprawnosc=niepelnosprawnosc,
        wspolpracuje_z=wspolpracuje_z,
    )


def _potwierdzony(k: Kontekst, podglad: object) -> Kontekst:
    return replace(k, potwierdzony_podglad=potwierdzenie.skrot(podglad))


def _zmien(k: Kontekst, p: ZmienEtap) -> Kontekst:
    podglad = usluga_etap.podglad_zmien_etap(k, p)
    usluga_etap.zmien_etap(_potwierdzony(k, podglad), p)
    return k


# Sprawdza, że podgląd nie zostawia nic w bazie: okres nie powstaje i nie ma ulgi.
def test_podglad_nie_zapisuje_nic(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    usluga_etap.podglad_zmien_etap(k, _zmiana(osoba, Etap.ULGA_NA_START, date(2026, 10, 1)))
    assert usluga_kartoteka.okresy(k, osoba, Okres(date(1, 1, 1), date(9999, 12, 31))) == ()


# E-01: po uldze na start, PREFERENCYJNE od 1.04.2027 daje kod 0570, koniec ulgi 31.03.2029,
# poprzedni okres do 31.03.2027 i podstawę 1485,00.
def test_e01_preferencyjne_po_uldze_na_start(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    _zmien(k, _zmiana(osoba, Etap.ULGA_NA_START, date(2026, 10, 1)))
    podglad = usluga_etap.podglad_zmien_etap(k, _zmiana(osoba, Etap.PREFERENCYJNE, date(2027, 4, 1), poczatek=date(2026, 10, 1)))
    assert podglad.kod_tytulu == "0570"
    assert podglad.koniec_ulgi == date(2029, 3, 31)
    assert podglad.poprzedni_do == date(2027, 3, 31)
    assert podglad.podstawa == Decimal("1485.00")


# E-02: jak E-01, ale renta z niezdolności do pracy daje kod 0572.
def test_e02_renta_z_niezdolnosci_daje_kod_0572(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    _zmien(k, _zmiana(osoba, Etap.ULGA_NA_START, date(2026, 10, 1), renta="0"))
    podglad = usluga_etap.podglad_zmien_etap(
        k,
        _zmiana(osoba, Etap.PREFERENCYJNE, date(2027, 4, 1), renta="2", rodzaj_renty=RodzajRenty.NIEZDOLNOSC),
    )
    assert podglad.kod_tytulu == "0572"


# E-03: MZP od 1.02.2026 zgloszony 9.02.2026 (siódmy dzień 8.02 to niedziela) jest przyjęty z kodem 0590.
def test_e03_mzp_zgloszony_w_terminie_przyjety(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    usluga_zapisy.wpisz_kwote(k, "zus.podstawa_mzp", "podstawa", Okres.rok(2026), Decimal("2465.76"), "przeniesione", osoba)
    podglad = usluga_etap.podglad_zmien_etap(
        k, _zmiana(osoba, Etap.MZP, date(2026, 2, 1), zgloszono=date(2026, 2, 9))
    )
    assert podglad.kod_tytulu == "0590"


# E-04: ten sam MZP zgłoszony 10.02.2026 odmawia kodem zus.mzp_po_terminie.
def test_e04_mzp_po_terminie_odmawia(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    usluga_zapisy.wpisz_kwote(k, "zus.podstawa_mzp", "podstawa", Okres.rok(2026), Decimal("2465.76"), "przeniesione", osoba)
    with pytest.raises(Odmowa) as blad:
        usluga_etap.podglad_zmien_etap(k, _zmiana(osoba, Etap.MZP, date(2026, 2, 1), zgloszono=date(2026, 2, 10)))
    assert blad.value.kod == "zus.mzp_po_terminie"


# E-05: MZP bez podstawy na rok odmawia kodem zus.brak_podstawy_mzp.
def test_e05_mzp_bez_podstawy_odmawia(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    with pytest.raises(Odmowa) as blad:
        usluga_etap.podglad_zmien_etap(k, _zmiana(osoba, Etap.MZP, date(2026, 2, 1), zgloszono=date(2026, 2, 9)))
    assert blad.value.kod == "zus.brak_podstawy_mzp"


# E-06: PELNE od 1.12.2026 z chorobowym, zgłoszone 1.12.2026, daje kod 0510 i podstawę 5652,00.
def test_e06_pelne_z_chorobowym(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    podglad = usluga_etap.podglad_zmien_etap(
        k,
        _zmiana(osoba, Etap.PELNE, date(2026, 12, 1), zgloszono=date(2026, 12, 1), chorobowe=True),
    )
    assert podglad.kod_tytulu == "0510"
    assert podglad.podstawa == Decimal("5652.00")


# E-07: ulga na start bez statusu i bez odpowiedzi odmawia kodem zus.brak_prawa_do_swiadczenia.
def test_e07_bez_statusu_i_odpowiedzi_odmawia(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    p = _zmiana(osoba, Etap.ULGA_NA_START, date(2026, 10, 1), renta=None, niepelnosprawnosc=None)
    with pytest.raises(Odmowa) as blad:
        usluga_etap.podglad_zmien_etap(k, p)
    assert blad.value.kod == "zus.brak_prawa_do_swiadczenia"


# E-08: ulga na start z pustą podstawą zdrowotnej i bez poprzedniego okresu odmawia.
def test_e08_bez_podstawy_zdrowotnej_i_poprzedniego_okresu(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    with pytest.raises(Odmowa) as blad:
        usluga_etap.podglad_zmien_etap(k, _zmiana(osoba, Etap.ULGA_NA_START, date(2026, 10, 1), podstawa=None))
    assert blad.value.kod == "zus.brak_podstawy_zdrowotnej"


# E-09: osoba współpracująca z preferencyjnymi składkami odmawia kodem zus.ulga_nie_dla_tytulu.
def test_e09_osoba_wspolpracujaca_nie_dostaje_preferencji(k: Kontekst) -> None:
    wspolpracujaca = _osoba(k, "Ewa", PESEL_WSPOLPRACUJACEJ, NIP_WSPOLPRACUJACEJ, Rola.OSOBA_WSPOLPRACUJACA)
    with pytest.raises(Odmowa) as blad:
        usluga_etap.podglad_zmien_etap(k, _zmiana(wspolpracujaca, Etap.PREFERENCYJNE, date(2027, 4, 1)))
    assert blad.value.kod == "zus.ulga_nie_dla_tytulu"


def test_historia_podlegania_pokazuje_etap_i_brak_etatu(k: Kontekst) -> None:
    osoba = _wlasciciel(k)
    _zmien(k, _zmiana(osoba, Etap.ULGA_NA_START, date(2026, 10, 1)))
    historia = usluga_etap.historia_podlegania(
        k, PokazPodleganie(osoba_id=osoba, okres=Okres(date(2026, 1, 1), date(2027, 12, 31)))
    )
    assert len(historia.wiersze) == 1
    wiersz = historia.wiersze[0]
    assert wiersz.etap == "ulga na start"
    assert wiersz.etat is None


def test_ma_kartoteke_w_jdg_i_w_spolce_bez_okresu(k: Kontekst) -> None:
    assert usluga_etap.ma_kartoteke(k) is True
    spolka = replace(k, firma=Firma(id="firma-testowa", nazwa="Firma testowa", okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=SPOLKA_CYWILNA),)))
    assert usluga_etap.ma_kartoteke(spolka) is False


def test_operacje_zawieraja_etap_i_podleganie() -> None:
    assert {op.klucz for op in OPERACJE} == {"zus.etap_zmien", "zus.podleganie_pokaz"}
