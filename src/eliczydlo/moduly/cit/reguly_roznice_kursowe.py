"""Reguły różnic kursowych CIT: różnica zrealizowana, wybór metody i korekta wyceny walut (art. 9b i 15a).

Kurs średni NBP i kurs faktyczny przychodzą do reguł jako liczby. Dzień kursu średniego wskazuje `cit.kurs_dzien`,
a pobiera go usługa, bo reguła nie czyta bazy.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import assert_never

from eliczydlo.moduly.cit.dane_roznice_kursowe import (
    DaneKorektyWyceny,
    DaneRoznicyKursowej,
    DaneWyboruMetody,
    MetodaRoznic,
    ZdarzenieKursowe,
    ZrodloKursu,
)
from eliczydlo.moduly.cit.podstawy import (
    BRAK_FORMA,
    BRAK_RYCZALT,
    CIT_9B_1_1,
    CIT_9B_1_2,
    CIT_9B_2,
    CIT_9B_3,
    CIT_15A_1,
    CIT_15A_2,
    CIT_15A_3,
    CIT_15A_5,
    CIT_15A_6,
)
from eliczydlo.silnik.firma import Forma, Opodatkowanie
from eliczydlo.silnik.kwoty import Jednostka, Zaokraglenie
from eliczydlo.silnik.odmowa import Odmowa, Podstawa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Relacja, Rachunek
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Gdy, Wiersz, Wybor

# Wybór obowiązuje od 17.01.2025 (decyzja zapisana w opisie kroku N09-3-7).
OD = date(2025, 1, 17)

_ZAOKRAGLENIE_GROSZY = Zaokraglenie.GROSZ_OD_POLOWY
_PRZEPISY_ROZNICY: tuple[Podstawa, ...] = (CIT_15A_1, CIT_15A_2, CIT_15A_3, CIT_15A_6)
_PRZEPISY_METODY: tuple[Podstawa, ...] = (CIT_9B_1_2, CIT_9B_3)
_PRZEPISY_KOREKTY: tuple[Podstawa, ...] = (CIT_9B_1_1, CIT_9B_2)

# `cit.kurs_bez_badania` i `cit.kurs_metoda_za_wczesnie` z opisu kroku. Kody `cit.kurs_waluta_pln`, `cit.kurs_kwota`
# i `cit.kurs_zla_wartosc` nie mają w opisie odpowiednika i są dopisane jawnie.
KODY_ODMOW: tuple[str, ...] = (
    "cit.kurs_bez_badania",
    "cit.kurs_metoda_za_wczesnie",
    "cit.kurs_waluta_pln",
    "cit.kurs_kwota",
    "cit.kurs_zla_wartosc",
)


def _sprawdz_roznice(d: DaneRoznicyKursowej) -> None:
    if d.waluta == "PLN":
        raise Odmowa(
            "cit.kurs_waluta_pln",
            "Przy złotych nie ma różnic kursowych.",
            "Nie licz różnicy dla tej pozycji.",
            pole="waluta",
            przepisy=_PRZEPISY_ROZNICY,
        )
    if d.kwota_wal <= 0:
        raise Odmowa(
            "cit.kurs_kwota",
            "Kwota w walucie musi być większa od zera.",
            "Popraw kwotę.",
            pole="kwota_wal",
            przepisy=_PRZEPISY_ROZNICY,
        )
    for pole, kurs in (("kurs_poczatkowy", d.kurs_poczatkowy), ("kurs_koncowy", d.kurs_koncowy)):
        if kurs <= 0:
            raise Odmowa(
                "cit.kurs_zla_wartosc",
                "Kurs musi być większy od zera.",
                "Popraw kurs.",
                pole=pole,
                przepisy=_PRZEPISY_ROZNICY,
            )


def _wzrost_dodatni(zdarzenie: ZdarzenieKursowe) -> bool:
    # Art. 15a ust. 2 i 3: przychód należny, środki własne i pożyczka udzielona rosną na plus, a koszt i pożyczka
    # otrzymana rosną na minus. Wzrost wartości zobowiązania to więc koszt, a spadek to przychód.
    match zdarzenie:
        case ZdarzenieKursowe.PRZYCHOD_NALEZNY | ZdarzenieKursowe.SRODKI_WLASNE | ZdarzenieKursowe.POZYCZKA_UDZIELONA:
            return True
        case ZdarzenieKursowe.KOSZT | ZdarzenieKursowe.POZYCZKA_OTRZYMANA:
            return False
        case _:
            assert_never(zdarzenie)


def roznica_kursowa(r: Rachunek, d: DaneRoznicyKursowej) -> Obliczenie:
    _sprawdz_roznice(d)
    kwota_waluta = r.dana("kwota_waluta", "Kwota w walucie", d.kwota_wal, Jednostka.WALUTA)
    kurs_poczatkowy = r.dana("kurs_poczatkowy", "Kurs początkowy", d.kurs_poczatkowy, Jednostka.ZL_ZA_WALUTE)
    kurs_koncowy = r.dana("kurs_koncowy", "Kurs na dzień końca", d.kurs_koncowy, Jednostka.ZL_ZA_WALUTE)
    # Każda wartość zaokrągla się do grosza osobno, żeby różnica była różnicą dwóch wartości z bazy.
    surowa_poczatkowa = r.przelicz(
        "wartosc_poczatkowa_surowa", "Wartość początkowa przed zaokrągleniem", kwota_waluta, kurs_poczatkowy,
        _PRZEPISY_ROZNICY,
    )
    surowa_koncowa = r.przelicz(
        "wartosc_koncowa_surowa", "Wartość na dzień końca przed zaokrągleniem", kwota_waluta, kurs_koncowy,
        _PRZEPISY_ROZNICY,
    )
    poczatkowa = r.zaokraglij("wartosc_poczatkowa", "Wartość początkowa", surowa_poczatkowa, _ZAOKRAGLENIE_GROSZY, ())
    koncowa = r.zaokraglij("wartosc_koncowa", "Wartość na dzień końca", surowa_koncowa, _ZAOKRAGLENIE_GROSZY, ())
    wzrost = r.porownaj(
        "wzrost", "Wartość na koniec jest wyższa od wartości na początku",
        koncowa, Relacja.WIEKSZE, poczatkowa, _PRZEPISY_ROZNICY,
    )
    # Znak różnicy zależy od kierunku zdarzenia: dodatnia różnica to przychód, ujemna to koszt.
    dodatnia = wzrost if _wzrost_dodatni(d.zdarzenie) else not wzrost
    wyzsza = koncowa if wzrost else poczatkowa
    nizsza = poczatkowa if wzrost else koncowa
    if dodatnia:
        przychod = r.roznica("przychod", "Przychód z różnicy kursowej", wyzsza, nizsza, przepisy=_PRZEPISY_ROZNICY)
        koszt = r.zero("koszt", "Koszt z różnicy kursowej", "Różnica daje przychód.", _PRZEPISY_ROZNICY)
    else:
        przychod = r.zero("przychod", "Przychód z różnicy kursowej", "Różnica daje koszt.", _PRZEPISY_ROZNICY)
        koszt = r.roznica("koszt", "Koszt z różnicy kursowej", wyzsza, nizsza, przepisy=_PRZEPISY_ROZNICY)
    # Odchylenie kursu faktycznego od średniego ponad próg tylko ustala, że trzeba wyjaśnić: organ może wezwać.
    if d.zrodlo_koncowego is ZrodloKursu.FAKTYCZNY:
        sredni = r.dana("kurs_sredni_konca", "Kurs średni NBP na dzień końca", d.kurs_sredni_konca, Jednostka.ZL_ZA_WALUTE)
        prog = r.przepis("cit.kurs_odchylenie", d.dzien_konca, jako="cit.kurs_odchylenie_progu")
        odchylenie = r.iloczyn("odchylenie", "Dopuszczalne odchylenie", sredni, prog, przepisy=(CIT_15A_5,))
        gorna = r.suma(
            "gorna", "Górna granica", sredni, odchylenie, przepisy=(CIT_15A_5,), jednostka=Jednostka.ZL_ZA_WALUTE
        )
        dolna = r.roznica("dolna", "Dolna granica", sredni, odchylenie, przepisy=(CIT_15A_5,))
        wysoko = r.porownaj(
            "wysoko", "Kurs powyżej średniego o więcej niż próg", kurs_koncowy, Relacja.WIEKSZE, gorna, (CIT_15A_5,)
        )
        nisko = r.porownaj(
            "nisko", "Kurs poniżej średniego o więcej niż próg", kurs_koncowy, Relacja.MNIEJSZE, dolna, (CIT_15A_5,)
        )
        r.ustal(
            "do_wyjasnienia",
            "Kurs do wyjaśnienia",
            wysoko or nisko,
            "Kurs faktyczny odchyla się od średniego o więcej niż 5 %. Kwoty to nie zmienia, organ może wezwać.",
            (CIT_15A_5,),
        )
    return r.wynik(przychod, koszt)


def metoda_roznic(r: Rachunek, d: DaneWyboruMetody) -> Obliczenie:
    # Metoda rachunkowa wymaga badania sprawozdań. Rezygnacja z niej jest możliwa dopiero po trzech latach podatkowych.
    if d.metoda is MetodaRoznic.RACHUNKOWA and not d.badane_sprawozdania:
        raise Odmowa(
            "cit.kurs_bez_badania",
            "Metoda rachunkowa wymaga badania sprawozdań przez firmę audytorską.",
            "Wybierz metodę podatkową albo potwierdź badanie.",
            pole="badane_sprawozdania",
            przepisy=_PRZEPISY_METODY,
        )
    if d.poczatek_roku_rezygnacji is not None:
        lata = r.przepis("cit.kurs_metoda_lata", d.poczatek_stosowania, jako="cit.kurs_metoda_lata_rezygnacji")
        # Trzy lata liczone od początku stosowania: rezygnacja od roku, który wypada przed ich upływem, jest odmową.
        if d.poczatek_stosowania.year + int(lata.wartosc) > d.poczatek_roku_rezygnacji.year:
            raise Odmowa(
                "cit.kurs_metoda_za_wczesnie",
                "Metodę rachunkową stosuje się co najmniej trzy lata podatkowe.",
                "Wybierz późniejszy rok.",
                pole="poczatek_roku_rezygnacji",
                przepisy=_PRZEPISY_METODY,
            )
    r.ustal(
        "metoda",
        "Wybrana metoda różnic kursowych",
        d.metoda.value,
        "Metoda ustalania różnic kursowych od roku wyboru.",
        _PRZEPISY_METODY,
    )
    # Zgłoszenie w zeznaniu dotyczy tylko wyboru metody rachunkowej, w roku wyboru i w ostatnim roku stosowania.
    r.ustal(
        "zglosic_w_zeznaniu",
        "Zgłosić wybór w zeznaniu",
        d.metoda is MetodaRoznic.RACHUNKOWA,
        "Wybór metody rachunkowej zgłasza się w zeznaniu w roku wyboru i w ostatnim roku stosowania.",
        _PRZEPISY_METODY,
    )
    return r.wynik()


def korekta_wyceny(r: Rachunek, d: DaneKorektyWyceny) -> Obliczenie:
    # Metoda rachunkowa uznaje wycenę za podatkową (art. 9b ust. 2), więc korekta wynosi zero.
    if d.metoda is MetodaRoznic.RACHUNKOWA:
        return r.wynik(
            r.zero("przychody_inne", "Korekta przychodów", "Metoda rachunkowa nie koryguje wyceny.", _PRZEPISY_KOREKTY),
            r.zero("koszty_inne", "Korekta kosztów", "Metoda rachunkowa nie koryguje wyceny.", _PRZEPISY_KOREKTY),
        )
    # Metoda podatkowa odejmuje wycenę razem z jej odwróceniem, więc wycena w roku i odwrócenie w roku następnym się znoszą.
    wycena_pr = r.dana("wycena_przychody", "Wycena przychodów", d.wycena_przychody, Jednostka.ZL)
    odwrocenie_pr = r.dana("odwrocenie_przychody", "Odwrócenie wyceny przychodów", d.odwrocenie_przychody, Jednostka.ZL)
    wycena_kz = r.dana("wycena_koszty", "Wycena kosztów", d.wycena_koszty, Jednostka.ZL)
    odwrocenie_kz = r.dana("odwrocenie_koszty", "Odwrócenie wyceny kosztów", d.odwrocenie_koszty, Jednostka.ZL)
    przychody = r.suma("przychody", "Wycena przychodów z odwróceniem", wycena_pr, odwrocenie_pr, przepisy=_PRZEPISY_KOREKTY)
    koszty = r.suma("koszty", "Wycena kosztów z odwróceniem", wycena_kz, odwrocenie_kz, przepisy=_PRZEPISY_KOREKTY)
    zero = r.zero("zero", "Zero", "Punkt odniesienia korekty.", _PRZEPISY_KOREKTY)
    return r.wynik(
        r.roznica("przychody_inne", "Korekta przychodów", zero, przychody, przepisy=_PRZEPISY_KOREKTY),
        r.roznica("koszty_inne", "Korekta kosztów", zero, koszty, przepisy=_PRZEPISY_KOREKTY),
    )


_GDY_SPOLKA_CIT = Gdy(forma=(Forma.SPOLKA_ZOO,), opodatkowanie=(Opodatkowanie.CIT,))
# Wiersze odmów z `podstawy.py` zaczynają się od 18.03.2026, a ten wybór od 17.01.2025. Bez przesunięcia okna wybór miałby dziurę.
_BRAK_RYCZALT = replace(BRAK_RYCZALT, okno=Okno(OD, None))
_BRAK_FORMA = replace(BRAK_FORMA, okno=Okno(OD, None))

ROZNICA_KURSOWA = Wybor[DaneRoznicyKursowej](
    klucz="cit.roznica_kursowa",
    od=OD,
    wiersze=(Wiersz(_GDY_SPOLKA_CIT, roznica_kursowa, Okno(OD, None)), _BRAK_RYCZALT, _BRAK_FORMA),
)

METODA_ROZNIC_KURSOWYCH = Wybor[DaneWyboruMetody](
    klucz="cit.metoda_roznic_kursowych",
    od=OD,
    wiersze=(Wiersz(_GDY_SPOLKA_CIT, metoda_roznic, Okno(OD, None)), _BRAK_RYCZALT, _BRAK_FORMA),
)

KOREKTA_WYCENY_WALUT = Wybor[DaneKorektyWyceny](
    klucz="cit.korekta_wyceny_walut",
    od=OD,
    wiersze=(Wiersz(_GDY_SPOLKA_CIT, korekta_wyceny, Okno(OD, None)), _BRAK_RYCZALT, _BRAK_FORMA),
)

WYBORY = (ROZNICA_KURSOWA, METODA_ROZNIC_KURSOWYCH, KOREKTA_WYCENY_WALUT)
