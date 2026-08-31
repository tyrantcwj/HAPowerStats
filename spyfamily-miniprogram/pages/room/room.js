const api = require("../../utils/api");

const PHASE = {
  lobby: "等待开始",
  play: "线下描述中",
  vote: "投票中",
  result: "本轮结算",
  over: "已结束"
};

Page({
  data: {
    room: null,
    busy: false,
    msg: "",
    msgType: "err",
    reveal: false,
    guess: "",
    showCard: false,
    canGuess: false,
    phaseName: "",
    phaseTag: "",
    canStart: false,
    startLabel: "开始游戏",
    nextRoundLabel: "",
    overSub: "",
    aliveCount: 0,
    votedCount: 0,
    spyOptions: ["1 名卧底", "2 名卧底", "3 名卧底", "4 名卧底"],
    spyIndex: 0,
    voteTargets: [],
    voteWaitText: "",
    tallyRows: [],
    logs: [],
    overTitle: "",
    overBannerClass: "",
    roleLine: "",
    deltaRows: []
  },
  timer: null,
  revealTimer: null,

  onShow() {
    if (!getApp().globalData.token) {
      wx.reLaunch({ url: "/pages/login/login" });
      return;
    }
    this.poll();
    this.startPoll();
  },
  onHide() { this.stopPoll(); },
  onUnload() {
    this.stopPoll();
    this.clearReveal();
  },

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

  decorate(room) {
    if (!room) return {};
    const players = (room.players || []).map((p) => Object.assign({}, p, {
      initial: (p.name || "?").slice(0, 1)
    }));
    room.players = players;
    const me = room.me || {};
    const alive = players.filter((p) => p.alive);
    const voted = players.filter((p) => p.alive && p.voted);
    const voteTargets = players
      .filter((p) => p.alive && !p.isMe)
      .map((p) => Object.assign({}, p, {
        initial: (p.name || "?").slice(0, 1),
        on: me.vote === p.name
      }));
    const waiting = players.filter((p) => p.alive && !p.voted);
    const res = room.result || { tally: [], votes: [] };
    const total = (res.votes && res.votes.length) || 1;
    const tallyRows = (res.tally || []).map((t) => ({
      name: t.name,
      count: t.count,
      pct: Math.round((t.count / total) * 100),
      from: (res.votes || []).filter((v) => v.to === t.name).map((v) => v.from).join("、")
    }));
    const iWin = me.role && (
      (room.winner === "spy" && me.role === "spy") ||
      (room.winner === "civilian" && me.role === "civilian")
    );
    let overTitle = "本局已中止";
    if (room.winner === "spy") overTitle = "卧底获胜 🕵️";
    if (room.winner === "civilian") overTitle = "平民获胜 🎉";
    const deltaRows = (room.scoreDeltas || []).slice().sort((a, b) => b.delta - a.delta).map((d) => Object.assign({}, d, {
      up: d.delta > 0,
      text: d.delta > 0 ? ("+" + d.delta) : "0"
    }));
    return {
      room,
      canStart: players.length >= 3,
      startLabel: players.length < 3
        ? ("至少需要 3 人（当前 " + players.length + " 人）")
        : "开始游戏",
      nextRoundLabel: "进入第 " + ((room.round || 0) + 1) + " 轮",
      showCard: !!(me.role && room.phase !== "lobby" && room.phase !== "over"),
      canGuess: !!(me.role === "spy" && me.alive && (room.phase === "play" || room.phase === "vote")),
      phaseName: PHASE[room.phase] || room.phase,
      phaseTag: (PHASE[room.phase] || room.phase) + (room.round ? (" · 第" + room.round + "轮") : ""),
      aliveCount: alive.length,
      votedCount: voted.length,
      spyIndex: Math.max(0, (room.spyCount || 1) - 1),
      voteTargets,
      voteWaitText: waiting.length ? ("等待：" + waiting.map((p) => p.name).join("、")) : "统计中…",
      tallyRows,
      logs: (room.log || []).slice().reverse(),
      overTitle,
      overBannerClass: room.winner ? (iWin ? "win" : "lose") : "",
      overSub: "本局词语是 " + (room.word || "") + (me.role ? (" · 你是" + (me.role === "spy" ? "卧底" : "平民")) : "") + (room.endReason ? ("\n" + room.endReason) : ""),
      deltaRows
    };
  },

  poll() {
    api.state()
      .then((d) => {
        if (!d.room) {
          this.stopPoll();
          wx.reLaunch({ url: "/pages/hall/hall" });
          return;
        }
        const prev = this.data.room;
        const next = d.room;
        if (prev && (prev.phase !== next.phase || prev.round !== next.round)) {
          if ((next.phase === "play" && next.round === 1) || next.phase === "lobby") {
            this.setReveal(false);
          }
          this.setData({ msg: "" });
        }
        this.setData(this.decorate(next));
      })
      .catch(() => {});
  },

  run(fn) {
    if (this.data.busy) return;
    this.setData({ busy: true, msg: "" });
    fn()
      .then(() => {
        this.setData({ busy: false });
        this.poll();
      })
      .catch((e) => this.setData({ busy: false, msg: e.message || "失败", msgType: "err" }));
  },

  clearReveal() {
    if (this.revealTimer) {
      clearTimeout(this.revealTimer);
      this.revealTimer = null;
    }
  },
  setReveal(on) {
    this.clearReveal();
    this.setData({ reveal: !!on });
    if (on) {
      this.revealTimer = setTimeout(() => {
        this.revealTimer = null;
        this.setData({ reveal: false });
      }, 2000);
    }
  },
  toggleReveal() { this.setReveal(!this.data.reveal); },

  onGuess(e) { this.setData({ guess: e.detail.value }); },
  onSpies(e) {
    const idx = Number(e.detail.value);
    this.setData({ spyIndex: idx });
    this.run(() => api.configSpies(idx + 1));
  },

  leaveRoom() {
    wx.showModal({
      title: "退出房间",
      content: "确定退出房间？",
      success: (res) => {
        if (!res.confirm) return;
        this.run(() => api.leaveRoom().then(() => {
          wx.reLaunch({ url: "/pages/hall/hall" });
        }));
      }
    });
  },
  kick(e) {
    const name = e.currentTarget.dataset.name;
    wx.showModal({
      title: "请出房间",
      content: "把 " + name + " 请出房间？",
      success: (res) => {
        if (!res.confirm) return;
        this.run(() => api.kick(name));
      }
    });
  },
  startGame() { this.run(() => api.startGame().then(() => this.setReveal(false))); },
  openVote() { this.run(() => api.openVote()); },
  vote(e) { this.run(() => api.vote(e.currentTarget.dataset.name)); },
  nextRound() { this.run(() => api.nextRound()); },
  resetRoom() { this.run(() => api.resetRoom().then(() => this.setReveal(false))); },
  submitGuess() {
    const t = (this.data.guess || "").trim();
    if (!t) {
      this.setData({ msg: "先写下你猜的词", msgType: "err" });
      return;
    }
    wx.showModal({
      title: "确认猜词",
      content: "确定猜「" + t + "」？\n猜中你就赢了；猜错这局立刻结束，平民获胜。",
      success: (res) => {
        if (!res.confirm) return;
        this.run(() => api.guess(t).then(() => this.setData({ guess: "" })));
      }
    });
  },
  endGame() {
    wx.showModal({
      title: "结束本局",
      content: "提前结束本局？会公开所有身份和词语，本局不计分。",
      success: (res) => {
        if (!res.confirm) return;
        this.run(() => api.endGame());
      }
    });
  },
  shareCode() {
    const code = this.data.room && this.data.room.code;
    if (!code) return;
    wx.setClipboardData({
      data: String(code),
      success: () => wx.showToast({ title: "房号已复制", icon: "success" })
    });
  }
});
