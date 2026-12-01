"""Python-Seite des Moduls Formulare: Druckvorlagen (PDF) im Datenordner oeffnen, ersetzen, im Ordner zeigen.

Die mitgelieferten Vorlagen (assets/formulare/) werden einmal nach <Datenordner>/formulare/ kopiert, auch spaeter
neu hinzugekommene. Danach gilt der Ordner im Datenordner: Geloeschtes kommt nicht zurueck, Ersetztes bleibt. Optional: formulare/beschreibung.json (Dateiname -> Kurzzeile)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import config
import platform_utils

SUBDIR = "formulare"
OLD_DIR = "_alt"
DESCRIPTIONS = "beschreibung.json"
ORDER = "reihenfolge.json"  # eigene Reihenfolge der Kacheln samt Ueberschriften
DELIVERED = "ausgeliefert.json"  # welche mitgelieferten Vorlagen schon einmal in den Ordner kopiert wurden
# Die Vorlagen der ersten Fassung: in Ordnern ohne ausgeliefert.json gelten sie als schon ausgeliefert.
FIRST_SET = ("Kundenbestellung.pdf", "Lieferschein.pdf", "Reklamation.pdf", "Ruecklage.pdf")
FILLED_DIR = "ausgefuellt"  # Arbeitskopien ausfuellbarer Vorlagen, damit die Vorlage leer bleibt
# Fruehere Fassungen mitgelieferter Vorlagen (SHA-256). Liegt genau so eine Datei im Ordner, hat sie niemand
# veraendert und sie darf durch die neue Fassung ersetzt werden.
OUTDATED = {"Retourenformular.pdf": {"5931c7dabd19b1f45c7b64d90e54bbd7fc4cdaad9a1bfc200989c3c9aaaa5136"}}  # ohne Eingabefelder
NO_FOLDER = {"ok": False, "error": "no_folder", "message": "Es ist kein Datenordner gewählt."}


def _format_text(width_pt: float, height_pt: float) -> str:
    """'A4 quer', 'A4 hoch' oder die Masse in mm."""
    w, h = sorted((width_pt, height_pt))
    mm_w, mm_h = round(w / 72 * 25.4), round(h / 72 * 25.4)
    landscape = width_pt > height_pt
    if (mm_w, mm_h) == (210, 297):
        return "A4 quer" if landscape else "A4 hoch"
    return f"{mm_w} × {mm_h} mm"


class Backend:
    def __init__(self, ctx):
        self.ctx = ctx
        self._previews = {}

    def _folder(self) -> Path:
        return Path(config.get_data_dir()) / SUBDIR

    def _guard(self, action):
        if not config.get_data_dir():
            return NO_FOLDER
        try:
            return action()
        except ValueError as exc:
            return {"ok": False, "error": "value", "message": str(exc)}
        except OSError as exc:
            return {"ok": False, "error": "io", "message": f"Die Datei konnte nicht bearbeitet werden: {exc}"}

    def _prepare(self) -> None:
        """Kopiert jede mitgelieferte Vorlage genau einmal in den Ordner (nie ueber eine vorhandene Datei)."""
        folder = self._folder()
        folder.mkdir(parents=True, exist_ok=True)
        marker = folder / DELIVERED
        try:
            delivered = {platform_utils.nfc(n) for n in json.loads(marker.read_text(encoding="utf-8"))["vorlagen"]}
        except (OSError, ValueError, KeyError, TypeError):
            used = any(folder.glob("*.pdf")) or (folder / OLD_DIR).exists()
            delivered = set(FIRST_SET) if used else set()
        source = self.ctx.base_dir / "assets" / "formulare"
        present = {platform_utils.nfc(p.name) for p in folder.glob("*.pdf")}
        shipped = {platform_utils.nfc(p.name): p for p in source.glob("*.pdf")} if source.is_dir() else {}
        new = sorted(set(shipped) - delivered)
        for name in new:
            if name not in present:
                shutil.copyfile(shipped[name], folder / name)
        for name, old_hashes in OUTDATED.items():
            current = folder / name
            if name in shipped and current.is_file() and hashlib.sha256(current.read_bytes()).hexdigest() in old_hashes:
                tmp = folder / (name + ".tmp")
                shutil.copyfile(shipped[name], tmp)
                os.replace(tmp, current)
        if new or not marker.exists():
            tmp = folder / (DELIVERED + ".tmp")
            tmp.write_text(json.dumps({"vorlagen": sorted(delivered | set(shipped))}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, marker)

    def _file(self, name: str) -> Path:
        """Die PDF zu einem Dateinamen im Formulare-Ordner; nur Dateinamen, keine Pfade."""
        if not name or Path(name).name != name or not name.lower().endswith(".pdf"):
            raise ValueError("Ungültiger Dateiname.")
        for pdf in self._folder().glob("*.pdf"):
            if platform_utils.same_name(pdf.name, name):
                return pdf
        raise ValueError("Die Vorlage wurde nicht gefunden.")

    def _preview(self, pdf: Path):
        import pymupdf

        key = (str(pdf), pdf.stat().st_mtime)
        if key not in self._previews:
            with pymupdf.open(str(pdf)) as doc:
                page = doc[0]
                zoom = 300 / page.rect.width
                png = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")
                self._previews[key] = ("data:image/png;base64," + base64.b64encode(png).decode(), _format_text(page.rect.width, page.rect.height))
        return self._previews[key]

    def _stored_order(self) -> list:
        """Eintraege aus reihenfolge.json; fehlt die Datei oder ist sie kaputt, ist die Liste leer (nichts wird ueberschrieben)."""
        try:
            raw = json.loads((self._folder() / ORDER).read_text(encoding="utf-8"))["eintraege"]
            return self._clean_entries(raw)
        except (OSError, ValueError, KeyError, TypeError):
            return []

    @staticmethod
    def _clean_entries(raw) -> list:
        if not isinstance(raw, list):
            raise ValueError("Ungültige Reihenfolge.")
        out = []
        for item in raw:
            kind = item.get("typ") if isinstance(item, dict) else None
            if kind == "datei":
                name = platform_utils.nfc(str(item.get("datei", "")))
                if not name or Path(name).name != name or not name.lower().endswith(".pdf"):
                    raise ValueError("Ungültiger Dateiname in der Reihenfolge.")
                out.append({"typ": "datei", "datei": name})
            elif kind == "ueberschrift":
                out.append({"typ": "ueberschrift", "id": str(item.get("id") or ""), "text": str(item.get("text", ""))[:200]})
            else:
                raise ValueError("Ungültiger Eintrag in der Reihenfolge.")
        return out

    def _ordered(self, names: list) -> list:
        """Gespeicherte Reihenfolge auf die vorhandenen Dateien anwenden: Fehlende fallen weg, Neue kommen alphabetisch ans Ende."""
        present = {platform_utils.nfc(n).lower(): n for n in names}
        out, seen = [], set()
        for entry in self._stored_order():
            if entry["typ"] == "ueberschrift":
                out.append(entry)
            elif entry["datei"].lower() in present and entry["datei"].lower() not in seen:
                seen.add(entry["datei"].lower())
                out.append({"typ": "datei", "datei": present[entry["datei"].lower()]})
        out += [{"typ": "datei", "datei": n} for n in names if platform_utils.nfc(n).lower() not in seen]
        return out

    def reihenfolge_speichern(self, eintraege) -> dict:
        """Speichert Reihenfolge und Ueberschriften. Eintraege fuer Dateien, die gerade nicht im Ordner liegen, bleiben am Ende erhalten."""
        def action():
            entries = self._clean_entries(eintraege)
            names = {e["datei"].lower() for e in entries if e["typ"] == "datei"}
            entries += [e for e in self._stored_order() if e["typ"] == "datei" and e["datei"].lower() not in names
                        and not any(platform_utils.same_name(p.name, e["datei"]) for p in self._folder().glob("*.pdf"))]
            self._folder().mkdir(parents=True, exist_ok=True)
            tmp = self._folder() / (ORDER + ".tmp")
            tmp.write_text(json.dumps({"eintraege": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self._folder() / ORDER)
            return {"ok": True}
        return self._guard(action)

    def liste(self) -> dict:
        """Eine Kachel pro PDF im Ordner in der gespeicherten Reihenfolge (sonst alphabetisch); 'eintraege' enthaelt zusaetzlich die Ueberschriften."""
        def action():
            self._prepare()
            try:
                texts = json.loads((self._folder() / DESCRIPTIONS).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                texts = {}
            tiles = []
            for pdf in sorted(self._folder().glob("*.pdf"), key=lambda p: platform_utils.nfc(p.name).lower()):
                try:
                    image, fmt = self._preview(pdf)
                except Exception:  # noqa: BLE001 - defekte PDF: Kachel ohne Vorschau
                    image, fmt = "", "?"
                name = platform_utils.nfc(pdf.name)
                tiles.append({"datei": name, "name": platform_utils.nfc(pdf.stem), "format": fmt, "bild": image,
                              "text": next((v for k, v in texts.items() if platform_utils.same_name(k, name)), "")})
            entries = self._ordered([t["datei"] for t in tiles])
            by_name = {t["datei"]: t for t in tiles}
            tiles = [by_name[e["datei"]] for e in entries if e["typ"] == "datei"]
            return {"ok": True, "formulare": tiles, "eintraege": entries, "ordner": str(self._folder())}
        return self._guard(action)

    def oeffnen(self, name: str) -> dict:
        """Oeffnet die Vorlage. Hat sie Eingabefelder, wird eine Kopie in formulare/ausgefuellt/ geoeffnet,
        damit Eingaben (die die Vorschau-App selbst speichert) nie in der Vorlage landen."""
        def action():
            pdf = self._file(name)
            if not self._is_fillable(pdf):
                platform_utils.open_path(pdf)
                return {"ok": True}
            folder = self._folder() / FILLED_DIR
            folder.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            copy = folder / f"{pdf.stem}_{stamp}.pdf"
            number = 2
            while copy.exists():
                copy = folder / f"{pdf.stem}_{stamp}_{number}.pdf"
                number += 1
            shutil.copyfile(pdf, copy)
            platform_utils.open_path(copy)
            return {"ok": True, "kopie": str(copy)}
        return self._guard(action)

    @staticmethod
    def _is_fillable(pdf: Path) -> bool:
        import pymupdf

        try:
            with pymupdf.open(str(pdf)) as doc:
                return bool(doc.is_form_pdf)
        except Exception:  # noqa: BLE001 - nicht lesbar: wie eine normale Datei oeffnen
            return False

    def im_ordner_zeigen(self, name: str) -> dict:
        def action():
            platform_utils.reveal_path(self._file(name))
            return {"ok": True}
        return self._guard(action)

    def ordner_oeffnen(self) -> dict:
        def action():
            self._prepare()
            platform_utils.open_path(self._folder())
            return {"ok": True}
        return self._guard(action)

    def ersetzen(self, name: str) -> dict:
        """Dateiauswahl; die alte Datei wandert mit Datum im Namen nach formulare/_alt/, die neue bekommt den alten Namen."""
        def pick():
            return self.ctx.choose_file(("PDF-Dateien (*.pdf)",))
        old = self._guard(lambda: {"ok": True, "pdf": self._file(name)})
        if not old.get("ok"):
            return old
        chosen = pick()
        if not chosen:
            return {"ok": False, "error": "cancelled"}

        def action():
            source = Path(chosen)
            if source.suffix.lower() != ".pdf" or not source.is_file():
                raise ValueError("Bitte eine PDF-Datei wählen.")
            target = old["pdf"]
            archive = self._folder() / OLD_DIR
            archive.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
            backup = archive / f"{target.stem}_{stamp}.pdf"
            shutil.move(str(target), str(backup))
            try:
                shutil.copyfile(source, target)
            except OSError:
                shutil.move(str(backup), str(target))  # nichts verlieren
                raise
            return {"ok": True, "alt": str(backup)}
        return self._guard(action)
