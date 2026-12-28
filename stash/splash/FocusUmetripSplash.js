// 根据本地历史抓包定位开屏业务。保留原始响应头、业务状态和其他字段。
function filterSplash() {
  const h = $request.headers || {};
  const key = Object.keys(h).find(k => k.toLowerCase() === "rpid");
  if ($request.method !== "POST" || !key || String(h[key]).trim() !== "1000019" ||
      Number($response.status) !== 200 || !$response.body) return {};
  const src = $response.body;
  // Protobuf 包装层 → 业务数据 → 广告位 → 展示配置 → 素材卡片。
  const path = [7, 1, 3, 5, 8];
  function rewrite(start, end, level) {
    let pos = start, copied = start;
    const out = [];
    function read() {
      let n = 0, base = 1;
      for (let i = 0; i < 10 && pos < end; i++) {
        const b = src[pos++];
        n += (b & 127) * base;
        if (b < 128) return n;
        base *= 128;
      }
      throw Error("invalid varint");
    }
    function copy(until) {
      while (copied < until) out.push(src[copied++]);
    }
    while (pos < end) {
      const from = pos, tag = read(), tagEnd = pos;
      const wire = tag % 8, id = Math.floor(tag / 8);
      if (!id || tag > 0xffffffff) throw Error("invalid tag");
      if (wire === 0) read();
      else if (wire === 1) pos += 8;
      else if (wire === 5) pos += 4;
      else if (wire === 2) {
        const size = read(), limit = pos + size;
        if (limit > end) throw Error("truncated field");
        if (id === path[level] && size > 0) {
          if (level === path.length - 1) {
            let text = "";
            for (let i = pos; i < limit; i += 4096)
              text += String.fromCharCode.apply(null, src.subarray(i, Math.min(i + 4096, limit)));
            // A flag that is missing, false, or ambiguous is not an affirmative match.
            const flags = text.match(/"isFullScreen"\s*:\s*(?:"[^"]*"|\w+)/g) || [];
            if (text.includes('"contentCardList"') && text.includes('"lottieAndVideo"') &&
                flags.length > 0 && flags.every(f => /:\s*(?:true|1|"true"|"1")$/.test(f))) {
              copy(from);
              copied = limit;
            }
          } else {
            const child = rewrite(pos, limit, level + 1);
            if (child !== null) {
              copy(tagEnd);
              let len = child.length;
              while (len >= 128) { out.push((len & 127) | 128); len >>>= 7; }
              out.push(len);
              for (const b of child) out.push(b);
              copied = limit;
            }
          }
        }
        pos = limit;
      } else throw Error("unknown wire type");
      if (pos > end) throw Error("truncated value");
    }
    if (copied === start) return null;
    copy(end);
    return out;
  }
  const body = rewrite(0, src.length, 0);
  return body === null ? {} : {body: new Uint8Array(body)};
}
let result = {};
try { result = filterSplash(); } catch (_) { /* 结构变化时保留原响应 */ }
$done(result);
