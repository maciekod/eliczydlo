"""Operacje remanentu likwidacyjnego VAT: rozliczenie z potwierdzeniem podglądu. Żadnych reguł ani SQL."""

from __future__ import annotations

from eliczydlo.moduly.vat import usluga_remanent as usluga
from eliczydlo.moduly.vat.dane_remanent import (
    PodgladRemanentu,
    PowodSpisu,
    RozliczonyRemanent,
    RozliczRemanent,
    StawkaTowaru,
)
from eliczydlo.operacje.deklaracja import KolumnaWyniku, KrokPotwierdzenia, Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import Jednostka, wartosc_tekst

_NAZWY_POWODU = (
    (PowodSpisu.ZAPRZESTANIE, "Zaprzestanie działalności"),
    (PowodSpisu.ROZWIAZANIE_SPOLKI, "Rozwiązanie spółki cywilnej"),
    (PowodSpisu.BEZCZYNNOSC, "Bezczynność co najmniej 10 miesięcy"),
)

_NAZWY_STAWEK = (
    (StawkaTowaru.PODSTAWOWA, "23 %"),
    (StawkaTowaru.OBNIZONA, "8 %"),
    (StawkaTowaru.OBNIZONA_DRUGA, "5 %"),
)

_POLA_STAWKI = (
    PoleWejscia(nazwa="pozycja_id", etykieta="Numer pozycji ze spisu"),
    PoleWejscia(nazwa="nazwa", etykieta="Nazwa towaru"),
    PoleWejscia(nazwa="stawka", etykieta="Stawka VAT towaru", nazwy=_NAZWY_STAWEK, nieobowiazkowe=True),
    PoleWejscia(nazwa="bylo_odliczenie", etykieta="Od towaru przysługiwało odliczenie VAT"),
    PoleWejscia(nazwa="wartosc_na_dzien_spisu", etykieta="Wartość na dzień spisu"),
)

_POLA = (
    PoleWejscia(nazwa="spis_id", etykieta="Spis z natury z KPiR", nieobowiazkowe=True),
    PoleWejscia(nazwa="powod", etykieta="Powód rozliczenia", nazwy=_NAZWY_POWODU),
    PoleWejscia(nazwa="dzien", etykieta="Dzień zaprzestania, rozwiązania albo badania"),
    PoleWejscia(nazwa="wniosek_ceidg", etykieta="Złożono wniosek o wykreślenie w CEIDG", nieobowiazkowe=True),
    PoleWejscia(nazwa="ostatnia_czynnosc", etykieta="Dzień ostatniej sprzedaży opodatkowanej", nieobowiazkowe=True),
    PoleWejscia(nazwa="stawki", etykieta="Towary ze spisu", pozycje=_POLA_STAWKI),
)


def _podglad(k: Kontekst, p: RozliczRemanent) -> PodgladRemanentu:
    return usluga.podglad_rozlicz_remanent(k, p)


def _pytanie(p: PodgladRemanentu) -> str:
    return f"Zapisać VAT od remanentu? Zastąpi wpisów: {len(p.stornowane)}."


_POTWIERDZENIE = KrokPotwierdzenia(
    podglad=_podglad,
    pytanie=_pytanie,
    dane=(
        KolumnaWyniku(nazwa="podstawa", naglowek="Wartość towarów do opodatkowania"),
        KolumnaWyniku(nazwa="podatek", naglowek="VAT od remanentu"),
        KolumnaWyniku(nazwa="dzien_opodatkowania", naglowek="Dzień opodatkowania"),
        KolumnaWyniku(nazwa="miejsce", naglowek="Gdzie wykazać podatek"),
    ),
    przycisk="Zapisz VAT od remanentu",
)


def _rozlicz(k: Kontekst, p: RozliczRemanent) -> RozliczonyRemanent:
    return usluga.rozlicz_remanent(k, p)


def _zdanie(w: RozliczonyRemanent) -> str:
    podatek = w.obliczenie.kwota("podatek").wartosc
    return f"Zapisano rozliczenie remanentu, VAT {wartosc_tekst(podatek, Jednostka.ZL)}."


OPERACJE = (
    Operacja(
        klucz="vat.remanent_likwidacyjny_rozlicz",
        nazwa="Rozlicz remanent likwidacyjny",
        opis=(
            "Liczy VAT od towarów ze spisu z natury przy zaprzestaniu, rozwiązaniu spółki albo bezczynności "
            "i zapisuje go w ewidencji VAT."
        ),
        skutek=Skutek.ZAPIS,
        polecenie=RozliczRemanent,
        wykonaj=_rozlicz,
        pola=_POLA,
        wynik=WynikKarta(zdanie=_zdanie),
        potwierdzenie=_POTWIERDZENIE,
        cofniecie="Rozlicz remanent ponownie; poprzedni wpis zostanie wystornowany.",
    ),
)
