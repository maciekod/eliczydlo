"""Operacja zasiłku chorobowego właściciela: liczy zasiłek z odpowiedzi w formularzu i niczego nie zapisuje."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Never

from eliczydlo.moduly.rdzen import usluga_osoby
from eliczydlo.moduly.rdzen.dane_osoby import Rola
from eliczydlo.moduly.zus import usluga_zasilek_chorobowy
from eliczydlo.moduly.zus.dane_zasilek_chorobowy import OdpowiedziZasilku, PrzyczynaZasilku
from eliczydlo.operacje.deklaracja import Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import kwota_tekst
from eliczydlo.silnik.slad import Obliczenie


@dataclass(frozen=True, slots=True)
class PolecenieZasilku:
    osoba_id: int
    od: date
    do: date
    przyczyna: PrzyczynaZasilku
    bez_wyczekiwania: bool
    poprzednie_dni_ubezpieczenia: int
    dni_wykorzystane: int
    zadluzenie: Decimal | None
    poprzednia_podstawa: Decimal | None


_NAZWY_PRZYCZYN = (
    (PrzyczynaZasilku.CHOROBA, "Choroba"),
    (PrzyczynaZasilku.CIAZA, "Ciąża"),
    (PrzyczynaZasilku.GRUZLICA, "Gruźlica"),
    (PrzyczynaZasilku.DAWCA, "Dawca"),
    (PrzyczynaZasilku.WYPADEK_W_DRODZE, "Wypadek w drodze do pracy albo z pracy"),
)


def _wybory_osob(k: Kontekst, dzien: date) -> tuple[tuple[str, str], ...]:
    return tuple(
        (str(o.id), f"{o.imie} {o.nazwisko}") for o in usluga_osoby.osoby(k, None) if o.rola is Rola.WLASCICIEL
    )


def _licz(k: Kontekst, p: PolecenieZasilku) -> Obliczenie:
    odpowiedzi = OdpowiedziZasilku(
        przyczyna=p.przyczyna,
        bez_wyczekiwania=p.bez_wyczekiwania,
        poprzednie_dni_ubezpieczenia=p.poprzednie_dni_ubezpieczenia,
        dni_wykorzystane=p.dni_wykorzystane,
        zadluzenie=p.zadluzenie,
        poprzednia_podstawa=p.poprzednia_podstawa,
    )
    return usluga_zasilek_chorobowy.zasilek_chorobowy_wlasciciela(k, p.osoba_id, p.od, p.do, odpowiedzi)


def _zdanie(o: Obliczenie) -> str:
    return f"Zasiłek chorobowy brutto: {kwota_tekst(o.kwota('zasilek').wartosc)} zł."


type OperacjaZasilku = Operacja[PolecenieZasilku, Obliczenie, Never, Never]

OPERACJE: tuple[OperacjaZasilku, ...] = (
    Operacja(
        klucz="zus.zasilek_chorobowy",
        nazwa="Zasiłek chorobowy właściciela",
        opis=(
            "Liczy zasiłek chorobowy właściciela za okres niezdolności, z prawem od dnia, dniami płatnymi i podstawą. "
            "Niczego nie zapisuje."
        ),
        skutek=Skutek.ODCZYT,
        polecenie=PolecenieZasilku,
        wykonaj=_licz,
        pola=(
            PoleWejscia(nazwa="osoba_id", etykieta="Osoba", wybory=_wybory_osob),
            PoleWejscia(nazwa="od", etykieta="Pierwszy dzień niezdolności", podpowiedz="Dzień powstania prawa, nie wcześniej."),
            PoleWejscia(nazwa="do", etykieta="Ostatni dzień niezdolności"),
            PoleWejscia(nazwa="przyczyna", etykieta="Przyczyna niezdolności", nazwy=_NAZWY_PRZYCZYN),
            PoleWejscia(nazwa="bez_wyczekiwania", etykieta="Bez wyczekiwania, np. absolwent w ciągu 90 dni"),
            PoleWejscia(
                nazwa="poprzednie_dni_ubezpieczenia", etykieta="Dni z innego tytułu ubezpieczenia",
                podpowiedz="Przerwa do 30 dni. Wpisz 0, gdy nie było innego tytułu.",
            ),
            PoleWejscia(
                nazwa="dni_wykorzystane", etykieta="Dni już wykorzystane w okresie zasiłkowym",
                podpowiedz="Wpisz 0, gdy to pierwszy zasiłek w okresie.",
            ),
            PoleWejscia(
                nazwa="zadluzenie", etykieta="Zaległe składki w dniu powstania prawa",
                podpowiedz="Kwota także wtedy, gdy wynosi zero.", nieobowiazkowe=True,
            ),
            PoleWejscia(
                nazwa="poprzednia_podstawa", etykieta="Podstawa z poprzedniego zasiłku",
                podpowiedz="Tylko gdy przerwa była krótsza niż miesiąc.", nieobowiazkowe=True,
            ),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
    ),
)
