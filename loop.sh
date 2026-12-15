#!/usr/bin/env bash
# Checks Oracle every 2 minutes for ~5h45m inside ONE job (few hand-offs = few ways to break).
cd "$GITHUB_WORKSPACE"
git -C data config user.name "watcher-bot"; git -C data config user.email "watcher-bot@users.noreply.github.com"
END=$((SECONDS+20700))
while [ $SECONDS -lt $END ]; do
  T0=$SECONDS
  python watch.py || true
  ( cd data && git add status.json log.json && { git diff --cached --quiet || { git commit -qm status && { git push -q origin HEAD:data || { git pull --rebase -q origin data && git push -q origin HEAD:data; }; }; }; } ) || true
  if grep -q '^created=true' "$GITHUB_OUTPUT"; then break; fi
  S=$((120-(SECONDS-T0))); [ $S -gt 0 ] && sleep $S
done
exit 0
