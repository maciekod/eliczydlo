"""Zaliczka na podatek ze skali i liniowego: próg obowiązku, odliczenia i zaliczka za okres od początku roku."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.pit.dane import DanePodatku
from eliczydlo.moduly.pit.dane_zaliczka import DaneZaliczki
from eliczydlo.moduly.pit.podstawy import PIT_44_3_1, PIT_44_3_3, PIT_44_7A, PIT_44_10, PIT_44_11
from eliczydlo.moduly.pit.reguly_wspolne import brak_nie_osoba, brak_ryczalt, brak_spolka
from eliczydlo.silnik.firma import Opodatkowanie
from eliczydlo.silnik.kwoty import Jednostka
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Brak, Gdy, Podmiot, Stan, Wiersz, Wybor

# Zaliczki liczy program od 1 stycznia 2026 r., tak jak roczny podatek, bo tabele zaczynają się w tym roku.
OD = date(2026, 1, 1)

KOD_ZDROWOTNEJ = "pit.brak_zdrowotnej"
KOD_INNE_ODLICZENIA = "pit.odliczenie_tylko_w_zeznaniu"
KODY_ODMOW: tuple[str, ...] = (KOD_ZDROWOTNEJ, KOD_INNE_ODLICZENIA)
KOD_NIE_TA_FORMA = "pit.zaliczka_nie_ta_forma"


def zaliczka_skali(r: Rachunek, d: DaneZaliczki) -> Obliczenie:
    return _zaliczka(r, d, skala=True)


def zaliczka_liniowej(r: Rachunek, d: DaneZaliczki) -> Obliczenie:
    return _zaliczka(r, d, skala=False)


def _zaliczka(r: Rachunek, d: DaneZaliczki, *, skala: bool) -> Obliczenie:
    dochod = _dochod_zaliczki(r, d)
    odliczenia = _odliczenia(r, d, skala=skala)
    if skala and not _przekracza_prog(r, dochod):
        # Poniżej progu nie ma obowiązku zaliczki, więc podatek od początku roku wynosi zero.
        podstawa = r.zero(
            "podstawa",
            "Podstawa obliczenia podatku",
            "Dochód nie przekracza progu obowiązku zaliczki.",
            (PIT_44_3_1,),
        )
        podatek = r.zero(
            "podatek_od_poczatku_roku",
            "Podatek od początku roku",
            "Dochód nie przekracza progu obowiązku zaliczki.",
            (PIT_44_3_1,),
        )
    else:
        # Import w funkcji, bo roczny podatek jest w pliku reguł, który ten plik też importuje.
        from eliczydlo.moduly.pit.reguly import PODATEK_ROCZNY

        o = r.policz(
            PODATEK_ROCZNY,
            DanePodatku(dochod=dochod.wartosc, inne_dochody=Decimal(0), odliczenia=odliczenia.wartosc),
        )
        podstawa = r.z_obliczenia("podstawa", "Podstawa obliczenia podatku", o, "podstawa")
        podatek = r.z_obliczenia("podatek_od_poczatku_roku", "Podatek od początku roku", o, "podatek")
    zaliczki_poprzednie = r.dana(
        "zaliczki_poprzednie",
        "Zaliczki za wcześniejsze okresy roku",
        d.zaliczki_poprzednie,
        Jednostka.ZL,
    )
    roznica = r.roznica(
        "zaliczka_przed_zerem",
        "Podatek od początku roku minus zaliczki za wcześniejsze okresy",
        podatek,
        zaliczki_poprzednie,
        przepisy=(PIT_44_3_3,),
    )
    r.ustal("zwolniony", "Zwolniony z zaliczek", d.zwolniony, "Zwolnienie z art. 44 ust. 7a.", (PIT_44_7A,))
    r.ustal(
        "caly_okres_zawieszony",
        "Cały okres objęty zawieszeniem",
        d.caly_okres_zawieszony,
        "Zawieszenie działalności na cały okres, art. 44 ust. 10 i 11.",
        (PIT_44_10, PIT_44_11),
    )
    if d.zwolniony:
        zaliczka = r.zero(
            "zaliczka", "Zaliczka za okres", "Zwolnienie z zaliczek: za ten okres nie ma zaliczki.", (PIT_44_7A,)
        )
    elif d.caly_okres_zawieszony:
        zaliczka = r.zero(
            "zaliczka",
            "Zaliczka za okres",
            "Cały okres objęty zawieszeniem: za ten okres nie ma zaliczki.",
            (PIT_44_10, PIT_44_11),
        )
    else:
        zero = r.zero("zero_zaliczki", "Zero", "zaliczka nie może być ujemna", (PIT_44_3_3,))
        zaliczka = r.wieksza("zaliczka", "Zaliczka za okres", roznica, zero, przepisy=(PIT_44_3_3,))
    return r.wynik(podstawa, podatek, zaliczka)


def _dochod_zaliczki(r: Rachunek, d: DaneZaliczki) -> Kwota:
    dochod = r.dana("dochod", "Dochód z działalności od początku roku", d.dochod, Jednostka.ZL)
    zwiekszenie = r.dana(
        "zle_dlugi_zwiekszenie",
        "Zwiększenie podstawy z tytułu złych długów",
        d.zle_dlugi_zwiekszenie,
        Jednostka.ZL,
    )
    zmniejszenie = r.dana(
        "zle_dlugi_zmniejszenie",
        "Zmniejszenie podstawy z tytułu złych długów",
        d.zle_dlugi_zmniejszenie,
        Jednostka.ZL,
    )
    po_zwiekszeniu = r.suma("po_zwiekszeniu", "Dochód po zwiększeniu", dochod, zwiekszenie, przepisy=(PIT_44_3_1,))
    po_zmniejszeniu = r.roznica(
        "po_zmniejszeniu", "Dochód po zmniejszeniu", po_zwiekszeniu, zmniejszenie, przepisy=(PIT_44_3_1,)
    )
    zero = r.zero("zero_dochodu", "Zero", "dochód do zaliczki nie może być ujemny", (PIT_44_3_1,))
    return r.wieksza("dochod_zaliczki", "Dochód do zaliczki", po_zmniejszeniu, zero, przepisy=(PIT_44_3_1,))


def _odliczenia(r: Rachunek, d: DaneZaliczki, *, skala: bool) -> Kwota:
    strata = r.dana("strata_z_lat_ubieglych", "Strata z lat ubiegłych", d.strata_z_lat_ubieglych, Jednostka.ZL)
    spoleczne = r.dana("skladki_spoleczne", "Składki społeczne do odliczenia", d.skladki_spoleczne, Jednostka.ZL)
    if skala:
        trzecie = r.dana("inne_odliczenia", "Pozostałe odliczenia z art. 26 ust. 1", d.inne_odliczenia, Jednostka.ZL)
    else:
        trzecie = _odliczenie_liniowe(r, d)
    return r.suma("odliczenia", "Odliczenia", strata, spoleczne, trzecie, przepisy=(PIT_44_3_3,))


def _odliczenie_liniowe(r: Rachunek, d: DaneZaliczki) -> Kwota:
    # Przy podatku liniowym odlicza się tylko składkę zdrowotną, a pozostałe odliczenia czekają na zeznanie.
    if d.inne_odliczenia != 0:
        raise Odmowa(
            KOD_INNE_ODLICZENIA,
            "Przy podatku liniowym tych kwot nie odlicza się w zaliczce.",
            "Odlicz je w zeznaniu rocznym.",
            pole="inne_odliczenia",
        )
    zdrowotna = d.zdrowotna_do_odliczenia
    if zdrowotna is None:
        raise Odmowa(
            KOD_ZDROWOTNEJ,
            "Podaj składkę zdrowotną do odliczenia. Gdy jej nie zapłacono, wpisz 0.",
            "Uzupełnij wpłaty do ZUS.",
            pole="zdrowotna_do_odliczenia",
        )
    return r.dana("zdrowotna_do_odliczenia", "Składka zdrowotna do odliczenia", zdrowotna, Jednostka.ZL)


def _przekracza_prog(r: Rachunek, dochod: Kwota) -> bool:
    # Obowiązek zaliczki zaczyna się, gdy dochód przekroczy iloraz kwoty zmniejszającej i najniższej stawki skali.
    wiersz = r.wiersz_tabeli("pit.skala", kod="1")
    prog = r.iloraz(
        "prog_obowiazku",
        "Próg obowiązku zaliczki",
        wiersz.kwota("zmniejszenie"),
        wiersz.kwota("stawka"),
        przepisy=(PIT_44_3_1,),
    )
    return r.porownaj(
        "obowiazek_zaliczki",
        "Dochód przekracza próg obowiązku zaliczki",
        dochod,
        Relacja.WIEKSZE,
        prog,
        przepisy=(PIT_44_3_1,),
    )


def _nie_ta_forma(od: date, inna: Opodatkowanie) -> Brak:
    return Brak(
        gdy=Gdy(opodatkowanie=(inna,)),
        stan=Stan.NIE_DOTYCZY,
        kod=KOD_NIE_TA_FORMA,
        komunikat="Ta zaliczka dotyczy innej formy opodatkowania.",
        co_dalej="Sprawdź formę opodatkowania w ustawieniach firmy.",
        okno=Okno(od, None),
    )


ZALICZKA_SKALA = Wybor[DaneZaliczki](
    klucz="pit.zaliczka_skala",
    od=OD,
    wiersze=(
        Wiersz(Gdy(opodatkowanie=(Opodatkowanie.SKALA,)), zaliczka_skali, Okno(OD, None)),
        _nie_ta_forma(OD, Opodatkowanie.LINIOWY),
        brak_ryczalt(OD),
        brak_spolka(OD),
        brak_nie_osoba(OD),
    ),
    dotyczy=(Podmiot.FIRMA, Podmiot.WSPOLNIK),
)

ZALICZKA_LINIOWA = Wybor[DaneZaliczki](
    klucz="pit.zaliczka_liniowa",
    od=OD,
    wiersze=(
        Wiersz(Gdy(opodatkowanie=(Opodatkowanie.LINIOWY,)), zaliczka_liniowej, Okno(OD, None)),
        _nie_ta_forma(OD, Opodatkowanie.SKALA),
        brak_ryczalt(OD),
        brak_spolka(OD),
        brak_nie_osoba(OD),
    ),
    dotyczy=(Podmiot.FIRMA, Podmiot.WSPOLNIK),
)

WYBORY: tuple[Wybor[DaneZaliczki], ...] = (ZALICZKA_SKALA, ZALICZKA_LINIOWA)
