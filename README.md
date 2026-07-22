# 硅基流动余额日报

通过网页 Cookie 抓取硅基流动账户余额，每天定时写入飞书多维表格。

## 功能

- Cookie 认证访问余额充值页 `/me/expensebill`
- 读取该网页实际使用的 `data.financialInfo.balance`，不调用已下线的公开余额 API
- 同时记录页面显示的“剩余可透支额度”，不再把旧 `totalBalance` 统计值误当余额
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
4. 创建定时任务：`task sf_balance_daily.py`
5. 定时规则：`0 9 * * *`（每天早上 9 点）

`CF_COOKIE` 推荐直接粘贴 Cookie 获取工具生成的 Netscape `cookies.txt`
完整内容；也可以填写浏览器请求头中的 `name=value; name2=value2`。为兼容旧部署，
脚本在未设置 `CF_COOKIE` 时也会读取 `COOKIE_STR`。Cookie 过期后需要重新登录获取。

首次部署后可在青龙中执行下面的命令，只验证 Cookie、网页抓取和余额解析，
不会写入历史记录或飞书：

```bash
task sf_balance_daily.py --check-web
```

## 浏览器扩展：从现有登录状态同步（推荐）

如果自动打开的独立登录窗口无法显示微信二维码，可使用 `browser-extension`。扩展直接读取
当前 Edge/Chrome 中已经登录的 SiliconFlow 会话，再通过青龙 OpenAPI 创建或更新
`CF_COOKIE`；它不会获取余额、执行定时任务或调用飞书。

1. 打开 Edge 的 `edge://extensions`（Chrome 使用 `chrome://extensions`），开启“开发人员模式”。
2. 选择“加载解压缩的扩展”，加载仓库中的 `browser-extension` 文件夹。
3. 保持 SiliconFlow 控制台处于登录状态，点击工具栏中的扩展。
4. 输入青龙地址、OpenAPI Client ID 和 Client Secret，点击“获取 Cookie 并同步”。

扩展只在本地保存 Client ID；Client Secret 仅保存在当前浏览器会话内，关闭浏览器后清除。
扩展固定权限仅覆盖 SiliconFlow 域名；同步时会单独申请访问你填写的青龙地址，不会预置
任何个人网络地址。

## 独立登录助手

仓库内的 `sf_ql_sync.py` 是独立的桌面端凭据同步工具，不替代青龙任务。它只负责：

1. 打开 Chrome、Edge 或 Playwright Chromium，让你登录硅基流动；
2. 获取浏览器登录凭据（Cookie）；
3. 获取青龙 OpenAPI Token，创建或更新青龙环境变量 `CF_COOKIE`。

余额抓取、历史记录和飞书写入仍由青龙里的 `sf_balance_daily.py` 定时完成。
同步工具不会读取余额或调用飞书，Cookie 只保存在内存中，不会写入本地文件。

1. 在青龙「系统设置 → 应用设置」创建应用，只授予 `envs` 权限，保存
   `Client ID` 和 `Client Secret`。
2. 在运行应用的电脑安装依赖：

   ```bash
   python -m pip install -r requirements-sync.txt
   ```

3. Windows 可双击 `run_cookie_sync.bat`，其他系统运行：

   ```bash
   python sf_ql_sync.py
   ```

运行时输入青龙地址，也可以通过 `--ql-url` 或 `QL_URL` 提供。仓库不包含任何预设的
个人网络地址或 OpenAPI 凭据。

应用会提示输入 Client ID 和 Client Secret。Secret 输入时不会回显，
也不会保存。也可以通过 `QL_URL`、`QL_CLIENT_ID`、`QL_CLIENT_SECRET` 环境变量提供。

仅测试浏览器登录和凭据获取、不写入青龙：

```bash
python sf_ql_sync.py --dry-run
```

如果青龙使用自签名 HTTPS 证书，可临时添加 `--insecure`；公网面板应使用有效的
HTTPS 证书，并限制 OpenAPI 应用仅拥有 `envs` 权限。

## 飞书多维表格字段

| 列名 | 类型 | 说明 |
|------|------|------|
| 日期 | 日期 | 脚本以东八区当天零点的毫秒时间戳写入 |
| 余额(¥) | 数字 | 余额充值页展示的真实余额 |
| 剩余可透支额度(¥) | 数字 | 余额右侧展示的剩余可透支额度 |
| 状态 | 文本 | 抓取和解析成功时写入 normal；失败时不写入记录 |
| 抓取时间 | 文本 | ISO 8601 |

## 安全说明

- 所有密钥通过环境变量传入，代码中零硬编码
- `.gitignore` 已排除 `.env`、`cookies.txt` 和余额历史文件
- 解析失败时不会将登录后的 HTML 内容写入青龙日志
