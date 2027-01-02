"""Odczyty zasiłków płatnika dla listy płac, DRA, RSA i PIT-11: wypłaty miesiąca, nieobecności do RSA,
składniki listy i wynagrodzenie płatnika. Nic nie zapisuje."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Final

from eliczydlo.moduly.place import baza_nieobecnosci as baza
from eliczydlo.moduly.place.dane_nieobecnosci import KodNieobecnosci, WierszNieobecnosci
from eliczydlo.moduly.place.dane_odczyty import NieobecnoscRsa
from eliczydlo.moduly.place.dane_platnik import DaneWynagrodzeniaPlatnika, Wyplacajacy
from eliczydlo.moduly.place.dane_zasilki_odczyt import (
    GrupaZasilku,
    SkladnikiNieobecnosci,
    ZasilekWyplacony,
    grupa_zasilku,
)
from eliczydlo.moduly.place.reguly_platnik import WYBOR_WYNAGRODZENIA_PLATNIKA
from eliczydlo.moduly.place.usluga_umowy import umowa
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import z_groszy
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.slad import Obliczenie

# Zasiłek płatnika należy do miesiąca wypłaty (art. 46 ust. 2 ustawy systemowej), a nie do miesiąca nieobecności.
SUS_46_2 = Podstawa("DU/1998/887", "art. 46 ust. 2")

# Kody zasiłków, czyli wszystkie kody poza przerwami bez świadczenia.
_KODY_ZASILKOW: Final = (
    KodNieobecnosci.K311,
    KodNieobecnosci.K312,
    KodNieobecnosci.K313,
    KodNieobecnosci.K314,
    KodNieobecnosci.K315,
    KodNieobecnosci.K319,
    KodNieobecnosci.K325,
    KodNieobecnosci.K327,
)

KODY_ODMOW: tuple[str, ...] = (
    "place.zasilek_bez_kwoty",
    "place.zasilek_bez_dnia_wyplaty",
)


def zasilki_wyplacone(k: Kontekst, miesiac: Okres) -> tuple[ZasilekWyplacony, ...]:
    """Czynne zasiłki płatnika z dniem wypłaty w miesiącu, według dnia wypłaty i numeru. Wyrównanie 315 też wchodzi."""
    _sprawdz_bez_dnia(k, miesiac)
    wiersze = _czynne(
        k,
        "z.wyplaca = 'platnik' AND z.data_wyplaty BETWEEN ? AND ?",
        (miesiac.od.isoformat(), miesiac.do.isoformat()),
        "z.data_wyplaty, z.id",
    )
    return tuple(_zasilek(k, w) for w in wiersze)


def nieobecnosci_do_rsa(k: Kontekst, miesiac: Okres) -> tuple[NieobecnoscRsa, ...]:
    """Zasiłki płatnika według miesiąca wypłaty, a przerwy i zasiłki z ZUS według miesiąca nieobecności.

    Okres przerw i zasiłków z ZUS przycina się do miesiąca, bo RSA rozlicza je miesiąc po miesiącu.
    """
    platnika = tuple(_rsa_z_zasilku(z) for z in zasilki_wyplacone(k, miesiac))
    inne = _czynne(
        k,
        '(z.wyplaca IS NULL OR z.wyplaca = \'zus\') AND z."od" <= ? AND z."do" >= ?',
        (miesiac.do.isoformat(), miesiac.od.isoformat()),
        'z."od", z.id',
    )
    return platnika + tuple(_rsa_z_wiersza(k, w, miesiac) for w in inne)


def wynagrodzenie_platnika_za(k: Kontekst, miesiac: Okres) -> Obliczenie:
    """Wynagrodzenie płatnika od zasiłków wypłaconych w miesiącu, bez kodu 314 i bez części podwyższonej.

    Rozliczenie idzie w deklaracji za miesiąc wypłaty, a potrąca się je ze składek tego miesiąca.
    """
    kwoty = tuple(
        z.kwota - z.w_tym_podwyzszenie
        for z in zasilki_wyplacone(k, miesiac)
        if z.kod is not KodNieobecnosci.K314
    )
    return policz(
        WYBOR_WYNAGRODZENIA_PLATNIKA,
        DaneWynagrodzeniaPlatnika(wyplacone=kwoty),
        cechy=k.firma.na_dzien(miesiac.do),
        na_dzien=miesiac.do,
        przepisy=k.przepisy,
    )


def skladniki_nieobecnosci(k: Kontekst, lista_id: int, umowa_id: int) -> SkladnikiNieobecnosci:
    """Składniki zasiłków i nieobecności jednej umowy na liście.

    Zasiłki bierze się z tej listy i z listy wcześniejszej w łańcuchu korekt. Nieobecność 331 i ekwiwalent
    bierze się tylko z tej listy, bo korekta kopiuje te wejścia i ich sumowanie dałoby podwójnie.
    """
    lancuch = baza.lancuch_list(k.conn, lista_id)
    znaki_list = ", ".join("?" for _ in lancuch)
    znaki_kodow = ", ".join("?" for _ in _KODY_ZASILKOW)
    kody = tuple(kod.value for kod in _KODY_ZASILKOW)
    zasilki = _czynne(
        k,
        f"z.umowa_placowa_id = ? AND z.lista_plac_id IN ({znaki_list}) AND z.kod IN ({znaki_kodow})",
        (umowa_id, *lancuch, *kody),
        "z.id",
    )
    macierzynskie = Decimal(0)
    pozostale = Decimal(0)
    for w in zasilki:
        kwota = _kwota(w)
        if grupa_zasilku(w.kod) is GrupaZasilku.MACIERZYNSKI:
            macierzynskie += kwota
        else:
            pozostale += kwota
    return SkladnikiNieobecnosci(
        wynagrodzenie_chorobowe=_suma_grosze(
            k,
            "SELECT COALESCE(SUM(n.w_tym_kwota_gr), 0) FROM lista_plac_nieobecnosc AS n "
            "WHERE n.lista_plac_id = ? AND n.umowa_placowa_id = ?",
            lista_id,
            umowa_id,
        ),
        zasilki_macierzynskie=macierzynskie,
        zasilki_pozostale=pozostale,
        # Ekwiwalent z dniami jest już w brutto listy, więc do składników wchodzi tylko ten z godzinami.
        ekwiwalent=_suma_grosze(
            k,
            "SELECT COALESCE(SUM(e.w_tym_kwota_gr), 0) FROM lista_plac_ekwiwalent AS e "
            "WHERE e.lista_plac_id = ? AND e.umowa_placowa_id = ? AND e.godziny IS NOT NULL",
            lista_id,
            umowa_id,
        ),
    )


def _sprawdz_bez_dnia(k: Kontekst, miesiac: Okres) -> None:
    # Wiersz przeniesiony albo z zatwierdzonej listy, który ma kwotę i nie ma dnia wypłaty, nie da się przypisać do miesiąca.
    # Wiersz z listy roboczej pomija się, bo lista jeszcze się zmienia.
    klucz = _klucz(miesiac.od)
    wiersze = _czynne(
        k,
        "z.wyplaca = 'platnik' AND z.data_wyplaty IS NULL AND z.kwota_gr IS NOT NULL AND "
        "(z.przeniesione = 1 OR z.lista_plac_id IN (SELECT l.id FROM lista_plac AS l WHERE l.zatwierdzono IS NOT NULL)) AND "
        "(z.miesiac_naleznosci = ? OR z.lista_plac_id IN "
        "(SELECT l.id FROM lista_plac AS l WHERE l.zatwierdzono IS NOT NULL AND substr(l.data_wyplaty, 1, 7) = ?))",
        (klucz, klucz),
        "z.id",
    )
    if wiersze:
        raise Odmowa(
            "place.zasilek_bez_dnia_wyplaty",
            "Zasiłek nie ma dnia wypłaty, więc nie wiadomo, w którym miesiącu go rozliczyć.",
            "Wpisz dzień wypłaty.",
            pole="id",
        )


def _zasilek(k: Kontekst, w: WierszNieobecnosci) -> ZasilekWyplacony:
    kwota = _kwota(w)
    if w.data_wyplaty is None:
        # Zapytanie bierze tylko wiersze z dniem wypłaty, więc brak dnia to błąd programu.
        raise ValueError("Zasiłek z zapytania o wypłaty nie ma dnia wypłaty.")
    return ZasilekWyplacony(
        id=_id(w),
        osoba_id=umowa(k, w.umowa_placowa_id).osoba_id,
        umowa_placowa_id=w.umowa_placowa_id,
        kod=w.kod,
        okres=w.okres,
        dni=w.dni,
        kwota=kwota,
        # Chorobowy i opieka zapisują pole puste, bo nie mają podwyższenia, więc pusta wartość to 0.
        w_tym_podwyzszenie=w.w_tym_podwyzszenie if w.w_tym_podwyzszenie is not None else Decimal(0),
        data_wyplaty=w.data_wyplaty,
        lista_id=w.lista_plac_id,
    )


def _rsa_z_zasilku(z: ZasilekWyplacony) -> NieobecnoscRsa:
    return NieobecnoscRsa(
        id=z.id,
        osoba_id=z.osoba_id,
        umowa_placowa_id=z.umowa_placowa_id,
        kod=z.kod.value,
        okres=z.okres,
        wyplaca=Wyplacajacy.PLATNIK,
        dni=z.dni,
        kwota=z.kwota,
    )


def _rsa_z_wiersza(k: Kontekst, w: WierszNieobecnosci, miesiac: Okres) -> NieobecnoscRsa:
    okres = Okres(max(w.okres.od, miesiac.od), min(w.okres.do, miesiac.do))
    return NieobecnoscRsa(
        id=_id(w),
        osoba_id=umowa(k, w.umowa_placowa_id).osoba_id,
        umowa_placowa_id=w.umowa_placowa_id,
        kod=w.kod.value,
        okres=okres,
        wyplaca=w.wyplaca,
        dni=w.dni,
        kwota=w.kwota,
    )


def _kwota(w: WierszNieobecnosci) -> Decimal:
    if w.kwota is None:
        raise Odmowa(
            "place.zasilek_bez_kwoty",
            "Zasiłek wypłacany przez firmę nie ma kwoty.",
            "Cofnij wpis i dodaj go z kwotą.",
            pole="id",
        )
    return w.kwota


def _id(w: WierszNieobecnosci) -> int:
    if w.id is None:
        raise ValueError("Wiersz zasiłku odczytany z bazy nie ma numeru.")
    return w.id


def _czynne(
    k: Kontekst, warunek: str, parametry: tuple[str | int, ...], porzadek: str
) -> tuple[WierszNieobecnosci, ...]:
    # Warunek filtruje po kolumnach, a czynność sprawdza baza, bo zna reguły cofania wierszy.
    ids: list[tuple[int]] = k.conn.execute(
        f"SELECT z.id FROM {baza.TABELA} AS z WHERE {warunek} ORDER BY {porzadek}", parametry
    ).fetchall()
    wynik: list[WierszNieobecnosci] = []
    for (id_,) in ids:
        if not baza.czynny(k.conn, id_):
            continue
        wiersz = baza.wiersz_po_id(k.conn, id_)
        if wiersz is not None:
            wynik.append(wiersz)
    return tuple(wynik)


def _suma_grosze(k: Kontekst, sql: str, lista_id: int, umowa_id: int) -> Decimal:
    wiersz: tuple[int] = k.conn.execute(sql, (lista_id, umowa_id)).fetchone()
    return z_groszy(wiersz[0])


def _klucz(dzien: date) -> str:
    # Miesiąc należności w bazie to tekst RRRR-MM, więc porównania idą po tekście.
    return f"{dzien.year:04d}-{dzien.month:02d}"
