"""Doradca płac: koszt podwyżki, potrącenie z pensji i składki z powołania w roku.

Oczekiwane wartości są przepisane z przykładów, a nie liczone usługą. Dane są fikcyjne.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.place import usluga_doradca_place
from eliczydlo.moduly.place.dane_doradca_place import DaneKosztuPodwyzki, DanePotracenia
from eliczydlo.moduly.place.reguly_doradca_place import WYBOR_KOSZT_PODWYZKI, WYBOR_POTRACENIA
from eliczydlo.moduly.place.usluga_doradca_place import koszt_podwyzki, powolanie_roczne
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.slad import Obliczenie
from tests.atrapy.kontekst import kontekst_testowy

JDG_SKALA = Cechy(Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA, StatusVat.CZYNNY)
DZIEN_2026 = date(2026, 12, 15)
STOPA_1_67 = Decimal("0.0167")


def _podwyzka(stare: str, nowe: str, dzien: date = DZIEN_2026) -> Obliczenie:
    dane = DaneKosztuPodwyzki(
        stare=Decimal(stare), nowe=Decimal(nowe), stopa_wypadkowa=STOPA_1_67, dni_miesiaca=31,
    )
    return policz(WYBOR_KOSZT_PODWYZKI, dane, cechy=JDG_SKALA, na_dzien=dzien, przepisy=wczytaj())


def _potracenie(netto: str, minimalne: str, alimenty: bool, dzien: date = date(2026, 11, 5)) -> Obliczenie:
    dane = DanePotracenia(netto=Decimal(netto), minimalne_netto=Decimal(minimalne), alimenty=alimenty)
    return policz(WYBOR_POTRACENIA, dane, cechy=JDG_SKALA, na_dzien=dzien, przepisy=wczytaj())


# Przykład pierwszy: 5000 na 6000, koszt stary 6024,00, koszt nowy 7228,80.
@pytest.mark.parametrize(
    ("stare", "nowe", "dzien", "koszt", "wzrost", "koszt_nowy"),
    [
        pytest.param("5000", "6000", DZIEN_2026, "1204.80", "1000.00", "7228.80", id="14-01"),
        pytest.param("4800", "4806", DZIEN_2026, "124.84", "6.00", "5790.28", id="14-02-prog-funduszu-pracy"),
        pytest.param("5000", "5000", DZIEN_2026, "0.00", "0.00", "6024.00", id="14-03-bez-zmiany"),
        pytest.param("5000", "5001", DZIEN_2026, "1.21", "1.00", "6025.21", id="14-06-grosz"),
        pytest.param("5000", "6000", date(2026, 1, 2), "1204.80", "1000.00", "7228.80", id="14-13-najstarszy-rok"),
    ],
)
def test_przyklad_koszt_podwyzki(
    stare: str, nowe: str, dzien: date, koszt: str, wzrost: str, koszt_nowy: str,
) -> None:
    o = _podwyzka(stare, nowe, dzien)
    assert o.kwota("koszt_podwyzki").wartosc == Decimal(koszt)
    assert o.kwota("wzrost_placy").wartosc == Decimal(wzrost)
    assert o.kwota("koszt_nowy").wartosc == Decimal(koszt_nowy)


def test_przyklad_14_04_nowa_placa_nizsza_odmowa() -> None:
    with pytest.raises(Odmowa) as blad:
        _podwyzka("5000", "4999")
    assert blad.value.kod == "place.podwyzka_nizsza"
    assert blad.value.pole == "nowe"


def test_przyklad_14_05_stawki_2027_nieogloszone() -> None:
    with pytest.raises(Odmowa) as blad:
        _podwyzka("5000", "6000", date(2027, 1, 4))
    assert blad.value.kod == "przepisy.brak_wartosci"


def test_przyklad_14_07_alimenty_wieksza_czesc_sie_potraca() -> None:
    # 4000 × 0,6 = 2400 potrącenia, zostaje 1600.
    o = _potracenie("4000", "3605", alimenty=True)
    assert o.kwota("najwyzej").wartosc == Decimal("2400")
    assert o.kwota("zostaje").wartosc == Decimal("1600")


def test_przyklad_14_08_inne_mniejsza_z_polowy_i_nadwyzki() -> None:
    # Połowa 2000, nadwyżka ponad kwotę wolną 395, potrącenie 395, zostaje 3605.
    o = _potracenie("4000", "3605", alimenty=False)
    assert o.kwota("najwyzej").wartosc == Decimal("395")
    assert o.kwota("zostaje").wartosc == Decimal("3605")


@pytest.mark.parametrize(
    ("netto", "wynik"),
    [
        pytest.param("3604", "0", id="14-09-ponizej"),
        pytest.param("3605", "0", id="14-09-rowno"),
        pytest.param("3606", "1", id="14-09-powyzej"),
        pytest.param("7209", "3604", id="14-10-polowa-nizsza"),
        pytest.param("7210", "3605", id="14-10-rowno"),
        pytest.param("7211", "3605.50", id="14-10-polowa-wyzsza"),
    ],
)
def test_przyklad_potracenia_inne_od_kwoty_wolnej(netto: str, wynik: str) -> None:
    o = _potracenie(netto, "3605", alimenty=False)
    assert o.kwota("najwyzej").wartosc == Decimal(wynik)


def test_przyklad_14_11_przed_najstarszym_stanem_odmowa() -> None:
    with pytest.raises(Odmowa) as blad:
        _potracenie("100", "3605", alimenty=True, dzien=date(2023, 6, 12))
    assert blad.value.kod == "przepisy.brak_reguly"


@pytest.mark.parametrize("dzien", [date(2023, 6, 13), date(2026, 11, 4)], ids=["najstarszy", "2026-11-04"])
def test_przyklad_14_11_alimenty_60(dzien: date) -> None:
    o = _potracenie("100", "3605", alimenty=True, dzien=dzien)
    assert o.kwota("najwyzej").wartosc == Decimal("60")


def test_grosz_ponad_kwota_wolna_potraca_grosz() -> None:
    # Grosz ponad kwotę wolną potrąca się w całości, bo połowa nie jest zaokrąglana.
    o = _potracenie("3605.01", "3605", alimenty=False)
    assert o.kwota("najwyzej").wartosc == Decimal("0.01")
    assert o.kwota("zostaje").wartosc == Decimal("3605.00")


def test_alimenty_nie_maja_kwoty_wolnej() -> None:
    # Kwota wolna z art. 87(1) § 1 pkt 1 nie dotyczy świadczeń alimentacyjnych: 3605 × 0,6 = 2163.
    o = _potracenie("3605", "3605", alimenty=True)
    assert o.kwota("najwyzej").wartosc == Decimal("2163.00")
    assert o.kwota("zostaje").wartosc == Decimal("1442.00")


def test_czesc_etatu_kwota_wolna_ze_zmniejszonej_kwoty() -> None:
    # Minimalne netto 1802,50 podaje wołający dla połowy etatu (art. 87(1) § 2). 1803 − 1802,50 = 0,50.
    o = _potracenie("1803", "1802.50", alimenty=False)
    assert o.kwota("najwyzej").wartosc == Decimal("0.50")
    assert o.kwota("zostaje").wartosc == Decimal("1802.50")


@pytest.mark.parametrize(
    ("netto", "minimalne", "pole"),
    [
        pytest.param("-1", "3605", "netto", id="14-12-netto"),
        pytest.param("4000", "-1", "minimalne_netto", id="14-12-minimalne"),
    ],
)
def test_przyklad_14_12_ujemna_kwota_odmowa(netto: str, minimalne: str, pole: str) -> None:
    with pytest.raises(Odmowa) as blad:
        _potracenie(netto, minimalne, alimenty=False)
    assert blad.value.kod == "place.potracenie_kwoty"
    assert blad.value.pole == pole


@pytest.fixture
def k() -> Iterator[Kontekst]:
    polaczenie = sqlite3.connect(":memory:")
    yield replace(kontekst_testowy(polaczenie), przepisy=wczytaj())
    polaczenie.close()


def test_przyklad_powolanie_12000_rocznie(k: Kontekst) -> None:
    # 1000 zł miesięcznie, składka 9 % bez obniżenia: 12 × 90,00 = 1080,00; koszty 250 zł miesięcznie: 3000,00.
    o = powolanie_roczne(k, Decimal("12000"), 2026)
    assert o.zdrowotna.kwota("skladka_zdrowotna").wartosc == Decimal("1080.00")
    assert o.koszty.kwota("koszty").wartosc == Decimal("3000.00")


def test_usluga_koszt_podwyzki_bierze_stope_z_odczytu(
    k: Kontekst, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(usluga_doradca_place, "stopa_wypadkowa", lambda _k, _dzien: STOPA_1_67)
    o = koszt_podwyzki(k, Decimal("5000"), Decimal("6000"), DZIEN_2026)
    assert o.kwota("koszt_podwyzki").wartosc == Decimal("1204.80")
