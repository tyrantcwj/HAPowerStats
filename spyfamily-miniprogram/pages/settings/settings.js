const config = require("../../utils/config");

Page({
  data: {
    baseUrl: "",
    msg: "",
    msgType: "ok"
  },
  onShow() {
    this.setData({ baseUrl: config.getBaseUrl() });
  },
  onInput(e) {
    this.setData({ baseUrl: e.detail.value });
  },
  save() {
    const url = (this.data.baseUrl || "").trim();
    if (!/^https?:\/\/.+/i.test(url)) {
      this.setData({ msg: "请填写 http:// 或 https:// 开头的地址", msgType: "err" });
      return;
    }
    config.setBaseUrl(url);
    this.setData({ baseUrl: config.getBaseUrl(), msg: "已保存", msgType: "ok" });
  },
  restore() {
    config.setBaseUrl(config.DEFAULT_BASE);
    this.setData({ baseUrl: config.DEFAULT_BASE, msg: "已恢复默认地址", msgType: "ok" });
  }
});
