const api = require("../../utils/api");

Page({
  data: {
    tab: "login",
    name: "",
    password: "",
    busy: false,
    msg: "",
    msgType: "err"
  },

  onShow() {
    const app = getApp();
    if (app.globalData.token) {
      wx.reLaunch({ url: "/pages/hall/hall" });
      return;
    }
    const pages = getCurrentPages();
    const cur = pages[pages.length - 1];
    if (cur && cur.options && cur.options.expired) {
      this.setData({ msg: "登录已失效，请重新登录", msgType: "err" });
    }
  },

  switchTab(e) {
    this.setData({ tab: e.currentTarget.dataset.tab, msg: "" });
  },
  onName(e) {
    this.setData({ name: e.detail.value });
  },
  onPassword(e) {
    this.setData({ password: e.detail.value });
  },
  openSettings() {
    wx.navigateTo({ url: "/pages/settings/settings" });
  },

  submit() {
    const name = (this.data.name || "").trim();
    const password = this.data.password || "";
    if (!name || !password) {
      this.setData({ msg: "昵称和密码都要填", msgType: "err" });
      return;
    }
    if (this.data.busy) return;
    this.setData({ busy: true, msg: "" });
    const fn = this.data.tab === "login" ? api.login : api.register;
    fn(name, password)
      .then((d) => {
        getApp().saveSession(d.token, d.name);
        wx.reLaunch({ url: "/pages/hall/hall" });
      })
      .catch((e) => {
        this.setData({ busy: false, msg: e.message || "失败", msgType: "err" });
      });
  }
});
