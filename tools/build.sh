#!/bin/bash
# Full rebuild: schematic -> ERC -> PCB placement -> freerouting -> pours -> DRC
set -e
cd "$(dirname "$0")/../hardware"
KD=/home/user/kd
python3 ../tools/gen_sch.py /home/user/kicadlib .
$KD kicad-cli sch erc --severity-all -o erc.rpt esp32_min.kicad_sch
$KD kicad-cli sch export netlist --format kicadxml -o netlist.xml esp32_min.kicad_sch
rm -f esp32_min.kicad_pcb esp32_min.ses
cp project-settings.json esp32_min.kicad_pro
$KD python3 ../tools/gen_pcb.py place .
cp project-settings.json esp32_min.kicad_pro
cp esp32_min.kicad_pcb placed.kicad_pcb
FIRST=""
BEST=999
for attempt in 1 2 3 4 5 6 7 8; do
  cp project-settings.json esp32_min.kicad_pro; cp project-settings.json placed.kicad_pro
  $KD python3 ../tools/router.py placed.kicad_pcb try.kicad_pcb "$FIRST" > router.log
  F=$(grep FAILED_TOTAL router.log)
  N=$(echo "$F" | awk '{print $2}')
  echo "attempt $attempt: $N signal failures; $(echo "$F" | cut -c1-160)"
  if [ "$N" -lt "$BEST" ]; then BEST=$N; cp try.kicad_pcb esp32_min.kicad_pcb; cp router.log router-best.log; fi
  [ "$N" = "0" ] && break
  NEW=$(grep "^FAILED " router.log | grep -v " GND " | awk '{print $2}' | sort -u | paste -sd, -)
  FIRST=$(echo "$NEW,$FIRST" | tr ',' '\n' | awk 'NF && !seen[$0]++' | paste -sd, -)
done
rm -f try.kicad_pcb try.kicad_pro try.kicad_prl
rm -f placed.kicad_pcb placed.kicad_pro placed.kicad_prl
cp project-settings.json esp32_min.kicad_pro
$KD python3 ../tools/gen_pcb.py finish .
cp project-settings.json esp32_min.kicad_pro
$KD kicad-cli pcb drc --severity-all --schematic-parity -o drc.rpt esp32_min.kicad_pcb
