"""G8 Manual Control v2 (phase 0): gọi robot đi không tải, giao task, xem task và đổi priority task chưa chạy.

Một tiến trình, một cổng (mặc định 8000): phục vụ cả giao diện (index.html) lẫn API; không cần CORS, không cần http.server riêng.
Chỉ cần: pip install starlette uvicorn   (đã có sẵn nếu máy đã cài FastAPI)
"""
import json
import os
import time
import urllib.error
import urllib.request

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.environ.get("MC_CONFIG") or os.path.join(HERE, "config.json")


def load_config():
    with open(CONFIG_FILE, encoding="utf-8-sig") as f:
        return json.load(f)


CFG = load_config()


def J(data, status=200):
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- template {var} / {var|str}
def fill(obj, vars_):
    if isinstance(obj, dict):
        return {k: fill(v, vars_) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, vars_) for v in obj]
    if isinstance(obj, str) and obj.startswith("{") and obj.endswith("}") and obj.count("{") == 1:
        name, _, cast = obj[1:-1].partition("|")
        if name not in vars_:
            raise KeyError(f"thiếu biến {name}")
        v = vars_[name]
        return str(v) if cast == "str" else v
    return obj


def dig(js, path):
    for p in [x for x in (path or "").split(".") if x]:
        if isinstance(js, dict):
            js = js.get(p)
        else:
            return None
    return js


def pick(item, names):
    low = {str(k).strip().lower(): v for k, v in item.items()}
    for n in names:
        v = low.get(n.lower())
        if v not in (None, ""):
            return v
    return ""


# ---------------------------------------------------------------- gọi ICS (urllib, không cần requests)
def ics_post(path, body):
    c = CFG["ics"]
    url = c["base_url"].rstrip("/") + path
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json;charset=UTF-8"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # bỏ qua proxy hệ thống (mạng nội bộ)
    t0 = time.time()
    try:
        with opener.open(req, timeout=float(c.get("timeout_sec", 5))) as r:
            raw = r.read().decode("utf-8", "replace")
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode("utf-8", "replace"), e.code
    except Exception as e:
        return {"ok": False, "error": f"Network: {type(e).__name__}: {e}", "url": url, "request": body, "ms": int((time.time() - t0) * 1000)}
    try:
        js = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return {"ok": False, "error": f"Response không phải JSON (HTTP {status})", "raw": raw[:500], "url": url, "request": body, "http": status}
    return {"ok": status == 200, "http": status, "json": js, "url": url, "request": body, "raw": raw[:2000],
            "ms": int((time.time() - t0) * 1000), "error": "" if status == 200 else f"HTTP {status}"}


def business_ok(res, ok_code=1000):
    if not res.get("ok"):
        return False, res.get("error") or "error"
    code = (res.get("json") or {}).get("code")
    if code != ok_code:
        return False, f"ICS code {code}: {(res.get('json') or {}).get('desc') or (res.get('json') or {}).get('message') or ''}".strip()
    return True, ""


def timestamp():
    return time.strftime("%Y%m%d%H%M%S")


# ---------------------------------------------------------------- API
async def api_config(request: Request):
    return J({"robots": CFG["robots"], "system_template": CFG["system_template"], "default_priority": CFG["default_priority"],
              "priority_options": CFG["priority_options"], "update_priority": CFG["update_priority"],
              "ics": CFG["ics"]["base_url"]})


async def api_task(request: Request):
    """kind: no_load (robot, dest) | with_load (robot hoặc rỗng = hệ thống tự chọn, start, dest)."""
    try:
        p = await request.json()
    except Exception:
        return J({"ok": False, "error": "Invalid JSON"}, 400)
    kind, robot = p.get("kind"), (p.get("robot") or "").strip()
    start, dest = str(p.get("start") or "").strip(), str(p.get("dest") or "").strip()
    try:
        prio = int(p.get("priority", CFG["default_priority"]))
    except (TypeError, ValueError):
        return J({"ok": False, "error": "priority không hợp lệ"}, 400)
    if kind not in ("no_load", "with_load") or not dest or (kind == "with_load" and not start):
        return J({"ok": False, "error": "Thiếu điểm đi/đến"}, 400)
    if robot and robot not in CFG["robots"]:
        return J({"ok": False, "error": f"Robot không có trong config: {robot}"}, 400)
    if kind == "no_load" and not robot:
        return J({"ok": False, "error": "Gọi robot không tải phải chọn robot"}, 400)
    template = CFG["robots"][robot][kind] if robot else CFG["system_template"]
    detail = {"taskPath": dest if kind == "no_load" else f"{start},{dest}", "shelfNumber": ""}
    if robot:
        detail["deviceNum"] = robot
    order_id = f"Manual_{'NoLoad' if kind == 'no_load' else 'WithLoad'}_{timestamp()}"
    body = {"modelProcessCode": template, "priority": prio, "fromSystem": CFG["add_task"]["from_system"], "orderId": order_id,
            "taskOrderDetail": [detail]}
    res = ics_post(CFG["add_task"]["path"], body)
    ok, err = business_ok(res, CFG["add_task"].get("ok_code", 1000))
    return J({"ok": ok, "error": err, "order_id": order_id, "template": template, "request": body, "response": res.get("json"),
              "ms": res.get("ms")}, 200)


def _std(item):
    f = CFG["task_list"]["fields"]
    t = {k: pick(item, names) for k, names in f.items()}
    for k in ("order_id", "order_number", "task_id"):
        v = str(t.get(k) or "").strip()
        t[k] = "" if (not v or set(v) <= set("-_ ")) else v          # "------" = task tạo tay trên RCS, coi như không có mã
    try:
        t["status"] = int(t["status"])
    except (TypeError, ValueError):
        t["status"] = None
    return t


def fetch_tasks():
    tl = CFG["task_list"]
    page, out, calls = 1, [], 0
    while True:
        vars_ = {"area_id": CFG["ics"]["area_id"], "status_filter": tl["status_filter"], "page": page, "page_size": tl["page_size"]}
        res = ics_post(tl["path"], fill(tl["body"], vars_))
        calls += 1
        ok, err = business_ok(res)
        if not ok:
            return False, [], err, res
        for it in (dig(res["json"], tl["list_path"]) or []):
            if isinstance(it, dict):
                out.append(_std(it))
        try:
            total = int(dig(res["json"], tl.get("total_pages_path")) or 1)
        except (TypeError, ValueError):
            total = 1
        if page >= total or page >= int(tl.get("max_pages", 20)):
            break
        page += 1
    return True, out, "", res


async def api_tasks(request: Request):
    ok, tasks, err, last = fetch_tasks()
    if not ok:
        return J({"ok": False, "error": err, "debug": {k: last.get(k) for k in ("url", "request", "raw", "http")}}, 200)
    tl = CFG["task_list"]
    labels, pend_s, run_s = tl["status_labels"], tl["pending_statuses"], tl["running_statuses"]
    pending, running = [], []
    for t in tasks:
        t["status_label"] = labels.get(str(t["status"]), str(t["status"]))
        key = t["order_id"]
        if t["status"] in run_s or (t.get("device") and t["status"] not in pend_s):
            t["can_change"] = False
            t["reason"] = "Running - không đổi priority"
            running.append(t)
        elif t["status"] in pend_s:
            t["can_change"] = bool(key)
            t["reason"] = "" if key else "Task tạo tay (không có OrderId) - đổi trên RCS"
            pending.append(t)
    return J({"ok": True, "pending": pending, "running": running, "now": time.time()})


async def api_priority(request: Request):
    try:
        p = await request.json()
    except Exception:
        return J({"ok": False, "error": "Invalid JSON"}, 400)
    up = CFG["update_priority"]
    order_id = str(p.get("order_id") or "").strip()
    try:
        score = int(p.get("score"))
    except (TypeError, ValueError):
        return J({"ok": False, "error": "score phải là số"}, 400)
    if not order_id:
        return J({"ok": False, "error": "Task không có OrderId"}, 400)
    if not (int(up["min_score"]) <= score <= int(up["max_score"])):
        return J({"ok": False, "error": f"score phải trong {up['min_score']}..{up['max_score']}"}, 400)
    # chỉ cho đổi task chưa chạy: kiểm tra lại với RCS ngay trước khi gửi
    ok, tasks, err, _ = fetch_tasks()
    if not ok:
        return J({"ok": False, "error": "Không kiểm tra được trạng thái task: " + err})
    cur = next((t for t in tasks if t["order_id"] == order_id), None)
    if cur is None:
        return J({"ok": False, "error": "Task không còn trong danh sách (đã chạy xong/hủy?)"})
    if cur["status"] not in CFG["task_list"]["pending_statuses"]:
        return J({"ok": False, "error": "Task đã chạy, không đổi priority được"})
    res = ics_post(up["path"], fill(up["body"], {"order_id": order_id, "score": score}))
    ok, err = business_ok(res)
    return J({"ok": ok, "error": err, "request": res.get("request"), "response": res.get("json")})


async def api_test(request: Request):
    """Gọi thử task_list và trả bản thô để đối chiếu đường dẫn / tên trường."""
    ok, tasks, err, last = fetch_tasks()
    return J({"ok": ok, "error": err, "count": len(tasks), "sample": tasks[:3], "url": last.get("url"), "request": last.get("request"),
              "raw": last.get("raw")})


async def index(request: Request):
    return FileResponse(os.path.join(HERE, "index.html"), headers={"Cache-Control": "no-store"})


async def legacy_proxy(request: Request):
    """Tương thích bản cũ: forward nguyên payload sang addTask."""
    try:
        payload = await request.json()
    except Exception:
        return J({"error": "Invalid JSON payload"}, 400)
    res = ics_post(CFG["add_task"]["path"], payload)
    if not res.get("ok") and "json" not in res:
        return J({"error": res.get("error")}, 502)
    return J(res.get("json") or {}, res.get("http", 200))


app = Starlette(routes=[
    Route("/", index),
    Route("/api/config", api_config),
    Route("/api/task", api_task, methods=["POST"]),
    Route("/api/tasks", api_tasks),
    Route("/api/priority", api_priority, methods=["POST"]),
    Route("/api/test", api_test),
    Route("/proxy", legacy_proxy, methods=["POST"]),
])

if __name__ == "__main__":
    uvicorn.run(app, host=CFG["listen"]["host"], port=int(CFG["listen"]["port"]), log_level="warning")
