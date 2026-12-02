"""Compose the fab-package PDFs and the layout image from KiCad exports.
Usage: python3 fabdocs.py <repo root>   (expects outputs/.tmp populated by gen_outputs.sh)"""
import csv
import glob
import io
import os
import re
import sys

import numpy as np
from PIL import Image
from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D

ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "outputs")
TMP = os.path.join(OUT, ".tmp")
FAB = os.path.join(OUT, "fab")
IMG = os.path.join(OUT, "images")
DOCNO = "CL-ESP32MIN"
INK = colors.HexColor("#1f2430")
MUTED = colors.HexColor("#5b6070")
ACCENT = colors.HexColor("#2f8f88")

# --------------------------------------------------------------- layout image
def layer_alpha(name):
    im = Image.open(os.path.join(TMP, name + ".png")).convert("L")
    return 255 - np.asarray(im, dtype=np.int16)


def crop_box(px_per_mm):
    x0, x1 = D.X0 - 3, D.X0 + D.BOARD_W + 3
    y0, y1 = D.MOD_Y - 12.75 - 3, D.Y0 + D.BOARD_H + 3
    return [int(v * px_per_mm) for v in (x0, y0, x1, y1)]


def make_layout():
    probe = Image.open(os.path.join(TMP, "F.Cu.png"))
    W, H = probe.size
    ppm = W / 297.0  # A4 landscape page
    bg = np.zeros((H, W, 3), dtype=np.float32)
    bg[:] = (0x00, 0x10, 0x23)
    stack = [("B.Cu", (77, 127, 196), 0.80), ("F.Cu", (200, 52, 52), 0.78),
             ("F.Silkscreen", (242, 237, 161), 0.95), ("edge", (208, 210, 205), 1.0)]
    for name, col, op in stack:
        a = layer_alpha(name).astype(np.float32) / 255.0 * op
        bg = bg * (1 - a[..., None]) + np.array(col, np.float32) * a[..., None]
    im = Image.fromarray(bg.clip(0, 255).astype(np.uint8))
    im = im.crop(crop_box(ppm))
    pad = 40
    canvas_im = Image.new("RGB", (im.width + 2 * pad, im.height + 2 * pad), (0, 16, 35))
    canvas_im.paste(im, (pad, pad))
    canvas_im.save(os.path.join(IMG, "layout.png"))
    # separate top / bottom copper views
    for name, col in (("F.Cu", (200, 52, 52)), ("B.Cu", (77, 127, 196))):
        bg = np.zeros((H, W, 3), dtype=np.float32)
        bg[:] = (0x00, 0x10, 0x23)
        for nm, c, op in ((name, col, 0.9), ("edge", (208, 210, 205), 1.0)):
            a = layer_alpha(nm).astype(np.float32) / 255.0 * op
            bg = bg * (1 - a[..., None]) + np.array(c, np.float32) * a[..., None]
        Image.fromarray(bg.clip(0, 255).astype(np.uint8)).crop(crop_box(ppm)).save(
            os.path.join(IMG, "layout-%s.png" % ("top" if name == "F.Cu" else "bottom")))


# --------------------------------------------------------------- drawing frame
def frame(c, size, title, docno, sheet, sheets, scale=None):
    W, H = size
    m = 10 * mm
    c.setStrokeColor(INK)
    c.setLineWidth(1.2)
    c.rect(m, m, W - 2 * m, H - 2 * m)
    c.setLineWidth(0.4)
    c.rect(m + 2 * mm, m + 2 * mm, W - 2 * m - 4 * mm, H - 2 * m - 4 * mm)
    # title block
    tw, th = 180 * mm, 34 * mm
    x, y = W - m - 2 * mm - tw, m + 2 * mm
    c.setLineWidth(0.8)
    c.rect(x, y, tw, th)
    rows = [th * 0.42, th * 0.29, th * 0.29]
    c.line(x, y + rows[2] + rows[1], x + tw, y + rows[2] + rows[1])
    c.line(x, y + rows[2], x + tw, y + rows[2])
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(x + 3 * mm, y + th - 8.5 * mm, "ESP32 MINIMAL BOARD")
    c.setFont("Helvetica", 9.5)
    c.drawString(x + 3 * mm, y + th - 13.3 * mm, title)
    c.setFont("Helvetica", 6.5)
    cells = [("DOC NO.", docno), ("REV", D.REV), ("DATE", D.DATE), ("SHEET", "%d OF %d" % (sheet, sheets)),
             ("SCALE", scale or "NTS")]
    cw = [60, 18, 38, 30, 34]
    cx = x
    for (k, v), w in zip(cells, cw):
        c.setFont("Helvetica", 6)
        c.setFillColor(MUTED)
        c.drawString(cx + 2 * mm, y + rows[2] + rows[1] - 3.2 * mm, k)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(cx + 2 * mm, y + rows[2] + 2.2 * mm, v)
        cx += w * mm
        if cx < x + tw - 1:
            c.line(cx, y + rows[2], cx, y + rows[2] + rows[1])
    cells2 = [("DRAWN", "Claude Opus 5.5 (AI collaborator)"), ("CHECKED / APPROVED", "—"), ("UNITS", "mm")]
    cw2 = [80, 60, 40]
    cx = x
    for (k, v), w in zip(cells2, cw2):
        c.setFont("Helvetica", 6)
        c.setFillColor(MUTED)
        c.drawString(cx + 2 * mm, y + rows[2] - 3.2 * mm, k)
        c.setFillColor(INK)
        c.setFont("Helvetica", 8)
        c.drawString(cx + 2 * mm, y + 2.2 * mm, v)
        cx += w * mm
        if cx < x + tw - 1:
            c.line(cx, y, cx, y + rows[2])
    c.setFont("Helvetica", 6.5)
    c.setFillColor(MUTED)
    c.drawRightString(W - m - 4 * mm, H - m - 6 * mm, "CorelliaLab · github.com/CorelliaLab/esp32_test · KiCad 9.0 · generated from source, do not edit by hand")
    return (x, y, tw, th)


def heading(c, x, y, s):
    c.setFillColor(ACCENT)
    c.rect(x, y + 1.2 * mm, 6 * mm, 0.9 * mm, fill=1, stroke=0)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x, y - 3 * mm, s)
    return y - 8 * mm


def notes(c, x, y, items, width_chars=88, size=8.2, lead=4.1 * mm):
    c.setFont("Helvetica", size)
    c.setFillColor(INK)
    for i, t in enumerate(items, 1):
        words = t.split()
        line, first = "", True
        lines = []
        for w in words:
            if len(line) + len(w) + 1 > width_chars:
                lines.append(line)
                line = w
            else:
                line = (line + " " + w).strip()
        lines.append(line)
        for k, ln in enumerate(lines):
            if k == 0:
                c.drawString(x, y, "%d." % i)
            c.drawString(x + 6 * mm, y, ln)
            y -= lead
        y -= 0.8 * mm
    return y


def table(c, x, y, cols, rows, widths, size=7.6, rowh=5.0 * mm, header_fill="#e8f2f1"):
    c.setFont("Helvetica-Bold", size)
    tw = sum(widths)
    c.setFillColor(colors.HexColor(header_fill))
    c.rect(x, y - rowh + 1.4 * mm, tw, rowh, fill=1, stroke=0)
    c.setFillColor(INK)
    cx = x
    for h, w in zip(cols, widths):
        c.drawString(cx + 1.5 * mm, y - 2.2 * mm, h)
        cx += w
    y -= rowh
    c.setFont("Helvetica", size)
    for r in rows:
        cx = x
        for v, w in zip(r, widths):
            s = str(v)
            maxc = int(w / (size * 0.56)) - 1
            if len(s) > maxc:
                s = s[:maxc - 1] + "…"
            c.drawString(cx + 1.5 * mm, y - 2.2 * mm, s)
            cx += w
        c.setStrokeColor(colors.HexColor("#d6d9df"))
        c.setLineWidth(0.3)
        c.line(x, y - rowh + 1.4 * mm, x + tw, y - rowh + 1.4 * mm)
        y -= rowh
    c.setStrokeColor(INK)
    return y


def overlay(base_pdf_bytes, placements, out):
    """placements: list of (page index in base, kicad pdf path, scale, target center (pt), source center (mm))."""
    base = PdfReader(io.BytesIO(base_pdf_bytes))
    w = PdfWriter()
    for i, page in enumerate(base.pages):
        for (pi, src, s, (tx, ty), (sx_mm, sy_mm)) in placements:
            if pi != i:
                continue
            kp = PdfReader(src).pages[0]
            kh = float(kp.mediabox.height)
            sx, sy = sx_mm * mm, kh - sy_mm * mm
            T = Transformation().translate(-sx, -sy).scale(s, s).translate(tx, ty)
            page.merge_transformed_page(kp, T)
        w.add_page(page)
    with open(out, "wb") as f:
        w.write(f)


# --------------------------------------------------------------- data
def drill_table():
    rows = []
    for f in sorted(glob.glob(os.path.join(FAB, "gerbers", "*.drl"))):
        plated = "NPTH" not in f
        txt = open(f).read()
        tools = dict(re.findall(r"^(T\d+)C([\d.]+)", txt, re.M))
        counts = {}
        cur = None
        for ln in txt.splitlines():
            m = re.match(r"^(T\d+)$", ln)
            if m:
                cur = m.group(1)
                continue
            if cur and (ln.startswith("X") or ln.startswith("G85") or ln.startswith("Y")):
                counts[cur] = counts.get(cur, 0) + 1
            if ln.startswith("G00") or ln.startswith("M15"):
                pass
        # slots use G00/M15/M16 routing blocks; count route starts
        for t, d in tools.items():
            n = counts.get(t, 0)
            if "G00" in txt and plated is False:
                pass
            rows.append((t, "%.2f" % float(d), "PTH" if plated else "NPTH", n,
                         "±0.08" if plated else "±0.05"))
    return rows


def bom_rows():
    rows = list(csv.reader(open(os.path.join(FAB, "esp32_min-bom.csv"))))
    return rows[0], rows[1:]


STACK = [
    ("Silkscreen (top)", "White epoxy ink", "—", "#f4f1e6"),
    ("Solder mask (top)", "LPI, green", "0.020", "#2f7d4f"),
    ("F.Cu  (L1)", "Copper, 1 oz finished", "0.035", "#c8842f"),
    ("Core", "FR-4, Tg ≥ 150 °C, εr ≈ 4.5", "1.510", "#d8cf9b"),
    ("B.Cu  (L2)", "Copper, 1 oz finished", "0.035", "#c8842f"),
    ("Solder mask (bottom)", "LPI, green", "0.020", "#2f7d4f"),
    ("Silkscreen (bottom)", "White epoxy ink", "—", "#f4f1e6"),
]

GERBER_DESC = {
    "F_Cu": ("L1 top copper", "Copper, top"), "B_Cu": ("L2 bottom copper", "Copper, bottom"),
    "F_Mask": ("Top solder mask", "Mask openings, top"), "B_Mask": ("Bottom solder mask", "Mask openings, bottom"),
    "F_Silkscreen": ("Top silkscreen", "Legend, top"), "B_Silkscreen": ("Bottom silkscreen", "Legend, bottom"),
    "F_Paste": ("Top paste", "Stencil, top"), "B_Paste": ("Bottom paste", "Stencil, bottom (empty)"),
    "Edge_Cuts": ("Board outline", "Profile / route"),
}


# --------------------------------------------------------------- documents
def fab_drawing():
    size = landscape(A3)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setTitle("ESP32 Minimal Board – PCB Fabrication Drawing")
    W, H = size
    frame(c, size, "PCB FABRICATION DRAWING", DOCNO + "-FAB", 1, 2, "3:1")
    x = 20 * mm
    y = H - 20 * mm
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(INK)
    c.drawString(x, y, "PCB fabrication drawing")
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(x, y - 5.5 * mm, "Board outline and dimensions (view from top, scale 3:1). Hole chart and drill map on sheet 2.")
    # notes column
    nx = 228 * mm
    ny = H - 24 * mm
    ny = heading(c, nx, ny, "FABRICATION NOTES")
    ny = notes(c, nx, ny, [
        "Fabricate to IPC-6012 Class 2; workmanship to IPC-A-600 Class 2.",
        "Material: FR-4, Tg ≥ 150 °C, UL 94V-0, RoHS compliant. Halogen-free acceptable.",
        "Finished thickness 1.60 mm ±10 %%, 2 copper layers. See stackup drawing %s-STK." % DOCNO,
        "Copper weight: 1 oz (35 µm) finished on both layers.",
        "Minimum trace / space: 0.20 / 0.15 mm. Power traces 0.40 mm. No controlled impedance required "
        "(USB 2.0 full speed, 12 Mb/s).",
        "Vias: 0.30 mm finished drill, 0.60 mm pad, tented both sides. 0.20 mm thermal vias inside the U1 "
        "ground pad are left open on top.",
        "Solder mask: LPI green, both sides, 0.05 mm expansion. Silkscreen: white, both sides; do not print on pads.",
        "Surface finish: ENIG preferred (0.5 mm pitch USB-C pads). Lead-free HASL acceptable.",
        "Board profile per Edge.Cuts gerber, tolerance ±0.15 mm, 1.0 mm corner radius. Rout, no V-score on the "
        "top (antenna) edge.",
        "Electrical test: 100 % netlist test against the supplied IPC-D-356 file.",
        "Fabricator may add date code and UL mark on the bottom silkscreen, away from the header labels.",
        "All dimensions in millimetres. Gerber RS-274X (X2), Excellon drill, generated by KiCad 9.0.",
    ], width_chars=82)
    ny -= 2 * mm
    ny = heading(c, nx, ny, "HOLE CHART")
    ny = table(c, nx, ny, ["Tool", "Ø finished (mm)", "Type", "Qty", "Tol."], drill_table(),
               [18 * mm, 32 * mm, 20 * mm, 16 * mm, 20 * mm])
    ny -= 4 * mm
    ny = heading(c, nx, ny, "STACKUP (SUMMARY)")
    ny = table(c, nx, ny, ["Layer", "Material", "Thk (mm)"], [(a, b, t) for a, b, t, _ in STACK],
               [42 * mm, 62 * mm, 20 * mm])
    ny -= 4 * mm
    ny = heading(c, nx, ny, "BOARD DATA")
    table(c, nx, ny, ["Item", "Value"], [
        ("Size", "%.2f × %.2f mm (antenna overhang 6.19 mm not PCB)" % (D.BOARD_W, D.BOARD_H)),
        ("Layers", "2"), ("Thickness", "1.60 mm"), ("Panel", "Single or panel; keep 8 mm clear above top edge"),
    ], [30 * mm, 94 * mm])
    c.showPage()
    # sheet 2: drill map (KiCad) placed into a frame
    frame(c, size, "PCB FABRICATION DRAWING – DRILL MAP", DOCNO + "-FAB", 2, 2, "NTS")
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(INK)
    c.drawString(20 * mm, H - 20 * mm, "Drill map")
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(20 * mm, H - 25.5 * mm, "Generated by KiCad from the drill files. Left: plated holes (PTH). Right: non-plated holes (NPTH). Legends list finished hole sizes.")
    c.showPage()
    c.save()
    out = os.path.join(FAB, "esp32_min-pcb-fabrication-drawing.pdf")
    cy = (D.MOD_Y - 12.75 + D.Y0 + D.BOARD_H) / 2
    placements = [(0, os.path.join(TMP, "fabdwg.pdf"), 3.0, (112 * mm, 150 * mm), (D.X0 + D.BOARD_W / 2 + 1.5, cy - 2))]
    pth = glob.glob(os.path.join(TMP, "*-PTH-drl_map.pdf"))
    npth = glob.glob(os.path.join(TMP, "*NPTH*map*.pdf"))
    if pth:
        placements.append((1, pth[0], 1.3, (W * 0.30, H * 0.52), (130, 80)))
    if npth:
        placements.append((1, npth[0], 1.3, (W * 0.72, H * 0.52), (130, 80)))
    overlay(buf.getvalue(), placements, out)


def assembly_drawing():
    size = landscape(A3)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setTitle("ESP32 Minimal Board – PCB Assembly Drawing")
    W, H = size
    hdr, rows = bom_rows()
    frame(c, size, "PCB ASSEMBLY DRAWING – TOP", DOCNO + "-ASSY", 1, 2, "3:1")
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(INK)
    c.drawString(20 * mm, H - 20 * mm, "PCB assembly drawing")
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(20 * mm, H - 25.5 * mm, "Top side, component outlines and reference designators (scale 3:1). All parts on top; bottom side has no components.")
    nx, ny = 228 * mm, H - 24 * mm
    ny = heading(c, nx, ny, "ASSEMBLY NOTES")
    ny = notes(c, nx, ny, [
        "Assemble to IPC-A-610 Class 2. Lead-free (SAC305) reflow per J-STD-020 profile.",
        "Bare board per %s-FAB, rev %s. Single-sided SMT (top), %d unique parts, %d placements."
        % (DOCNO, D.REV, len(rows), sum(int(r[-1]) for r in rows)),
        "U1 ESP32-WROOM-32E is MSL 3: bake per J-STD-033 if the bag was open > 168 h. Do not wash the module "
        "shield with ultrasonic cleaning.",
        "U1 antenna overhangs the top board edge by 6.19 mm by design (Espressif guideline). Keep that area free of "
        "panel rails, tabs and fixtures.",
        "Polarity / pin 1: U1, U2, U3 (dot), Q1, Q2 (SOT-23), D1 (cathode mark, to GND). Check against the "
        "outlines on this sheet.",
        "J2, J3 (1×14 headers) are through-hole: selective or hand solder after reflow. They may be left off "
        "(supplied loose) on request.",
        "No-clean flux acceptable. No conformal coating; keep the U1 antenna area clean.",
        "Test after assembly: plug USB-C, check 3V3 = 3.30 V ±3 % at J2 pin 3, D1 lit, then flash with "
        "esptool (auto-reset via DTR/RTS).",
    ], width_chars=82)
    ny -= 2 * mm
    ny = heading(c, nx, ny, "CENTROID FILE")
    c.setFont("Helvetica", 8)
    c.drawString(nx, ny, "esp32_min-cpl-top.csv (mm, origin = board top-left corner, rotation per IPC-7351).")
    c.showPage()
    frame(c, size, "PCB ASSEMBLY DRAWING – BILL OF MATERIALS", DOCNO + "-ASSY", 2, 2)
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(INK)
    c.drawString(20 * mm, H - 20 * mm, "Bill of materials")
    y = H - 30 * mm
    widths = [62 * mm, 34 * mm, 112 * mm, 56 * mm, 80 * mm, 14 * mm]
    rows2 = [(r[0], r[1], r[2].split(":")[-1], r[3], r[4], r[5]) for r in rows]
    table(c, 20 * mm, y, ["Refs", "Value", "Footprint", "MPN", "Description", "Qty"], rows2, widths, size=8,
          rowh=6 * mm)
    c.showPage()
    c.save()
    cy = (D.MOD_Y - 12.75 + D.Y0 + D.BOARD_H) / 2
    overlay(buf.getvalue(), [(0, os.path.join(TMP, "assy-top.pdf"), 3.0, (112 * mm, 145 * mm),
                              (D.X0 + D.BOARD_W / 2, cy))],
            os.path.join(FAB, "esp32_min-pcb-assembly-drawing.pdf"))


def stackup():
    size = landscape(A4)
    c = canvas.Canvas(os.path.join(FAB, "esp32_min-stackup.pdf"), pagesize=size)
    c.setTitle("ESP32 Minimal Board – Stackup")
    W, H = size
    frame(c, size, "PCB STACKUP – 2 LAYER, 1.6 MM", DOCNO + "-STK", 1, 1)
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(INK)
    c.drawString(20 * mm, H - 20 * mm, "Stackup: 2 layers, 1.60 mm finished")
    # diagram
    x0, y = 24 * mm, H - 32 * mm
    widths = {"—": 1.6, "0.020": 2.2, "0.035": 3.0, "1.510": 26.0}
    for name, mat, t, col in STACK:
        h = widths[t] * mm
        c.setFillColor(colors.HexColor(col))
        c.setStrokeColor(colors.HexColor("#8a8f99"))
        c.setLineWidth(0.4)
        c.rect(x0, y - h, 110 * mm, h, fill=1, stroke=1)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold" if "Cu" in name else "Helvetica", 8)
        c.drawString(x0 + 114 * mm, y - h / 2 - 1.2 * mm, name)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(MUTED)
        c.drawString(x0 + 150 * mm, y - h / 2 - 1.2 * mm, mat)
        c.drawRightString(x0 + 238 * mm, y - h / 2 - 1.2 * mm, (t + " mm") if t != "—" else "—")
        y -= h + 1.2 * mm
    c.setFillColor(INK)
    c.setFont("Helvetica", 7.5)
    c.drawString(x0, y - 2 * mm, "Diagram not to scale.")
    y -= 10 * mm
    y = heading(c, x0, y, "NOTES")
    notes(c, x0, y, [
        "Total finished thickness 1.60 mm ±10 % (core 1.51 mm + 2 × 35 µm copper + mask).",
        "Standard 2-layer build; any fabricator default 1.6 mm FR-4 2-layer stackup is acceptable.",
        "No impedance control. USB D+/D- run as a short pair at USB full speed (12 Mb/s).",
        "Copper weight may be specified as 1 oz base + plating; finished 35 µm minimum on outer layers.",
    ], width_chars=140)
    c.showPage()
    c.save()


def bom_pdf():
    size = landscape(A4)
    c = canvas.Canvas(os.path.join(FAB, "esp32_min-bom.pdf"), pagesize=size)
    c.setTitle("ESP32 Minimal Board – Bill of Materials")
    W, H = size
    hdr, rows = bom_rows()
    frame(c, size, "BILL OF MATERIALS", DOCNO + "-BOM", 1, 1)
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(INK)
    c.drawString(20 * mm, H - 20 * mm, "Bill of materials")
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(20 * mm, H - 25.5 * mm, "%d line items, %d placements. Passive MPNs are generic: any 1 %% / X5R-X7R part in the listed package." % (len(rows), sum(int(r[-1]) for r in rows)))
    rows2 = [(r[0], r[1], r[2].split(":")[-1], r[3], r[4], r[5]) for r in rows]
    table(c, 20 * mm, H - 34 * mm, ["Refs", "Value", "Footprint", "MPN", "Description", "Qty"], rows2,
          [38 * mm, 26 * mm, 70 * mm, 40 * mm, 58 * mm, 10 * mm], size=7.2, rowh=5.6 * mm)
    c.showPage()
    c.save()


def gerber_summary():
    size = landscape(A3)
    c = canvas.Canvas(os.path.join(FAB, "esp32_min-gerber-summary.pdf"), pagesize=size)
    c.setTitle("ESP32 Minimal Board – Gerber Summary")
    W, H = size
    frame(c, size, "GERBER & DRILL FILE SUMMARY", DOCNO + "-GBR", 1, 1)
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(INK)
    c.drawString(20 * mm, H - 20 * mm, "Gerber and drill file summary")
    files = sorted(os.listdir(os.path.join(FAB, "gerbers")))
    rows = []
    for f in files:
        key = next((k for k in GERBER_DESC if k in f), None)
        desc = GERBER_DESC[key] if key else (("Drill, plated" if "-PTH" in f else "Drill, non-plated"), "Excellon")
        if f.endswith(".gbrjob"):
            desc = ("Gerber job file", "Stackup & attributes (JSON)")
        rows.append((f, desc[0], desc[1], "%.1f kB" % (os.path.getsize(os.path.join(FAB, "gerbers", f)) / 1024)))
    y = table(c, 20 * mm, H - 30 * mm, ["File", "Layer", "Function", "Size"], rows,
              [80 * mm, 45 * mm, 52 * mm, 20 * mm], size=7.6)
    c.setFont("Helvetica", 8)
    c.setFillColor(INK)
    c.drawString(20 * mm, y - 4 * mm, "Upload esp32_min-gerbers.zip as-is. Coordinates are relative to the board's top-left corner (drill/place origin).")
    # previews
    prev = [("F.Cu", "Top copper"), ("B.Cu", "Bottom copper"), ("F.Mask", "Top mask"), ("B.Mask", "Bottom mask"),
            ("F.Silkscreen", "Top silk"), ("B.Silkscreen", "Bottom silk (as seen from top)"), ("F.Paste", "Top paste"),
            ("drill", "Drill + copper")]
    probe = Image.open(os.path.join(TMP, "F.Cu.png"))
    ppm = probe.size[0] / 297.0
    cw, ch = 40 * mm, 56 * mm
    for k, (name, label) in enumerate(prev):
        col, row = k % 4, k // 4
        x = 228 * mm + col * (cw + 3 * mm)
        yy = H - 34 * mm - (row + 1) * (ch + 10 * mm)
        im = Image.open(os.path.join(TMP, name + ".png")).convert("L").crop(crop_box(ppm))
        p = os.path.join(TMP, "prev_%s.png" % name)
        im.save(p)
        c.drawImage(p, x, yy, cw, ch, preserveAspectRatio=True)
        c.setStrokeColor(colors.HexColor("#d6d9df"))
        c.rect(x, yy, cw, ch)
        c.setFillColor(INK)
        c.setFont("Helvetica", 7.5)
        c.drawString(x, yy - 4 * mm, label)
    c.showPage()
    c.save()


make_layout()
fab_drawing()
assembly_drawing()
stackup()
bom_pdf()
gerber_summary()
print("fab docs done")
