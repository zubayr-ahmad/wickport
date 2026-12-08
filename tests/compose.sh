#!/usr/bin/env bash
# Run against a fresh Compose project with curl and jq installed.
set -euo pipefail

base_url="http://127.0.0.1:${GATEWAY_PORT:-8000}"
model=smollm2:135m-instruct-q4_K_M
docker compose up --build --wait --wait-timeout 120
docker compose exec -T ollama ollama pull "$model"
docker compose exec -T gateway wickport-admin model-set "$model"

user_id=$(docker compose exec -T gateway wickport-admin user-add "Smoke test" | jq -er .user_id)
key=$(docker compose exec -T gateway wickport-admin key-create "$user_id" "Inference" --rpm 1)
api_key=$(jq -er .api_key <<<"$key")
key_id=$(jq -er .key_id <<<"$key")
auth="Authorization: Bearer $api_key"

[[ $(curl --silent --show-error -o /dev/null -w '%{http_code}' "$base_url/api/tags") == 401 ]]
payload=$(jq -n --arg model "$model" '{model: $model, messages: [{role: "user", content: "Say hello"}], stream: true, options: {num_predict: 16}}')
counts=$(curl --fail --silent --show-error --no-buffer --max-time 120 \
    -H "$auth" -H 'Content-Type: application/json' --data "$payload" "$base_url/api/chat" \
    | jq -ecs 'last | select(.done and .prompt_eval_count > 0 and .eval_count > 0)')

blocked_key=$(docker compose exec -T gateway wickport-admin key-create "$user_id" "No output" --output-budget 0 | jq -er .api_key)
[[ $(curl --silent --show-error -o /dev/null -w '%{http_code}' \
    -H "Authorization: Bearer $blocked_key" -H 'Content-Type: application/json' \
    --data "$payload" "$base_url/api/chat") == 429 ]]

docker compose down
docker compose up --wait --wait-timeout 120
curl --fail --silent --show-error -H "$auth" "$base_url/api/tags" \
    | jq -e --arg model "$model" '.models | any(.name == $model)' >/dev/null
docker compose exec -T gateway wickport-admin usage --all-time --key-id "$key_id" \
    | jq -e --argjson counts "$counts" 'any(.status == "completed"
      and .input_tokens == $counts.prompt_eval_count and .output_tokens == $counts.eval_count)' >/dev/null
docker compose exec -T ollama ollama list | awk -v model="$model" '$1 == model {found=1} END {exit !found}'

echo 'Compose authentication, streaming, quota enforcement, usage, and persistent volumes passed.'
