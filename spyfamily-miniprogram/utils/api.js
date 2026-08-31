const { getBaseUrl } = require("./config");

function request(path, body) {
  const token = wx.getStorageSync("jd_token") || "";
  const data = Object.assign({}, body || {});
  if (token) data.token = token;
  return new Promise((resolve, reject) => {
    wx.request({
      url: getBaseUrl() + path,
      method: "POST",
      header: { "Content-Type": "application/json" },
      data,
      timeout: 12000,
      success(res) {
        const payload = res.data && typeof res.data === "object" ? res.data : {};
        if (res.statusCode === 401) {
          const app = getApp();
          if (app && app.logout) app.logout(true);
          reject(new Error(payload.error || "登录已失效，请重新登录"));
          return;
        }
        if (res.statusCode < 200 || res.statusCode >= 300) {
          reject(new Error(payload.error || "请求失败 " + res.statusCode));
          return;
        }
        resolve(payload);
      },
      fail(err) {
        const msg = (err && err.errMsg) || "网络错误";
        if (/url not in domain list/i.test(msg)) {
          reject(new Error("请在开发者工具勾选「不校验合法域名」，或把服务器域名加到 request 合法域名"));
          return;
        }
        reject(new Error(msg));
      }
    });
  });
}

module.exports = {
  login(name, password) {
    return request("/api/login", { name, password });
  },
  register(name, password) {
    return request("/api/register", { name, password });
  },
  state() {
    return request("/api/state", {});
  },
  createRoom() {
    return request("/api/room/create", {});
  },
  joinRoom(code) {
    return request("/api/room/join", { code });
  },
  leaveRoom() {
    return request("/api/room/leave", {});
  },
  kick(target) {
    return request("/api/room/kick", { target });
  },
  configSpies(spyCount) {
    return request("/api/room/config", { spyCount });
  },
  startGame() {
    return request("/api/game/start", {});
  },
  openVote() {
    return request("/api/game/openvote", {});
  },
  vote(target) {
    return request("/api/game/vote", { target });
  },
  nextRound() {
    return request("/api/game/next", {});
  },
  guess(text) {
    return request("/api/game/guess", { text });
  },
  endGame() {
    return request("/api/game/end", {});
  },
  resetRoom() {
    return request("/api/game/reset", {});
  },
  leaderboard() {
    return request("/api/leaderboard", {});
  }
};
