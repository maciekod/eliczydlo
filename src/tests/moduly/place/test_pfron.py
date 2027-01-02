"""Wpłata na PFRON: przykłady 5-01 do 5-21 z opisu N06-place-3-5, bez poprawek.

Oczekiwane wartości są przepisane z przykładów w `N06-place-3z3.przyklady.md`, a nie liczone regułą.
Wiersze 5-01 do 5-19 sprawdza reguła na podanych etatach. Odmowy i brak odpowiedzi sprawdza usługa na umowach.
Osoby i firmy są fikcyjne.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.place.dane_pfron import DanePfron, PoliczPfron
from eliczydlo.moduly.place.dane_umowa import DodajUmowe, Kup, RodzajUmowy
from eliczydlo.moduly.place.operacje_pfron import OPERACJE_PFRON, FormaPfron
from eliczydlo.moduly.place.reguly_pfron import WYBOR_PFRON
from eliczydlo.moduly.place.usluga_pfron import wplata_pfron_zapisana, wplata_pfron_za, zapisz_odpowiedzi_pfron
from eliczydlo.moduly.place.usluga_umowy import dodaj_umowe
from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus.dane_kartoteka import Skladka
from eliczydlo.przepisy import zbior
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)
WSZYSTKIE_SKLADKI = (Skladka.EMERYTALNE, Skladka.RENTOWE, Skladka.WYPADKOWE, Skladka.CHOROBOWE, Skladka.ZDROWOTNE)
GRUDZIEN_2026 = date(2026, 12, 31)
LISTOPAD_2026 = date(2026, 11, 30)
WRZESIEN_2026 = date(2026, 9, 30)
SIERPIEN_2026 = date(2026, 8, 31)
MARZEC_2027 = date(2027, 3, 31)


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    polaczenie = baza_testowa(tmp_path / "pfron.sqlite")
    yield replace(kontekst_testowy(polaczenie), przepisy=zbior.wczytaj())
    polaczenie.close()


def _wplata(
    k: Kontekst,
    *,
    etaty: str,
    na_dzien: date,
    niepelnosprawni: str = "0",
    wylaczone: str = "0",
    wylaczone_z_orzeczeniem: str = "0",
    upadlosc: bool = False,
    certyfikat: bool = False,
) -> Decimal:
    dane = DanePfron(
        etaty=Decimal(etaty),
        etaty_niepelnosprawnych=Decimal(niepelnosprawni),
        wylaczone_etaty=Decimal(wylaczone),
        wylaczone_z_orzeczeniem=Decimal(wylaczone_z_orzeczeniem),
        upadlosc=upadlosc,
        certyfikat=certyfikat,
    )
    o = policz(WYBOR_PFRON, dane, cechy=k.firma.na_dzien(na_dzien), na_dzien=na_dzien, przepisy=k.przepisy)
    return o.kwota("wplata").wartosc


def _odmowa(kod: str, wywolanie: Callable[[], object]) -> Odmowa:
    with pytest.raises(Odmowa) as blad:
        wywolanie()
    assert blad.value.kod == kod
    return blad.value


def _osoba(k: Kontekst, imie: str) -> int:
    return zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie=imie,
            nazwisko="Testowy",
            pesel=None,
            data_urodzenia=date(1980, 1, 1),
            kobieta=False,
            nip=None,
            rola=Rola.PRACOWNIK,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _zatrudnij(k: Kontekst, ile: int) -> None:
    """Umowy o pracę na pełny etat, po jednej osobie, od początku roku 2026."""
    for n in range(ile):
        osoba_id = _osoba(k, f"Pracownik{n}")
        dodaj_umowe(
            k,
            DodajUmowe(
                osoba_id=osoba_id,
                rodzaj=RodzajUmowy.UMOWA_O_PRACE,
                kontrakt_menedzerski=False,
                od=date(2026, 1, 1),
                do=None,
                wynagradzany=True,
                kup=Kup.PODSTAWOWE,
                pit2=False,
                pit2_platnikow=None,
                wniosek_31c=False,
                inny_tytul=None,
                inny_tytul_data=None,
                zarzad_inny_platnik=None,
                wymiar_licznik=1,
                wymiar_mianownik=1,
                norma_dobowa=None,
                dzielo_na_rzecz_pracodawcy=None,
                zwolnienie_fp=None,
                zwolnienie_fp_data=None,
                naleznosc_umowy=None,
                naleznosc_nieokreslona=False,
                dzialalnosc_oswiadczenie_data=None,
                skladki=WSZYSTKIE_SKLADKI,
            ),
        )


GRUDZIEN = Okres.miesiac(2026, 12)


# Przykład 5-01: 24,99 etatu, poniżej progu 25, wpłaty nie ma.
def test_przyklad_5_01_ponizej_progu_zero(k: Kontekst) -> None:
    assert _wplata(k, etaty="24.99", na_dzien=GRUDZIEN_2026) == Decimal(0)


# Przykład 5-02: 25 etatów bez osób z orzeczeniem, grudzień 2026: 9317,01 x 0,4065 x 1,5 = 5681,0468475, zaokrąglone do złotego.
def test_przyklad_5_02_prog_25_grudzien_2026(k: Kontekst) -> None:
    assert _wplata(k, etaty="25", na_dzien=GRUDZIEN_2026) == Decimal("5681")


# Przykład 5-03: 25,01 etatu, brakuje 1,5006: 5683,3192662, zaokrąglone do 5683.
def test_przyklad_5_03_powyzej_progu_25_01(k: Kontekst) -> None:
    assert _wplata(k, etaty="25.01", na_dzien=GRUDZIEN_2026) == Decimal("5683")


# Przykład 5-04: 50 etatów, 2,99 z orzeczeniem, brakuje 0,01: 37,87364565, zaokrąglone w górę do 38.
def test_przyklad_5_04_brakuje_0_01_etatu_zaokraglone_do_38(k: Kontekst) -> None:
    assert _wplata(k, etaty="50", niepelnosprawni="2.99", na_dzien=GRUDZIEN_2026) == Decimal("38")


# Przykład 5-05: 50 etatów, 3 z orzeczeniem, wskaźnik 6 % równo osiągnięty, wpłaty nie ma.
def test_przyklad_5_05_wskaznik_rowno_6_procent_zero(k: Kontekst) -> None:
    assert _wplata(k, etaty="50", niepelnosprawni="3", na_dzien=GRUDZIEN_2026) == Decimal(0)


# Przykład 5-06: 50 etatów, 3,01 z orzeczeniem, powyżej wskaźnika, wpłaty nie ma.
def test_przyklad_5_06_wskaznik_powyzej_zero(k: Kontekst) -> None:
    assert _wplata(k, etaty="50", niepelnosprawni="3.01", na_dzien=GRUDZIEN_2026) == Decimal(0)


# Przykład 5-07: 26 etatów, odliczono 1,01, zostaje 24,99: poniżej progu, wpłaty nie ma.
def test_przyklad_5_07_odliczone_etaty_schodza_ponizej_progu(k: Kontekst) -> None:
    assert _wplata(k, etaty="26", wylaczone="1.01", na_dzien=GRUDZIEN_2026) == Decimal(0)


# Przykład 5-08: 52 etaty, 2 z orzeczeniem, odliczono 2 etaty i 1 z orzeczeniem: stan 50, z orzeczeniem 1, brakuje 2: 7574,72913, zaokrąglone do 7575.
def test_przyklad_5_08_odliczenia_z_orzeczeniem(k: Kontekst) -> None:
    wynik = _wplata(
        k,
        etaty="52",
        niepelnosprawni="2",
        wylaczone="2",
        wylaczone_z_orzeczeniem="1",
        na_dzien=GRUDZIEN_2026,
    )
    assert wynik == Decimal("7575")


# Przykład 5-09: jak 5-02 z certyfikatem dostępności: 5681,0468475 x 0,95 = 5396,994505125, zaokrąglone do 5397.
def test_przyklad_5_09_certyfikat_obniza_o_5_procent(k: Kontekst) -> None:
    assert _wplata(k, etaty="25", certyfikat=True, na_dzien=GRUDZIEN_2026) == Decimal("5397")


# Przykład 5-10: jak 5-02, ale ogłoszona upadłość: z wpłat zwalnia art. 21 ust. 3.
def test_przyklad_5_10_upadlosc_zwalnia_z_wplaty(k: Kontekst) -> None:
    assert _wplata(k, etaty="25", upadlosc=True, na_dzien=GRUDZIEN_2026) == Decimal(0)


# Przykład 5-11: 25 etatów, listopad 2026, przeciętne 9233,13: 9233,13 x 0,4065 x 1,5 = 5629,9010175, zaokrąglone do 5630.
def test_przyklad_5_11_listopad_2026_przeciecte_9233_13(k: Kontekst) -> None:
    assert _wplata(k, etaty="25", na_dzien=LISTOPAD_2026) == Decimal("5630")


# Przykład 5-12: 25 etatów, marzec 2027: komunikatu GUS za IV kwartał 2026 jeszcze nie ma, więc program odmawia.
def test_przyklad_5_12_marzec_2027_brak_przecietnego_wynagrodzenia(k: Kontekst) -> None:
    _odmowa("przepisy.brak_wartosci", lambda: _wplata(k, etaty="25", na_dzien=MARZEC_2027))


# Przykład 5-13: 25 etatów, sierpień 2026 sprzed daty wejścia reguły: program nie zna tej reguły.
def test_przyklad_5_13_sierpien_2026_przed_wejsciem_reguly(k: Kontekst) -> None:
    _odmowa("przepisy.brak_reguly", lambda: _wplata(k, etaty="25", na_dzien=SIERPIEN_2026))


# Przykład 5-14: 25 etatów, wrzesień 2026 (najstarsze okno): 9233,13 daje 5630.
def test_przyklad_5_14_wrzesien_2026_najstarsze_okno(k: Kontekst) -> None:
    assert _wplata(k, etaty="25", na_dzien=WRZESIEN_2026) == Decimal("5630")


# Przykład 5-16: 25,03 etatu, brakuje 1,5018: 5687,864104, zaokrąglone do 5688.
def test_przyklad_5_16_25_03_etatu(k: Kontekst) -> None:
    assert _wplata(k, etaty="25.03", na_dzien=GRUDZIEN_2026) == Decimal("5688")


# Przykład 5-17: 25,11 etatu, brakuje 1,5066: 5706,043454, zaokrąglone do 5706.
def test_przyklad_5_17_25_11_etatu(k: Kontekst) -> None:
    assert _wplata(k, etaty="25.11", na_dzien=GRUDZIEN_2026) == Decimal("5706")


# Przykład 5-18: 25,02 etatu, brakuje 1,5012: 5685,591685, zaokrąglone do 5686.
def test_przyklad_5_18_25_02_etatu(k: Kontekst) -> None:
    assert _wplata(k, etaty="25.02", na_dzien=GRUDZIEN_2026) == Decimal("5686")


# Przykład 5-19: 50 etatów, 2,88 z orzeczeniem, brakuje 0,12: 454,4837478, zaokrąglone do 454.
def test_przyklad_5_19_brakuje_0_12_etatu(k: Kontekst) -> None:
    assert _wplata(k, etaty="50", niepelnosprawni="2.88", na_dzien=GRUDZIEN_2026) == Decimal("454")


# Przykład 5-15: 30 etatów, odliczono 31: odmowa z usługi, zanim reguła cokolwiek policzy.
def test_przyklad_5_15_odliczone_wiecej_niz_etatow_odmowa(k: Kontekst) -> None:
    _zatrudnij(k, 30)
    _odmowa(
        "place.pfron_wylaczenia",
        lambda: wplata_pfron_za(
            k,
            PoliczPfron(
                miesiac=GRUDZIEN,
                wylaczone_etaty=Decimal("31"),
                wylaczone_z_orzeczeniem=Decimal("0"),
                upadlosc=False,
                certyfikat=False,
            ),
        ),
    )


# Przykład 5-21: 25 etatów bez zapisanych odpowiedzi: program nie wie, które etaty odliczyć.
def test_przyklad_5_21_25_etatow_bez_odpowiedzi_odmowa(k: Kontekst) -> None:
    _zatrudnij(k, 25)
    _odmowa("place.pfron_bez_odpowiedzi", lambda: wplata_pfron_zapisana(k, GRUDZIEN))


# Przykład 5-21: 24 etaty bez zapisanych odpowiedzi: poniżej progu wpłaty nie ma, więc wiersza nie ma.
def test_przyklad_5_21_24_etaty_bez_odpowiedzi_brak_wiersza(k: Kontekst) -> None:
    _zatrudnij(k, 24)
    assert wplata_pfron_zapisana(k, GRUDZIEN) is None


# Zapisane odpowiedzi liczą się tak samo jak odpowiedzi podane wprost: 25 etatów bez odliczeń daje 5681.
def test_zapisane_odpowiedzi_licza_jak_podane(k: Kontekst) -> None:
    _zatrudnij(k, 25)
    zapisz_odpowiedzi_pfron(
        k,
        PoliczPfron(
            miesiac=GRUDZIEN,
            wylaczone_etaty=Decimal("0"),
            wylaczone_z_orzeczeniem=Decimal("0"),
            upadlosc=False,
            certyfikat=False,
        ),
    )
    wynik = wplata_pfron_zapisana(k, GRUDZIEN)
    assert wynik is not None
    assert wynik.obliczenie.kwota("wplata").wartosc == Decimal("5681")


# Operacja odczytu liczy z formularza tak samo jak usługa: 25 etatów w grudniu 2026 daje 5681.
def test_operacja_odczytu_liczy_z_formularza(k: Kontekst) -> None:
    _zatrudnij(k, 25)
    operacja = OPERACJE_PFRON[0]
    assert operacja.klucz == "place.pfron"
    forma = FormaPfron(
        rok=2026,
        miesiac=12,
        wylaczone_etaty=Decimal("0"),
        wylaczone_z_orzeczeniem=Decimal("0"),
        upadlosc=False,
        certyfikat=False,
    )
    wynik = operacja.wykonaj(k, forma)
    assert wynik.obliczenie.kwota("wplata").wartosc == Decimal("5681")
