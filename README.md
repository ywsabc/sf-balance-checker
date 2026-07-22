# 硅基流动余额日报

通过网页 Cookie 抓取硅基流动账户余额，每天定时写入飞书多维表格。

## 功能

- Cookie 认证抓取 cloud.siliconflow.cn 余额
- 两层解析兜底（subjectInfo JSON / 独立字段正则）
- 本地历史记录（最多 90 天，同一天幂等覆盖）
- 飞书多维表格自动写入（同一天存在记录时更新，避免重复）
- 青龙定时任务兼容（零浏览器依赖）

## 环境变量

| 变量名 | 必填 | 说明 |
|--------|:----:|------|
| `CF_COOKIE` | 是 | 硅基流动登录 Cookie，支持普通请求头或 Netscape `cookies.txt` 内容 |
| `FEISHU_APP_ID` | 是 | 飞书自建应用 App ID |
| `FEISHU_APP_SECRET` | 是 | 飞书自建应用 App Secret |
| `FEISHU_BITABLE_APP_TOKEN` | 是 | 飞书多维表格 Token |
| `FEISHU_BITABLE_TABLE_ID` | 是 | 飞书多维表格 ID |

## 青龙部署

1. 在青龙「依赖管理」的 Python3 依赖中确认已安装 `requests`
2. 将项目根目录的两个 `.py` 文件上传至青龙 `/ql/data/scripts/`
3. 在面板「环境变量」中添加上述 5 个变量
4. 创建定时任务：`python3 /ql/data/scripts/sf_balance_daily.py`
5. 定时规则：`0 9 * * *`（每天早上 9 点）

`CF_COOKIE` 推荐直接粘贴 Cookie 获取工具生成的 Netscape `cookies.txt`
完整内容；也可以填写浏览器请求头中的 `name=value; name2=value2`。为兼容旧部署，
脚本在未设置 `CF_COOKIE` 时也会读取 `COOKIE_STR`。Cookie 过期后需要重新登录获取。

首次部署后可在青龙中执行下面的命令，只验证 Cookie、网页抓取和余额解析，
不会写入历史记录或飞书：

```bash
python3 /ql/data/scripts/sf_balance_daily.py --check-web
```

## 飞书多维表格字段

| 列名 | 类型 | 说明 |
|------|------|------|
| 日期 | 日期 | 脚本以东八区当天零点的毫秒时间戳写入 |
| 总余额(¥) | 数字 | 当前可用总余额 |
| 充值余额(¥) | 数字 | 充值部分 |
| 赠送余额(¥) | 数字 | 赠送部分 |
| 状态 | 文本 | 抓取和解析成功时写入 normal；失败时不写入记录 |
| 抓取时间 | 文本 | ISO 8601 |

## 安全说明

- 所有密钥通过环境变量传入，代码中零硬编码
- `.gitignore` 已排除 `.env`、`cookies.txt` 和余额历史文件
- 解析失败时不会将登录后的 HTML 内容写入青龙日志
