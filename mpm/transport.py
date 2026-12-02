"""Cầu nối tới WMS: mở Chrome thật bằng Playwright, người dùng tự đăng nhập + chọn kho,
app gọi API ngay trong trang đã đăng nhập (dùng phiên sẵn có, không copy cookie sang Python).
Mọi lệnh Playwright chạy trong 1 thread riêng (Playwright sync API không dùng chéo thread)."""
from __future__ import annotations

import json
import os
import queue
import random
import sys
import threading
import time
from concurrent.futures import Future

from . import WMS_ORIGIN

KHO_JS = "() => { const e = document.querySelector('.whs-select .ssc-select-single-value'); return e ? e.textContent.trim() : null; }"
FETCH_JS = """
async ({url, method, body, csrf}) => {
  const headers = {'accept': 'application/json, text/plain, */*', 'x-cctv-tenant-id': 'WMS'};
  if (csrf) headers['x-csrftoken'] = csrf;
  const opts = {method, headers, credentials: 'include'};
  if (method === 'POST') { headers['content-type'] = 'application/json;charset=UTF-8'; opts.body = JSON.stringify(body); }
  const res = await fetch(url, opts);
  return {status: res.status, text: await res.text()};
}
"""


def find_browsers() -> list:
    """Tìm chrome.exe / msedge.exe đã cài trên Windows (thư mục chuẩn + registry App Paths)."""
    out = []
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if not base:
            continue
        for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            p = os.path.join(base, rel)
            if os.path.exists(p):
                out.append(p)
    try:
        import winreg
        for exe in ("chrome.exe", "msedge.exe"):
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                        p = winreg.QueryValue(k, None)
                        if p and os.path.exists(p):
                            out.append(p)
                except OSError:
                    pass
    except ImportError:
        pass
    return list(dict.fromkeys(out))


class WmsError(Exception):
    pass


class RateLimited(WmsError):
    """HTTP 403/429: nhiều khả năng bị chống crawler chặn — dừng, không tự gọi lại."""


class WmsSession:
    def __init__(self, profile_dir, csrf_cookie="csrftoken", min_gap_ms=350, jitter_ms=250, browser_path=""):
        self.profile_dir = str(profile_dir)
        self.browser_path = browser_path
        self.csrf_cookie = csrf_cookie
        self.min_gap = min_gap_ms / 1000
        self.jitter = jitter_ms / 1000
        self._q: queue.Queue = queue.Queue()
        self._thread = None
        self._pw = None
        self._ctx = None
        self._page = None
        self._last = 0.0

    # ---- thread ----
    def _ensure_thread(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="wms-playwright", daemon=True)
            self._thread.start()

    def _run(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        while True:
            item = self._q.get()
            if item is None:
                break
            fn, fut = item
            try:
                fut.set_result(fn())
            except BaseException as e:  # noqa: BLE001
                fut.set_exception(e)
        try:
            if self._ctx:
                self._ctx.close()
            self._pw.stop()
        except Exception:
            pass

    def submit(self, fn) -> Future:
        self._ensure_thread()
        fut: Future = Future()
        self._q.put((fn, fut))
        return fut

    def call(self, fn, timeout=180):
        return self.submit(fn).result(timeout)

    # ---- phiên ----
    def connect(self):
        return self.call(self._do_connect, 120)

    def _do_connect(self):
        if self._ctx:
            return
        attempts = []
        if self.browser_path:
            attempts.append(("path", self.browser_path))
        attempts += [("path", p) for p in find_browsers()]
        attempts += [("channel", "chrome"), ("channel", "msedge")]
        if not getattr(sys, "frozen", False):  # chạy từ mã nguồn: cho phép Chromium của Playwright (playwright install chromium)
            attempts.append(("bundled", ""))
        errors = []
        for kind, val in attempts:
            try:
                kw = dict(user_data_dir=self.profile_dir, headless=False, no_viewport=True)
                if kind == "path":
                    kw["executable_path"] = val
                elif kind == "channel":
                    kw["channel"] = val
                self._ctx = self._pw.chromium.launch_persistent_context(**kw)
                break
            except Exception as e:  # noqa: BLE001
                first = (str(e).strip().splitlines() or [repr(e)])[0][:220]
                errors.append(f"- {val or 'Chromium kèm Playwright'}: {first}")
        if not self._ctx:
            raise WmsError("Không mở được Chrome/Edge. Đã thử:\n" + "\n".join(errors) +
                           "\n\nHãy nhập đường dẫn chrome.exe hoặc msedge.exe trong Setting → Chung → Đường dẫn trình duyệt.")
        self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        self._page.goto(WMS_ORIGIN, wait_until="domcontentloaded", timeout=60000)

    def status_async(self) -> Future:
        return self.submit(self._do_status)

    def status(self) -> dict:
        return self.call(self._do_status, 30)

    def _do_status(self) -> dict:
        if not self._ctx:
            return {"connected": False, "logged_in": False, "kho": None}
        try:
            pages = [p for p in self._ctx.pages if not p.is_closed()]
            if not pages:
                self._ctx = None
                return {"connected": False, "logged_in": False, "kho": None}
            page = next((p for p in pages if "wms.ssc.shopee.vn" in p.url), pages[0])
            self._page = page
            if "wms.ssc.shopee.vn" not in page.url:
                return {"connected": True, "logged_in": False, "kho": None}
            kho = page.evaluate(KHO_JS)
            return {"connected": True, "logged_in": bool(kho), "kho": kho}
        except Exception as e:  # noqa: BLE001
            self._ctx = None
            return {"connected": False, "logged_in": False, "kho": None, "error": str(e)}

    def close(self):
        if self._thread:
            self._q.put(None)

    # ---- gọi API (đã throttle) ----
    def request(self, method: str, path: str, body=None):
        def job():
            if not self._page:
                raise WmsError("Chưa kết nối Chrome WMS.")
            wait = self.min_gap + random.random() * self.jitter - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            csrf = next((c["value"] for c in self._ctx.cookies(WMS_ORIGIN) if c["name"] == self.csrf_cookie), "")
            try:
                res = self._page.evaluate(FETCH_JS, {"url": path, "method": method, "body": body, "csrf": csrf})
            except Exception as e:  # noqa: BLE001
                raise WmsError(f"Không gọi được API — kiểm tra đã đăng nhập WMS chưa. ({e})")
            if res["status"] in (403, 429):
                raise RateLimited(f"WMS trả HTTP {res['status']} cho {path.split('?')[0]} — có thể bị chống crawler chặn. "
                                  "Dừng và đợi vài phút rồi thử lại.")
            try:
                js = json.loads(res["text"])
            except ValueError:
                raise WmsError(f"WMS trả response không phải JSON (HTTP {res['status']}) — có thể cần đăng nhập lại.")
            if js.get("retcode") != 0:
                raise WmsError(js.get("message") or f"retcode={js.get('retcode')}")
            return js.get("data")
        return self.call(job, 120)


class PageTransport:
    def __init__(self, session: WmsSession):
        self.session = session

    def get(self, path):
        return self.session.request("GET", path)

    def post(self, path, body):
        return self.session.request("POST", path, body)
