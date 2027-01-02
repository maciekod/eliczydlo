"""Usługa korekty przychodu i kosztu: koniec ostatniego okresu, cechy, okres sumy i reguły. Nic nie zapisuje.

Sumę przychodów i kosztów liczy się przed wpisem korekty, bo korekta nie może sama siebie zmienić.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from eliczydlo.moduly.kpir import usluga_dochod as kpir
from eliczydlo.moduly.ksiegi import usluga_podatek as ksiegi
from eliczydlo.moduly.pit.dane_korekta import DaneKorektyKosztu, DaneKorektyPrzychodu, PytanieKorekty
from eliczydlo.moduly.pit.reguly_korekta import WYBOR_KOREKTA_KOSZTU, WYBOR_KOREKTA_PRZYCHODU
from eliczydlo.moduly.rdzen.dane_firma import TrybZaliczekPit
from eliczydlo.moduly.rdzen.usluga import dzien_zaprzestania
from eliczydlo.moduly.rdzen.usluga_firma import tryb_zaliczek
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie


def korekta_przychodu(k: Kontekst, p: PytanieKorekty, na_dzien: date) -> Obliczenie:
    koniec = koniec_ostatniego_okresu(k, p.data_pierwotna, na_dzien)
    cechy = _cechy(k, p.data_pierwotna, koniec, na_dzien)
    przychod, _ = _sumy(k, cechy, koniec or na_dzien)
    dane = DaneKorektyPrzychodu(
        zmiana=p.zmiana,
        przyczyna=p.przyczyna,
        data_pierwotna=p.data_pierwotna,
        przychody_okresu=przychod,
        przedawnione=p.przedawnione,
        ceny_transferowe=p.ceny_transferowe,
        koniec_ostatniego_okresu=koniec,
    )
    return policz(WYBOR_KOREKTA_PRZYCHODU, dane, cechy=cechy, na_dzien=na_dzien, przepisy=k.przepisy)


def korekta_kosztu(k: Kontekst, p: PytanieKorekty, na_dzien: date) -> Obliczenie:
    koniec = koniec_ostatniego_okresu(k, p.data_pierwotna, na_dzien)
    cechy = _cechy(k, p.data_pierwotna, koniec, na_dzien)
    _, koszty = _sumy(k, cechy, koniec or na_dzien)
    dane = DaneKorektyKosztu(
        zmiana=p.zmiana,
        przyczyna=p.przyczyna,
        data_pierwotna=p.data_pierwotna,
        koszty_okresu=koszty,
        przedawnione=p.przedawnione,
        ceny_transferowe=p.ceny_transferowe,
        koniec_ostatniego_okresu=koniec,
    )
    return policz(WYBOR_KOREKTA_KOSZTU, dane, cechy=cechy, na_dzien=na_dzien, przepisy=k.przepisy)


def koniec_ostatniego_okresu(k: Kontekst, data_pierwotna: date, na_dzien: date) -> date | None:
    """Ostatni dzień przed zmianą na ryczałt albo zaprzestaniem działalności, jeśli leży przed korektą.

    Dla zdarzenia w okresie ryczałtu wynik to None, bo wtedy sprawę przejmuje ewidencja ryczałtu.
    """
    if k.firma.na_dzien(data_pierwotna).ksiega is Ksiega.EWIDENCJA_RYCZALTU:
        return None
    kandydaci: list[date] = []
    # Pierwszy okres ryczałtu po zdarzeniu, który zaczyna się przed korektą, wyznacza granicę.
    for okres in sorted(k.firma.okresy, key=lambda o: o.okno.od):
        if okres.cechy.ksiega is Ksiega.EWIDENCJA_RYCZALTU and data_pierwotna < okres.okno.od <= na_dzien:
            kandydaci.append(okres.okno.od - timedelta(days=1))
            break
    zaprzestanie = dzien_zaprzestania(k)
    if zaprzestanie is not None and zaprzestanie < na_dzien:
        kandydaci.append(zaprzestanie)
    return min(kandydaci, default=None)


def _cechy(k: Kontekst, data_pierwotna: date, koniec: date | None, na_dzien: date) -> Cechy:
    # Zdarzenie w okresie ryczałtu decyduje o regule tym dniem, a inne korekty biorą cechy z dnia końca okresu.
    pierwotne = k.firma.na_dzien(data_pierwotna)
    if pierwotne.ksiega is Ksiega.EWIDENCJA_RYCZALTU:
        return pierwotne
    return k.firma.na_dzien(koniec or na_dzien)


def _sumy(k: Kontekst, cechy: Cechy, dzien: date) -> tuple[Decimal, Decimal]:
    """Przychód i koszt okresu przed korektą, nie mniej niż zero. Ryczałt nie ma sum, bo jego reguła odmawia."""
    if cechy.ksiega is Ksiega.EWIDENCJA_RYCZALTU:
        return Decimal(0), Decimal(0)
    okres = _okres_sumy(k, dzien, cechy)
    if cechy.ksiega is Ksiega.KPIR:
        wynik = kpir.przychody_i_koszty(k, okres)
    else:
        wynik = ksiegi.przychody_i_koszty(k, okres)
    return max(wynik.przychod, Decimal(0)), max(wynik.koszty, Decimal(0))


def _okres_sumy(k: Kontekst, dzien: date, cechy: Cechy) -> Okres:
    # Zaliczki kwartalne liczą się z kwartału, a spółka cywilna i tryb uproszczony z miesiąca.
    if cechy.forma is Forma.SPOLKA_CYWILNA:
        return Okres.miesiac(dzien.year, dzien.month)
    if tryb_zaliczek(k, dzien) is TrybZaliczekPit.KWARTALNE:
        return Okres.kwartal(dzien.year, (dzien.month - 1) // 3 + 1)
    return Okres.miesiac(dzien.year, dzien.month)
