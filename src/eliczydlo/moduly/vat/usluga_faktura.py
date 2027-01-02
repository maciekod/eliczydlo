"""Usługa faktur VAT: termin wpłaty podatku za okres. Pierwszy miesiąc po utracie liczy wołający."""

from __future__ import annotations

from eliczydlo.moduly.vat.dane_faktura import DaneWplaty, PoleDeklaracji, WzorDeklaracji
from eliczydlo.moduly.vat.reguly_faktura import TERMIN_WPLATY
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie


def termin_wplaty(k: Kontekst, polecenie: DaneWplaty) -> Obliczenie:
    dzien = polecenie.okres.do
    return policz(TERMIN_WPLATY, polecenie, cechy=k.firma.na_dzien(dzien), na_dzien=dzien, przepisy=k.przepisy)


def pola_deklaracji(k: Kontekst, okres: Okres) -> tuple[PoleDeklaracji, ...]:
    # Wykaz czyta się na koniec okresu, bo od niego zależy, która wersja pól obowiązuje w deklaracji za ten okres.
    tabela = k.przepisy.tabela("vat.pola_deklaracji", okres.do)
    return tuple(PoleDeklaracji(kod=w.kod, nazwa=w.nazwa) for w in tabela.wiersze)


def wzor_deklaracji(k: Kontekst, okres: Okres, kwartalna: bool) -> WzorDeklaracji:
    tabela = k.przepisy.tabela("vat.wzory_deklaracji", okres.do)
    kod = "VAT_7K" if kwartalna else "VAT_7"
    wiersz = tabela.dla_kodu(kod)
    return WzorDeklaracji(kod=wiersz.kod, kod_systemowy=wiersz.symbol)
