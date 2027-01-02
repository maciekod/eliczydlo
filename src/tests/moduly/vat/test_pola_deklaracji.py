"""Pola deklaracji VAT-7 i VAT-7K oraz kody wzoru: przykłady P-1 do P-7 z opisu N04-3-2.

Oczekiwane wartości są przepisane z tabeli przykładów, a nie liczone funkcjami, które testujemy.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from eliczydlo.moduly.vat.dane_faktura import PoleDeklaracji
from eliczydlo.moduly.vat.usluga_faktura import pola_deklaracji, wzor_deklaracji
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.podstawa import Przepisy
from eliczydlo.silnik.porty import Porty
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

# Kolejność pól z opisu: P_10 do P_36, P_360, P_37 do P_54, P_540, P_55 do P_69 i P_ORDZU, bez P_57.
KODY_W_KOLEJNOSCI = (
    "P_10", "P_11", "P_12", "P_13", "P_14", "P_15", "P_16", "P_17", "P_18", "P_19", "P_20", "P_21", "P_22",
    "P_23", "P_24", "P_25", "P_26", "P_27", "P_28", "P_29", "P_30", "P_31", "P_32", "P_33", "P_34", "P_35",
    "P_36", "P_360", "P_37", "P_38", "P_39", "P_41", "P_42", "P_43", "P_44", "P_45", "P_46", "P_47",
    "P_48", "P_49", "P_51", "P_52", "P_53", "P_54", "P_540", "P_55", "P_56", "P_560", "P_58", "P_59",
    "P_60", "P_61", "P_62", "P_63", "P_64", "P_65", "P_66", "P_660", "P_67", "P_68", "P_69", "P_ORDZU",
)


@pytest.fixture(scope="module")
def przepisy() -> Przepisy:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: Przepisy) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "pola_deklaracji.sqlite")
    yield replace(kontekst_testowy(conn), przepisy=przepisy, porty=Porty.zabronione())
    conn.close()


def _nazwa(pola: tuple[PoleDeklaracji, ...], kod: str) -> str:
    for pole in pola:
        if pole.kod == kod:
            return pole.nazwa
    raise KeyError(kod)


# P-1: luty 2026, pierwszy kod P_10, ostatni P_ORDZU, bez P_57.
def test_p1_lista_pol_luty_2026(k: Kontekst) -> None:
    kody = tuple(p.kod for p in pola_deklaracji(k, Okres.miesiac(2026, 2)))
    assert kody[0] == "P_10"
    assert kody[-1] == "P_ORDZU"
    assert "P_57" not in kody
    assert kody == KODY_W_KOLEJNOSCI


# P-2: opisy pól z przepisów, które trzeba rozpoznać po treści.
@pytest.mark.parametrize(
    ("kod", "fragment"),
    [
        ("P_31", "art. 17 ust. 1 pkt 5"),
        ("P_33", "art. 14 ust. 5"),
        ("P_660", "art. 109b ust. 4"),
        ("P_67", "art. 108d"),
    ],
)
def test_p2_opis_pola_zawiera_przepis(k: Kontekst, kod: str, fragment: str) -> None:
    assert fragment in _nazwa(pola_deklaracji(k, Okres.miesiac(2026, 2)), kod)


# P-3: P_58 to zwrot w terminie 180 dni.
def test_p3_p58_zawiera_180_dni(k: Kontekst) -> None:
    assert "180 dni" in _nazwa(pola_deklaracji(k, Okres.miesiac(2026, 2)), "P_58")


# P-4: symbole wzoru dla miesięcznej i kwartalnej deklaracji, w lutym 2026.
def test_p4_wzor_miesieczny_i_kwartalny(k: Kontekst) -> None:
    miesieczna = wzor_deklaracji(k, Okres.miesiac(2026, 2), kwartalna=False)
    kwartalna = wzor_deklaracji(k, Okres.miesiac(2026, 2), kwartalna=True)
    assert miesieczna.kod_systemowy == "VAT-7 (23)"
    assert kwartalna.kod_systemowy == "VAT-7K (17)"


# P-5: cele złożenia, kod 1 to złożenie, kod 2 to korekta.
def test_p5_cele_zlozenia(przepisy: Przepisy) -> None:
    cele = {w.kod: w.nazwa for w in przepisy.tabela("vat.cele_zlozenia", date(2026, 2, 28)).wiersze}
    assert cele == {"1": "złożenie", "2": "korekta"}


# P-6: styczeń 2026 to przed pierwszą wersją wzoru, więc program odmawia i nie zgaduje wzoru.
def test_p6_styczen_2026_odmawia(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        wzor_deklaracji(k, Okres.miesiac(2026, 1), kwartalna=False)
    assert blad.value.kod == "przepisy.brak_wartosci"


# P-7: kwartał I 2026 w wariancie kwartalnym to VAT-7K (17), bo tabela czyta się na 31.03.2026.
def test_p7_kwartal_i_2026_kwartalna(k: Kontekst) -> None:
    assert wzor_deklaracji(k, Okres.kwartal(2026, 1), kwartalna=True).kod_systemowy == "VAT-7K (17)"
