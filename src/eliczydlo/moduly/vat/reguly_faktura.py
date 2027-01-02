"""Reguły terminu wpłaty VAT za okres (art. 103 ustawy o VAT). Każda reguła liczy na dzień `r.dzien`,
czyli ostatni dzień miesiąca powstania obowiązku."""

from __future__ import annotations

from eliczydlo.moduly.vat.dane_faktura import DaneWplaty
from eliczydlo.moduly.vat.podstawy_faktura import D0, OP_12_5, VAT_103_1, VAT_103_1A
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Rachunek
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Gdy, Wiersz, Wybor


def termin_wplaty(r: Rachunek, d: DaneWplaty) -> Obliczenie:
    # Pierwszy miesiąc kwartału po utracie prawa płaci się 25. dnia po drugim miesiącu, nie po pierwszym (ust. 1a).
    if d.pierwszy_miesiac_po_utracie:
        termin = r.termin("vat.termin_wplaty_pierwszy_miesiac", r.dzien)
        przepis = VAT_103_1A
    else:
        termin = r.termin("vat.termin_wplaty_miesiac", r.dzien)
        przepis = VAT_103_1
    r.ustal("termin", "Ostatni dzień wpłaty", termin.dzien, "Termin po przesunięciu na dzień roboczy.", (przepis, OP_12_5))
    return r.wynik()


# `Gdy()`, bo art. 103 ust. 1 obejmuje też podmioty z art. 108, czyli zwolnionego, który wystawił fakturę z podatkiem.
TERMIN_WPLATY = Wybor(
    klucz="vat.termin_wplaty",
    od=D0,
    wiersze=(Wiersz(gdy=Gdy(), regula=termin_wplaty, okno=Okno(D0, None)),),
)

WYBORY: tuple[Wybor[DaneWplaty], ...] = (TERMIN_WPLATY,)
