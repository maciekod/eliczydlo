"""Dane zwolnienia z art. 21 ust. 1 pkt 152 do 154: przychody dnia, tytuły i koszty z pracy przy zwolnieniu."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto


class Plec(Enum):
    KOBIETA = auto()
    MEZCZYZNA = auto()


@dataclass(frozen=True, slots=True)
class PrzychodDnia:
    # Udział 1 i 1, gdy kwota jest już po udziale. Udział liczy się po zsumowaniu dni w tym samym udziale.
    dzien: date
    kwota: Decimal
    udzial_licznik: int
    udzial_mianownik: int


@dataclass(frozen=True, slots=True)
class Powrot:
    # Ust. 43: rok przeniesienia miejsca zamieszkania i to, czy czteroletni okres zaczyna się od następnego roku.
    rok_przeniesienia: int
    od_nastepnego_roku: bool
    # None to brak odpowiedzi, False to brak prawa. Bez odpowiedzi program nie liczy, żeby nie zgadywać warunków.
    warunki: bool | None


@dataclass(frozen=True, slots=True)
class Rodzina:
    # Liczba dzieci po wyłączeniach z ust. 45 i art. 6 ust. 4e.
    liczba_dzieci: int


@dataclass(frozen=True, slots=True)
class Senior:
    plec: Plec
    data_urodzenia: date
    # None to brak odpowiedzi, którą program musi uzyskać przed liczeniem.
    ubezpieczony: bool | None
    pobiera_swiadczenie: bool | None


@dataclass(frozen=True, slots=True)
class DaneZwolnienia:
    # Przychody z działalności bez tych, które są zwolnione z innych przepisów (ust. 39).
    przychody: tuple[PrzychodDnia, ...]
    # Kwota zwolniona u płatników w roku (pkt 148 i 152 do 154). Zmniejsza wspólny roczny limit.
    zwolnione_u_platnikow: Decimal
    # None oznacza brak tytułu, a nie brak odpowiedzi.
    powrot: Powrot | None
    rodzina: Rodzina | None
    senior: Senior | None


@dataclass(frozen=True, slots=True)
class DaneKosztowPracowniczych:
    # Jedno źródło z PIT-11 (art. 22 ust. 3b): przychód, kwota zwolniona i koszty tego źródła.
    przychod: Decimal
    zwolnione: Decimal
    koszty: Decimal


# Odmowy prawa do zwolnienia, które dopisuje się do zbiorczego spisu reguł modułu.
KOD_BRAK_PLATNIKOW = "pit.zwolnienie_brak_platnikow"
KOD_KSIEGI = "pit.zwolnienie_ksiegi"
KOD_BRAK_TYTULU = "pit.zwolnienie_brak_tytulu"
KODY_ODMOW: tuple[str, ...] = (KOD_BRAK_PLATNIKOW, KOD_KSIEGI, KOD_BRAK_TYTULU)


class TytulZwolnienia(Enum):
    POWROT = auto()
    RODZINA = auto()
    SENIOR = auto()
    PLATNICY = auto()


@dataclass(frozen=True, slots=True)
class PytanieZwolnienia:
    rok: int
    # Koniec okresu, dla roku 31 grudnia.
    na_dzien: date
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class PozostalyLimitZwolnienia:
    prawo: bool
    limit_roku: Decimal
    # Wykorzystany limit obejmuje też kwoty zwolnione u płatników.
    wykorzystano: Decimal
    pozostalo: Decimal


@dataclass(frozen=True, slots=True)
class ZapiszPowrot:
    rok: int
    rok_przeniesienia: int
    od_nastepnego_roku: bool
    warunki: bool
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class ZapiszRodzine:
    rok: int
    liczba_dzieci: int
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class ZapiszSenior:
    rok: int
    plec: Plec
    data_urodzenia: date
    ubezpieczony: bool
    pobiera_swiadczenie: bool
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class ZapiszPlatnikow:
    rok: int
    kwota: Decimal
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class CofnijTytul:
    rok: int
    tytul: TytulZwolnienia
    powod: str
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class PokazZwolnienieRoku:
    rok: int
    wspolnik_id: str | None
