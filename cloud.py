"""GitHub Actions entry point. Do not print credentials or SMTP responses."""
import os
import re
import sys
from pathlib import Path

import health_mailer
import monitor

READY = Path("data/mail-ready")
REQUIRED = ("QQ_EMAIL", "QQ_AUTH_CODE", "TO_EMAIL")
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

def report(message, warning=False):
    print(("::warning::" if warning else "") + message, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as f:
            print(message, file=f)
            print(file=f)

def configure_mail():
    missing = [name for name in REQUIRED if not os.getenv(name, "").strip()]
    if missing:
        report("等待邮箱配置，未发信、未推进去重记录。缺少：" + ", ".join(missing), True)
        return False
    sender = os.environ["QQ_EMAIL"].strip().lower()
    recipients = list(dict.fromkeys(x.strip().lower() for x in
                      re.split("[,，;；\n]", os.environ["TO_EMAIL"]) if x.strip()))
    if (not ADDRESS.fullmatch(sender) or not sender.endswith("@qq.com") or
            not recipients or not all(ADDRESS.fullmatch(x) for x in recipients)):
        raise ValueError("Invalid mail settings")
    os.environ.update(QQ_EMAIL=sender, TO_EMAIL=", ".join(recipients))
    report(f"邮箱配置已提供，收件地址数量：{len(recipients)}。")
    return True

def check_sources():
    good = True
    for name, fetch in [("公告", monitor.fetch_announcements), ("华语广场", monitor.fetch_square_posts)]:
        try:
            items = fetch()
            report(f"{name}：读取 {len(items)} 条。")
        except Exception as exc:
            code = getattr(exc.__cause__, "code", None)
            detail = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
            report(f"{name}：读取失败（{detail}）。", True)
            good = False
    return 0 if good else 1

def run(mode):
    if mode == "check":
        return check_sources()
    if mode not in ("monitor", "health", "test"):
        raise ValueError("Unknown mode")
    if not configure_mail():
        if mode == "test":
            return 1
        return check_sources()
    if mode == "health":
        health_mailer.main()
        return 0
    if mode == "test":
        monitor.send_email([], test=True)
        report("测试邮件已获 SMTP 接收，未修改去重记录。")
        return 0
    if not monitor.STATE_FILE.is_file():
        raise RuntimeError("Missing state")
    a, s, square_ok, filter_ok = monitor.load_state()
    if not (a and s and square_ok and filter_ok):
        raise RuntimeError("Unexpected deduplication state")
    if not READY.exists():
        monitor.send_email([], test=True)
        READY.write_text("SMTP accepted initial test\n", encoding="utf-8")
        report("首次配置测试邮件已获 SMTP 接收，请检查收件箱。")
    os.environ.pop("SEND_TEST_EMAIL", None)
    return monitor.main()

if __name__ == "__main__":
    try:
        sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else "monitor"))
    except Exception as error:
        report("任务未完成，请检查数据源、邮箱授权与状态文件。错误类型：" + type(error).__name__, True)
        sys.exit(1)
