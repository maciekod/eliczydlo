-- Reguła konta zakupu: dla dostawcy po NIP konto kosztu, prawo do odliczenia i przy częściowym odliczeniu proporcja.
-- Wycofana reguła zostaje w tabeli, a czynna jest tylko jedna na NIP.
CREATE TABLE regula_konta_zakupu (
  id INTEGER PRIMARY KEY AUTOINCREMENT, nip TEXT NOT NULL CHECK (trim(nip) <> ''), konto_id INTEGER NOT NULL REFERENCES konto (id),
  prawo_do_odliczenia TEXT NOT NULL CHECK (prawo_do_odliczenia IN ('PELNE','CZESCIOWE','BRAK')),
  proporcja TEXT, uzasadnienie TEXT,                  -- wymagane przy CZESCIOWE, inaczej NULL
  wycofano TEXT, utworzono TEXT NOT NULL,
  CHECK ((prawo_do_odliczenia = 'CZESCIOWE') = (proporcja IS NOT NULL)),
  CHECK ((proporcja IS NULL) = (uzasadnienie IS NULL))) STRICT;
CREATE UNIQUE INDEX uq_regula_konta ON regula_konta_zakupu (nip) WHERE wycofano IS NULL;

-- Wyzwalacze tabeli: wynik wyzwalacze() z klasy.
CREATE TRIGGER trg_regula_konta_zakupu_usun BEFORE DELETE ON regula_konta_zakupu
BEGIN SELECT RAISE(ABORT, 'baza.zapis_nieusuwalny|Tego wpisu nie usuwa się.'); END;
