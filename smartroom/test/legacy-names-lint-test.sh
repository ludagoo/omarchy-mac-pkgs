#!/bin/bash
# The rename lint passes this tree (legacy-aliases.txt) and catches a stray pre-rename name.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
python3 "$here/legacy_names_lint.py"
python3 "$here/legacy_names_lint.py" --self-test
echo "ok - legacy names lint"
