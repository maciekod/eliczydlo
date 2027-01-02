"""Operacje diet podróży i kilometrówki pracownika. Bez reguł, SQL i sieci: polecenia przekłada się na usługę."""

from __future__ import annotations

from typing import Never

from eliczydlo.moduly.place import usluga_podroz as usluga
from eliczydlo.moduly.place.dane_podroz import (
    CofnijKilometrowke,
    DaneKilometrowkiPracownika,
    DanePodrozyKrajowej,
    DanePodrozyZagranicznej,
    PolecenieDietyKrajowej,
    PolecenieDietyZagranicznej,
    PolecenieKilometrowki,
    PolecenieZapisuKilometrowki,
    PoliczDieteZagraniczna,
    Posilki,
    RodzajPojazduPracownika,
    WynikDietyZagranicznej,
    WynikKilometrowki,
    ZapiszKilometrowke,
)
from eliczydlo.operacje.deklaracja import Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie

_NAZWY_RODZAJU = (
    (RodzajPojazduPracownika.SAMOCHOD_DO_900, "Samochód do 900 cm³"),
    (RodzajPojazduPracownika.SAMOCHOD_PONAD_900, "Samochód ponad 900 cm³"),
    (RodzajPojazduPracownika.MOTOCYKL, "Motocykl"),
    (RodzajPojazduPracownika.MOTOROWER, "Motorower"),
)


def _posilki(p: PolecenieDietyKrajowej | PolecenieDietyZagranicznej) -> Posilki:
    return Posilki(sniadania=p.sniadania, obiady=p.obiady, kolacje=p.kolacje, calodzienne=p.calodzienne)


def _dane_krajowej(p: PolecenieDietyKrajowej) -> DanePodrozyKrajowej:
    return DanePodrozyKrajowej(wyjazd=p.wyjazd, powrot=p.powrot, posilki=_posilki(p))


def _dane_zagranicznej(p: PolecenieDietyZagranicznej) -> DanePodrozyZagranicznej:
    return DanePodrozyZagranicznej(wyjazd=p.wyjazd, powrot=p.powrot, posilki=_posilki(p))


def _policz_krajowa(k: Kontekst, p: PolecenieDietyKrajowej) -> Obliczenie:
    return usluga.policz_diete_krajowa(k, _dane_krajowej(p))


def _policz_zagraniczna(k: Kontekst, p: PolecenieDietyZagranicznej) -> WynikDietyZagranicznej:
    return usluga.policz_diete_zagraniczna(
        k, PoliczDieteZagraniczna(podroz=_dane_zagranicznej(p), stawka=p.stawka, waluta=p.waluta),
    )


def _miesiac(rok: int, miesiac: int) -> Okres:
    return Okres.miesiac(rok, miesiac)


def _dane_kilometrowki(p: PolecenieKilometrowki | PolecenieZapisuKilometrowki) -> DaneKilometrowkiPracownika:
    return DaneKilometrowkiPracownika(rodzaj=p.rodzaj, kilometry=p.kilometry, stawka_umowna=p.stawka_umowna)


def _policz_kilometrowke(k: Kontekst, p: PolecenieKilometrowki) -> Obliczenie:
    return usluga.kilometrowka(k, _dane_kilometrowki(p), _miesiac(p.rok, p.miesiac).do)


def _zapisz_kilometrowke(k: Kontekst, p: PolecenieZapisuKilometrowki) -> WynikKilometrowki:
    return usluga.zapisz_kilometrowke(
        k,
        ZapiszKilometrowke(
            osoba_id=p.osoba_id,
            miesiac=_miesiac(p.rok, p.miesiac),
            dzien_wyplaty=p.dzien_wyplaty,
            dane=_dane_kilometrowki(p),
            ewidencja_jest=p.ewidencja_jest,
            pola_ust_7=p.pola_ust_7,
            potwierdzono=p.potwierdzono,
        ),
    )


def _cofnij_kilometrowke(k: Kontekst, p: CofnijKilometrowke) -> None:
    usluga.cofnij_kilometrowke(k, p)


def _zdanie_krajowej(o: Obliczenie) -> str:
    return f"Dieta za podróż: {o.kwota('dieta').wartosc} zł."


def _zdanie_zagranicznej(w: WynikDietyZagranicznej) -> str:
    return f"Dieta za podróż: {w.kwota} {w.waluta}."


def _zdanie_kilometrowki(o: Obliczenie) -> str:
    return f"Zwrot za kilometry: {o.kwota('zwrot').wartosc} zł."


def _zdanie_zapisu(w: WynikKilometrowki) -> str:
    if w.uwaga is None:
        return f"Zapisano kilometrówkę, zwrot {w.zwrot} zł."
    return f"Zapisano kilometrówkę, zwrot {w.zwrot} zł. {w.uwaga}"


def _zdanie_cofniecia(_: None) -> str:
    return "Kilometrówka cofnięta."


_POSILKI_POLA = (
    PoleWejscia(nazwa="sniadania", etykieta="Liczba śniadań zapewnionych przez pracodawcę"),
    PoleWejscia(nazwa="obiady", etykieta="Liczba obiadów zapewnionych przez pracodawcę"),
    PoleWejscia(nazwa="kolacje", etykieta="Liczba kolacji zapewnionych przez pracodawcę"),
    PoleWejscia(nazwa="calodzienne", etykieta="Czy pracodawca zapewnił całodzienne wyżywienie"),
)

type OperacjaPodroz = (
    Operacja[PolecenieDietyKrajowej, Obliczenie, Never, Never]
    | Operacja[PolecenieDietyZagranicznej, WynikDietyZagranicznej, Never, Never]
    | Operacja[PolecenieKilometrowki, Obliczenie, Never, Never]
    | Operacja[PolecenieZapisuKilometrowki, WynikKilometrowki, Never, Never]
    | Operacja[CofnijKilometrowke, None, Never, Never]
)

OPERACJE_PODROZY: tuple[OperacjaPodroz, ...] = (
    Operacja(
        klucz="place.policz_diete_krajowa",
        nazwa="Dieta krajowa",
        opis="Dieta za podróż krajową od wyjazdu do powrotu. Nic nie zapisuje.",
        skutek=Skutek.ODCZYT,
        polecenie=PolecenieDietyKrajowej,
        wykonaj=_policz_krajowa,
        pola=(
            PoleWejscia(nazwa="wyjazd", etykieta="Wyjazd, data i godzina"),
            PoleWejscia(nazwa="powrot", etykieta="Powrót, data i godzina"),
            *_POSILKI_POLA,
        ),
        wynik=WynikKarta(zdanie=_zdanie_krajowej),
    ),
    Operacja(
        klucz="place.policz_diete_zagraniczna",
        nazwa="Dieta zagraniczna",
        opis="Dieta za podróż zagraniczną w walucie państwa. Nic nie zapisuje.",
        skutek=Skutek.ODCZYT,
        polecenie=PolecenieDietyZagranicznej,
        wykonaj=_policz_zagraniczna,
        pola=(
            PoleWejscia(nazwa="wyjazd", etykieta="Przekroczenie granicy przy wyjeździe"),
            PoleWejscia(nazwa="powrot", etykieta="Przekroczenie granicy przy powrocie"),
            PoleWejscia(nazwa="stawka", etykieta="Stawka diety państwa w walucie"),
            PoleWejscia(nazwa="waluta", etykieta="Waluta, trzy wielkie litery"),
            *_POSILKI_POLA,
        ),
        wynik=WynikKarta(zdanie=_zdanie_zagranicznej),
    ),
    Operacja(
        klucz="place.policz_kilometrowke",
        nazwa="Kilometrówka",
        opis="Zwrot za przejazd własnym pojazdem w miesiącu. Nic nie zapisuje.",
        skutek=Skutek.ODCZYT,
        polecenie=PolecenieKilometrowki,
        wykonaj=_policz_kilometrowke,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok przejazdów"),
            PoleWejscia(nazwa="miesiac", etykieta="Miesiąc przejazdów"),
            PoleWejscia(nazwa="rodzaj", etykieta="Rodzaj pojazdu", nazwy=_NAZWY_RODZAJU),
            PoleWejscia(nazwa="kilometry", etykieta="Przejechane kilometry w miesiącu"),
            PoleWejscia(
                nazwa="stawka_umowna",
                etykieta="Stawka umowna za km, puste znaczy najwyższa z rozporządzenia",
                nieobowiazkowe=True,
            ),
        ),
        wynik=WynikKarta(zdanie=_zdanie_kilometrowki),
    ),
    Operacja(
        klucz="place.kilometrowka_zapisz",
        nazwa="Zapisz kilometrówkę",
        opis="Zapisuje zwrot za kilometry i księguje go w KPiR, gdy ewidencja przebiegu jest pełna.",
        skutek=Skutek.ZAPIS,
        polecenie=PolecenieZapisuKilometrowki,
        wykonaj=_zapisz_kilometrowke,
        pola=(
            PoleWejscia(nazwa="osoba_id", etykieta="Numer osoby"),
            PoleWejscia(nazwa="rok", etykieta="Rok przejazdów"),
            PoleWejscia(nazwa="miesiac", etykieta="Miesiąc przejazdów"),
            PoleWejscia(nazwa="dzien_wyplaty", etykieta="Dzień wypłaty zwrotu"),
            PoleWejscia(nazwa="rodzaj", etykieta="Rodzaj pojazdu", nazwy=_NAZWY_RODZAJU),
            PoleWejscia(nazwa="kilometry", etykieta="Przejechane kilometry w miesiącu"),
            PoleWejscia(
                nazwa="stawka_umowna",
                etykieta="Stawka umowna za km, puste znaczy najwyższa z rozporządzenia",
                nieobowiazkowe=True,
            ),
            PoleWejscia(nazwa="ewidencja_jest", etykieta="Czy pracownik prowadzi ewidencję przebiegu"),
            PoleWejscia(nazwa="pola_ust_7", etykieta="Czy ewidencja ma dane z art. 23 ust. 7"),
            PoleWejscia(
                nazwa="potwierdzono",
                etykieta="Dzień potwierdzenia ewidencji przez pracownika",
                nieobowiazkowe=True,
            ),
        ),
        wynik=WynikKarta(zdanie=_zdanie_zapisu),
        cofniecie="Cofnij ją, jeśli chcesz ją poprawić.",
        dzien=lambda p: p.dzien_wyplaty,
    ),
    Operacja(
        klucz="place.kilometrowka_cofnij",
        nazwa="Cofnij kilometrówkę",
        opis="Cofa zapisaną kilometrówkę i storno jej wpisu w KPiR. Zapis można powtórzyć.",
        skutek=Skutek.ZAPIS,
        polecenie=CofnijKilometrowke,
        wykonaj=_cofnij_kilometrowke,
        pola=(
            PoleWejscia(nazwa="obliczenie_id", etykieta="Numer zapisanej kilometrówki"),
            PoleWejscia(nazwa="powod", etykieta="Powód cofnięcia"),
        ),
        wynik=WynikKarta(zdanie=_zdanie_cofniecia),
    ),
)
