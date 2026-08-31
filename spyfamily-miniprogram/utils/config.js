const KEY = "jd_api_base";
const DEFAULT_BASE = "http://8.159.139.254:8000";

function getBaseUrl() {
  const saved = wx.getStorageSync(KEY);
  const url = (saved || DEFAULT_BASE).replace(/\/+$/, "");
  return url;
}

function setBaseUrl(url) {
  const cleaned = String(url || "").trim().replace(/\/+$/, "");
  wx.setStorageSync(KEY, cleaned || DEFAULT_BASE);
}

module.exports = {
  KEY,
  DEFAULT_BASE,
  getBaseUrl,
  setBaseUrl
};
