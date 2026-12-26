#!/usr/bin/env bash
# Puts the project on GitHub and Vercel. Run it in Git Bash from this folder:  bash deploy.sh
# Sign in as Aoon when the browser opens. Nothing is uploaded before you confirm.
set -euo pipefail
cd "$(dirname "$0")"
NAME="$(basename "$PWD")"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Please install $2 first: $3"; exit 1; }; }
need git "Git" "https://git-scm.com/downloads"
need gh "GitHub CLI" "https://cli.github.com"
need npx "Node.js" "https://nodejs.org"

echo "Step 1 of 3: GitHub sign in"
gh auth status >/dev/null 2>&1 || gh auth login --web --git-protocol https
OWNER="$(gh api user --jq .login)"
echo "This creates the PUBLIC repo github.com/$OWNER/$NAME and publishes the app on Vercel."
read -r -p "Continue as $OWNER? Type yes: " ANSWER
[ "$ANSWER" = "yes" ] || { echo "Stopped. To change account run: gh auth login"; exit 1; }

echo "Step 2 of 3: GitHub upload"
[ -d .git ] || git init -b main
git config user.name >/dev/null || git config user.name "$OWNER"
git config user.email >/dev/null || git config user.email "$OWNER@users.noreply.github.com"
echo "Commits will show as: $(git config user.name) <$(git config user.email)>"
git add -A
git diff --cached --quiet || git commit -m "Weather aware truck routing with React and Django"
if git remote get-url origin >/dev/null 2>&1; then
  git push -u origin main
else
  gh repo create "$NAME" --public --source . --push
fi

echo "Step 3 of 3: Vercel"
npx --yes vercel@latest login
npx --yes vercel@latest deploy --prod
echo
echo "Done. Repo: https://github.com/$OWNER/$NAME"
echo "Open the Vercel address above, then add /api/health/services to it to check every service."
