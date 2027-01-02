"""Operacje PFRON: wpłata za miesiąc z odpowiedzi w formularzu i zapis odpowiedzi miesiąca. Bez reguł i SQL."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Never

from eliczydlo.moduly.place.dane_pfron import PoliczPfron, WynikPfron
from eliczydlo.moduly.place.usluga_pfron import wplata_pfron_za, zapisz_odpowiedzi_pfron
from eliczydlo.operacje.deklaracja import Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import kwota_tekst
from eliczydlo.silnik.okres import Okres


@dataclass(frozen=True, slots=True)
class FormaPfron:
    rok: int
    miesiac: int
    wylaczone_etaty: Decimal
    wylaczone_z_orzeczeniem: Decimal
    upadlosc: bool
    certyfikat: bool


def _polecenie(f: FormaPfron) -> PoliczPfron:
    return PoliczPfron(
        miesiac=Okres.miesiac(f.rok, f.miesiac),
        wylaczone_etaty=f.wylaczone_etaty,
        wylaczone_z_orzeczeniem=f.wylaczone_z_orzeczeniem,
        upadlosc=f.upadlosc,
        certyfikat=f.certyfikat,
    )


def _policz(k: Kontekst, f: FormaPfron) -> WynikPfron:
    return wplata_pfron_za(k, _polecenie(f))


def _zapisz(k: Kontekst, f: FormaPfron) -> Okres:
    return zapisz_odpowiedzi_pfron(k, _polecenie(f))


def _zdanie_odczytu(w: WynikPfron) -> str:
    return f"Wpłata na PFRON za ten miesiąc: {kwota_tekst(w.obliczenie.kwota('wplata').wartosc)} zł."


def _zdanie_zapisu(miesiac: Okres) -> str:
    return f"Zapisano odpowiedzi do wpłaty na PFRON za {miesiac.od:%m.%Y}."


_POLA: tuple[PoleWejscia, ...] = (
    PoleWejscia(nazwa="rok", etykieta="Rok"),
    PoleWejscia(nazwa="miesiac", etykieta="Miesiąc"),
    PoleWejscia(nazwa="wylaczone_etaty", etykieta="Etaty odliczone od wpłaty"),
    PoleWejscia(nazwa="wylaczone_z_orzeczeniem", etykieta="Etaty z orzeczeniem odliczone od wpłaty"),
    PoleWejscia(nazwa="upadlosc", etykieta="Ogłoszona upadłość"),
    PoleWejscia(nazwa="certyfikat", etykieta="Certyfikat dostępności"),
)

type OperacjaPfron = Operacja[FormaPfron, WynikPfron, Never, Never] | Operacja[FormaPfron, Okres, Never, Never]

OPERACJE_PFRON: tuple[OperacjaPfron, ...] = (
    Operacja(
        klucz="place.pfron",
        nazwa="Wpłata na PFRON za miesiąc",
        opis="Liczy wpłatę na PFRON za miesiąc z podanych odpowiedzi. Nic nie wysyła.",
        skutek=Skutek.ODCZYT,
        polecenie=FormaPfron,
        wykonaj=_policz,
        pola=_POLA,
        wynik=WynikKarta(zdanie=_zdanie_odczytu),
    ),
    Operacja(
        klucz="place.pfron_zapisz",
        nazwa="Odpowiedzi do wpłaty na PFRON",
        opis="Zapisuje, ile etatów odliczyć za miesiąc i czy zwalnia upadłość albo certyfikat. Nic nie wysyła.",
        skutek=Skutek.ZAPIS,
        polecenie=FormaPfron,
        wykonaj=_zapisz,
        pola=_POLA,
        wynik=WynikKarta(zdanie=_zdanie_zapisu),
        cofniecie="Zapisz odpowiedzi jeszcze raz.",
    ),
)
