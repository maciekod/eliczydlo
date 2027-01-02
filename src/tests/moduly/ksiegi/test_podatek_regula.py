"""Reguła dochodu z ksiąg na wartościach przykładów 16.1 do 16.6 z opisu kroku N08-1-16.

Wartości oczekiwane przepisano z opisu. Kod nie jest używany do ich wyliczenia.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.ksiegi.dane_podatek import DaneDochoduKsiag, RozniceKsiag
from eliczydlo.moduly.ksiegi.reguly_podatek import WYBOR_DOCHOD
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega, Opodatkowanie, StatusVat
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.slad import Obliczenie

PRZEPISY = wczytaj()
_STYCZEN_2027 = date(2027, 1, 31)
_JDG = Cechy(
    forma=Forma.JDG,
    ksiega=Ksiega.KSIEGI_RACHUNKOWE,
    opodatkowanie=Opodatkowanie.SKALA,
    vat=StatusVat.CZYNNY,
)


def _roznice_161() -> RozniceKsiag:
    return RozniceKsiag(
        przychody_zwolnione=Decimal("1000"),
        przychody_nieopodatkowane_w_roku=Decimal("2000"),
        przychody_z_ksiag_lat_ubieglych=Decimal("500"),
        przychody_spoza_ksiag=Decimal("300"),
        koszty_trwale_nkup=Decimal("4000"),
        koszty_nkup_w_roku=Decimal("1500"),
        koszty_z_ksiag_lat_ubieglych=Decimal("700"),
        koszty_spoza_ksiag=Decimal("200"),
    )


def _roznice_zero() -> RozniceKsiag:
    zero = Decimal(0)
    return RozniceKsiag(zero, zero, zero, zero, zero, zero, zero, zero)


def _dane_161() -> DaneDochoduKsiag:
    return DaneDochoduKsiag(
        przychody_ksiag=Decimal("100000"), koszty_ksiag=Decimal("60000"), roznice=_roznice_161()
    )


def _dane_162() -> DaneDochoduKsiag:
    return DaneDochoduKsiag(
        przychody_ksiag=Decimal("50000"), koszty_ksiag=Decimal("60000"), roznice=_roznice_zero()
    )


def _liczy(dane: DaneDochoduKsiag, cechy: Cechy = _JDG, dzien: date = _STYCZEN_2027) -> Obliczenie:
    return policz(WYBOR_DOCHOD, dane, cechy=cechy, na_dzien=dzien, przepisy=PRZEPISY)


# Przykład 16.1: przychód 97 800,00, koszty 55 400,00, dochód 42 400,00.
def test_16_1_jdg_z_ksiegami_liczy_dochod() -> None:
    wynik = _liczy(_dane_161())
    assert (wynik.kwota("przychod").wartosc, wynik.kwota("koszty").wartosc, wynik.kwota("dochod").wartosc) == (
        Decimal("97800"),
        Decimal("55400"),
        Decimal("42400"),
    )


# Przykład 16.2: dochód −10 000,00 bez różnic.
def test_16_2_strata_jest_ujemna() -> None:
    assert _liczy(_dane_162()).kwota("dochod").wartosc == Decimal("-10000")


# Przykład 16.3: spółka cywilna z udziałem wspólnika liczy całą firmę, wynik jak w 16.1.
def test_16_3_spolka_cywilna_liczy_cala_firme() -> None:
    cechy = Cechy(
        forma=Forma.SPOLKA_CYWILNA,
        ksiega=Ksiega.KSIEGI_RACHUNKOWE,
        opodatkowanie=Opodatkowanie.U_WSPOLNIKOW,
        vat=StatusVat.CZYNNY,
    )
    wynik = _liczy(_dane_161(), cechy=cechy)
    assert (wynik.kwota("przychod").wartosc, wynik.kwota("koszty").wartosc, wynik.kwota("dochod").wartosc) == (
        Decimal("97800"),
        Decimal("55400"),
        Decimal("42400"),
    )


# Przykład 16.4: spółka z o.o. liczy dochód w CIT.
def test_16_4_spolka_zoo_odmawia_cit() -> None:
    cechy = Cechy(
        forma=Forma.SPOLKA_ZOO,
        ksiega=Ksiega.KSIEGI_RACHUNKOWE,
        opodatkowanie=Opodatkowanie.CIT,
        vat=StatusVat.CZYNNY,
    )
    with pytest.raises(Odmowa) as blad:
        _liczy(_dane_161(), cechy=cechy)
    assert blad.value.kod == "ksiegi.dochod_liczy_cit"


# Przykład 16.5: JDG na KPiR nie prowadzi ksiąg rachunkowych.
def test_16_5_kpir_odmawia_bez_ksiag() -> None:
    cechy = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
    with pytest.raises(Odmowa) as blad:
        _liczy(_dane_161(), cechy=cechy)
    assert blad.value.kod == "ksiegi.nie_prowadzi_ksiag"


# Przykład 16.6: najstarszy dzień reguły, styczeń 2026, dochód −10 000,00 jak w 16.2.
def test_16_6_styczen_2026_liczy_od_poczatku_reguly() -> None:
    assert _liczy(_dane_162(), dzien=date(2026, 1, 31)).kwota("dochod").wartosc == Decimal("-10000")
