"""Dane kategorii jednostki i sprawozdania: wejście reguły, zapisy użytkownika i odczyt danych sprawozdania."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto

from eliczydlo.moduly.ksiegi.dane_okres import Poczatek
from eliczydlo.silnik.okres import Okres


class StatusPoprzedni(Enum):
    MIKRO = auto()
    MALA = auto()
    SREDNIA = auto()
    DUZA = auto()
    POZOSTALA = auto()
    # Tylko z przeniesienia: nie mówi, czy jednostka była duża. Formularz go nie przyjmuje.
    INNA = auto()


@dataclass(frozen=True, slots=True)
class DaneKategorii:
    okres: Okres
    poczatek: Poczatek
    aktywa: Decimal
    przychody: Decimal
    zatrudnienie: Decimal
    aktywa_poprzednie: Decimal | None
    przychody_poprzednie: Decimal | None
    zatrudnienie_poprzednie: Decimal | None
    status_poprzedni: StatusPoprzedni | None


@dataclass(frozen=True, slots=True)
class PodpisSprawozdania:
    data: date
    osoba_ksiag: str
    kierownik: str
    zarzad_jednoosobowy: bool


@dataclass(frozen=True, slots=True)
class Zatrudnienie:
    srednioroczne: Decimal
    osoba: str
    dzien: date


@dataclass(frozen=True, slots=True)
class PoprzedniRok:
    status: StatusPoprzedni
    osoba: str
    dzien: date


@dataclass(frozen=True, slots=True)
class WielkosciPoprzednie:
    aktywa: Decimal
    przychody: Decimal
    zatrudnienie: Decimal


@dataclass(frozen=True, slots=True)
class DaneSprawozdania:
    okres_obrotowy_id: int
    podpis: PodpisSprawozdania | None
    zatrudnienie: Zatrudnienie | None
    poprzedni_rok: PoprzedniRok | None
    wielkosci_poprzednie: WielkosciPoprzednie | None


@dataclass(frozen=True, slots=True)
class PokazKategorie:
    okres_obrotowy_id: int


@dataclass(frozen=True, slots=True)
class ZapiszZatrudnienie:
    okres_obrotowy_id: int
    srednioroczne: Decimal
    osoba: str
    dzien: date


@dataclass(frozen=True, slots=True)
class ZapiszPoprzedniRok:
    okres_obrotowy_id: int
    status: StatusPoprzedni
    osoba: str
    dzien: date
    aktywa: Decimal | None
    przychody: Decimal | None
    zatrudnienie: Decimal | None
