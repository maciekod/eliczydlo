"""Składki płatnika z listy płac w miesiącu wypłaty i potrącenia z wynagrodzeń do DRA. Nic nie zapisuje."""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from eliczydlo.moduly.place.dane_lista import PozycjaZatwierdzona
from eliczydlo.moduly.place.dane_zasilki_odczyt import SkladkiPlatnika
from eliczydlo.moduly.place.usluga_lista import pozycje_zatwierdzone
from eliczydlo.moduly.place.usluga_zasilki_odczyt import wynagrodzenie_platnika_za, zasilki_wyplacone
from eliczydlo.moduly.rdzen.usluga_zlozenia import deklaracje
from eliczydlo.silnik.baza.obliczenie import kwoty_obliczenia
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres

KODY_ODMOW: tuple[str, ...] = (
    "place.skladki_bez_kwoty",
    "place.dra_bez_v05",
)

_RODZAJ_DRA: Final = "DRA"
_KLUCZ_V05: Final = "v_05"


def skladki_platnika_miesiaca(k: Kontekst, miesiac: Okres) -> SkladkiPlatnika:
    """Składki z pozycji zatwierdzonych list wypłaconych w miesiącu i potrącenia z wynagrodzeń.

    Potrącenia to zasiłki wypłacone w miesiącu plus wynagrodzenie płatnika. Po wydaniu DRA za ten miesiąc
    liczy się kwota `v_05` z jej obliczenia, bo deklaracja uwzględnia zwrot.
    """
    skladki = sum((_skladki_pozycji(p) for p in pozycje_zatwierdzone(k, miesiac)), Decimal(0))
    return SkladkiPlatnika(skladki=skladki, potracenia=_potracenia(k, miesiac))


def _skladki_pozycji(p: PozycjaZatwierdzona) -> Decimal:
    # Społeczne ubezpieczonego i płatnika, zdrowotna, FP i FS, FGŚP oraz FEP. Brak kwoty to odmowa, nie zero.
    czesci = (
        p.emerytalna_ubezpieczony,
        p.rentowa_ubezpieczony,
        p.chorobowa_ubezpieczony,
        p.emerytalna_platnik,
        p.rentowa_platnik,
        p.wypadkowa,
        p.zdrowotna,
        p.fp_fs,
        p.fgsp,
        p.fep,
    )
    if any(czesc is None for czesc in czesci):
        raise Odmowa(
            "place.skladki_bez_kwoty",
            "Starsza lista płac nie ma kwoty składek.",
            "Skoryguj tę listę i uzupełnij składki.",
            pole="miesiac",
        )
    return sum((czesc for czesc in czesci if czesc is not None), Decimal(0))


def _potracenia(k: Kontekst, miesiac: Okres) -> Decimal:
    wydana = _v05_wydanej_dra(k, miesiac)
    if wydana is not None:
        return wydana
    zasilki = sum((z.kwota for z in zasilki_wyplacone(k, miesiac)), Decimal(0))
    return zasilki + wynagrodzenie_platnika_za(k, miesiac).kwota("wynagrodzenie_platnika").wartosc


def _v05_wydanej_dra(k: Kontekst, miesiac: Okres) -> Decimal | None:
    wydane = deklaracje(k, _RODZAJ_DRA, miesiac, None)
    if not wydane:
        return None
    # Wydane wersje idą rosnąco po numerze korekty, więc ostatnia jest aktualna.
    ostatnia = wydane[-1]
    if ostatnia.obliczenie_id is None:
        raise Odmowa(
            "place.dra_bez_v05",
            "Wydana DRA nie ma zapisanej kwoty v_05, więc nie wiadomo, ile potrącono.",
            "Wydaj DRA ponownie.",
            pole="miesiac",
        )
    for kwota in kwoty_obliczenia(k.conn, ostatnia.obliczenie_id):
        if kwota.klucz == _KLUCZ_V05:
            return kwota.kwota
    raise KeyError(f"Obliczenie DRA {ostatnia.obliczenie_id} nie ma kwoty {_KLUCZ_V05}.")
