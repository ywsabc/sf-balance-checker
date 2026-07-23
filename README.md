# 硅基流动真实余额检查：青龙小白教程

这个项目只做两件事：

1. 浏览器扩展负责把你已经登录的 SiliconFlow Cookie 同步到青龙。
2. 青龙脚本每天读取余额充值页，抓取网页上真正显示的余额。

它不使用已经下线的公开余额 API，也不会再把旧的 `totalBalance` 统计值当成余额。

如果网页显示：

```text
余额 ¥1.2345（剩余可透支额度 ¥0.0000）
```

那么青龙日志也应该显示：

```text
余额: 1.2345
剩余可透支额度: 0.0000
```

## 现在最省事的用法

整个流程只需要做一次：

1. 在浏览器登录 SiliconFlow，用扩展把 Cookie 同步到青龙。
2. 在青龙运行本仓库的拉库命令。
3. 青龙自动创建名为 `硅基流动余额日报` 的定时任务。
4. 手动运行任务测试一次，以后每天早上 8 点自动执行。

自动创建出来的命令是：

```text
task ywsabc_sf-balance-checker/sf_balance_daily.py
```

注意：“自动创建任务”不等于“拉库后马上执行余额检查”。拉库结束后，任务会出现在青龙“定时任务”页面；它会等到每天早上 8 点执行，也可以由你点击“运行”立即测试。

## 先看懂：哪个程序负责什么

很多人容易把浏览器扩展和青龙脚本搞混，记住下面这句话就行：

- 浏览器扩展只负责“拿 Cookie，送到青龙”。
- 青龙脚本才负责“定时查余额”。

扩展同步完成后可以关闭浏览器，青龙会按定时任务继续运行。Cookie 失效后，再打开浏览器扩展同步一次即可。

## 开始前需要准备什么

你需要准备：

- 一台已经安装并运行青龙的设备。
- 一台能打开青龙网页的电脑。
- Edge 或 Chrome 浏览器。
- 已经能正常登录的 [SiliconFlow 控制台](https://cloud.siliconflow.cn/)。

本项目已在青龙 v2.21 上验证。

只检查余额时不需要配置飞书。飞书是可选功能，放在教程后面。

---

## 第一步：下载浏览器扩展

打开下面的发布页面：

- [GitHub Release v1.1.0](https://github.com/ywsabc/sf-balance-checker/releases/tag/v1.1.0)
- [直接下载扩展 ZIP](https://github.com/ywsabc/sf-balance-checker/releases/download/v1.1.0/sf-ql-cookie-sync-extension-1.1.0.zip)

下载的文件名是：

```text
sf-ql-cookie-sync-extension-1.1.0.zip
```

下载后先解压。解压出来的文件夹里应该能看到：

```text
manifest.json
popup.html
popup.js
popup.css
core.js
```

注意：浏览器加载的是“解压后的文件夹”，不是 ZIP 压缩包。

安装包 SHA256：

```text
41C727D6C985032CE190F87E6357C22CE3226ADF144C9CB1AB6CD783014EA5D6
```

## 第二步：把扩展安装到 Edge 或 Chrome

### Edge

1. 在地址栏输入 `edge://extensions` 并回车。
2. 打开页面左侧或右上角的“开发人员模式”。
3. 点击“加载解压缩的扩展”。
4. 选择刚才解压出来、里面有 `manifest.json` 的文件夹。

### Chrome

1. 在地址栏输入 `chrome://extensions` 并回车。
2. 打开右上角的“开发者模式”。
3. 点击“加载已解压的扩展程序”。
4. 选择刚才解压出来、里面有 `manifest.json` 的文件夹。

安装成功后，浏览器扩展列表里会出现：

```text
SiliconFlow Cookie 同步到青龙
```

建议点浏览器右上角的“扩展”图标，把它固定到工具栏，之后会更好找。

## 第三步：在青龙创建一个 OpenAPI 应用

扩展需要通过青龙 OpenAPI 写入一个环境变量。不要给它管理员权限，只给环境变量权限即可。

操作位置：

```text
青龙面板 → 系统设置 → 应用设置
```

具体操作：

1. 点击“创建应用”或“添加应用”。
2. 应用名称可以填写 `SiliconFlow Cookie 同步`。
3. 权限只选择 `envs`，也就是环境变量权限。
4. 保存后，青龙会显示 `Client ID` 和 `Client Secret`。
5. 把这两个值临时复制到安全的位置，下一步要填进扩展。

注意：

- `Client Secret` 相当于密码，不要截图发给别人。
- 不要把它写进脚本、README、定时任务命令或公开聊天记录。
- 扩展不会把 Client Secret 写入 GitHub。

## 第四步：用扩展把 SiliconFlow Cookie 同步到青龙

先在普通浏览器标签页打开：

[https://cloud.siliconflow.cn/me/expensebill](https://cloud.siliconflow.cn/me/expensebill)

确认两件事：

1. 你已经登录，不是登录页面。
2. 页面能看到“余额”卡片和具体金额。

然后点击浏览器工具栏中的 `SiliconFlow Cookie 同步到青龙` 扩展。

扩展里填写：

| 输入框 | 填什么 |
|---|---|
| 青龙地址 | 你平时打开青龙面板使用的完整地址 |
| Client ID | 第三步创建应用后得到的 Client ID |
| Client Secret | 第三步创建应用后得到的 Client Secret |

青龙地址示例：

```text
http://qinglong.local:5700
```

如果你使用局域网 IP，就填写类似：

```text
http://192.168.x.x:5700
```

请替换成你自己的真实地址。不要照抄示例中的 `x`。

填写完成后：

1. 点击“获取 Cookie 并同步”。
2. 浏览器可能询问是否允许扩展访问这个青龙地址，选择允许。
3. 等待提示：`成功：CF_COOKIE 已创建并验证` 或 `已更新并验证`。

然后去青龙检查：

```text
青龙面板 → 环境变量
```

应该能看到名为 `CF_COOKIE` 的环境变量，而且状态是启用。

扩展只负责同步 Cookie，不负责查余额。看到 `CF_COOKIE` 以后，还要继续拉取青龙脚本。

## 第五步：在青龙安装 Python 依赖

操作位置：

```text
青龙面板 → 依赖管理
```

具体操作：

1. 点击“创建依赖”。
2. 依赖类型选择 `Python3`。
3. 名称填写 `requests`。
4. 保存并等待安装完成。

看到安装成功即可。青龙查余额不需要安装 Playwright，也不需要在青龙里启动浏览器。

## 第六步：让青龙拉取 GitHub 仓库

推荐使用青龙的“订阅管理”，以后更新脚本只要运行订阅，不用重新上传文件。

操作位置：

```text
青龙面板 → 订阅管理 → 创建订阅
```

最简单的方法，是把下面整条命令复制到创建订阅窗口的“名称”输入框。新版青龙会自动识别并填写其他字段：

```bash
ql repo https://github.com/ywsabc/sf-balance-checker.git "sf_balance_daily" "" "feishu_push" "" "py"
```

如果你的青龙没有自动填写，就手动填：

| 青龙订阅字段 | 填写内容 |
|---|---|
| 名称 | `硅基流动余额脚本` |
| 类型 | 公开仓库 |
| 仓库地址 | `https://github.com/ywsabc/sf-balance-checker.git` |
| 分支 | 留空 |
| 白名单 | `sf_balance_daily` |
| 黑名单 | 留空 |
| 依赖文件 | `feishu_push` |
| 文件后缀 | `py` |
| 自动添加任务 | 开启 |

订阅定时规则可以填写：

```text
0 7 * * *
```

意思是每天早上 7 点检查一次仓库更新。

保存订阅后，点击订阅右边的“运行”。日志显示拉取完成才算成功。

脚本已经写好了青龙任务声明。订阅开启“自动添加任务”后，首次拉取会自动创建每天早上 8 点运行的余额任务，不需要再手动复制任务命令。

如果定时任务里已经存在同一个脚本的任务，青龙不会再重复创建。

拉取后的脚本目录通常是：

```text
ywsabc_sf-balance-checker
```

里面应该有：

```text
sf_balance_daily.py
feishu_push.py
```

如果青龙有终端，也可以直接在终端执行同一条 `ql repo` 命令。

## 第七步：检查自动创建的余额任务

操作位置：

```text
青龙面板 → 定时任务
```

在任务列表中搜索：

```text
硅基流动余额日报
```

应该能看到青龙自动创建的任务：

| 项目 | 填写内容 |
|---|---|
| 名称 | `硅基流动余额日报` |
| 命令/脚本 | `task ywsabc_sf-balance-checker/sf_balance_daily.py` |
| 定时规则 | `0 8 * * *` |

`0 8 * * *` 的意思是每天早上 8 点执行。

点击这个任务右边的“运行”，再点击确认。

自动任务会根据飞书环境变量选择模式：

- 已完整配置飞书：读取网页余额、保存历史并写入飞书。
- 完全没有配置飞书：只读取网页余额并显示在青龙日志。
- 只配置了一部分飞书变量：明确提示缺少哪些变量，不会带着错误配置继续执行。

如果任务没有自动出现，先编辑仓库订阅，确认“自动添加任务”已经开启，然后重新运行订阅。旧版青龙仍不支持时，再手动创建下面的任务：

| 项目 | 填写内容 |
|---|---|
| 名称 | `硅基流动余额日报` |
| 命令/脚本 | `task ywsabc_sf-balance-checker/sf_balance_daily.py` |
| 定时规则 | `0 8 * * *` |

为什么命令前面必须使用 `task`？

因为 `task` 会帮脚本加载青龙环境变量。直接写 `python3 ...` 时，有些青龙版本读不到 `CF_COOKIE`，日志就会提示环境变量未设置。

## 第八步：看日志，确认是否成功

任务运行结束后，点击右边的“日志”。

成功日志应该包含：

```text
[1/5] 读取环境变量...
Cookie: ***已配置***

[2/5] 验证登录并读取余额充值页...

[3/5] 网页余额...
余额: 1.2345
剩余可透支额度: 0.0000

网页余额抓取检查通过；未写入历史记录和飞书
```

金额以你自己网页上的实际数值为准。只要青龙日志和余额充值页一致，就说明配置成功。

`--check-web` 是安全检查模式：

- 会检查 Cookie。
- 会读取网页真实余额。
- 会把余额显示在青龙日志里。
- 不会写历史文件。
- 不会连接飞书。

如果没有配置飞书，自动任务本身就会只检查网页余额。你也可以在命令最后加上 `--check-web`，强制只检查网页余额。

## 以前手动上传过旧脚本怎么办

如果你以前把脚本直接上传到了青龙根目录，旧任务可能是：

```text
task sf_balance_daily.py --check-web
```

使用订阅拉库以后，要把任务命令改成：

```text
task ywsabc_sf-balance-checker/sf_balance_daily.py --check-web
```

否则青龙可能继续运行根目录里的旧版本。

## Cookie 过期以后怎么更新

不用重新拉库，也不用修改定时任务。

只需要：

1. 在 Edge 或 Chrome 中重新登录 SiliconFlow。
2. 打开余额充值页，确认能看到余额。
3. 点击浏览器扩展。
4. 再点一次“获取 Cookie 并同步”。
5. 青龙里的 `CF_COOKIE` 会被更新并保持启用。
6. 回到青龙重新运行余额检查任务。

## GitHub 脚本更新以后怎么升级

进入：

```text
青龙面板 → 订阅管理
```

找到 `硅基流动余额脚本`，点击“运行”。拉取完成后，再运行余额检查任务即可。

如果使用青龙终端，也可以重新执行：

```bash
ql repo https://github.com/ywsabc/sf-balance-checker.git "sf_balance_daily" "" "feishu_push" "" "py"
```

## 浏览器扩展更新以后怎么升级

1. 从 [GitHub Releases](https://github.com/ywsabc/sf-balance-checker/releases) 下载新版本 ZIP。
2. 解压并替换电脑上的旧扩展文件夹。
3. 打开 `edge://extensions` 或 `chrome://extensions`。
4. 找到扩展，点击“重新加载”。

## 可选：写入飞书多维表格

这部分不是查余额的必需步骤。先确保 `--check-web` 已经成功，再配置飞书。

### 飞书表格需要有哪些列

创建一个飞书多维表格，添加下面这些列，名字要完全一样：

| 列名 | 类型 | 用途 |
|---|---|---|
| 日期 | 日期 | 当天日期 |
| 余额(¥) | 数字 | 网页真实余额 |
| 剩余可透支额度(¥) | 数字 | 网页显示的剩余可透支额度 |
| 状态 | 文本 | 成功时写入 `normal` |
| 抓取时间 | 文本 | 完整抓取时间 |

### 青龙需要添加哪些飞书环境变量

进入：

```text
青龙面板 → 环境变量 → 创建变量
```

添加：

| 变量名 | 从哪里获得 |
|---|---|
| `FEISHU_APP_ID` | 飞书开放平台应用的 App ID |
| `FEISHU_APP_SECRET` | 飞书开放平台应用的 App Secret |
| `FEISHU_BITABLE_APP_TOKEN` | 多维表格的 App Token |
| `FEISHU_BITABLE_TABLE_ID` | 多维表格的数据表 ID |

飞书应用需要拥有多维表格读写权限，并且目标多维表格要允许这个应用访问。

全部配置完成后，把青龙任务命令改成：

```text
task ywsabc_sf-balance-checker/sf_balance_daily.py
```

也就是去掉最后面的 `--check-web`。正式模式会保存本地历史，并新增或更新当天的飞书记录。

## 备用方案：桌面登录助手

仓库里的 `sf_ql_sync.py` 也是 Cookie 同步工具，但更推荐使用浏览器扩展。

它适合不能安装扩展的情况。它不会替代青龙余额任务，只负责把 Cookie 同步到 `CF_COOKIE`。

安装依赖：

```bash
python -m pip install -r requirements-sync.txt
```

Windows 可以双击：

```text
run_cookie_sync.bat
```

其他系统运行：

```bash
python sf_ql_sync.py
```

程序会依次询问青龙地址、Client ID 和 Client Secret。Secret 输入时不会显示在屏幕上，也不会写入本地文件。

## 常见问题

### 1. 日志提示 `CF_COOKIE 环境变量未设置`

先检查：

```text
青龙面板 → 环境变量 → CF_COOKIE
```

确认变量存在并且已启用。

任务命令必须以 `task` 开头，例如：

```text
task ywsabc_sf-balance-checker/sf_balance_daily.py --check-web
```

不要改成直接运行 `python3`。

### 2. 扩展提示无法连接青龙

先在同一个浏览器里直接打开你填写的青龙地址。

如果浏览器自己都打不开，扩展也无法访问。检查青龙 IP、端口、防火墙和反向代理。

注意：青龙安装在另一台设备时，`localhost` 和 `127.0.0.1` 通常指的是当前电脑，不是青龙设备。

### 3. 微信登录二维码在自动窗口里不显示

不要使用自动登录窗口。直接在平时使用的 Edge 或 Chrome 标签页登录 SiliconFlow，然后使用本教程的浏览器扩展同步 Cookie。

### 4. 日志提示 Cookie 失效或跳转登录

回到浏览器重新登录 SiliconFlow，再用扩展同步一次 `CF_COOKIE`。

### 5. 日志返回 400 或无法读取余额

按顺序处理：

1. 在浏览器确认余额充值页可以正常打开。
2. 用扩展重新同步 Cookie。
3. 在青龙订阅管理中重新运行仓库订阅，拉取最新版。
4. 再运行余额检查任务。

### 6. 飞书提示 `Read timed out`

新版脚本会把飞书读取超时放宽到 30 秒，并对获取 Token、查询记录和更新记录自动重试 3 次。

如果“新增记录”发生超时，脚本不会马上再次新增，而是先查询当天记录：

- 已经写入成功：改为更新当天记录，不会重复创建。
- 仍然查不到：停止本次写入，并提示稍后重新运行，避免生成重复数据。

如果重试 3 次后仍然失败，请在青龙终端检查是否能访问：

```bash
curl -I --connect-timeout 10 --max-time 30 https://open.feishu.cn
```

### 7. 拉库成功了，但没有自动创建任务

按下面顺序检查：

1. 青龙面板 → 订阅管理 → 编辑 `硅基流动余额脚本`。
2. 确认“自动添加任务”已经开启。
3. 保存后重新运行这个订阅。
4. 青龙面板 → 定时任务，搜索 `硅基流动余额日报`。

如果仍然没有出现，可能是青龙版本较旧。可以先手动创建：

```text
名称：硅基流动余额日报
命令：task ywsabc_sf-balance-checker/sf_balance_daily.py
定时：0 8 * * *
```

### 8. 拉库后提示找不到脚本

先打开青龙“脚本管理”，确认是否有目录：

```text
ywsabc_sf-balance-checker
```

然后确认任务命令包含这个目录名称。

### 9. 为什么日志里不是充值余额和赠送余额

SiliconFlow 当前余额充值页只显示“余额”和“剩余可透支额度”。旧版的充值余额、赠送余额或 `totalBalance` 不是当前页面显示的真实余额，所以本项目不再使用它们。

## 文件说明

| 文件或目录 | 用途 |
|---|---|
| `sf_balance_daily.py` | 青龙真正执行的网页余额脚本 |
| `feishu_push.py` | 可选的飞书多维表格写入功能 |
| `browser-extension/` | 浏览器扩展源码 |
| `release/` | 可以直接安装的扩展 ZIP |
| `sf_ql_sync.py` | 备用桌面 Cookie 同步工具 |
| `requirements.txt` | 青龙余额脚本依赖 |
| `requirements-sync.txt` | 备用桌面同步工具依赖 |

## 安全说明

- 仓库不包含任何真实 Cookie、Client ID、Client Secret、飞书密钥或个人网络地址。
- Cookie 和密钥不会写入 GitHub。
- 扩展只固定访问 SiliconFlow 域名；同步时仅申请你填写的青龙地址权限。
- Client Secret 只保存在当前浏览器会话中，关闭浏览器后会清除。
- `.gitignore` 已排除 `.env`、Cookie 文件、私钥和余额历史文件。
- 解析失败时不会把登录后的完整网页内容打印到青龙日志。

## 最常用的三条命令

青龙拉库：

```bash
ql repo https://github.com/ywsabc/sf-balance-checker.git "sf_balance_daily" "" "feishu_push" "" "py"
```

订阅开启“自动添加任务”后，运行这条命令会拉取脚本并创建每天早上 8 点的余额任务，但不会立刻执行余额检查。

只检查网页余额：

```bash
task ywsabc_sf-balance-checker/sf_balance_daily.py --check-web
```

正式写入历史和飞书：

```bash
task ywsabc_sf-balance-checker/sf_balance_daily.py
```
