#!/usr/bin/env bash
# Copy of the running results to the Mac, every 30 min while the Mac is awake and online (launchd agent).
#   bash mac_agent_stage6.sh install <run id>    (done by go_stage6.sh after STARTED)
#   bash mac_agent_stage6.sh sync                (what launchd runs every 30 min)
#   bash mac_agent_stage6.sh remove
# sync: instance active -> rsync of the run folder on the instance (no checkpoints *.pt: they stay on amel-filesystem)
# into ~/paper2_stage6_results/<run>/live/; once RUN_DONE is copied, or the instance is no longer active, the agent
# removes itself (final files: fetch_stage6.sh). Read-only towards Lambda: it never launches or terminates anything.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
PL="$HOME/Library/LaunchAgents/$AGENT_LABEL.plist"
remove() {
  launchctl bootout "gui/$(id -u)/$AGENT_LABEL" 2>/dev/null
  [[ -f "$PL" ]] && mv "$PL" "$MAC_RESULTS/$AGENT_LABEL.plist.removed"
  echo "$(date '+%F %T') Mac copy job removed"
}
case "${1:-}" in
  install)
    RUN_ID="${2:?run id}"; mkdir -p "$HOME/Library/LaunchAgents" "$MAC_RESULTS/$RUN_ID"
    cat > "$PL" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$AGENT_LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$KIT_LOCAL/mac/mac_agent_stage6.sh</string><string>sync</string></array>
  <key>StartInterval</key><integer>1800</integer>
  <key>RunAtLoad</key><false/>
  <key>StandardOutPath</key><string>$MAC_RESULTS/$RUN_ID/mac_sync.log</string>
  <key>StandardErrorPath</key><string>$MAC_RESULTS/$RUN_ID/mac_sync.log</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin</string>
    <key>SESSION_FILE</key><string>$SESSION_FILE</string><key>AGENT_LABEL</key><string>$AGENT_LABEL</string></dict>
</dict></plist>
EOF
    plutil -lint "$PL" >/dev/null || exit 1
    [[ -n "${G12_AGENT_NO_LOAD:-}" ]] && exit 0            # rehearsal: plist written and checked, not loaded
    launchctl bootout "gui/$(id -u)/$AGENT_LABEL" 2>/dev/null
    launchctl bootstrap "gui/$(id -u)" "$PL" ;;
  remove) remove ;;
  sync)
    [[ -f "$SESSION_FILE" ]] || { remove; exit 0; }
    source "$SESSION_FILE"
    D="$MAC_RESULTS/$RUN_ID/live"; mkdir -p "$D"
    read -r st ip _ _ < <("$PY_MAC" "$API_PY" instance "$INSTANCE_ID" 2>/dev/null || echo "unreachable - - -")
    if [[ "$st" == active ]]; then
      rsync -a --partial --exclude '*.pt' --exclude 'M2_f*.nii.gz' --exclude nnunet_inputs --exclude '*.tmp*' -e "ssh $SSH_OPTS" \
        "ubuntu@$ip:g12/runs/$RUN_ID/" "$D/" && echo "$(date '+%F %T') copied ($(du -sh "$D" | cut -f1))" \
        || echo "$(date '+%F %T') copy failed (retried in 30 min)"
      [[ -f "$D/RUN_DONE" ]] && { echo "$(date '+%F %T') run finished: $(cat "$D/RUN_DONE")"; remove; }
    elif [[ "$st" == unreachable ]]; then
      echo "$(date '+%F %T') Mac offline or API unreachable (retried in 30 min)"
    else
      echo "$(date '+%F %T') instance $st: the run is over; final files: fetch_stage6.sh"; remove
    fi ;;
  *) echo "usage: $0 install <run id> | sync | remove"; exit 1 ;;
esac
