"""Dane korekty przychodu i kosztu: kwota korekty, jej przyczyna i dane okresu potrzebne do ustalenia zmiany."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto


class PrzyczynaKorekty(Enum):
    # Omyłka rachunkowa nie przesuwa korekty na późniejszy okres, więc wraca do dnia zdarzenia pierwotnego.
    OMYLKA = auto()
    POZNIEJSZE_ZDARZENIE = auto()


@dataclass(frozen=True, slots=True)
class PytanieKorekty:
    """Dane, które wpisuje użytkownik. Sumę okresu usługa dokłada sama z ksiąg albo KPiR."""

    zmiana: Decimal
    przyczyna: PrzyczynaKorekty
    data_pierwotna: date
    przedawnione: bool
    ceny_transferowe: bool


@dataclass(frozen=True, slots=True)
class DaneKorektyPrzychodu:
    zmiana: Decimal
    przyczyna: PrzyczynaKorekty
    data_pierwotna: date
    przychody_okresu: Decimal
    przedawnione: bool
    ceny_transferowe: bool
    koniec_ostatniego_okresu: date | None


@dataclass(frozen=True, slots=True)
class DaneKorektyKosztu:
    zmiana: Decimal
    przyczyna: PrzyczynaKorekty
    data_pierwotna: date
    koszty_okresu: Decimal
    przedawnione: bool
    ceny_transferowe: bool
    koniec_ostatniego_okresu: date | None
