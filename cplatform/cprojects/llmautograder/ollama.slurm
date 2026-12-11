#!/bin/bash
#SBATCH --job-name=ollama
#SBATCH --partition=compute
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --output=ollama-%j.out
#SBATCH --error=ollama-%j.out

export PATH="$HOME/ollama/bin:$PATH"
export OLLAMA_MODELS="/scratch/$USER/ollama/models"
export OLLAMA_HOST="127.0.0.1:11434"
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_MAX_LOADED_MODELS=1
TEST_MODEL="llama3.2:3b"
TEST_TIMEOUT=120

section() { printf '\n================ %s ================\n' "$1"; }
section 'OLLAMA SERVER INFORMATION'
echo "Job ID          : $SLURM_JOB_ID"
echo "User            : $USER"
echo "Compute node    : $(hostname)"
echo "IP address      : $(hostname -I)"
echo "Start time      : $(date)"
echo "CPU cores       : $SLURM_CPUS_PER_TASK"
echo "Memory (MB)     : $SLURM_MEM_PER_NODE"
echo "Requested GPUs  : 1"
echo "Allocated GPUs  : ${SLURM_GPUS_ON_NODE:-Unknown}"
echo "SLURM GPU IDs   : ${SLURM_JOB_GPUS:-Not set}"
echo "CUDA device IDs : ${CUDA_VISIBLE_DEVICES:-Not set}"
echo "Model directory : $OLLAMA_MODELS"
echo "Server address  : $OLLAMA_HOST"
echo "Server port     : ${OLLAMA_HOST##*:}"

section 'GPU ALLOCATION AND VERIFICATION'
scontrol show job "$SLURM_JOB_ID"
if nvidia-smi; then
    echo '[PASS] NVIDIA driver and GPU accessible'
else
    echo '[FAIL] NVIDIA GPU inaccessible'; exit 1
fi
if [[ ${SLURM_GPUS_ON_NODE:-} == 1 ]]; then
    echo '[PASS] SLURM reports one allocated GPU'
fi
nvidia-smi -L
section 'GPU HARDWARE'
nvidia-smi --query-gpu=index,name,uuid,pci.bus_id --format=csv
section 'GPU COMPUTE SPECS'
nvidia-smi --query-gpu=index,compute_cap,driver_version,pstate --format=csv
section 'GPU MEMORY'
nvidia-smi --query-gpu=index,name,memory.total,memory.used,memory.free --format=csv
section 'GPU CLOCKS'
nvidia-smi --query-gpu=index,clocks.current.graphics,clocks.current.memory,clocks.max.graphics,clocks.max.memory --format=csv
section 'GPU PERFORMANCE'
nvidia-smi --query-gpu=index,utilization.gpu,utilization.memory,temperature.gpu,power.draw,power.limit --format=csv
section 'CPU INFORMATION'
lscpu
section 'NODE MEMORY INFORMATION'
free -h
section 'MODEL STORAGE'
du -sh "$OLLAMA_MODELS"
df -h "$OLLAMA_MODELS"
section 'OLLAMA CONFIGURATION'
printenv | grep '^OLLAMA_' | sort
section 'GPU ENVIRONMENT'
printenv | grep -E '^(CUDA_|GPU_|ROCR_|HIP_|GGML_)' | sort

section 'STARTING OLLAMA'
if curl -fsS --max-time 2 "http://$OLLAMA_HOST/api/version" >/dev/null 2>&1; then
    echo '[FAIL] An Ollama server already responds on this port'; exit 1
fi
ollama serve 2>&1 &
OLLAMA_PID=$!
trap 'kill "$OLLAMA_PID" 2>/dev/null || true; wait "$OLLAMA_PID" 2>/dev/null || true' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
READY=0
for i in {1..60}; do
    if ! kill -0 "$OLLAMA_PID" 2>/dev/null; then
        echo '[FAIL] Ollama server exited'; exit 1
    fi
    if curl -fsS --max-time 2 "http://$OLLAMA_HOST/api/tags" >/dev/null 2>&1; then
        READY=1; break
    fi
    sleep 1
done
if [[ $READY != 1 ]]; then
    echo '[FAIL] Ollama server failed to become ready'; exit 1
fi
section 'SERVER STATUS'
echo '[PASS] Ollama API is responding'
echo "Process ID   : $OLLAMA_PID"
echo "Server URL   : http://$OLLAMA_HOST"
echo "API endpoint : http://$OLLAMA_HOST/api/generate"
echo "Port         : ${OLLAMA_HOST##*:}"
ollama --version
curl -fsS "http://$OLLAMA_HOST/api/version"; echo
section 'LISTENING PORT'
ss -ltnp | grep ":${OLLAMA_HOST##*:}"
show_available_models() {
    section 'AVAILABLE OLLAMA MODELS'
    echo "Model directory: $OLLAMA_MODELS"
    local models
    if models=$(ollama list); then
        printf '%s\n' "$models"
        echo "Total available models: $(printf '%s\n' "$models" | awk 'NR > 1 && NF {n++} END {print n+0}')"
    else
        echo '[FAIL] Unable to list installed models'
    fi
    section 'MODEL API VERIFICATION'
    local tags
    if tags=$(curl -fsS --max-time 10 "http://$OLLAMA_HOST/api/tags"); then
        printf '%s\n' "$tags" | python3 -m json.tool
        printf '%s\n' "$tags" | python3 -c 'import json,sys; models=json.load(sys.stdin)["models"]; print("API model count:",len(models)); print("[PASS] Available models returned by API" if models else "[WARNING] No installed models returned")'
    else
        echo '[FAIL] Model API request failed'
    fi
}
show_available_models
section 'LOADED MODELS BEFORE TEST'
ollama ps

section 'OLLAMA INFERENCE SMOKE TEST'
echo "Test model: $TEST_MODEL"
echo 'Prompt: What is 2 + 2? Reply with only the number.'
echo 'Expected answer: 4'
nvidia-smi --query-gpu=index,name,memory.used,memory.free,utilization.gpu --format=csv
TEST_START=$(date +%s)
if TEST_RESPONSE=$(curl -fsS --max-time "$TEST_TIMEOUT" "http://$OLLAMA_HOST/api/generate" -H 'Content-Type: application/json' -d "{\"model\":\"$TEST_MODEL\",\"prompt\":\"What is 2 + 2? Reply with only the number.\",\"stream\":false,\"keep_alive\":\"5m\",\"options\":{\"temperature\":0,\"num_ctx\":2048,\"num_predict\":16}}"); then
    printf '%s\n' "$TEST_RESPONSE" | python3 -m json.tool
    if printf '%s\n' "$TEST_RESPONSE" | python3 -c '
import json, sys
x = json.load(sys.stdin)
r = x.get("response", "").strip()
print("Response:", r)
print("Completed:", x.get("done"))
print("Generated tokens:", x.get("eval_count", 0))
for key in ("load_duration", "total_duration"):
    print(key + " (seconds):", round(x.get(key, 0)/1e9, 3))
if x.get("eval_duration", 0) > 0:
    print("Tokens/sec:", round(x.get("eval_count", 0)*1e9/x["eval_duration"], 2))
if not x.get("done") or not r:
    sys.exit(1)
print("[PASS] Model generated a response")
if r.rstrip(".") != "4":
    print("[FAIL] Unexpected answer"); sys.exit(1)
print("[PASS] Correct answer")
'; then
        echo '[PASS] Inference smoke test completed'
    else
        echo '[FAIL] Response validation failed'
    fi
else
    echo '[FAIL] Inference request failed'
fi
echo "Wall time: $(($(date +%s)-TEST_START)) seconds"
section 'POST-INFERENCE GPU VERIFICATION'
nvidia-smi
nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv
MODEL_STATUS=$(ollama ps)
printf '%s\n' "$MODEL_STATUS"
if printf '%s\n' "$MODEL_STATUS" | grep -F "$TEST_MODEL" | grep -q '100% GPU'; then
    echo '[PASS] Test model reports 100% GPU placement'
elif printf '%s\n' "$MODEL_STATUS" | grep -F "$TEST_MODEL" | grep -q GPU; then
    echo '[WARNING] Test model reports partial GPU placement'
else
    echo '[WARNING] GPU placement not confirmed'
fi
section 'TEST MODEL CLEANUP'
ollama stop "$TEST_MODEL" || echo '[WARNING] Test model stop failed'
ollama ps
nvidia-smi --query-gpu=index,name,memory.used,memory.free --format=csv
section 'FINAL MODEL INVENTORY AFTER TEST CLEANUP'
show_available_models
section 'SSH TUNNEL'
echo "ssh -N -L 11434:127.0.0.1:11434 -J bc_cs_cluster_head2 $USER@$(hostname)"
echo 'Test locally: curl http://localhost:11434/api/tags'
section 'MONITORING COMMANDS'
echo 'watch -n 1 nvidia-smi'
echo "watch -n 2 $HOME/ollama/bin/ollama ps"
echo "squeue -j $SLURM_JOB_ID"
echo "scancel $SLURM_JOB_ID"
section 'LIVE SERVER LOGS'
echo "Ollama startup checks finished at $(date); server remains running."
wait "$OLLAMA_PID"
