"""Dane faktur VAT: polecenia terminu wpłaty podatku (art. 103). Bez SQL i bez reguł."""

from __future__ import annotations

from dataclasses import dataclass

from eliczydlo.silnik.okres import Okres


@dataclass(frozen=True, slots=True)
class DaneWplaty:
    # Miesiąc, w którym powstał obowiązek podatkowy; termin liczy się od jego ostatniego dnia.
    okres: Okres
    # Pierwszy miesiąc kwartału po utracie prawa do rozliczeń kwartalnych (art. 103 ust. 1a).
    pierwszy_miesiac_po_utracie: bool
