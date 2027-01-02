"""Usługa faktur VAT: termin wpłaty podatku za okres. Pierwszy miesiąc po utracie liczy wołający."""

from __future__ import annotations

from eliczydlo.moduly.vat.dane_faktura import DaneWplaty
from eliczydlo.moduly.vat.reguly_faktura import TERMIN_WPLATY
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.slad import Obliczenie


def termin_wplaty(k: Kontekst, polecenie: DaneWplaty) -> Obliczenie:
    dzien = polecenie.okres.do
    return policz(TERMIN_WPLATY, polecenie, cechy=k.firma.na_dzien(dzien), na_dzien=dzien, przepisy=k.przepisy)
