function operator(proxies = [], targetPlatform, context) {
  return proxies.map(proxy => {
    if (proxy && proxy.name === "Verizon") {
      proxy["dialer-proxy"] = "DMIT";
    }
    return proxy;
  });
}
