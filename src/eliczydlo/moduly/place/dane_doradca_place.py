"""Dane funkcji doradcy dla płac: koszt podwyżki, potrącenie z pensji i składki z powołania w roku. Bez bazy."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from eliczydlo.silnik.slad import Obliczenie


@dataclass(frozen=True, slots=True)
class DaneKosztuPodwyzki:
    stare: Decimal  # płaca brutto przed podwyżką w miesiącu
    nowe: Decimal  # płaca brutto po podwyżce w tym samym miesiącu
    stopa_wypadkowa: Decimal  # ułamek, np. 0.0167, z odczytu stopy płatnika
    dni_miesiaca: int  # liczba dni w miesiącu, w którym płaca jest należna


@dataclass(frozen=True, slots=True)
class DanePotracenia:
    netto: Decimal  # płaca po składkach, zaliczce na PIT i wpłacie do PPK
    minimalne_netto: Decimal  # kwota wolna od potrąceń dla wymiaru etatu tej osoby
    alimenty: bool  # True dla świadczeń alimentacyjnych, False dla innych egzekwowanych należności


@dataclass(frozen=True, slots=True)
class MiesiacePowolania:
    # Obliczenia jednego rodzaju za kolejne miesiące roku, od stycznia.
    miesiace: tuple[Obliczenie, ...]


@dataclass(frozen=True, slots=True)
class PowolanieRoczne:
    zdrowotna: Obliczenie
    koszty: Obliczenie
