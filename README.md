# 硅基流动余额日报

通过网页 Cookie 抓取硅基流动账户余额，每天定时写入飞书多维表格。

## 功能

- Cookie 认证抓取 cloud.siliconflow.cn 余额
- 三层解析兜底（subjectInfo JSON / SSR 状态 / 独立字段正则）
- 本地历史记录（最多 90 天，同一天幂等覆盖）
- 飞书多维表格自动写入
- 青龙定时任务兼容（零浏览器依赖）

## 环境变量

| 变量名 | 必填 | 说明 |
|--------|:----:|------|
| `CF_COOKIE` | 是 | 硅基流动登录 Cookie |
| `FEISHU_APP_ID` | 是 | 飞书自建应用 App ID |
| `FEISHU_APP_SECRET` | 是 | 飞书自建应用 App Secret |
| `FEISHU_BITABLE_APP_TOKEN` | 是 | 飞书多维表格 Token |
| `FEISHU_BITABLE_TABLE_ID` | 是 | 飞书多维表格 ID |

## 青龙部署

1. 将所有 `.py` 文件上传至青龙 `/ql/data/scripts/`
2. 在面板「环境变量」中添加上述 5 个变量
3. 创建定时任务：`python3 /ql/data/scripts/sf_balance_daily.py`
4. 定时规则：`0 9 * * *`（每天早上 9 点）

## 飞书多维表格字段

| 列名 | 类型 | 说明 |
|------|------|------|
| 日期 | 日期 | YYYY-MM-DD |
| 总余额(¥) | 数字 | 当前可用总余额 |
| 充值余额(¥) | 数字 | 充值部分 |
| 赠送余额(¥) | 数字 | 赠送部分 |
| 状态 | 文本 | normal / abnormal |
| 抓取时间 | 文本 | ISO 8601 |

## 安全说明

- 所有密钥通过环境变量传入，代码中零硬编码
- `.gitignore` 已排除 `.env`、`cookies.txt`、`*.history.json`
