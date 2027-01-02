"""Przeniesienie księgi KPiR i spisów ze starej bazy (N03-1-13).

Wpis KPiR idzie do `kpir_wpis` i kwot w `kpir_wpis_kwota`. Źródło wpisu wynika z pary (`zrodlo_typ`, `zrodlo_id`):
faktury i odpisy mają swoje wiersze, a wpis bez dowodu jest ręczny. Wpis z kwotą w kolumnie 9 do 15 dostaje po jednym
wierszu kwoty na kolumnę. Kolumny 11 i 16 to sumy, więc się nie przenoszą.

Spisy: początkowy, końcowy i miesięczny idą do `remanent`, a pozycje do `remanent_pozycja`.

Wyłączenie ze składki, które wskazuje środek trwały, czeka na N03-2-1. Ten moduł nie zgaduje jego nowego numeru,
tylko zgłasza odmowę, żeby przeniesienie nie zgubiło wyłączenia po cichu.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal

from eliczydlo.przeniesienie import wartosci as odczyt
from eliczydlo.przeniesienie.budowa import CO_DALEJ_OBCY_PODMIOT
from eliczydlo.przeniesienie.cel import Cel, Pochodzenie
from eliczydlo.przeniesienie.ladowanie import Faza, Ladowanie
from eliczydlo.przeniesienie.wartosci import ZlaWartosc, wiersz_starej
from eliczydlo.przeniesienie.zrodlo import Zrodlo
from eliczydlo.silnik.baza.klasy import SqlWartosc

TABELA_WPISU = "kpir_wpis"
TABELA_KWOT = "kpir_wpis_kwota"
TABELA_PODMIOTU = "podmiot"
TABELA_REMANENTU = "remanent"
TABELA_POZYCJI = "remanent_pozycja"
TABELA_WYLACZEN = "kwota_wpisana"
KOD_WYLACZENIA_SRODKA = "kpir.wylaczenie_czeka_na_srodek"
CO_DALEJ_WYLACZENIA = (
    "Przeniesienie wyłączenia ze składki, które wskazuje środek trwały, zależy od kroku N03-2-1. "
    "Stary plik zostaje bez zmian, a przeniesienie trzeba ponowić po tym kroku."
)
# Kolumny starej księgi 9 do 15 i ich kody znaczenia w `kpir_wpis_kwota`. 11 i 16 to sumy, więc ich nie ma.
KOLUMNY_KWOT: Mapping[str, str] = {
    "kol9_wartosc_sprzedanych_towarow": "sprzedaz",
    "kol10_pozostale_przychody": "pozostale_przychody",
    "kol12_zakup_towarow": "zakup_towarow",
    "kol13_koszty_uboczne_zakupu": "koszty_uboczne",
    "kol14_wynagrodzenia": "wynagrodzenia",
    "kol15_pozostale_wydatki": "pozostale_wydatki",
}
# Stara para (zrodlo_typ, zrodlo_id) na nowe źródło z `ZrodloWpisu`. Nieznana para to sprawa, nie domysł.
ZRODLA: Mapping[str, str] = {
    "faktura_sprzedazy": "faktura_sprzedazy",
    "faktura_zakupu": "faktura_zakupu",
    "dowod_wewnetrzny": "reczny",
    "odpis_amortyzacyjny": "odpis",
}
KOD_ZRODLA = "kpir.stare_zrodlo"
WYBORY_ZRODLA = ("reczny", "zbycie_przychod", "zbycie_koszt")
OPIS_ZRODLA = "Nie wiadomo, z czego powstał wpis. Stary program nie zapisał pary źródła, którą nowy program zna."
KOD_SPISU_BEZ_ROZPOZNANIA = "kpir.spis_nierozpoznany"
KOD_STARA_POPRAWA = "kpir.stara_poprawa_bez_kolumny"
WYBORY_POPRAWY = ("zakup_towarow", "koszty_uboczne", "wynagrodzenia", "pozostale_wydatki")
# Spisy w starej bazie nazywa `typ`, a nowa ma rodzaj. Mapa obejmuje tylko znane nazwy, reszta to sprawa.
RODZAJE_SPISU: Mapping[str, str] = {"poczatkowy": "poczatek_roku", "koncowy": "koniec_roku", "miesieczny": "miesieczny"}


def ksiega(z: Zrodlo, c: Cel) -> None:
    """Wpisy KPiR z kwotami i źródłem. Wpis obcego podmiotu to odmowa, a nie cicha zmiana."""
    podmiot = _entity_id_podmiotu(z)
    natura = _natura_wpisow(z)
    for w in sorted(z.wiersze("kpir_wpis"), key=lambda r: _nr(r["id"])):
        nr = _nr(w["id"])
        zrodla = (Pochodzenie("kpir_wpis", str(nr)),)
        with wiersz_starej(c, "kpir_wpis", w["id"]):
            _wpis(c, zrodla, nr, w, podmiot, natura.get(nr))


def _natura_wpisow(z: Zrodlo) -> dict[int, int]:
    """Wynagrodzenie w naturze po numerze wpisu starego programu. Stary program trzyma je w osobnej tabeli.

    Dwie naturę w jednym wpisie to błąd starego programu, więc zgłasza się go jako błąd wartości, a nie sumuje.
    """
    wynik: dict[int, int] = {}
    for w in z.wiersze("wynagrodzenie_natura"):
        wpis = _nr(w["kpir_wpis_id"])
        grosze = odczyt.kwota_gr_lub_brak("kwota", w["kwota"])
        if grosze is None:
            continue
        if wpis in wynik:
            raise ZlaWartosc("kpir_wpis_id", wpis, "jedna wartość natury na wpis")
        wynik[wpis] = grosze
    return wynik


def _wpis(
    c: Cel,
    zrodla: tuple[Pochodzenie, ...],
    nr: int,
    w: Mapping[str, object],
    podmiot: str | None,
    natura: int | None,
) -> None:
    entity = odczyt.tekst(w["entity_id"])
    if entity and entity != podmiot:
        c.odmowa("przeniesienie.obcy_podmiot", zrodla, "Wpis należy do innego podmiotu niż ten przenoszony.", CO_DALEJ_OBCY_PODMIOT)
        return
    zrodlo = _zrodlo(c, zrodla, w)
    if zrodlo is None:
        return
    data = odczyt.data("data_zdarzenia", w["data_zdarzenia"])
    reczny = zrodlo == "reczny"
    wiersz: dict[str, SqlWartosc] = {
        "rok": odczyt.calkowita("rok", w["rok"]),
        "lp": odczyt.calkowita("lp", w["lp"]),
        "data_ujecia": data.isoformat(),
        "opis": _opis(w["kol8_opis"]),
        "rodzaj_zapisu": "pierwotny",
        "rodzaj_dowodu": "dowod_wewnetrzny" if reczny else "faktura",
        "zrodlo": zrodlo,
        "zrodlo_id": None if reczny else odczyt.calkowita_lub_brak("zrodlo_id", w["zrodlo_id"]),
        "czesc": 1,
        "kasowa": 0,
        "w_tym_natura_gr": natura,
        "numer_dowodu": odczyt.tekst(w["kol4_nr_dowodu"]),
        "numer_ksef": odczyt.tekst(w["kol3_nr_ksef"]),
        "uwagi": odczyt.tekst(w["kol19_uwagi"]),
    }
    nowe_id = c.wstaw(TABELA_WPISU, wiersz, zrodla=zrodla, id=nr)
    for kolumna_stara, kod in KOLUMNY_KWOT.items():
        grosze = odczyt.kwota_gr_lub_brak(kolumna_stara, w[kolumna_stara])
        if grosze is None or grosze == 0:
            continue
        c.wstaw(TABELA_KWOT, {"wpis_id": nowe_id, "kolumna": kod, "kwota_gr": grosze}, zrodla=zrodla)


def _zrodlo(c: Cel, zrodla: tuple[Pochodzenie, ...], w: Mapping[str, object]) -> str | None:
    """Źródło z pary starego programu. Pusta para to wpis ręczny, znana tłumaczy się, nieznana to sprawa."""
    stara = odczyt.tekst(w["zrodlo_typ"])
    if stara is None or stara == "":
        return "reczny"
    if stara in ZRODLA:
        return ZRODLA[stara]
    return c.sprawa(KOD_ZRODLA, zrodla, OPIS_ZRODLA, WYBORY_ZRODLA)


def poprawy(z: Zrodlo, c: Cel) -> None:
    """Poprawy kosztu zakupu: każda z niezerową kwotą to osobny wiersz kwoty w wybranej kolumnie kosztu."""
    for w in sorted(z.wiersze("poprawa_kosztu_zakupu"), key=lambda r: _nr(r["id"])):
        nr = _nr(w["id"])
        zrodla = (Pochodzenie("poprawa_kosztu_zakupu", str(nr)),)
        grosze = odczyt.kwota_gr_lub_brak("kwota", w["kwota"])
        if grosze is None or grosze == 0:
            continue
        wpis_id = c.nowe_id(Pochodzenie("kpir_wpis", str(_nr(w["kpir_wpis_id"]))), TABELA_WPISU)
        if wpis_id is None:
            continue
        # Stary program nie zapisał, w której kolumnie była zmiana. Nowy program pyta o nią przez sprawę.
        kolumna = c.sprawa(
            KOD_STARA_POPRAWA,
            zrodla,
            f"Nie wiadomo, w której kolumnie była zmiana kosztu {Decimal(grosze).scaleb(-2)} zł.",
            WYBORY_POPRAWY,
        )
        if kolumna is None:
            continue
        c.wstaw(TABELA_KWOT, {"wpis_id": wpis_id, "kolumna": kolumna, "kwota_gr": grosze}, zrodla=zrodla)


def spisy(z: Zrodlo, c: Cel) -> None:
    """Spisy: nagłówek `remanent` z rodzajem, potem pozycje w `remanent_pozycja` wskazujące nagłówek."""
    for w in sorted(z.wiersze("remanent"), key=lambda r: _nr(r["id"])):
        nr = _nr(w["id"])
        zrodla = (Pochodzenie("remanent", str(nr)),)
        with wiersz_starej(c, "remanent", w["id"]):
            rodzaj = _rodzaj_spisu(c, zrodla, w)
            if rodzaj is None:
                continue
            c.wstaw(
                TABELA_REMANENTU,
                {
                    "rok": odczyt.calkowita("rok", w["rok"]),
                    "dzien": odczyt.data("data", w["data"]).isoformat(),
                    "rodzaj": rodzaj,
                    "rodzaj_zapisu": "pierwotny",
                },
                zrodla=zrodla,
                id=nr,
            )
    for w in sorted(z.wiersze("pozycja_remanentu"), key=lambda r: _nr(r["id"])):
        nr = _nr(w["id"])
        zrodla = (Pochodzenie("pozycja_remanentu", str(nr)),)
        nowy_remanent = c.nowe_id(Pochodzenie("remanent", str(_nr(w["remanent_id"]))), TABELA_REMANENTU)
        if nowy_remanent is None:
            continue
        with wiersz_starej(c, "pozycja_remanentu", w["id"]):
            c.wstaw(
                TABELA_POZYCJI,
                {
                    "remanent_id": nowy_remanent,
                    "numer": odczyt.calkowita("lp", w["lp"]),
                    "nazwa": odczyt.tekst(w["nazwa"]) or "",
                    "ilosc": odczyt.tekst(w["ilosc"]),
                    "jednostka_miary": odczyt.tekst(w["jm"]),
                    "cena_jednostkowa": odczyt.tekst(w["cena_jednostkowa"]),
                    "wartosc_gr": odczyt.kwota_gr_lub_brak("wartosc", w["wartosc"]),
                    "stawka_vat": odczyt.tekst(w["stawka_vat"]),
                    "zbior": odczyt.tekst(w["zbior"]),
                    "rodzaj_zapisu": "pierwotny",
                },
                zrodla=zrodla,
                id=nr,
            )


def wylaczenia(z: Zrodlo, c: Cel) -> None:
    """Wyłączenia ze składki. Wyłączenie ze środkiem trwałym czeka na N03-2-1, więc zgłasza odmowę, a nie zgaduje numeru."""
    for w in sorted(z.wiersze("wylaczenie_ze_skladki"), key=lambda r: _nr(r["id"])):
        nr = _nr(w["id"])
        zrodla = (Pochodzenie("wylaczenie_ze_skladki", str(nr)),)
        with wiersz_starej(c, "wylaczenie_ze_skladki", w["id"]):
            if w["srodek_trwaly_id"] is not None:
                c.odmowa(KOD_WYLACZENIA_SRODKA, zrodla, "Wyłączenie wskazuje środek trwały, którego nowa kartoteka jeszcze nie ma.", CO_DALEJ_WYLACZENIA)
                continue
            # Bez środka wyłączenie to kwota wpisana z okresem miesiąca i kodem numeru starego wiersza.
            miesiac = odczyt.tekst(w["miesiac"]) or ""
            for rodzaj, kolumna_stara in (("zus.zbycie_przychod_wylaczony", "przychod"), ("zus.zbycie_koszt_wylaczony", "koszt")):
                grosze = odczyt.kwota_gr_lub_brak(kolumna_stara, w[kolumna_stara])
                if grosze is None or grosze == 0:
                    continue
                c.wstaw(
                    TABELA_WYLACZEN,
                    {
                        "rodzaj": rodzaj,
                        "kod": str(nr),
                        "od": f"{miesiac}-01",
                        "do": _koniec_miesiaca(miesiac),
                        "kwota_gr": grosze,
                        "zrodlo": "przeniesione",
                    },
                    zrodla=zrodla,
                )


def _koniec_miesiaca(miesiac: str) -> str:
    """Ostatni dzień miesiąca `RRRR-MM`. Kwota wpisana trzyma okres jako dwie daty, więc koniec liczy się tu."""
    rok, nr = (int(c) for c in miesiac.split("-"))
    nastepny = date(rok + (nr == 12), nr % 12 + 1, 1)
    return (nastepny - timedelta(days=1)).isoformat()


def _rodzaj_spisu(c: Cel, zrodla: tuple[Pochodzenie, ...], w: Mapping[str, object]) -> str | None:
    """Rodzaj spisu z kolumny `typ` starego programu. Nieznany typ to sprawa, a nie domyślny rodzaj."""
    typ = odczyt.tekst(w["typ"])
    if typ in RODZAJE_SPISU:
        return RODZAJE_SPISU[typ]
    return c.sprawa(
        KOD_SPISU_BEZ_ROZPOZNANIA,
        zrodla,
        f"Nie wiadomo, jaki to spis: stary program zapisał typ {typ!r}.",
        ("poczatek_roku", "koniec_roku", "miesieczny"),
    )


def _opis(wartosc: object) -> str:
    napis = odczyt.tekst(wartosc)
    if napis is None or not napis.strip():
        raise ZlaWartosc("kol8_opis", wartosc, "opis niepusty")
    return napis


def _entity_id_podmiotu(z: Zrodlo) -> str | None:
    wiersz = next(iter(z.wiersze(TABELA_PODMIOTU)), None)
    return None if wiersz is None else odczyt.tekst(wiersz["entity_id"])


def _nr(wartosc: object) -> int:
    if isinstance(wartosc, bool) or not isinstance(wartosc, int):
        raise ValueError(f"Numer {wartosc!r} powinien być liczbą całkowitą.")
    return wartosc


LADOWANIE: tuple[Ladowanie, ...] = (
    Ladowanie(faza=Faza.ZAPISY, funkcja=ksiega),
    Ladowanie(faza=Faza.ZAPISY, funkcja=poprawy),
    Ladowanie(faza=Faza.ZAPISY, funkcja=spisy),
    Ladowanie(faza=Faza.ZAPISY, funkcja=wylaczenia),
)
