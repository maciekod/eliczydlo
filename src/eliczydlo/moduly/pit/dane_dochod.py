"""Dane dochodu z księgi firmy i niezapłaconych należności przy zaliczce (art. 24 ust. 1 i 2, art. 44 ust. 2 i 17 do 22 ustawy o PIT)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.pit.dane_zle_dlugi import PozycjaZaliczki


@dataclass(frozen=True, slots=True)
class DaneDochoduKpir:
    # Przychód i koszty całej firmy z okresu. Udział wspólnika dzieli je dopiero w regule.
    przychod: Decimal
    koszty: Decimal
    # Spis końcowy minus początkowy. Dla ksiąg rachunkowych zero, bo tam remanentu nie liczy się w ten sposób.
    roznica_remanentu: Decimal
    udzial_licznik: int
    udzial_mianownik: int


@dataclass(frozen=True, slots=True)
class DaneZlychDlugowZaliczki:
    # Pozycje należności i zobowiązań z programu złych długów, już po sprawdzeniu 90 dni i warunków.
    pozycje: tuple[PozycjaZaliczki, ...]
    # Termin zaliczki po przesunięciu, od którego zapłata jest już spóźniona.
    termin_zaliczki: date
