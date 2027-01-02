"""Dane odczytów podatkowych z ksiąg: różnice między wynikiem ksiąg a podatkiem, sumy okresu i obroty praw IP."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from eliczydlo.silnik.okres import Okres


@dataclass(frozen=True, slots=True)
class RozniceKsiag:
    """Osiem różnic między wynikiem ksiąg a podatkiem. Kwoty w złotych, każda jak wpisano, bez znaku."""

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
    """Różnice za jeden miesiąc i kwoty tylko dla przychodów i kosztów, które nie są ujęte w wyniku ksiąg."""

    miesiac: Okres
    roznice: RozniceKsiag
    zbycie_przychod: Decimal
    zbycie_koszt: Decimal
    spoleczne_wlasciciela: Decimal
    zdrowotna_wlasciciela: Decimal


@dataclass(frozen=True, slots=True)
class DaneDochoduKsiag:
    """Sumy okresu: przychody i koszty z ksiąg oraz różnice z miesięcy. Kwoty dotyczą całej firmy."""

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
