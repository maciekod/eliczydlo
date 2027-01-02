"""Reguły korekty przychodu i kosztu: art. 14 ust. 1m do 1p oraz art. 22 ust. 7c do 7f PIT.

Reguła liczy zmianę w okresie i dzień ujęcia. Sumę okresu, cechy i okres podaje usługa, bo tylko ona zna firmę.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.pit.dane_korekta import DaneKorektyKosztu, DaneKorektyPrzychodu, PrzyczynaKorekty
from eliczydlo.moduly.pit.podstawy import (
    PIT_14_1M,
    PIT_14_1N,
    PIT_14_1O_1,
    PIT_14_1O_2,
    PIT_14_1P,
    PIT_22_7C,
    PIT_22_7D,
    PIT_22_7E_1,
    PIT_22_7E_2,
    PIT_22_7F,
)
from eliczydlo.moduly.pit.reguly_wspolne import brak_kosztow_ryczalt, brak_nie_osoba
from eliczydlo.silnik.firma import Forma, Ksiega
from eliczydlo.silnik.kwoty import Jednostka
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Rachunek
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Brak, Gdy, Stan, Wiersz, Wybor

OD = date(2026, 1, 1)

KOD_KOREKTA_W_RYCZALCIE = "pit.korekta_w_ryczalcie"
KOD_KOREKTA_ZERO = "pit.korekta_zero"
KOD_KOREKTA_PRZEDAWNIONA = "pit.korekta_przedawniona"
KOD_KOREKTA_CEN_TRANSFEROWYCH = "pit.korekta_cen_transferowych"

KODY_ODMOW: tuple[str, ...] = (
    KOD_KOREKTA_W_RYCZALCIE,
    KOD_KOREKTA_ZERO,
    KOD_KOREKTA_PRZEDAWNIONA,
    KOD_KOREKTA_CEN_TRANSFEROWYCH,
)

# Korekta przychodu i kosztu idzie tylko do form z księgami, a ryczałt i spółka z o.o. mają własne drogi.
FORMY_KORYGOWANE = (Forma.JDG, Forma.SPOLKA_CYWILNA)
KSIEGI_KORYGOWANE = (Ksiega.KPIR, Ksiega.KSIEGI_RACHUNKOWE)


def _odmowy(
    zmiana: Decimal,
    przedawnione: bool,
    ceny_transferowe: bool,
    zerowa: Podstawa,
    przedawnienie: Podstawa,
    ceny: Podstawa,
) -> None:
    # Kolejność odmów zgadza się z opisem kroku, a każda odmowa wskazuje pole, które trzeba poprawić.
    if zmiana == 0:
        raise Odmowa(
            KOD_KOREKTA_ZERO,
            "Korekta nie zmienia kwoty.",
            "Nie ujmuj jej w księdze.",
            pole="zmiana",
            przepisy=(zerowa,),
        )
    if przedawnione:
        raise Odmowa(
            KOD_KOREKTA_PRZEDAWNIONA,
            "Podatek za tamten rok jest przedawniony, więc korekta nie zmienia bieżącego okresu.",
            "Zachowaj dokument, ale nie wpisuj go do księgi.",
            pole="przedawnione",
            przepisy=(przedawnienie,),
        )
    if ceny_transferowe:
        raise Odmowa(
            KOD_KOREKTA_CEN_TRANSFEROWYCH,
            "Program nie liczy korekty cen transferowych.",
            "Skonsultuj ją z doradcą podatkowym.",
            pole="ceny_transferowe",
            przepisy=(ceny,),
        )


def _dzien_ujecia(
    r: Rachunek,
    przyczyna: PrzyczynaKorekty,
    data_pierwotna: date,
    koniec: date | None,
    przy_koncu: Podstawa,
    przy_dniu: Podstawa,
) -> date:
    # Omyłka wraca do dnia pierwotnego, a po zmianie formy korekta idzie do ostatniego okresu przed zmianą.
    if przyczyna is PrzyczynaKorekty.OMYLKA:
        dzien, opis, podstawy = data_pierwotna, "Omyłka rachunkowa ujmuje się w dniu zdarzenia pierwotnego.", przy_dniu
    elif koniec is not None:
        dzien = koniec
        opis = "Korekta po zmianie formy ujmuje się w ostatnim okresie przed zmianą."
        podstawy = przy_koncu
    else:
        dzien = r.dzien
        opis = "Korekta ujmuje się w okresie, w którym wystawiono dokument korygujący."
        podstawy = przy_dniu
    r.ustal("dzien_ujecia", "Dzień ujęcia korekty", dzien, opis, (podstawy,))
    return dzien


def korekta_przychodu(r: Rachunek, d: DaneKorektyPrzychodu) -> Obliczenie:
    _odmowy(d.zmiana, d.przedawnione, d.ceny_transferowe, PIT_14_1M, PIT_14_1O_1, PIT_14_1O_2)
    _dzien_ujecia(r, d.przyczyna, d.data_pierwotna, d.koniec_ostatniego_okresu, PIT_14_1P, PIT_14_1M)
    zmiana = r.dana("zmiana", "Kwota korekty", d.zmiana, Jednostka.ZL)
    if d.przyczyna is PrzyczynaKorekty.OMYLKA or d.zmiana > 0:
        # Omyłka i zwiększenie nie zmniejszają przychodu, więc koszty nie są wyrównywane.
        przychod = r.suma("zmiana_przychodu", "Zmiana przychodu", zmiana, przepisy=(PIT_14_1M,))
        koszty = r.dana("zwiekszenie_kosztow", "Zwiększenie kosztów", Decimal(0), Jednostka.ZL)
    else:
        zero = r.dana("zero", "Punkt odniesienia", Decimal(0), Jednostka.ZL)
        przychody = r.dana("przychody_okresu", "Przychody okresu przed korektą", d.przychody_okresu, Jednostka.ZL)
        do_zmniejszenia = r.roznica("do_zmniejszenia", "Kwota do zmniejszenia", zero, zmiana, przepisy=(PIT_14_1M,))
        zmniejszenie = r.mniejsza(
            "zmniejszenie", "Zmniejszenie mieszczące się w okresie", do_zmniejszenia, przychody, przepisy=(PIT_14_1M,)
        )
        przychod = r.roznica("zmiana_przychodu", "Zmiana przychodu", zero, zmniejszenie, przepisy=(PIT_14_1M,))
        # Nadwyżka, której okres nie pomieścił, idzie do kosztów zamiast do ujemnego przychodu.
        koszty = r.roznica(
            "zwiekszenie_kosztow", "Zwiększenie kosztów", do_zmniejszenia, zmniejszenie, przepisy=(PIT_14_1N,)
        )
    return r.wynik(przychod, koszty)


def korekta_kosztu(r: Rachunek, d: DaneKorektyKosztu) -> Obliczenie:
    _odmowy(d.zmiana, d.przedawnione, d.ceny_transferowe, PIT_22_7C, PIT_22_7E_1, PIT_22_7E_2)
    _dzien_ujecia(r, d.przyczyna, d.data_pierwotna, d.koniec_ostatniego_okresu, PIT_22_7F, PIT_22_7C)
    zmiana = r.dana("zmiana", "Kwota korekty", d.zmiana, Jednostka.ZL)
    if d.przyczyna is PrzyczynaKorekty.OMYLKA or d.zmiana > 0:
        # Omyłka i zwiększenie nie zmniejszają kosztu, więc przychód nie jest zwiększany.
        koszt = r.suma("zmiana_kosztu", "Zmiana kosztu", zmiana, przepisy=(PIT_22_7C,))
        przychod = r.dana("zwiekszenie_przychodu", "Zwiększenie przychodu", Decimal(0), Jednostka.ZL)
    else:
        zero = r.dana("zero", "Punkt odniesienia", Decimal(0), Jednostka.ZL)
        koszty = r.dana("koszty_okresu", "Koszty okresu przed korektą", d.koszty_okresu, Jednostka.ZL)
        do_zmniejszenia = r.roznica("do_zmniejszenia", "Kwota do zmniejszenia", zero, zmiana, przepisy=(PIT_22_7C,))
        zmniejszenie = r.mniejsza(
            "zmniejszenie", "Zmniejszenie mieszczące się w okresie", do_zmniejszenia, koszty, przepisy=(PIT_22_7C,)
        )
        koszt = r.roznica("zmiana_kosztu", "Zmiana kosztu", zero, zmniejszenie, przepisy=(PIT_22_7C,))
        przychod = r.roznica(
            "zwiekszenie_przychodu", "Zwiększenie przychodu", do_zmniejszenia, zmniejszenie, przepisy=(PIT_22_7D,)
        )
    return r.wynik(koszt, przychod)


WYBOR_KOREKTA_PRZYCHODU = Wybor[DaneKorektyPrzychodu](
    klucz="pit.korekta_przychodu",
    od=OD,
    wiersze=(
        Wiersz(
            gdy=Gdy(forma=FORMY_KORYGOWANE, ksiega=KSIEGI_KORYGOWANE),
            regula=korekta_przychodu,
            okno=Okno(OD, None),
        ),
        Brak(
            gdy=Gdy(ksiega=(Ksiega.EWIDENCJA_RYCZALTU,)),
            stan=Stan.NIE_DOTYCZY,
            kod=KOD_KOREKTA_W_RYCZALCIE,
            komunikat="Korektę przychodu na ryczałcie liczy ewidencja ryczałtu.",
            co_dalej="Zapisz zmniejszenie w ewidencji.",
            okno=Okno(OD, None),
            przepisy=(PIT_14_1P,),
        ),
        brak_nie_osoba(OD),
    ),
)

WYBOR_KOREKTA_KOSZTU = Wybor[DaneKorektyKosztu](
    klucz="pit.korekta_kosztu",
    od=OD,
    wiersze=(
        Wiersz(
            gdy=Gdy(forma=FORMY_KORYGOWANE, ksiega=KSIEGI_KORYGOWANE),
            regula=korekta_kosztu,
            okno=Okno(OD, None),
        ),
        brak_kosztow_ryczalt(OD),
        brak_nie_osoba(OD),
    ),
)

WYBORY = (WYBOR_KOREKTA_PRZYCHODU, WYBOR_KOREKTA_KOSZTU)
