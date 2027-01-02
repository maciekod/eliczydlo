"""Reguły korekty przychodu i kosztu na wartościach przykładów C-01 do C-12 i E-01 do E-13 z opisu kroku N01-3-6.

Wartości oczekiwane przepisano z przykładów. Kod nie jest używany do ich wyliczenia.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.pit.dane_korekta import DaneKorektyKosztu, DaneKorektyPrzychodu, PrzyczynaKorekty
from eliczydlo.moduly.pit.reguly_korekta import WYBOR_KOREKTA_KOSZTU, WYBOR_KOREKTA_PRZYCHODU
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega, Opodatkowanie, StatusVat
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.slad import Obliczenie

PRZEPISY = wczytaj()
_KPIR = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
_LINIOWY = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.LINIOWY, vat=StatusVat.CZYNNY)
_RYCZALT = Cechy(
    forma=Forma.JDG, ksiega=Ksiega.EWIDENCJA_RYCZALTU, opodatkowanie=Opodatkowanie.RYCZALT, vat=StatusVat.CZYNNY
)
_SPOLKA_ZOO = Cechy(
    forma=Forma.SPOLKA_ZOO, ksiega=Ksiega.KSIEGI_RACHUNKOWE, opodatkowanie=Opodatkowanie.CIT, vat=StatusVat.CZYNNY
)
_CZERWIEC = date(2026, 6, 15)
_MARZEC = date(2026, 3, 10)
_POZNIEJ = PrzyczynaKorekty.POZNIEJSZE_ZDARZENIE
_OMYLKA = PrzyczynaKorekty.OMYLKA


def _przychod(
    zmiana: str,
    przychody: str = "0",
    *,
    przyczyna: PrzyczynaKorekty = _POZNIEJ,
    koniec: date | None = None,
    przedawnione: bool = False,
    ceny: bool = False,
    cechy: Cechy = _KPIR,
    na_dzien: date = _CZERWIEC,
) -> Obliczenie:
    dane = DaneKorektyPrzychodu(
        zmiana=Decimal(zmiana),
        przyczyna=przyczyna,
        data_pierwotna=_MARZEC,
        przychody_okresu=Decimal(przychody),
        przedawnione=przedawnione,
        ceny_transferowe=ceny,
        koniec_ostatniego_okresu=koniec,
    )
    return policz(WYBOR_KOREKTA_PRZYCHODU, dane, cechy=cechy, na_dzien=na_dzien, przepisy=PRZEPISY)


def _koszt(
    zmiana: str,
    koszty: str = "0",
    *,
    przyczyna: PrzyczynaKorekty = _POZNIEJ,
    koniec: date | None = None,
    przedawnione: bool = False,
    ceny: bool = False,
    cechy: Cechy = _KPIR,
    na_dzien: date = _CZERWIEC,
    data_pierwotna: date = _MARZEC,
) -> Obliczenie:
    dane = DaneKorektyKosztu(
        zmiana=Decimal(zmiana),
        przyczyna=przyczyna,
        data_pierwotna=data_pierwotna,
        koszty_okresu=Decimal(koszty),
        przedawnione=przedawnione,
        ceny_transferowe=ceny,
        koniec_ostatniego_okresu=koniec,
    )
    return policz(WYBOR_KOREKTA_KOSZTU, dane, cechy=cechy, na_dzien=na_dzien, przepisy=PRZEPISY)


def _kwota(wynik: Obliczenie, klucz: str) -> Decimal:
    return wynik.kwota(klucz).wartosc


# Przykłady przychodu C-01 do C-12.
def test_c01_zmniejszenie_mieszczi_sie_w_okresie() -> None:
    wynik = _przychod("-500", "501")
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("-500"), Decimal("0"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == _CZERWIEC


def test_c02_przychod_rowny_zmniejszeniu() -> None:
    wynik = _przychod("-500", "500")
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("-500"), Decimal("0"))


def test_c03_przychod_nizszy_o_jeden_grosz_przenosi_roznice_do_kosztow() -> None:
    wynik = _przychod("-500", "499")
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("-499"), Decimal("1"))


def test_c04_brak_przychodu_przenosi_cala_kwote_do_kosztow() -> None:
    wynik = _przychod("-500", "0")
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("0"), Decimal("500"))


def test_c05_zwiekszenie_idzie_do_przychodu() -> None:
    wynik = _przychod("200")
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("200"), Decimal("0"))


def test_c06_omylka_ujmuje_sie_w_dniu_pierwotnym() -> None:
    wynik = _przychod("-500", "0", przyczyna=_OMYLKA)
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("-500"), Decimal("0"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == _MARZEC


def test_c07_koniec_ostatniego_okresu_wyznacza_dzien_ujecia() -> None:
    wynik = _przychod("-500", "1000", koniec=date(2026, 5, 31))
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("-500"), Decimal("0"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == date(2026, 5, 31)


def test_c08_ryczalt_odmawia_korekty_przychodu() -> None:
    with pytest.raises(Odmowa) as blad:
        _przychod("-500", cechy=_RYCZALT)
    assert blad.value.kod == "pit.korekta_w_ryczalcie"


def test_c09_zerowa_zmiana_odmawia() -> None:
    with pytest.raises(Odmowa) as blad:
        _przychod("0")
    assert (blad.value.kod, blad.value.pole) == ("pit.korekta_zero", "zmiana")


def test_c10_przedawniony_podatek_odmawia() -> None:
    with pytest.raises(Odmowa) as blad:
        _przychod("-500", "1000", przedawnione=True)
    assert (blad.value.kod, blad.value.pole) == ("pit.korekta_przedawniona", "przedawnione")


def test_c11_ceny_transferowe_odmawiaja() -> None:
    with pytest.raises(Odmowa) as blad:
        _przychod("-500", "1000", ceny=True)
    assert (blad.value.kod, blad.value.pole) == ("pit.korekta_cen_transferowych", "ceny_transferowe")


def test_c12_koniec_w_grudniu_i_cechy_z_konca_okresu() -> None:
    # Korekta 10.02.2027 na −500 ujmuje się w grudniu 2026, gdzie przychody wynosiły 499.
    wynik = _przychod("-500", "499", koniec=date(2026, 12, 31), na_dzien=date(2027, 2, 10))
    assert (_kwota(wynik, "zmiana_przychodu"), _kwota(wynik, "zwiekszenie_kosztow")) == (Decimal("-499"), Decimal("1"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == date(2026, 12, 31)


def test_przychod_spolka_zoo_odmawia_przez_podatnika_nie_osobe() -> None:
    with pytest.raises(Odmowa) as blad:
        _przychod("-500", "1000", cechy=_SPOLKA_ZOO)
    assert blad.value.kod == "pit.podatnik_nie_osoba"


# Przykłady kosztu E-01 do E-13.
def test_e01_zmniejszenie_kosztu_mieszczi_sie_w_okresie() -> None:
    wynik = _koszt("-500", "501")
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("-500"), Decimal("0"))


def test_e02_koszt_rowny_zmniejszeniu() -> None:
    wynik = _koszt("-500", "500")
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("-500"), Decimal("0"))


def test_e03_koszt_nizszy_o_jeden_grosz_przenosi_roznice_do_przychodu() -> None:
    wynik = _koszt("-500", "499")
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("-499"), Decimal("1"))


def test_e04_brak_kosztow_przenosi_cala_kwote_do_przychodu() -> None:
    wynik = _koszt("-500", "0")
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("0"), Decimal("500"))


def test_e05_zwiekszenie_kosztu_nie_zmienia_przychodu() -> None:
    wynik = _koszt("200")
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("200"), Decimal("0"))


def test_e06_omylka_w_koszcie_ujmuje_sie_w_dniu_pierwotnym() -> None:
    wynik = _koszt("-500", "0", przyczyna=_OMYLKA)
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("-500"), Decimal("0"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == _MARZEC


def test_e07_koniec_okresu_w_koszcie_wyznacza_dzien_ujecia() -> None:
    wynik = _koszt("-500", "1000", koniec=date(2026, 5, 31))
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("-500"), Decimal("0"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == date(2026, 5, 31)


def test_e08_zerowa_zmiana_kosztu_odmawia() -> None:
    with pytest.raises(Odmowa) as blad:
        _koszt("0")
    assert (blad.value.kod, blad.value.pole) == ("pit.korekta_zero", "zmiana")


def test_e09_przedawniony_koszt_odmawia() -> None:
    with pytest.raises(Odmowa) as blad:
        _koszt("-500", "1000", przedawnione=True)
    assert (blad.value.kod, blad.value.pole) == ("pit.korekta_przedawniona", "przedawnione")


def test_e10_ceny_transferowe_w_koszcie_odmawiaja() -> None:
    with pytest.raises(Odmowa) as blad:
        _koszt("-500", "1000", ceny=True)
    assert (blad.value.kod, blad.value.pole) == ("pit.korekta_cen_transferowych", "ceny_transferowe")


def test_e11_ryczalt_nie_liczy_kosztow() -> None:
    with pytest.raises(Odmowa) as blad:
        _koszt("-500", "1000", cechy=_RYCZALT)
    assert blad.value.kod == "pit.ryczalt_bez_kosztow"


def test_e12_koszt_grudnia_ujmuje_sie_w_grudniu() -> None:
    wynik = _koszt("-500", "499", koniec=date(2026, 12, 31), na_dzien=date(2027, 2, 10), data_pierwotna=date(2026, 11, 10))
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("-499"), Decimal("1"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == date(2026, 12, 31)


def test_e13_korekta_po_zmianie_formy_idzie_do_grudnia_2026() -> None:
    wynik = _koszt(
        "-200",
        "1000",
        koniec=date(2026, 12, 31),
        cechy=_LINIOWY,
        na_dzien=date(2027, 3, 10),
        data_pierwotna=date(2026, 12, 10),
    )
    assert (_kwota(wynik, "zmiana_kosztu"), _kwota(wynik, "zwiekszenie_przychodu")) == (Decimal("-200"), Decimal("0"))
    assert wynik.ustalenie("dzien_ujecia").wartosc == date(2026, 12, 31)


def test_koszt_spolka_zoo_odmawia_przez_podatnika_nie_osobe() -> None:
    with pytest.raises(Odmowa) as blad:
        _koszt("-500", "1000", cechy=_SPOLKA_ZOO)
    assert blad.value.kod == "pit.podatnik_nie_osoba"
