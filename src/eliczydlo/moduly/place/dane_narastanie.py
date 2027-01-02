"""Narastanie osoby: pozycje, które już weszły do stanu, i stan przed liczoną pozycją."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.place.dane import RodzajPodatku
from eliczydlo.moduly.place.dane_przychod import KwotaSkladnika
from eliczydlo.moduly.place.dane_skladki import SkladkiMiesiaca
from eliczydlo.moduly.place.dane_umowa import RodzajUmowy


@dataclass(frozen=True, slots=True)
class PozycjaStanu:
    umowa_id: int
    stosunek_id: int
    rodzaj_umowy: RodzajUmowy
    kod_tytulu: str | None
    rodzaj_podatku: RodzajPodatku | None
    data_wyplaty: date
    zwolniona_fp: bool | None
    skladniki: tuple[KwotaSkladnika, ...]


@dataclass(frozen=True, slots=True)
class StanOsoby:
    skladki: SkladkiMiesiaca
    podstawa_er_w_roku: Decimal
    podstawa_umowy_w_miesiacu: Decimal
    podstawa_wczesniejszych_zlecen: Decimal
    fundusze_podstawa: Decimal
    fundusze_do_progu: Decimal
    fp_fs: Decimal
    fgsp: Decimal
    wykorzystano_zwolnienie: Decimal
    zwolnione_etat_w_roku: Decimal
    kup_w_miesiacu: Decimal
    kup_w_roku: Decimal
    kup_autorskie_w_roku: Decimal
    dochod_w_roku: Decimal
    dochod_31c_w_roku: Decimal
    pomniejszenie_w_miesiacu: Decimal
    bez_zwolnienia_przed_miesiacem: Decimal
    bez_zwolnienia_w_miesiacu: Decimal
    zdrowotna_przychod: Decimal
    zdrowotna_skladki: Decimal
    zdrowotna: Decimal
    ppk_przychod: Decimal
