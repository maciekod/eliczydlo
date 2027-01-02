"""Reguły doradcy dla płac: koszt podwyżki, potrącenie z pensji i składki z powołania w roku.

Składniki kosztu liczą te same reguły co lista płac, więc doradca i lista płac pokazują tę samą kwotę.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.place.dane import Objecie, Plec
from eliczydlo.moduly.place.dane_doradca_place import DaneKosztuPodwyzki, DanePotracenia, MiesiacePowolania
from eliczydlo.moduly.place.dane_fundusze import DaneFunduszy
from eliczydlo.moduly.place.dane_skladki import DaneSkladek, SkladkiMiesiaca
from eliczydlo.moduly.place.podstawy import KP_87_1_1_PKT1, KP_87_3_1, KP_87_3_2
from eliczydlo.moduly.place.reguly_fundusze import WYBOR_FUNDUSZY
from eliczydlo.moduly.place.reguly_skladki import SKLADKI_SPOLECZNE
from eliczydlo.silnik.kwoty import Jednostka, kwota_tekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Relacja, Rachunek
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Gdy, Wiersz, Wybor

# Podwyżka liczona od przepisów składek i funduszy obowiązujących od 2026 r.
OD_PODWYZKI = date(2026, 1, 1)
# Brzmienie art. 87 § 3 KP jest takie samo w stanie 13.06.2023 i 27.08.2026, więc reguła sięga najwcześniejszego sprawdzonego stanu.
OD_POTRACENIA = date(2023, 6, 13)
# Składka zdrowotna i koszty z powołania liczą się od przepisów z 2026 r., tak jak reszta składek.
OD_POWOLANIA = date(2026, 1, 1)

ZALOZENIA = "Pełny etat, bez PPK, bez przekroczenia rocznego limitu składek i bez zwolnienia z Funduszu Pracy."


def _zera_skladek() -> SkladkiMiesiaca:
    # Pierwsza wypłata miesiąca, więc wcześniejsze składki są zerem.
    zero = Decimal(0)
    return SkladkiMiesiaca(
        podstawa_er=zero,
        podstawa_chorobowa=zero,
        podstawa_wypadkowa=zero,
        emerytalna_ubezpieczony=zero,
        emerytalna_platnik=zero,
        rentowa_ubezpieczony=zero,
        rentowa_platnik=zero,
        chorobowa=zero,
        wypadkowa=zero,
        fep=zero,
    )


def _dane_skladek(d: DaneKosztuPodwyzki, placa: Decimal) -> DaneSkladek:
    # Umowa o pracę na pełny etat, bez wcześniejszych wypłat i bez innych płatników, z limitem rocznym nietkniętym.
    return DaneSkladek(
        podstawa=placa,
        podstawa_er_w_roku=Decimal(0),
        podstawa_er_inni_platnicy=Decimal(0),
        emerytalne_rentowe=Objecie.OBOWIAZKOWE,
        chorobowe=Objecie.OBOWIAZKOWE,
        wypadkowe=True,
        fep=False,
        stopa_wypadkowa=d.stopa_wypadkowa,
        wczesniej=_zera_skladek(),
    )


def _dane_funduszy(d: DaneKosztuPodwyzki, placa: Decimal) -> DaneFunduszy:
    # Osoba urodzona w 1986 r. ma w 2026 r. 40 lat i nie ma zwolnienia z funduszy.
    return DaneFunduszy(
        podstawa=placa,
        obowiazkowe_er=True,
        zatrudnia_pracownika=True,
        stawka_miesieczna=True,
        dni_tytulu=None,
        dni_miesiaca=d.dni_miesiaca,
        podstawa_wczesniej=Decimal(0),
        do_progu_wczesniej=Decimal(0),
        podstawa_inni_platnicy=Decimal(0),
        data_urodzenia=date(1986, 1, 1),
        plec=Plec.MEZCZYZNA,
        zwolnienie=None,
        zwolnienie_data=None,
        fp_fs_wczesniej=Decimal(0),
        fgsp_wczesniej=Decimal(0),
    )


def _koszt_pracodawcy(
    r: Rachunek, d: DaneKosztuPodwyzki, prefiks: str, placa: Kwota, klucz: str, nazwa: str,
) -> Kwota:
    # Składki i fundusze liczy się osobno dla starej i nowej płacy, bo każda płaca ma własny próg i własne składki.
    skladki = r.policz(SKLADKI_SPOLECZNE, _dane_skladek(d, placa.wartosc))
    fundusze = r.policz(WYBOR_FUNDUSZY, _dane_funduszy(d, placa.wartosc))
    skladki_platnika = r.z_obliczenia(f"{prefiks}.skladki_platnika", "Składki płatnika", skladki, "skladki_platnika")
    fp_fs = r.z_obliczenia(f"{prefiks}.fp_fs", "Fundusz Pracy i FS", fundusze, "fp_fs")
    fgsp = r.z_obliczenia(f"{prefiks}.fgsp", "Fundusz Gwarantowanych Świadczeń Pracowniczych", fundusze, "fgsp")
    return r.suma(klucz, nazwa, placa, skladki_platnika, fp_fs, fgsp)


def koszt_podwyzki(r: Rachunek, d: DaneKosztuPodwyzki) -> Obliczenie:
    nowe = r.dana("nowe", "Nowa płaca", d.nowe, Jednostka.ZL)
    stare = r.dana("stare", "Płaca obecna", d.stare, Jednostka.ZL)
    if r.porownaj("nizsza_placa", "Nowa płaca niższa od starej", nowe, Relacja.MNIEJSZE, stare):
        raise Odmowa(
            "place.podwyzka_nizsza",
            "Nowa płaca jest niższa od obecnej.",
            f"Wpisz kwotę nie niższą niż {kwota_tekst(d.stare)} zł.",
            pole="nowe",
        )
    koszt_stary = _koszt_pracodawcy(r, d, "stare", stare, "koszt_stary", "Koszt pracodawcy przy płacy obecnej")
    koszt_nowy = _koszt_pracodawcy(r, d, "nowe", nowe, "koszt_nowy", "Koszt pracodawcy po podwyżce")
    wzrost_placy = r.roznica("wzrost_placy", "Wzrost płacy", nowe, stare)
    koszt_podwyzki_kwota = r.roznica("koszt_podwyzki", "Koszt podwyżki dla pracodawcy", koszt_nowy, koszt_stary)
    r.ustal("zalozenia", "Założenia", ZALOZENIA, "Założenia obliczenia kosztu podwyżki.", ())
    return r.wynik(koszt_podwyzki_kwota, wzrost_placy, koszt_nowy)


def potracenie_z_pensji(r: Rachunek, d: DanePotracenia) -> Obliczenie:
    if d.netto < 0:
        raise Odmowa("place.potracenie_kwoty", "Kwota nie może być ujemna.", "Popraw kwotę.", pole="netto")
    if d.minimalne_netto < 0:
        raise Odmowa(
            "place.potracenie_kwoty", "Kwota nie może być ujemna.", "Popraw kwotę.", pole="minimalne_netto",
        )
    netto = r.dana("netto", "Płaca po składkach, zaliczce i PPK", d.netto, Jednostka.ZL)
    minimalne = r.dana("minimalne_netto", "Kwota wolna od potrąceń", d.minimalne_netto, Jednostka.ZL)
    if d.alimenty:
        najwyzej = _najwyzej_alimenty(r, netto)
    else:
        najwyzej = _najwyzej_inne(r, netto, minimalne)
    zostaje = r.roznica("zostaje", "Wynagrodzenie po potrąceniu", netto, najwyzej)
    return r.wynik(najwyzej, zostaje)


def _najwyzej_alimenty(r: Rachunek, netto: Kwota) -> Kwota:
    # Kwota wolna nie chroni przed świadczeniami alimentacyjnymi, bo art. 87(1) § 1 pkt 1 mówi o innych należnościach.
    mnoznik = r.przepis("place.potracenie_alimenty")
    return r.iloczyn("najwyzej", "Najwyższe potrącenie", netto, mnoznik, przepisy=(KP_87_3_1,))


def _najwyzej_inne(r: Rachunek, netto: Kwota, minimalne: Kwota) -> Kwota:
    mnoznik = r.przepis("place.potracenie_inne")
    polowa = r.iloczyn("polowa", "Połowa wynagrodzenia", netto, mnoznik, przepisy=(KP_87_3_2,))
    ponad = r.porownaj(
        "ponad_kwote_wolna", "Wynagrodzenie wyższe od kwoty wolnej", netto, Relacja.WIEKSZE, minimalne,
        przepisy=(KP_87_1_1_PKT1,),
    )
    if not ponad:
        return r.zero(
            "najwyzej", "Najwyższe potrącenie",
            "Wynagrodzenie nie przekracza kwoty wolnej od potrąceń.", (KP_87_1_1_PKT1,),
        )
    nadwyzka = r.roznica(
        "nadwyzka", "Wynagrodzenie ponad kwotę wolną", netto, minimalne, przepisy=(KP_87_1_1_PKT1,),
    )
    return r.mniejsza("najwyzej", "Najwyższe potrącenie", polowa, nadwyzka, przepisy=(KP_87_3_2,))


def _suma_miesiecy(r: Rachunek, d: MiesiacePowolania, zrodlo: str, klucz: str, nazwa: str) -> Obliczenie:
    kwoty = tuple(
        r.z_obliczenia(f"miesiac_{numer}", f"{nazwa}, miesiąc {numer}", miesiac, zrodlo)
        for numer, miesiac in enumerate(d.miesiace, start=1)
    )
    return r.wynik(r.suma(klucz, nazwa, *kwoty))


def powolanie_zdrowotna_roczna(r: Rachunek, d: MiesiacePowolania) -> Obliczenie:
    return _suma_miesiecy(r, d, "skladka_zdrowotna", "skladka_zdrowotna", "Składka zdrowotna z powołania w roku")


def powolanie_koszty_roczne(r: Rachunek, d: MiesiacePowolania) -> Obliczenie:
    return _suma_miesiecy(r, d, "kup", "koszty", "Koszty uzyskania z powołania w roku")


WYBOR_KOSZT_PODWYZKI: Wybor[DaneKosztuPodwyzki] = Wybor(
    klucz="place.koszt_podwyzki",
    od=OD_PODWYZKI,
    wiersze=(Wiersz(gdy=Gdy(), regula=koszt_podwyzki, okno=Okno(OD_PODWYZKI, None)),),
)

WYBOR_POTRACENIA: Wybor[DanePotracenia] = Wybor(
    klucz="place.potracenie",
    od=OD_POTRACENIA,
    wiersze=(Wiersz(gdy=Gdy(), regula=potracenie_z_pensji, okno=Okno(OD_POTRACENIA, None)),),
)

WYBOR_POWOLANIE_ZDROWOTNA_ROCZNA: Wybor[MiesiacePowolania] = Wybor(
    klucz="place.powolanie_zdrowotna_roczna",
    od=OD_POWOLANIA,
    wiersze=(Wiersz(gdy=Gdy(), regula=powolanie_zdrowotna_roczna, okno=Okno(OD_POWOLANIA, None)),),
)

WYBOR_POWOLANIE_KOSZTY_ROCZNE: Wybor[MiesiacePowolania] = Wybor(
    klucz="place.powolanie_koszty_roczne",
    od=OD_POWOLANIA,
    wiersze=(Wiersz(gdy=Gdy(), regula=powolanie_koszty_roczne, okno=Okno(OD_POWOLANIA, None)),),
)
