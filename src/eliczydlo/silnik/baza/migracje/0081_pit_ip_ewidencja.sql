-- Ewidencja IP Box: kartoteka praw i zapisy przychodów, kosztów i wskaźnika nexus. Zapis cofa się storno, które wskazuje `cofa_id`.
CREATE TABLE ip_prawo (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nazwa TEXT NOT NULL CHECK (length(trim(nazwa)) > 0),
  rodzaj TEXT NOT NULL CHECK (rodzaj IN ('patent','wzor_uzytkowy','wzor_przemyslowy','topografia','dodatkowe_ochronne',
    'rejestracja_leku','odmiana_roslin','program')),
  tytul TEXT NOT NULL CHECK (tytul IN ('prawo','ekspektatywa','licencja_wylaczna')),
  ujecie TEXT NOT NULL CHECK (ujecie IN ('prawo','produkt','grupa')),
  wytworzone_w_br INTEGER NOT NULL CHECK (wytworzone_w_br IN (0, 1)),
  dzien_poczatku TEXT NOT NULL,
  dzien_utraty TEXT,
  powod_utraty TEXT CHECK (powod_utraty IS NULL OR powod_utraty IN ('wycofanie','odmowa','odrzucenie')),
  wycofano TEXT,
  utworzono TEXT NOT NULL,
  CHECK ((dzien_utraty IS NULL) = (powod_utraty IS NULL))) STRICT;

CREATE TRIGGER trg_ip_prawo_zmiana BEFORE UPDATE ON ip_prawo
WHEN NEW.id IS NOT OLD.id OR NEW.nazwa IS NOT OLD.nazwa OR NEW.rodzaj IS NOT OLD.rodzaj OR NEW.tytul IS NOT OLD.tytul
  OR NEW.ujecie IS NOT OLD.ujecie OR NEW.wytworzone_w_br IS NOT OLD.wytworzone_w_br
  OR NEW.dzien_poczatku IS NOT OLD.dzien_poczatku OR NEW.wycofano IS NOT OLD.wycofano OR NEW.utworzono IS NOT OLD.utworzono
  OR (OLD.dzien_utraty IS NOT NULL AND (NEW.dzien_utraty IS NOT OLD.dzien_utraty OR NEW.powod_utraty IS NOT OLD.powod_utraty))
BEGIN SELECT RAISE(ABORT, 'baza.zapis_niezmienny|Tego wpisu nie zmienia się. Dopisz nowy wpis.'); END;
CREATE TRIGGER trg_ip_prawo_usun BEFORE DELETE ON ip_prawo
BEGIN SELECT RAISE(ABORT, 'baza.zapis_nieusuwalny|Tego wpisu nie usuwa się.'); END;

CREATE TABLE ip_zapis (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prawo_id INTEGER NOT NULL REFERENCES ip_prawo (id),
  data TEXT NOT NULL,
  rodzaj TEXT NOT NULL CHECK (rodzaj IN ('przychod','koszt','nexus_a','nexus_b','nexus_c','nexus_d')),
  zrodlo TEXT CHECK (zrodlo IS NULL OR zrodlo IN ('licencja','sprzedaz','cena_produktu','odszkodowanie')),
  kwota_gr INTEGER NOT NULL,
  opis TEXT NOT NULL,
  cofa_id INTEGER UNIQUE REFERENCES ip_zapis (id),
  powod_cofniecia TEXT,
  utworzono TEXT NOT NULL,
  CHECK ((rodzaj = 'przychod') = (zrodlo IS NOT NULL)),
  CHECK ((cofa_id IS NULL) = (powod_cofniecia IS NULL))) STRICT;

CREATE TRIGGER trg_ip_zapis_zmiana BEFORE UPDATE ON ip_zapis
BEGIN SELECT RAISE(ABORT, 'baza.zapis_niezmienny|Tego wpisu nie zmienia się. Dopisz nowy wpis.'); END;
CREATE TRIGGER trg_ip_zapis_usun BEFORE DELETE ON ip_zapis
BEGIN SELECT RAISE(ABORT, 'baza.zapis_nieusuwalny|Tego wpisu nie usuwa się.'); END;
CREATE TRIGGER trg_ip_zapis_cofa BEFORE INSERT ON ip_zapis
WHEN NEW.cofa_id IS NOT NULL AND EXISTS (SELECT 1 FROM ip_zapis o WHERE o.id = NEW.cofa_id AND o.cofa_id IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'baza.cofa_niezgodne|Cofa się wpis, który sam jest cofnięciem.'); END;
