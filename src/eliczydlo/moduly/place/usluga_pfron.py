"""Wpłata na PFRON za miesiąc: etaty z umów i z orzeczeniem, odpowiedzi miesiąca i uwagi o odliczeniach.

Zapis odpowiedzi idzie przez rdzen, a liczy regula z `reguly_pfron`. Tutaj zbiera się dane i sprawdza odmowy.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from eliczydlo.moduly.place import usluga_umowy
from eliczydlo.moduly.place.dane_osoba import RodzajStatusu
from eliczydlo.moduly.place.dane_pfron import DanePfron, PoliczPfron, WynikPfron
from eliczydlo.moduly.place.dane_umowa import OknoEtatu, RodzajUmowy
from eliczydlo.moduly.place.reguly_pfron import WYBOR_PFRON
from eliczydlo.moduly.place.usluga_osoba import status_osoby
from eliczydlo.moduly.place.usluga_zasilki_odczyt import nieobecnosci_do_rsa
from eliczydlo.moduly.rdzen import usluga_zapisy as rdzen_zapisy
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.transakcja import transakcja

RODZAJ = "place.pfron"
KOD_ETATY = "wylaczone_etaty"
KOD_ORZECZENIE = "wylaczone_z_orzeczeniem"
KOD_UPADLOSC = "upadlosc"
KOD_CERTYFIKAT = "certyfikat"
_KODY = (KOD_ETATY, KOD_ORZECZENIE, KOD_UPADLOSC, KOD_CERTYFIKAT)
_TAK = "tak"
_NIE = "nie"
_KLUCZ_PROG = "place.pfron_prog_zatrudnienia"
_POWOD_NOWYCH_ODPOWIEDZI = "Nowe odpowiedzi miesiąca."
_PRZERWY = ("111", "121")
_UWAGA_ZASTRZEZENIE = "Kwota nie uwzględnia obniżenia z art. 22 ani schorzeń szczególnych z art. 21 ust. 4."


def wplata_pfron_za(k: Kontekst, p: PoliczPfron) -> WynikPfron:
    """Wpłata za miesiąc z podanych odpowiedzi. Nic nie zapisuje."""
    etaty, niepelnosprawni = _etaty(k, p.miesiac)
    _sprawdz_odliczenia(p, etaty, niepelnosprawni)
    dane = DanePfron(
        etaty=etaty,
        etaty_niepelnosprawnych=niepelnosprawni,
        wylaczone_etaty=p.wylaczone_etaty,
        wylaczone_z_orzeczeniem=p.wylaczone_z_orzeczeniem,
        upadlosc=p.upadlosc,
        certyfikat=p.certyfikat,
    )
    o = policz(WYBOR_PFRON, dane, cechy=k.firma.na_dzien(p.miesiac.do), na_dzien=p.miesiac.do, przepisy=k.przepisy)
    return WynikPfron(o, _uwagi(k, p.miesiac))


def wplata_pfron_zapisana(k: Kontekst, miesiac: Okres) -> WynikPfron | None:
    """Wpłata za miesiąc z odpowiedzi zapisanych wcześniej. Poniżej progu etatów bez odpowiedzi wpłaty nie ma."""
    zapisane = _zapisane(k, miesiac)
    if zapisane is None:
        etaty, _ = _etaty(k, miesiac)
        if etaty < _prog(k, miesiac):
            return None
        raise Odmowa(
            kod="place.pfron_bez_odpowiedzi",
            komunikat=f"Nie wiadomo, które etaty odliczyć od wpłaty na PFRON za {miesiac.od:%m.%Y}.",
            co_dalej="Otwórz PFRON i zapisz odpowiedzi za ten miesiąc.",
            pole="miesiac",
        )
    return wplata_pfron_za(k, zapisane)


def zapisz_odpowiedzi_pfron(k: Kontekst, p: PoliczPfron) -> Okres:
    """Zapisuje odpowiedzi miesiąca, a poprzednie cofa. Sprawdza odmowy przed zapisem, w jednej transakcji."""
    with transakcja(k.conn):
        etaty, niepelnosprawni = _etaty(k, p.miesiac)
        _sprawdz_odliczenia(p, etaty, niepelnosprawni)
        for poprzednia in rdzen_zapisy.oswiadczenia(k, RODZAJ, p.miesiac):
            rdzen_zapisy.cofnij_oswiadczenie(k, poprzednia.id, _POWOD_NOWYCH_ODPOWIEDZI)
        dzis = k.zegar.dzis()
        wartosci = (
            (KOD_ETATY, format(p.wylaczone_etaty, "f")),
            (KOD_ORZECZENIE, format(p.wylaczone_z_orzeczeniem, "f")),
            (KOD_UPADLOSC, _tak_nie(p.upadlosc)),
            (KOD_CERTYFIKAT, _tak_nie(p.certyfikat)),
        )
        for kod, wartosc in wartosci:
            rdzen_zapisy.zapisz_oswiadczenie(k, RODZAJ, kod, p.miesiac, wartosc, dzis)
    return p.miesiac


def _etaty(k: Kontekst, miesiac: Okres) -> tuple[Decimal, Decimal]:
    """Etaty miesiąca z umów o pracę i etaty z orzeczeniem. Ten drugi to średnia tylko z dni, w których orzeczenie obowiązuje."""
    etaty = usluga_umowy.etaty(k, miesiac)[0]
    okna: list[OknoEtatu] = []
    for dzien in _dni(miesiac):
        for u in usluga_umowy.umowy(k, Okres(dzien, dzien)):
            if u.rodzaj is not RodzajUmowy.UMOWA_O_PRACE:
                continue
            if status_osoby(k, u.osoba_id, RodzajStatusu.NIEPELNOSPRAWNOSC_ORZECZENIE, dzien) is None:
                continue
            na_dzien = usluga_umowy.umowa(k, u.id, dzien)
            if na_dzien.wymiar_licznik is None or na_dzien.wymiar_mianownik is None:
                raise Odmowa(
                    kod="place.brak_wymiaru",
                    komunikat="Umowa o pracę nie ma wymiaru czasu pracy, więc nie wiadomo, ile etatu liczyć.",
                    co_dalej="Wpisz wymiar umowy.",
                    pole="umowa_id",
                )
            okna.append(
                OknoEtatu(u.osoba_id, Okno(dzien, dzien), na_dzien.wymiar_licznik, na_dzien.wymiar_mianownik)
            )
    return etaty, usluga_umowy.srednia_etatow(tuple(okna), miesiac)


def _sprawdz_odliczenia(p: PoliczPfron, etaty: Decimal, niepelnosprawni: Decimal) -> None:
    if p.wylaczone_etaty < 0 or p.wylaczone_etaty > etaty:
        pole = KOD_ETATY
    elif p.wylaczone_z_orzeczeniem < 0 or p.wylaczone_z_orzeczeniem > p.wylaczone_etaty or (
        p.wylaczone_z_orzeczeniem > niepelnosprawni
    ):
        pole = KOD_ORZECZENIE
    else:
        return
    raise Odmowa(
        kod="place.pfron_wylaczenia",
        komunikat="Odliczone etaty są większe niż zatrudnienie.",
        co_dalej="Popraw liczbę odliczonych etatów.",
        pole=pole,
    )


def _zapisane(k: Kontekst, miesiac: Okres) -> PoliczPfron | None:
    wpisy = {wpis.kod: wpis.wartosc for wpis in rdzen_zapisy.oswiadczenia(k, RODZAJ, miesiac)}
    if not all(kod in wpisy for kod in _KODY):
        return None
    return PoliczPfron(
        miesiac=miesiac,
        wylaczone_etaty=Decimal(wpisy[KOD_ETATY]),
        wylaczone_z_orzeczeniem=Decimal(wpisy[KOD_ORZECZENIE]),
        upadlosc=wpisy[KOD_UPADLOSC] == _TAK,
        certyfikat=wpisy[KOD_CERTYFIKAT] == _TAK,
    )


def _prog(k: Kontekst, miesiac: Okres) -> Decimal:
    return k.przepisy.wartosc(_KLUCZ_PROG, miesiac.do).wartosc


def _uwagi(k: Kontekst, miesiac: Okres) -> tuple[str, ...]:
    """Osoby z przerwami 111 i 121 oraz zasiłkami w miesiącu: program nie zna podstawy urlopu, więc pyta o odliczenie."""
    osoby = sorted(
        {
            n.osoba_id
            for n in nieobecnosci_do_rsa(k, miesiac)
            if n.kod in _PRZERWY or n.kod.startswith("3")
        }
    )
    return (
        *(f"Osoba nr {osoba_id}: sprawdź, czy tę osobę odliczyć (art. 21 ust. 5)." for osoba_id in osoby),
        _UWAGA_ZASTRZEZENIE,
    )


def _dni(miesiac: Okres) -> tuple[date, ...]:
    ile = (miesiac.do - miesiac.od).days + 1
    return tuple(miesiac.od + timedelta(days=n) for n in range(ile))


def _tak_nie(wartosc: bool) -> str:
    return _TAK if wartosc else _NIE
