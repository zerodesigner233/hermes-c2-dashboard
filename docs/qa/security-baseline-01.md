# 仓库安全基线（SEC-01）

- 扫描范围：git 跟踪文件 449 个
- 高危项：0　中危：0　低危：0
- 密钥模式命中：0　跟踪大文件（>1.5MB）：0　.env 入库：0

## 检查项

| 检查 | 结果 | 说明 |
|---|---|---|
| 密钥模式扫描（ghp_/sk-/AKIA/PRIVATE KEY/xox） | PASS | 命中 0 处 |
| .env 不入库 | PASS | .env.example 允许入库 |
| 跟踪大文件 | PASS | >1.5MB: 0 个 |
| LICENSE 文件 | PASS | 缺失: 无 |

## 发现

无

## 说明与后续

- 扫描只读取 git 跟踪的文本文件；未跟踪的本地数据（如回归产物 regression/out）不在范围内。
- 依赖漏洞扫描（pip-audit / cargo-audit）与第三方许可清单需联网安装工具，列入后续任务（REL-01 发布检查单里）。
- 本地开发口令 `hermes_dev_only`（docker-compose.yml）与提交身份 `hermes@local` 已加入允许名单，仅 dev 使用。
