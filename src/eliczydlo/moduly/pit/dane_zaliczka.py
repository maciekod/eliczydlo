"""Dane zaliczki na podatek ze skali i liniowego: dochód od początku roku, odliczenia i wcześniejsze zaliczki."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class DaneZaliczki:
    # Dochód z działalności od 1 stycznia do końca okresu, przed zmniejszeniami i zwiększeniami z tytułu długów.
    dochod: Decimal
    zle_dlugi_zmniejszenie: Decimal
    zle_dlugi_zwiekszenie: Decimal
    strata_z_lat_ubieglych: Decimal
    skladki_spoleczne: Decimal
    # Składka zdrowotna do odliczenia przy podatku liniowym. Na skali nie ma jej wcale, więc zostaje None.
    zdrowotna_do_odliczenia: Decimal | None
    # Pozostałe odliczenia z art. 26 ust. 1 z oświadczenia podatnika, tylko na skali.
    inne_odliczenia: Decimal
    # Zaliczki należne za wcześniejsze okresy roku, które odejmuje się od podatku narastająco.
    zaliczki_poprzednie: Decimal
    caly_okres_zawieszony: bool
    zwolniony: bool
