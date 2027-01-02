"""Zaliczka na podatek ze skali i liniowego: wiersze 4-01 do 4-20 z przykładów modułu.

Oczekiwane wartości są przepisane z tabel przykładów, a nie liczone funkcjami, które testujemy.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.pit.dane_zaliczka import DaneZaliczki
from eliczydlo.moduly.pit.reguly_zaliczka import ZALICZKA_LINIOWA, ZALICZKA_SKALA
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega, Opodatkowanie, StatusVat
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.podstawa import Przepisy
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Stan, Wybor

JDG_SKALA = Cechy(Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA, StatusVat.CZYNNY)
JDG_LINIOWY = Cechy(Forma.JDG, Ksiega.KPIR, Opodatkowanie.LINIOWY, StatusVat.CZYNNY)
DZIEN = date(2026, 12, 31)


@pytest.fixture(scope="module")
def przepisy() -> Przepisy:
    return wczytaj()


def _dane(
    *,
    dochod: str = "0",
    spoleczne: str = "0",
    zdrowotna: str | None = None,
    inne: str = "0",
    strata: str = "0",
    zwiekszenie: str = "0",
    zmniejszenie: str = "0",
    poprzednie: str = "0",
    zawieszony: bool = False,
    zwolniony: bool = False,
) -> DaneZaliczki:
    return DaneZaliczki(
        dochod=Decimal(dochod),
        zle_dlugi_zmniejszenie=Decimal(zmniejszenie),
        zle_dlugi_zwiekszenie=Decimal(zwiekszenie),
        strata_z_lat_ubieglych=Decimal(strata),
        skladki_spoleczne=Decimal(spoleczne),
        zdrowotna_do_odliczenia=None if zdrowotna is None else Decimal(zdrowotna),
        inne_odliczenia=Decimal(inne),
        zaliczki_poprzednie=Decimal(poprzednie),
        caly_okres_zawieszony=zawieszony,
        zwolniony=zwolniony,
    )


def _policz(przepisy: Przepisy, wybor: Wybor[DaneZaliczki], dane: DaneZaliczki, cechy: Cechy) -> Obliczenie:
    return policz(wybor, dane, cechy=cechy, na_dzien=DZIEN, przepisy=przepisy)


# Wiersze 4-01 do 4-08, 4-18, 4-20: skala, narastająco od początku roku.
@pytest.mark.parametrize(
    ("wiersz", "dane", "podatek", "zaliczka"),
    [
        ("4-01", _dane(dochod="20000", spoleczne="1000"), Decimal(0), Decimal(0)),
        ("4-02", _dane(dochod="40000", spoleczne="2000"), Decimal(960), Decimal(960)),
        ("4-03", _dane(dochod="60000", spoleczne="3000", poprzednie="960"), Decimal(3240), Decimal(2280)),
        ("4-04", _dane(dochod="50000", spoleczne="4000", poprzednie="3240"), Decimal(1920), Decimal(0)),
        ("4-05", _dane(dochod="70000", spoleczne="5000", poprzednie="3240"), Decimal(4200), Decimal(960)),
        ("4-06", _dane(dochod="30000"), Decimal(0), Decimal(0)),
        # 0,12 zł to podatek przed zaokrągleniem. Art. 63 § 1 Ordynacji podatkowej zaokrągla go do złotych, więc podatek wynosi 0.
        ("4-07", _dane(dochod="30001"), Decimal(0), Decimal(0)),
        ("4-08", _dane(dochod="60000", spoleczne="3000", inne="1000"), Decimal(3120), Decimal(3120)),
        ("4-18", _dane(dochod="29999"), Decimal(0), Decimal(0)),
        ("4-20", _dane(dochod="60000", zwolniony=True), Decimal(3600), Decimal(0)),
    ],
)
def test_zaliczka_skali_przyklady(
    przepisy: Przepisy, wiersz: str, dane: DaneZaliczki, podatek: Decimal, zaliczka: Decimal
) -> None:
    wynik = _policz(przepisy, ZALICZKA_SKALA, dane, JDG_SKALA)
    assert wynik.kwota("podatek_od_poczatku_roku").wartosc == podatek, wiersz
    assert wynik.kwota("zaliczka").wartosc == zaliczka, wiersz


# Wiersze 4-09 do 4-14, 4-19: podatek liniowy 19 %.
@pytest.mark.parametrize(
    ("wiersz", "dane", "podatek", "zaliczka"),
    [
        ("4-09", _dane(dochod="10000", spoleczne="1000", zdrowotna="500"), Decimal(1615), Decimal(1615)),
        (
            "4-10",
            _dane(dochod="30000", spoleczne="2000", zdrowotna="1000", poprzednie="1615"),
            Decimal(5130),
            Decimal(3515),
        ),
        (
            "4-11",
            _dane(dochod="30000", spoleczne="2000", zdrowotna="1000", strata="5000"),
            Decimal(4180),
            Decimal(4180),
        ),
        ("4-12", _dane(dochod="20000", zmniejszenie="25000", zdrowotna="0"), Decimal(0), Decimal(0)),
        ("4-13", _dane(dochod="20000", zwiekszenie="1000", zdrowotna="0"), Decimal(3990), Decimal(3990)),
        (
            "4-14",
            _dane(dochod="30000", spoleczne="2000", zdrowotna="1000", poprzednie="1615", zawieszony=True),
            Decimal(5130),
            Decimal(0),
        ),
        (
            "4-19",
            _dane(dochod="10000", strata="50000", zdrowotna="0"),
            Decimal(0),
            Decimal(0),
        ),
    ],
)
def test_zaliczka_liniowa_przyklady(
    przepisy: Przepisy, wiersz: str, dane: DaneZaliczki, podatek: Decimal, zaliczka: Decimal
) -> None:
    wynik = _policz(przepisy, ZALICZKA_LINIOWA, dane, JDG_LINIOWY)
    assert wynik.kwota("podatek_od_poczatku_roku").wartosc == podatek, wiersz
    assert wynik.kwota("zaliczka").wartosc == zaliczka, wiersz


# Wiersz 4-15: przy liniowym pozostałe odliczenia nie wchodzą do zaliczki.
def test_4_15_inne_odliczenia_na_liniowym_odmawiaja(przepisy: Przepisy) -> None:
    with pytest.raises(Odmowa) as blad:
        _policz(przepisy, ZALICZKA_LINIOWA, _dane(dochod="10000", zdrowotna="0", inne="1"), JDG_LINIOWY)
    assert blad.value.kod == "pit.odliczenie_tylko_w_zeznaniu"
    assert blad.value.pole == "inne_odliczenia"


# Wiersz 4-16: bez składki zdrowotnej na liniowym program nie liczy zaliczki z domysłu.
def test_4_16_brak_zdrowotnej_na_liniowym_odmawia(przepisy: Przepisy) -> None:
    with pytest.raises(Odmowa) as blad:
        _policz(przepisy, ZALICZKA_LINIOWA, _dane(dochod="10000", zdrowotna=None), JDG_LINIOWY)
    assert blad.value.kod == "pit.brak_zdrowotnej"
    assert blad.value.pole == "zdrowotna_do_odliczenia"


# Wiersz 4-17: zaliczka skali dla liniowca i odwrotnie to wiersz niedotyczący, z kodem zamiast wyniku.
def test_4_17_zaliczka_skali_dla_liniowca_nie_dotyczy() -> None:
    dostepnosc = ZALICZKA_SKALA.dostepnosc(JDG_LINIOWY, DZIEN)
    assert dostepnosc.stan is Stan.NIE_DOTYCZY
    assert dostepnosc.odmowa is not None
    assert dostepnosc.odmowa.kod == "pit.zaliczka_nie_ta_forma"


def test_4_17_zaliczka_liniowa_dla_skali_nie_dotyczy() -> None:
    dostepnosc = ZALICZKA_LINIOWA.dostepnosc(JDG_SKALA, DZIEN)
    assert dostepnosc.stan is Stan.NIE_DOTYCZY
    assert dostepnosc.odmowa is not None
    assert dostepnosc.odmowa.kod == "pit.zaliczka_nie_ta_forma"


def test_zaliczka_skali_liczy_dla_skali() -> None:
    assert ZALICZKA_SKALA.dostepnosc(JDG_SKALA, DZIEN).stan is Stan.LICZY
    assert ZALICZKA_LINIOWA.dostepnosc(JDG_LINIOWY, DZIEN).stan is Stan.LICZY


# Zaliczka za okres nie bywa ujemna: wpłacone wcześniej ponad podatek dają zero, a nie różnicę minus.
def test_zaliczka_nie_jest_ujemna(przepisy: Przepisy) -> None:
    wynik = _policz(przepisy, ZALICZKA_SKALA, _dane(dochod="40000", spoleczne="2000", poprzednie="5000"), JDG_SKALA)
    assert wynik.kwota("zaliczka").wartosc == Decimal(0)
