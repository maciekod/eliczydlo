"""Adapter modułu kpir po stronie nowego silnika: spisy zapisuje `usluga_spis.zapisz_spis`, a dochód i sumy czyta
z `usluga_dochod` (`dochod_roku`, `przychody_i_koszty`).

Kontekst bierze z `porownanie.nowe`. Spis z wartością zapisuje się jako jedna pozycja o ilości 1, bo stary program
zapisuje spis jedną kwotą. Odmowę usługi (`Odmowa`) przy pytaniu porównanie traktuje jak odmowę starego programu.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from eliczydlo.moduly.kpir import usluga_dochod, usluga_spis
from eliczydlo.moduly.kpir.dane_spis import PozycjaSpisu, RodzajSpisu, ZapiszSpis
from eliczydlo.moduly.kpir.dane_wycena import RodzajSkladnika
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.transakcja import transakcja
from porownanie.model import Obserwacja, Pytanie, Rodzaj, Srodowisko, Zdarzenie
from porownanie.nowe import kontekst

if TYPE_CHECKING:
    from eliczydlo.silnik.kontekst import Kontekst

OPERACJA_SPIS_POCZATKOWY = "kpir.spis_poczatkowy_zapisz"
OPERACJA_SPIS_KONCOWY = "kpir.spis_koncowy_zapisz"
PYTANIE_DOCHODU = "kpir.dochod_roku"
PYTANIE_NARASTAJACE = "kpir.przychody_narastajaco"
# Pierwszy dzień, od którego porównanie sumuje przychody i koszty narastająco. Ten sam miesiąc co w `kpir_stary`.
DZIEN_POCZATKU = date(2025, 1, 1)
_GROSZE = Decimal("0.01")


def wykonaj(s: Srodowisko, z: Zdarzenie) -> None:
    if z.operacja == OPERACJA_SPIS_POCZATKOWY:
        _spis(s, z, RodzajSpisu.POCZATEK_ROKU)
    elif z.operacja == OPERACJA_SPIS_KONCOWY:
        _spis(s, z, RodzajSpisu.KONIEC_ROKU)
    else:
        raise ValueError(f"kpir: nowy silnik nie zna operacji {z.operacja}")


def odpowiedz(s: Srodowisko, q: Pytanie) -> tuple[Obserwacja, ...]:
    if q.co == PYTANIE_DOCHODU:
        return _dochod(s, q)
    if q.co == PYTANIE_NARASTAJACE:
        return _narastajaco(s, q)
    return tuple(Obserwacja(pole, Rodzaj.BRAK_FUNKCJI, "") for pole in q.pola)


def _spis(s: Srodowisko, z: Zdarzenie, rodzaj: RodzajSpisu) -> None:
    d = _slownik(z.dane, wymagane=frozenset({"rok", "data", "wartosc"}), opcjonalne=frozenset())
    wartosc = Decimal(d["wartosc"])
    dzien = date.fromisoformat(d["data"])
    pozycje = () if wartosc == 0 else (
        PozycjaSpisu(
            rodzaj=RodzajSkladnika.TOWAR,
            nazwa="Spis porównania",
            jednostka_miary="szt",
            ilosc=Decimal("1"),
            cena_pierwotna=wartosc,
            cena_biezaca=None,
            materialy_bezposrednie=None,
            kurs_sredni=None,
            gatunek=None,
            grupa=None,
            waga=None,
            wlasciciel=None,
            stawka_vat=None,
        ),
    )
    k = kontekst(Srodowisko(katalog=s.katalog, baza=s.baza, config=s.config, dzien=dzien))
    try:
        with transakcja(k.conn):
            usluga_spis.zapisz_spis(
                k,
                ZapiszSpis(
                    rodzaj=rodzaj,
                    dzien=dzien,
                    zakonczono=dzien,
                    po_cenach_nabycia=False,
                    pozycje=pozycje,
                    spis_pusty=wartosc == 0,
                    pomniejszenie_22p=Decimal("0"),
                    pomniejszenie_niezaplacone=Decimal("0"),
                    koryguje_id=None,
                    powod=None,
                ),
            )
    except Odmowa:
        # Odmowa nic nie zapisuje; różnicę pokaże dochód roku, bo stary program nie ma pytania o sam spis.
        return
    finally:
        k.conn.close()


def _dochod(s: Srodowisko, q: Pytanie) -> tuple[Obserwacja, ...]:
    if set(q.pola) - {"przychod", "koszty", "dochod"}:
        raise ValueError(f"kpir: {PYTANIE_DOCHODU} ma pola przychod, koszty i dochod, podano {q.pola}")
    d = _slownik(q.dane, wymagane=frozenset({"rok"}), opcjonalne=frozenset())
    rok = int(d["rok"])
    k = kontekst(Srodowisko(katalog=s.katalog, baza=s.baza, config=s.config, dzien=q.na_dzien))
    try:
        try:
            obliczenie = usluga_dochod.dochod_roku(k, rok)
        except Odmowa as blad:
            return (Obserwacja("*", Rodzaj.ODMOWA, blad.kod),)
        przychod = usluga_dochod.przychody_i_koszty(k, Okres.rok(rok)).przychod
        wartosci = {
            "przychod": przychod,
            "koszty": obliczenie.kwota("koszty_razem").wartosc,
            "dochod": obliczenie.kwota("dochod").wartosc,
        }
    finally:
        k.conn.close()
    return tuple(Obserwacja(pole, Rodzaj.KWOTA, str(wartosci[pole].quantize(_GROSZE, rounding=ROUND_HALF_UP))) for pole in q.pola)


def _narastajaco(s: Srodowisko, q: Pytanie) -> tuple[Obserwacja, ...]:
    if set(q.pola) - {"przychod", "koszty"}:
        raise ValueError(f"kpir: {PYTANIE_NARASTAJACE} ma pola przychod i koszty, podano {q.pola}")
    d = _slownik(q.dane, wymagane=frozenset({"miesiac"}), opcjonalne=frozenset())
    rok, miesiac = (int(c) for c in d["miesiac"].split("-"))
    koniec = Okres.miesiac(rok, miesiac).do
    k = kontekst(Srodowisko(katalog=s.katalog, baza=s.baza, config=s.config, dzien=q.na_dzien))
    try:
        suma = usluga_dochod.przychody_i_koszty(k, Okres(DZIEN_POCZATKU, koniec))
    finally:
        k.conn.close()
    wartosci = {"przychod": suma.przychod, "koszty": suma.koszty}
    return tuple(Obserwacja(pole, Rodzaj.KWOTA, str(wartosci[pole].quantize(_GROSZE, rounding=ROUND_HALF_UP))) for pole in q.pola)


def _slownik(
    pary: tuple[tuple[str, str], ...], *, wymagane: frozenset[str], opcjonalne: frozenset[str]
) -> dict[str, str]:
    dane = dict(pary)
    if len(dane) != len(pary):
        raise ValueError("kpir: klucz danych występuje dwa razy")
    brak = wymagane - dane.keys()
    if brak:
        raise ValueError(f"kpir: brak pól {', '.join(sorted(brak))}")
    nieznane = dane.keys() - wymagane - opcjonalne
    if nieznane:
        raise ValueError(f"kpir: nieznane pola {', '.join(sorted(nieznane))}")
    return dane
