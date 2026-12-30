// 参考 kokoryh/Script 的 0007 占位响应。G0054 等其他广告位原样放行。
let output = {};
try {
  if ($request.method === "POST" && JSON.parse($request.body).placementNo === "0007") {
    // 沿用上游的单条占位格式，h 不是可下载的广告 URL。
    const splash = {
      code: "00",
      materialsList: [{billMaterialsId: "255", creativeType: 1, filePath: "h"}],
      advertParam: {skipTime: 1}
    };
    output.response = {
      status: 200,
      headers: {"Content-Type": "application/json", "Cache-Control": "no-store"},
      body: JSON.stringify(splash)
    };
  }
} catch (_) {}
$done(output);
