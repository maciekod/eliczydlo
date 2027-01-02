"""Dane odczytów podatkowych z ksiąg: różnice między wynikiem ksiąg a podatkiem, sumy okresu i obroty praw IP."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from eliczydlo.silnik.okres import Okres


@dataclass(frozen=True, slots=True)
class RozniceKsiag:
    """Osiem różnic między wynikiem ksiąg a podatkiem, w złotych. Każda kwota jest dodatnia, jak wpisano."""

    przychody_zwolnione: Decimal
    przychody_nieopodatkowane_w_roku: Decimal
    przychody_z_ksiag_lat_ubieglych: Decimal
    przychody_spoza_ksiag: Decimal
    koszty_trwale_nkup: Decimal
    koszty_nkup_w_roku: Decimal
    koszty_z_ksiag_lat_ubieglych: Decimal
    koszty_spoza_ksiag: Decimal


@dataclass(frozen=True, slots=True)
class ZapiszRozniceKsiag:
    """Różnice podatkowe za jeden miesiąc i kwoty zbycia środków trwałych oraz składek właściciela."""

    miesiac: Okres
    roznice: RozniceKsiag
    zbycie_przychod: Decimal
    zbycie_koszt: Decimal
    spoleczne_wlasciciela: Decimal
    zdrowotna_wlasciciela: Decimal


@dataclass(frozen=True, slots=True)
class DaneDochoduKsiag:
    """Sumy okresu z ksiąg i różnic. Kwoty dotyczą całej firmy, udział wspólnika liczy podatek."""

    przychody_ksiag: Decimal
    koszty_ksiag: Decimal
    roznice: RozniceKsiag


@dataclass(frozen=True, slots=True)
class ObrotyPrawaIp:
    prawo_id: int
    przychody: Decimal
    koszty: Decimal


@dataclass(frozen=True, slots=True)
class ZalozKontaPrawaIp:
    prawo_id: int
    nazwa: str
    syntetyki: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PokazDochodPodatkowy:
    okres: Okres
