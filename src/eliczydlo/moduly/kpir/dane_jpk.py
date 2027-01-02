"""Dane pliku JPK_PKPIR za rok: okres, P_1 do P_4, spisy i wiersze KPiR. Bez SQL, reguł i budowy XML."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from eliczydlo.moduly.kpir.dane_spis import Spis
from eliczydlo.moduly.rdzen.dane_firma import DanePodatnika


class CelZlozenia(StrEnum):
    PIERWSZE = "1"
    KOREKTA = "2"


@dataclass(frozen=True, slots=True)
class WierszJpk:
    """Jeden wiersz PKPIRWiersz. Kolumna bez kwoty ma `None`, a w pliku nie ma jej elementu."""

    lp: int
    data: date
    nr_dowodu: str
    nr_ksef: str | None
    kod_kraju: str | None
    nr_id: str | None
    nazwa: str
    adres: str
    opis: str
    k7: Decimal | None
    k8: Decimal | None
    k9: Decimal | None
    k10: Decimal | None
    k11: Decimal | None
    k12: Decimal | None
    k13: Decimal | None
    k14: Decimal | None
    k15: Decimal | None
    opis_br: str | None
    k16b: Decimal | None
    uwagi: str | None


@dataclass(frozen=True, slots=True)
class DaneJpk:
    """Wszystko, z czego buduje się plik JPK_PKPIR za rok. `spisy_w_roku` to spisy bez otwierającego i zamykającego."""

    rok: int
    od: date
    do: date
    cel: CelZlozenia
    kod_urzedu: str
    podatnik: DanePodatnika
    kasowy_pit: bool
    spis_poczatkowy: Decimal
    spis_koncowy: Decimal
    koszty: Decimal
    dochod: Decimal
    spisy_w_roku: tuple[Spis, ...]
    wiersze: tuple[WierszJpk, ...]
    suma_przychodow: Decimal
