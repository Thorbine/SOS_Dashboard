"""Erzeugt die Vorlage assets/formulare/Retourenformular.pdf (A4 hoch): am Bildschirm ausfuellbar (PDF-Formularfelder)
oder leer drucken und von Hand ausfuellen.

Aussehen wie der Lieferschein, Inhalt wie SOS_Retourenformular.html. Aufruf im Projektordner:
python tools/retourenformular.py"""
import sys
from pathlib import Path

from reportlab.graphics import renderPDF
from reportlab.lib.colors import HexColor, white, black
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
LEFT, RIGHT = 40.0, A4[0] - 40.0
WIDTH = RIGHT - LEFT
BAR, GREY, LINE, MUTED = HexColor("#595959"), HexColor("#ededed"), HexColor("#7a7a7a"), HexColor("#767676")
BAR_H, ROW_H, HEAD_H, POS_H = 18.0, 23.0, 20.0, 25.0
REQUESTS = ["Gutschrift", "Ersatzlieferung", "Reparatur", "Kulanz", "Rücknahme", "Umtausch"]


def build(target):
    c = canvas.Canvas(str(target), pagesize=A4)
    c.setTitle("Retourenschein")
    c.setAuthor("SOS Sport GmbH")
    top = A4[1]

    def text(x, y, value, size=9.5, bold=False, color=black):
        c.setFillColor(color)
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(x, y, value)

    def box(x, y, w, h, fill=None):
        c.setStrokeColor(LINE)
        c.setLineWidth(0.6)
        if fill is not None:
            c.setFillColor(fill)
        c.rect(x, y, w, h, stroke=1, fill=0 if fill is None else 1)

    def entry(name, label, x, y, w, h, size=10, multiline=False, maxlen=200):
        """Ausfuellbares Textfeld, 1 pt innerhalb der gezeichneten Zelle, damit die Linien sichtbar bleiben."""
        c.acroForm.textfield(name=name, tooltip=label, x=x + 3, y=y + 1, width=w - 5, height=h - 2, fontName="Helvetica", fontSize=size,
                             textColor=black, fillColor=white, borderColor=white, borderWidth=0, forceBorder=False,
                             fieldFlags="multiline" if multiline else "", maxlen=maxlen)

    def checkbox(name, label, x, y, size=11):
        c.acroForm.checkbox(name=name, tooltip=label, x=x, y=y, size=size, buttonStyle="check", shape="square",
                            fillColor=white, textColor=black, borderColor=LINE, borderWidth=0.8, forceBorder=True, fieldFlags="")

    def bar(y, title, x=LEFT, w=WIDTH):
        c.setFillColor(BAR)
        c.rect(x, y - BAR_H, w, BAR_H, stroke=0, fill=1)
        text(x + 6, y - 12.5, title, 10.5, True, white)
        return y - BAR_H

    def field_rows(y, labels, x, w, label_w, prefix):
        for label in labels:
            box(x, y - ROW_H, label_w, ROW_H, GREY)
            entry(f"{prefix} {label}", label, x + label_w, y - ROW_H, w - label_w, ROW_H)
            box(x + label_w, y - ROW_H, w - label_w, ROW_H, None)
            text(x + 6, y - 14.5, label)
            y -= ROW_H
        return y

    # Kopf: Logo links, Titel rechts, Nr. und Datum, Absenderzeile
    try:
        from svglib.svglib import svg2rlg

        logo = svg2rlg(str(ROOT / "assets" / "sos-logo.svg"))
        factor = 92 / logo.width
        logo.scale(factor, factor)
        logo.width, logo.height = logo.width * factor, logo.height * factor
        renderPDF.draw(logo, c, LEFT, top - 36 - logo.height)
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"Das Logo konnte nicht gezeichnet werden: {exc}")
    title = "Retourenschein"
    text(RIGHT - stringWidth(title, "Helvetica-Bold", 22), top - 54, title, 22, True, BAR)
    date_x = RIGHT - 55
    for x, label, line_start, line_end in ((RIGHT - 190, "Nr.:", RIGHT - 170, RIGHT - 105), (RIGHT - 90, "Datum:", date_x, RIGHT)):
        text(x, top - 73, label)
        c.setStrokeColor(black)
        c.setLineWidth(0.6)
        entry(label.rstrip(".:"), label.rstrip(":"), line_start, top - 75, line_end - line_start, 14, 9.5)
        c.setStrokeColor(black)
        c.line(line_start, top - 75, line_end, top - 75)
    text(LEFT, top - 90, "SOS Sport GmbH  ·  Rebenring 10  ·  38106 Braunschweig  ·  Tel. 0531-347711", 8, False, MUTED)

    # Lieferant und Vorgang nebeneinander
    gap = 12.0
    half = (WIDTH - gap) / 2
    y = top - 100
    left_y = field_rows(bar(y, "Lieferant", LEFT, half), ["Firma", "Ansprechpartner", "Straße, Nr.", "PLZ, Ort"], LEFT, half, 84, "Lieferant")
    right_y = field_rows(bar(y, "Vorgang", LEFT + half + gap, half), ["Bearbeiter", "Unsere Kd.-Nr.", "Retouren-Nr.", "E-Mail"], LEFT + half + gap, half, 84, "Vorgang")
    y = min(left_y, right_y) - 14

    # Mit der Bitte um: Ankreuzfelder
    y = bar(y, "Mit der Bitte um")
    box(LEFT, y - 2 * ROW_H, WIDTH, 2 * ROW_H)
    for index, label in enumerate(REQUESTS):
        column, row = index % 3, index // 3
        x = LEFT + 14 + column * WIDTH / 3
        base = y - 16 - row * ROW_H
        checkbox(f"Bitte {label}", label, x, base - 2)
        text(x + 17, base, label, 10)
    y -= 2 * ROW_H + 14

    # Artikel
    y = bar(y, "Artikel")
    columns = [("Pos.", 32), ("Artikel-Nr.", 80), ("Bezeichnung", None), ("Menge", 40), ("Größe", 52), ("Farbe / Grund", 112)]
    fixed = sum(w for _, w in columns if w)
    widths = [w if w else WIDTH - fixed for _, w in columns]
    x = LEFT
    for (label, _), w in zip(columns, widths):
        box(x, y - HEAD_H, w, HEAD_H, GREY)
        text(x + 5, y - 13, label, 8.8, True)
        x += w
    y -= HEAD_H
    for number in range(1, 11):
        x = LEFT
        for index, w in enumerate(widths):
            label = columns[index][0]
            if index:
                entry(f"Artikel {number} {label}", f"{label} (Position {number})", x, y - POS_H, w, POS_H, 9)
            box(x, y - POS_H, w, POS_H)
            if index == 0:
                text(x + w / 2 - stringWidth(str(number), "Helvetica", 9.5) / 2, y - 15.5, str(number))
            x += w
        y -= POS_H
    y -= 14

    # Kommentar
    y = bar(y, "Kommentar")
    comment_h = y - 104
    entry("Kommentar", "Kommentar", LEFT, y - comment_h, WIDTH, comment_h, 10, multiline=True, maxlen=1500)
    box(LEFT, y - comment_h, WIDTH, comment_h)
    y -= comment_h

    # Gruss und Unterschrift
    text(LEFT, y - 22, "Mit freundlichen Grüßen", 10)
    c.setStrokeColor(black)
    c.setLineWidth(0.6)
    c.line(LEFT, 46, LEFT + 220, 46)
    text(LEFT, 36, "Unterschrift", 8, False, MUTED)
    c.showPage()
    c.save()


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "assets" / "formulare" / "Retourenformular.pdf"
    build(out)
    print(out)
