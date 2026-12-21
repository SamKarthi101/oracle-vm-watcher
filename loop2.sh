#!/usr/bin/env bash
# Hyderabad: check every 2 min for ~5h45m inside ONE job. Opens a GitHub issue when each VM is created.
cd "$GITHUB_WORKSPACE"
git -C data2 config user.name "watcher-bot"; git -C data2 config user.email "watcher-bot@users.noreply.github.com"
export NEWLY_FILE="$GITHUB_WORKSPACE/newly.txt"
END=$((SECONDS+20700))
while [ $SECONDS -lt $END ]; do
  T0=$SECONDS
  : > "$NEWLY_FILE"
  python watch2.py || true
  ( cd data2 && git add status.json log.json && { git diff --cached --quiet || { git commit -qm status && { git push -q origin HEAD:data2 || { git pull --rebase -q origin data2 && git push -q origin HEAD:data2; }; }; }; } ) || true
  while read -r N; do
    [ -n "$N" ] && gh issue create --title "VM CREATED: $N (Hyderabad)" --body "Oracle created $N in Hyderabad. Open the Oracle console (your dad's account) to see its public IP." || true
  done < "$NEWLY_FILE"
  if grep -q '^all_created=true' "$GITHUB_OUTPUT"; then gh workflow disable oracle-hyd-watcher || true; break; fi
  S=$((120-(SECONDS-T0))); [ $S -gt 0 ] && sleep $S
done
exit 0
