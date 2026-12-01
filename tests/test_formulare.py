"""Backend des Moduls Formulare ueber die JS-API (Api.formulare_*), ohne Fenster."""
import json
import shutil
import sys
import unicodedata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
import platform_utils  # noqa: E402
from app import Api  # noqa: E402


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("SOS_DASHBOARD_CONFIG_DIR", str(tmp_path / "config"))
    data = tmp_path / "Daten"
    data.mkdir()
    config.set_data_dir(str(data))
    instance = Api()
    instance.opened, instance.revealed = [], []
    monkeypatch.setattr(platform_utils, "open_path", lambda p: instance.opened.append(Path(p)))
    monkeypatch.setattr(platform_utils, "reveal_path", lambda p: instance.revealed.append(Path(p)))
    instance.data = data
    return instance


def test_first_start_copies_all_templates_with_previews(api):
    res = api.formulare_liste()
    assert res["ok"]
    names = [f["name"] for f in res["formulare"]]
    assert names == ["Kundenbestellung", "Lieferschein", "Reklamation", "Retourenformular", "Ruecklage"]
    formats = {f["name"]: f["format"] for f in res["formulare"]}
    assert formats["Lieferschein"] == "A4 hoch" and formats["Retourenformular"] == "A4 hoch" and formats["Kundenbestellung"] == "A4 quer"
    assert all(f["bild"].startswith("data:image/png;base64,") for f in res["formulare"])
    assert (api.data / "formulare").is_dir()


def test_new_template_reaches_existing_folder_once(api):
    """Ein Ordner aus der ersten Fassung (vier PDFs, keine ausgeliefert.json) bekommt nur das Neue."""
    folder = api.data / "formulare"
    folder.mkdir()
    (folder / "Lieferschein.pdf").write_bytes(b"%PDF eigene Fassung")
    (folder / "Reklamation.pdf").write_bytes(b"%PDF x")
    names = [f["name"] for f in api.formulare_liste()["formulare"]]
    assert names == ["Lieferschein", "Reklamation", "Retourenformular"]  # Geloeschte der ersten vier kommen nicht zurueck
    assert (folder / "Lieferschein.pdf").read_bytes() == b"%PDF eigene Fassung"
    (folder / "Retourenformular.pdf").unlink()
    assert "Retourenformular" not in [f["name"] for f in api.formulare_liste()["formulare"]]  # nur einmal


def test_return_form_is_one_blank_a4_page_with_its_fields():
    import pymupdf

    with pymupdf.open(str(ROOT / "assets" / "formulare" / "Retourenformular.pdf")) as doc:
        assert len(doc) == 1 and round(doc[0].rect.width) == 595 and round(doc[0].rect.height) == 842
        text = doc[0].get_text()
    for word in ("Retourenschein", "Lieferant", "Retouren-Nr.", "Mit der Bitte um", "Gutschrift", "Rücknahme", "Farbe / Grund", "Kommentar"):
        assert word in text


def test_folder_in_data_dir_wins_afterwards(api):
    api.formulare_liste()
    (api.data / "formulare" / "Reklamation.pdf").unlink()
    again = api.formulare_liste()
    assert "Reklamation" not in [f["name"] for f in again["formulare"]]  # wird nicht neu hineinkopiert


def test_new_pdf_appears_automatically_with_description(api):
    api.formulare_liste()
    import shutil
    shutil.copyfile(ROOT / "assets" / "formulare" / "Lieferschein.pdf", api.data / "formulare" / "Neue Vorlage.pdf")
    (api.data / "formulare" / "beschreibung.json").write_text(json.dumps({"Neue Vorlage.pdf": "Für Tests"}), encoding="utf-8")
    tiles = {f["name"]: f for f in api.formulare_liste()["formulare"]}
    assert tiles["Neue Vorlage"]["text"] == "Für Tests"


def test_open_and_reveal_only_accept_plain_pdf_names(api):
    api.formulare_liste()
    assert api.formulare_oeffnen("Reklamation.pdf") == {"ok": True}
    assert api.opened[-1].name == "Reklamation.pdf"
    assert api.formulare_im_ordner_zeigen("Lieferschein.pdf")["ok"] and api.revealed[-1].name == "Lieferschein.pdf"
    for bad in ("../x.pdf", "/etc/passwd", "a/b.pdf", "Lieferschein.txt", "", "nicht-da.pdf"):
        assert api.formulare_oeffnen(bad)["ok"] is False


def test_nfd_file_names_are_matched(api):
    api.formulare_liste()
    folder = api.data / "formulare"
    (folder / "Rücklage.pdf").rename(folder / (unicodedata.normalize("NFD", "Rücklage") + ".pdf")) if (folder / "Rücklage.pdf").exists() else None
    names = [f["datei"] for f in api.formulare_liste()["formulare"]]
    assert unicodedata.normalize("NFC", "Rücklage.pdf") in names or "Ruecklage.pdf" in names
    target = unicodedata.normalize("NFC", "Rücklage.pdf") if unicodedata.normalize("NFC", "Rücklage.pdf") in names else "Ruecklage.pdf"
    assert api.formulare_oeffnen(target)["ok"]


def test_replace_moves_old_file_to_archive(api, monkeypatch, tmp_path):
    api.formulare_liste()
    new = tmp_path / "neu.pdf"
    new.write_bytes((ROOT / "assets" / "formulare" / "Reklamation.pdf").read_bytes() + b"\n%neu")
    monkeypatch.setattr(api._ctx, "choose_file", lambda file_types=(): str(new))
    old_bytes = (api.data / "formulare" / "Lieferschein.pdf").read_bytes()
    res = api.formulare_ersetzen("Lieferschein.pdf")
    assert res["ok"]
    saved = Path(res["alt"])
    assert saved.parent.name == "_alt" and saved.read_bytes() == old_bytes and "Lieferschein_" in saved.name
    assert (api.data / "formulare" / "Lieferschein.pdf").read_bytes() == new.read_bytes()
    monkeypatch.setattr(api._ctx, "choose_file", lambda file_types=(): None)
    assert api.formulare_ersetzen("Lieferschein.pdf")["error"] == "cancelled"
    monkeypatch.setattr(api._ctx, "choose_file", lambda file_types=(): str(tmp_path / "x.txt"))
    (tmp_path / "x.txt").write_text("x")
    assert api.formulare_ersetzen("Lieferschein.pdf")["ok"] is False


def test_no_data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("SOS_DASHBOARD_CONFIG_DIR", str(tmp_path / "cfg2"))
    assert Api().formulare_liste()["error"] == "no_folder"


def test_return_form_has_fillable_fields_that_keep_umlauts(tmp_path):
    import pymupdf

    with pymupdf.open(str(ROOT / "assets" / "formulare" / "Retourenformular.pdf")) as doc:
        widgets = {w.field_name: w for w in doc[0].widgets()}
        assert len(widgets) == 67 and sum(w.field_type_string == "CheckBox" for w in widgets.values()) == 6
        assert {"Lieferant Firma", "Vorgang Retouren-Nr.", "Artikel 10 Bezeichnung", "Kommentar", "Bitte Rücknahme"} <= set(widgets)
    value = "Völkl & Söhne – Größe ß, 99,95 €"
    with pymupdf.open(str(ROOT / "assets" / "formulare" / "Retourenformular.pdf")) as doc:
        for widget in doc[0].widgets():
            if widget.field_name == "Lieferant Firma":
                widget.field_value = value
                widget.update()
        doc.save(str(tmp_path / "x.pdf"))
    with pymupdf.open(str(tmp_path / "x.pdf")) as doc:
        assert [w.field_value for w in doc[0].widgets() if w.field_name == "Lieferant Firma"] == [value]


def test_fillable_template_opens_as_copy_and_stays_blank(api):
    api.formulare_liste()
    template = api.data / "formulare" / "Retourenformular.pdf"
    before = template.read_bytes()
    first, second = api.formulare_oeffnen("Retourenformular.pdf"), api.formulare_oeffnen("Retourenformular.pdf")
    assert first["kopie"] != second["kopie"]
    copy = Path(first["kopie"])
    assert copy.parent.name == "ausgefuellt" and api.opened[0] == copy and copy.read_bytes() == before
    copy.write_bytes(b"ausgefuellt")
    assert template.read_bytes() == before
    assert "Retourenformular_" not in " ".join(f["name"] for f in api.formulare_liste()["formulare"])  # Kopien sind keine Kacheln
    assert Path(api.formulare_oeffnen("Lieferschein.pdf")["kopie"]).name.startswith("Lieferschein_")  # hat auch Eingabefelder
    assert "kopie" not in api.formulare_oeffnen("Kundenbestellung.pdf")  # ohne Eingabefelder die Datei selbst


def test_unchanged_old_return_form_is_replaced_but_edited_one_is_kept(api, monkeypatch):
    import hashlib

    from modules.formulare import backend

    api.formulare_liste()
    target = api.data / "formulare" / "Retourenformular.pdf"
    shipped = (ROOT / "assets" / "formulare" / "Retourenformular.pdf").read_bytes()
    target.write_bytes(b"%PDF alte Fassung")
    monkeypatch.setattr(backend, "OUTDATED", {"Retourenformular.pdf": {hashlib.sha256(b"%PDF alte Fassung").hexdigest()}})
    api.formulare_liste()
    assert target.read_bytes() == shipped
    target.write_bytes(b"%PDF eigene Fassung")
    api.formulare_liste()
    assert target.read_bytes() == b"%PDF eigene Fassung"


def _order(api):
    return api.formulare_liste()["eintraege"]


def test_ohne_reihenfolge_alphabetisch(api):
    entries = _order(api)
    assert all(e["typ"] == "datei" for e in entries)
    assert [e["datei"] for e in entries] == [f["datei"] for f in api.formulare_liste()["formulare"]]


def test_reihenfolge_mit_ueberschriften_speichern(api):
    files = [e["datei"] for e in _order(api)]
    wanted = [{"typ": "ueberschrift", "id": "a", "text": "Kunde"}, {"typ": "datei", "datei": files[-1]},
              {"typ": "ueberschrift", "id": "b", "text": "Hersteller"}] + [{"typ": "datei", "datei": n} for n in files[:-1]]
    assert api.formulare_reihenfolge_speichern(wanted)["ok"]
    got = api.formulare_liste()
    assert got["eintraege"] == wanted
    assert [f["datei"] for f in got["formulare"]] == [files[-1]] + files[:-1]
    assert (api.data / "formulare" / "reihenfolge.json").is_file()


def test_neue_datei_ans_ende_fehlende_bleiben_gespeichert(api):
    files = [e["datei"] for e in _order(api)]
    api.formulare_reihenfolge_speichern([{"typ": "datei", "datei": n} for n in reversed(files)])
    folder = api.data / "formulare"
    shutil.copyfile(ROOT / "assets" / "formulare" / "Lieferschein.pdf", folder / "Zebra.pdf")
    assert _order(api)[-1] == {"typ": "datei", "datei": "Zebra.pdf"}
    (folder / files[0]).unlink()
    assert files[0] not in [e.get("datei") for e in _order(api)]
    api.formulare_reihenfolge_speichern([e for e in _order(api)])
    stored = json.loads((folder / "reihenfolge.json").read_text(encoding="utf-8"))["eintraege"]
    assert {"typ": "datei", "datei": files[0]} in stored  # kommt die Datei wieder, ist ihr Platz da


def test_kaputte_reihenfolge_wird_ignoriert_und_nicht_ueberschrieben(api):
    api.formulare_liste()
    path = api.data / "formulare" / "reihenfolge.json"
    path.write_text("{kaputt", encoding="utf-8")
    assert all(e["typ"] == "datei" for e in _order(api))
    assert path.read_text(encoding="utf-8") == "{kaputt"


def test_reihenfolge_umlaute_nfc(api):
    folder = api.data / "formulare"
    api.formulare_liste()
    name = "Rücklage extra.pdf"
    shutil.copyfile(ROOT / "assets" / "formulare" / "Lieferschein.pdf", folder / unicodedata.normalize("NFD", name))
    entries = _order(api)
    assert {"typ": "datei", "datei": name} in entries
    api.formulare_reihenfolge_speichern([{"typ": "datei", "datei": unicodedata.normalize("NFD", name)}])
    assert _order(api)[0] == {"typ": "datei", "datei": name}


def test_ungueltige_eintraege_werden_abgelehnt(api):
    assert not api.formulare_reihenfolge_speichern("x")["ok"]
    assert not api.formulare_reihenfolge_speichern([{"typ": "datei", "datei": "../x.pdf"}])["ok"]
    assert not api.formulare_reihenfolge_speichern([{"typ": "komisch"}])["ok"]
