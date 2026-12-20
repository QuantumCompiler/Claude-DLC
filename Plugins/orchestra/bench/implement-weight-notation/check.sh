#!/bin/bash
# Acceptance check for bench task implement-weight-notation: the short-weight-notation check (same hidden test, same file rule).
exec "$(cd "$(dirname "$0")" && pwd)/../short-weight-notation/check.sh"
