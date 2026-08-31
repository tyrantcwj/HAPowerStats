const api = require("../../utils/api");

Page({
  data: {
    user: "",
    code: "",
    busy: false,
    msg: "",
    msgType: "err",
    board: null,
    myScore: 0,
    hasScore: false
  },
  timer: null,

  onShow() {
    const app = getApp();
    if (!app.globalData.token) {
      wx.reLaunch({ url: "/pages/login/login" });
      return;
    }
    this.setData({ user: app.globalData.user });
    this.poll();
    this.startPoll();
  },
  onHide() { this.stopPoll(); },
  onUnload() { this.stopPoll(); },

  startPoll() {
    this.stopPoll();
    this.timer = setInterval(() => this.poll(), 1500);
  },
  stopPoll() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  },
  poll() {
    api.state()
      .then((d) => {
        if (d.room) {
          this.stopPoll();
          wx.reLaunch({ url: "/pages/room/room" });
        }
      })
      .catch(() => {});
  },

  onCode(e) { this.setData({ code: e.detail.value }); },
  openSettings() { wx.navigateTo({ url: "/pages/settings/settings" }); },

  run(fn) {
    if (this.data.busy) return;
    this.setData({ busy: true, msg: "" });
    fn()
      .then(() => this.setData({ busy: false }))
      .catch((e) => this.setData({ busy: false, msg: e.message || "失败", msgType: "err" }));
  },

  createRoom() {
    this.run(() => api.createRoom().then(() => {
      wx.reLaunch({ url: "/pages/room/room" });
    }));
  },
  joinRoom() {
    const code = (this.data.code || "").trim();
    if (!code) {
      this.setData({ msg: "请输入房号", msgType: "err" });
      return;
    }
    this.run(() => api.joinRoom(code).then(() => {
      wx.reLaunch({ url: "/pages/room/room" });
    }));
  },
  loadBoard() {
    this.run(() => api.leaderboard().then((d) => {
      const top = (d.top || []).map((u, i) => Object.assign({}, u, {
        rankLabel: i < 3 ? ["🥇", "🥈", "🥉"][i] : String(i + 1)
      }));
      const me = top.filter((u) => u.name === this.data.user)[0];
      this.setData({
        board: Object.assign({}, d, { top }),
        myScore: me ? me.score : 0,
        hasScore: !!me
      });
    }));
  },
  logout() {
    wx.showModal({
      title: "退出登录",
      content: "确定退出？",
      success: (res) => {
        if (!res.confirm) return;
        getApp().logout(false);
        wx.reLaunch({ url: "/pages/login/login" });
      }
    });
  }
});
