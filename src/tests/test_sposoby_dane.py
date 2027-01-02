"""Dane sposobów doradcy: ile ich jest, które czekają na klucz i czy nazwy oraz werdykty zgadzają się ze źródłem."""

from __future__ import annotations

import hashlib

from eliczydlo.moduly.doradca.sposoby import bledy_sposobu, katalog
from eliczydlo.przepisy.zbior import wczytaj

ILE_SPOSOBOW = 46
# Kody sposobów, których klucz daje moduł jeszcze nieobecny w zbiorze przepisów. Raport podaje je jako „czeka na klucz”.
# G071 nie ma przepisu w zbiorze ustaw: werdykt nie podaje podstawy, a w tekstach aktów nie ma amerykańskiego podatku od spadków.
CZEKAJA: tuple[str, ...] = ("G019", "G023", "G040", "G042", "G044", "G046", "G064", "G066", "G068", "G071")
# Pozycje werdykty.json po pominięciu G512 i G513 objęte tą partią, czyli G001 do G081.
POZYCJE_ZRODLA = 81
# SHA-256 par kod, nazwa, werdykt ze źródła dla sposobów w katalogu: posortowane po kodzie, pola rozdzielone tabulatorem.
SKROT_ZRODLA = "df991e42a9a4bb5a9f6b49e10159936f26c7ddc6c79a605cf41700928dcd6033"


def test_liczba_sposobow_zgadza_sie_z_katalogiem() -> None:
    assert len(katalog()) == ILE_SPOSOBOW


def test_sposoby_i_czekajace_pokrywaja_pozycje_partii() -> None:
    assert ILE_SPOSOBOW + len(CZEKAJA) == POZYCJE_ZRODLA


def test_nazwy_i_werdykty_zgodne_ze_zrodlem() -> None:
    pary = sorted((s.kod, s.nazwa, s.werdykt.name) for s in katalog())
    tekst = "\n".join(f"{kod}\t{nazwa}\t{werdykt}" for kod, nazwa, werdykt in pary)
    assert hashlib.sha256(tekst.encode("utf-8")).hexdigest() == SKROT_ZRODLA


def test_katalog_bez_bledow_sposobu() -> None:
    przepisy = wczytaj()
    for sposob in katalog():
        assert bledy_sposobu(sposob, przepisy) == (), sposob.kod
