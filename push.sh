#!/bin/bash
# ينشر الريبو على GitHub بعد ما يبقى فيه توكن في /tmp/ghtoken
set -euo pipefail
TOKEN="$(cat /tmp/ghtoken)"
OWNER="ahlawy7272-crypto"
REPO="moo-bot"
export GH_TOKEN="$TOKEN"
export GH_PROMPT_DISABLED=1

cd /tmp/moo-bot
echo "== create repo =="
code=$(curl -sS -o /tmp/repo_create.json -w '%{http_code}' -X POST \
  -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json" \
  https://api.github.com/user/repos \
  -d "{\"name\":\"$REPO\",\"description\":\"MoO - Telegram study materials bot\",\"private\":false,\"has_issues\":true,\"has_wiki\":false}")
echo "http $code"
python3 -c "
import json;d=json.load(open('/tmp/repo_create.json'))
print('repo:',d.get('full_name'),d.get('html_url'),'private=',d.get('private'),d.get('message',''))
"
echo "== push =="
git push -q "https://x-access-token:$TOKEN@github.com/$OWNER/$REPO.git" main:main
echo "pushed $(git rev-parse --short HEAD)"
echo "== secret =="
gh secret set TELEGRAM_BOT_TOKEN --repo "$OWNER/$REPO" --body "$(cat /home/sandbox/.vault/moo-988ef5/password)"
gh secret list --repo "$OWNER/$REPO"
echo "== dispatch =="
gh workflow run bot.yml --repo "$OWNER/$REPO" --ref main
sleep 15
gh run list --repo "$OWNER/$REPO" --limit 3
