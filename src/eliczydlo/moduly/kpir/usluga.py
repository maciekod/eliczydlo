"""Fasada KPiR dla innych modułów: reeksportuje funkcje publiczne w `kpir.usluga` i zbiera kody odmów.

Inne moduły importują `eliczydlo.moduly.kpir.usluga`, a nie pliki `usluga_*`, żeby ich nie znać. Fasada tylko
przekazuje nazwy dalej, bez własnej logiki. `vat/usluga_remanent.py` nie może jej importować, bo fasada ciągnie
`usluga_obowiazek`, a ten importuje `vat`. Ten plik jest ostatnim ogniwem łańcucha, więc nic go nie woła w czasie importu.
"""

from __future__ import annotations

from eliczydlo.moduly.kpir import usluga_dochod, usluga_ksiega, usluga_obowiazek, usluga_pojazd, usluga_reczny
from eliczydlo.moduly.kpir import usluga_spis, usluga_srodki_odczyt, usluga_wpis
from eliczydlo.moduly.kpir.usluga_dochod import (
    bez_oznaczenia,
    dochod_roku,
    koszty_okresu,
    liczba_wpisow,
    podglad_oznaczenia,
    przychody_dni,
    przychody_i_koszty,
    roznica_spisow,
    spis_z_pozycjami,
    ustal_oznaczenie,
)
from eliczydlo.moduly.kpir.usluga_obowiazek import zobowiazania
from eliczydlo.moduly.kpir.usluga_pojazd import (
    bez_ewidencji_709,
    cofnij_przejazd,
    dodaj_przejazd,
    koszt_kilometrowki_dozwolony,
    okno_ewidencji,
    pokaz_przebieg,
    potwierdz_okres,
    rozpocznij_ewidencje,
    zakoncz_ewidencje,
    zapisz_licznik,
)
from eliczydlo.moduly.kpir import usluga_spis_podglad
from eliczydlo.moduly.kpir.usluga_spis import spisy_roku
from eliczydlo.moduly.kpir.usluga_srodki_odczyt import srodek_z_faktury

KODY_ODMOW: tuple[str, ...] = (
    *usluga_ksiega.KODY_ODMOW,
    *usluga_obowiazek.KODY_ODMOW,
    *usluga_wpis.KODY_ODMOW,
    *usluga_reczny.KODY_ODMOW,
    *usluga_pojazd.KODY_ODMOW,
    *usluga_spis.KODY_ODMOW,
    *usluga_spis_podglad.KODY_ODMOW,
    *usluga_dochod.KODY_ODMOW,
)

__all__ = [
    "KODY_ODMOW",
    "bez_ewidencji_709",
    "bez_oznaczenia",
    "cofnij_przejazd",
    "dochod_roku",
    "dodaj_przejazd",
    "koszt_kilometrowki_dozwolony",
    "koszty_okresu",
    "liczba_wpisow",
    "okno_ewidencji",
    "podglad_oznaczenia",
    "pokaz_przebieg",
    "potwierdz_okres",
    "przychody_dni",
    "przychody_i_koszty",
    "roznica_spisow",
    "rozpocznij_ewidencje",
    "spis_z_pozycjami",
    "spisy_roku",
    "srodek_z_faktury",
    "ustal_oznaczenie",
    "zakoncz_ewidencje",
    "zapisz_licznik",
    "zobowiazania",
]
