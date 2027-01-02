"""Usługa korekty przychodu i kosztu na prawdziwej bazie: przypadki z opisu N01-3-6 dla ksiąg i zmiany formy.

Wartości oczekiwane przepisano z opisu kroku. Sumy okresu pochodzą z dekretów, a nie z liczb wpisanych w teście.
Ścieżka KPiR nie jest tu pokryta, bo jej sum nie zakłada żaden fixture tego pliku.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.ksiegi import usluga as ksiegi_usluga
from eliczydlo.moduly.ksiegi import usluga_podatek as ksiegi_podatek
from eliczydlo.moduly.ksiegi.dane_dekret import PozycjaDekretu, RodzajDowodu, Strona, ZapiszDekret
from eliczydlo.moduly.ksiegi.dane_konto import WczytajPlanWzorcowy
from eliczydlo.moduly.ksiegi.dane_okres import OtworzOkres, RodzajOkresu
from eliczydlo.moduly.ksiegi.dane_podatek import RozniceKsiag, ZapiszRozniceKsiag
from eliczydlo.moduly.pit import usluga as pit
from eliczydlo.moduly.pit.dane_korekta import PrzyczynaKorekty, PytanieKorekty
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

PRZEPISY = wczytaj()
_ZEGAR = datetime(2027, 2, 10, 12, 0, tzinfo=UTC)
_SKALA_KSIEGI = Cechy(
    forma=Forma.JDG, ksiega=Ksiega.KSIEGI_RACHUNKOWE, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY
)
_LINIOWY_KSIEGI = Cechy(
    forma=Forma.JDG, ksiega=Ksiega.KSIEGI_RACHUNKOWE, opodatkowanie=Opodatkowanie.LINIOWY, vat=StatusVat.CZYNNY
)
_RYCZALT = Cechy(
    forma=Forma.JDG, ksiega=Ksiega.EWIDENCJA_RYCZALTU, opodatkowanie=Opodatkowanie.RYCZALT, vat=StatusVat.CZYNNY
)


def _firma(*okresy: tuple[Okno, Cechy]) -> Firma:
    return Firma(
        id="firma-korekta",
        nazwa="Firma testowa",
        okresy=tuple(OkresCech(okno=okno, cechy=cechy) for okno, cechy in okresy),
    )


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Callable[[Firma], Kontekst]]:
    conn = baza_testowa(tmp_path / "firma.sqlite")

    def otworz(firma: Firma) -> Kontekst:
        kontekst = dataclasses.replace(kontekst_testowy(conn), firma=firma, przepisy=PRZEPISY, zegar=Zegar(_ZEGAR))
        ksiegi_usluga.wczytaj_plan_wzorcowy(kontekst, WczytajPlanWzorcowy())
        ksiegi_usluga.otworz_okres(
            kontekst, OtworzOkres("2026", date(2026, 1, 1), date(2026, 12, 31), RodzajOkresu.ZWYKLY, None, None)
        )
        return kontekst

    yield otworz
    conn.close()


def _dekret(k: Kontekst, data: date, konto: str, kwota: str) -> None:
    """Dekret z dwoma zapisami: konto wynikowe i kasa 130 po tej samej kwocie."""
    strona_wynikowa = Strona.WN if konto.startswith("402") else Strona.MA
    strona_kasy = Strona.MA if strona_wynikowa is Strona.WN else Strona.WN
    ksiegi_usluga.zapisz_dekret(
        k,
        ZapiszDekret(
            data_operacji=data,
            data_ujecia=data,
            rodzaj_dowodu=RodzajDowodu.ZEWNETRZNY_OBCY,
            numer_dowodu=f"D {data.isoformat()} {konto}",
            data_dowodu=None,
            opis="Dekret testowy",
            osoba_odpowiedzialna="Anna",
            pozycje=(
                PozycjaDekretu(konto=konto, strona=strona_wynikowa, kwota=Decimal(kwota)),
                PozycjaDekretu(konto="130", strona=strona_kasy, kwota=Decimal(kwota)),
            ),
        ),
    )


def _zero_roznic(k: Kontekst, okres: Okres) -> None:
    # Sumy z ksiąg wymagają wpisu różnic za każdy miesiąc, więc grudzień dostaje wpis zerowy.
    zero = Decimal(0)
    ksiegi_podatek.zapisz_roznice(
        k,
        ZapiszRozniceKsiag(
            miesiac=okres,
            roznice=RozniceKsiag(zero, zero, zero, zero, zero, zero, zero, zero),
            zbycie_przychod=zero,
            zbycie_koszt=zero,
            spoleczne_wlasciciela=zero,
            zdrowotna_wlasciciela=zero,
        ),
    )


def _zaprzestanie(k: Kontekst, dzien: date) -> None:
    k.conn.execute("UPDATE podmiot SET data_zakonczenia = ? WHERE id = 1", (dzien.isoformat(),))


def _pytanie(zmiana: str, data_pierwotna: date, przyczyna: PrzyczynaKorekty = PrzyczynaKorekty.POZNIEJSZE_ZDARZENIE) -> PytanieKorekty:
    return PytanieKorekty(
        zmiana=Decimal(zmiana),
        przyczyna=przyczyna,
        data_pierwotna=data_pierwotna,
        przedawnione=False,
        ceny_transferowe=False,
    )


# Przykład C-12 w usłudze: firma ma księgi do 31.12.2026 i ryczałt od 1.01.2027. Korekta 10.02.2027 na −500.
def test_c12_usluga_korekty_przychodu_na_koncu_roku_2026(k: Callable[[Firma], Kontekst]) -> None:
    firma = _firma(
        (Okno(date(2026, 1, 1), date(2026, 12, 31)), _SKALA_KSIEGI),
        (Okno(date(2027, 1, 1), None), _RYCZALT),
    )
    kontekst = k(firma)
    _dekret(kontekst, date(2026, 12, 15), "700", "499.00")
    _zero_roznic(kontekst, Okres.miesiac(2026, 12))
    assert pit.koniec_ostatniego_okresu(kontekst, date(2026, 11, 10), date(2027, 2, 10)) == date(2026, 12, 31)
    wynik = pit.korekta_przychodu(kontekst, _pytanie("-500", date(2026, 11, 10)), date(2027, 2, 10))
    assert (wynik.kwota("zmiana_przychodu").wartosc, wynik.kwota("zwiekszenie_kosztow").wartosc) == (
        Decimal("-499"),
        Decimal("1"),
    )


# Przykład E-12 w usłudze: koszt grudnia 2026 wynosi 499, korekta 10.02.2027 na −500.
def test_e12_usluga_korekty_kosztu_na_koncu_roku_2026(k: Callable[[Firma], Kontekst]) -> None:
    firma = _firma(
        (Okno(date(2026, 1, 1), date(2026, 12, 31)), _SKALA_KSIEGI),
        (Okno(date(2027, 1, 1), None), _RYCZALT),
    )
    kontekst = k(firma)
    _dekret(kontekst, date(2026, 12, 15), "402", "499.00")
    _zero_roznic(kontekst, Okres.miesiac(2026, 12))
    wynik = pit.korekta_kosztu(kontekst, _pytanie("-500", date(2026, 11, 10)), date(2027, 2, 10))
    assert (wynik.kwota("zmiana_kosztu").wartosc, wynik.kwota("zwiekszenie_przychodu").wartosc) == (
        Decimal("-499"),
        Decimal("1"),
    )


# Przykład E-13 w usłudze: liniowy do 31.12.2026, ryczałt od 1.01.2027, korekta −200 w marcu 2027.
def test_e13_usluga_korekty_kosztu_po_zmianie_formy(k: Callable[[Firma], Kontekst]) -> None:
    firma = _firma(
        (Okno(date(2026, 1, 1), date(2026, 12, 31)), _LINIOWY_KSIEGI),
        (Okno(date(2027, 1, 1), None), _RYCZALT),
    )
    kontekst = k(firma)
    _dekret(kontekst, date(2026, 12, 15), "402", "1000.00")
    _zero_roznic(kontekst, Okres.miesiac(2026, 12))
    wynik = pit.korekta_kosztu(kontekst, _pytanie("-200", date(2026, 12, 10)), date(2027, 3, 10))
    assert (wynik.kwota("zmiana_kosztu").wartosc, wynik.kwota("zwiekszenie_przychodu").wartosc) == (
        Decimal("-200"),
        Decimal("0"),
    )


# Sprzedaż z 10.01.2027 leży w okresie ryczałtu, więc cechy tego dnia decydują o odmowie.
def test_sprzedaz_w_okresie_ryczaltu_odmawia(k: Callable[[Firma], Kontekst]) -> None:
    firma = _firma(
        (Okno(date(2026, 1, 1), date(2026, 12, 31)), _SKALA_KSIEGI),
        (Okno(date(2027, 1, 1), None), _RYCZALT),
    )
    kontekst = k(firma)
    with pytest.raises(Odmowa) as blad:
        pit.korekta_przychodu(kontekst, _pytanie("-500", date(2027, 1, 10)), date(2027, 2, 10))
    assert blad.value.kod == "pit.korekta_w_ryczalcie"


# Skala do 31.12.2026, potem liniowy bez ryczałtu: granicy nie ma, korekta z lutego idzie do lutego.
def test_zmiana_skali_na_liniowy_nie_daje_granicy(k: Callable[[Firma], Kontekst]) -> None:
    firma = _firma(
        (Okno(date(2026, 1, 1), date(2026, 12, 31)), _SKALA_KSIEGI),
        (Okno(date(2027, 1, 1), None), _LINIOWY_KSIEGI),
    )
    kontekst = k(firma)
    assert pit.koniec_ostatniego_okresu(kontekst, date(2026, 11, 10), date(2027, 2, 10)) is None


# Zaprzestanie 30.09.2026 daje koniec 30.09.2026, a cechy bierze się z tego dnia, nie z 5.11.2026.
def test_zaprzestanie_daje_koniec_bez_brakujacych_cech(k: Callable[[Firma], Kontekst]) -> None:
    firma = _firma((Okno(date(2026, 1, 1), date(2026, 9, 30)), _SKALA_KSIEGI))
    kontekst = k(firma)
    _zaprzestanie(kontekst, date(2026, 9, 30))
    assert pit.koniec_ostatniego_okresu(kontekst, date(2026, 6, 10), date(2026, 11, 5)) == date(2026, 9, 30)
