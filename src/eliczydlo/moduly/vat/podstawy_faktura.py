"""Podstawy i dzień początkowy przepisów faktur i wpłaty VAT (N04-3-1)."""

from __future__ import annotations

from datetime import date

from eliczydlo.silnik.podstawa import Podstawa

# Skrót D0 z planu N04-vat-3z4: początek tekstu DU/2024/361, od którego liczą się stawki 0 % i terminy wpłaty.
D0 = date(2024, 2, 7)

VAT_103_1 = Podstawa("DU/2004/535", "art. 103 ust. 1")
VAT_103_1A = Podstawa("DU/2004/535", "art. 103 ust. 1a")
# Ordynacja podatkowa: termin, który kończy się w dzień wolny, przechodzi na następny dzień roboczy.
OP_12_5 = Podstawa("DU/1997/926", "art. 12 § 5")
