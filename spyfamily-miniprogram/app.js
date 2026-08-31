App({
  globalData: {
    token: "",
    user: ""
  },

  onLaunch() {
    this.globalData.token = wx.getStorageSync("jd_token") || "";
    this.globalData.user = wx.getStorageSync("jd_user") || "";
  },

  saveSession(token, name) {
    this.globalData.token = token;
    this.globalData.user = name;
    wx.setStorageSync("jd_token", token);
    wx.setStorageSync("jd_user", name);
  },

  logout(silent) {
    this.globalData.token = "";
    this.globalData.user = "";
    wx.removeStorageSync("jd_token");
    wx.removeStorageSync("jd_user");
    if (!silent) return;
    const pages = getCurrentPages();
    const cur = pages[pages.length - 1];
    if (!cur || cur.route === "pages/login/login") return;
    wx.reLaunch({ url: "/pages/login/login?expired=1" });
  }
});
