"""Wartość początkowa środka trwałego i wartości niematerialnej oraz ulepszenie (art. 22g PIT, KPiR)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import assert_never

from eliczydlo.moduly.kpir.dane_srodki import (
    DaneUlepszenia,
    DaneWartosciPoczatkowej,
    PodstawaWkladu,
    SposobNabycia,
)
from eliczydlo.moduly.kpir.podstawy import (
    PIT_22G_1,
    PIT_22G_1_1,
    PIT_22G_1_1A,
    PIT_22G_1_3,
    PIT_22G_3,
    PIT_22G_4,
    PIT_22G_9,
    PIT_22G_10,
    PIT_22G_11,
    PIT_22G_17,
)
from eliczydlo.moduly.kpir.reguly_srodki_wspolne import odpisy_pit
from eliczydlo.silnik.kwoty import Jednostka, Zaokraglenie
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Wybor

# Pierwszy dzień, od którego program zna brzmienie art. 22g, na którym opiera się ta reguła.
OD_WARTOSCI = date(2025, 1, 9)

KODY_ODMOW: tuple[str, ...] = (
    "kpir.brak_danych_wartosci",
    "kpir.vat_odliczony_za_duzy",
    "kpir.wartosc_niedodatnia",
)


def _brak(pole: str, przepisy: tuple[Podstawa, ...]) -> Odmowa:
    return Odmowa(
        "kpir.brak_danych_wartosci",
        "Brakuje kwoty potrzebnej do wartości początkowej.",
        "Uzupełnij wskazane pole.",
        pole=pole,
        przepisy=przepisy,
    )


def _wymagana(
    r: Rachunek,
    klucz: str,
    nazwa: str,
    wartosc: Decimal | None,
    pole: str,
    przepisy: tuple[Podstawa, ...],
    jednostka: Jednostka = Jednostka.ZL,
) -> Kwota:
    if wartosc is None:
        raise _brak(pole, przepisy)
    return r.dana(klucz, nazwa, wartosc, jednostka)


def _cena_nabycia(
    r: Rachunek, d: DaneWartosciPoczatkowej, nieodliczony: Kwota, koszty: Kwota, roznice: Kwota,
) -> Kwota:
    zbywcy = _wymagana(r, "kwota_zbywcy", "Kwota należna zbywcy", d.kwota_zbywcy, "kwota_zbywcy", (PIT_22G_3,))
    return r.suma("cena_nabycia", "Cena nabycia", zbywcy, nieodliczony, koszty, roznice, przepisy=(PIT_22G_3,))


def _wartosc_nabycia(
    r: Rachunek,
    d: DaneWartosciPoczatkowej,
    nieodliczony: Kwota,
    koszty: Kwota,
    roznice: Kwota,
    montaz: Kwota,
) -> Kwota:
    sposob = d.sposob
    match sposob:
        case SposobNabycia.KUPNO:
            cena = _cena_nabycia(r, d, nieodliczony, koszty, roznice)
            if not d.uzywany_przed_ewidencja:
                return r.suma("wartosc_calosci", "Wartość całości", cena, przepisy=(PIT_22G_3,))
            rynkowa = _wymagana(
                r, "wartosc_rynkowa", "Wartość rynkowa", d.wartosc_rynkowa, "wartosc_rynkowa", (PIT_22G_1_1,),
            )
            nizsza = r.mniejsza(
                "cena_ograniczona", "Cena nie wyższa od wartości rynkowej", cena, rynkowa, przepisy=(PIT_22G_1_1,),
            )
            return r.suma("wartosc_calosci", "Wartość całości", nizsza, przepisy=(PIT_22G_1_1,))
        case SposobNabycia.CZESCIOWO_ODPLATNE:
            cena = _cena_nabycia(r, d, nieodliczony, koszty, roznice)
            przychod = _wymagana(
                r, "przychod_czesciowy", "Przychód przy częściowej odpłatności", d.przychod_czesciowy,
                "przychod_czesciowy", (PIT_22G_1_1A,),
            )
            return r.suma("wartosc_calosci", "Wartość całości", cena, przychod, przepisy=(PIT_22G_1_1A,))
        case SposobNabycia.WYTWORZENIE:
            koszt = _wymagana(
                r, "koszt_wytworzenia", "Koszt wytworzenia", d.koszt_wytworzenia, "koszt_wytworzenia", (PIT_22G_4,),
            )
            praca = _wymagana(r, "wlasna_praca", "Wartość własnej pracy", d.wlasna_praca, "wlasna_praca", (PIT_22G_4,))
            bez_pracy = r.roznica(
                "koszt_bez_wlasnej_pracy", "Koszt bez wartości własnej pracy", koszt, praca, przepisy=(PIT_22G_4,),
            )
            return r.suma("wartosc_calosci", "Wartość całości", bez_pracy, roznice, przepisy=(PIT_22G_4,))
        case SposobNabycia.SPADEK_DAROWIZNA:
            rynkowa = _wymagana(
                r, "wartosc_rynkowa", "Wartość rynkowa", d.wartosc_rynkowa, "wartosc_rynkowa", (PIT_22G_1_3,),
            )
            if d.wartosc_z_umowy is not None:
                z_umowy = r.dana("wartosc_z_umowy", "Wartość z umowy", d.wartosc_z_umowy, Jednostka.ZL)
                rynkowa = r.mniejsza(
                    "wartosc_przejeta", "Niższa z wartości rynkowej i z umowy", rynkowa, z_umowy,
                    przepisy=(PIT_22G_1_3,),
                )
            return r.suma("wartosc_calosci", "Wartość całości", rynkowa, montaz, przepisy=(PIT_22G_1_3,))
        case SposobNabycia.WKLAD:
            if d.podstawa_wkladu is None:
                raise _brak("podstawa_wkladu", (PIT_22G_9,))
            if d.podstawa_wkladu is PodstawaWkladu.RYNKOWA:
                bazowa = _wymagana(
                    r, "wartosc_rynkowa", "Wartość rynkowa", d.wartosc_rynkowa, "wartosc_rynkowa", (PIT_22G_9,),
                )
            else:
                bazowa = _wymagana(
                    r, "wartosc_ustalona", "Wartość ustalona", d.wartosc_ustalona, "wartosc_ustalona", (PIT_22G_9,),
                )
            return r.suma("wartosc_calosci", "Wartość całości", bazowa, montaz, przepisy=(PIT_22G_9,))
        case SposobNabycia.LIKWIDACJA_SPOLKI:
            ustalona = _wymagana(
                r, "wartosc_ustalona", "Wartość ustalona", d.wartosc_ustalona, "wartosc_ustalona", (PIT_22G_9,),
            )
            rynkowa = _wymagana(
                r, "wartosc_rynkowa", "Wartość rynkowa", d.wartosc_rynkowa, "wartosc_rynkowa", (PIT_22G_9,),
            )
            nizsza = r.mniejsza(
                "wartosc_przejeta", "Niższa z wartości ustalonej i rynkowej", ustalona, rynkowa, przepisy=(PIT_22G_9,),
            )
            return r.suma("wartosc_calosci", "Wartość całości", nizsza, montaz, przepisy=(PIT_22G_9,))
        case SposobNabycia.KONTYNUACJA | SposobNabycia.WYCENA:
            ustalona = _wymagana(
                r, "wartosc_ustalona", "Wartość ustalona", d.wartosc_ustalona, "wartosc_ustalona", (PIT_22G_9,),
            )
            return r.suma("wartosc_calosci", "Wartość całości", ustalona, przepisy=(PIT_22G_9,))
        case SposobNabycia.LOKAL_SPOLDZIELCZY:
            stawka = r.przepis("kpir.lokal_spoldzielczy_m2")
            powierzchnia = _wymagana(
                r, "powierzchnia", "Powierzchnia lokalu", d.powierzchnia_m2, "powierzchnia_m2", (PIT_22G_10,),
                Jednostka.METRY_KWADRATOWE,
            )
            return r.iloczyn("wartosc_calosci", "Wartość całości", stawka, powierzchnia, przepisy=(PIT_22G_10,))
        case _:
            assert_never(sposob)


def _udzial(r: Rachunek, d: DaneWartosciPoczatkowej, wartosc: Kwota) -> Kwota:
    wspolnosc_bez_podzialu = d.wspolnosc_malzenska and not d.malzonkowie_odrebnie
    if d.sposob is SposobNabycia.KONTYNUACJA or wspolnosc_bez_podzialu or d.udzial_licznik >= d.udzial_mianownik:
        return wartosc
    licznik = r.dana("udzial_licznik", "Licznik udziału", Decimal(d.udzial_licznik), Jednostka.SZTUKI)
    mianownik = r.dana("udzial_mianownik", "Mianownik udziału", Decimal(d.udzial_mianownik), Jednostka.SZTUKI)
    razy_licznik = r.iloczyn(
        "wartosc_z_licznikiem", "Wartość razy licznik udziału", wartosc, licznik, przepisy=(PIT_22G_11,),
    )
    return r.iloraz("wartosc_udzialu", "Wartość w udziale podatnika", razy_licznik, mianownik, przepisy=(PIT_22G_11,))


def wartosc_poczatkowa(r: Rachunek, d: DaneWartosciPoczatkowej) -> Obliczenie:
    naliczony = r.dana("vat_naliczony", "VAT naliczony", d.vat_naliczony, Jednostka.ZL)
    odliczony = r.dana("vat_odliczony", "VAT odliczony", d.vat_odliczony, Jednostka.ZL)
    if not r.porownaj(
        "vat_w_granicy", "VAT odliczony nie większy niż naliczony", odliczony, Relacja.NIE_WIEKSZE, naliczony,
        (PIT_22G_3,),
    ):
        raise Odmowa(
            "kpir.vat_odliczony_za_duzy",
            "Odliczony VAT jest większy niż VAT z faktury.",
            "Popraw kwotę odliczonego VAT.",
            pole="vat_odliczony",
            przepisy=(PIT_22G_3,),
        )
    nieodliczony = r.roznica("vat_nieodliczony", "VAT nieodliczony", naliczony, odliczony, przepisy=(PIT_22G_3,))
    koszty = r.dana("koszty_zakupu", "Koszty zakupu", d.koszty_zakupu, Jednostka.ZL)
    roznice = r.dana("roznice_kursowe", "Różnice kursowe", d.roznice_kursowe, Jednostka.ZL)
    montaz = r.dana("montaz", "Koszt montażu", d.montaz, Jednostka.ZL)
    wartosc = _wartosc_nabycia(r, d, nieodliczony, koszty, roznice, montaz)
    udzial = _udzial(r, d, wartosc)
    wynik = r.zaokraglij("wartosc_poczatkowa", "Wartość początkowa", udzial, Zaokraglenie.GROSZ_OD_POLOWY, (PIT_22G_1,))
    zero = r.zero("zero", "Zero", "porównanie z zerem", (PIT_22G_1,))
    if not r.porownaj("wartosc_dodatnia", "Wartość początkowa jest dodatnia", wynik, Relacja.WIEKSZE, zero, (PIT_22G_1,)):
        raise Odmowa(
            "kpir.wartosc_niedodatnia",
            "Wartość początkowa musi być większa od zera.",
            "Popraw kwoty nabycia.",
            przepisy=(PIT_22G_1,),
        )
    return r.wynik(wynik)


def ulepszenie(r: Rachunek, d: DaneUlepszenia) -> Obliczenie:
    prog = r.przepis("kpir.prog_amortyzacji", jako="prog_ulepszenia")
    prace = r.dana("prace", "Wydatki ulepszenia bez części", d.prace, Jednostka.ZL)
    w_kosztach = r.dana("wczesniej_w_kosztach", "Prace roku już w kosztach", d.wczesniej_w_kosztach, Jednostka.ZL)
    doliczone = r.dana("wczesniej_doliczone", "Prace roku już doliczone do wartości", d.wczesniej_doliczone, Jednostka.ZL)
    roku = r.suma("prace_roku", "Prace roku ulepszeniowe", prace, w_kosztach, doliczone, przepisy=(PIT_22G_17,))
    ponad_prog = r.porownaj("ponad_prog", "Prace roku ponad próg", roku, Relacja.WIEKSZE, prog, (PIT_22G_17,))
    ulepszenie_tak = ponad_prog and d.wzrost_wartosci_uzytkowej
    powyzej: list[Kwota] = []
    do_progu: list[Kwota] = []
    for i, czesc in enumerate(d.czesci):
        cena = r.dana(f"czesc.{i}.cena", f"Cena jednostkowa części {i + 1}", czesc.cena_jednostkowa, Jednostka.ZL)
        sztuk = r.dana(f"czesc.{i}.sztuk", f"Liczba sztuk części {i + 1}", Decimal(czesc.sztuk), Jednostka.SZTUKI)
        razem = r.iloczyn(f"czesc.{i}.razem", f"Wartość części {i + 1}", cena, sztuk, przepisy=(PIT_22G_17,))
        if r.porownaj(f"czesc.{i}", f"Część {i + 1} przekracza próg", cena, Relacja.WIEKSZE, prog, (PIT_22G_17,)):
            powyzej.append(razem)
        else:
            do_progu.append(razem)
    czesci_razem = r.suma("czesci_razem", "Części ponad próg", *powyzej, przepisy=(PIT_22G_17,))
    czesci_do_progu = r.suma("czesci_do_progu", "Części do progu", *do_progu, przepisy=(PIT_22G_17,))
    if ulepszenie_tak:
        zwiekszenie = r.suma("zwiekszenie", "Zwiększenie wartości początkowej", prace, w_kosztach, czesci_razem,
                             przepisy=(PIT_22G_17,))
        koszt_biezacy = r.suma("koszt_biezacy", "Koszt bieżący", czesci_do_progu, przepisy=(PIT_22G_17,))
        koszt_do_cofniecia = r.suma("koszt_do_cofniecia", "Koszt do cofnięcia", w_kosztach, przepisy=(PIT_22G_17,))
    else:
        zwiekszenie = r.suma("zwiekszenie", "Zwiększenie wartości początkowej", czesci_razem, przepisy=(PIT_22G_17,))
        koszt_biezacy = r.suma("koszt_biezacy", "Koszt bieżący", prace, czesci_do_progu, przepisy=(PIT_22G_17,))
        koszt_do_cofniecia = r.zero(
            "koszt_do_cofniecia", "Koszt do cofnięcia", "brak ulepszenia", (PIT_22G_17,),
        )
    return r.wynik(zwiekszenie, czesci_razem, koszt_biezacy, koszt_do_cofniecia)


WYBOR_WARTOSCI_POCZATKOWEJ = Wybor[DaneWartosciPoczatkowej](
    klucz="kpir.wartosc_poczatkowa",
    od=OD_WARTOSCI,
    wiersze=odpisy_pit(wartosc_poczatkowa, Okno(OD_WARTOSCI, None)),
)

WYBOR_ULEPSZENIA = Wybor[DaneUlepszenia](
    klucz="kpir.ulepszenie",
    od=OD_WARTOSCI,
    wiersze=odpisy_pit(ulepszenie, Okno(OD_WARTOSCI, None)),
)
