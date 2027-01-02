"""Składki do odliczenia: społeczne od dochodu (art. 26 ust. 1 pkt 2) i zdrowotna od dochodu liniowego (art. 30c ust. 2 pkt 2)."""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.pit.dane_skladki import DaneSpolecznych, DaneZdrowotnej
from eliczydlo.moduly.pit.podstawy import (
    PIT_26_1_2A,
    PIT_26_1_2A_UE,
    PIT_26_13A,
    PIT_26_13B,
    PIT_26_13C,
    PIT_30C_2_1,
    PIT_30C_2_2,
    PIT_30C_3,
)
from eliczydlo.moduly.pit.reguly_wspolne import brak_nie_osoba, brak_ryczalt, brak_spolka, f_osoba
from eliczydlo.silnik.firma import Opodatkowanie
from eliczydlo.silnik.kwoty import Jednostka
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Rachunek
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Brak, Gdy, Podmiot, Stan, Wiersz, Wybor

# Składki do odliczenia działają od 1 stycznia 2026 r., tak jak reguły podatku rocznego.
OD = date(2026, 1, 1)

KODY_ODMOW: tuple[str, ...] = (
    "pit.skladki_brak_odpowiedzi",
    "pit.skladki_wiecej_niz_zaplacone",
    "pit.zdrowotna_na_skali",
)


def _przepisy_spolecznych(r: Rachunek) -> tuple[Podstawa, ...]:
    # Liniowy płaci od dochodu pomniejszonego o składki, więc wzór dokłada art. 30c ust. 2 pkt 1 i ust. 3.
    wspolne: tuple[Podstawa, ...] = (PIT_26_1_2A, PIT_26_1_2A_UE, PIT_26_13A, PIT_26_13B, PIT_26_13C)
    if r.cechy.opodatkowanie is Opodatkowanie.LINIOWY:
        return (*wspolne, PIT_30C_2_1, PIT_30C_3)
    return wspolne


def odliczenie_spolecznych(r: Rachunek, d: DaneSpolecznych) -> Obliczenie:
    przepisy = _przepisy_spolecznych(r)
    if d.zagraniczne > 0 and d.wymiana_informacji is None:
        raise Odmowa(
            kod="pit.skladki_brak_odpowiedzi",
            komunikat="Podaj, czy umowa z tym państwem pozwala polskiemu urzędowi uzyskać informacje podatkowe.",
            co_dalej="Sprawdź umowę o unikaniu podwójnego opodatkowania.",
            pole="wymiana_informacji",
        )
    wlasne = r.dana("wlasne", "Składki własne", d.wlasne, Jednostka.ZL)
    wspolpracujace = r.dana("za_wspolpracujacych", "Składki za współpracujących", d.za_wspolpracujacych, Jednostka.ZL)
    zagraniczne = r.dana("zagraniczne", "Składki zagraniczne obowiązkowe", d.zagraniczne, Jednostka.ZL)
    wylaczone = r.dana("zagraniczne_wylaczone", "Składki zagraniczne wyłączone", d.zagraniczne_wylaczone, Jednostka.ZL)
    zwolnione = r.dana(
        "od_dochodu_zwolnionego", "Składki od dochodu zwolnionego", d.od_dochodu_zwolnionego, Jednostka.ZL
    )
    juz = r.dana("juz_rozliczone", "Składki już rozliczone w księgach", d.juz_rozliczone, Jednostka.ZL)
    zwrocone = r.dana("zwrocone", "Składki zwrócone", d.zwrocone, Jednostka.ZL)
    if d.wymiana_informacji is False:
        # Bez wymiany informacji urząd nie sprawdzi składek zagranicznych, więc ich nie odlicza się (ust. 13c).
        zagraniczne_uznane = r.zero(
            "zagraniczne_uznane", "Składki zagraniczne uznane", "brak wymiany informacji z tym państwem",
            (PIT_26_13C,),
        )
    else:
        zagraniczne_uznane = r.roznica(
            "zagraniczne_uznane", "Składki zagraniczne uznane", zagraniczne, wylaczone, przepisy=przepisy
        )
    krajowe_przed = r.suma(
        "wlasne_i_wspolpracujacych", "Składki własne i za współpracujących", wlasne, wspolpracujace,
        przepisy=przepisy,
    )
    krajowe = r.roznica("krajowe", "Składki krajowe", krajowe_przed, zwolnione, przepisy=przepisy)
    razem = r.suma("razem", "Składki krajowe i zagraniczne uznane", krajowe, zagraniczne_uznane, przepisy=przepisy)
    po_rozliczeniach = r.roznica(
        "po_rozliczeniach", "Składki po odjęciu rozliczonych i zwróconych", razem, juz, zwrocone, przepisy=przepisy
    )
    zero = r.zero("zero", "Zero", "odliczenie składek nie może być ujemne", przepisy)
    odliczenie = r.wieksza(
        "odliczenie", "Składki społeczne do odliczenia", po_rozliczeniach, zero, przepisy=przepisy
    )
    return r.wynik(krajowe, zagraniczne_uznane, odliczenie)


def odliczenie_zdrowotnej(r: Rachunek, d: DaneZdrowotnej) -> Obliczenie:
    przepisy: tuple[Podstawa, ...] = (PIT_30C_2_2, PIT_30C_3)
    if d.w_kosztach + d.odliczone_przy_innej_formie + d.zwrocone > d.zaplacone:
        raise Odmowa(
            kod="pit.skladki_wiecej_niz_zaplacone",
            komunikat="Składki w kosztach, odliczone i zwrócone są wyższe od zapłaconych.",
            co_dalej="Popraw kwoty.",
            pole="zaplacone",
        )
    zaplacone = r.dana("zaplacone", "Składki zdrowotne zapłacone", d.zaplacone, Jednostka.ZL)
    w_kosztach = r.dana("w_kosztach", "Składki zdrowotne w kosztach", d.w_kosztach, Jednostka.ZL)
    inna_forma = r.dana(
        "odliczone_przy_innej_formie", "Składki odliczone przy innej formie", d.odliczone_przy_innej_formie, Jednostka.ZL
    )
    zwrocone = r.dana("zwrocone", "Składki zwrócone", d.zwrocone, Jednostka.ZL)
    wolne = r.roznica(
        "wolne", "Składki wolne od kosztów, innej formy i zwrotów", zaplacone, w_kosztach, inna_forma, zwrocone,
        przepisy=przepisy,
    )
    limit = r.przepis("pit.zdrowotna_limit_odliczenia")
    miejsce = r.roznica("miejsce_w_limicie", "Miejsce w limicie", limit, w_kosztach, przepisy=przepisy)
    mniejsza = r.mniejsza("mniejsza", "Mniejsza z wolnej składki i miejsca w limicie", wolne, miejsce, przepisy=przepisy)
    zero = r.zero("zero", "Zero", "odliczenie składki nie może być ujemne", przepisy)
    odliczenie = r.wieksza("odliczenie", "Składka zdrowotna do odliczenia", mniejsza, zero, przepisy=przepisy)
    return r.wynik(odliczenie)


def _brak_zdrowotnej_na_skali() -> Brak:
    # Na skali składka zdrowotna nie obniża podatku, więc program nie liczy jej odliczenia.
    return Brak(
        gdy=Gdy(opodatkowanie=(Opodatkowanie.SKALA,)),
        stan=Stan.NIE_DOTYCZY,
        kod="pit.zdrowotna_na_skali",
        komunikat="Na skali składki zdrowotnej nie odlicza się od dochodu ani od podatku.",
        co_dalej="Nic nie musisz robić. Program nie obniży podatku o tę składkę.",
        okno=Okno(OD, None),
    )


ODLICZENIE_SPOLECZNYCH = Wybor[DaneSpolecznych](
    klucz="pit.odliczenie_spolecznych",
    od=OD,
    wiersze=f_osoba(OD, odliczenie_spolecznych, odliczenie_spolecznych, None),
    dotyczy=(Podmiot.FIRMA, Podmiot.WSPOLNIK),
)

ODLICZENIE_ZDROWOTNEJ = Wybor[DaneZdrowotnej](
    klucz="pit.odliczenie_zdrowotnej",
    od=OD,
    wiersze=(
        Wiersz(Gdy(opodatkowanie=(Opodatkowanie.LINIOWY,)), odliczenie_zdrowotnej, Okno(OD, None)),
        _brak_zdrowotnej_na_skali(),
        brak_ryczalt(OD),
        brak_spolka(OD),
        brak_nie_osoba(OD),
    ),
    dotyczy=(Podmiot.FIRMA, Podmiot.WSPOLNIK),
)

WYBORY: tuple[Wybor[DaneSpolecznych] | Wybor[DaneZdrowotnej], ...] = (
    ODLICZENIE_SPOLECZNYCH,
    ODLICZENIE_ZDROWOTNEJ,
)
