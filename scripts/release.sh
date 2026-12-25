#!/bin/bash
# Publish from a reviewed, clean checkout after the matching CI run succeeds.
set -euo pipefail
cd "$(dirname "$0")/.."
repo=drozdo81-dev/antec-flux-temp
version=$(awk '/^Version:/ {print $2}' packaging/control)
tag=v${version%-*}
[[ $# == 1 && $1 == "$tag" ]] || { echo "Usage: $0 $tag" >&2; exit 2; }
[[ -z $(git status --porcelain) ]]
sha=$(git rev-parse HEAD)
[[ $(gh api "repos/$repo/commits/main" --jq .sha) == "$sha" ]]
[[ $(gh run list -R "$repo" --commit "$sha" --branch main --event push --workflow test.yml --limit 1 --json conclusion --jq '.[0].conclusion') == success ]]
if git ls-remote --exit-code --tags "https://github.com/$repo.git" "refs/tags/$tag" >/dev/null; then
    echo "$tag already exists" >&2
    exit 1
else
    rc=$?
    [[ $rc == 2 ]] || exit "$rc"
fi
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
git archive HEAD | tar -x -C "$tmp"
cd "$tmp"
awk -v v="${tag#v}" '/^## / {if (show) exit; show=($2==v); next} show {print}' CHANGELOG.md > notes
test -s notes
python3 -B -m unittest discover -s tests
./build.sh
./tests/package-lifecycle.sh dist/*.deb
(cd dist && sha256sum -c SHA256SUMS)
# Require the independently tested local build to be byte-identical.
cmp dist/SHA256SUMS "${TESTED_SUMS:-$OLDPWD/dist/SHA256SUMS}"
gh release create "$tag" -R "$repo" --target "$sha" --title "Antec FLUX Temp ${tag#v}" --notes-file notes dist/*.deb dist/SHA256SUMS
