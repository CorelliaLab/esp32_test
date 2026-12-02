#!/bin/bash
# Export everything a fab / the project page needs from the routed board.
#   images/  : schematic.png, layout.png, render-*.png
#   fab/     : gerbers + drill (zip), BOM, CPL, PDFs (schematic, fabrication, assembly, stackup, gerber summary)
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HW="$ROOT/hardware"
KD=/home/user/kd
OUT="$ROOT/outputs"
TMP="$OUT/.tmp"
rm -rf "$OUT"; mkdir -p "$OUT/images" "$OUT/fab/gerbers" "$TMP"
cd "$HW"
PCB=esp32_min.kicad_pcb
SCH=esp32_min.kicad_sch

$KD python3 ../tools/gen_pcb.py annotate .

# ---------- schematic
$KD kicad-cli sch export pdf -o "$OUT/fab/esp32_min-schematic.pdf" $SCH >/dev/null
pdftoppm -r 200 -png -singlefile "$OUT/fab/esp32_min-schematic.pdf" "$OUT/images/schematic"

# ---------- per-layer B/W SVGs for the layout image and gerber previews
for L in F.Cu B.Cu F.Silkscreen B.Silkscreen F.Mask B.Mask F.Paste Edge.Cuts F.Fab; do
  $KD kicad-cli pcb export svg --layers "$L,Edge.Cuts" --mode-single --black-and-white --exclude-drawing-sheet \
      --page-size-mode 0 --drill-shape-opt 2 -o "$TMP/$L.svg" $PCB >/dev/null
done
$KD kicad-cli pcb export svg --layers "Edge.Cuts" --mode-single --black-and-white --exclude-drawing-sheet \
    --page-size-mode 0 -o "$TMP/edge.svg" $PCB >/dev/null
$KD kicad-cli pcb export svg --layers "F.Cu,B.Cu,Edge.Cuts" --mode-single --black-and-white --exclude-drawing-sheet \
    --page-size-mode 0 --drill-shape-opt 2 -o "$TMP/drill.svg" $PCB >/dev/null

# ---------- 3D renders (KICAD9_3DMODEL_DIR -> downloaded official KiCad models)
R="kicad-cli pcb render --quality high --width 2000 --height 1500 --background opaque --floor"
$KD $R --side top --zoom 0.8 -o "$OUT/images/render-top.png" $PCB >/dev/null
$KD $R --side top --rotate "-62,0,0" --perspective --zoom 0.95 -o "$OUT/images/render-front.png" $PCB >/dev/null
$KD $R --side top --rotate "-62,0,90" --perspective --zoom 0.85 -o "$OUT/images/render-side.png" $PCB >/dev/null
$KD $R --side top --rotate "-55,0,-35" --perspective --zoom 0.85 -o "$OUT/images/render-34.png" $PCB >/dev/null

# ---------- fab data
$KD kicad-cli pcb export gerbers --layers "F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts" \
    --subtract-soldermask --use-drill-file-origin -o "$OUT/fab/gerbers/" $PCB >/dev/null
$KD kicad-cli pcb export drill --format excellon --excellon-separate-th --generate-map --map-format pdf \
    -o "$OUT/fab/gerbers/" $PCB >/dev/null
mv "$OUT"/fab/gerbers/*map*.pdf "$TMP/" || true
$KD kicad-cli pcb export pos --format csv --units mm --side front --use-drill-file-origin \
    -o "$OUT/fab/esp32_min-cpl-top.csv" $PCB >/dev/null
$KD kicad-cli sch export bom --fields 'Reference,Value,Footprint,MPN,Description,${QUANTITY}' \
    --labels 'Refs,Value,Footprint,MPN,Description,Qty' --group-by 'Value,Footprint,MPN' --exclude-dnp \
    -o "$OUT/fab/esp32_min-bom.csv" $SCH >/dev/null
# board drawings used inside the fab / assembly PDFs
$KD kicad-cli pcb export pdf --layers "Edge.Cuts,User.Drawings" --mode-single --black-and-white -o "$TMP/fabdwg.pdf" $PCB >/dev/null
$KD kicad-cli pcb export pdf --layers "F.Fab,Edge.Cuts" --mode-single --black-and-white -o "$TMP/assy-top.pdf" $PCB >/dev/null
$KD kicad-cli pcb export pdf --layers "B.Fab,Edge.Cuts" --mode-single --black-and-white --mirror -o "$TMP/assy-bot.pdf" $PCB >/dev/null
$KD kicad-cli pcb export ipcd356 -o "$OUT/fab/esp32_min.ipc356" $PCB >/dev/null
$KD kicad-cli pcb export step --subst-models --no-dnp -o "$OUT/fab/esp32_min.step" $PCB >/dev/null 2>&1 || echo "step export failed"
$KD kicad-cli pcb drc --severity-all --schematic-parity -o "$OUT/fab/drc-report.txt" $PCB >/dev/null || true
$KD kicad-cli sch erc --severity-all -o "$OUT/fab/erc-report.txt" $SCH >/dev/null || true

# rasterise SVGs
for f in "$TMP"/*.svg; do rsvg-convert -d 600 -p 600 -b white "$f" -o "${f%.svg}.png"; done

python3 "$ROOT/tools/fabdocs.py" "$ROOT"
(cd "$OUT/fab" && rm -f esp32_min-gerbers.zip && zip -qj esp32_min-gerbers.zip gerbers/*)
rm -rf "$TMP"
ls -la "$OUT/images" "$OUT/fab"
