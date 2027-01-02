"""Reguły nabycia z zagranicy: moment WNT (art. 20 ust. 5) i deklaracja nabywcy (art. 99 ust. 8 i 9).

Moment WNT liczy się na dzień dostawy. Deklarację liczy się na ostatni dzień miesiąca, w którym powstał obowiązek.
Firma czynna rozlicza zakupy w JPK, więc jej deklaracja nabywcy się nie składa (`Brak`).
"""

from __future__ import annotations

from eliczydlo.moduly.vat.dane_nabycie import DaneDeklaracjiNabywcy, DaneMomentuWnt
from eliczydlo.moduly.vat.podstawy_nabycie import (
    OD_2027,
    OD_WNT,
    OP_12_5,
    OP_63_1,
    VAT_20_1,
    VAT_20_5,
    VAT_99_8,
    VAT_99_9,
)
from eliczydlo.silnik.firma import StatusVat
from eliczydlo.silnik.kwoty import Zaokraglenie
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Relacja, Rachunek
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Brak, Gdy, Stan, Wiersz, Wybor
from eliczydlo.silnik.kwoty import Jednostka

KODY_ODMOW: tuple[str, ...] = (
    "vat.wnt_faktura_przed_dostawa",
    "vat.nabycie_w_jpk",
)


def moment_wnt(r: Rachunek, d: DaneMomentuWnt) -> Obliczenie:
    # Bez faktury obowiązek powstaje najpóźniej 15. dnia następnego miesiąca.
    najpozniej = r.termin("vat.wnt_najpozniej", d.dostawa).dzien
    if d.faktura is None:
        r.ustal(
            "dzien_obowiazku",
            "Dzień powstania obowiązku",
            najpozniej,
            "Faktury nie wystawiono, więc obowiązek powstaje najpóźniej w terminie.",
            (VAT_20_5,),
        )
        return r.wynik()
    # Faktura wystawiona przed dostawą nie ma jednego skutku, więc program odmawia.
    if r.porownaj_dni(
        "faktura_przed_dostawa",
        "Faktura wystawiona przed dostawą",
        d.faktura,
        Relacja.MNIEJSZE,
        d.dostawa,
        (VAT_20_5,),
    ):
        raise Odmowa(
            kod="vat.wnt_faktura_przed_dostawa",
            komunikat="Fakturę wystawiono przed dostawą.",
            co_dalej="Ustal okres z doradcą.",
            pole="faktura",
            przepisy=(VAT_20_5,),
        )
    if r.porownaj_dni(
        "faktura_do_terminu",
        "Faktura wystawiona do najpóźniejszego dnia",
        d.faktura,
        Relacja.NIE_WIEKSZE,
        najpozniej,
        (VAT_20_5,),
    ):
        dzien = d.faktura
        opis = "Obowiązek powstaje z chwilą wystawienia faktury, bo była wystawiona do najpóźniejszego dnia."
    else:
        dzien = najpozniej
        opis = "Obowiązek powstaje najpóźniej w terminie, bo faktura była wystawiona później."
    r.ustal("dzien_obowiazku", "Dzień powstania obowiązku", dzien, opis, (VAT_20_5,))
    return r.wynik()


WYBOR_MOMENT_WNT = Wybor(
    klucz="vat.moment_wnt",
    od=OD_WNT,
    wiersze=(Wiersz(gdy=Gdy(), regula=moment_wnt, okno=Okno(OD_WNT, None)),),
)


def deklaracja_nabywcy(r: Rachunek, d: DaneDeklaracjiNabywcy) -> Obliczenie:
    # Ust. 8 i 9 wykluczają się: przy WNT opodatkowanym cała deklaracja idzie na VAT-8, inaczej na VAT-9M.
    if not d.podatki and not d.wnt_opodatkowane:
        r.ustal("dokument", "Deklaracja do złożenia", "BRAK", "Nie ma podatku do rozliczenia.", (VAT_99_9,))
        suma = r.zero("suma_podatku", "Podatek z nabyć", "Brak nabyć w miesiącu.", (VAT_99_9,))
        do_zaplaty = r.zero("do_zaplaty", "Do zapłaty", "Brak nabyć w miesiącu.", (OP_63_1,))
        return r.wynik(suma, do_zaplaty)
    dokument = "VAT_8" if d.wnt_opodatkowane else "VAT_9M"
    podstawa = VAT_99_8 if d.wnt_opodatkowane else VAT_99_9
    r.ustal("dokument", "Deklaracja do złożenia", dokument, "Rodzaj deklaracji zależy od WNT.", (podstawa,))
    kwoty = tuple(r.dana(f"podatek.{i}", f"Podatek z nabycia {i + 1}", p, Jednostka.ZL) for i, p in enumerate(d.podatki))
    suma = r.suma("suma_podatku", "Podatek z nabyć", *kwoty, przepisy=(podstawa,))
    do_zaplaty = r.zaokraglij("do_zaplaty", "Do zapłaty", suma, Zaokraglenie.ZLOTY_OD_50_GR, (OP_63_1,))
    return r.wynik(suma, do_zaplaty)


# Dla firmy zwolnionej deklarację nabywcy składa się zawsze, bo nie rozlicza jej w JPK.
DEKLARACJA_NABYWCY = Wybor(
    klucz="vat.deklaracja_nabywcy",
    od=OD_2027,
    wiersze=(
        Wiersz(gdy=Gdy(vat=(StatusVat.ZWOLNIONY,)), regula=deklaracja_nabywcy, okno=Okno(OD_2027, None)),
        Brak(
            gdy=Gdy(vat=(StatusVat.CZYNNY,)),
            stan=Stan.NIE_DOTYCZY,
            kod="vat.nabycie_w_jpk",
            komunikat="Czynny podatnik rozlicza zakupy z zagranicy w JPK.",
            co_dalej="Sprawdź plik JPK za ten miesiąc.",
            okno=Okno(OD_2027, None),
            przepisy=(VAT_99_9,),
        ),
    ),
)

WYBORY = (WYBOR_MOMENT_WNT, DEKLARACJA_NABYWCY)
