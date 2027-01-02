"""Dane dekretu zakupu i zaliczek dostawcy (krok N08-1-19).

Kwoty w `Decimal` w złotych. Korekta zakupu ma kwoty ujemne po tych samych stronach co dokument pierwotny,
jak korekta sprzedaży. Daty jako `date`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.ksiegi.dane_dekret import KursDekretu
from eliczydlo.moduly.ksiegi.dane_dekretacja import KwotaKonta, PrawoOdliczenia


@dataclass(frozen=True, slots=True)
class DekretZakupu:
    faktura_id: int
    dokument_id: int | None
    numer: str
    data_operacji: date
    data_ujecia: date
    data_dowodu: date
    opis: str
    osoba_odpowiedzialna: str
    kontrahent_id: int
    termin: date | None
    # Netto na konta kosztu, środka trwałego albo 645, razem z częścią z zaliczek.
    koszty: tuple[KwotaKonta, ...]
    vat: Decimal
    vat_odliczony: Decimal | None
    prawo: PrawoOdliczenia | None
    proporcja: Decimal | None
    srodek_trwaly: bool
    brutto_waluty: Decimal | None
    kurs: KursDekretu | None
    zaliczki: tuple[int, ...] = ()
    koryguje_faktura_id: int | None = None
    # Podatek należny rozliczany przez nabywcę, np. przy imporcie usług.
    vat_nalezny: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class ZaliczkaZakupu:
    faktura_id: int
    numer: str
    netto: Decimal


@dataclass(frozen=True, slots=True)
class DekretZaliczkiZakupu:
    faktura_id: int
    dokument_id: int | None
    numer: str
    data_operacji: date
    data_ujecia: date
    data_dowodu: date
    opis: str
    osoba_odpowiedzialna: str
    kontrahent_id: int
    termin: date | None
    # Konto zaliczek wybiera użytkownik, bo wzorzec planu go nie ma.
    konto_zaliczek: str | None
    netto: Decimal
    vat: Decimal
    vat_odliczony: Decimal | None
    prawo: PrawoOdliczenia | None
    proporcja: Decimal | None
    srodek_trwaly: bool
