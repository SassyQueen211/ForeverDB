#!/usr/bin/env bash
# Download the WoW Classic Era client tables that tools/diff_classic.py compares Forever against.
#   bash tools/fetch_classic_baseline.sh            # newest wow_classic_era build
#   bash tools/fetch_classic_baseline.sh 1.15.9.70576
set -e
cd "$(dirname "$0")/.."
B="${1:-$(curl -s https://wago.tools/api/builds | python -c "import json,sys; print(json.load(sys.stdin)['wow_classic_era'][0]['version'])")}"
mkdir -p raw/classic
echo "$B" > raw/classic/BUILD
for t in ItemSparse Item RandPropPoints ItemDamageOneHand ItemDamageOneHandCaster ItemDamageTwoHand ItemDamageTwoHandCaster \
         ItemDamageRanged ItemDamageThrown ItemDamageWand ItemArmorQuality ItemArmorTotal ItemArmorShield ArmorLocation \
         SpellName SpellEffect SkillLineAbility Talent TalentTab Map AreaTable UiMap; do
  curl -s -o "raw/classic/$t.csv" "https://wago.tools/db2/$t/csv?build=$B"
  echo "$t: $(($(wc -l < "raw/classic/$t.csv") - 1)) rows"
  sleep 1.5
done
echo "Classic Era baseline $B saved in raw/classic/"
