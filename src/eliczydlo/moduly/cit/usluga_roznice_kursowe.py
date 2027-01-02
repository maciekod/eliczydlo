"""Usługa różnic kursowych CIT: metoda na dzień, ujęcie różnicy zrealizowanej, korekta wyceny i przejście metody.

Zapis różnic idzie przez `usluga_roznice` (N09-2-1), a oświadczenie o metodzie przez `rdzen.usluga_zapisy`.
Kurs średni bierze się z dnia `cit.kurs_dzien` przez `pobierz_kurs`, czyli z ostatniej tabeli NBP nie późniejszej niż ten dzień.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from eliczydlo.moduly.cit import usluga_roznice
from eliczydlo.moduly.cit.dane_roznice import (
    CharakterRoznicy,
    DodajNkup,
    DodajRoznice,
    KategoriaNkup,
    RodzajRoznicy,
    ZapisanaRoznica,
)
from eliczydlo.moduly.cit.dane_roznice_kursowe import (
    DaneKorektyWyceny,
    DaneRoznicyKursowej,
    DaneWyboruMetody,
    MetodaNaDzien,
    MetodaRoznic,
    PokazMetode,
    PrzejscieMetody,
    UjmijRozniceKursowa,
    ZdarzenieKursowe,
    ZrodloKursu,
)
from eliczydlo.moduly.cit.podstawy import CIT_9B_3, CIT_15A_6
from eliczydlo.moduly.cit.reguly_roznice_kursowe import (
    KOREKTA_WYCENY_WALUT,
    METODA_ROZNIC_KURSOWYCH,
    ROZNICA_KURSOWA,
)
from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.moduly.rdzen.dane_kurs import PobierzKurs
from eliczydlo.moduly.rdzen.usluga import pobierz_kurs
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie

# Oświadczenie o metodzie: rodzaj z przyjętą nazwą, kod stały dla całej metody, bez osoby (metoda dotyczy spółki).
RODZAJ_METODY = "cit_metoda_kursowa"
KOD_METODY = "metoda"

# `cit.kurs_brak` i `cit.kurs_metoda_rachunkowa` z opisu kroku. `cit.kurs_brak_metody` to rezygnacja bez czynnej metody.
KODY_ODMOW: tuple[str, ...] = ("cit.kurs_brak", "cit.kurs_metoda_rachunkowa", "cit.kurs_brak_metody")

_SRODKI_I_POZYCZKI = frozenset(
    {ZdarzenieKursowe.SRODKI_WLASNE, ZdarzenieKursowe.POZYCZKA_UDZIELONA, ZdarzenieKursowe.POZYCZKA_OTRZYMANA}
)
_PRZEPISY_METODY = (CIT_9B_3,)
_PRZEPISY_ROZNICY = (CIT_15A_6,)


def metoda_na_dzien(k: Kontekst, dzien: date) -> MetodaRoznic:
    # Czynne oświadczenie wybiera metodę. Bez niego obowiązuje podatkowa (art. 9b ust. 1 pkt 1).
    wartosc = usluga_zapisy.oswiadczenie_na_dzien(k, RODZAJ_METODY, None, dzien)
    if wartosc is None:
        return MetodaRoznic.PODATKOWA
    return MetodaRoznic(wartosc)


def pokaz_metode(k: Kontekst, p: PokazMetode) -> MetodaNaDzien:
    return MetodaNaDzien(dzien=p.dzien, metoda=metoda_na_dzien(k, p.dzien))


def zapisz_metode(k: Kontekst, p: DaneWyboruMetody) -> int:
    policz(
        METODA_ROZNIC_KURSOWYCH,
        p,
        cechy=k.firma.na_dzien(p.poczatek_stosowania),
        na_dzien=p.poczatek_stosowania,
        przepisy=k.przepisy,
    )
    dzis = k.zegar.dzis()
    if p.poczatek_roku_rezygnacji is None:
        return usluga_zapisy.zapisz_oswiadczenie(
            k, RODZAJ_METODY, KOD_METODY, Okres(p.poczatek_stosowania, date.max), p.metoda.value, dzis
        )
    # Rezygnacja zamyka czynne okno na dzień przed rokiem rezygnacji. Oświadczenia nie da się zamknąć, więc
    # czynne cofa się z powodem i zapisuje ponownie z końcem.
    otwarte = [
        o
        for o in usluga_zapisy.oswiadczenia(k, RODZAJ_METODY, Okres(p.poczatek_stosowania, date.max))
        if o.do == date.max
    ]
    if not otwarte:
        raise Odmowa(
            "cit.kurs_brak_metody",
            "Nie ma metody rachunkowej, z której można zrezygnować.",
            "Wybierz metodę zamiast rezygnacji.",
            pole="poczatek_roku_rezygnacji",
            przepisy=_PRZEPISY_METODY,
        )
    for o in otwarte:
        usluga_zapisy.cofnij_oswiadczenie(k, o.id, f"Rezygnacja z metody od {p.poczatek_roku_rezygnacji:%d.%m.%Y}.")
    return usluga_zapisy.zapisz_oswiadczenie(
        k,
        RODZAJ_METODY,
        KOD_METODY,
        Okres(p.poczatek_stosowania, p.poczatek_roku_rezygnacji - timedelta(days=1)),
        p.metoda.value,
        dzis,
    )


def _sredni(k: Kontekst, waluta: str, dzien_zdarzenia: date) -> Decimal:
    # Dzień kursu wskazuje `cit.kurs_dzien`, a tabela to ostatnia NBP nie późniejsza niż ten dzień.
    dzien_kursu = k.przepisy.termin("cit.kurs_dzien", dzien_zdarzenia).dzien
    return pobierz_kurs(k, PobierzKurs(waluta=waluta, dzien=dzien_kursu)).kurs.kurs


def _dane(k: Kontekst, p: UjmijRozniceKursowa) -> DaneRoznicyKursowej:
    # Kurs początkowy `None` znaczy średni NBP. Dla środków i pożyczek kurs faktyczny jest wymagany.
    if p.kurs_poczatkowy is None:
        if p.zdarzenie in _SRODKI_I_POZYCZKI:
            raise Odmowa(
                "cit.kurs_brak",
                "Nie podano kursu faktycznie zastosowanego.",
                "Wpisz kurs banku albo wybierz kurs średni NBP.",
                pole="kurs_poczatkowy",
                przepisy=_PRZEPISY_ROZNICY,
            )
        poczatkowy = _sredni(k, p.waluta, p.dzien_poczatku)
    else:
        poczatkowy = p.kurs_poczatkowy
    # Brak kursu faktycznego na koniec zgłasza się przed pobraniem średniego, bo to ono jest tu drugą potrzebą.
    if p.zrodlo_koncowego is ZrodloKursu.FAKTYCZNY and p.kurs_koncowy is None:
        raise Odmowa(
            "cit.kurs_brak",
            "Nie podano kursu faktycznie zastosowanego.",
            "Wpisz kurs banku albo wybierz kurs średni NBP.",
            pole="kurs_koncowy",
            przepisy=_PRZEPISY_ROZNICY,
        )
    sredni_konca = _sredni(k, p.waluta, p.dzien_konca)
    koncowy = p.kurs_koncowy if p.zrodlo_koncowego is ZrodloKursu.FAKTYCZNY and p.kurs_koncowy is not None else sredni_konca
    return DaneRoznicyKursowej(
        zdarzenie=p.zdarzenie,
        waluta=p.waluta,
        kwota_wal=p.kwota_wal,
        dzien_poczatku=p.dzien_poczatku,
        kurs_poczatkowy=poczatkowy,
        dzien_konca=p.dzien_konca,
        kurs_koncowy=koncowy,
        zrodlo_koncowego=p.zrodlo_koncowego,
        kurs_sredni_konca=sredni_konca,
    )


def policz_roznice(k: Kontekst, p: UjmijRozniceKursowa) -> Obliczenie:
    # Wynik reguły bez zapisu. Ujęcie i podgląd czytają ten sam wynik, więc ostrzeżenie o kursie jest takie samo.
    return policz(
        ROZNICA_KURSOWA,
        _dane(k, p),
        cechy=k.firma.na_dzien(p.dzien_konca),
        na_dzien=p.dzien_konca,
        przepisy=k.przepisy,
    )


def ujmij_roznice_kursowa(k: Kontekst, p: UjmijRozniceKursowa) -> tuple[ZapisanaRoznica, ...]:
    # Przy metodzie rachunkowej różnice biorą się z ksiąg, więc tej usługi nie wolno użyć.
    if metoda_na_dzien(k, p.dzien_konca) is MetodaRoznic.RACHUNKOWA:
        raise Odmowa(
            "cit.kurs_metoda_rachunkowa",
            "Przy metodzie rachunkowej różnice wynikają z ksiąg.",
            "Popraw zapis w księgach.",
            pole=None,
            przepisy=_PRZEPISY_ROZNICY,
        )
    if p.zaksiegowana_dodatnia < 0 or p.zaksiegowana_ujemna < 0:
        raise Odmowa(
            "cit.kurs_zla_wartosc",
            "Kwoty zaksięgowanej różnicy podaje się bez znaku.",
            "Podaj kwoty dodatnie albo zero.",
            pole="zaksiegowana_dodatnia",
            przepisy=_PRZEPISY_ROZNICY,
        )
    wynik = policz_roznice(k, p)
    przychod = wynik.kwota("przychod").wartosc
    koszt = wynik.kwota("koszt").wartosc
    zapisane: list[ZapisanaRoznica] = []
    # Zrealizowana różnica idzie w całości spoza ksiąg, a zaksięgowana różnica wraca w tę stronę, w którą ją ujęto.
    if przychod > 0:
        zapisane.append(
            usluga_roznice.dodaj_roznice(
                k,
                DodajRoznice(
                    rodzaj=RodzajRoznicy.PRZYCHOD_PODATKOWY_SPOZA_KSIAG,
                    zrodlo=p.zrodlo,
                    kategoria=None,
                    data_ujecia=p.dzien_konca,
                    kwota=przychod,
                    opis=p.opis,
                    dekret_id=p.dekret_id,
                ),
            )
        )
    if koszt > 0:
        zapisane.append(
            usluga_roznice.dodaj_roznice(
                k,
                DodajRoznice(
                    rodzaj=RodzajRoznicy.KOSZT_PODATKOWY_SPOZA_KSIAG,
                    zrodlo=p.zrodlo,
                    kategoria=None,
                    data_ujecia=p.dzien_konca,
                    kwota=koszt,
                    opis=p.opis,
                    dekret_id=p.dekret_id,
                ),
            )
        )
    if p.zaksiegowana_dodatnia > 0:
        zapisane.append(
            usluga_roznice.dodaj_roznice(
                k,
                DodajRoznice(
                    rodzaj=RodzajRoznicy.PRZYCHOD_NIEPODATKOWY,
                    zrodlo=p.zrodlo,
                    kategoria=None,
                    data_ujecia=p.dzien_konca,
                    kwota=p.zaksiegowana_dodatnia,
                    opis=p.opis,
                    charakter=CharakterRoznicy.TRWALY,
                    dekret_id=p.dekret_id,
                ),
            )
        )
    if p.zaksiegowana_ujemna > 0:
        zapisane.append(
            usluga_roznice.nkup_dodaj(
                k,
                DodajNkup(
                    kategoria=KategoriaNkup.ROZNICA_KURSOWA,
                    zrodlo=p.zrodlo,
                    charakter=CharakterRoznicy.TRWALY,
                    data_ujecia=p.dzien_konca,
                    kwota=p.zaksiegowana_ujemna,
                    kwota_wyjatku=None,
                    opis=p.opis,
                    rok_ujecia_w_ksiegach=None,
                    dekret_id=p.dekret_id,
                ),
            )
        )
    return tuple(zapisane)


def korekta_wyceny_walut(k: Kontekst, okres: Okres, rok: Okres) -> Obliczenie:
    # Import leniwy, bo księgi wołają podatki, a odwrotny import zamknąłby cykl.
    from eliczydlo.moduly.ksiegi import usluga as usluga_ksiegi

    wycena = usluga_ksiegi.wycena_w_wyniku(k, okres)
    dane = DaneKorektyWyceny(
        metoda=metoda_na_dzien(k, rok.od),
        wycena_przychody=wycena.wycena_przychody,
        wycena_koszty=wycena.wycena_koszty,
        odwrocenie_przychody=wycena.odwrocenie_przychody,
        odwrocenie_koszty=wycena.odwrocenie_koszty,
    )
    return policz(KOREKTA_WYCENY_WALUT, dane, cechy=k.firma.na_dzien(rok.do), na_dzien=rok.do, przepisy=k.przepisy)


def zapisz_przejscie(k: Kontekst, p: PrzejscieMetody) -> tuple[ZapisanaRoznica, ...]:
    # Naliczone różnice z ksiąg na ostatni dzień roku wchodzą do przychodów albo kosztów spoza ksiąg pierwszego dnia roku.
    if p.dodatnie < 0 or p.ujemne < 0:
        raise Odmowa(
            "cit.kurs_zla_wartosc",
            "Kwoty naliczonej różnicy podaje się bez znaku.",
            "Podaj kwoty dodatnie albo zero.",
            pole="dodatnie",
            przepisy=_PRZEPISY_METODY,
        )
    dzien_ujecia = p.rok_koniec + timedelta(days=1)
    zapisane: list[ZapisanaRoznica] = []
    if p.dodatnie > 0:
        zapisane.append(
            usluga_roznice.dodaj_roznice(
                k,
                DodajRoznice(
                    rodzaj=RodzajRoznicy.PRZYCHOD_PODATKOWY_SPOZA_KSIAG,
                    zrodlo=p.zrodlo,
                    kategoria=None,
                    data_ujecia=dzien_ujecia,
                    kwota=p.dodatnie,
                    opis="Przejście na metodę podatkową: naliczona dodatnia różnica kursowa",
                ),
            )
        )
    if p.ujemne > 0:
        zapisane.append(
            usluga_roznice.dodaj_roznice(
                k,
                DodajRoznice(
                    rodzaj=RodzajRoznicy.KOSZT_PODATKOWY_SPOZA_KSIAG,
                    zrodlo=p.zrodlo,
                    kategoria=None,
                    data_ujecia=dzien_ujecia,
                    kwota=p.ujemne,
                    opis="Przejście na metodę podatkową: naliczona ujemna różnica kursowa",
                ),
            )
        )
    return tuple(zapisane)
