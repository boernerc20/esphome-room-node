#!/usr/bin/env bash
# Gate outputs for one KiCad project, all from kicad-cli. Nothing here edits the design.
#
#   tools/kicad_export.sh check   hw/neural-node v1   # ERC + DRC + schematic PDF
#   tools/kicad_export.sh fab     hw/neural-node v1   # check + gerbers/drill zip, BOM, CPL, STEP, renders
#
# check writes to build/<rev>/ (git-ignored, scratch). fab writes to releases/<rev>/,
# which is committed: that is the package that went to the fab.
# Exit 1 if ERC or DRC has errors.
set -euo pipefail

mode=${1:?check|fab} dir=${2:?project dir} rev=${3:?rev}
dir=$(realpath "$dir")
name=$(basename "$dir")
sch="$dir/$name.kicad_sch" pcb="$dir/$name.kicad_pcb"
out=$([[ $mode == fab ]] && echo "releases/$rev" || echo "build/$rev")
mkdir -p "$out"/{schematic,pcb,fab,bom,3d}

fail=0
kicad-cli sch erc "$sch" --severity-error --exit-code-violations \
  -o "$out/schematic/$name-erc.rpt" >/dev/null || { echo "ERC: errors, see $out/schematic/$name-erc.rpt"; fail=1; }
kicad-cli sch export pdf "$sch" -o "$out/schematic/$name-schematic.pdf" >/dev/null

# An empty board (no footprints yet) has nothing to check.
if grep -q '(footprint ' "$pcb"; then
  kicad-cli pcb drc "$pcb" --severity-error --schematic-parity --exit-code-violations \
    -o "$out/pcb/$name-drc.rpt" >/dev/null || { echo "DRC: errors, see $out/pcb/$name-drc.rpt"; fail=1; }
else
  echo "DRC: skipped, board has no footprints"
fi

if [[ $mode == fab ]]; then
  tmp=$(mktemp -d)
  # Fab layers only (no Fab/Courtyard/User), zones refilled so a stale fill can't ship.
  kicad-cli pcb export gerbers "$pcb" -o "$tmp/" --check-zones \
    --layers F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts >/dev/null
  kicad-cli pcb export drill "$pcb" -o "$tmp/" --excellon-separate-th >/dev/null
  (cd "$tmp" && zip -q "$OLDPWD/$out/fab/$name-$rev-gerbers.zip" ./*)
  rm -rf "$tmp"

  # Parts come from DigiKey (hand assembly, no PCBA). Symbols carry the DigiKey part number
  # in a "DigiKey" field and the manufacturer part number in "MPN".
  kicad-cli sch export bom "$sch" --exclude-dnp \
    --fields 'Value,Reference,Footprint,MPN,DigiKey,${QUANTITY}' \
    --labels 'Comment,Designator,Footprint,MPN,DigiKey,Qty' \
    --group-by 'Value,Footprint,MPN,DigiKey' --ref-range-delimiter '' \
    -o "$out/bom/$name-$rev-bom.csv" >/dev/null
  kicad-cli pcb export pos "$pcb" --format csv --units mm --side both --exclude-dnp \
    -o "$out/bom/$name-$rev-cpl.csv" >/dev/null

  # STEP for the FreeCAD fit check.
  kicad-cli pcb export step "$pcb" --subst-models --force \
    -o "$out/3d/$name-$rev.step" >/dev/null
  for side in top bottom; do
    kicad-cli pcb render "$pcb" --side $side --quality high --background opaque \
      -o "$out/pcb/$name-$side.png" >/dev/null
  done
fi

echo "outputs: $out/"
exit $fail
