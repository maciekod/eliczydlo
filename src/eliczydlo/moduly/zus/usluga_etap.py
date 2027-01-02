"""Zmiana etapu składek właściciela i odczyt okresów z ulgami.

Zmiana zamyka poprzedni okres, otwiera nowy i jego ulgę w jednej transakcji. Podgląd idzie tą samą drogą i cofa
transakcję, więc ulga liczy się po zapisanym okresie, a nie po wyobrażonym, i nic nie zostaje w bazie.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from eliczydlo.moduly.place import usluga_osoba as place_osoba
from eliczydlo.moduly.place.dane_osoba import RodzajStatusu, ZapiszStatus
from eliczydlo.moduly.rdzen import usluga_osoby, usluga_zapisy
from eliczydlo.moduly.zus import baza, usluga_kartoteka, usluga_mzp, usluga_terminy, usluga_tytul, usluga_ulgi
from eliczydlo.moduly.zus.dane_etap import (
    Etap,
    HistoriaPodlegania,
    PodgladEtapu,
    PokazPodleganie,
    WierszPodlegania,
    ZmienEtap,
)
from eliczydlo.moduly.zus.dane_kartoteka import (
    OkresOsoby,
    RodzajUlgi,
    Skladka,
    WynikZapisu,
    ZakonczOkres,
    ZapiszOkres,
    ZmianaPodstawy,
)
from eliczydlo.moduly.zus.dane_spoleczne import DanePodstawy, RodzajPodstawy
from eliczydlo.moduly.zus.dane_tytul import RodzajTytulu, Swiadczenie, ZapiszRodzajRenty
from eliczydlo.moduly.zus.dane_ulgi import ZapiszUlge
from eliczydlo.moduly.zus.dane_wspolnik import TabelaOkna
from eliczydlo.moduly.zus.reguly_spoleczne import WYBOR_PODSTAWY_SPOLECZNE
from eliczydlo.moduly.zus.reguly_tytul import brak_prawa_do_swiadczenia, kod_dla
from eliczydlo.moduly.zus.usluga_tytul import RODZAJ_RENTY_OSWIADCZENIE, swiadczenie_z_odpowiedzi
from eliczydlo.silnik import potwierdzenie
from eliczydlo.silnik.firma import Forma
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres, dzien_przed
from eliczydlo.silnik.transakcja import transakcja

_POCZATEK_HORYZONTU = date(1, 1, 1)
_KONIEC_HORYZONTU = date(9999, 12, 31)
_WSZYSTKIE_LATA = Okres(_POCZATEK_HORYZONTU, _KONIEC_HORYZONTU)
_WARTOSCI_STATUSU = ("0", "1", "2")
_WARTOSCI_NIEPELNOSPRAWNOSCI = ("0", "1", "2", "3", "4")
_PODSTAWA_STATUSU = "Odpowiedź przy zmianie etapu składek."

_ULGA_ETAPU: dict[Etap, RodzajUlgi] = {
    Etap.ULGA_NA_START: RodzajUlgi.ULGA_NA_START,
    Etap.PREFERENCYJNE: RodzajUlgi.PREFERENCYJNE,
    Etap.MZP: RodzajUlgi.MZP,
}
_ETAP_ULGI: dict[RodzajUlgi, Etap] = {rodzaj: etap for etap, rodzaj in _ULGA_ETAPU.items()}
_RODZAJ_PODSTAWY: dict[Etap, RodzajPodstawy] = {
    Etap.PELNE: RodzajPodstawy.PELNA,
    Etap.PREFERENCYJNE: RodzajPodstawy.PREFERENCYJNA,
    Etap.MZP: RodzajPodstawy.MZP,
}
_NAZWY_ETAPU: dict[Etap, str] = {
    Etap.ULGA_NA_START: "ulga na start",
    Etap.PREFERENCYJNE: "składki preferencyjne",
    Etap.MZP: "Mały ZUS Plus",
    Etap.PELNE: "pełne składki",
}


class _Probna(Exception):
    """Cofa transakcję podglądu. Nie jest błędem programu i nie wychodzi poza ten moduł."""


@dataclass(frozen=True, slots=True)
class _Zmiany:
    statusy: tuple[ZapiszStatus, ...]
    rodzaj_renty: ZapiszRodzajRenty | None
    swiadczenie: Swiadczenie


def _potwierdz(k: Kontekst, podglad: object) -> Kontekst:
    # Zagnieżdżony zapis potwierdza się podglądem z tej samej chwili, bo podgląd etapu obejmuje wszystkie jego skutki.
    return replace(k, potwierdzony_podglad=potwierdzenie.skrot(podglad))


def _zakres(etap: Etap, chorobowe: bool) -> tuple[Skladka, ...]:
    # Ulga na start obejmuje tylko zdrowotne, a pozostałe etapy cały zakres właściciela.
    if etap is Etap.ULGA_NA_START:
        return (Skladka.ZDROWOTNE,)
    zakres = (Skladka.EMERYTALNE, Skladka.RENTOWE, Skladka.WYPADKOWE, Skladka.ZDROWOTNE)
    return (*zakres, Skladka.CHOROBOWE) if chorobowe else zakres


def _pierwszy_pelny_miesiac(od: date) -> Okres:
    # Podstawę liczy się za pierwszy miesiąc, który okres obejmuje w całości, bo przy dniu 16. pierwszy jest następny.
    if od.day == 1:
        return Okres.miesiac(od.year, od.month)
    nastepny = Okres.miesiac(od.year, od.month).do + timedelta(days=1)
    return Okres.miesiac(nastepny.year, nastepny.month)


def _zmiany(k: Kontekst, p: ZmienEtap) -> _Zmiany:
    # Odpowiedzi sprawdza się przed jakimkolwiek zapisem, żeby błędna odpowiedź nie zostawiła połowy statusów.
    statusy: list[ZapiszStatus] = []
    rodzaj_zapisu: ZapiszRodzajRenty | None = None
    renta = place_osoba.status_osoby(k, p.osoba_id, RodzajStatusu.EMERYTURA_RENTA, p.od)
    if renta is None:
        if p.emerytura_renta is None:
            raise brak_prawa_do_swiadczenia()
        if p.emerytura_renta not in _WARTOSCI_STATUSU:
            raise Odmowa(
                "zus.status_zly",
                "Tej odpowiedzi nie ma na liście: emerytura, renta albo nic.",
                "Wybierz 0, 1 albo 2.",
                pole="emerytura_renta",
            )
        renta = p.emerytura_renta
        statusy.append(
            ZapiszStatus(
                osoba_id=p.osoba_id,
                rodzaj=RodzajStatusu.EMERYTURA_RENTA,
                od=p.od,
                do=None,
                wartosc=renta,
                podstawa=_PODSTAWA_STATUSU,
            )
        )
    rodzaj_renty = (
        usluga_zapisy.oswiadczenie_na_dzien(k, RODZAJ_RENTY_OSWIADCZENIE, p.osoba_id, p.od) if renta == "2" else None
    )
    if renta == "2" and rodzaj_renty is None and p.rodzaj_renty is not None:
        rodzaj_renty = p.rodzaj_renty.value
        rodzaj_zapisu = ZapiszRodzajRenty(
            osoba_id=p.osoba_id,
            od=p.od,
            do=max(p.od, k.zegar.dzis().replace(month=12, day=31)),
            rodzaj=p.rodzaj_renty,
        )
    swiadczenie = swiadczenie_z_odpowiedzi(renta, rodzaj_renty)
    if place_osoba.status_osoby(k, p.osoba_id, RodzajStatusu.NIEPELNOSPRAWNOSC_TYTUL, p.od) is None:
        niepelnosprawnosc = p.niepelnosprawnosc
        if niepelnosprawnosc is None or niepelnosprawnosc not in _WARTOSCI_NIEPELNOSPRAWNOSCI:
            raise Odmowa(
                "zus.brak_niepelnosprawnosci",
                "Nie podano stopnia niepełnosprawności.",
                "Wpisz 0, gdy osoba nie ma niepełnosprawności.",
                pole="niepelnosprawnosc",
            )
        statusy.append(
            ZapiszStatus(
                osoba_id=p.osoba_id,
                rodzaj=RodzajStatusu.NIEPELNOSPRAWNOSC_TYTUL,
                od=p.od,
                do=None,
                wartosc=niepelnosprawnosc,
                podstawa=_PODSTAWA_STATUSU,
            )
        )
    return _Zmiany(statusy=tuple(statusy), rodzaj_renty=rodzaj_zapisu, swiadczenie=swiadczenie)


def _podstawa(k: Kontekst, p: ZmienEtap) -> tuple[Decimal | None, str | None]:
    if p.etap is Etap.ULGA_NA_START:
        return None, "Ulga na start nie ma podstawy emerytalnej i rentowej."
    miesiac = _pierwszy_pelny_miesiac(p.od)
    podstawa_mzp = usluga_mzp.podstawa_mzp(k, p.osoba_id, miesiac.od.year) if p.etap is Etap.MZP else None
    dane = DanePodstawy(
        rodzaj=_RODZAJ_PODSTAWY[p.etap],
        miesiac=miesiac,
        dni_podlegania=(miesiac.do - miesiac.od).days + 1,
        dni_niezdolnosci=0,
        podstawa_zadeklarowana=None,
        podstawa_mzp=podstawa_mzp,
        zwolniony=False,
    )
    try:
        wynik = policz(
            WYBOR_PODSTAWY_SPOLECZNE,
            dane,
            cechy=k.firma.na_dzien(miesiac.do),
            na_dzien=miesiac.do,
            przepisy=k.przepisy,
        )
    except Odmowa:
        # Brak wartości na przyszły rok nie jest błędem zapisu, więc podstawa zostaje pusta z uwagą.
        return None, f"Za {miesiac.od:%m.%Y} nie ma jeszcze wartości podstawy, więc podstawa jest nieznana."
    return wynik.kwota("podstawa_er").wartosc, None


def _polacz(*grupy: tuple[Okres, ...]) -> tuple[Okres, ...]:
    wynik: list[Okres] = []
    for grupa in grupy:
        for okres in grupa:
            if okres not in wynik:
                wynik.append(okres)
    return tuple(wynik)


def _wykonaj(k: Kontekst, p: ZmienEtap) -> tuple[int, PodgladEtapu]:
    rodzaj = usluga_ulgi.rodzaj_osoby(k, p.osoba_id)
    if rodzaj is not RodzajTytulu.DZIALALNOSC and p.etap is not Etap.PELNE:
        raise Odmowa(
            "zus.ulga_nie_dla_tytulu",
            "Ta ulga nie przysługuje osobie z tym tytułem.",
            "Wybierz pełne składki.",
            pole="etap",
        )
    zmiany = _zmiany(k, p)
    kod = kod_dla(rodzaj, _ULGA_ETAPU.get(p.etap), zmiany.swiadczenie)

    okresy = usluga_kartoteka.okresy(k, p.osoba_id, _WSZYSTKIE_LATA)
    poprawka = next((o for o in okresy if o.od == p.od), None)
    poprzedni = max((o for o in okresy if o.od < p.od), key=lambda o: (o.od, o.id), default=None)
    # Poprzedni okres kończy się dniem przed nowym, gdy jeszcze trwa. Przy poprawce okres zaczyna się już tego dnia.
    zamykany = (
        poprzedni
        if poprawka is None and poprzedni is not None and (poprzedni.do is None or poprzedni.do >= p.od)
        else None
    )

    if p.podstawa_zdrowotnej is not None:
        podstawa_zdrowotnej = p.podstawa_zdrowotnej
    else:
        podstawa_zdrowotnej = baza.podstawa_zdrowotnej_okresu(k.conn, poprzedni.id) if poprzedni is not None else None
        if podstawa_zdrowotnej is None:
            raise Odmowa(
                "zus.brak_podstawy_zdrowotnej",
                "Nie wiadomo, od czego liczyć składkę zdrowotną.",
                "Wybierz dochód, przychód albo ryczałt.",
                pole="podstawa_zdrowotnej",
            )

    koniec_mzp: date | None = None
    if p.etap is Etap.MZP:
        if usluga_mzp.podstawa_mzp(k, p.osoba_id, p.od.year) is None:
            raise Odmowa(
                "zus.brak_podstawy_mzp",
                "Brakuje podstawy Małego ZUS Plus na ten rok.",
                "Ustal podstawę na rok.",
                pole="podstawa_mzp",
            )
        termin = usluga_terminy.termin_mzp(k, p.od)
        if p.zgloszono is not None and p.zgloszono > termin:
            raise Odmowa(
                "zus.mzp_po_terminie",
                f"Zgłoszenie do Małego ZUS Plus złożono po terminie {termin:%d.%m.%Y}.",
                "Wybierz pełne składki, a Mały ZUS Plus od 1 stycznia następnego roku.",
                pole="zgloszono",
            )
        miesiac_startu = Okres.miesiac(p.od.year, p.od.month)
        koniec_mzp = usluga_mzp.koniec_mzp(k, p.osoba_id, Okres(p.od, miesiac_startu.do), p.od.year).do
        termin_zgloszenia = termin
    else:
        termin_zgloszenia = usluga_terminy.termin_zgloszenia(k, p.od).dzien

    wspolpracuje_z = (
        p.wspolpracuje_z
        if p.wspolpracuje_z is not None
        else (poprzedni.wspolpracuje_z_osoba_id if poprzedni is not None else None)
    )

    # Zapisy idą w tej kolejności: statusy, oświadczenie renty, zamknięcie poprzedniego okresu, nowy okres, ulga.
    for status in zmiany.statusy:
        place_osoba.zapisz_status_w_transakcji(k, status)
    if zmiany.rodzaj_renty is not None:
        usluga_tytul.zapisz_rodzaj_renty(
            _potwierdz(k, usluga_tytul.podglad_zapisz_rodzaj_renty(k, zmiany.rodzaj_renty)),
            zmiany.rodzaj_renty,
        )
    poprzedni_do: date | None = None
    if zamykany is not None:
        poprzedni_do = dzien_przed(p.od)
        zamkniecie = ZakonczOkres(okres_id=zamykany.id, do=poprzedni_do)
        usluga_kartoteka.zakoncz_okres(
            _potwierdz(k, usluga_kartoteka.podglad_zakoncz_okres(k, zamkniecie)),
            zamkniecie,
        )
        usluga_ulgi.przytnij_ulgi(k, zamykany.id, poprzedni_do)

    okres = ZapiszOkres(
        id=None if poprawka is None else poprawka.id,
        osoba_id=p.osoba_id,
        kod_tytulu=kod,
        od=p.od,
        do=None,
        zgloszono=p.zgloszono,
        zakres=_zakres(p.etap, p.chorobowe),
        podstawa_zdrowotnej=podstawa_zdrowotnej,
        zmiana_podstawy=ZmianaPodstawy.BEZ_ZMIAN,
        podstawa_deklarowana=None,
        rezygnacja_z_ulgi=False,
        wspolpracuje_z=wspolpracuje_z,
    )
    wynik_okresu = usluga_kartoteka.zapisz_okres(_potwierdz(k, usluga_kartoteka.podglad_zapisz_okres(k, okres)), okres)
    do_korekty = wynik_okresu.do_korekty
    uwagi = wynik_okresu.uwagi
    koniec_ulgi: date | None = None

    rodzaj_ulgi = _ULGA_ETAPU.get(p.etap)
    if rodzaj_ulgi is not None:
        ulga = ZapiszUlge(
            id=None,
            okres_id=wynik_okresu.id,
            rodzaj=rodzaj_ulgi,
            od=p.od,
            do=koniec_mzp,
            poczatek_dzialalnosci=p.poczatek_dzialalnosci,
            pierwsza_dzialalnosc=p.pierwsza_dzialalnosc,
            koniec_poprzedniej=p.koniec_poprzedniej,
            byly_pracodawca=p.byly_pracodawca,
            rolnik_art_5a=p.rolnik_art_5a,
            podstawa_prawna=usluga_ulgi.PODSTAWA_PRAWNA[rodzaj_ulgi],
        )
        koniec_ulgi = usluga_ulgi.przygotuj_ulge(k, p.osoba_id, ulga).do
        wynik_ulgi = usluga_ulgi.zapisz_ulge(_potwierdz(k, usluga_ulgi.podglad_zapisz_ulge(k, ulga)), ulga)
        do_korekty = _polacz(do_korekty, wynik_ulgi.do_korekty)
        uwagi = tuple(dict.fromkeys((*uwagi, *wynik_ulgi.uwagi)))

    podstawa, uwaga_podstawy = _podstawa(k, p)
    if uwaga_podstawy is not None:
        uwagi = (*uwagi, uwaga_podstawy)
    if p.zgloszono is None:
        uwagi = (*uwagi, f"Zgłoś do {termin_zgloszenia:%d.%m.%Y}.")

    podglad = PodgladEtapu(
        kod_tytulu=kod,
        etap=_NAZWY_ETAPU[p.etap],
        zakres=_zakres(p.etap, p.chorobowe),
        podstawa=podstawa,
        koniec_ulgi=koniec_ulgi,
        poprzedni_do=poprzedni_do,
        termin_zgloszenia=termin_zgloszenia,
        do_korekty=do_korekty,
        uwagi=uwagi,
    )
    return wynik_okresu.id, podglad


def podglad_zmien_etap(k: Kontekst, p: ZmienEtap) -> PodgladEtapu:
    # Cała zmiana idzie w transakcji, którą podgląd celowo cofa, więc liczy ulgę po zapisanym okresie.
    wynik: list[PodgladEtapu] = []
    try:
        with transakcja(k.conn):
            wynik.append(_wykonaj(k, p)[1])
            raise _Probna
    except _Probna:
        return wynik[0]


def zmien_etap(k: Kontekst, p: ZmienEtap) -> WynikZapisu:
    podglad = podglad_zmien_etap(k, p)
    potwierdzenie.sprawdz(k, podglad)
    with transakcja(k.conn):
        okres_id, _ = _wykonaj(k, p)
    return WynikZapisu(okres_id, podglad.do_korekty, podglad.uwagi)


def _etap_na(k: Kontekst, osoba_id: int, dzien: date) -> Etap:
    for okno in usluga_ulgi.ulgi_osoby(k, osoba_id):
        if okno.od <= dzien and (okno.do is None or okno.do >= dzien):
            return _ETAP_ULGI[okno.rodzaj]
    return Etap.PELNE


def _ubezpieczenia(zakres: tuple[Skladka, ...]) -> str:
    return ", ".join(skladka.value for skladka in zakres) or "brak składek"


def _zawieszony(k: Kontekst, osoba_id: int, od: date) -> bool:
    return any(okno.zawieszone for okno in usluga_tytul.podleganie(k, osoba_id, Okres.miesiac(od.year, od.month)))


def historia_podlegania(k: Kontekst, p: PokazPodleganie) -> HistoriaPodlegania:
    osoby = usluga_osoby.osoby(k, None) if p.osoba_id is None else (usluga_osoby.osoba(k, p.osoba_id),)
    wiersze: list[WierszPodlegania] = []
    okresy: list[OkresOsoby] = []
    for osoba in osoby:
        for okres in usluga_kartoteka.okresy(k, osoba.id, p.okres):
            okresy.append(okres)
            koniec = okres.do if okres.do is not None else k.zegar.dzis()
            etat = usluga_kartoteka.podstawa_etatu(k, osoba.id, Okres.miesiac(koniec.year, koniec.month))
            wiersze.append(
                WierszPodlegania(
                    id=okres.id,
                    osoba_id=osoba.id,
                    osoba=f"{osoba.imie} {osoba.nazwisko}",
                    tabela=TabelaOkna.OKRES,
                    od=okres.od,
                    do=okres.do,
                    etap=_NAZWY_ETAPU[_etap_na(k, osoba.id, okres.od)],
                    kod_tytulu=okres.kod_tytulu,
                    ubezpieczenia=_ubezpieczenia(okres.zakres),
                    etat=etat,
                    zawieszone=_zawieszony(k, osoba.id, okres.od),
                )
            )
    return HistoriaPodlegania(wiersze=tuple(wiersze), okresy=tuple(okresy), uwagi=())


def ma_kartoteke(k: Kontekst) -> bool:
    # W JDG kartoteka jest zawsze, w spółce dopiero wtedy, gdy któryś wspólnik ma okres ubezpieczenia.
    if k.firma.na_dzien(k.zegar.dzis()).forma is Forma.JDG:
        return True
    return any(usluga_kartoteka.okresy(k, osoba.id, _WSZYSTKIE_LATA) for osoba in usluga_osoby.osoby(k, None))
