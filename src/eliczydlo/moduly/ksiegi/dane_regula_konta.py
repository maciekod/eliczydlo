"""Dane reguły konta zakupu: polecenia, reguła, decyzje dostawcy i podpowiedź (krok N08-1-17).

Kwoty w `Decimal` w złotych. Reguła i decyzje tylko podpowiadają konto. Decyzję zapisuje moduł faktur.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, auto

from eliczydlo.moduly.ksiegi.dane_dekretacja import PrawoOdliczenia


@dataclass(frozen=True, slots=True)
class DodajReguleKonta:
    nip: str | None
    konto: str
    prawo: PrawoOdliczenia
    proporcja: Decimal | None
    uzasadnienie: str | None


@dataclass(frozen=True, slots=True)
class UsunReguleKonta:
    regula_id: int


@dataclass(frozen=True, slots=True)
class PokazRegulyKonta:
    """Bez pól, bo lista obejmuje wszystkie czynne reguły."""


@dataclass(frozen=True, slots=True)
class RegulaKonta:
    id: int
    nip: str
    konto: str
    prawo: PrawoOdliczenia
    proporcja: Decimal | None
    uzasadnienie: str | None


@dataclass(frozen=True, slots=True)
class ListaRegulKonta:
    wiersze: tuple[RegulaKonta, ...]


class OcenaZakupu(Enum):
    # Konto z reguły i historii pasuje do kwoty, więc można zatwierdzić bez pytania.
    GOTOWE = auto()
    # Kwota wykracza poza historię albo reguła nie ma historii, więc użytkownik ma sprawdzić.
    SPRAWDZ = auto()
    # Historia nie wskazuje jednego konta, więc użytkownik musi odpowiedzieć.
    ODPOWIEDZ = auto()


@dataclass(frozen=True, slots=True)
class DecyzjaDostawcy:
    konto: str
    # NULL = dokument przeniesiony bez prawa do odliczenia.
    prawo: PrawoOdliczenia | None
    proporcja: Decimal | None
    # Największe netto grupy, bo od niego zależy, czy kolejna kwota mieści się w historii.
    najwyzsze_netto: Decimal
    ile: int


@dataclass(frozen=True, slots=True)
class PodpowiedzKonta:
    # `ocena` jest pusta przy wielu dostawcach, bo tam kwoty nie ma.
    ocena: OcenaZakupu | None
    regula: RegulaKonta | None
    decyzje: tuple[DecyzjaDostawcy, ...]
