"""Usługa kwot na fakturze: liczy netto, podatek i brutto oraz listę stawek do formularza. Nic nie zapisuje.

Kody stawek z tabeli są w tej samej kolejności co `StawkaFaktury`, żeby formularz pokazywał stawki stabilnie.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.vat.dane_faktura import (
    DaneKwotFaktury,
    DaneRachunkuFaktury,
    KwotaPozycji,
    KwotaStawki,
    KwotyFaktury,
    PozycjaRachunku,
    StawkaFaktury,
    WalutaFaktury,
)
from eliczydlo.moduly.vat.podstawy_faktura import VAT_106E_1_12, VAT_106E_11
from eliczydlo.moduly.vat.reguly_kwoty_faktury import KODY_STAWEK as _KOD_STAWKI
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.moduly.vat.reguly_kwoty_faktury import KWOTY_FAKTURY
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.moduly.vat.podstawy_faktura import VAT_106E_1_14

KODY_ODMOW: tuple[str, ...] = (
    "vat.faktura_waluta",
    "vat.faktura_stawka_nieznana",
)

# Kod w bazie i klucz tabeli stawki, w kolejności list wyboru. Nazwa liczy się z danych.
_KODY_Z_TABELI: tuple[tuple[str, str], ...] = (
    ("23", "vat.stawka_podstawowa"),
    ("8", "vat.stawka_obnizona"),
    ("5", "vat.stawka_obnizona_druga"),
)
_KODY_STALE: tuple[tuple[str, str], ...] = (
    ("0 KR", "0 %"),
    ("0 WDT", "0 %"),
    ("0 EX", "0 %"),
    ("zw", "zwolnione"),
    ("np I", "poza Polską"),
    ("np II", "usługa dla firmy z UE"),
    ("oo", "odwrotne obciążenie"),
    ("OSS", "stawka państwa nabywcy"),
)


# Kod stawki w bazie dla kodów innych niż z tabeli. Zgodny z listą z planu N04-3-3.
_KOD_STAWKI: dict[StawkaFaktury, str] = {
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


def _procent(ulamek: Decimal) -> str:
    # 0,23 daje „23 %”, bez zer na końcu.
    procent = (ulamek * 100).normalize()
    return f"{procent:f} %"


def kody_stawek(k: Kontekst, dzien: date) -> tuple[tuple[str, str], ...]:
    # Kody z tabeli dostają nazwę z danych na dzień. Pozostałe mają nazwę stałą z planu.
    z_tabeli = tuple((kod, _procent(k.przepisy.wartosc(klucz, dzien).wartosc)) for kod, klucz in _KODY_Z_TABELI)
    return z_tabeli + _KODY_STALE


_KOD_NA_STAWKE: dict[str, StawkaFaktury] = {kod: stawka for stawka, kod in _KOD_STAWKI.items()}


def _waluta(kod: str) -> WalutaFaktury:
    # PLN i EUR maja osobne jednostki, inne trzy wielkie litery to waluta obca w INNA. Reszta to błąd formularza.
    if kod == "PLN":
        return WalutaFaktury.PLN
    if kod == "EUR":
        return WalutaFaktury.EUR
    if len(kod) == 3 and kod.isascii() and kod.isalpha() and kod.isupper():
        return WalutaFaktury.INNA
    raise Odmowa(
        "vat.faktura_waluta",
        "Program nie zna tej waluty.",
        "Wpisz trzyliterowy kod waluty, np. USD.",
        pole="waluta",
        przepisy=(VAT_106E_11,),
    )


def _stawka_z_kodu(kod: str, i: int) -> StawkaFaktury:
    stawka = _KOD_NA_STAWKE.get(kod)
    if stawka is None:
        raise Odmowa(
            "vat.faktura_stawka_nieznana",
            "Program nie zna tej stawki VAT.",
            "Wybierz stawkę z listy.",
            pole=f"pozycje.{i}.stawka_kod",
            przepisy=(VAT_106E_1_12,),
        )
    return stawka


def rachunek_z_formularza(d: DaneKwotFaktury) -> DaneRachunkuFaktury:
    # Formularz daje kody i napisy, reguła dostaje enumy. Odmowy waluty i kodu stawki zgłasza tu.
    waluta = _waluta(d.waluta)
    pozycje = tuple(
        PozycjaRachunku(
            stawka=_stawka_z_kodu(p.stawka_kod, i),
            cena=p.cena,
            ilosc=p.ilosc,
            opust=p.opust,
            stawka_oss=None if p.stawka_oss is None else p.stawka_oss / 100,
        )
        for i, p in enumerate(d.pozycje)
    )
    return DaneRachunkuFaktury(
        dzien_czynnosci=d.dzien_czynnosci,
        metoda=d.metoda,
        sumowanie=d.sumowanie,
        waluta=waluta,
        pozycje=pozycje,
    )


def kwoty_faktury(k: Kontekst, polecenie: DaneRachunkuFaktury) -> KwotyFaktury:
    o = policz(KWOTY_FAKTURY, polecenie, cechy=k.firma.na_dzien(polecenie.dzien_czynnosci),
               na_dzien=polecenie.dzien_czynnosci, przepisy=k.przepisy)
    pozycje = tuple(
        KwotaPozycji(
            netto=o.kwota(f"netto_pozycji.{i}").wartosc,
            podatek=o.kwota(f"podatek_pozycji.{i}").wartosc,
            brutto=o.kwota(f"brutto_pozycji.{i}").wartosc,
        )
        for i in range(len(polecenie.pozycje))
    )
    stawki = tuple(
        KwotaStawki(
            stawka_kod=kod,
            stawka=_stawka_ulamek(k, polecenie, kod),
            netto=_suma_grup(o, polecenie, kod, "netto"),
            podatek=_suma_grup(o, polecenie, kod, "podatek"),
            brutto=_suma_grup(o, polecenie, kod, "brutto"),
        )
        for kod, _grupa in _grupy_kodow(polecenie)
    )
    return KwotyFaktury(
        pozycje=pozycje,
        stawki=stawki,
        netto=o.kwota("netto").wartosc,
        podatek=o.kwota("podatek").wartosc,
        brutto=o.kwota("brutto").wartosc,
        obliczenie=o,
    )


def _suma_grup(o: Obliczenie, polecenie: DaneRachunkuFaktury, kod: str, kolumna: str) -> Decimal:
    # Jeden element na kod, także dla OSS z kilkoma grupami: suma wszystkich grup tego kodu (P_13_5 jest jedno).
    grupy = [
        f"{kolumna}.oss_{n}"
        for n in range(len({p.stawka_oss for p in polecenie.pozycje if p.stawka is StawkaFaktury.OSS}))
    ] if kod == "OSS" else [f"{kolumna}.{_nazwa_grupy(polecenie, kod)}"]
    return sum((o.kwota(klucz).wartosc for klucz in grupy), Decimal(0))


def _nazwa_grupy(polecenie: DaneRachunkuFaktury, kod: str) -> str:
    for poz in polecenie.pozycje:
        if _KOD_STAWKI[poz.stawka] == kod:
            return poz.stawka.name.lower()
    raise ValueError(f"Brak grupy dla kodu {kod}.")


def _stawka_ulamek(k: Kontekst, polecenie: DaneRachunkuFaktury, kod: str) -> Decimal | None:
    # Ułamek stawki z tabeli, gdy kod ją ma. Stawka OSS to None, bo jej nie ma w tabeli, a przy dwóch różnych
    # stawkach państwa nabywcy nie ma jednej wartości na fakturę (FA(3) P_13_5).
    if kod == "OSS":
        oss = {p.stawka_oss for p in polecenie.pozycje if p.stawka is StawkaFaktury.OSS}
        return next(iter(oss)) if len(oss) == 1 else None
    for stawka, klucz in _KLUCZE_Z_KODU:
        if _KOD_STAWKI[stawka] == kod:
            return k.przepisy.wartosc(klucz, polecenie.dzien_czynnosci).wartosc
    return None


_KLUCZE_Z_KODU: tuple[tuple[StawkaFaktury, str], ...] = (
    (StawkaFaktury.PODSTAWOWA, "vat.stawka_podstawowa"),
    (StawkaFaktury.OBNIZONA, "vat.stawka_obnizona"),
    (StawkaFaktury.OBNIZONA_DRUGA, "vat.stawka_obnizona_druga"),
    (StawkaFaktury.WDT, "vat.stawka_wdt"),
    (StawkaFaktury.EKSPORT, "vat.stawka_eksport"),
)


def _grupy_kodow(polecenie: DaneRachunkuFaktury) -> tuple[tuple[str, str], ...]:
    # Kod stawki w wyniku i nazwa grupy w śladzie. OSS ma jeden element, nawet gdy stawek państwa jest kilka,
    # bo baza ma jeden wiersz na stawkę, a FA(3) jedno pole P_13_5.
    wynik: list[tuple[str, str]] = []
    for poz in polecenie.pozycje:
        if poz.stawka is StawkaFaktury.OSS:
            kod, grupa = "OSS", "oss_0"
        else:
            kod, grupa = _KOD_STAWKI[poz.stawka], poz.stawka.name.lower()
        if not any(k == kod for k, _ in wynik):
            wynik.append((kod, grupa))
    return tuple(wynik)
