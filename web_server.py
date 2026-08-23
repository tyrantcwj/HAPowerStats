# -*- coding: utf-8 -*-
"""
家庭用电监控 - Web 服务器

提供实时监控页面、HA 设备扫描导入、多插座数据查询与开关控制。
"""

import json
import os
import socket
import subprocess
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import quote

from flask import Flask, Response, jsonify, render_template, request
from flask_socketio import SocketIO, emit

import ha_client
from config_store import (
    DATA_DIR,
    STATE_FILE,
    load_devices,
    load_ha_config,
    load_mqtt_config,
    load_mysql_config,
    load_weather_config,
    remove_device,
    save_devices,
    save_ha_config,
    save_mqtt_config,
    save_mysql_config,
    save_weather_config,
    upsert_devices,
)
import reports
import weather as weather_module
from ha_client import HAClient, HAError
from storage import CSVStore, read_day_records, read_range_records

WEB_CONFIG = {
    "host": os.environ.get("WEB_HOST", "0.0.0.0"),
    "port": int(os.environ.get("WEB_PORT", "5000")),
    "debug": False,
}

app = Flask(__name__)

socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# 扫描结果缓存，避免前端反复点击时把 HA 打满
_discovery_cache = {"time": 0.0, "devices": [], "states": []}
_discovery_lock = threading.Lock()
DISCOVERY_TTL = 20

SOURCE_ROOT = os.path.dirname(os.path.abspath(__file__))
_source_update_lock = threading.Lock()
_source_update_process = None

# 趋势图范围与聚合粒度。较长周期按时间桶平均，避免返回几十万采样点。
TREND_PERIODS = {
    "live": {"label": "最近 10 分钟", "hours": 1 / 6, "bucket_seconds": 10, "max_points": 60},
    "6h": {"label": "最近 6 小时", "hours": 6, "bucket_seconds": 60, "max_points": 360},
    "24h": {"label": "最近 24 小时", "hours": 24, "bucket_seconds": 300, "max_points": 288},
    "7d": {"label": "最近 7 天", "hours": 24 * 7, "bucket_seconds": 3600, "max_points": 168},
    "30d": {"label": "最近 30 天", "hours": 24 * 30, "bucket_seconds": 21600, "max_points": 120},
}

_weather_service = weather_module.WeatherService(load_weather_config)


@app.route("/")
def index():
    return render_template("index.html")


# =============================================================================
# 源码更新
# =============================================================================

def _source_git(args: list, timeout: int = 8):
    """在源码部署目录执行 Git 命令；镜像模式没有 .git 时返回 None。"""
    git_dir = os.path.join(SOURCE_ROOT, ".git")
    if not os.path.exists(git_dir):
        return None, "当前是 Docker 镜像模式，容器内没有 Git 源码目录"
    try:
        result = subprocess.run(
            ["git"] + args,
            cwd=SOURCE_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "Git 不可用或执行超时: %s" % exc
    if result.returncode != 0:
        return None, (result.stderr or result.stdout or "Git 执行失败").strip()
    return result.stdout.strip(), ""


def _source_status():
    branch, error = _source_git(["branch", "--show-current"])
    if error:
        return {
            "available": False,
            "update_supported": False,
            "message": error,
            "update_command": "scripts/update-source.ps1 或 scripts/update-source.sh",
        }

    commit, _ = _source_git(["rev-parse", "--short", "HEAD"])
    remote, _ = _source_git(["remote", "get-url", "origin"])
    changes, _ = _source_git(["status", "--porcelain"])
    return {
        "available": True,
        "update_supported": True,
        "branch": branch or "--",
        "commit": commit or "--",
        "remote": remote or "--",
        "dirty": bool(changes),
        "message": "源码部署模式，可执行更新" if not changes else "检测到本地改动，已禁止自动更新",
        "update_command": "scripts/update-source.ps1 或 scripts/update-source.sh",
    }


@app.route("/api/system/source", methods=["GET"])
def get_source_status():
    return jsonify(_source_status())


@app.route("/api/system/source/update", methods=["POST"])
def update_source():
    """异步执行源码拉取和 Docker Compose 重建。"""
    global _source_update_process
    status = _source_status()
    if not status.get("update_supported"):
        return jsonify({
            "error": status.get("message"),
            "hint": "请在宿主机的 Git 仓库目录执行 scripts/update-source.ps1 或 scripts/update-source.sh",
        }), 400
    if status.get("dirty"):
        return jsonify({"error": "当前仓库有未提交改动，请先提交或处理后再更新"}), 409

    with _source_update_lock:
        if _source_update_process is not None and _source_update_process.poll() is None:
            return jsonify({"error": "源码更新正在进行中，请稍候"}), 409

        script = os.path.join(SOURCE_ROOT, "scripts", "update-source.ps1" if os.name == "nt" else "update-source.sh")
        if not os.path.exists(script):
            return jsonify({"error": "未找到源码更新脚本"}), 500
        command = (
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script]
            if os.name == "nt" else ["sh", script]
        )
        try:
            _source_update_process = subprocess.Popen(
                command,
                cwd=SOURCE_ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as exc:
            return jsonify({"error": "无法启动源码更新: %s" % exc}), 500

    return jsonify({"success": True, "message": "源码更新已启动，拉取完成后会自动重建容器"}), 202


# =============================================================================
# 实时数据
# =============================================================================

def _read_state() -> dict:
    try:
        if STATE_FILE.exists():
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict):
                return state
    except Exception as e:
        print("读取状态文件失败: %s" % e)
    return {}


def _realtime_payload() -> dict:
    state = _read_state()
    device_states = state.get("devices") if isinstance(state.get("devices"), dict) else {}
    aggregate = state.get("aggregate") or {
        "current_power_w": state.get("current_power_w", 0.0),
        "total_energy_kwh": state.get("total_energy_kwh", 0.0),
        "today_energy_kwh": state.get("today_energy_kwh", 0.0),
        "month_energy_kwh": state.get("month_energy_kwh", 0.0),
    }

    devices = []
    for config in load_devices():
        runtime = device_states.get(config["key"]) or {}
        devices.append({
            "key": config["key"],
            "name": config.get("name") or config["key"],
            "enabled": config.get("enabled", True),
            "model": config.get("model", ""),
            "manufacturer": config.get("manufacturer", ""),
            "energy_mode": config.get("energy_mode", "auto"),
            "standby_w": config.get("standby_w", 5.0),
            "entities": config.get("entities", {}),
            "decoders": config.get("decoders", {}),
            "has_switch": bool((config.get("entities") or {}).get("switch")),
            "available": bool(runtime.get("available")),
            "power_w": float(runtime.get("current_power_w") or 0.0),
            "total_energy_kwh": float(runtime.get("total_energy_kwh") or 0.0),
            "today_energy_kwh": float(runtime.get("today_energy_kwh") or 0.0),
            "month_energy_kwh": float(runtime.get("month_energy_kwh") or 0.0),
            "voltage_v": runtime.get("voltage_v"),
            "current_a": runtime.get("current_a"),
            "current_derived": bool(runtime.get("current_derived")),
            "device_total_kwh": runtime.get("device_total_kwh"),
            "total_basis": runtime.get("total_basis", "accumulated"),
            "power_factor": runtime.get("power_factor"),
            "frequency_hz": runtime.get("frequency_hz"),
            "switch_state": runtime.get("switch_state"),
            "energy_source": runtime.get("energy_source", "integrate"),
            "period_source": runtime.get("period_source", "computed"),
            "last_update": runtime.get("last_update"),
        })

    return {
        # 合计（老字段名保留，方便外部脚本继续用）
        "power_w": float(aggregate.get("current_power_w") or 0.0),
        "total_energy_kwh": float(aggregate.get("total_energy_kwh") or 0.0),
        "today_energy_kwh": float(aggregate.get("today_energy_kwh") or 0.0),
        "month_energy_kwh": float(aggregate.get("month_energy_kwh") or 0.0),
        "device_count": len(devices),
        "online_count": sum(1 for d in devices if d["available"]),
        "devices": devices,
        "weather": state.get("weather"),
        "last_update": state.get("last_update") or datetime.now().isoformat(),
    }


@app.route("/api/realtime")
def get_realtime_data():
    return jsonify(_realtime_payload())


@app.route("/api/trend")
def get_trend_data():
    """返回按时间桶压缩后的功率趋势，供 6 小时至 30 天图表使用。"""
    period = (request.args.get("period") or "live").strip().lower()
    spec = TREND_PERIODS.get(period)
    if not spec:
        return jsonify({"error": "不支持的趋势周期"}), 400

    now = datetime.now()
    cutoff = now - timedelta(hours=spec["hours"])
    records = read_range_records(cutoff.date(), now.date())
    buckets = {}
    device_names = {}

    for record in records:
        try:
            moment = datetime.strptime(str(record.get("timestamp"))[:19], "%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError):
            continue
        if moment < cutoff:
            continue

        key = record.get("device_key") or "unknown"
        device_names[key] = record.get("device_name") or key
        bucket = int(time.mktime(moment.timetuple()) // spec["bucket_seconds"]) * spec["bucket_seconds"]
        entry = buckets.setdefault(bucket, {}).setdefault(key, {"sum": 0.0, "count": 0})
        entry["sum"] += float(record.get("power_w") or 0.0)
        entry["count"] += 1

    points = []
    for bucket in sorted(buckets):
        devices = {}
        total = 0.0
        for key, entry in buckets[bucket].items():
            power = entry["sum"] / entry["count"] if entry["count"] else 0.0
            devices[key] = round(power, 2)
            total += power
        points.append({
            "timestamp": datetime.fromtimestamp(bucket).isoformat(),
            "power_w": round(total, 2),
            "values": {"__total__": round(total, 2), **devices},
        })

    if len(points) > spec["max_points"]:
        stride = len(points) / spec["max_points"]
        points = [points[int(index * stride)] for index in range(spec["max_points"])]

    return jsonify({
        "period": period,
        "label": spec["label"],
        "bucket_seconds": spec["bucket_seconds"],
        "device_names": device_names,
        "points": points,
    })


# =============================================================================
# 历史数据
# =============================================================================

def _aggregate_records(records: list) -> list:
    """把同一时刻的多设备记录合并成一条合计记录。"""
    buckets = {}
    for record in records:
        bucket = buckets.setdefault(record["timestamp"], {
            "timestamp": record["timestamp"],
            "power_w": 0.0,
            "total_energy_kwh": 0.0,
            "device_count": 0,
        })
        bucket["power_w"] += record.get("power_w") or 0.0
        bucket["total_energy_kwh"] += record.get("total_energy_kwh") or 0.0
        bucket["device_count"] += 1
    return [buckets[k] for k in sorted(buckets)]


@app.route("/api/history")
def get_history_data():
    date_str = request.args.get("date", datetime.now().strftime("%Y-%m-%d"))
    device_key = (request.args.get("device") or "").strip()
    if device_key in ("all", "__all__"):
        device_key = ""
    try:
        query_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "日期格式错误，请使用 YYYY-MM-DD"}), 400

    records = read_day_records(query_date, device_key or None)
    devices_in_day = []
    seen = set()
    for record in records:
        key = record.get("device_key")
        if key and key not in seen:
            seen.add(key)
            devices_in_day.append({"key": key, "name": record.get("device_name") or key})

    if device_key:
        rows = [
            {
                "timestamp": r["timestamp"],
                "power_w": r.get("power_w") or 0.0,
                "total_energy_kwh": r.get("total_energy_kwh") or 0.0,
                "voltage_v": r.get("voltage_v"),
                "current_a": r.get("current_a"),
            }
            for r in records
        ]
    else:
        rows = _aggregate_records(records)

    return jsonify({
        "date": date_str,
        "device": device_key,
        "devices": devices_in_day,
        "records": rows,
        "count": len(rows),
    })


@app.route("/api/dates")
def get_available_dates():
    year = request.args.get("year", datetime.now().year, type=int)
    month = request.args.get("month", datetime.now().month, type=int)
    return jsonify({"dates": CSVStore(DATA_DIR).available_dates(year, month)})


@app.route("/api/export")
def export_report():
    """导出 CSV 或含图表的 xlsx 报表。"""
    report_type = (request.args.get("type") or "sessions").strip()
    if report_type not in reports.REPORT_TYPES:
        return jsonify({"error": "未知的报表类型"}), 400
    export_format = (request.args.get("format") or "csv").strip().lower()
    if export_format not in ("csv", "xlsx"):
        return jsonify({"error": "导出格式仅支持 csv 或 xlsx"}), 400

    device_key = (request.args.get("device") or "").strip()
    if device_key in ("all", "__all__"):
        device_key = ""

    today = datetime.now().date()
    end_text = (request.args.get("end") or "").strip()
    start_text = (request.args.get("start") or "").strip()
    single_day = (request.args.get("date") or "").strip()
    if single_day and not start_text and not end_text:
        # 兼容老的单日导出链接
        start_text = end_text = single_day
    try:
        end_date = datetime.strptime(end_text, "%Y-%m-%d").date() if end_text else today
        start_date = datetime.strptime(start_text, "%Y-%m-%d").date() if start_text else end_date
    except ValueError:
        return jsonify({"error": "日期格式错误，请使用 YYYY-MM-DD"}), 400
    if start_date > end_date:
        start_date, end_date = end_date, start_date
    if (end_date - start_date).days > 366:
        return jsonify({"error": "时间跨度最多一年"}), 400

    def _number(name, default, minimum, maximum):
        try:
            value = float(request.args.get(name))
        except (TypeError, ValueError):
            return default
        return min(max(value, minimum), maximum)

    interval = int(_number("interval", 0, 0, 86400))
    price = _number("price", 0.0, 0.0, 100.0)
    standby_w = _number("standby", reports.DEFAULT_STANDBY_W, 0.0, 10000.0)
    min_minutes = _number("min_minutes", reports.DEFAULT_MIN_MINUTES, 0.0, 1440.0)
    merge_minutes = _number("merge_minutes", reports.DEFAULT_MERGE_MINUTES, 0.0, 1440.0)

    records = read_range_records(start_date, end_date, device_key or None)
    if not records:
        return jsonify({"error": "该时间段没有数据"}), 404

    # 每个插座可以有自己的启动判定功率；查询串里显式传了就以传的为准
    thresholds = {}
    if request.args.get("standby") is None:
        thresholds = {
            d["key"]: d.get("standby_w", reports.DEFAULT_STANDBY_W) for d in load_devices()
        }

    device_name = ""
    if device_key:
        device_name = next((d["name"] for d in load_devices() if d["key"] == device_key), device_key)

    scope = start_date.strftime("%Y-%m-%d")
    if end_date != start_date:
        scope += "_至_" + end_date.strftime("%Y-%m-%d")
    filename_base = "%s_%s%s" % (
        reports.REPORT_LABELS[report_type], scope, ("_" + device_name) if device_name else "")
    if export_format == "xlsx":
        payload = reports.build_xlsx(
            report_type,
            records,
            interval=interval,
            price=price,
            thresholds=thresholds,
            standby_w=standby_w,
            min_minutes=min_minutes,
            merge_minutes=merge_minutes,
        )
        filename = filename_base + ".xlsx"
        mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body = reports.build_csv(
            report_type,
            records,
            interval=interval,
            price=price,
            thresholds=thresholds,
            standby_w=standby_w,
            min_minutes=min_minutes,
            merge_minutes=merge_minutes,
        )
        # 带 BOM，否则 Excel 打开中文是乱码
        payload = ("\ufeff" + body).encode("utf-8")
        filename = filename_base + ".csv"
        mimetype = "text/csv; charset=utf-8"
    return Response(
        payload,
        mimetype=mimetype,
        headers={
            "Content-Disposition": "attachment; filename=export.csv; filename*=UTF-8''" + quote(filename),
            "Content-Length": str(len(payload)),
        },
    )


# =============================================================================
# 天气
# =============================================================================

@app.route("/api/weather")
def get_weather():
    """当前天气；HA 来源会顺带把 weather 实体列表给前端选。"""
    states = []
    try:
        _devices, states = _discover()
    except HAError:
        states = []
    try:
        current = _weather_service.current(states)
    except Exception as e:
        return jsonify({"error": "获取天气失败: %s" % e}), 502
    return jsonify({
        "weather": current,
        "config": load_weather_config(),
        "entities": weather_module.list_ha_weather_entities(states),
    })


@app.route("/api/config/weather", methods=["GET"])
def get_weather_config_api():
    return jsonify(load_weather_config())


@app.route("/api/config/weather", methods=["POST"])
def save_weather_config_api():
    data = request.get_json(silent=True) or {}
    try:
        config = save_weather_config(data)
        _weather_service.cache_time = 0.0
        return jsonify({"success": True, "config": config, "message": "天气设置已保存"})
    except Exception as e:
        return jsonify({"error": "保存失败: %s" % e}), 500


# =============================================================================
# HA 连接配置（只要地址 + 令牌）
# =============================================================================

def _client_from_request(data: dict) -> HAClient:
    """优先用表单里填的，令牌留空则沿用已保存的。"""
    current = load_ha_config()
    url = (data.get("url") or "").strip() or current.get("url", "")
    token = (data.get("token") or "").strip() or current.get("token", "")
    return HAClient(url, token)


@app.route("/api/config/ha", methods=["GET"])
def get_ha_config_api():
    config = load_ha_config()
    return jsonify({
        "url": config.get("url", ""),
        "token_set": bool(config.get("token")),
    })


@app.route("/api/config/ha", methods=["POST"])
def save_ha_config_api():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "HA 地址不能为空"}), 400
    current = load_ha_config()
    token = (data.get("token") or "").strip() or current.get("token", "")
    if not token:
        return jsonify({"error": "请填写访问令牌"}), 400
    try:
        save_ha_config(data)
        with _discovery_lock:
            _discovery_cache["time"] = 0.0
        return jsonify({"success": True, "message": "已保存，现在可以扫描插座设备了"})
    except Exception as e:
        return jsonify({"error": "保存失败: %s" % e}), 500


@app.route("/api/config/ha/test", methods=["POST"])
def test_ha_connection():
    data = request.get_json(silent=True) or {}
    client = _client_from_request(data)
    if not client.url:
        return jsonify({"error": "HA 地址不能为空"}), 400
    if not client.token:
        return jsonify({"error": "访问令牌不能为空"}), 400
    try:
        info = client.api_info()
        return jsonify({
            "success": True,
            "message": "连接成功！HA 版本: %s" % (info.get("version") or "未知"),
        })
    except HAError as e:
        return jsonify({"error": str(e)})


# =============================================================================
# 设备扫描与导入
# =============================================================================

def _discover(force: bool = False, data: dict = None):
    """扫描 HA 里的计量插座，20 秒内复用缓存。"""
    with _discovery_lock:
        fresh = (time.time() - _discovery_cache["time"]) < DISCOVERY_TTL
        if fresh and not force and _discovery_cache["devices"]:
            return _discovery_cache["devices"], _discovery_cache["states"]

        client = _client_from_request(data or {})
        states = client.get_states()
        devices = ha_client.discover_devices(client, states)
        _discovery_cache.update({"time": time.time(), "devices": devices, "states": states})
        return devices, states


def _new_roles(discovered: dict, saved: dict) -> list:
    """已导入的插座这次扫描又多认出哪些参数（比如新支持的小米解包）。"""
    saved_entities = saved.get("entities") or {}
    saved_decoders = saved.get("decoders") or {}
    new_roles = []

    for role, entity_id in (discovered.get("entities") or {}).items():
        if saved_entities.get(role) != entity_id and not saved_decoders.get(role):
            new_roles.append(role)

    for role, decoder in (discovered.get("decoders") or {}).items():
        if saved_entities.get(role):
            continue
        current = saved_decoders.get(role) or {}
        if (current.get("entity_id"), current.get("spec")) != (decoder.get("entity_id"), decoder.get("spec")):
            new_roles.append(role)

    order = list(ha_client.ROLE_LABELS.keys())
    return sorted(set(new_roles), key=lambda r: order.index(r) if r in order else 99)


@app.route("/api/ha/discover", methods=["GET", "POST"])
def discover_ha_devices():
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force")) or request.args.get("force") == "1"
    try:
        devices, _states = _discover(force=force, data=data)
    except HAError as e:
        return jsonify({"error": str(e)}), 400

    configured = {d["key"]: d for d in load_devices()}
    result = []
    for device in devices:
        item = dict(device)
        saved = configured.get(device["key"])
        item["added"] = saved is not None
        item["new_roles"] = _new_roles(device, saved) if saved else []
        item["needs_update"] = bool(item["new_roles"])
        result.append(item)

    return jsonify({
        "devices": result,
        "count": len(result),
        "added_count": sum(1 for d in result if d["added"]),
        "update_count": sum(1 for d in result if d["needs_update"]),
        "role_labels": ha_client.ROLE_LABELS,
    })


@app.route("/api/ha/entities")
def list_ha_entities():
    """给「手动改绑实体」的下拉框用。"""
    role = (request.args.get("role") or "power").strip()
    if role not in ha_client.ALL_ROLES:
        return jsonify({"error": "未知的实体类型: %s" % role}), 400
    try:
        _devices, states = _discover()
    except HAError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"role": role, "entities": ha_client.list_entities_by_role(states, role)})


@app.route("/api/devices", methods=["GET"])
def get_devices_api():
    payload = _realtime_payload()
    return jsonify({"devices": payload["devices"], "role_labels": ha_client.ROLE_LABELS})


@app.route("/api/devices", methods=["POST"])
def save_devices_api():
    data = request.get_json(silent=True) or {}
    raw_devices = data.get("devices")
    if not isinstance(raw_devices, list):
        return jsonify({"error": "参数格式错误"}), 400
    try:
        devices = save_devices(raw_devices)
        return jsonify({"success": True, "devices": devices, "message": "已保存 %d 个插座" % len(devices)})
    except Exception as e:
        return jsonify({"error": "保存失败: %s" % e}), 500


@app.route("/api/devices/import", methods=["POST"])
def import_devices_api():
    """勾选扫描结果后一键导入：功率 / 电量 / 电压等实体自动绑定。"""
    data = request.get_json(silent=True) or {}
    keys = data.get("keys")
    if not isinstance(keys, list) or not keys:
        return jsonify({"error": "请先勾选要导入的插座"}), 400

    try:
        devices, _states = _discover(data=data)
    except HAError as e:
        return jsonify({"error": str(e)}), 400

    by_key = {d["key"]: d for d in devices}
    selected = []
    missing = []
    for key in keys:
        device = by_key.get(key)
        if not device:
            missing.append(key)
            continue
        selected.append({
            "key": device["key"],
            "name": device.get("name") or device["key"],
            "model": device.get("model", ""),
            "manufacturer": device.get("manufacturer", ""),
            "entities": device.get("entities", {}),
            "decoders": device.get("decoders", {}),
            "energy_mode": "auto",
            "enabled": True,
        })

    if not selected:
        return jsonify({"error": "所选设备已不在扫描结果里，请重新扫描"}), 400

    saved = upsert_devices(selected)
    message = "已导入 %d 个插座，采集程序会在下个周期自动生效" % len(selected)
    if missing:
        message += "（%d 个未找到已跳过）" % len(missing)
    return jsonify({"success": True, "devices": saved, "message": message})


@app.route("/api/devices/<path:key>", methods=["DELETE"])
def delete_device_api(key):
    devices = remove_device(key)
    return jsonify({"success": True, "devices": devices, "message": "已移除该插座"})


# =============================================================================
# 插座开关（直接调用 HA 服务）
# =============================================================================

@app.route("/api/switch", methods=["POST"])
def control_switch():
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    device_key = (data.get("device_key") or data.get("switch_id") or "").strip()
    if action not in ("on", "off"):
        return jsonify({"error": "无效的操作"}), 400

    device = next((d for d in load_devices() if d["key"] == device_key), None)
    if not device:
        return jsonify({"error": "未找到该插座"}), 404

    entity_id = (device.get("entities") or {}).get("switch")
    if not entity_id:
        return jsonify({"error": "该插座没有绑定开关实体"}), 400

    ha_config = load_ha_config()
    client = HAClient(ha_config.get("url"), ha_config.get("token"))
    domain = entity_id.split(".")[0]
    service = "turn_on" if action == "on" else "turn_off"
    try:
        client.call_service(domain, service, {"entity_id": entity_id})
        return jsonify({"success": True, "action": action, "device_key": device_key})
    except HAError as e:
        return jsonify({"error": str(e)}), 502


# =============================================================================
# MQTT / MySQL 配置
# =============================================================================

@app.route("/api/config/mqtt", methods=["GET"])
def get_mqtt_config_api():
    config = load_mqtt_config()
    return jsonify({
        "broker": config.get("broker", ""),
        "port": config.get("port", 1883),
        "username": config.get("username", ""),
        "password_set": bool(config.get("password")),
        "client_id": config.get("client_id", "home_electricity_monitor"),
    })


@app.route("/api/config/mqtt", methods=["POST"])
def save_mqtt_config_api():
    data = request.get_json(silent=True) or {}
    try:
        save_mqtt_config(data)
        return jsonify({"success": True, "message": "配置已保存，重启程序后生效"})
    except Exception as e:
        return jsonify({"error": "保存失败: %s" % e}), 500


@app.route("/api/config/mqtt/test", methods=["POST"])
def test_mqtt_connection():
    data = request.get_json(silent=True) or {}
    current = load_mqtt_config()
    broker = (data.get("broker") or "").strip()
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip() or current.get("password", "")
    try:
        port = int(data.get("port") or 1883)
    except (TypeError, ValueError):
        port = 1883

    if not broker:
        return jsonify({"error": "服务器地址不能为空"}), 400

    try:
        import paho.mqtt.client as mqtt

        socket.create_connection((broker, port), timeout=5).close()
        connected = {"ok": False, "rc": None}

        def on_connect(client, userdata, flags, rc):
            connected["ok"] = rc == 0
            connected["rc"] = rc
            client.disconnect()

        test_client = mqtt.Client(client_id="hapowerstats_test", protocol=mqtt.MQTTv311)
        test_client.on_connect = on_connect
        if username:
            test_client.username_pw_set(username, password)
        test_client.connect(broker, port, keepalive=30)
        test_client.loop_start()
        deadline = time.time() + 5
        while time.time() < deadline and connected["rc"] is None:
            time.sleep(0.1)
        test_client.loop_stop()
        try:
            test_client.disconnect()
        except Exception:
            pass

        if connected["ok"]:
            return jsonify({"success": True, "message": "连接成功"})
        if connected["rc"] == 4:
            return jsonify({"error": "用户名或密码错误"})
        if connected["rc"] is None:
            return jsonify({"error": "MQTT 握手超时"})
        return jsonify({"error": "连接失败，返回码: %s" % connected["rc"]})
    except TimeoutError:
        return jsonify({"error": "连接超时，请检查服务器地址和端口"})
    except Exception as e:
        error_msg = str(e)
        if "timed out" in error_msg.lower():
            return jsonify({"error": "连接超时，请检查服务器地址和端口"})
        if "refused" in error_msg.lower():
            return jsonify({"error": "连接被拒绝，请检查服务器是否运行"})
        return jsonify({"error": "连接失败: %s" % error_msg})


@app.route("/api/config/mysql", methods=["GET"])
def get_mysql_config_api():
    config = load_mysql_config()
    return jsonify({
        "host": config.get("host", ""),
        "port": config.get("port", 3306),
        "database": config.get("database", "electricity_monitor"),
        "user": config.get("user", ""),
        "password_set": bool(config.get("password")),
    })


@app.route("/api/config/mysql", methods=["POST"])
def save_mysql_config_api():
    data = request.get_json(silent=True) or {}
    host = (data.get("host") or "").strip()
    database = (data.get("database") or "electricity_monitor").strip()
    user = (data.get("user") or "").strip()
    if not host or not database or not user:
        return jsonify({"error": "请填写数据库地址、数据库名和用户名"}), 400
    try:
        save_mysql_config(data)
        return jsonify({"success": True, "message": "配置已保存，重启程序后生效"})
    except Exception as e:
        return jsonify({"error": "保存失败: %s" % e}), 500


@app.route("/api/config/mysql/test", methods=["POST"])
def test_mysql_connection():
    data = request.get_json(silent=True) or {}
    current = load_mysql_config()
    host = (data.get("host") or "").strip()
    database = (data.get("database") or "").strip()
    user = (data.get("user") or "").strip()
    password = (data.get("password") or "").strip() or current.get("password", "")
    try:
        port = int(data.get("port") or 3306)
    except (TypeError, ValueError):
        port = 3306

    if not host or not database or not user:
        return jsonify({"error": "请填写完整信息"}), 400

    try:
        import pymysql

        conn = pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            charset="utf8mb4",
            connect_timeout=5,
        )
        conn.close()
        return jsonify({"success": True, "message": "连接成功！"})
    except ImportError:
        return jsonify({"error": "请先安装 pymysql: pip install pymysql"})
    except Exception as e:
        error_msg = str(e)
        if "Unknown database" in error_msg:
            return jsonify({"error": "数据库 '%s' 不存在，请先手动创建" % database})
        if "Access denied" in error_msg:
            return jsonify({"error": "用户名或密码错误"})
        if "Connection refused" in error_msg:
            return jsonify({"error": "连接被拒绝，请检查 MySQL 是否运行"})
        return jsonify({"error": "连接失败: %s" % error_msg})


# =============================================================================
# WebSocket
# =============================================================================

@socketio.on("connect")
def handle_connect():
    emit("data_update", _realtime_payload())


@socketio.on("request_data")
def handle_request_data():
    emit("data_update", _realtime_payload())


def start_web_server():
    print("Web 服务器启动: http://localhost:%s" % WEB_CONFIG["port"])
    socketio.run(
        app,
        host=WEB_CONFIG["host"],
        port=WEB_CONFIG["port"],
        debug=WEB_CONFIG["debug"],
        allow_unsafe_werkzeug=True,
    )


def run_web_server_thread():
    web_thread = threading.Thread(target=start_web_server, daemon=True)
    web_thread.start()
    return web_thread


if __name__ == "__main__":
    start_web_server()
