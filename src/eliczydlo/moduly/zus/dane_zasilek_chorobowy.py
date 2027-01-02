"""Dane zasiłku chorobowego właściciela: odpowiedzi na pytania zasiłkowe, miesiące przed niezdolnością i ich składki."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto

from eliczydlo.silnik.okres import Okres


class PrzyczynaZasilku(Enum):
    CHOROBA = auto()
    CIAZA = auto()
    GRUZLICA = auto()
    DAWCA = auto()
    WYPADEK_W_DRODZE = auto()


@dataclass(frozen=True, slots=True)
class OdpowiedziZasilku:
    przyczyna: PrzyczynaZasilku
    # Absolwent zgłoszony w ciągu 90 dni nie czeka na zasiłek (ZAS art. 4 ust. 3 pkt 1).
    bez_wyczekiwania: bool
    # Dni z innego tytułu ubezpieczenia; przerwa do 30 dni łączy je z bieżącym (ZAS art. 4 ust. 2).
    poprzednie_dni_ubezpieczenia: int
    # Dni już wykorzystane w bieżącym okresie zasiłkowym (ZAS art. 9).
    dni_wykorzystane: int
    # Składki zaległe w dniu powstania prawa. None znaczy, że kwoty nie podano, więc nie wolno przyjąć zera.
    zadluzenie: Decimal | None
    # Podstawa z poprzedniego zasiłku, gdy przerwa była krótsza niż miesiąc. None znaczy, że go nie było.
    poprzednia_podstawa: Decimal | None


@dataclass(frozen=True, slots=True)
class MiesiacZasilku:
    miesiac: Okres
    # Kwoty z miesięcznych składek przed odliczeniem od przychodu, tak jak je liczy składka miesiąca.
    podstawa_chorobowa: Decimal
    najnizsza_podstawa: Decimal
    dni_niezdolnosci: int


@dataclass(frozen=True, slots=True)
class DaneZasilkuWlasciciela:
    od: date
    do: date
    # Początek nieprzerwanego ubezpieczenia chorobowego, który obejmuje dzień od.
    chorobowe_od: date
    # Pełne miesiące kalendarzowe przed miesiącem od, od początku chorobowego, rosnąco.
    miesiace: tuple[MiesiacZasilku, ...]
    # Najniższa podstawa za miesiąc, w którym powstało prawo (ZAS art. 49 ust. 1 pkt 1).
    najnizsza_miesiaca_prawa: Decimal
    # Prawda, gdy każdy miesiąc działalności miał podstawę nie niższą niż pełna (ZAS art. 48a ust. 5).
    zawsze_od_pelnej: bool
    odpowiedzi: OdpowiedziZasilku
