#!/usr/bin/env python3
"""macOS 微信多开管理工具。"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SOURCE_APP = Path("/Applications/WeChat.app")
APPLICATIONS_DIR = Path("/Applications")
BASE_BUNDLE_ID = "com.tencent.xinWeChat"
BASE_APP_NAME = "WeChat"
PLIST_BUDDY = Path("/usr/libexec/PlistBuddy")
STATE_HOME = Path(
    os.environ.get("WECHAT_MULTI_OPEN_HOME", Path.home() / ".wechat-multi-open")
).expanduser()
CONFIG_PATH = STATE_HOME / "config.json"
HISTORY_PATH = STATE_HOME / "history.jsonl"
BACKUP_DIR = STATE_HOME / "backups"


class ToolError(Exception):
    """可展示给用户的业务错误。"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def ensure_state_home() -> None:
    STATE_HOME.mkdir(parents=True, exist_ok=True)


def load_config() -> dict[str, Any]:
    ensure_state_home()
    if not CONFIG_PATH.exists():
        return {"instances": {}}
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise ToolError(f"配置文件损坏：{CONFIG_PATH}\n{exc}") from exc
    if not isinstance(data, dict):
        raise ToolError(f"配置文件格式不正确：{CONFIG_PATH}")
    data.setdefault("instances", {})
    return data


def save_config(config: dict[str, Any]) -> None:
    ensure_state_home()
    tmp_path = CONFIG_PATH.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
        f.write("\n")
    tmp_path.replace(CONFIG_PATH)


def write_history(
    action: str,
    *,
    index: int | None = None,
    alias: str | None = None,
    success: bool,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    ensure_state_home()
    record: dict[str, Any] = {
        "time": now_iso(),
        "action": action,
        "index": index,
        "alias": alias,
        "success": success,
        "message": message,
    }
    if details:
        record["details"] = details
    with HISTORY_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def format_instance_label(record: dict[str, Any]) -> str:
    alias = record.get("alias") or f"{BASE_APP_NAME}{record.get('index')}"
    return f"#{record.get('index')} {alias}"


def print_instance_context(record: dict[str, Any], *, title: str = "当前操作账号") -> None:
    app_path = Path(record["app_path"])
    container_path = Path(record["container_path"])
    print(f"\n{title}：{format_instance_label(record)}")
    print(f"- Bundle ID：{record.get('bundle_id')}")
    print(f"- 应用路径：{app_path}")
    print(f"- 数据目录：{container_path}")
    print(f"- 应用状态：{'存在' if app_path.exists() else '缺失'}")
    print(f"- 数据状态：{'存在' if container_path.exists() else '未创建'}")


def confirm_text(prompt: str, expected: str) -> bool:
    value = input(f"{prompt} 请输入 {expected} 确认：").strip()
    return value == expected


def read_int(prompt: str) -> int:
    value = input(prompt).strip()
    if not value:
        raise ToolError("没有输入实例编号，请输入列表中的编号，例如 1 或 2。")
    try:
        return int(value)
    except ValueError as exc:
        raise ToolError(f"实例编号必须是数字：{value}") from exc


def run_command(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            args,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ToolError(f"命令不存在：{args[0]}") from exc
    if check and result.returncode != 0:
        stderr = result.stderr.strip()
        stdout = result.stdout.strip()
        output = stderr or stdout or f"退出码 {result.returncode}"
        raise ToolError(f"命令执行失败：{' '.join(args)}\n{output}")
    return result


def plist_print(plist: Path, key: str) -> str | None:
    result = run_command([str(PLIST_BUDDY), "-c", f"Print :{key}", str(plist)], check=False)
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def plist_set_or_add(plist: Path, key: str, value: str) -> None:
    result = run_command(
        [str(PLIST_BUDDY), "-c", f"Set :{key} {value}", str(plist)],
        check=False,
    )
    if result.returncode == 0:
        return
    run_command([str(PLIST_BUDDY), "-c", f"Add :{key} string {value}", str(plist)])


def require_source_app() -> None:
    if not SOURCE_APP.exists():
        raise ToolError(f"找不到原版微信：{SOURCE_APP}")
    if not (SOURCE_APP / "Contents" / "Info.plist").exists():
        raise ToolError(f"原版微信结构异常，缺少 Info.plist：{SOURCE_APP}")


def require_index(index: int) -> None:
    if index < 2:
        raise ToolError("实例编号必须大于等于 2，原版微信保留为编号 1。")


def app_path_for(index: int) -> Path:
    require_index(index)
    return APPLICATIONS_DIR / f"{BASE_APP_NAME}{index}.app"


def bundle_id_for(index: int) -> str:
    require_index(index)
    return f"{BASE_BUNDLE_ID}{index}"


def container_path_for(index: int) -> Path:
    return Path.home() / "Library" / "Containers" / bundle_id_for(index)


def original_instance_record() -> dict[str, Any]:
    require_source_app()
    return {
        "index": 1,
        "alias": "主号（原版微信）",
        "app_path": str(SOURCE_APP),
        "bundle_id": BASE_BUNDLE_ID,
        "container_path": str(Path.home() / "Library" / "Containers" / BASE_BUNDLE_ID),
        "source_version": source_version(),
        "created_at": None,
        "updated_at": None,
        "last_launched_at": None,
        "is_original": True,
    }


def source_version() -> str:
    require_source_app()
    version = plist_print(SOURCE_APP / "Contents" / "Info.plist", "CFBundleShortVersionString")
    return version or "unknown"


def source_bundle_id() -> str:
    require_source_app()
    bundle_id = plist_print(SOURCE_APP / "Contents" / "Info.plist", "CFBundleIdentifier")
    return bundle_id or "unknown"


def codesign_verify(app_path: Path) -> tuple[bool, str]:
    result = run_command(
        ["codesign", "--verify", "--deep", "--strict", str(app_path)],
        check=False,
    )
    output = (result.stderr or result.stdout).strip()
    return result.returncode == 0, output


def read_registered_instances() -> dict[str, Any]:
    return load_config()["instances"]


def instance_from_config(index: int) -> dict[str, Any] | None:
    instances = read_registered_instances()
    item = instances.get(str(index))
    return item if isinstance(item, dict) else None


def build_instance_record(index: int, alias: str, created_at: str | None = None) -> dict[str, Any]:
    current_time = now_iso()
    return {
        "index": index,
        "alias": alias,
        "app_path": str(app_path_for(index)),
        "bundle_id": bundle_id_for(index),
        "container_path": str(container_path_for(index)),
        "source_version": source_version(),
        "created_at": created_at or current_time,
        "updated_at": current_time,
        "last_launched_at": None,
    }


def save_instance(record: dict[str, Any]) -> None:
    config = load_config()
    instances = config.setdefault("instances", {})
    instances[str(record["index"])] = record
    save_config(config)


def remove_instance(index: int) -> None:
    config = load_config()
    instances = config.setdefault("instances", {})
    instances.pop(str(index), None)
    save_config(config)


def copy_source_app(target: Path) -> None:
    result = run_command(["cp", "-R", str(SOURCE_APP), str(target)], check=False)
    if result.returncode != 0:
        output = (result.stderr or result.stdout).strip()
        raise ToolError(
            f"复制微信失败：{SOURCE_APP} -> {target}\n"
            f"{output}\n"
            "如果是权限问题，请确认当前用户可以写入 /Applications。"
        )


def configure_app_bundle(target: Path, index: int) -> None:
    plist = target / "Contents" / "Info.plist"
    if not plist.exists():
        raise ToolError(f"副本结构异常，缺少 Info.plist：{plist}")
    app_name = f"{BASE_APP_NAME}{index}"
    plist_set_or_add(plist, "CFBundleIdentifier", bundle_id_for(index))
    plist_set_or_add(plist, "CFBundleName", app_name)
    plist_set_or_add(plist, "CFBundleDisplayName", app_name)


def clear_extended_attributes(target: Path) -> None:
    run_command(["xattr", "-cr", str(target)])


def sign_app(target: Path) -> None:
    run_command(["codesign", "--force", "--deep", "--sign", "-", str(target)])


def best_effort_chown(target: Path) -> str | None:
    user = getpass.getuser()
    result = run_command(["chown", "-R", f"{user}:admin", str(target)], check=False)
    if result.returncode != 0:
        return (result.stderr or result.stdout).strip()
    return None


def create_or_rebuild_instance(index: int, alias: str, *, rebuild: bool = False) -> None:
    require_source_app()
    require_index(index)
    target = app_path_for(index)
    existing = instance_from_config(index)
    created_at = existing.get("created_at") if existing else None

    if target.exists() and not rebuild:
        raise ToolError(f"目标应用已存在：{target}\n如需用新版微信重建，请使用 rebuild。")

    if rebuild and target.exists():
        shutil.rmtree(target)

    if target.exists():
        raise ToolError(f"目标应用仍然存在，无法继续：{target}")

    copy_source_app(target)
    try:
        configure_app_bundle(target, index)
        clear_extended_attributes(target)
        sign_app(target)
        owner_warning = best_effort_chown(target)
        ok, verify_output = codesign_verify(target)
        if not ok:
            raise ToolError(f"签名验证失败：{target}\n{verify_output}")

        record = build_instance_record(index, alias, created_at=created_at)
        if existing and existing.get("last_launched_at"):
            record["last_launched_at"] = existing["last_launched_at"]
        save_instance(record)
        action = "rebuild" if rebuild else "create"
        message = f"{'重建' if rebuild else '创建'}实例成功：{target}"
        details: dict[str, Any] = {"app_path": str(target), "bundle_id": bundle_id_for(index)}
        if owner_warning:
            details["owner_warning"] = owner_warning
        write_history(action, index=index, alias=alias, success=True, message=message, details=details)
        print(message)
        if owner_warning:
            print(f"提示：修复所有权时出现非致命警告：{owner_warning}")
    except Exception:
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        raise


def list_instances(*, verbose: bool = True, include_original: bool = True) -> list[dict[str, Any]]:
    instances = read_registered_instances()
    records = [original_instance_record()] if include_original else []
    for raw_index, record in sorted(instances.items(), key=lambda item: int(item[0])):
        if raw_index == "1":
            continue
        if isinstance(record, dict):
            records.append(record)

    if verbose:
        if not records:
            print("还没有配置任何微信副本。")
            return records
        print("账号列表：")
        for record in records:
            app_path = Path(record["app_path"])
            container_path = Path(record["container_path"])
            status = "app存在" if app_path.exists() else "app缺失"
            data_status = "数据目录存在" if container_path.exists() else "数据目录未创建"
            original = " | 原版主号" if record.get("is_original") else ""
            print(
                f"- #{record['index']} {record.get('alias', '')} | "
                f"{record.get('bundle_id')} | {status} | {data_status} | "
                f"版本 {record.get('source_version', 'unknown')}{original}"
            )
    return records


def resolve_instance(index: int) -> dict[str, Any]:
    if index == 1:
        return original_instance_record()
    require_index(index)
    record = instance_from_config(index)
    if record:
        return record

    target = app_path_for(index)
    if target.exists():
        return build_instance_record(index, f"{BASE_APP_NAME}{index}")
    raise ToolError(f"找不到实例 #{index}。请先 create，或确认 {target} 存在。")


def launch_instance(index: int) -> None:
    record = resolve_instance(index)
    app_path = Path(record["app_path"])
    if not app_path.exists():
        raise ToolError(f"应用不存在：{app_path}\n可以使用 rebuild 重新创建。")
    result = run_command(["open", "-a", str(app_path)], check=False)
    if result.returncode != 0:
        output = (result.stderr or result.stdout).strip()
        write_history("launch", index=index, alias=record.get("alias"), success=False, message=output)
        raise ToolError(f"启动失败：{app_path}\n{output}")

    if record.get("is_original"):
        message = "已启动主号（原版微信）。"
        write_history("launch", index=index, alias=record.get("alias"), success=True, message=message)
        print(message)
        return

    config = load_config()
    instances = config.setdefault("instances", {})
    record["last_launched_at"] = now_iso()
    record["updated_at"] = now_iso()
    instances[str(index)] = record
    save_config(config)
    message = f"已启动实例 #{index}：{record.get('alias', app_path.name)}"
    write_history("launch", index=index, alias=record.get("alias"), success=True, message=message)
    print(message)


def launch_all(delay: float = 0.5, include_original: bool = False) -> None:
    if include_original:
        result = run_command(["open", "-a", str(SOURCE_APP)], check=False)
        if result.returncode == 0:
            print("已启动原版微信。")
        else:
            print(f"原版微信启动失败：{(result.stderr or result.stdout).strip()}")
        time.sleep(delay)

    records = list_instances(verbose=False, include_original=False)
    if not records:
        print("没有可启动的副本实例。")
        return
    for record in records:
        launch_instance(int(record["index"]))
        time.sleep(delay)


def rename_instance(index: int, alias: str) -> None:
    record = resolve_instance(index)
    if record.get("is_original"):
        raise ToolError("原版主号不能重命名。你可以只给副本实例设置别名。")
    record["alias"] = alias
    record["updated_at"] = now_iso()
    save_instance(record)
    message = f"已重命名实例 #{index} 为：{alias}"
    write_history("rename", index=index, alias=alias, success=True, message=message)
    print(message)


def backup_instance_data(record: dict[str, Any]) -> Path | None:
    container_path = Path(record["container_path"])
    if not container_path.exists():
        return None

    ensure_state_home()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d-%H%M%S")
    safe_alias = "".join(
        char if char.isalnum() or char in ("-", "_") else "_"
        for char in str(record.get("alias") or f"{BASE_APP_NAME}{record['index']}")
    ).strip("_")
    archive_base = BACKUP_DIR / f"wechat-{record['index']}-{safe_alias}-{timestamp}"
    archive_path = shutil.make_archive(
        str(archive_base),
        "gztar",
        root_dir=container_path.parent,
        base_dir=container_path.name,
    )
    return Path(archive_path)


def delete_instance(
    index: int,
    *,
    delete_data: bool = False,
    backup_data: bool = False,
    yes: bool = False,
) -> None:
    record = resolve_instance(index)
    if record.get("is_original"):
        raise ToolError("原版主号不能删除。删除操作只允许用于 WeChat2、WeChat3 等副本。")
    app_path = Path(record["app_path"])
    container_path = Path(record["container_path"])
    backup_path: Path | None = None

    if not yes:
        print_instance_context(record, title="准备删除的账号")
        if backup_data:
            print("- 备份策略：删除前备份数据目录")
        elif delete_data:
            print("- 备份策略：不备份，将直接删除数据目录")
        else:
            print("- 备份策略：不需要备份，数据目录会保留")

        expected = "DELETE DATA" if delete_data else "DELETE"
        if not confirm_text("这是不可自动撤销的操作。", expected):
            raise ToolError("已取消删除。")

    if backup_data:
        backup_path = backup_instance_data(record)
        if backup_path:
            print(f"数据目录已备份：{backup_path}")
        else:
            print("数据目录不存在，跳过备份。")

    if app_path.exists():
        shutil.rmtree(app_path)
    if delete_data and container_path.exists():
        shutil.rmtree(container_path)
    remove_instance(index)

    message = f"已删除实例 #{index} 的应用副本"
    if delete_data:
        message += "，并删除数据目录"
    else:
        message += "，数据目录已保留"
    details = {"backup_path": str(backup_path)} if backup_path else None
    write_history(
        "delete",
        index=index,
        alias=record.get("alias"),
        success=True,
        message=message,
        details=details,
    )
    print(message)


def doctor() -> None:
    checks: list[tuple[str, bool, str]] = []

    source_exists = SOURCE_APP.exists()
    checks.append(("原版微信", source_exists, str(SOURCE_APP)))

    plist_exists = (SOURCE_APP / "Contents" / "Info.plist").exists()
    checks.append(("Info.plist", plist_exists, str(SOURCE_APP / "Contents" / "Info.plist")))

    if source_exists and plist_exists:
        checks.append(("原版 Bundle ID", source_bundle_id() == BASE_BUNDLE_ID, source_bundle_id()))
        checks.append(("原版版本", True, source_version()))

    checks.append(("PlistBuddy", PLIST_BUDDY.exists(), str(PLIST_BUDDY)))
    checks.append(("codesign", shutil.which("codesign") is not None, shutil.which("codesign") or "未找到"))
    checks.append(("xattr", shutil.which("xattr") is not None, shutil.which("xattr") or "未找到"))
    checks.append(("open", shutil.which("open") is not None, shutil.which("open") or "未找到"))
    checks.append(("/Applications 可写", os.access(APPLICATIONS_DIR, os.W_OK), str(APPLICATIONS_DIR)))

    if source_exists:
        ok, output = codesign_verify(SOURCE_APP)
        checks.append(("原版签名验证", ok, output or "通过"))

    discovered = sorted(APPLICATIONS_DIR.glob("WeChat*.app"))
    containers = sorted((Path.home() / "Library" / "Containers").glob("com.tencent.xinWeChat*"))

    print("环境诊断：")
    failed = False
    for name, ok, detail in checks:
        mark = "OK" if ok else "FAIL"
        if not ok:
            failed = True
        print(f"- [{mark}] {name}: {detail}")

    print("\n发现的微信应用：")
    for app in discovered:
        print(f"- {app}")

    print("\n发现的微信容器：")
    for container in containers:
        print(f"- {container}")

    message = "诊断完成" if not failed else "诊断完成，但存在失败项"
    write_history("doctor", success=not failed, message=message)


def show_history(limit: int = 20) -> None:
    if not HISTORY_PATH.exists():
        print("还没有历史记录。")
        return
    lines = HISTORY_PATH.read_text(encoding="utf-8").splitlines()
    selected = lines[-limit:]
    if not selected:
        print("还没有历史记录。")
        return
    print(f"最近 {len(selected)} 条历史：")
    for line in selected:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            print(f"- 无法解析：{line}")
            continue
        status = "成功" if record.get("success") else "失败"
        index = record.get("index")
        index_text = f" #{index}" if index is not None else ""
        alias = f" {record.get('alias')}" if record.get("alias") else ""
        print(
            f"- {record.get('time')} | {record.get('action')}{index_text}{alias} | "
            f"{status} | {record.get('message')}"
        )


def choose_instance() -> int:
    records = list_instances(verbose=True)
    if not records:
        raise ToolError("还没有实例可选择。")
    index = read_int("请选择实例编号：")
    record = resolve_instance(index)
    print_instance_context(record, title="已选择账号")
    return index


def view_instances_and_maybe_select(current_index: int | None) -> int | None:
    records = list_instances(verbose=True)
    if not records:
        return current_index
    value = input("输入账号编号可切换当前账号；直接回车返回菜单：").strip()
    if not value:
        return current_index
    try:
        index = int(value)
    except ValueError as exc:
        raise ToolError(f"账号编号必须是数字：{value}") from exc
    record = resolve_instance(index)
    print_instance_context(record, title="当前账号已切换为")
    return index


def require_current_index(current_index: int | None) -> int:
    if current_index is None:
        print("当前还没有选择账号，请先选择要操作的账号。")
        return choose_instance()
    resolve_instance(current_index)
    return current_index


def print_menu_header(current_index: int | None) -> None:
    print("\n微信多开管理工具")
    if current_index is None:
        print("当前账号：未选择")
        return
    try:
        record = resolve_instance(current_index)
    except ToolError:
        print(f"当前账号：#{current_index} 不存在，请重新选择")
        return
    print(f"当前账号：{format_instance_label(record)}")
    print(f"应用路径：{record['app_path']}")


def interactive_menu() -> None:
    current_index: int | None = None
    while True:
        print_menu_header(current_index)
        print(
            "1) 选择当前账号\n"
            "2) 查看全部账号 / 切换账号\n"
            "3) 创建新账号实例\n"
            "4) 启动当前账号（未选择时会先让你选）\n"
            "5) 重建当前账号应用（仅副本）\n"
            "6) 重命名当前账号（仅副本）\n"
            "7) 删除当前账号实例（仅副本）\n"
            "8) 启动全部副本\n"
            "9) 查看操作历史\n"
            "10) 环境诊断\n"
            "0) 退出"
        )
        choice = input("请选择：").strip()
        try:
            if choice == "1":
                current_index = choose_instance()
            elif choice == "2":
                current_index = view_instances_and_maybe_select(current_index)
            elif choice == "3":
                index = read_int("实例编号，例如 2：")
                alias = input("实例别名，例如 工作号：").strip() or f"{BASE_APP_NAME}{index}"
                create_or_rebuild_instance(index, alias, rebuild=False)
                current_index = index
                print_instance_context(resolve_instance(index), title="当前账号已切换为")
            elif choice == "4":
                index = require_current_index(current_index)
                print_instance_context(resolve_instance(index), title="准备启动的账号")
                launch_instance(index)
            elif choice == "5":
                index = require_current_index(current_index)
                record = resolve_instance(index)
                if record.get("is_original"):
                    raise ToolError("原版主号不能重建。重建功能只用于 WeChat2、WeChat3 等副本。")
                print_instance_context(record, title="准备重建的账号")
                print("重建只替换应用副本，默认保留该账号的数据目录。")
                if not confirm_text("确认重建当前账号应用？", "REBUILD"):
                    raise ToolError("已取消重建。")
                alias = input(f"实例别名 [{record.get('alias', f'{BASE_APP_NAME}{index}')}]：").strip()
                create_or_rebuild_instance(
                    index,
                    alias or record.get("alias", f"{BASE_APP_NAME}{index}"),
                    rebuild=True,
                )
            elif choice == "6":
                index = require_current_index(current_index)
                record = resolve_instance(index)
                if record.get("is_original"):
                    raise ToolError("原版主号不能重命名。你可以只给副本实例设置别名。")
                print_instance_context(record, title="准备重命名的账号")
                alias = input("新别名：").strip()
                if not alias:
                    raise ToolError("别名不能为空。")
                rename_instance(index, alias)
            elif choice == "9":
                show_history()
            elif choice == "7":
                index = require_current_index(current_index)
                record = resolve_instance(index)
                if record.get("is_original"):
                    raise ToolError("原版主号不能删除。删除操作只允许用于 WeChat2、WeChat3 等副本。")
                print_instance_context(record, title="准备删除的账号")
                print("删除应用副本不会删除聊天数据；删除数据目录会清掉该账号本地数据。")
                backup_data = input("删除前是否备份数据目录？y/N：").strip().lower() == "y"
                delete_data = input("是否同时删除数据目录？y/N：").strip().lower() == "y"
                delete_instance(index, delete_data=delete_data, backup_data=backup_data)
                current_index = None
            elif choice == "8":
                include = input("是否同时启动原版微信？y/N：").strip().lower() == "y"
                launch_all(include_original=include)
            elif choice == "10":
                doctor()
            elif choice == "0":
                return
            else:
                print("无效选项。")
        except (ToolError, ValueError) as exc:
            print(f"错误：{exc}")
        except EOFError:
            print("\n输入结束，已退出。")
            return


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="macOS 微信多开管理工具")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("doctor", help="诊断当前微信和系统环境")
    subparsers.add_parser("list", help="查看已配置实例")

    create_parser = subparsers.add_parser("create", help="创建微信副本")
    create_parser.add_argument("--index", type=int, required=True, help="实例编号，例如 2")
    create_parser.add_argument("--name", required=True, help="实例别名，例如 工作号")

    rebuild_parser = subparsers.add_parser("rebuild", help="从当前原版微信重建副本")
    rebuild_parser.add_argument("--index", type=int, required=True, help="实例编号，例如 2")
    rebuild_parser.add_argument("--name", help="实例别名；不传则沿用原别名")

    launch_parser = subparsers.add_parser("launch", help="启动指定实例")
    launch_parser.add_argument("--index", type=int, required=True, help="实例编号，例如 2")

    launch_all_parser = subparsers.add_parser("launch-all", help="启动所有已配置副本")
    launch_all_parser.add_argument("--include-original", action="store_true", help="同时启动原版微信")
    launch_all_parser.add_argument("--delay", type=float, default=0.5, help="启动间隔秒数")

    rename_parser = subparsers.add_parser("rename", help="重命名实例别名")
    rename_parser.add_argument("--index", type=int, required=True, help="实例编号，例如 2")
    rename_parser.add_argument("--name", required=True, help="新别名")

    history_parser = subparsers.add_parser("history", help="查看操作历史")
    history_parser.add_argument("--limit", type=int, default=20, help="显示最近多少条")

    delete_parser = subparsers.add_parser("delete", help="删除实例")
    delete_parser.add_argument("--index", type=int, required=True, help="实例编号，例如 2")
    delete_parser.add_argument("--delete-data", action="store_true", help="同时删除容器数据目录")
    delete_parser.add_argument("--backup-data", action="store_true", help="删除前备份容器数据目录")
    delete_parser.add_argument("--yes", action="store_true", help="跳过 DELETE 确认，仅建议脚本中使用")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command is None:
            interactive_menu()
        elif args.command == "doctor":
            doctor()
        elif args.command == "list":
            list_instances()
        elif args.command == "create":
            create_or_rebuild_instance(args.index, args.name, rebuild=False)
        elif args.command == "rebuild":
            existing = instance_from_config(args.index)
            alias = args.name or (existing or {}).get("alias") or f"{BASE_APP_NAME}{args.index}"
            create_or_rebuild_instance(args.index, alias, rebuild=True)
        elif args.command == "launch":
            launch_instance(args.index)
        elif args.command == "launch-all":
            launch_all(delay=args.delay, include_original=args.include_original)
        elif args.command == "rename":
            rename_instance(args.index, args.name)
        elif args.command == "history":
            show_history(limit=args.limit)
        elif args.command == "delete":
            delete_instance(
                args.index,
                delete_data=args.delete_data,
                backup_data=args.backup_data,
                yes=args.yes,
            )
        else:
            parser.print_help()
            return 2
        return 0
    except ToolError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        command = args.command or "menu"
        write_history(command, success=False, message=str(exc))
        return 1
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
