#!/usr/bin/env bash
set -eux

# Ensure that there are no uncommitted changes
# which would mess up using the git tag as a version
[ -z "$(git status --porcelain)" ]

if [ -z "${1+x}" ]
then
    set +x
    echo Provide a version argument
    echo "${0} <major>.<minor>.<patch>"
    exit 1
else
    if [[ ${1} =~ ^([0-9]+)(\.[0-9]+)?(\.[0-9]+)?$ ]]; then
        :
    else
        echo "Not a valid release tag."
        exit 1
    fi
fi

export TAG="v${1}"
git tag "${TAG}"
git push origin master "${TAG}"
rm -rf ./build ./dist
python -m build --sdist --wheel .
# Store the token with: keyring set https://upload.pypi.org/legacy/ __token__
# Let Twine query the keyring directly instead of using a password from shell configuration.
env -u TWINE_PASSWORD twine upload \
    --config-file /dev/null \
    --repository-url https://upload.pypi.org/legacy/ \
    --username __token__ \
    --non-interactive \
    ./dist/*.whl dist/*.tar.gz
