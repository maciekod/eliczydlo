"""Typy odczytów zasiłków dla listy płac, DRA, RSA i PIT-11: zasiłek wypłacony, składniki nieobecności i składki płatnika."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from eliczydlo.moduly.place.dane_nieobecnosci import KodNieobecnosci
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.podstawa import Podstawa

# Kody zasiłku macierzyńskiego (art. 29a ust. 1 ustawy zasiłkowej) dzielą składniki listy na macierzyński i pozostały.
ZAS_29A_1 = Podstawa("DU/1999/636", "art. 29a ust. 1")

_MACIERZYNSKIE: frozenset[KodNieobecnosci] = frozenset(
    (
        KodNieobecnosci.K311,
        KodNieobecnosci.K315,
        KodNieobecnosci.K319,
        KodNieobecnosci.K325,
        KodNieobecnosci.K327,
    )
)


class GrupaZasilku(Enum):
    MACIERZYNSKI = "macierzynski"
    INNY = "inny"


def grupa_zasilku(kod: KodNieobecnosci) -> GrupaZasilku:
    return GrupaZasilku.MACIERZYNSKI if kod in _MACIERZYNSKIE else GrupaZasilku.INNY


@dataclass(frozen=True, slots=True)
class ZasilekWyplacony:
    """Czynny zasiłek płatnika z dniem wypłaty. `lista_id` to `None`, gdy zasiłek wypłacono poza listą."""

    id: int
    osoba_id: int
    umowa_placowa_id: int
    kod: KodNieobecnosci
    okres: Okres
    dni: int | None
    kwota: Decimal
    w_tym_podwyzszenie: Decimal
    data_wyplaty: date
    lista_id: int | None


@dataclass(frozen=True, slots=True)
class SkladnikiNieobecnosci:
    """Składniki zasiłków z jednej listy płac dla jednej umowy, w złotych."""

    wynagrodzenie_chorobowe: Decimal
    zasilki_macierzynskie: Decimal
    zasilki_pozostale: Decimal
    ekwiwalent: Decimal


@dataclass(frozen=True, slots=True)
class SkladkiPlatnika:
    """Składki płatnika z miesiąca wypłaty i kwota potrąceń z wynagrodzeń w DRA."""

    skladki: Decimal
    potracenia: Decimal
