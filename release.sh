#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <version>"
  exit 1
fi

VERSION="$1"

: "${GH_AUTH_TOKEN:?GH_AUTH_TOKEN must be set}"
: "${TWINE_PASSWORD:?TWINE_PASSWORD must be set}"

if [[ -z "${TWINE_USERNAME:-}" ]]; then
  export TWINE_USERNAME="__token__"
fi

export GH_TOKEN="$GH_AUTH_TOKEN"
export GITHUB_TOKEN="$GH_AUTH_TOKEN"

if ! git rev-parse "$VERSION" >/dev/null 2>&1; then
  echo "Tag not found: $VERSION"
  exit 1
fi

TAG_SHA=$(git rev-parse "$VERSION")
HEAD_SHA=$(git rev-parse HEAD)
if [[ "$TAG_SHA" != "$HEAD_SHA" ]]; then
  if [[ -z "${RELEASE_ALLOW_TAG_MISMATCH:-}" ]]; then
    echo "Warning: tag $VERSION does not point at HEAD"
  fi
fi

rm -rf dist build
python3 -m build

NOTES_FILE=$(mktemp)
VERSION="$VERSION" python3 - <<'PY' > "$NOTES_FILE"
import os
import pathlib

version = os.environ["VERSION"]
history = pathlib.Path("docs/HISTORY.txt").read_text(encoding="utf-8").splitlines()

start = None
for i, line in enumerate(history):
    if line.startswith(version + " "):
        start = i
        break

if start is None:
    print(f"Release {version}")
    raise SystemExit(0)

notes = [f"Release {version}", ""]
for line in history[start + 2 :]:
    if line and line[0].isdigit() and " - " in line:
        break
    notes.append(line)

print("\n".join(notes).strip() + "\n")
PY

echo "To do the release run ..."
echo "gh auth login"
echo "gh release create $VERSION --title $VERSION --notes-file $NOTES_FILE"

echo "python3 -m twine upload dist/*"
exit

# Can be a hassle to get script to authenticate to github - so do manually as detailed above
if gh release view "$VERSION" >/dev/null 2>&1; then
  echo "GitHub release $VERSION already exists"
else
  gh release create "$VERSION" --title "$VERSION" --notes-file "$NOTES_FILE"
fi

python3 -m twine upload dist/*

rm -f "$NOTES_FILE"
