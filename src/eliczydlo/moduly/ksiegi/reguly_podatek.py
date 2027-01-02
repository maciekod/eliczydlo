"""Reguła dochodu z ksiąg: wynik ksiąg zmniejszony o dochody wolne i zwiększony o wydatki niestanowiące kosztów."""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.ksiegi.dane_podatek import DaneDochoduKsiag
from eliczydlo.moduly.ksiegi.podstawy import PIT_24_1
from eliczydlo.silnik.firma import Forma, Ksiega
from eliczydlo.silnik.kwoty import Jednostka
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Rachunek
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Brak, Gdy, Stan, Wiersz, Wybor

OD = date(2026, 1, 1)

KOD_NIE_PROWADZI_KSIAG = "ksiegi.nie_prowadzi_ksiag"
KOD_LICZY_CIT = "ksiegi.dochod_liczy_cit"
KOD_BRAK_ROZNIC = "ksiegi.brak_roznic_podatkowych"
KOD_ROZNICE_NIE_DOTYCZA = "ksiegi.roznice_nie_dotycza"
KOD_KONTO_NIE_WYNIKOWE = "ksiegi.konto_nie_wynikowe"

# Różnice wpisuje się w formach, które rozliczają dochód z ksiąg w PIT, spółka z o.o. liczy CIT.
FORMY_ROZNIC = (Forma.JDG, Forma.SPOLKA_CYWILNA)

PODSTAWY: tuple[Podstawa, ...] = (PIT_24_1,)

KODY_ODMOW: tuple[str, ...] = (
    KOD_LICZY_CIT,
    KOD_BRAK_ROZNIC,
    KOD_ROZNICE_NIE_DOTYCZA,
    KOD_KONTO_NIE_WYNIKOWE,
)


def dochod_ksiag(r: Rachunek, d: DaneDochoduKsiag) -> Obliczenie:
    ksiegi_przychod = r.dana("przychody_ksiag", "Przychody według ksiąg", d.przychody_ksiag, Jednostka.ZL)
    ksiegi_koszty = r.dana("koszty_ksiag", "Koszty według ksiąg", d.koszty_ksiag, Jednostka.ZL)
    zwolnione = r.dana(
        "przychody_zwolnione", "Dochody wolne od podatku", d.roznice.przychody_zwolnione, Jednostka.ZL
    )
    nieopodatkowane = r.dana(
        "przychody_nieopodatkowane_w_roku",
        "Przychody nieopodatkowane w roku",
        d.roznice.przychody_nieopodatkowane_w_roku,
        Jednostka.ZL,
    )
    przychody_lat = r.dana(
        "przychody_z_ksiag_lat_ubieglych",
        "Przychody z ksiąg lat ubiegłych",
        d.roznice.przychody_z_ksiag_lat_ubieglych,
        Jednostka.ZL,
    )
    przychody_spoza = r.dana(
        "przychody_spoza_ksiag", "Przychody spoza ksiąg", d.roznice.przychody_spoza_ksiag, Jednostka.ZL
    )
    trwale = r.dana(
        "koszty_trwale_nkup", "Trwałe wydatki niestanowiące kosztów", d.roznice.koszty_trwale_nkup, Jednostka.ZL
    )
    nkup = r.dana(
        "koszty_nkup_w_roku", "Wydatki niestanowiące kosztów w roku", d.roznice.koszty_nkup_w_roku, Jednostka.ZL
    )
    koszty_lat = r.dana(
        "koszty_z_ksiag_lat_ubieglych",
        "Koszty z ksiąg lat ubiegłych",
        d.roznice.koszty_z_ksiag_lat_ubieglych,
        Jednostka.ZL,
    )
    koszty_spoza = r.dana(
        "koszty_spoza_ksiag", "Koszty spoza ksiąg", d.roznice.koszty_spoza_ksiag, Jednostka.ZL
    )
    przychod_po_zwolnieniach = r.roznica(
        "przychod_po_zwolnieniach",
        "Przychody po odjęciu dochodów wolnych i nieopodatkowanych",
        ksiegi_przychod,
        zwolnione,
        nieopodatkowane,
        przepisy=PODSTAWY,
    )
    przychod = r.suma(
        "przychod", "Przychód z działalności", przychod_po_zwolnieniach, przychody_lat, przychody_spoza,
        przepisy=PODSTAWY,
    )
    koszty_po_nkup = r.roznica(
        "koszty_po_nkup",
        "Koszty po odjęciu wydatków niestanowiących kosztów",
        ksiegi_koszty,
        trwale,
        nkup,
        przepisy=PODSTAWY,
    )
    koszty = r.suma(
        "koszty", "Koszty uzyskania przychodów", koszty_po_nkup, koszty_lat, koszty_spoza, przepisy=PODSTAWY
    )
    dochod = r.roznica("dochod", "Dochód z działalności", przychod, koszty, przepisy=PODSTAWY)
    return r.wynik(przychod, koszty, dochod)


WYBOR_DOCHOD = Wybor[DaneDochoduKsiag](
    klucz="ksiegi.dochod_podatkowy",
    od=OD,
    wiersze=(
        Wiersz(
            gdy=Gdy(forma=(Forma.JDG, Forma.SPOLKA_CYWILNA), ksiega=(Ksiega.KSIEGI_RACHUNKOWE,)),
            regula=dochod_ksiag,
            okno=Okno(OD, None),
        ),
        Brak(
            gdy=Gdy(ksiega=(Ksiega.KPIR, Ksiega.EWIDENCJA_RYCZALTU)),
            stan=Stan.NIE_DOTYCZY,
            kod=KOD_NIE_PROWADZI_KSIAG,
            komunikat="Firma nie prowadzi ksiąg rachunkowych w tym dniu.",
            co_dalej="Jeżeli firma przeszła na księgi rachunkowe, zmień rodzaj księgi w danych firmy.",
            okno=Okno(OD, None),
            przepisy=PODSTAWY,
        ),
        Brak(
            gdy=Gdy(forma=(Forma.SPOLKA_ZOO,)),
            stan=Stan.NIE_DOTYCZY,
            kod=KOD_LICZY_CIT,
            komunikat="Dochód spółki z o.o. liczy rozliczenie CIT.",
            co_dalej="Otwórz rozliczenie CIT.",
            okno=Okno(OD, None),
            przepisy=PODSTAWY,
        ),
    ),
)
