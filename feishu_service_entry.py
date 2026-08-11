from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Source distribution keeps pinned third-party packages beside the program.
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))

from local_stamp_app.engine import StampAppError
from local_stamp_app.feishu_config import FeishuSettings
from local_stamp_app.feishu_service import FeishuStampService, validate_runtime
from local_stamp_app.single_instance import SingleInstanceLock


def app_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def configure_logging(app_dir: Path) -> Path:
    log_dir = app_dir / "data" / "feishu"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "service.log"
    logging.basicConfig(
        # The Feishu SDK may include temporary WebSocket connection details in
        # INFO logs. Keep production logs at WARNING unless troubleshooting in
        # an isolated environment.
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    return log_path


def main() -> int:
    parser = argparse.ArgumentParser(description="飞书本地自动盖章长连接服务")
    parser.add_argument(
        "--check-config", action="store_true", help="只检查配置和运行环境"
    )
    args = parser.parse_args()
    app_dir = app_directory()
    log_path = configure_logging(app_dir)
    instance_lock = SingleInstanceLock(app_dir / "data" / "feishu" / "service.lock")
    try:
        settings = FeishuSettings.load(app_dir)
        validate_runtime(app_dir, settings)
        if args.check_config:
            print(f"配置检查通过。日志文件：{log_path}")
            return 0
        instance_lock.acquire()
        print("飞书盖章服务已启动。请保持此窗口运行，按 Ctrl+C 停止。")
        FeishuStampService(app_dir, settings).start()
        return 0
    except KeyboardInterrupt:
        print("\n服务已停止。")
        return 0
    except StampAppError as exc:
        logging.error("启动失败：%s", exc)
        print(f"启动失败：{exc}")
        return 1
    except Exception as exc:
        logging.exception("服务发生未处理异常")
        print(f"服务发生未处理异常：{exc}\n详情见：{log_path}")
        return 1
    finally:
        instance_lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
