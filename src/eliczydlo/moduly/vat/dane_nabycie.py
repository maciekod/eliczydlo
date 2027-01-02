"""Dane nabycia z zagranicy (art. 17 ust. 1 pkt 3 do 5 ustawy o VAT): moment WNT i deklaracja nabywcy.

Bez SQL i bez reguł. Pełne wejście nabycia (`DaneNabycia`) wchodzi w kroku N04-4-3.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class DaneMomentuWnt:
    # Dzień dostawy towaru i dzień faktury dostawcy; None, gdy faktury nie ma.
    dostawa: date
    faktura: date | None


@dataclass(frozen=True, slots=True)
class DaneDeklaracjiNabywcy:
    # Podatek z każdego nabycia, którego obowiązek powstał w miesiącu, w złotych ze znakiem.
    podatki: tuple[Decimal, ...]
    # Do końca miesiąca przekroczono limit WNT albo wybrano opodatkowanie (art. 99 ust. 8).
    wnt_opodatkowane: bool
