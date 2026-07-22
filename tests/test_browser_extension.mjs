import assert from "node:assert/strict";
import {cookiesToNetscape, normalizeQlUrl, syncCookieToQingLong} from "../browser-extension/core.js";

assert.equal(normalizeQlUrl("http://ql.example.test:5700/"), "http://ql.example.test:5700");
assert.throws(() => normalizeQlUrl("http://user:pass@ql.example.test:5700"));

const cookieText = cookiesToNetscape([
  {domain: ".siliconflow.cn", path: "/", name: "session", value: "abc", secure: true, expirationDate: 1234},
  {domain: ".example.com", path: "/", name: "ignored", value: "x", secure: false},
]);
assert.match(cookieText, /\.siliconflow\.cn\tTRUE\t\/\tTRUE\t1234\tsession\tabc/);
assert.doesNotMatch(cookieText, /example\.com/);

const requests = [];
let envValue = "old";
const fetchImpl = async (url, options) => {
  requests.push({url, options});
  const parsed = new URL(url);
  let data;
  if (parsed.pathname === "/open/auth/token") {
    assert.equal(parsed.searchParams.get("client_id"), "id");
    assert.equal(parsed.searchParams.get("client_secret"), "secret");
    data = {token: "bearer"};
  } else if (parsed.pathname === "/open/envs" && options.method === "GET") {
    data = [{id: 7, name: "CF_COOKIE", value: envValue, status: 1, remarks: "keep"}];
  } else if (parsed.pathname === "/open/envs" && options.method === "PUT") {
    const body = JSON.parse(options.body);
    assert.equal(body.remarks, "keep");
    envValue = body.value;
    data = true;
  } else if (parsed.pathname === "/open/envs/enable") {
    assert.deepEqual(JSON.parse(options.body), [7]);
    data = true;
  } else {
    throw new Error(`unexpected request: ${options.method} ${parsed.pathname}`);
  }
  return {ok: true, status: 200, json: async () => ({code: 200, data})};
};

const action = await syncCookieToQingLong({
  fetchImpl,
  baseUrl: "http://ql.example.test:5700",
  clientId: "id",
  clientSecret: "secret",
  cookieText,
});
assert.equal(action, "更新");
assert.equal(envValue, cookieText);
assert.equal(requests.length, 5);
assert.ok(requests.slice(1).every((request) => request.options.headers.Authorization === "Bearer bearer"));

console.log("browser extension tests: OK");
