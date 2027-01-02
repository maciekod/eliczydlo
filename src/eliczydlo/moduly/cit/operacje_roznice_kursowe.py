"""Operacje różnic kursowych CIT: ujęcie różnicy, metoda, przejście i odczyt metody na dzień.

Żadnych reguł i SQL: to robi usługa. Nazwy wszystkich członków enumów są tu, bo rejestr tego wymaga.
"""

from __future__ import annotations

from typing import Never

from eliczydlo.moduly.cit import usluga_roznice_kursowe as usluga
from eliczydlo.moduly.cit.dane_roznice import ZapisanaRoznica, ZrodloPrzychodow
from eliczydlo.moduly.cit.dane_roznice_kursowe import (
    DaneWyboruMetody,
    MetodaNaDzien,
    MetodaRoznic,
    PokazMetode,
    PrzejscieMetody,
    UjmijRozniceKursowa,
    ZdarzenieKursowe,
    ZrodloKursu,
)
from eliczydlo.operacje.deklaracja import (
    Operacja,
    PoleWejscia,
    Skutek,
    WynikKarta,
)

_NAZWY_ZDARZENIA = (
    (ZdarzenieKursowe.PRZYCHOD_NALEZNY, "Przychód należny"),
    (ZdarzenieKursowe.KOSZT, "Koszt"),
    (ZdarzenieKursowe.SRODKI_WLASNE, "Środki własne"),
    (ZdarzenieKursowe.POZYCZKA_UDZIELONA, "Pożyczka udzielona"),
    (ZdarzenieKursowe.POZYCZKA_OTRZYMANA, "Pożyczka otrzymana"),
)
_NAZWY_ZRODLA_KURSU = (
    (ZrodloKursu.FAKTYCZNY, "Kurs faktycznie zastosowany"),
    (ZrodloKursu.SREDNI_NBP, "Kurs średni NBP"),
)
_NAZWY_METODY = (
    (MetodaRoznic.PODATKOWA, "Podatkowa"),
    (MetodaRoznic.RACHUNKOWA, "Rachunkowa"),
)
_NAZWY_ZRODLA = (
    (ZrodloPrzychodow.INNE, "Inne źródła"),
    (ZrodloPrzychodow.KAPITALOWE, "Zyski kapitałowe"),
)

_COFNIECIE_UJECIA = "Ujęcie zostaje w dzienniku, a jego różnice można cofnąć na liście różnic."
_COFNIECIE_METODY = "Wybór metody zostaje w historii oświadczeń. Cofnij oświadczenie, żeby wrócić do poprzedniej metody."
_COFNIECIE_PRZEJSCIA = "Przejście zostaje na liście różnic. Cofnij poszczególne różnice, gdy były błędne."


def _zdanie_ujecia(wynik: tuple[ZapisanaRoznica, ...]) -> str:
    if not wynik:
        return "Nie zapisano różnicy, bo obie kwoty wychodzą zero."
    return " ".join(
        f"Zapisano różnicę z {w.data_ujecia:%d.%m.%Y} na {w.kwota} zł." for w in wynik
    )


def _zdanie_metody(wynik: int) -> str:
    return f"Zapisano wybór metody różnic kursowych (numer oświadczenia {wynik})."


def _zdanie_przejscia(wynik: tuple[ZapisanaRoznica, ...]) -> str:
    if not wynik:
        return "Nie zapisano przejścia, bo naliczone różnice wychodzą zero."
    return " ".join(
        f"Zapisano przejście z {w.data_ujecia:%d.%m.%Y} na {w.kwota} zł." for w in wynik
    )


def _zdanie_odczytu(wynik: MetodaNaDzien) -> str:
    return f"Na {wynik.dzien:%d.%m.%Y} obowiązuje metoda: {wynik.metoda.value}."


# Bez jawnego typu mypy nie wnioskuje typu operacji, której R albo P zostaje Never.
type OperacjaRoznicaKursowa = (
    Operacja[UjmijRozniceKursowa, tuple[ZapisanaRoznica, ...], Never, Never]
    | Operacja[DaneWyboruMetody, int, Never, Never]
    | Operacja[PrzejscieMetody, tuple[ZapisanaRoznica, ...], Never, Never]
    | Operacja[PokazMetode, MetodaNaDzien, Never, Never]
)

OPERACJE_ROZNICE_KURSOWE: tuple[OperacjaRoznicaKursowa, ...] = (
    Operacja(
        klucz="cit.roznica_kursowa_ujmij",
        nazwa="Ujmij zrealizowaną różnicę kursową",
        opis="Różnica z kursów zrealizowanych. Kurs średni NBP bierze się z dnia wskazanego przez termin",
        skutek=Skutek.ZAPIS,
        polecenie=UjmijRozniceKursowa,
        wykonaj=usluga.ujmij_roznice_kursowa,
        pola=(
            PoleWejscia(nazwa="zdarzenie", etykieta="Zdarzenie", nazwy=_NAZWY_ZDARZENIA),
            PoleWejscia(nazwa="waluta", etykieta="Waluta, kod ISO"),
            PoleWejscia(nazwa="kwota_wal", etykieta="Kwota w walucie"),
            PoleWejscia(nazwa="dzien_poczatku", etykieta="Dzień zdarzenia"),
            PoleWejscia(
                nazwa="kurs_poczatkowy",
                etykieta="Kurs faktyczny na dzień zdarzenia, puste znaczy kurs średni",
                nieobowiazkowe=True,
            ),
            PoleWejscia(nazwa="dzien_konca", etykieta="Dzień końca"),
            PoleWejscia(
                nazwa="kurs_koncowy",
                etykieta="Kurs faktyczny na dzień końca",
                nieobowiazkowe=True,
            ),
            PoleWejscia(nazwa="zrodlo_koncowego", etykieta="Kurs na dzień końca", nazwy=_NAZWY_ZRODLA_KURSU),
            PoleWejscia(nazwa="zrodlo", etykieta="Źródło przychodów", nazwy=_NAZWY_ZRODLA),
            PoleWejscia(
                nazwa="zaksiegowana_dodatnia",
                etykieta="Dodatnia różnica już ujęta w księgach, w złotych z groszami",
            ),
            PoleWejscia(
                nazwa="zaksiegowana_ujemna",
                etykieta="Ujemna różnica już ujęta w księgach, w złotych z groszami",
            ),
            PoleWejscia(nazwa="dekret_id", etykieta="Numer dekretu", nieobowiazkowe=True),
            PoleWejscia(nazwa="opis", etykieta="Opis"),
        ),
        wynik=WynikKarta(zdanie=_zdanie_ujecia),
        cofniecie=_COFNIECIE_UJECIA,
    ),
    Operacja(
        klucz="cit.metoda_kursowa_zapisz",
        nazwa="Wybierz albo zmień metodę różnic kursowych",
        opis="Metoda rachunkowa wymaga badania sprawozdań. Rezygnacja zamyka okno na dzień przed wskazanym rokiem",
        skutek=Skutek.ZAPIS,
        polecenie=DaneWyboruMetody,
        wykonaj=usluga.zapisz_metode,
        pola=(
            PoleWejscia(nazwa="metoda", etykieta="Metoda", nazwy=_NAZWY_METODY),
            PoleWejscia(nazwa="badane_sprawozdania", etykieta="Sprawozdania badane przez firmę audytorską"),
            PoleWejscia(nazwa="poczatek_stosowania", etykieta="Początek stosowania"),
            PoleWejscia(
                nazwa="poczatek_roku_rezygnacji",
                etykieta="Rok rezygnacji z metody rachunkowej",
                nieobowiazkowe=True,
            ),
        ),
        wynik=WynikKarta(zdanie=_zdanie_metody),
        cofniecie=_COFNIECIE_METODY,
    ),
    Operacja(
        klucz="cit.roznice_kursowe_przejscie",
        nazwa="Przejście na metodę podatkową",
        opis="Naliczone różnice z ksiąg na ostatni dzień roku wchodzą do przychodów i kosztów spoza ksiąg",
        skutek=Skutek.ZAPIS,
        polecenie=PrzejscieMetody,
        wykonaj=usluga.zapisz_przejscie,
        pola=(
            PoleWejscia(nazwa="rok_koniec", etykieta="Ostatni dzień roku"),
            PoleWejscia(nazwa="dodatnie", etykieta="Naliczona dodatnia różnica, w złotych z groszami"),
            PoleWejscia(nazwa="ujemne", etykieta="Naliczona ujemna różnica, w złotych z groszami"),
            PoleWejscia(nazwa="zrodlo", etykieta="Źródło przychodów", nazwy=_NAZWY_ZRODLA),
        ),
        wynik=WynikKarta(zdanie=_zdanie_przejscia),
        cofniecie=_COFNIECIE_PRZEJSCIA,
    ),
    Operacja(
        klucz="cit.metoda_kursowa",
        nazwa="Metoda różnic kursowych na dzień",
        opis="Która metoda obowiązuje na wskazany dzień. Bez wyboru obowiązuje podatkowa",
        skutek=Skutek.ODCZYT,
        polecenie=PokazMetode,
        wykonaj=usluga.pokaz_metode,
        pola=(PoleWejscia(nazwa="dzien", etykieta="Dzień"),),
        wynik=WynikKarta(zdanie=_zdanie_odczytu),
    ),
)
