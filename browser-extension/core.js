export function normalizeQlUrl(value) {
  let url;
  try {
    url = new URL(String(value || "").trim());
  } catch {
    throw new Error("青龙地址不是有效 URL");
  }
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) {
    throw new Error("青龙地址必须是无账号密码的 HTTP/HTTPS URL");
  }
  if (url.search || url.hash) {
    throw new Error("青龙地址不能包含查询参数或片段");
  }
  return url.href.replace(/\/$/, "");
}

export function cookiesToNetscape(cookies) {
  const relevant = cookies
    .filter((cookie) => {
      const domain = String(cookie.domain || "").replace(/^\./, "").toLowerCase();
      return domain === "siliconflow.cn" || domain.endsWith(".siliconflow.cn");
    })
    .sort((a, b) => `${a.domain}\0${a.path}\0${a.name}`.localeCompare(`${b.domain}\0${b.path}\0${b.name}`));

  if (!relevant.length) {
    throw new Error("未找到 SiliconFlow Cookie，请先在当前浏览器登录");
  }

  const lines = ["# Netscape HTTP Cookie File"];
  for (const cookie of relevant) {
    const fields = [cookie.domain, cookie.path, cookie.name, cookie.value];
    if (fields.some((field) => /[\t\r\n]/.test(String(field || "")))) {
      throw new Error("Cookie 中包含不安全字符，已拒绝同步");
    }
    const includeSubdomains = String(cookie.domain || "").startsWith(".") ? "TRUE" : "FALSE";
    const secure = cookie.secure ? "TRUE" : "FALSE";
    const expires = Number.isFinite(cookie.expirationDate) ? Math.trunc(cookie.expirationDate) : 0;
    lines.push([
      cookie.domain,
      includeSubdomains,
      cookie.path || "/",
      secure,
      expires,
      cookie.name,
      cookie.value,
    ].join("\t"));
  }
  return `${lines.join("\n")}\n`;
}

async function requestData(fetchImpl, baseUrl, token, method, path, options = {}) {
  const headers = {Accept: "application/json"};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  let response;
  try {
    response = await fetchImpl(`${baseUrl}${path}${options.query || ""}`, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new Error("无法连接青龙，请检查地址和网络");
  }
  if (!response.ok) throw new Error(`青龙请求失败（HTTP ${response.status}）`);

  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("青龙返回了非 JSON 响应");
  }
  if (payload.code !== 200) {
    throw new Error(`青龙 API 拒绝请求：${payload.message || "未知错误"}`);
  }
  return payload.data;
}

export async function syncCookieToQingLong({fetchImpl, baseUrl, clientId, clientSecret, cookieText}) {
  const normalized = normalizeQlUrl(baseUrl);
  if (!clientId || !clientSecret) throw new Error("Client ID 和 Client Secret 不能为空");

  const authQuery = `?${new URLSearchParams({
    client_id: clientId,
    client_secret: clientSecret,
  }).toString()}`;
  const auth = await requestData(fetchImpl, normalized, null, "GET", "/open/auth/token", {query: authQuery});
  if (!auth || !auth.token) throw new Error("青龙未返回有效 OpenAPI Token");

  const envName = "CF_COOKIE";
  const searchQuery = `?${new URLSearchParams({searchValue: envName}).toString()}`;
  const found = await requestData(fetchImpl, normalized, auth.token, "GET", "/open/envs", {query: searchQuery});
  const exact = (found || []).filter((item) => item.name === envName);
  if (exact.length > 1) throw new Error("青龙中存在多个 CF_COOKIE，请先只保留一个");

  let action;
  if (exact.length === 1) {
    const record = exact[0];
    const id = record.id ?? record._id;
    if (id === undefined || id === null) throw new Error("青龙环境变量缺少 ID");
    const body = {
      id,
      name: envName,
      value: cookieText,
      remarks: record.remarks || "SiliconFlow Cookie 浏览器同步",
    };
    if (record.labels !== undefined && record.labels !== null) body.labels = record.labels;
    await requestData(fetchImpl, normalized, auth.token, "PUT", "/open/envs", {body});
    if (String(record.status) === "1") {
      await requestData(fetchImpl, normalized, auth.token, "PUT", "/open/envs/enable", {body: [id]});
    }
    action = "更新";
  } else {
    await requestData(fetchImpl, normalized, auth.token, "POST", "/open/envs", {
      body: [{name: envName, value: cookieText, remarks: "SiliconFlow Cookie 浏览器同步"}],
    });
    action = "创建";
  }

  const verified = await requestData(fetchImpl, normalized, auth.token, "GET", "/open/envs", {query: searchQuery});
  const verifiedExact = (verified || []).filter((item) => item.name === envName);
  if (verifiedExact.length !== 1 || verifiedExact[0].value !== cookieText) {
    throw new Error("CF_COOKIE 写入后的回读校验失败");
  }
  return action;
}
