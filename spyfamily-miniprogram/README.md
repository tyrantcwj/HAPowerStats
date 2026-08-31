# 贱谍过家家 · 微信小程序

对接现有网页版后端（1Panel 上的 `spy-game`），把登录、建房、投票、猜词、积分榜做到小程序里。玩法不变：描述和提问仍在线下面对面进行。

默认后端：`http://8.159.139.254:8000`

## 用微信开发者工具打开

1. 安装 [微信开发者工具](https://developers.weixin.qq.com/miniprogram/dev/devtools/download.html)
2. 选择「导入项目」，目录选本文件夹 `spyfamily-miniprogram`
3. AppID 可先用测试号，或填 `touristappid`
4. 详情 → 本地设置 → 勾选 **不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书**
5. 编译后即可登录、建房。服务器地址在小程序「服务器设置」里改

## 正式发布前

- 后端必须挂 **HTTPS** 域名（微信不允许正式版请求裸 IP / HTTP）
- 在微信公众平台把该域名加到 **request 合法域名**
- 把 `project.config.json` 里的 `appid` 换成你的小程序 AppID

账号和网页版是同一套：在小程序注册的号，浏览器打开网页版也能用。
