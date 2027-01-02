"""Kwoty na fakturze: netto, podatek i brutto według stawek, metody i sumowania (art. 106e ust. 1 pkt 9 do 15, ust. 7 do 11).

Każda reguła liczy na dzień czynności (art. 41 ust. 14a). Kwota podatku liczy się w złotych, a dla waluty obcej
po przeliczeniu (ust. 11). Grosze zaokrągla się od połowy: końcówka poniżej 0,5 grosza znika, od 0,5 grosza w górę.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.vat.dane_faktura import (
    DaneRachunkuFaktury,
    MetodaKwot,
    PozycjaRachunku,
    StawkaFaktury,
    SumowaniePodatku,
    WalutaFaktury,
)
from eliczydlo.moduly.vat.podstawy import OD
from eliczydlo.moduly.vat.podstawy_faktura import (
    VAT_106E_1_7,
    VAT_106E_1_10,
    VAT_106E_1_12,
    VAT_106E_1_14,
    VAT_106E_4_3,
    VAT_106E_11,
)
from eliczydlo.silnik.firma import StatusVat
from eliczydlo.silnik.kwoty import Jednostka, Zaokraglenie
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Gdy, Wiersz, Wybor

# Klucze stawek z tabeli w `vat.toml`. Kod stawki wybiera użytkownik; tu tylko mapa na klucz podatku.
KLUCZE_STAWEK: dict[StawkaFaktury, str] = {
    StawkaFaktury.PODSTAWOWA: "vat.stawka_podstawowa",
    StawkaFaktury.OBNIZONA: "vat.stawka_obnizona",
    StawkaFaktury.OBNIZONA_DRUGA: "vat.stawka_obnizona_druga",
    StawkaFaktury.WDT: "vat.stawka_wdt",
    StawkaFaktury.EKSPORT: "vat.stawka_eksport",
}
# Kod stawki w bazie dla każdej stawki z formularza (lista z planu N04-3-3).
KODY_STAWEK: dict[StawkaFaktury, str] = {
    StawkaFaktury.PODSTAWOWA: "23",
    StawkaFaktury.OBNIZONA: "8",
    StawkaFaktury.OBNIZONA_DRUGA: "5",
    StawkaFaktury.ZERO_KRAJ: "0 KR",
    StawkaFaktury.WDT: "0 WDT",
    StawkaFaktury.EKSPORT: "0 EX",
    StawkaFaktury.ZWOLNIONA: "zw",
    StawkaFaktury.NP_I: "np I",
    StawkaFaktury.NP_II: "np II",
    StawkaFaktury.ODWROTNE: "oo",
    StawkaFaktury.OSS: "OSS",
}
KODY_ODMOW: tuple[str, ...] = (
    "vat.faktura_bez_pozycji",
    "vat.faktura_stawka_oss",
    "vat.faktura_opust",
)


@dataclass(frozen=True, slots=True)
class _Grupa:
    # Grupa to jedna stawka albo jedna stawka OSS. Kolejność grup to kolejność pierwszego wystąpienia.
    nazwa: str
    stawka: StawkaFaktury
    stawka_oss: Decimal | None
    pozycje: tuple[int, ...]


def _jednostka(waluta: WalutaFaktury) -> Jednostka:
    match waluta:
        case WalutaFaktury.PLN:
            return Jednostka.ZL
        case WalutaFaktury.EUR:
            return Jednostka.EUR
        case WalutaFaktury.INNA:
            return Jednostka.WALUTA


def _sprawdz_pozycje(d: DaneRachunkuFaktury) -> None:
    if not d.pozycje:
        raise Odmowa(
            "vat.faktura_bez_pozycji",
            "Faktura nie ma żadnej pozycji.",
            "Dodaj co najmniej jedną pozycję.",
            pole="pozycje",
            przepisy=(VAT_106E_1_7,),
        )
    for i, poz in enumerate(d.pozycje):
        if poz.stawka is StawkaFaktury.OSS and poz.stawka_oss is None:
            raise Odmowa(
                "vat.faktura_stawka_oss",
                "Ta sprzedaż wymaga stawki VAT państwa nabywcy.",
                "Wpisz stawkę w procentach.",
                pole=f"pozycje.{i}.stawka_oss",
                przepisy=(VAT_106E_1_12,),
            )


def _grupy(d: DaneRachunkuFaktury) -> list[_Grupa]:
    # Zbiera numery pozycji w grupach, bo grupa to suma pozycji o tej samej stawce (ust. 9 planu).
    kolejnosc: list[str] = []
    pozycje: dict[str, list[int]] = {}
    info: dict[str, tuple[StawkaFaktury, Decimal | None]] = {}
    for i, poz in enumerate(d.pozycje):
        if poz.stawka is StawkaFaktury.OSS:
            # Różne stawki OSS to różne grupy, w kolejności wystąpienia (oss_0, oss_1, ...).
            nazwa = next(
                (n for n in kolejnosc if info[n][0] is StawkaFaktury.OSS and info[n][1] == poz.stawka_oss),
                None,
            )
            if nazwa is None:
                nazwa = f"oss_{sum(1 for n in kolejnosc if info[n][0] is StawkaFaktury.OSS)}"
                kolejnosc.append(nazwa)
                info[nazwa] = (StawkaFaktury.OSS, poz.stawka_oss)
                pozycje[nazwa] = []
        else:
            nazwa = poz.stawka.name.lower()
            if nazwa not in info:
                kolejnosc.append(nazwa)
                info[nazwa] = (poz.stawka, None)
                pozycje[nazwa] = []
        pozycje[nazwa].append(i)
    return [
        _Grupa(n, info[n][0], info[n][1], tuple(pozycje[n])) for n in kolejnosc
    ]


def _pozycja_wartosc(r: Rachunek, i: int, poz: PozycjaRachunku, jednostka: Jednostka) -> Kwota:
    # Wartość z ceny umówionej: cena razy ilość minus opust. Zaokrąglenie dopiero na końcu pozycji.
    cena = r.dana(f"cena.{i}", "Cena jednostkowa", poz.cena, jednostka)
    ilosc = r.dana(f"ilosc.{i}", "Ilość", poz.ilosc, Jednostka.SZTUKI)
    opust = r.dana(f"opust.{i}", "Opust", poz.opust, jednostka)
    cena_razem = r.iloczyn(f"cena_razem.{i}", "Cena razy ilość", cena, ilosc)
    if not r.porownaj(
        f"opust_w_cenie.{i}", "Opust mieści się w wartości pozycji", opust, Relacja.NIE_WIEKSZE, cena_razem,
        (VAT_106E_1_10,),
    ):
        raise Odmowa(
            "vat.faktura_opust",
            "Opust jest większy niż wartość pozycji.",
            "Popraw kwotę opustu albo cenę.",
            pole=f"pozycje.{i}.opust",
            przepisy=(VAT_106E_1_10,),
        )
    return r.roznica(f"wartosc_dokladna.{i}", "Wartość pozycji przed zaokrągleniem", cena_razem, opust)


def _stawka(r: Rachunek, g: _Grupa, dzien_czynnosci: date) -> Kwota | None:
    # Stawka raz na grupę. Stawka bez klucza w tabeli to grupa bez podatku, więc zwraca None.
    if g.stawka is StawkaFaktury.OSS:
        assert g.stawka_oss is not None
        return r.dana(f"stawka.{g.nazwa}", "Stawka VAT państwa nabywcy", g.stawka_oss, Jednostka.ULAMEK)
    klucz = KLUCZE_STAWEK.get(g.stawka)
    if klucz is None:
        return None
    return r.przepis(klucz, dzien_czynnosci, jako=f"stawka.{g.nazwa}")


def _podatek(
    r: Rachunek,
    klucz: str,
    x: Kwota,
    stawka: Kwota | None,
    metoda: MetodaKwot,
    mianownik: Kwota | None,
    jednostka: Jednostka,
) -> Kwota:
    # Wzór wspólny dla pozycji i grupy. Grupa bez podatku daje zero w jednostce faktury.
    if stawka is None:
        return r.suma(klucz, "Podatek zero", jednostka=jednostka)
    if metoda is MetodaKwot.OD_NETTO or stawka.wartosc == 0:
        return r.iloczyn(klucz, "Podatek przed zaokrągleniem", x, stawka, przepisy=(VAT_106E_11,))
    # OD_BRUTTO: KP = WB × SP / (100 + SP), czyli licznik dzielony przez mianownik (ust. 7).
    assert mianownik is not None
    licznik = r.iloczyn(f"licznik_{klucz}", "Wartość brutto razy stawka", x, stawka)
    return r.iloraz(klucz, "Podatek przed zaokrągleniem", licznik, mianownik, przepisy=(VAT_106E_1_14,))


def kwoty_faktury(r: Rachunek, d: DaneRachunkuFaktury) -> Obliczenie:
    _sprawdz_pozycje(d)
    jednostka = _jednostka(d.waluta)
    dzien_czynnosci = d.dzien_czynnosci
    sumowanie = d.sumowanie
    grupy = _grupy(d)
    netto_pozycji: dict[int, Kwota] = {}
    brutto_pozycji: dict[int, Kwota] = {}
    podatek_pozycji: dict[int, Kwota] = {}
    for g in grupy:
        stawka = _stawka(r, g, dzien_czynnosci)
        mianownik = None
        if d.metoda is MetodaKwot.OD_BRUTTO and stawka is not None and stawka.wartosc > 0:
            # Sto procent i stawka, czyli mianownik wzoru KP = WB × SP / (100 + SP) po podzieleniu przez 100.
            jeden = r.iloraz(f"jeden.{g.nazwa}", "Sto procent", stawka, stawka)
            mianownik = r.suma(f"mianownik.{g.nazwa}", "Sto procent i stawka", jeden, stawka, jednostka=Jednostka.ULAMEK)
        for i in g.pozycje:
            poz = d.pozycje[i]
            wartosc = _pozycja_wartosc(r, i, poz, jednostka)
            if d.metoda is MetodaKwot.OD_NETTO:
                netto = r.zaokraglij(
                    f"netto_pozycji.{i}", "Wartość netto pozycji", wartosc, Zaokraglenie.GROSZ_OD_POLOWY,
                    (VAT_106E_11,),
                )
                podatek_dok = _podatek(r, f"podatek_pozycji_dokladny.{i}", netto, stawka, d.metoda, mianownik, jednostka)
                podatek = r.zaokraglij(
                    f"podatek_pozycji.{i}", "Podatek pozycji", podatek_dok, Zaokraglenie.GROSZ_OD_POLOWY, (VAT_106E_11,),
                )
                brutto = r.suma(f"brutto_pozycji.{i}", "Wartość brutto pozycji", netto, podatek, jednostka=jednostka)
            else:
                brutto = r.zaokraglij(
                    f"brutto_pozycji.{i}", "Wartość brutto pozycji", wartosc, Zaokraglenie.GROSZ_OD_POLOWY,
                    (VAT_106E_11,),
                )
                podatek_dok = _podatek(r, f"podatek_pozycji_dokladny.{i}", brutto, stawka, d.metoda, mianownik, jednostka)
                podatek = r.zaokraglij(
                    f"podatek_pozycji.{i}", "Podatek pozycji", podatek_dok, Zaokraglenie.GROSZ_OD_POLOWY, (VAT_106E_11,),
                )
                netto = r.roznica(f"netto_pozycji.{i}", "Wartość netto pozycji", brutto, podatek)
            netto_pozycji[i] = netto
            brutto_pozycji[i] = brutto
            podatek_pozycji[i] = podatek

    # Grupa: podatek od sumy grupy (OD_SUMY) albo suma podatków pozycji (Z_POZYCJI), potem druga kwota z pary (ust. 9).
    netto_grupy: list[Kwota] = []
    podatek_grupy: list[Kwota] = []
    brutto_grupy: list[Kwota] = []
    for g in grupy:
        stawka = _stawka(r, g, dzien_czynnosci)
        if d.metoda is MetodaKwot.OD_NETTO:
            suma_netto = r.suma(
                f"netto.{g.nazwa}", "Wartość sprzedaży netto grupy",
                *(netto_pozycji[i] for i in g.pozycje), jednostka=jednostka,
            )
            if sumowanie is SumowaniePodatku.OD_SUMY:
                podatek_g = _podatek(r, f"podatek.{g.nazwa}", suma_netto, stawka, d.metoda, None, jednostka)
            else:
                podatek_g = r.suma(
                    f"podatek.{g.nazwa}", "Podatek z pozycji",
                    *(podatek_pozycji[i] for i in g.pozycje), jednostka=jednostka,
                )
            brutto_g = r.suma(f"brutto.{g.nazwa}", "Kwota należności grupy", suma_netto, podatek_g, jednostka=jednostka)
            netto_grupy.append(suma_netto)
        else:
            suma_brutto = r.suma(
                f"brutto.{g.nazwa}", "Wartość sprzedaży brutto grupy",
                *(brutto_pozycji[i] for i in g.pozycje), jednostka=jednostka,
            )
            if sumowanie is SumowaniePodatku.OD_SUMY:
                mianownik = None
                if stawka is not None and stawka.wartosc > 0:
                    jeden = r.iloraz(f"jeden.{g.nazwa}", "Sto procent", stawka, stawka)
                    mianownik = r.suma(
                        f"mianownik.{g.nazwa}", "Sto procent i stawka", jeden, stawka, jednostka=Jednostka.ULAMEK,
                    )
                podatek_g = _podatek(r, f"podatek.{g.nazwa}", suma_brutto, stawka, d.metoda, mianownik, jednostka)
            else:
                podatek_g = r.suma(
                    f"podatek.{g.nazwa}", "Podatek z pozycji",
                    *(podatek_pozycji[i] for i in g.pozycje), jednostka=jednostka,
                )
            netto_g = r.roznica(f"netto.{g.nazwa}", "Wartość sprzedaży netto grupy", suma_brutto, podatek_g)
            brutto_g = suma_brutto
            netto_grupy.append(netto_g)
        podatek_grupy.append(podatek_g)
        brutto_grupy.append(brutto_g)

    netto = r.suma("netto", "Wartość sprzedaży netto", *netto_grupy, jednostka=jednostka)
    podatek = r.suma("podatek", "Kwota podatku", *podatek_grupy, jednostka=jednostka)
    brutto = r.suma("brutto", "Kwota należności ogółem", *brutto_grupy, jednostka=jednostka)
    return r.wynik(netto, podatek, brutto)


# Zwolniony z VAT nie wystawia faktury z podatkiem: tylko zwolnienie, NP I i NP II. Reszta daje odmowę.
_ZWOLNIONY_DOZWOLONE: frozenset[StawkaFaktury] = frozenset({StawkaFaktury.ZWOLNIONA, StawkaFaktury.NP_I, StawkaFaktury.NP_II})


def kwoty_faktury_zwolnionego(r: Rachunek, d: DaneRachunkuFaktury) -> Obliczenie:
    for i, poz in enumerate(d.pozycje):
        if poz.stawka not in _ZWOLNIONY_DOZWOLONE:
            raise Odmowa(
                "vat.faktura_stawka_zwolnionego",
                "Firma zwolniona z VAT nie wystawia faktury ze stawką podatku.",
                "Wybierz zwolnienie albo popraw status VAT firmy.",
                pole=f"pozycje.{i}.stawka_kod",
                przepisy=(VAT_106E_4_3,),
            )
    return kwoty_faktury(r, d)


KWOTY_FAKTURY: Wybor[DaneRachunkuFaktury] = Wybor(
    klucz="vat.kwoty_faktury",
    od=OD,
    wiersze=(
        Wiersz(gdy=Gdy(vat=(StatusVat.CZYNNY,)), regula=kwoty_faktury, okno=Okno(OD, None)),
        Wiersz(gdy=Gdy(vat=(StatusVat.ZWOLNIONY,)), regula=kwoty_faktury_zwolnionego, okno=Okno(OD, None)),
    ),
)
