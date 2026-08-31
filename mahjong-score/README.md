# 麻将记分器

房间码进房、纯手动记分、分数实时同步。网页端可直接给手机用，后端单容器 Docker，适合 1Panel 部署。接口保持 REST + WebSocket，方便以后接微信小程序。

本目录可单独拷贝成独立仓库；当前放在 HAPowerStats 仓库里只是为了先把网页和 Docker 交付出来。

- 一人创建房间，得到 4 位房间码
- 其他人填昵称加入，满 4 人后房主开始
- 每局手动填写四家增减分（合计必须为 0）
- 局史、撤销上一局、结束结算、复制结算文案
- 身份存在浏览器本地，刷新不掉线；空闲 24 小时房间自动失效

## 本地开发

需要 Python 3.12+ 和 Node 22+。

后端：

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
uvicorn app.main:app --reload --port 8080
```

前端（另开终端）：

```bash
cd frontend
npm install
npm run dev
```

浏览器打开 http://127.0.0.1:5173

## Docker / 1Panel

在 `mahjong-score` 目录：

```bash
docker compose up -d --build
```

服务监听 `8080`，数据在 `./data/mahjong.db`。

### 1Panel 部署

1. 把本目录上传到服务器，或在 1Panel 终端里 git clone 后进入 `mahjong-score`
2. 容器编排里用本目录的 `docker-compose.yml` 部署
3. 网站 -> 创建网站 -> **反向代理**，目标：`http://127.0.0.1:8080`
4. 打开 WebSocket 支持（1Panel 反代里通常有该开关）
5. 如需 HTTPS，给该网站申请证书即可
6. 若未开 WebSocket 开关，请确认 OpenResty 含 Upgrade：

```nginx
proxy_http_version 1.1;
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection "upgrade";
proxy_set_header Host $host;
```

若 8080 已被占用，改 `docker-compose.yml` 的端口映射，例如 `"18080:8080"`，反代也改成对应端口。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/rooms` | 创建房间 `{ nickname }` |
| POST | `/api/rooms/{code}/join` | 加入房间 `{ nickname }` |
| GET | `/api/rooms/{code}` | 房间快照（`Authorization: Bearer <token>`） |
| POST | `/api/rooms/{code}/start` | 房主开始 |
| POST | `/api/rooms/{code}/rounds` | 记一局 `{ scores: { player_id: delta } }` |
| DELETE | `/api/rooms/{code}/rounds/last` | 撤销上一局 |
| POST | `/api/rooms/{code}/end` | 房主结束/解散 |
| WS | `/ws/rooms/{code}?token=` | 推送 `{ type: "snapshot", room }` |

## 以后接小程序

小程序只调上述接口，把 `token` 存在本地即可。微信登录可以后补，不必改记分逻辑。
