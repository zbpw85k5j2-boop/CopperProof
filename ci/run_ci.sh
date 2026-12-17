#!/usr/bin/env bash
# 铜证 CopperProof CI：单元/端到端测试 + 全案例回归 + 预期退出码断言。
set -euo pipefail
cd "$(dirname "$0")/.."

PY="$(command -v python || command -v python3 || command -v py || true)"
if [ -z "$PY" ]; then
  echo "未找到 python，请先安装 Python 3.10+ 并加入 PATH"
  exit 2
fi

echo "==> [1/3] 单元与端到端测试"
"$PY" -m unittest discover -s tests -v

echo "==> [2/3] 生成演示案例"
"$PY" -m copperproof demo --out cases

echo "==> [3/3] 全案例回归（断言预期判定）"
fail=0
check() {  # $1=案例 $2=预期退出码
  set +e
  "$PY" -m copperproof check "cases/$1" --out "cases/$1/report"
  code=$?
  set -e
  if [ "$code" -ne "$2" ]; then
    echo "  !! $1 预期退出码 $2，实际 $code"
    fail=1
  else
    echo "  ok $1 -> exit $code（符合预期）"
  fi
}
check golden 0
check case1_open 1
check case2_short 1
check case3_rotation 1
check case4_creepage 1

if [ "$fail" -ne 0 ]; then
  echo "CI FAILED"
  exit 1
fi
echo "CI PASSED"
