#!/usr/bin/env bash
set -uo pipefail

LOG_DIR="${LOG_DIR:-/logs/verifier}"
mkdir -p "$LOG_DIR"

TESTS_DIR="${TESTS_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
APP_DIR="${APP_DIR:-/app}"
PYTEST_BIN="${PYTEST_BIN:-pytest}"

cd "$APP_DIR"
export PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}"

set +e
"$PYTEST_BIN" -q "$TESTS_DIR/test_asgi_streaming.py"
NEW_TESTS_RC=$?

"$PYTEST_BIN" -q -m "not network" tests/
REGRESSION_RC=$?
set -e

if [ "$NEW_TESTS_RC" -eq 0 ] && [ "$REGRESSION_RC" -eq 0 ]; then
    REWARD=1
else
    REWARD=0
fi

printf '%s\n' "$REWARD" > "$LOG_DIR/reward.txt"
cat > "$LOG_DIR/reward.json" <<EOF
{
  "reward": $REWARD,
  "new_tests_rc": $NEW_TESTS_RC,
  "regression_tests_rc": $REGRESSION_RC
}
EOF

echo "Verifier finished: reward=$REWARD (new_tests_rc=$NEW_TESTS_RC, regression_tests_rc=$REGRESSION_RC)"
exit 0
