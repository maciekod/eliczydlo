"""Dane składek do odliczenia: kwoty społeczne i zdrowotne z ksiąg, wpłat i wpisów, oraz zapisy wpisów (art. 26 ust. 1 pkt 2 i art. 30c ust. 2 pkt 2 ustawy o PIT)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from eliczydlo.silnik.okres import Okres


class KodSkladki(StrEnum):
    # Kody kwot wpisanych z rodzajem `pit.skladki`. Nazwa kodu to nazwa pola w zapisie.
    ZAGRANICZNE = "zagraniczne"
    ZAGRANICZNE_WYLACZONE = "zagraniczne_wylaczone"
    OD_DOCHODU_ZWOLNIONEGO = "od_dochodu_zwolnionego"
    SPOLECZNE_INNA_FORMA = "spoleczne_inna_forma"
    SPOLECZNE_ZWROCONE = "spoleczne_zwrocone"
    ZDROWOTNA_INNE_DZIALALNOSCI = "zdrowotna_inne_dzialalnosci"
    ZDROWOTNA_INNE_KOSZTY = "zdrowotna_inne_koszty"
    ZDROWOTNA_INNA_FORMA = "zdrowotna_inna_forma"
    ZDROWOTNA_ZWROCONA = "zdrowotna_zwrocona"


@dataclass(frozen=True, slots=True)
class DaneSpolecznych:
    # Składki społeczne od 1 stycznia do dnia liczenia, w złotych z groszami.
    wlasne: Decimal
    za_wspolpracujacych: Decimal
    zagraniczne: Decimal
    zagraniczne_wylaczone: Decimal
    # Odpowiedź na pytanie o wymianę informacji z art. 26 ust. 13c. `None` znaczy brak odpowiedzi, a nie „nie”.
    wymiana_informacji: bool | None
    od_dochodu_zwolnionego: Decimal
    juz_rozliczone: Decimal
    zwrocone: Decimal


@dataclass(frozen=True, slots=True)
class DaneZdrowotnej:
    # Składki zdrowotne ze wszystkich działalności liniowych podatnika, bo limit jest jeden.
    zaplacone: Decimal
    w_kosztach: Decimal
    odliczone_przy_innej_formie: Decimal
    zwrocone: Decimal


@dataclass(frozen=True, slots=True)
class ZapiszSkladki:
    kod: KodSkladki
    # Miesiąc zapłaty w formacie RRRR-MM, tak jak w innych formularzach programu.
    miesiac: str
    kwota: Decimal
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class ZapiszWymiane:
    rok: int
    odpowiedz: bool
    wspolnik_id: str | None


@dataclass(frozen=True, slots=True)
class CofnijSkladke:
    id: int
    powod: str


@dataclass(frozen=True, slots=True)
class CofnijWymiane:
    id: int
    powod: str


@dataclass(frozen=True, slots=True)
class WynikSkladki:
    id: int
    zdanie: str
