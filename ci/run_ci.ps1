# 铜证 CopperProof CI（Windows PowerShell）
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "==> [1/3] 单元与端到端测试"
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "==> [2/3] 生成演示案例"
python -m copperproof demo --out cases
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "==> [3/3] 全案例回归（断言预期判定）"
$fail = 0
$cases = @(
  @("golden", 0),
  @("case1_open", 1),
  @("case2_short", 1),
  @("case3_rotation", 1),
  @("case4_creepage", 1)
)
foreach ($c in $cases) {
  python -m copperproof check "cases/$($c[0])" --out "cases/$($c[0])/report"
  $code = $LASTEXITCODE
  if ($code -ne $c[1]) {
    Write-Host "  !! $($c[0]) 预期退出码 $($c[1])，实际 $code"
    $fail = 1
  } else {
    Write-Host "  ok $($c[0]) -> exit $code（符合预期）"
  }
}
if ($fail -ne 0) { Write-Host "CI FAILED"; exit 1 }
Write-Host "CI PASSED"
