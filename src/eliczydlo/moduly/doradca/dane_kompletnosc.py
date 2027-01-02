"""Typy „Miesiące bez wpisów”: polecenie, stan części miesiąca i wynik z wierszami po częściach."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

from eliczydlo.silnik.firma import Ksiega
from eliczydlo.silnik.okres import Okres


class StanMiesiaca(Enum):
    SA_WPISY = auto()
    ZAWIESZONY = auto()
    TRWA = auto()
    BRAK_WPISOW = auto()
    NIE_SPRAWDZONO = auto()


@dataclass(frozen=True, slots=True)
class PokazKompletnosc:
    # Rok bierze się z tego miesiąca, a program pokazuje cały rok
    miesiac: Okres


@dataclass(frozen=True, slots=True)
class WierszKompletnosci:
    # Numer miesiąca razy 10 plus numer części od 0, żeby części jednego miesiąca miały różne numery
    id: int
    # Pełny miesiąc, nie przycięty do zakresu
    miesiac: Okres
    dni: str
    # None znaczy, że firma w tych dniach nie ma cech
    ksiega: Ksiega | None
    stan: StanMiesiaca
    # Komunikat odmowy, pusty poza NIE_SPRAWDZONO
    powod: str


@dataclass(frozen=True, slots=True)
class WynikKompletnosci:
    rok: int
    wiersze: tuple[WierszKompletnosci, ...]
    brakuje: int
    niesprawdzone: int
    uwagi: tuple[str, ...]
