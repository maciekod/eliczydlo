"""Dochód z KPiR i z ksiąg do zaliczki PIT: wartości z przykładów 3-01 do 3-08, 3-15 i 3-16 liczone przez regułę.

Oczekiwane wartości są z opisu kroku N01-1-3, nie z funkcji testowanej. Reguła liczy się na prawdziwym zbiorze przepisów.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.pit.dane_dochod import DaneDochoduKpir
from eliczydlo.moduly.pit.reguly_dochod import DOCHOD_KPIR
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega, Opodatkowanie, StatusVat
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.podstawa import Przepisy

DZIEN = date(2026, 12, 31)


def _cechy(forma: Forma, ksiega: Ksiega, opodatkowanie: Opodatkowanie) -> Cechy:
    return Cechy(forma=forma, ksiega=ksiega, opodatkowanie=opodatkowanie, vat=StatusVat.CZYNNY)


JDG_KPIR = _cechy(Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA)
JDG_KSIEGI = _cechy(Forma.JDG, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.SKALA)
SPOLKA_KPIR = _cechy(Forma.SPOLKA_CYWILNA, Ksiega.KPIR, Opodatkowanie.U_WSPOLNIKOW)
SPOLKA_RYCZALT = _cechy(Forma.SPOLKA_CYWILNA, Ksiega.EWIDENCJA_RYCZALTU, Opodatkowanie.RYCZALT)


@pytest.fixture(scope="module")
def przepisy() -> Przepisy:
    return wczytaj()


def _dane(
    przychod: str,
    koszty: str,
    remanent: str = "0",
    licznik: int = 1,
    mianownik: int = 1,
) -> DaneDochoduKpir:
    return DaneDochoduKpir(
        przychod=Decimal(przychod),
        koszty=Decimal(koszty),
        roznica_remanentu=Decimal(remanent),
        udzial_licznik=licznik,
        udzial_mianownik=mianownik,
    )


@pytest.mark.parametrize(
    ("cechy", "dane", "dochod"),
    [
        (JDG_KPIR, _dane("100000", "60000", "3000"), "43000"),  # 3-01, remanent wzrósł o 3 000
        (JDG_KPIR, _dane("100000", "60000", "-3000"), "37000"),  # 3-02, remanent zmalał o 3 000
        (JDG_KPIR, _dane("100000", "60000", "0"), "40000"),  # 3-03, remanent bez zmiany
        (SPOLKA_KPIR, _dane("100000", "60000", "3000", 1, 4), "10750"),  # 3-06, wspólnik 1/4
        (JDG_KPIR, _dane("10000", "12000"), "-2000"),  # 3-07, strata z KPiR
        (JDG_KSIEGI, _dane("100000", "60000"), "40000"),  # 3-08, księgi rachunkowe bez remanentu z KPiR
        (SPOLKA_KPIR, _dane("100000", "60000"), "40000"),  # 3-15, spółka cywilna 1/1
    ],
    ids=["3-01", "3-02", "3-03", "3-06", "3-07", "3-08", "3-15"],
)
def test_dochod_z_ksiegi_wedlug_przykladow(
    przepisy: Przepisy, cechy: Cechy, dane: DaneDochoduKpir, dochod: str
) -> None:
    wynik = policz(DOCHOD_KPIR, dane, cechy=cechy, na_dzien=DZIEN, przepisy=przepisy)
    assert wynik.kwota("dochod").wartosc == Decimal(dochod)


def test_3_06_przychod_i_koszty_przypadaja_na_udzial(przepisy: Przepisy) -> None:
    # Przy udziale 1/4 przychód 100 000 daje 25 000, a koszty po remanencie 57 000 dają 14 250.
    wynik = policz(DOCHOD_KPIR, _dane("100000", "60000", "3000", 1, 4), cechy=SPOLKA_KPIR, na_dzien=DZIEN, przepisy=przepisy)
    assert wynik.kwota("przychod_udzialu").wartosc == Decimal("25000")
    assert wynik.kwota("koszty_udzialu").wartosc == Decimal("14250")


def test_3_16_ewidencja_ryczaltu_nie_ustala_dochodu_z_kosztami(przepisy: Przepisy) -> None:
    with pytest.raises(Odmowa) as blad:
        policz(DOCHOD_KPIR, _dane("100000", "60000"), cechy=SPOLKA_RYCZALT, na_dzien=DZIEN, przepisy=przepisy)
    assert blad.value.kod == "pit.ryczalt_bez_kosztow"
