"""Odczyty podatkowe z ksiąg: dochód z ksiąg, przychody i koszty odcinka, różnice miesięczne, VAT i prawa IP.

Kwoty z kont liczą się po dniu ujęcia. Różnice i kwoty miesięczne należą do odcinka, który obejmuje ostatni
dzień miesiąca, więc odcinek kończący się w środku miesiąca ich nie bierze, a dwa odcinki jednego miesiąca
sumują się do całego miesiąca.
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.kpir.dane_dochod import PrzychodyIKoszty
from eliczydlo.moduly.ksiegi import baza_konto, baza_okres, baza_podatek
from eliczydlo.moduly.ksiegi.dane_konto import KontoPlanu, RodzajKonta, TypSalda
from eliczydlo.moduly.ksiegi.dane_podatek import (
    DaneDochoduKsiag,
    ObrotyPrawaIp,
    RozniceKsiag,
    ZalozKontaPrawaIp,
    ZapiszRozniceKsiag,
)
from eliczydlo.moduly.ksiegi.reguly_podatek import WYBOR_DOCHOD
from eliczydlo.moduly.ksiegi.usluga_konto import konto_analityczne_w_transakcji
from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import z_groszy
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.transakcja import transakcja

RODZAJ_ROZNIC = "ksiegi.roznice_podatkowe"
# Wpis ręczny, tak jak w innych modułach, gdzie kwotę podaje człowiek.
ZRODLO_ROZNIC = "ręcznie"
POWOD_POPRAWKI = "Poprawka różnic podatkowych za miesiąc."
KOD_OKRES_POZA_ROKIEM = "ksiegi.okres_poza_rokiem"
KOD_BRAK_ROZNIC = "ksiegi.brak_roznic_podatkowych"
KOD_BRAK_KONTA = "ksiegi.brak_konta"
KOD_KONTO_NIE_WYNIKOWE = "ksiegi.konto_nie_wynikowe"

_KODY_RPD: tuple[str, ...] = (
    "rpd_k1",
    "rpd_k2",
    "rpd_k3",
    "rpd_k4",
    "rpd_k5",
    "rpd_k6",
    "rpd_k7",
    "rpd_k8",
)
_KODY_ZBYCIA_I_SKLADEK: tuple[str, ...] = (
    "zbycie_przychod",
    "zbycie_koszt",
    "spoleczne_wlasciciela",
    "zdrowotna_wlasciciela",
)
_KODY_ROZNIC: tuple[str, ...] = (*_KODY_RPD, *_KODY_ZBYCIA_I_SKLADEK)

# Konto podatku dochodowego nie jest kosztem w księgach, więc jego obroty nie wchodzą do kosztów.
_KONTO_PODATKU = "870"


def dochod_podatkowy(k: Kontekst, okres: Okres) -> Obliczenie:
    _sprawdz_pelne_miesiace(k, okres, "okres")
    dane, _ = _dane(k, okres)
    return _policz(k, dane, okres)


def przychody_i_koszty(k: Kontekst, okres: Okres) -> PrzychodyIKoszty:
    _sprawdz_w_roku(k, okres)
    dane, wpisy = _dane(k, okres)
    obliczenie = _policz(k, dane, okres)
    return PrzychodyIKoszty(
        przychod=obliczenie.kwota("przychod").wartosc,
        koszty=obliczenie.kwota("koszty").wartosc,
        roznica_remanentu=Decimal(0),
        w_tym_przychody_kasowe=Decimal(0),
        w_tym_koszty_kasowe=Decimal(0),
        w_tym_zbycie_przychod=wpisy["zbycie_przychod"],
        w_tym_zbycie_koszt=wpisy["zbycie_koszt"],
        w_tym_spoleczne_wlasciciela=wpisy["spoleczne_wlasciciela"],
        w_tym_zdrowotna_wlasciciela=wpisy["zdrowotna_wlasciciela"],
    )


def roznice_okresu(k: Kontekst, okres: Okres) -> RozniceKsiag:
    _sprawdz_w_roku(k, okres)
    return _roznice(_wpisy_odcinka(k, okres))


def zapisz_roznice(k: Kontekst, p: ZapiszRozniceKsiag) -> None:
    _sprawdz_pelne_miesiace(k, p.miesiac, "miesiac")
    with transakcja(k.conn):
        # Poprawka cofa wszystkie wpisy miesiąca, bo każdy kod ma być tylko w jednym czynnym wpisie.
        for wpis in usluga_zapisy.kwoty_wpisane(k, RODZAJ_ROZNIC, p.miesiac):
            if wpis.okres == p.miesiac:
                usluga_zapisy.cofnij_kwote(k, wpis.id, POWOD_POPRAWKI)
        for kod, kwota in _kwoty_zapisu(p):
            usluga_zapisy.wpisz_kwote(k, RODZAJ_ROZNIC, kod, p.miesiac, kwota, ZRODLO_ROZNIC)


def przychody_z_vat(k: Kontekst, rok: Okres) -> Decimal:
    """Przychód roku: wynikowe konta z saldem Ma plus VAT 221 z przychodów i wpłat zaliczek.

    Zaliczka ma VAT w roku wpłaty, a netto w roku przychodu, bo konto 201 nie jest wynikowe.
    """
    przychody = sum(
        o.ma_gr - o.wn_gr
        for o in baza_podatek.obroty_wynikowych(k.conn, rok.od, rok.do)
        if o.typ_salda is TypSalda.MA
    )
    vat = baza_podatek.vat_z_przychodow(k.conn, rok.od, rok.do)
    return z_groszy(przychody + vat.get("MA", 0) - vat.get("WN", 0))


def obroty_praw_ip(k: Kontekst, okres: Okres) -> tuple[ObrotyPrawaIp, ...]:
    przychody: dict[int, int] = {}
    koszty: dict[int, int] = {}
    for obrot in baza_podatek.obroty_wynikowych(k.conn, okres.od, okres.do):
        prawo = _prawo_ip(obrot.numer)
        if prawo is None:
            continue
        przychod_gr, koszt_gr = _przychod_i_koszt(obrot, koszty_dozwolone=True)
        przychody[prawo] = przychody.get(prawo, 0) + przychod_gr
        koszty[prawo] = koszty.get(prawo, 0) + koszt_gr
    return tuple(
        ObrotyPrawaIp(
            prawo_id=prawo,
            przychody=z_groszy(przychody.get(prawo, 0)),
            koszty=z_groszy(koszty.get(prawo, 0)),
        )
        for prawo in sorted(set(przychody) | set(koszty))
    )


def zaloz_konta_prawa_ip(k: Kontekst, p: ZalozKontaPrawaIp) -> tuple[KontoPlanu, ...]:
    with transakcja(k.conn):
        # Wszystkie syntetyki sprawdza się przed pierwszym zapisem, żeby odmowa nie zostawiła połowy kont.
        for numer in p.syntetyki:
            _sprawdz_syntetyke(k, numer)
        return tuple(konto_analityczne_w_transakcji(k, numer, f"IP{p.prawo_id}", p.nazwa) for numer in p.syntetyki)


def _dane(k: Kontekst, okres: Okres) -> tuple[DaneDochoduKsiag, dict[str, Decimal]]:
    przychody, koszty = _sumy_z_ksiag(k, okres)
    wpisy = _wpisy_odcinka(k, okres)
    return DaneDochoduKsiag(przychody_ksiag=przychody, koszty_ksiag=koszty, roznice=_roznice(wpisy)), wpisy


def _policz(k: Kontekst, dane: DaneDochoduKsiag, okres: Okres) -> Obliczenie:
    # Odmowa reguły (np. brak ksiąg albo spółka z o.o.) wychodzi z `policz` jako wyjątek.
    return policz(WYBOR_DOCHOD, dane, cechy=k.firma.na_dzien(okres.do), na_dzien=okres.do, przepisy=k.przepisy)


def _sumy_z_ksiag(k: Kontekst, okres: Okres) -> tuple[Decimal, Decimal]:
    przychody = 0
    koszty = 0
    for obrot in baza_podatek.obroty_wynikowych(k.conn, okres.od, okres.do):
        przychod_gr, koszt_gr = _przychod_i_koszt(obrot, koszty_dozwolone=not _konto_podatku(obrot.numer))
        przychody += przychod_gr
        koszty += koszt_gr
    return z_groszy(przychody), z_groszy(koszty)


def _przychod_i_koszt(obrot: baza_podatek.ObrotKonta, *, koszty_dozwolone: bool) -> tuple[int, int]:
    """Przychód i koszt konta w groszach. Konto dwustronne idzie tam, gdzie leży saldo jego obrotu okresu."""
    roznica = obrot.ma_gr - obrot.wn_gr
    if obrot.typ_salda is TypSalda.MA:
        return roznica, 0
    if obrot.typ_salda is TypSalda.WN:
        return 0, (-roznica if koszty_dozwolone else 0)
    if roznica > 0:
        return roznica, 0
    return 0, (-roznica if koszty_dozwolone else 0)


def _konto_podatku(numer: str) -> bool:
    return numer == _KONTO_PODATKU or numer.startswith(f"{_KONTO_PODATKU}.")


def _prawo_ip(numer: str) -> int | None:
    # Konto analityczne ma numer `syntetyka.IP{prawo_id}`, więc symbol to część po kropce.
    symbol = numer.partition(".")[2]
    if symbol.startswith("IP") and symbol[2:].isdigit():
        return int(symbol[2:])
    return None


def _wpisy_odcinka(k: Kontekst, okres: Okres) -> dict[str, Decimal]:
    """Suma wpisów miesięcznych, których ostatni dzień leży w odcinku. Brak wpisu takiego miesiąca odmawia."""
    miesiace = _miesiace_konczace_sie_w(okres)
    zapisane = usluga_zapisy.kwoty_wpisane(k, RODZAJ_ROZNIC, okres)
    for miesiac in miesiace:
        if not any(wpis.okres == miesiac for wpis in zapisane):
            raise Odmowa(
                KOD_BRAK_ROZNIC,
                f"Nie wpisano różnic między wynikiem ksiąg a podatkiem za {miesiac.od:%Y-%m}.",
                "Wpisz różnice, także gdy wynoszą 0.",
                pole="okres",
            )
    suma: dict[str, Decimal] = {kod: Decimal(0) for kod in _KODY_ROZNIC}
    for wpis in zapisane:
        if wpis.okres in miesiace and wpis.kod in suma:
            suma[wpis.kod] += wpis.kwota
    return suma


def _miesiace_konczace_sie_w(okres: Okres) -> tuple[Okres, ...]:
    wynik: list[Okres] = []
    rok, miesiac = okres.od.year, okres.od.month
    while True:
        biezacy = Okres.miesiac(rok, miesiac)
        if biezacy.do > okres.do:
            return tuple(wynik)
        if biezacy.do >= okres.od:
            wynik.append(biezacy)
        miesiac += 1
        if miesiac == 13:
            rok, miesiac = rok + 1, 1


def _roznice(wpisy: dict[str, Decimal]) -> RozniceKsiag:
    return RozniceKsiag(
        przychody_zwolnione=wpisy["rpd_k1"],
        przychody_nieopodatkowane_w_roku=wpisy["rpd_k2"],
        przychody_z_ksiag_lat_ubieglych=wpisy["rpd_k3"],
        przychody_spoza_ksiag=wpisy["rpd_k7"],
        koszty_trwale_nkup=wpisy["rpd_k4"],
        koszty_nkup_w_roku=wpisy["rpd_k5"],
        koszty_z_ksiag_lat_ubieglych=wpisy["rpd_k6"],
        koszty_spoza_ksiag=wpisy["rpd_k8"],
    )


def _kwoty_zapisu(p: ZapiszRozniceKsiag) -> tuple[tuple[str, Decimal], ...]:
    r = p.roznice
    return (
        ("rpd_k1", r.przychody_zwolnione),
        ("rpd_k2", r.przychody_nieopodatkowane_w_roku),
        ("rpd_k3", r.przychody_z_ksiag_lat_ubieglych),
        ("rpd_k4", r.koszty_trwale_nkup),
        ("rpd_k5", r.koszty_nkup_w_roku),
        ("rpd_k6", r.koszty_z_ksiag_lat_ubieglych),
        ("rpd_k7", r.przychody_spoza_ksiag),
        ("rpd_k8", r.koszty_spoza_ksiag),
        ("zbycie_przychod", p.zbycie_przychod),
        ("zbycie_koszt", p.zbycie_koszt),
        ("spoleczne_wlasciciela", p.spoleczne_wlasciciela),
        ("zdrowotna_wlasciciela", p.zdrowotna_wlasciciela),
    )


def _sprawdz_w_roku(k: Kontekst, okres: Okres) -> None:
    poczatek = baza_okres.na_dzien(k.conn, okres.od)
    koniec = baza_okres.na_dzien(k.conn, okres.do)
    if poczatek is None or koniec is None or poczatek.id != koniec.id:
        raise Odmowa(
            KOD_OKRES_POZA_ROKIEM,
            "Podany okres nie mieści się w jednym roku obrotowym.",
            "Wybierz okres z jednego roku obrotowego.",
            pole="okres",
        )


def _sprawdz_pelne_miesiace(k: Kontekst, okres: Okres, pole: str) -> None:
    if okres.od.day != 1 or okres.do.day != calendar.monthrange(okres.do.year, okres.do.month)[1]:
        raise Odmowa(
            KOD_OKRES_POZA_ROKIEM,
            "Okres nie składa się z pełnych miesięcy.",
            "Wybierz pełne miesiące z jednego roku obrotowego.",
            pole=pole,
        )
    _sprawdz_w_roku(k, okres)


def _sprawdz_syntetyke(k: Kontekst, numer: str) -> None:
    konto = baza_konto.po_numerze(k.conn, numer)
    if konto is None:
        raise Odmowa(
            KOD_BRAK_KONTA,
            f"W planie kont nie ma konta {numer}.",
            "Wybierz konto z planu.",
            pole="syntetyki",
        )
    if konto.rodzaj is not RodzajKonta.WYNIKOWE:
        raise Odmowa(
            KOD_KONTO_NIE_WYNIKOWE,
            f"Konto {numer} nie jest wynikowe.",
            "Wybierz konto przychodów albo kosztów.",
            pole="syntetyki",
        )
