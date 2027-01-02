"""Operacje reguł konta zakupu: lista, dodanie i wycofanie reguły. Żadnych reguł, SQL ani sieci."""

from __future__ import annotations

from typing import Never

from eliczydlo.moduly.ksiegi import usluga
from eliczydlo.moduly.ksiegi.dane_dekretacja import PrawoOdliczenia
from eliczydlo.moduly.ksiegi.dane_regula_konta import (
    DodajReguleKonta,
    ListaRegulKonta,
    PokazRegulyKonta,
    RegulaKonta,
    UsunReguleKonta,
)
from eliczydlo.operacje.deklaracja import (
    KolumnaWyniku,
    Menu,
    Operacja,
    PoleWejscia,
    Skutek,
    WynikKarta,
    WynikLista,
)

_NAZWY_PRAWA = (
    (PrawoOdliczenia.PELNE, "Pełne"),
    (PrawoOdliczenia.CZESCIOWE, "Częściowe"),
    (PrawoOdliczenia.BRAK, "Brak"),
)


def _zdanie_dodania(r: RegulaKonta) -> str:
    return f"Zapisano regułę konta {r.konto} dla dostawcy {r.nip}."


def _zdanie_usuniecia(r: RegulaKonta) -> str:
    return f"Wycofano regułę konta {r.konto} dla dostawcy {r.nip}."


# Bez jawnego typu mypy nie wnioskuje typu operacji, której R albo P zostaje Never.
type OperacjaRegulyKonta = (
    Operacja[PokazRegulyKonta, ListaRegulKonta, RegulaKonta, Never]
    | Operacja[DodajReguleKonta, RegulaKonta, Never, Never]
    | Operacja[UsunReguleKonta, RegulaKonta, Never, Never]
)

OPERACJE: tuple[OperacjaRegulyKonta, ...] = (
    Operacja(
        klucz="ksiegi.reguly_konta",
        nazwa="Reguły konta zakupu",
        opis="Konto podpowiadane przy zakupie dla każdego dostawcy z regułą. Dekret zapisuje faktura, nie reguła",
        skutek=Skutek.ODCZYT,
        polecenie=PokazRegulyKonta,
        wykonaj=usluga.reguly_konta,
        pola=(),
        wynik=WynikLista(
            kolumny=(
                KolumnaWyniku(nazwa="nip", naglowek="NIP dostawcy"),
                KolumnaWyniku(nazwa="konto", naglowek="Konto"),
                KolumnaWyniku(nazwa="prawo", naglowek="Prawo do odliczenia", nazwy=_NAZWY_PRAWA),
                KolumnaWyniku(nazwa="proporcja", naglowek="Proporcja"),
            ),
            pusto="Żaden dostawca nie ma reguły konta.",
            dodaj="ksiegi.regula_konta_dodaj",
        ),
        menu=Menu("Księgi", 40),
    ),
    Operacja(
        klucz="ksiegi.regula_konta_dodaj",
        nazwa="Dodaj regułę konta zakupu",
        opis="Przy zakupie od tego dostawcy podpowiada konto i prawo do odliczenia. Jedna czynna reguła na NIP",
        skutek=Skutek.ZAPIS,
        polecenie=DodajReguleKonta,
        wykonaj=usluga.dodaj_regule,
        pola=(
            PoleWejscia(nazwa="nip", etykieta="NIP dostawcy", nieobowiazkowe=True),
            PoleWejscia(nazwa="konto", etykieta="Konto kosztu, np. 402"),
            PoleWejscia(nazwa="prawo", etykieta="Prawo do odliczenia VAT", nazwy=_NAZWY_PRAWA),
            PoleWejscia(
                nazwa="proporcja",
                etykieta="Proporcja, tylko przy częściowym odliczeniu, np. 0,60",
                nieobowiazkowe=True,
            ),
            PoleWejscia(
                nazwa="uzasadnienie",
                etykieta="Uzasadnienie proporcji, wymagane przy częściowym odliczeniu",
                nieobowiazkowe=True,
            ),
        ),
        wynik=WynikKarta(zdanie=_zdanie_dodania),
        cofniecie="Cofnięcie to wycofanie reguły. Dekrety zapisane przy niej zostają bez zmian.",
    ),
    Operacja(
        klucz="ksiegi.regula_konta_usun",
        nazwa="Wycofaj regułę konta zakupu",
        opis="Wycofuje regułę dostawcy. Dekrety zapisane przy niej zostają bez zmian",
        skutek=Skutek.ZAPIS,
        polecenie=UsunReguleKonta,
        wykonaj=usluga.usun_regule,
        pola=(PoleWejscia(nazwa="regula_id", etykieta="Reguła do wycofania"),),
        wynik=WynikKarta(zdanie=_zdanie_usuniecia),
        cofniecie="Cofnięcie to dodanie reguły od nowa z tymi samymi danymi.",
    ),
)
