// placementNo reference: https://github.com/kokoryh/Script/blob/master/js/12306.js via fmz200.
let output = {};
try {
  if ($request.method === "POST" && JSON.parse($request.body).placementNo === "0007") {
    output.response = {status: 200, headers: {"Content-Type":"application/json"},
      body: JSON.stringify({code:"00", materialsList:[], advertParam:{skipTime:0}})};
  }
} catch (_) {}
$done(output);
