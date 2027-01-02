"""Dochód z KPiR i z ksiąg do zaliczki PIT oraz złe długi w zaliczce: wartości z przykładów N01-1-3 liczone przez reguły.

Oczekiwane wartości są z opisu kroku N01-1-3, nie z funkcji testowanej. Reguły liczą się na prawdziwym zbiorze przepisów.
Pozycje 3-10, 3-11, 3-14 i 3-23 wymagają `pozycje_dlugu_zaliczki` z N01-4-16 i nie są tutaj.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.pit.dane_dochod import DaneDochoduKpir, DaneZlychDlugowZaliczki
from eliczydlo.moduly.pit.dane_zle_dlugi import PozycjaZaliczki, Strona
from eliczydlo.moduly.pit.reguly_dochod import DOCHOD_KPIR, ZLE_DLUGI_ZALICZKA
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


# Termin zapłaty faktury nie wpływa na zaliczkę, bo reguła bierze dzień zapłaty i termin zaliczki. Opis podaje tylko
# termin zaliczki 20.01.2027, więc termin zapłaty w przykładach jest dowolny i ma tę samą wartość.
TERMIN_ZALICZKI = date(2027, 1, 20)
TERMIN_ZAPLATY = date(2026, 11, 30)


def _zld(pozycje: tuple[PozycjaZaliczki, ...]) -> DaneZlychDlugowZaliczki:
    return DaneZlychDlugowZaliczki(pozycje=pozycje, termin_zaliczki=TERMIN_ZALICZKI)


def _wierzytelnosc(pid: str, kwota: str, uregulowano: date | None) -> PozycjaZaliczki:
    return PozycjaZaliczki(
        id=pid,
        strona=Strona.WIERZYCIEL,
        kwota=Decimal(kwota),
        termin_zaplaty=TERMIN_ZAPLATY,
        uregulowano=uregulowano,
    )


def _zobowiazanie(pid: str, kwota: str, uregulowano: date | None) -> PozycjaZaliczki:
    return PozycjaZaliczki(
        id=pid,
        strona=Strona.DLUZNIK,
        kwota=Decimal(kwota),
        termin_zaplaty=TERMIN_ZAPLATY,
        uregulowano=uregulowano,
    )


@pytest.mark.parametrize(
    ("pozycje", "zmniejszenie", "zwiekszenie"),
    [
        ((_wierzytelnosc("1", "10000", None),), "10000", "0"),  # 3-09, bez zapłaty
        ((_wierzytelnosc("1", "10000", date(2027, 1, 20)),), "0", "0"),  # 3-12, zapłata w dniu terminu
        ((_wierzytelnosc("1", "10000", date(2027, 1, 21)),), "10000", "0"),  # 3-13, zapłata po terminie
        ((_wierzytelnosc("1", "10000", date(2027, 1, 19)),), "0", "0"),  # 3-17, zapłata przed terminem
        ((_zobowiazanie("1", "4000", None),), "0", "4000"),  # 3-18, bez zapłaty
        ((_zobowiazanie("1", "4000", date(2027, 1, 20)),), "0", "0"),  # 3-19, zapłata w dniu terminu
        ((_zobowiazanie("1", "4000", date(2027, 1, 21)),), "0", "4000"),  # 3-20, zapłata po terminie
        (
            (_wierzytelnosc("1", "10000", None), _zobowiazanie("2", "4000", None)),
            "10000",
            "4000",
        ),  # 3-21, razem
        ((), "0", "0"),  # 3-22, pusta krotka
    ],
    ids=["3-09", "3-12", "3-13", "3-17", "3-18", "3-19", "3-20", "3-21", "3-22"],
)
def test_zle_dlugi_zaliczka_wedlug_przykladow(
    przepisy: Przepisy, pozycje: tuple[PozycjaZaliczki, ...], zmniejszenie: str, zwiekszenie: str
) -> None:
    wynik = policz(ZLE_DLUGI_ZALICZKA, _zld(pozycje), cechy=JDG_KPIR, na_dzien=DZIEN, przepisy=przepisy)
    assert wynik.kwota("zmniejszenie").wartosc == Decimal(zmniejszenie)
    assert wynik.kwota("zwiekszenie").wartosc == Decimal(zwiekszenie)
