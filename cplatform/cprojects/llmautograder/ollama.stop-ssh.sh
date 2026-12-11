#!/usr/bin/env bash
set -euo pipefail
PORT=11434
if (($#)); then [[ $# == 2 && $1 == --port ]] || { echo 'Usage: ollama.stop-ssh.bat [--port 11434]'; exit 2; }; PORT=$2; fi
[[ $PORT =~ ^[1-9][0-9]{0,4}$ ]] && ((PORT>=1024 && PORT<=65535)) || exit 2
DIR="$HOME/.local/state/ollama-ssh"; STATE="$DIR/$PORT.job"
[[ -f $STATE ]] || { echo 'No tracked job for this port. Older launcher jobs must be stopped manually.'; exit 1; }
read -r JOBID < "$STATE"; [[ $JOBID =~ ^[0-9]+$ ]] || exit 1
# Match the exact relay command, not unrelated local servers.
pattern="^socat -d -d TCP-LISTEN:$PORT,bind=127\\.0\\.0\\.1,reuseaddr,fork EXEC:ssh -T -o BatchMode=yes -o ConnectTimeout=10 bc_cs_cluster_head2 srun --jobid=$JOBID --overlap nc 127\\.0\\.0\\.1 11434$"
pkill -TERM -u "$(id -u)" -f "$pattern" || true
ssh -T -o BatchMode=yes -o ConnectTimeout=10 bc_cs_cluster_head2 "jobs=\$(squeue -h -u \"\$USER\" -o %A) && if printf '%s\\n' \"\$jobs\" | grep -Fxq $JOBID; then scancel $JOBID; else echo 'Job not in queue'; fi"
rm -f "$STATE" "$DIR/$PORT.pid"
echo "Stopped relay and requested cancellation of job $JOBID (if active)."
