// 根据本地历史抓包定位开屏业务。保留原始响应头、业务状态和其他字段。
function filterSplash() {
  const h = $request.headers || {};
  const keys = Object.keys(h).filter(k => k.toLowerCase() === "rpid");
  const business = "1000019";
  // 首页网关也有普通全屏卡片，必须具备明确的开屏广告标记。
  const host = /^https?:\/\/(sns|startup|discardrp|home)\.umetrip\.com[:/]/i.exec($request.url || "");
  const gateway = host ? host[1].toLowerCase() : "unknown";
  const home = gateway === "home";
  if ($request.method !== "POST" || Number($response.status) !== 200 ||
      keys.length > 1 || (keys.length && String(h[keys[0]]).trim() !== business)) return {};
  const src = $response.body;
  if (!src || typeof src.subarray !== "function") return {};
  // LocalUmetripSplashV2：原抓包限定 sns 和请求头 rpid，不向其他网关放宽条件。
  const capturedRequest = keys.length === 1 && /^https:\/\/sns\.umetrip\.com(?::443)?\//i.test($request.url || "");
  let envelopeId;
  let removedSlots = 0, removedCards = 0;
  function markers(bytes) {
    // 按原始 UTF-8 字节匹配，也兼容 JSON 转义的路径和「开屏页」。
    let text = "";
    for (let i = 0; i < bytes.length; i += 4096)
      text += String.fromCharCode.apply(null, bytes.subarray(i, i + 4096));
    text = text.replace(/\\\//g, "/");
    // 全屏标记可能位于卡片内嵌的字符串里。显式 false、0 或相互矛盾的值仍放行。
    if (capturedRequest) text = text.replace(/\\+"/g, '"');
    const flagPattern = capturedRequest
      ? /\bisFullScreen\b"?\s*[:=]\s*(?:"[^"]*"|\w+)/g
      : /"isFullScreen"\s*:\s*(?:"[^"]*"|\w+)/g;
    const flags = text.match(flagPattern) || [];
    const blocked = flags.some(f => !/[:=]\s*(?:true|1|"true"|"1")$/.test(f));
    const hasFlag = flags.length > 0 || (capturedRequest && /\bisFullScreen\b/.test(text));
    const fullCard = hasFlag && text.includes('"contentCardList"') && text.includes('"lottieAndVideo"');
    const asset = /\/fs\/advert\/polite(?:[^a-zA-Z0-9_-]|$)/.test(text);
    const label = text.includes("\xe5\xbc\x80\xe5\xb1\x8f\xe9\xa1\xb5") || /\\u5f00\\u5c4f\\u9875/i.test(text);
    const launch = !blocked && label && /ADVERT|advert_/.test(text) && asset;
    return {asset, launch, removeCard: launch || (!home && !blocked && fullCard)};
  }
  function removeSlot(slot, original, rewritten) {
    // 保留混合广告位。只剩外层静态开屏图时，视频卡片已删除也要检查这张图。
    if (slot.removed > 0) {
      if (slot.removed !== slot.count) return false;
      return markers(new Uint8Array(rewritten)).launch;
    }
    // 仅一张素材卡时，开屏名称、类型和素材地址可能分散在同一广告位内。
    return (slot.count === 0 || (slot.count === 1 && slot.asset)) && markers(original).launch;
  }
  // Protobuf 包装层 → 业务数据 → 广告位 → 展示配置 → 素材卡片。
  const path = [7, 1, 3, 5, 8];
  function rewrite(start, end, level, slot) {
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
        // 抓包版以 rpid 为准，只有能确认是七位业务号的字段 5 才参与交叉检查。
        if (level === 0 && id === 5) {
          const value = size === business.length ? String.fromCharCode.apply(null, src.subarray(pos, limit)) : "";
          if (/^\d{7}$/.test(value)) {
            if (envelopeId !== undefined) throw Error("duplicate business id");
            envelopeId = value;
          } else if (!capturedRequest) return null;
        }
        if (id === path[level] && size > 0) {
          if (level === path.length - 1) {
            const card = markers(src.subarray(pos, limit));
            slot.count++;
            slot.asset = card.asset;
            if (card.removeCard) {
              slot.removed++;
              copy(from);
              copied = limit;
            }
          } else {
            // 每个 7.1 独立判断。多张卡片时只做末级删除，不跨卡拼接标记。
            const current = level === 1 ? {count: 0, removed: 0, asset: false} : slot;
            const child = rewrite(pos, limit, level + 1, current);
            if (level === 1 && removeSlot(current, src.subarray(pos, limit), child)) {
              removedSlots++;
              copy(from);
              copied = limit;
            } else if (child !== null) {
              if (level === 1) removedCards += current.removed;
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
  if (typeof console !== "undefined" && typeof console.log === "function") {
    const summary = body === null ? "未匹配开屏" :
      "移除广告位 " + removedSlots + "，单独移除卡片 " + removedCards;
    console.log("航旅纵横 1000019 [" + gateway + "] " + summary);
  }
  return body === null ? {} : {body: new Uint8Array(body)};
}
let result = {};
try { result = filterSplash(); } catch (_) { /* 结构变化时保留原响应 */ }
$done(result);
