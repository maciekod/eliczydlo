"""Zwolnienie lekarskie jednym zapisem: polecenie, podgląd i wynik. Sama choroba, wypłacający i ewidencja idą z ich modułów."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.place.dane_choroba import PolecenieChoroby
from eliczydlo.moduly.place.dane_platnik import DaneWyplacajacego, Wyplacajacy


@dataclass(frozen=True, slots=True)
class ZapiszZwolnienie:
    """Jedna niezdolność w jednym miesiącu, z godzinami i dniami do ewidencji oraz listą, na którą idzie."""

    choroba: PolecenieChoroby
    wyplacajacy: DaneWyplacajacego
    godziny_przepracowane: Decimal
    godziny_wymiaru: Decimal
    dni_przepracowane: int
    dni_wymiaru: int
    lista_id: int | None
    data_wyplaty: date | None


@dataclass(frozen=True, slots=True)
class PodgladZwolnienia:
    """Co zapis zrobi na liście: numer i dzień wypłaty, kwota wynagrodzenia, kwota zasiłku z listy i kto wypłaca."""

    lista_id: int | None
    nowa_lista: bool
    data_wyplaty: date
    wynagrodzenie: Decimal
    zasilek: Decimal
    wyplaca: Wyplacajacy
    uwagi: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WynikZwolnienia:
    lista_id: int
    nowa_lista: bool
    nieobecnosci: tuple[int, ...]
    wynagrodzenia_331: tuple[int, ...]
