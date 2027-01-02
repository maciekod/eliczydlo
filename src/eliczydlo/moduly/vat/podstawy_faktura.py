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
# Elementy faktury i kwoty na fakturze: art. 106e ust. 1 pkt 7, 10, 11, 12, 14 i ust. 7, 9, 10, 11 (tekst DU/2026/1263).
VAT_106E_1_7 = Podstawa("DU/2004/535", "art. 106e ust. 1 pkt 7")
VAT_106E_1_10 = Podstawa("DU/2004/535", "art. 106e ust. 1 pkt 10")
VAT_106E_1_12 = Podstawa("DU/2004/535", "art. 106e ust. 1 pkt 12")
VAT_106E_1_14 = Podstawa("DU/2004/535", "art. 106e ust. 1 pkt 14")
VAT_106E_4_3 = Podstawa("DU/2004/535", "art. 106e ust. 4 pkt 3")
VAT_106E_9 = Podstawa("DU/2004/535", "art. 106e ust. 9")
VAT_106E_11 = Podstawa("DU/2004/535", "art. 106e ust. 11")

# Zakaz odliczenia podatku od noclegów i gastronomii (art. 88 ust. 1 pkt 4 lit. b i c).
VAT_88_1_4_B = Podstawa("DU/2004/535", "art. 88 ust. 1 pkt 4 lit. b")
VAT_88_1_4_C = Podstawa("DU/2004/535", "art. 88 ust. 1 pkt 4 lit. c")
# Korekta podatku naliczonego przez dłużnika po zapłacie należności (art. 89b ust. 4).
VAT_89B_4 = Podstawa("DU/2004/535", "art. 89b ust. 4")
# Dłużnik, który zapłacił, koryguje podatek także w VAT zwolnionym (art. 99 ust. 7 pkt 3).
VAT_99_7_3 = Podstawa("DU/2004/535", "art. 99 ust. 7 pkt 3")
