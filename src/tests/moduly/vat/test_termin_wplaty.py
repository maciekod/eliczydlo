"""Termin wpłaty VAT za okres (art. 103) i stawki 0 % z art. 41 ust. 3 i 4: przykłady W-1 do W-7 z N04-vat-3z4."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.vat import usluga_faktura
from eliczydlo.moduly.vat.dane_faktura import DaneWplaty
from eliczydlo.moduly.vat.reguly_faktura import TERMIN_WPLATY
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

JDG = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.LINIOWY, vat=StatusVat.CZYNNY)
SPOLKA_ZOO = Cechy(
    forma=Forma.SPOLKA_ZOO, ksiega=Ksiega.KSIEGI_RACHUNKOWE, opodatkowanie=Opodatkowanie.CIT, vat=StatusVat.ZWOLNIONY
)

PRZEPISY = wczytaj()


def _termin(okres: Okres, *, pierwszy: bool = False, cechy: Cechy = JDG) -> date:
    dane = DaneWplaty(okres=okres, pierwszy_miesiac_po_utracie=pierwszy)
    o = policz(TERMIN_WPLATY, dane, cechy=cechy, na_dzien=okres.do, przepisy=PRZEPISY)
    return o.ustalenie("termin").wartosc  # type: ignore[return-value]


def test_w1_listopad_2026_przesuwa_na_28_12_po_swietach_i_weekendzie() -> None:
    # 25.12.2026 to święto i piątek, 26.12 święto i sobota, 27.12 niedziela.
    assert _termin(Okres.miesiac(2026, 11)) == date(2026, 12, 28)


def test_w2_grudzien_2026_przechodzi_na_poniedzialek_25_01_2027() -> None:
    assert _termin(Okres.miesiac(2026, 12)) == date(2027, 1, 25)


def test_w3_grudzien_2025_niedziela_przesuwa_na_26_01_2026() -> None:
    assert _termin(Okres.miesiac(2025, 12)) == date(2026, 1, 26)


def test_w4_najstarszy_styczen_2025_daje_25_02_2025() -> None:
    assert _termin(Okres.miesiac(2025, 1)) == date(2025, 2, 25)


def test_w5_pierwszy_miesiac_kwartalu_po_utracie_liczy_dwa_miesiace() -> None:
    # Styczeń 2026 z pierwszym miesiącem po utracie: 25. dzień po drugim miesiącu kwartału, czyli marzec.
    assert _termin(Okres.miesiac(2026, 1), pierwszy=True) == date(2026, 3, 25)


def test_w6_spolka_zoo_zwolniona_luty_2026_daje_25_03_2026() -> None:
    assert _termin(Okres.miesiac(2026, 2), cechy=SPOLKA_ZOO) == date(2026, 3, 25)


def test_w7_przed_dniem_wejscia_przepisu_odmawia_brakiem_reguly() -> None:
    dane = DaneWplaty(okres=Okres.miesiac(2024, 1), pierwszy_miesiac_po_utracie=False)
    with pytest.raises(Odmowa) as blad:
        policz(TERMIN_WPLATY, dane, cechy=JDG, na_dzien=date(2024, 1, 31), przepisy=PRZEPISY)
    assert blad.value.kod == "przepisy.brak_reguly"


def test_stawka_wdt_i_eksportu_wynosza_zero_od_d0() -> None:
    assert PRZEPISY.wartosc("vat.stawka_wdt", date(2024, 2, 7)).wartosc == Decimal(0)
    assert PRZEPISY.wartosc("vat.stawka_eksport", date(2026, 6, 1)).wartosc == Decimal(0)


def test_stawka_obnizona_druga_zaczyna_sie_od_d0() -> None:
    # Pełny 2025 rok ma już 5 % z DU/2024/361, bo bez tego porównanie nie obejmuje całego roku.
    assert PRZEPISY.wartosc("vat.stawka_obnizona_druga", date(2025, 1, 15)).wartosc == Decimal("0.05")


def test_prog_mpp_wynosi_15000_zl() -> None:
    assert PRZEPISY.wartosc("vat.mpp_prog", date(2026, 6, 1)).wartosc == Decimal(15000)


@contextmanager
def _kontekst(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "firma.sqlite")
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2024, 1, 1), do=None), cechy=JDG),),
    )
    try:
        yield replace(kontekst_testowy(conn), firma=firma, przepisy=PRZEPISY)
    finally:
        conn.close()


def test_usluga_liczy_termin_z_firmy_na_dzien_konca_okresu(tmp_path: Path) -> None:
    with _kontekst(tmp_path) as k:
        o = usluga_faktura.termin_wplaty(k, DaneWplaty(okres=Okres.miesiac(2026, 11), pierwszy_miesiac_po_utracie=False))
    assert o.ustalenie("termin").wartosc == date(2026, 12, 28)
