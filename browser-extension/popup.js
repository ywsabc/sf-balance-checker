import {cookiesToNetscape, normalizeQlUrl, syncCookieToQingLong} from "./core.js";

const qlUrl = document.querySelector("#ql-url");
const clientId = document.querySelector("#client-id");
const clientSecret = document.querySelector("#client-secret");
const syncButton = document.querySelector("#sync");
const status = document.querySelector("#status");

async function loadSettings() {
  const saved = await chrome.storage.local.get(["clientId", "qlUrl"]);
  const session = await chrome.storage.session.get(["clientSecret"]);
  qlUrl.value = saved.qlUrl || "";
  clientId.value = saved.clientId || "";
  clientSecret.value = session.clientSecret || "";
}

function showStatus(message, kind = "") {
  status.textContent = message;
  status.className = kind;
}

syncButton.addEventListener("click", async () => {
  syncButton.disabled = true;
  showStatus("正在读取当前浏览器登录凭据…");
  try {
    const baseUrl = normalizeQlUrl(qlUrl.value);
    const id = clientId.value.trim();
    const secret = clientSecret.value.trim();
    if (!id || !secret) throw new Error("请输入 Client ID 和 Client Secret");

    const originPermission = `${new URL(baseUrl).origin}/*`;
    const granted = await chrome.permissions.request({origins: [originPermission]});
    if (!granted) throw new Error("未授予青龙地址访问权限");

    const cookies = await chrome.cookies.getAll({domain: "siliconflow.cn"});
    const cookieText = cookiesToNetscape(cookies);
    await chrome.storage.local.set({clientId: id, qlUrl: baseUrl});
    await chrome.storage.session.set({clientSecret: secret});

    showStatus("正在写入青龙并回读校验…");
    const action = await syncCookieToQingLong({
      fetchImpl: fetch,
      baseUrl,
      clientId: id,
      clientSecret: secret,
      cookieText,
    });
    showStatus(`成功：CF_COOKIE 已${action}并验证。`, "success");
  } catch (error) {
    showStatus(error instanceof Error ? error.message : "同步失败", "error");
  } finally {
    syncButton.disabled = false;
  }
});

loadSettings().catch(() => showStatus("无法读取扩展设置", "error"));
