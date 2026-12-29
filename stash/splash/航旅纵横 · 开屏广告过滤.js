// 根据本地历史抓包定位开屏业务。保留原始响应头、业务状态和其他字段。
function filterSplash() {
  const h = $request.headers || {};
  const keys = Object.keys(h).filter(k => k.toLowerCase() === "rpid");
  const business = "1000019";
  if ($request.method !== "POST" || Number($response.status) !== 200 ||
      keys.length > 1 || (keys.length && String(h[keys[0]]).trim() !== business)) return {};
  const src = $response.body;
  if (!src || typeof src.subarray !== "function") return {};
  let envelopeId;
  function isSplash(start, end) {
    // 只检查当前卡片。直接按字节匹配 UTF-8「开屏页」，无需额外解码库。
    let text = "";
    for (let i = start; i < end; i += 4096)
      text += String.fromCharCode.apply(null, src.subarray(i, Math.min(i + 4096, end)));
    const flags = text.match(/"isFullScreen"\s*:\s*(?:"[^"]*"|\w+)/g) || [];
    if (flags.some(f => !/:\s*(?:true|1|"true"|"1")$/.test(f))) return false;
    const fullCard = flags.length && text.includes('"contentCardList"') && text.includes('"lottieAndVideo"');
    const launchAsset = text.includes("\xe5\xbc\x80\xe5\xb1\x8f\xe9\xa1\xb5") &&
      /ADVERT|advert_/.test(text) && text.includes("/fs/advert/polite");
    return fullCard || launchAsset;
  }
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
        // 部分请求没有 rpid。响应最外层的字段 5 可独立确认业务号。
        if (level === 0 && id === 5) {
          if (envelopeId !== undefined || size !== business.length) throw Error("ambiguous business id");
          envelopeId = String.fromCharCode.apply(null, src.subarray(pos, limit));
        }
        if (id === path[level] && size > 0) {
          if (level === path.length - 1) {
            if (isSplash(pos, limit)) {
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
  if ((!keys.length || envelopeId !== undefined) && envelopeId !== business) return {};
  return body === null ? {} : {body: new Uint8Array(body)};
}
let result = {};
try { result = filterSplash(); } catch (_) { /* 结构变化时保留原响应 */ }
$done(result);
