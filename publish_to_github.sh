#!/usr/bin/env bash
# Публикация PR в https://github.com/snitivan/btc_pool_monitor_ha (ветка pr/hacs-ready -> main)
# Использование: export GITHUB_TOKEN=<PAT со scope repo>, затем ./publish_to_github.sh
set -euo pipefail
REPO="snitivan/btc_pool_monitor_ha"
BRANCH="pr/hacs-ready"
API="https://api.github.com/repos/$REPO"
AUTH=(-H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github+json")
put_file() { # $1=path, $2=base64content
  local p="$1" b64="$2" sha body
  sha=$(curl -sf "${AUTH[@]}" "$API/contents/$p?ref=$BRANCH" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("sha",""))' 2>/dev/null || true)
  body=$(python3 -c "import json,sys;b={'message':'Update '+sys.argv[1] if sys.argv[3] else 'Add '+sys.argv[1],'content':sys.argv[2],'branch':'$BRANCH'};sys.argv[3] and b.update(sha=sys.argv[3]);print(json.dumps(b))" "$p" "$b64" "${sha:-}")
  curl -sf -X PUT "${AUTH[@]}" -H "Content-Type: application/json" "$API/contents/$p" -d "$body" >/dev/null && echo "ok  $p"
}
del_file() { # $1=path
  local p="$1" sha
  sha=$(curl -sf "${AUTH[@]}" "$API/contents/$p?ref=$BRANCH" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("sha",""))' 2>/dev/null || true)
  if [ -n "${sha:-}" ]; then
    curl -sf -X DELETE "${AUTH[@]}" -H "Content-Type: application/json" "$API/contents/$p" \
      -d "$(python3 -c "import json,sys;print(json.dumps({'message':'Remove legacy root-layout file: '+sys.argv[1],'branch':'$BRANCH','sha':sys.argv[2]}))" "$p" "$sha")" >/dev/null && echo "del $p"
  else echo "-- skip (не найден): $p"; fi
}


# --- Создать ветку pr/hacs-ready из HEAD main (идемпотентно) ---
echo "== Подготовка ветки $BRANCH от main =="
SHA=$(curl -sf "${AUTH[@]}" "https://api.github.com/repos/$REPO/git/ref/heads/main" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["object"]["sha"])')
EXIST=$(curl -s "${AUTH[@]}" "https://api.github.com/repos/$REPO/git/ref/heads/$BRANCH" \
  | python3 -c 'import sys,json
try: print(json.load(sys.stdin)["object"]["sha"])
except Exception: print("")')
if [ -z "$EXIST" ]; then
  curl -sf -X POST "${AUTH[@]}" -H "Content-Type: application/json" "https://api.github.com/repos/$REPO/git/refs" \
    -d "{\"ref\":\"refs/heads/$BRANCH\",\"sha\":\"$SHA\"}" >/dev/null && echo "created $BRANCH @ $SHA"
else
  echo "ветка уже существует ($EXIST) — пропускаем"
fi

# --- Payload-driven публикация: gh_payload.json {files:[{path,content_b64}], delete:[paths]} ---
PAYLOAD="${PAYLOAD:-gh_payload.json}"
[ -f "$PAYLOAD" ] || { echo "Нет $PAYLOAD (рядом со скриптом)"; exit 1; }

echo "== Upsert финальных файлов из payload =="
python3 -c "import json;d=json.load(open('$PAYLOAD'));[print(o['path'],o['content_b64']) for o in d['files']]" | \
while read -r p b64; do put_file "$p" "$b64" || echo "FAIL $p"; done

echo "== Удаление мусора прошлых публикаций из main =="
python3 -c "import json;[print(p) for p in json.load(open('$PAYLOAD'))['delete']]" | \
while read -r p; do del_file "$p" || echo "FAIL del $p"; done

echo "=== Ветка $BRANCH готова, создаём PR ==="
python3 - <<'PYEOF' > /tmp/pr_body.json
import json
d = json.load(open("pr_publish_final.json"))
print(json.dumps({"title": d["title"], "head": d["branch"], "base": d["base"], "body": d["body"]}))
PYEOF
curl -sf -X POST "${AUTH[@]}" -H "Content-Type: application/json" "$API/pulls" -d @/tmp/pr_body.json \
  | python3 -c 'import sys,json;print("PR создан:", json.load(sys.stdin)["html_url"])'
