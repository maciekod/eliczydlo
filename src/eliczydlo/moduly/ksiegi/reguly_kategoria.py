"""Kategoria jednostki według art. 3 ust. 1 pkt 1a-1d ustawy o rachunkowości, z przejściem między latami."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum, auto

from eliczydlo.moduly.ksiegi.dane_kategoria import DaneKategorii, StatusPoprzedni
from eliczydlo.moduly.ksiegi.dane_okres import Poczatek
from eliczydlo.moduly.ksiegi.dane_polityka import KategoriaJednostki
from eliczydlo.moduly.ksiegi.podstawy import UOR_3_1_1A
from eliczydlo.moduly.ksiegi.reguly_wspolne import brak_ksiag
from eliczydlo.silnik.firma import Ksiega
from eliczydlo.silnik.kwoty import Jednostka
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Gdy, Wiersz, Wybor

# Progi obowiązują od roku obrotowego rozpoczętego po 31.12.2023 (DU/2024/1863 art. 14 ust. 3).
OD_KATEGORII = date(2024, 1, 1)
# Pkt 1c uchylono od 1.01.2027, więc rok kończący się 31.12.2026 liczy się jeszcze według jego progów.
KONIEC_SREDNIEJ = date(2026, 12, 31)
OD_2027 = date(2027, 1, 1)

KODY_ODMOW: tuple[str, ...] = (
    "ksiegi.brak_statusu_poprzedniego",
    "ksiegi.brak_wielkosci_poprzednich",
    "ksiegi.status_niejednoznaczny",
)

# Trójka wielkości w kolejności: suma aktywów, przychody netto, zatrudnienie w etatach.
type _Trojka = tuple[Kwota, Kwota, Kwota]


class _Lata(Enum):
    # Przekroczenie w obu latach, w żadnym albo tylko w jednym (rok mieszany). Gdy liczy się tylko rok bieżący,
    # przekroczenie w nim daje W_OBU, bo wtedy nie ma drugiego roku do porównania.
    W_OBU = auto()
    W_ZADNYM = auto()
    MIESZANY = auto()


def _trojka(r: Rachunek, klucz: str, aktywa: Decimal, przychody: Decimal, zatrudnienie: Decimal) -> _Trojka:
    return (
        r.dana(f"{klucz}.aktywa", "Suma aktywów", aktywa, Jednostka.ZL),
        r.dana(f"{klucz}.przychody", "Przychody netto", przychody, Jednostka.ZL),
        r.dana(f"{klucz}.zatrudnienie", "Zatrudnienie", zatrudnienie, Jednostka.SZTUKI),
    )


def _progi(r: Rachunek, prog: str, dzien: date) -> _Trojka:
    return (
        r.przepis(f"ksiegi.{prog}_aktywa_zl", dzien),
        r.przepis(f"ksiegi.{prog}_przychody_zl", dzien),
        r.przepis(f"ksiegi.{prog}_zatrudnienie", dzien),
    )


def _przekroczenia(r: Rachunek, prog: str, czesc: str, wielkosci: _Trojka, progi: _Trojka) -> bool:
    (aktywa, przychody, zatrudnienie), (pa, pp, pz) = wielkosci, progi
    wyniki = (
        r.porownaj(f"{prog}_aktywa.{czesc}", "Suma aktywów wobec progu", aktywa, Relacja.WIEKSZE, pa),
        r.porownaj(f"{prog}_przychody.{czesc}", "Przychody wobec progu", przychody, Relacja.WIEKSZE, pp),
        r.porownaj(f"{prog}_zatrudnienie.{czesc}", "Zatrudnienie wobec progu", zatrudnienie, Relacja.WIEKSZE, pz),
    )
    # Przekroczenie to co najmniej dwie wielkości. Kwota równa progowi go nie daje, bo ustawa mówi „nie przekroczyła”.
    przekroczony = sum(wyniki) >= 2
    r.ustal(
        f"{prog}_przekroczony.{czesc}", f"Przekroczenie progu {prog}", przekroczony,
        "Próg przekracza co najmniej dwie z trzech wielkości.", (UOR_3_1_1A,),
    )
    return przekroczony


def _poprzednie(d: DaneKategorii) -> tuple[Decimal, Decimal, Decimal]:
    # Poprzedni rok bez wszystkich trzech wielkości nie da się porównać, więc bez nich reguła się nie rozstrzyga.
    if d.aktywa_poprzednie is None or d.przychody_poprzednie is None or d.zatrudnienie_poprzednie is None:
        raise Odmowa(
            "ksiegi.brak_wielkosci_poprzednich",
            "Brakuje sumy aktywów, przychodów albo zatrudnienia za poprzedni rok.",
            "Wpisz dane poprzedniego roku.",
            przepisy=(UOR_3_1_1A,),
        )
    return d.aktywa_poprzednie, d.przychody_poprzednie, d.zatrudnienie_poprzednie


def _status_poprzedni(d: DaneKategorii) -> StatusPoprzedni:
    if d.status_poprzedni is None:
        raise Odmowa(
            "ksiegi.brak_statusu_poprzedniego",
            "Progi przekroczono tylko w jednym z dwóch lat, więc decyduje kategoria z poprzedniego roku, a jej nie podano.",
            "Wpisz kategorię z poprzedniego roku.",
            przepisy=(UOR_3_1_1A,),
        )
    return d.status_poprzedni


def _lata_progu(r: Rachunek, d: DaneKategorii, prog: str, gorny: bool) -> _Lata:
    dzien = d.okres.od
    progi = _progi(r, prog, dzien)
    biezacy = _przekroczenia(
        r, prog, "biezacy", _trojka(r, f"{prog}.biezacy", d.aktywa, d.przychody, d.zatrudnienie), progi,
    )
    # Początek działalności i początek ksiąg liczą tylko rok bieżący. Wyjątek: próg górny przy początku ksiąg,
    # bo pkt 1d wymaga przekroczenia w obu latach, a jednostka, która zaczyna księgi, ma dane tylko za bieżący rok.
    if d.poczatek is Poczatek.DZIALALNOSC or (d.poczatek is Poczatek.KSIEGI and not gorny):
        return _Lata.W_OBU if biezacy else _Lata.W_ZADNYM
    if d.poczatek is Poczatek.KSIEGI and not biezacy:
        return _Lata.W_ZADNYM
    poprzedni = _przekroczenia(
        r, prog, "poprzedni", _trojka(r, f"{prog}.poprzedni", *_poprzednie(d)), progi,
    )
    if biezacy and poprzedni:
        return _Lata.W_OBU
    if biezacy or poprzedni:
        return _Lata.MIESZANY
    return _Lata.W_ZADNYM


def _kategoria(r: Rachunek, d: DaneKategorii, prog_gorny: str) -> tuple[KategoriaJednostki, bool]:
    # Najpierw mikro, potem mała, bo każdy próg zabiera status wyższej kategorii tylko przy przekroczeniu w obu latach.
    for prog, kategoria in (("mikro", KategoriaJednostki.MIKRO), ("mala", KategoriaJednostki.MALA)):
        lata = _lata_progu(r, d, prog, gorny=False)
        if lata is _Lata.W_ZADNYM:
            return kategoria, False
        if lata is _Lata.MIESZANY and _status_poprzedni(d) is StatusPoprzedni[kategoria.name]:
            return kategoria, True
    reszta = KategoriaJednostki.SREDNIA if prog_gorny == "srednia" else KategoriaJednostki.POZOSTALA
    lata = _lata_progu(r, d, prog_gorny, gorny=True)
    if lata is _Lata.W_OBU:
        return KategoriaJednostki.DUZA, False
    if lata is _Lata.W_ZADNYM:
        return reszta, False
    status = _status_poprzedni(d)
    if status is StatusPoprzedni.INNA:
        raise Odmowa(
            "ksiegi.status_niejednoznaczny",
            "Przeniesiona kategoria poprzedniego roku nie mówi, czy jednostka była duża.",
            "Wybierz dokładną kategorię.",
            przepisy=(UOR_3_1_1A,),
        )
    if status is StatusPoprzedni.DUZA:
        return KategoriaJednostki.DUZA, True
    return reszta, False


def _wynik(r: Rachunek, d: DaneKategorii, prog_gorny: str) -> Obliczenie:
    kategoria, z_poprzedniego = _kategoria(r, d, prog_gorny)
    r.ustal(
        "kategoria", "Kategoria jednostki", kategoria.name,
        "Kategoria wynika z progów art. 3 ust. 1 pkt 1a-1d dla roku obrotowego.", (UOR_3_1_1A,),
    )
    r.ustal(
        "status_utrzymany", "Kategoria z poprzedniego roku", z_poprzedniego,
        "Kategoria przyszła z poprzedniego roku, bo w roku mieszanym decyduje jego status.", (UOR_3_1_1A,),
    )
    return r.wynik()


def kategoria_do_2026(r: Rachunek, d: DaneKategorii) -> Obliczenie:
    # Do końca 2026 r. próg górny to pkt 1c (średnia), który nie zna kategorii „pozostała”.
    return _wynik(r, d, "srednia")


def kategoria_od_2027(r: Rachunek, d: DaneKategorii) -> Obliczenie:
    # Od 2027 r. pkt 1c jest uchylony, więc próg górny bierze się z pkt 1d (duża).
    return _wynik(r, d, "duza")


_GDY = Gdy(ksiega=(Ksiega.KSIEGI_RACHUNKOWE,))

WYBOR_KATEGORIA: Wybor[DaneKategorii] = Wybor(
    klucz="ksiegi.kategoria_jednostki",
    od=OD_KATEGORII,
    wiersze=(
        Wiersz(gdy=_GDY, regula=kategoria_do_2026, okno=Okno(OD_KATEGORII, KONIEC_SREDNIEJ)),
        Wiersz(gdy=_GDY, regula=kategoria_od_2027, okno=Okno(OD_2027, None)),
        brak_ksiag(OD_KATEGORII),
    ),
)
