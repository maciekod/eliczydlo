"""Składki do odliczenia: wartości z przykładów N01-1-2 liczone przez reguły, odmowy i doradca zdrowotnej."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.pit.dane_skladki import DaneSpolecznych, DaneZdrowotnej
from eliczydlo.moduly.pit.reguly_skladki import ODLICZENIE_SPOLECZNYCH, ODLICZENIE_ZDROWOTNEJ
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega, Opodatkowanie, StatusVat
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.podstawa import Przepisy
from eliczydlo.silnik.slad import Obliczenie

DZIEN_2026 = date(2026, 12, 31)


def _cechy(opodatkowanie: Opodatkowanie) -> Cechy:
    return Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=opodatkowanie, vat=StatusVat.CZYNNY)


SKALA = _cechy(Opodatkowanie.SKALA)
LINIOWY = _cechy(Opodatkowanie.LINIOWY)

# Kwoty: własne 12 000, współpracujący 3 000, zagraniczne 2 000 (w tym wyłączone 1 000), zwrócone 500.
# Pozostałe kwoty zero, a wymiana informacji tak.
S1 = DaneSpolecznych(
    wlasne=Decimal("12000"),
    za_wspolpracujacych=Decimal("3000"),
    zagraniczne=Decimal("2000"),
    zagraniczne_wylaczone=Decimal("1000"),
    wymiana_informacji=True,
    od_dochodu_zwolnionego=Decimal("0"),
    juz_rozliczone=Decimal("0"),
    zwrocone=Decimal("500"),
)


@pytest.fixture(scope="module")
def przepisy() -> Przepisy:
    return wczytaj()


def _spoleczne(przepisy: Przepisy, d: DaneSpolecznych, cechy: Cechy = SKALA) -> Obliczenie:
    return policz(ODLICZENIE_SPOLECZNYCH, d, cechy=cechy, na_dzien=DZIEN_2026, przepisy=przepisy)


def _zdrowotna(
    przepisy: Przepisy, d: DaneZdrowotnej, dzien: date = DZIEN_2026, cechy: Cechy = LINIOWY
) -> Obliczenie:
    return policz(ODLICZENIE_ZDROWOTNEJ, d, cechy=cechy, na_dzien=dzien, przepisy=przepisy)


def _zdrowotna_dane(zaplacone: str, w_kosztach: str = "0", inna: str = "0", zwrocone: str = "0") -> DaneZdrowotnej:
    return DaneZdrowotnej(
        zaplacone=Decimal(zaplacone),
        w_kosztach=Decimal(w_kosztach),
        odliczone_przy_innej_formie=Decimal(inna),
        zwrocone=Decimal(zwrocone),
    )


def test_s1_skala_z_wymiana_tak(przepisy: Przepisy) -> None:
    # 12 000 + 3 000 + (2 000 − 1 000) − 500 = 15 500.
    wynik = _spoleczne(przepisy, S1)
    assert wynik.kwota("odliczenie").wartosc == Decimal("15500")


def test_s2_skala_bez_wymiany_nie_odlicza_zagranicznych(przepisy: Przepisy) -> None:
    # Bez wymiany informacji zagraniczne nie wchodzą: 15 000 − 500 = 14 500.
    wynik = _spoleczne(przepisy, replace(S1, wymiana_informacji=False))
    assert wynik.kwota("odliczenie").wartosc == Decimal("14500")
    assert wynik.kwota("zagraniczne_uznane").wartosc == Decimal("0")


def test_s3_brak_odpowiedzi_o_wymiane_przy_zagranicznych_to_odmowa(przepisy: Przepisy) -> None:
    with pytest.raises(Odmowa) as blad:
        _spoleczne(przepisy, replace(S1, wymiana_informacji=None))
    assert blad.value.kod == "pit.skladki_brak_odpowiedzi"
    assert blad.value.pole == "wymiana_informacji"


def test_s4_liniowy_juz_rozliczone_zeruje_odliczenie(przepisy: Przepisy) -> None:
    dane = DaneSpolecznych(
        wlasne=Decimal("12000"),
        za_wspolpracujacych=Decimal("0"),
        zagraniczne=Decimal("0"),
        zagraniczne_wylaczone=Decimal("0"),
        wymiana_informacji=None,
        od_dochodu_zwolnionego=Decimal("0"),
        juz_rozliczone=Decimal("12000"),
        zwrocone=Decimal("0"),
    )
    assert _spoleczne(przepisy, dane, LINIOWY).kwota("odliczenie").wartosc == Decimal("0")


def test_s5_skala_od_dochodu_zwolnionego_pomniejsza_krajowe(przepisy: Przepisy) -> None:
    dane = DaneSpolecznych(
        wlasne=Decimal("10000"),
        za_wspolpracujacych=Decimal("0"),
        zagraniczne=Decimal("0"),
        zagraniczne_wylaczone=Decimal("0"),
        wymiana_informacji=None,
        od_dochodu_zwolnionego=Decimal("4000"),
        juz_rozliczone=Decimal("0"),
        zwrocone=Decimal("0"),
    )
    assert _spoleczne(przepisy, dane).kwota("odliczenie").wartosc == Decimal("6000")


@pytest.mark.parametrize(
    ("zaplacone", "w_kosztach", "inna", "zwrocone", "dzien", "oczekiwane"),
    [
        ("14099", "0", "0", "0", DZIEN_2026, "14099"),
        ("14100", "0", "0", "0", DZIEN_2026, "14100"),
        ("14101", "0", "0", "0", DZIEN_2026, "14100"),
        ("16000", "0", "0", "0", DZIEN_2026, "14100"),
        ("16000", "0", "0", "0", date(2027, 1, 31), "15100"),
        ("20000", "4000", "0", "0", DZIEN_2026, "10100"),
        ("6000", "0", "1000", "500", DZIEN_2026, "4500"),
    ],
)
def test_zdrowotna_odliczenie_z_limitem(
    przepisy: Przepisy, zaplacone: str, w_kosztach: str, inna: str, zwrocone: str, dzien: date, oczekiwane: str
) -> None:
    dane = _zdrowotna_dane(zaplacone, w_kosztach, inna, zwrocone)
    assert _zdrowotna(przepisy, dane, dzien).kwota("odliczenie").wartosc == Decimal(oczekiwane)


def test_zdrowotna_w_kosztach_wiecej_niz_zaplacone_to_odmowa(przepisy: Przepisy) -> None:
    with pytest.raises(Odmowa) as blad:
        _zdrowotna(przepisy, _zdrowotna_dane("1000", w_kosztach="1001"))
    assert blad.value.kod == "pit.skladki_wiecej_niz_zaplacone"


def test_zdrowotna_na_skali_to_brak_z_powodem(przepisy: Przepisy) -> None:
    with pytest.raises(Odmowa) as blad:
        _zdrowotna(przepisy, _zdrowotna_dane("14100"), cechy=SKALA)
    assert blad.value.kod == "pit.zdrowotna_na_skali"


def test_zdrowotna_bez_limitu_na_dzien_2028_to_odmowa(przepisy: Przepisy) -> None:
    # Limit na 2028 r. nie jest jeszcze ogłoszony, więc program nie zgaduje wartości.
    with pytest.raises(Odmowa) as blad:
        _zdrowotna(przepisy, _zdrowotna_dane("100"), dzien=date(2028, 12, 31))
    assert blad.value.kod == "przepisy.brak_wartosci"
