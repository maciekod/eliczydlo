"""Reguły terminu wpłaty VAT za okres (art. 103 ustawy o VAT). Każda reguła liczy na dzień `r.dzien`,
czyli ostatni dzień miesiąca powstania obowiązku."""

from __future__ import annotations

from eliczydlo.moduly.vat.dane_faktura import (
    DaneNieodliczonego,
    DaneWplaty,
    DaneZakazu,
    DaneZaplatyDluznika,
    RodzajNabycia,
)
from eliczydlo.moduly.vat.podstawy import VAT_86_1, VAT_88_1, VAT_88_4
from eliczydlo.moduly.vat.podstawy_faktura import (
    D0,
    OP_12_5,
    VAT_88_1_4_B,
    VAT_88_1_4_C,
    VAT_89B_4,
    VAT_99_7_3,
    VAT_103_1,
    VAT_103_1A,
)
from eliczydlo.silnik.firma import StatusVat
from eliczydlo.silnik.kwoty import Jednostka, Zaokraglenie
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Brak, Gdy, Stan, Wiersz, Wybor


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



# Zakaz odliczenia i podatek naliczony (art. 88 i 86 ustawy o VAT).

_NAZWA_ODLICZENIA = "Podatek z tej usługi można odliczyć"
# Noclegi i gastronomia nie dają prawa do odliczenia (art. 88 ust. 1 pkt 4 lit. b i c). Posiłki dla pasażerów już tak.
_ZAKAZANE_USLUGI = frozenset({RodzajNabycia.NOCLEG, RodzajNabycia.GASTRONOMIA})


def zakaz_odliczenia(r: Rachunek, d: DaneZakazu) -> Obliczenie:
    odliczenie = d.usluga not in _ZAKAZANE_USLUGI
    if odliczenie:
        opis = "Usługa nie jest objęta zakazem odliczenia."
    else:
        opis = "Nocleg albo gastronomia nie daje prawa do odliczenia."
    r.ustal("odliczenie_dozwolone", _NAZWA_ODLICZENIA, odliczenie, opis, (VAT_88_1_4_B, VAT_88_1_4_C))
    return r.wynik()


def _sprawdz_znak(d: DaneNieodliczonego) -> None:
    # Odliczenie ma ten sam znak co podatek z faktury. Zero pasuje do każdego znaku.
    if d.odliczony != 0 and (d.odliczony < 0) != (d.naliczony < 0):
        raise Odmowa(
            kod="vat.odliczenie_zly_znak",
            komunikat="Kwota odliczenia ma inny znak niż podatek z faktury.",
            co_dalej="Popraw kwotę odliczenia.",
            pole="odliczony",
            przepisy=(VAT_86_1,),
        )


def podatek_nieodliczony(r: Rachunek, d: DaneNieodliczonego) -> Obliczenie:
    _sprawdz_znak(d)
    naliczony = r.dana("naliczony", "Podatek naliczony z faktury", d.naliczony, Jednostka.ZL)
    odliczony = r.dana("odliczony", "Odliczony podatek", d.odliczony, Jednostka.ZL)
    # Odliczenie mieści się w podatku: dla korekty z minusem to porównanie po wartości bezwzględnej, a nie po znaku.
    relacja = Relacja.NIE_MNIEJSZE if d.naliczony < 0 else Relacja.NIE_WIEKSZE
    if not r.porownaj("odliczony_w_naliczonym", "Odliczenie mieści się w podatku", odliczony, relacja, naliczony, (VAT_86_1,)):
        raise Odmowa(
            kod="vat.odliczono_za_duzo",
            komunikat="Odliczono więcej, niż wynosi podatek z faktury.",
            co_dalej="Popraw kwotę odliczenia.",
            pole="odliczony",
            przepisy=(VAT_86_1,),
        )
    nieodliczony = r.roznica("nieodliczony", "Podatek nieodliczony", naliczony, odliczony, przepisy=(VAT_88_1,))
    return r.wynik(nieodliczony)


# Dłużnik po zapłacie (art. 89b ust. 4 i art. 99 ust. 7 pkt 3).


def dluznik_po_zaplacie(r: Rachunek, d: DaneZaplatyDluznika) -> Obliczenie:
    # Należność zero to błąd programu: nie ma czego dzielić przez jej wartość.
    if d.naleznosc_skorygowana == 0:
        raise Odmowa(
            kod="vat.brak_korekty_dluznika",
            komunikat="Nie ma korekty, którą można cofnąć.",
            co_dalej="Sprawdź korektę złych długów.",
            pole="naleznosc_skorygowana",
            przepisy=(VAT_89B_4,),
        )
    podatek = r.dana("podatek_skorygowany", "Podatek z korekty złych długów", d.podatek_skorygowany, Jednostka.ZL)
    naleznosc = r.dana("naleznosc_skorygowana", "Należność objęta korektą", d.naleznosc_skorygowana, Jednostka.ZL)
    zaplacono = r.dana("zaplacono", "Zapłacono z tego dnia", d.zaplacono, Jednostka.ZL)
    wczesniej = r.dana("zaplacono_wczesniej", "Wcześniejsze zapłaty tej należności", d.zaplacono_wczesniej, Jednostka.ZL)
    zwiekszono = r.dana(
        "zwiekszono_wczesniej", "Wcześniejsze zwiększenia podatku naliczonego", d.zwiekszono_wczesniej, Jednostka.ZL
    )
    razem = r.suma("zaplacono_razem", "Zapłacono razem", wczesniej, zaplacono, przepisy=(VAT_89B_4,))
    if not r.porownaj(
        "zaplata_w_naleznosci", "Zapłaty mieszczą się w należności", razem, Relacja.NIE_WIEKSZE, naleznosc, (VAT_89B_4,)
    ):
        raise Odmowa(
            kod="vat.zaplata_ponad_naleznosc",
            komunikat="Zapłaty są większe niż należność objęta korektą.",
            co_dalej="Podaj tylko część zapłaty dotyczącą tej faktury.",
            pole="zaplacono",
            przepisy=(VAT_89B_4,),
        )
    udzial = r.iloraz("udzial", "Zapłacona część należności", razem, naleznosc, przepisy=(VAT_89B_4,))
    dokladne = r.iloczyn("zwiekszenie_dokladne", "Zwiększenie z części zapłaconej", podatek, udzial, przepisy=(VAT_89B_4,))
    zwiekszenie_razem = r.zaokraglij(
        "zwiekszenie_razem", "Zwiększenie od wszystkich zapłat", dokladne, Zaokraglenie.GROSZ_OD_POLOWY, (VAT_89B_4,)
    )
    naliczony = r.roznica(
        "zwiekszenie_naliczonego", "Zwiększenie podatku naliczonego", zwiekszenie_razem, zwiekszono, przepisy=(VAT_89B_4,)
    )
    r.ustal(
        "dzien_rozliczenia", "Dzień, który wyznacza okres", d.dzien_zaplaty,
        "Okres uregulowania należności to dzień zapłaty.", (VAT_89B_4,),
    )
    return r.wynik(naliczony)


# Zwolniony nie odlicza podatku (art. 88 ust. 4), więc zakaz dostaje `Brak` z kodem, a nie cichy zero.
# Podatek nieodliczony i korekta dłużnika są `Gdy()`, bo dotyczą także zwolnionego (art. 99 ust. 7 pkt 3).
_BRAK_ZWOLNIONY_ZAKAZ = Brak(
    gdy=Gdy(vat=(StatusVat.ZWOLNIONY,)),
    stan=Stan.NIE_DOTYCZY,
    kod="vat.odliczenie_zwolniony",
    komunikat="Firma zwolniona z VAT nie odlicza podatku.",
    co_dalej="Zapisz zakup w kwocie brutto.",
    okno=Okno(D0, None),
    przepisy=(VAT_88_4,),
)

WYBOR_ZAKAZ_ODLICZENIA = Wybor(
    klucz="vat.zakaz_odliczenia",
    od=D0,
    wiersze=(
        Wiersz(gdy=Gdy(vat=(StatusVat.CZYNNY,)), regula=zakaz_odliczenia, okno=Okno(D0, None)),
        _BRAK_ZWOLNIONY_ZAKAZ,
    ),
)

WYBOR_PODATEK_NIEODLICZONY = Wybor(
    klucz="vat.podatek_nieodliczony",
    od=D0,
    wiersze=(Wiersz(gdy=Gdy(), regula=podatek_nieodliczony, okno=Okno(D0, None)),),
)

WYBOR_DLUZNIK_PO_ZAPLACIE = Wybor(
    klucz="vat.dluznik_po_zaplacie",
    od=D0,
    wiersze=(Wiersz(gdy=Gdy(), regula=dluznik_po_zaplacie, okno=Okno(D0, None)),),
)


WYBORY: tuple[Wybor[DaneWplaty] | Wybor[DaneZakazu] | Wybor[DaneNieodliczonego] | Wybor[DaneZaplatyDluznika], ...] = (
    TERMIN_WPLATY,
    WYBOR_ZAKAZ_ODLICZENIA,
    WYBOR_PODATEK_NIEODLICZONY,
    WYBOR_DLUZNIK_PO_ZAPLACIE,
)
