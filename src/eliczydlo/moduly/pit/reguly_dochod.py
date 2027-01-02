"""Dochód z ksiąg firmy i niezapłacone należności przy zaliczce: dochód z KPiR i z ksiąg, oraz zmniejszenie i zwiększenie z art. 44 ust. 17 do 22."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.pit.dane_dochod import DaneDochoduKpir, DaneZlychDlugowZaliczki
from eliczydlo.moduly.pit.dane_zle_dlugi import Strona
from eliczydlo.moduly.pit.podstawy import (
    PIT_24_1,
    PIT_24_2,
    PIT_44_2,
    PIT_44_17,
    PIT_44_18,
    PIT_44_19,
    PIT_44_20,
    PIT_44_21,
    PIT_44_22,
)
from eliczydlo.moduly.pit.reguly_wspolne import brak_kosztow_ryczalt, brak_nie_osoba, brak_ryczalt, brak_spolka
from eliczydlo.silnik.firma import Ksiega, Opodatkowanie
from eliczydlo.silnik.kwoty import Jednostka
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Relacja, Rachunek
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Gdy, Podmiot, Wiersz, Wybor

# Dochód z działalności działa od 1 stycznia 2026 r., tak jak reguły zaliczki tego roku.
OD = date(2026, 1, 1)

# Zmniejszenie i zwiększenie liczy się na podstawie art. 44 ust. 17 do 22, a każda pozycja ma swój ustęp.
_PODSTAWY_NALEZNOSCI: tuple[Podstawa, ...] = (
    PIT_44_17,
    PIT_44_18,
    PIT_44_19,
    PIT_44_20,
    PIT_44_21,
    PIT_44_22,
)


def dochod_kpir(r: Rachunek, d: DaneDochoduKpir) -> Obliczenie:
    return _dochod(r, d, (PIT_24_2, PIT_44_2))


def dochod_z_ksiag(r: Rachunek, d: DaneDochoduKpir) -> Obliczenie:
    return _dochod(r, d, (PIT_24_1,))


def _dochod(r: Rachunek, d: DaneDochoduKpir, podstawy: tuple[Podstawa, ...]) -> Obliczenie:
    przychod = r.dana("przychod", "Przychód firmy", d.przychod, Jednostka.ZL)
    koszty = r.dana("koszty", "Koszty firmy", d.koszty, Jednostka.ZL)
    remanent = r.dana("roznica_remanentu", "Różnica remanentu", d.roznica_remanentu, Jednostka.ZL)
    licznik = r.dana("udzial_licznik", "Udział, licznik", Decimal(d.udzial_licznik), Jednostka.SZTUKI)
    mianownik = r.dana("udzial_mianownik", "Udział, mianownik", Decimal(d.udzial_mianownik), Jednostka.SZTUKI)
    przychod_udzialu = r.proporcja(
        "przychod_udzialu", "Przychód przypadający na podatnika", przychod, licznik, mianownik, podstawy
    )
    koszty_po_remanencie = r.roznica(
        "koszty_po_remanencie", "Koszty po różnicy remanentu", koszty, remanent, przepisy=podstawy
    )
    koszty_udzialu = r.proporcja(
        "koszty_udzialu", "Koszty przypadające na podatnika", koszty_po_remanencie, licznik, mianownik, podstawy
    )
    dochod = r.roznica("dochod", "Dochód", przychod_udzialu, koszty_udzialu, przepisy=podstawy)
    return r.wynik(przychod_udzialu, koszty_udzialu, dochod)


def zle_dlugi_zaliczka(r: Rachunek, d: DaneZlychDlugowZaliczki) -> Obliczenie:
    zmniejszenia: list[Kwota] = []
    zwiekszenia: list[Kwota] = []
    for p in d.pozycje:
        kwota = r.dana(f"kwota.{p.id}", f"Kwota pozycji {p.id}", p.kwota, Jednostka.ZL)
        if not _czynna(r, p.id, p.uregulowano, d.termin_zaliczki):
            continue
        if p.strona is Strona.WIERZYCIEL:
            zmniejszenia.append(kwota)
        else:
            zwiekszenia.append(kwota)
    zmniejszenie = r.suma(
        "zmniejszenie", "Zmniejszenie dochodu o niezapłacone należności", *zmniejszenia,
        przepisy=_PODSTAWY_NALEZNOSCI,
    )
    zwiekszenie = r.suma(
        "zwiekszenie", "Zwiększenie dochodu o niezapłacone zobowiązania", *zwiekszenia,
        przepisy=_PODSTAWY_NALEZNOSCI,
    )
    return r.wynik(zmniejszenie, zwiekszenie)


def _czynna(r: Rachunek, pozycja_id: str, uregulowano: date | None, termin: date) -> bool:
    # Pozycja bez zapłaty zostaje w zaliczce. Zapłata w dniu terminu albo przed nim już ją wyłącza.
    if uregulowano is None:
        r.ustal(
            f"czynna.{pozycja_id}", "Pozycja bez zapłaty", True,
            "Nie ma zapłaty, więc pozycja zmienia dochód.", _PODSTAWY_NALEZNOSCI,
        )
        return True
    return r.porownaj_dni(
        f"czynna.{pozycja_id}", "Zapłata po terminie zaliczki", uregulowano, Relacja.WIEKSZE, termin,
        _PODSTAWY_NALEZNOSCI,
    )


DOCHOD_KPIR = Wybor[DaneDochoduKpir](
    klucz="pit.dochod_kpir",
    od=OD,
    wiersze=(
        Wiersz(
            Gdy(
                ksiega=(Ksiega.KPIR,),
                opodatkowanie=(Opodatkowanie.SKALA, Opodatkowanie.LINIOWY, Opodatkowanie.U_WSPOLNIKOW),
            ),
            dochod_kpir,
            Okno(OD, None),
        ),
        Wiersz(
            Gdy(
                ksiega=(Ksiega.KSIEGI_RACHUNKOWE,),
                opodatkowanie=(Opodatkowanie.SKALA, Opodatkowanie.LINIOWY, Opodatkowanie.U_WSPOLNIKOW),
            ),
            dochod_z_ksiag,
            Okno(OD, None),
        ),
        brak_kosztow_ryczalt(OD),
        brak_nie_osoba(OD),
    ),
    dotyczy=(Podmiot.FIRMA, Podmiot.WSPOLNIK),
)

ZLE_DLUGI_ZALICZKA = Wybor[DaneZlychDlugowZaliczki](
    klucz="pit.zle_dlugi_zaliczka",
    od=OD,
    wiersze=(
        Wiersz(Gdy(opodatkowanie=(Opodatkowanie.SKALA, Opodatkowanie.LINIOWY)), zle_dlugi_zaliczka, Okno(OD, None)),
        brak_ryczalt(OD),
        brak_spolka(OD),
        brak_nie_osoba(OD),
    ),
    dotyczy=(Podmiot.FIRMA, Podmiot.WSPOLNIK),
)

WYBORY: tuple[Wybor[DaneDochoduKpir] | Wybor[DaneZlychDlugowZaliczki], ...] = (
    DOCHOD_KPIR,
    ZLE_DLUGI_ZALICZKA,
)
