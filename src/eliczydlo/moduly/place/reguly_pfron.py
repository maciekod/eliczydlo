"""Wpłata na PFRON za miesiąc: brakujące etaty do wskaźnika 6 % razy przeciętne wynagrodzenie i stawka z art. 21 ust. 1.

Ustawa o rehabilitacji (DU/1997/776) i Ordynacja podatkowa (DU/1997/926, art. 63 § 1) przy zaokrągleniu do złotego.
"""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.place.dane_pfron import DanePfron
from eliczydlo.moduly.place.podstawy import OP_63_1, REH_21_1, REH_21_2, REH_21_3, REH_21_5, REH_21_8, REH_49_1
from eliczydlo.silnik.kwoty import Jednostka, Zaokraglenie
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Gdy, Wiersz, Wybor

# Okno reguły zaczyna się 1 września 2026, bo od tej daty program liczy wpłatę tą regułą.
OD = date(2026, 9, 1)
KLUCZ_WPLATA = "wplata"
KLUCZ_TERMIN = "place.pfron_dzien_wplaty"


def wplata_pfron(r: Rachunek, d: DanePfron) -> Obliczenie:
    etaty = r.dana("etaty", "Etaty w miesiącu", d.etaty, Jednostka.ETATY)
    wylaczone = r.dana("wylaczone_etaty", "Etaty odliczone od wpłaty", d.wylaczone_etaty, Jednostka.ETATY)
    stan = r.roznica("stan", "Etaty po odliczeniu", etaty, wylaczone, przepisy=(REH_21_5,))
    etaty_niep = r.dana(
        "etaty_niepelnosprawnych", "Etaty z orzeczeniem o niepełnosprawności", d.etaty_niepelnosprawnych, Jednostka.ETATY,
    )
    wylaczone_orz = r.dana(
        "wylaczone_z_orzeczeniem", "Etaty z orzeczeniem odliczone od wpłaty", d.wylaczone_z_orzeczeniem, Jednostka.ETATY,
    )
    niepelnosprawni = r.roznica(
        "niepelnosprawni", "Etaty z orzeczeniem po odliczeniu", etaty_niep, wylaczone_orz, przepisy=(REH_21_5,),
    )
    # Upadłość zwalnia przed progiem, bo ustawa wyłącza wtedy wpłatę niezależnie od liczby etatów.
    if d.upadlosc:
        return r.wynik(
            r.zero(KLUCZ_WPLATA, "Wpłata na PFRON", "Ogłoszona upadłość: z wpłat zwalnia art. 21 ust. 3.", (REH_21_3,))
        )
    prog = r.przepis("place.pfron_prog_zatrudnienia", jako="prog")
    if not r.porownaj("obowiazek", "Co najmniej próg etatów", stan, Relacja.NIE_MNIEJSZE, prog, (REH_21_1, REH_21_5)):
        return r.wynik(
            r.zero(KLUCZ_WPLATA, "Wpłata na PFRON", "Poniżej progu etatów nie ma obowiązku wpłaty.", (REH_21_1,))
        )
    wskaznik = r.przepis("place.pfron_wskaznik_zatrudnienia", jako="wskaznik")
    wymagane = r.iloczyn("wymagane", "Etaty z orzeczeniem wymagane przy wskaźniku", stan, wskaznik, przepisy=(REH_21_2,))
    if r.porownaj(
        "wskaznik_osiagniety", "Etaty z orzeczeniem co najmniej wymagane", niepelnosprawni, Relacja.NIE_MNIEJSZE,
        wymagane, (REH_21_2,),
    ):
        return r.wynik(r.zero(KLUCZ_WPLATA, "Wpłata na PFRON", "Wskaźnik 6 % jest osiągnięty.", (REH_21_2,)))
    brakujace = r.roznica("brakujace", "Etaty brakujące do wskaźnika", wymagane, niepelnosprawni, przepisy=(REH_21_2,))
    przecietne = r.przepis("place.przecietne_kwartalne_pfron", jako="przecietne")
    stawka = r.przepis("place.pfron_stawka_wplaty", jako="stawka")
    za_etat = r.iloczyn("za_etat", "Wpłata za jeden etat", przecietne, stawka, przepisy=(REH_21_1,))
    surowa = r.iloczyn("wplata_surowa", "Wpłata za brakujące etaty przed zaokrągleniem", za_etat, brakujace, przepisy=(REH_21_1,))
    if d.certyfikat:
        obnizka = r.przepis("place.pfron_obnizka_certyfikat", jako="obnizka")
        odliczona = r.iloczyn("obnizka_certyfikat", "Obniżka za certyfikat dostępności", surowa, obnizka, przepisy=(REH_21_8,))
        surowa = r.roznica("po_obnizce", "Wpłata po obniżce za certyfikat", surowa, odliczona, przepisy=(REH_21_8,))
    wplata = r.zaokraglij(KLUCZ_WPLATA, "Wpłata na PFRON", surowa, Zaokraglenie.ZLOTY_OD_50_GR, (REH_49_1, OP_63_1))
    r.termin(KLUCZ_TERMIN, r.dzien)
    return r.wynik(wplata)


WYBOR_PFRON: Wybor[DanePfron] = Wybor(
    klucz="place.pfron",
    od=OD,
    wiersze=(Wiersz(gdy=Gdy(), regula=wplata_pfron, okno=Okno(OD, None)),),
)
