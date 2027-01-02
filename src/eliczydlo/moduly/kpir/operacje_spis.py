"""Operacje spisu z natury KPiR: zapis, przejęcie i wycofanie spisu oraz lista spisów roku. Bez reguł i SQL."""

from __future__ import annotations

from datetime import date
from typing import Never

from eliczydlo.moduly.kpir import usluga_spis, usluga_spis_podglad
from eliczydlo.moduly.kpir.dane_spis_podglad import PodgladSpisuPelny, PodgladSpisuVat, UstawSpisCoMiesiac
from eliczydlo.moduly.kpir.dane_spis import (
    PodgladSpisu,
    PokazSpisy,
    PrzejmijSpis,
    RodzajSpisu,
    Spis,
    WycofajSpis,
    WynikSpisow,
    WynikSpisu,
    ZapiszSpis,
)
from eliczydlo.moduly.kpir.dane_wycena import RodzajSkladnika
from eliczydlo.moduly.vat.dane_remanent import PowodSpisu
from eliczydlo.moduly.kpir.usluga_obowiazek import dostepnosc_ksiegi
from eliczydlo.operacje.deklaracja import (
    CzynnoscWiersza,
    KolumnaWyniku,
    KrokPotwierdzenia,
    Menu,
    Operacja,
    PoleWejscia,
    Skutek,
    WynikKarta,
    WynikLista,
)
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import kwota_tekst
from eliczydlo.silnik.transakcja import transakcja

_NAZWY_RODZAJU: tuple[tuple[RodzajSpisu, str], ...] = (
    (RodzajSpisu.POCZATEK_ROKU, "Początek roku"),
    (RodzajSpisu.KONIEC_ROKU, "Koniec roku"),
    (RodzajSpisu.ROZPOCZECIE, "Rozpoczęcie działalności"),
    (RodzajSpisu.UTRATA_RYCZALTU, "Utrata ryczałtu"),
    (RodzajSpisu.ZMIANA_WSPOLNIKA, "Zmiana wspólnika"),
    (RodzajSpisu.ZMIANA_UDZIALOW, "Zmiana udziałów"),
    (RodzajSpisu.LIKWIDACJA, "Likwidacja"),
    (RodzajSpisu.MIESIECZNY, "Miesięczny"),
    (RodzajSpisu.ZARZADZONY, "Zarządzony"),
)
_NAZWY_POWODU_VAT: tuple[tuple[PowodSpisu, str], ...] = (
    (PowodSpisu.ZAPRZESTANIE, "Zaprzestanie działalności"),
    (PowodSpisu.ROZWIAZANIE_SPOLKI, "Rozwiązanie spółki"),
    (PowodSpisu.BEZCZYNNOSC, "Bezczynność"),
)
_NAZWY_SKLADNIKA: tuple[tuple[RodzajSkladnika, str], ...] = (
    (RodzajSkladnika.TOWAR, "Towar"),
    (RodzajSkladnika.MATERIAL, "Materiał"),
    (RodzajSkladnika.WYROB, "Wyrób"),
    (RodzajSkladnika.ODPAD, "Odpad"),
    (RodzajSkladnika.PRODUKCJA_USLUG, "Produkcja usług"),
    (RodzajSkladnika.WARTOSC_DEWIZOWA, "Wartość dewizowa"),
    (RodzajSkladnika.ZWIERZE, "Zwierzę"),
    (RodzajSkladnika.OBCY, "Towar obcy"),
)


def _zapisz(k: Kontekst, p: ZapiszSpis) -> WynikSpisu:
    with transakcja(k.conn):
        return usluga_spis.zapisz_spis(k, p)


def _przejmij(k: Kontekst, p: PrzejmijSpis) -> WynikSpisu:
    with transakcja(k.conn):
        return usluga_spis.przejmij_spis(k, p)


def _wycofaj(k: Kontekst, p: WycofajSpis) -> None:
    with transakcja(k.conn):
        usluga_spis.wycofaj_spis(k, p)


def _pytanie_zapisu(p: PodgladSpisu) -> str:
    if p.rodzaj is RodzajSpisu.LIKWIDACJA:
        return (
            f"Zapisać spis na dzień likwidacji {p.dzien:%d.%m.%Y}: "
            f"{p.liczba_pozycji} pozycji, {kwota_tekst(p.wartosc)} zł?"
        )
    return f"Zapisać spis z {p.dzien:%d.%m.%Y}: {p.liczba_pozycji} pozycji, {kwota_tekst(p.wartosc)} zł?"


def _podglad_spisu(k: Kontekst, p: PodgladSpisuVat) -> PodgladSpisuPelny:
    return usluga_spis_podglad.podglad_spisu(k, p.spis, p.vat)


def _ustaw_spis_co_miesiac(k: Kontekst, p: UstawSpisCoMiesiac) -> None:
    with transakcja(k.conn):
        usluga_spis_podglad.ustaw_spis_co_miesiac(k, p)


def _zdanie_podgladu(w: PodgladSpisuPelny) -> str:
    czesci = [f"Spis na {w.podstawa.dzien:%d.%m.%Y}, wartość {kwota_tekst(w.podstawa.wartosc)} zł."]
    if w.roznica is not None:
        czesci.append(f"Różnica z poprzednim spisem: {kwota_tekst(w.roznica)} zł.")
    if w.vat_od_towarow is not None:
        czesci.append(f"VAT od towarów: {kwota_tekst(w.vat_od_towarow)} zł.")
    if w.powod_braku_vat is not None:
        czesci.append(f"VAT nie policzy się: {w.powod_braku_vat.komunikat} {w.powod_braku_vat.co_dalej}")
    return " ".join((*czesci, *w.skutki))


def _pola_spisu() -> tuple[PoleWejscia, ...]:
    return (
        PoleWejscia("rodzaj", "Rodzaj spisu", nazwy=_NAZWY_RODZAJU),
        PoleWejscia("dzien", "Dzień spisu"),
        PoleWejscia("zakonczono", "Dzień zakończenia wyceny"),
        PoleWejscia("po_cenach_nabycia", "Wycena po cenach nabycia"),
        PoleWejscia("pozycje", "Składniki spisu", pozycje=_pola_pozycji()),
        PoleWejscia("spis_pusty", "Spis jest pusty"),
        PoleWejscia("pomniejszenie_22p", "Pomniejszenie z art. 22p"),
        PoleWejscia("pomniejszenie_niezaplacone", "Koszty niezapłaconych zakupów"),
        PoleWejscia("koryguje_id", "Spis poprawiany", nieobowiazkowe=True, ukryte=True),
        PoleWejscia("powod", "Powód poprawki", nieobowiazkowe=True),
    )


def _pola_vat() -> tuple[PoleWejscia, ...]:
    return (
        PoleWejscia("powod", "Powód spisu przy likwidacji", nazwy=_NAZWY_POWODU_VAT),
        PoleWejscia("wniosek_ceidg", "Czy złożono wniosek o wykreślenie z CEIDG", nieobowiazkowe=True),
        PoleWejscia("ostatnia_czynnosc", "Dzień ostatniej czynności", nieobowiazkowe=True),
        PoleWejscia(
            "pozycje",
            "Pozycje spisu do VAT",
            pozycje=(
                PoleWejscia("numer", "Numer pozycji od zera"),
                PoleWejscia("bylo_odliczenie", "Było odliczenie VAT"),
                PoleWejscia("wartosc_na_dzien_spisu", "Wartość na dzień spisu"),
            ),
        ),
    )


def _blokada_wycofania(spis: Spis) -> str:
    return "" if spis.rodzaj is RodzajSpisu.MIESIECZNY else "Ten spis popraw korektą."


def _pola_pozycji() -> tuple[PoleWejscia, ...]:
    return (
        PoleWejscia("rodzaj", "Rodzaj składnika", nazwy=_NAZWY_SKLADNIKA),
        PoleWejscia("nazwa", "Nazwa składnika"),
        PoleWejscia("jednostka_miary", "Jednostka miary"),
        PoleWejscia("ilosc", "Ilość"),
        PoleWejscia("cena_pierwotna", "Cena zakupu albo kosztu", nieobowiazkowe=True),
        PoleWejscia("cena_biezaca", "Cena rynkowa z dnia spisu", nieobowiazkowe=True),
        PoleWejscia("materialy_bezposrednie", "Materiały bezpośrednie na jednostkę", nieobowiazkowe=True),
        PoleWejscia("kurs_sredni", "Kurs NBP na koniec roku", nieobowiazkowe=True),
        PoleWejscia("gatunek", "Gatunek zwierzęcia", nieobowiazkowe=True),
        PoleWejscia("grupa", "Grupa zwierzęcia", nieobowiazkowe=True),
        PoleWejscia("waga", "Waga zwierzęcia", nieobowiazkowe=True),
        PoleWejscia("wlasciciel", "Właściciel towaru obcego", nieobowiazkowe=True),
        PoleWejscia("stawka_vat", "Stawka VAT przy likwidacji", nieobowiazkowe=True),
    )


type OperacjaSpisu = (
    Operacja[ZapiszSpis, WynikSpisu, Never, PodgladSpisu]
    | Operacja[PrzejmijSpis, WynikSpisu, Never, Never]
    | Operacja[WycofajSpis, None, Never, Never]
    | Operacja[PokazSpisy, WynikSpisow, Spis, Never]
    | Operacja[PodgladSpisuVat, PodgladSpisuPelny, Never, Never]
    | Operacja[UstawSpisCoMiesiac, None, Never, Never]
)

OPERACJE: tuple[OperacjaSpisu, ...] = (
    Operacja(
        klucz="kpir.zapisz_spis",
        nazwa="Spis z natury",
        opis="Spis składników z wyceną. Wpis w kolumnie Inne dostaje wartość spisu, także gdy wynosi zero.",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszSpis,
        wykonaj=_zapisz,
        pola=(
            PoleWejscia("rodzaj", "Rodzaj spisu", nazwy=_NAZWY_RODZAJU),
            PoleWejscia("dzien", "Dzień spisu"),
            PoleWejscia("zakonczono", "Dzień zakończenia wyceny"),
            PoleWejscia("po_cenach_nabycia", "Wycena po cenach nabycia"),
            PoleWejscia("pozycje", "Składniki spisu", pozycje=_pola_pozycji()),
            PoleWejscia("spis_pusty", "Spis jest pusty"),
            PoleWejscia("pomniejszenie_22p", "Pomniejszenie z art. 22p"),
            PoleWejscia("pomniejszenie_niezaplacone", "Koszty niezapłaconych zakupów"),
            PoleWejscia("koryguje_id", "Spis poprawiany", nieobowiazkowe=True, ukryte=True),
            PoleWejscia("powod", "Powód poprawki", nieobowiazkowe=True),
        ),
        wynik=WynikKarta(
            lambda w: " ".join(
                (f"Spis zapisano na {w.spis.dzien:%d.%m.%Y}, wartość {kwota_tekst(w.spis.wartosc)} zł.", *w.uwagi)
            )
        ),
        cofniecie="Spis poprawisz korektą.",
        dzien=lambda p: p.dzien,
        dostepnosc=dostepnosc_ksiegi,
        potwierdzenie=KrokPotwierdzenia(
            podglad=usluga_spis.podglad_spisu,
            pytanie=_pytanie_zapisu,
            dane=(
                KolumnaWyniku("dzien", "Dzień"),
                KolumnaWyniku("liczba_pozycji", "Liczba pozycji"),
                KolumnaWyniku("wartosc", "Wartość"),
            ),
            przycisk="Zapisz spis",
        ),
        ekran="/ksiega/spis",
    ),
    Operacja(
        klucz="kpir.przejmij_spis",
        nazwa="Przejmij spis z 31 grudnia",
        opis="Spis z 31 grudnia wpisuje się na 1 stycznia tą samą wartością, bez nowej wyceny.",
        skutek=Skutek.ZAPIS,
        polecenie=PrzejmijSpis,
        wykonaj=_przejmij,
        pola=(PoleWejscia("rok", "Rok"),),
        wynik=WynikKarta(lambda w: f"Spis przejęto na {w.spis.dzien:%d.%m.%Y}, wartość {kwota_tekst(w.spis.wartosc)} zł."),
        cofniecie="Spis poprawisz korektą.",
        dzien=lambda p: date(p.rok, 1, 1),
        dostepnosc=dostepnosc_ksiegi,
    ),
    Operacja(
        klucz="kpir.wycofaj_spis",
        nazwa="Wycofaj spis",
        opis="Wycofuje spis miesięczny. Wpis KPiR z tego spisu zostaje storno.",
        skutek=Skutek.ZAPIS,
        polecenie=WycofajSpis,
        wykonaj=_wycofaj,
        pola=(
            PoleWejscia("spis_id", "Spis", ukryte=True),
            PoleWejscia("powod", "Powód wycofania"),
        ),
        wynik=WynikKarta(lambda _: "Spis wycofano."),
        cofniecie="Zapisz spis miesięczny jeszcze raz.",
    ),
    Operacja(
        klucz="kpir.spisy",
        nazwa="Spisy z natury",
        opis="Spisy roku w kolejności dat. Poprawka i wycofanie idą z listy.",
        skutek=Skutek.ODCZYT,
        polecenie=PokazSpisy,
        wykonaj=usluga_spis.pokaz_spisy,
        pola=(PoleWejscia("rok", "Rok"),),
        wynik=WynikLista(
            kolumny=(
                KolumnaWyniku("dzien", "Dzień"),
                KolumnaWyniku("rodzaj", "Rodzaj", nazwy=_NAZWY_RODZAJU),
                KolumnaWyniku("wartosc", "Wartość"),
            ),
            pusto="W tym roku nie ma spisu.",
            dodaj="kpir.zapisz_spis",
            czynnosci=(
                CzynnoscWiersza(
                    operacja="kpir.zapisz_spis",
                    z_wiersza=(("koryguje_id", "id"),),
                    blokada=lambda _: "",
                ),
                CzynnoscWiersza(
                    operacja="kpir.wycofaj_spis",
                    z_wiersza=(("spis_id", "id"),),
                    blokada=_blokada_wycofania,
                ),
            ),
        ),
        menu=Menu("Księga", 30),
        dzien=lambda p: date(p.rok, 12, 31),
        dostepnosc=dostepnosc_ksiegi,
    ),
    Operacja(
        klucz="kpir.spis_podglad",
        nazwa="Podgląd spisu",
        opis="Pokazuje wartość spisu, różnicę z poprzednim spisem i VAT przy likwidacji. Nic nie zapisuje.",
        skutek=Skutek.ODCZYT,
        polecenie=PodgladSpisuVat,
        wykonaj=_podglad_spisu,
        pola=(
            PoleWejscia("spis", "Spis", pozycje=_pola_spisu()),
            PoleWejscia("vat", "Odpowiedzi o VAT przy likwidacji", pozycje=_pola_vat()),
        ),
        wynik=WynikKarta(zdanie=_zdanie_podgladu),
        dzien=lambda p: p.spis.dzien,
        dostepnosc=dostepnosc_ksiegi,
    ),
    Operacja(
        klucz="kpir.spis_co_miesiac",
        nazwa="Spis co miesiąc",
        opis="Ustawienie, które co miesiąc przypomina o spisie z natury. Nie blokuje zamknięcia miesiąca.",
        skutek=Skutek.ZAPIS,
        polecenie=UstawSpisCoMiesiac,
        wykonaj=_ustaw_spis_co_miesiac,
        pola=(
            PoleWejscia("co_miesiac", "Spis z natury co miesiąc"),
            PoleWejscia("od", "Od dnia"),
        ),
        wynik=WynikKarta(lambda _: "Ustawienie zapisano."),
        cofniecie="Zmień ustawienie jeszcze raz.",
        dzien=lambda p: p.od,
        dostepnosc=dostepnosc_ksiegi,
    ),
)
