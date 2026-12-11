#!/usr/bin/env bash
set -euo pipefail
HOST=bc_cs_cluster_head2
GPU=96 MEM=32G PORT=11434 DURATION=01:00:00 CPUS=8
while (($#)); do
 case "$1" in
 --help|-h) echo 'Usage: ollama.serve-ssh.bat [--gpu 48|96|any] [--mem 32G] [--port 11434] [--time 01:00:00] [--cpus 8]'; exit 0;;
 --gpu|--mem|--port|--time|--cpus) [[ $# -ge 2 ]] || exit 2; case "$1" in --gpu) GPU=$2;; --mem) MEM=$2;; --port) PORT=$2;; --time) DURATION=$2;; --cpus) CPUS=$2;; esac; shift 2;;
 *) echo "Unknown argument: $1" >&2; exit 2;; esac
done
[[ $GPU =~ ^(48|96|any)$ && $MEM =~ ^[1-9][0-9]*[KMGTP]?$ && $PORT =~ ^[1-9][0-9]{0,4}$ && $CPUS =~ ^[1-9][0-9]*$ && $DURATION =~ ^([0-9]+-)?[0-9]+:[0-9]{2}:[0-9]{2}$ ]] && ((PORT>=1024 && PORT<=65535)) || { echo 'Invalid arguments'; exit 2; }
command -v socat >/dev/null || { echo 'Install socat in WSL: sudo apt install socat'; exit 1; }
DIR="$HOME/.local/state/ollama-ssh"; mkdir -p "$DIR"; chmod 700 "$DIR"
STATE="$DIR/$PORT.job"
exec 9>"$DIR/$PORT.lock"; flock -n 9 || { echo 'Launcher already active on this port'; exit 1; }
[[ ! -e $STATE ]] || { echo "Existing job record; run ollama.stop-ssh.bat --port $PORT first"; exit 1; }
[[ -z $(ss -H -ltn "sport = :$PORT") ]] || { echo 'Local port occupied'; exit 1; }
SSH=(ssh -T -o BatchMode=yes -o ConnectTimeout=10 "$HOST")
CONSTRAINT="--constraint=gpu$GPU"; [[ $GPU != any ]] || CONSTRAINT='--constraint=gpu48|gpu96'
JOBID=$("${SSH[@]}" "sbatch --parsable --chdir=\$HOME --output=ollama-%j.out --error=ollama-%j.out --partition=compute --gres=gpu:1 '$CONSTRAINT' --mem=$MEM --cpus-per-task=$CPUS --time=$DURATION ~/ollama.slurm")
JOBID=${JOBID%%;*}; [[ $JOBID =~ ^[0-9]+$ ]] || { echo "Unexpected job ID: $JOBID"; exit 1; }
printf '%s\n' "$JOBID" > "$STATE"
echo "Job $JOBID submitted; local port $PORT. Stop with ollama.stop-ssh.bat --port $PORT"
# Stream the remote SLURM log while waiting for allocation and serving requests.
LOG_PID=""
RELAY=""
cleanup() {
    [[ -z $RELAY ]] || kill "$RELAY" 2>/dev/null || true
    [[ -z $LOG_PID ]] || kill "$LOG_PID" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
echo "Streaming SLURM output: ~/ollama-$JOBID.out"
"${SSH[@]}" "tail -n +1 -F ~/ollama-$JOBID.out" 9>&- </dev/null &
LOG_PID=$!
while :; do
 S=$("${SSH[@]}" "squeue -h -j $JOBID -o '%T'")
 case "$S" in RUNNING) break;; PENDING|CONFIGURING) echo "Job $JOBID: $S"; sleep 10;; *) echo "Job unavailable: $S"; exit 1;; esac
done
for ((i=0;i<30;i++)); do
 if timeout 20 "${SSH[@]}" "srun --jobid=$JOBID --overlap curl -fsS --max-time 5 http://127.0.0.1:11434/api/tags" >/dev/null; then break; fi
 if ((i==29)); then echo 'Ollama not ready; check logs and stop command'; exit 1; fi
 sleep 3
done
"${SSH[@]}" "srun --jobid=$JOBID --overlap sh -c 'command -v nc'" >/dev/null
# Keep the launcher lock until the relay exits; record relay PID for targeted stop.
socat -d -d "TCP-LISTEN:$PORT,bind=127.0.0.1,reuseaddr,fork" "EXEC:ssh -T -o BatchMode=yes -o ConnectTimeout=10 $HOST srun --jobid=$JOBID --overlap nc 127.0.0.1 11434" 9>&- &
RELAY=$!
printf '%s\n' "$RELAY" > "$DIR/$PORT.pid"
echo "API: http://127.0.0.1:$PORT (Ctrl+C stops relay and log viewer, not SLURM job)"
wait "$RELAY"
