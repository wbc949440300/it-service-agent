# IT 工单 Agent 一键启动演示脚本
# 用法:在项目根目录运行  .\start-demo.ps1

$ProjectRoot = "C:\Users\wbc94\Desktop\projects\it-service-agent"
Set-Location $ProjectRoot

Write-Host "正在启动 IT 工单 Agent 演示环境..." -ForegroundColor Cyan

docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up -d

Write-Host "等待服务就绪..." -ForegroundColor Yellow
Start-Sleep -Seconds 8

try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 30
    Write-Host "健康检查通过: status=$($health.status) database=$($health.database)" -ForegroundColor Green
} catch {
    Write-Host "健康检查暂时未通过,请稍等几秒后手动刷新下面的地址" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "========== 演示地址 ==========" -ForegroundColor Cyan
Write-Host "工单工作台:  http://127.0.0.1:8000/app/" -ForegroundColor White
Write-Host "API 文档:     http://127.0.0.1:8000/docs" -ForegroundColor White
Write-Host "健康检查:     http://127.0.0.1:8000/health" -ForegroundColor White
Write-Host "Prometheus:   http://127.0.0.1:9090" -ForegroundColor White
Write-Host "===============================" -ForegroundColor Cyan
Write-Host ""
Write-Host "提示:审批人账号需要先创建,命令见《项目演示流程.md》第 4 步" -ForegroundColor Yellow
