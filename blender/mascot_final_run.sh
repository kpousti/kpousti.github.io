#!/bin/bash
# The final render of "The cheapest path", in chunks of 24 frames, each chunk its own Blender run (it takes and gives back the busy-rendering marker).
# Resumable: frames already in film/src/mascot/final/ are skipped, so running this again continues from where it stopped.
# Stops for good if the first 24 frames project over three hours (the script prints FINAL STOPPED). Then makes the sheets and the MP4 with sound.
cd "$(dirname "$0")/.."
B=/Applications/Blender.app/Contents/MacOS/Blender
OUT=film/src/mascot/final; mkdir -p "$OUT"
for a in $(seq 0 24 431); do
  b=$((a + 24)); [ $b -gt 432 ] && b=432
  m=0; for f in $(seq $a $((b - 1))); do [ -f "$OUT/$(printf %04d $f).png" ] && m=$((m + 1)); done
  [ $m -eq $((b - a)) ] && continue   # this chunk is finished: do not start Blender for it
  n0=$(wc -l < "$OUT/render.log" 2>/dev/null || echo 0)
  "$B" -b --python blender/mascot_film_b.py -- final $a $b >> "$OUT/render.log" 2>&1
  # only this chunk's lines count: an old stop left in the log (the lid closed on 2026-12-05) must not end a later run
  tail -n +$((n0 + 1)) "$OUT/render.log" | grep -q "FINAL STOPPED" && { echo "stopped: over three hours projected"; exit 1; }
done
n=$(ls "$OUT" | grep -cE '^[0-9]{4}\.png$'); echo "$n frames on disk"
[ "$n" -eq 432 ] || { echo "not all frames are there; run this again to continue"; exit 1; }
"$B" -b --python blender/mascot_film_b.py -- sheets final >> "$OUT/render.log" 2>&1
"$B" -b --python blender/mascot_film_b.py -- video final >> "$OUT/render.log" 2>&1
echo "FINAL RUN DONE"
