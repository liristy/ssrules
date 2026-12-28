const headers = $request.headers || {};
function header(name) {
  const key = Object.keys(headers).find(k => k.toLowerCase() === name);
  return key ? String(headers[key]).trim() : "";
}
const block = $request.method === "GET" &&
  /^Hema4iPhone\//i.test(header("user-agent")) &&
  /^bytes=0-$/i.test(header("range"));
$done(block ? {response: {status: 404, body: ""}} : {});
