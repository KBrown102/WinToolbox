# -*- coding: utf-8 -*-
"""应用卸载模块：枚举已安装程序并调用其自带卸载程序。"""

import os
import re
import subprocess
import winreg

UNINSTALL_KEYS = [
    ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", winreg.KEY_WOW64_64KEY),
    ("HKLM32", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", winreg.KEY_WOW64_32KEY),
    ("HKCU", winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0),
]

SKIP_RELEASE_TYPES = {"security update", "update rollup", "hotfix", "servicepack"}


def _read_values(key) -> dict:
    values = {}
    index = 0
    while True:
        try:
            name, data, _type = winreg.EnumValue(key, index)
        except OSError:
            break
        values[name] = data
        index += 1
    return values


def list_installed_apps() -> list:
    """枚举注册表中登记的所有已安装程序（去重）。"""
    apps = []
    seen = set()

    for hive_name, hive, subkey, flags in UNINSTALL_KEYS:
        try:
            root = winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | flags)
        except OSError:
            continue
        try:
            try:
                sub_count = winreg.QueryInfoKey(root)[0]
            except OSError:
                sub_count = 0

            for index in range(sub_count):
                try:
                    sub_name = winreg.EnumKey(root, index)
                except OSError:
                    continue
                try:
                    with winreg.OpenKey(root, sub_name, 0, winreg.KEY_READ | flags) as child:
                        values = _read_values(child)
                except OSError:
                    continue

                display_name = values.get("DisplayName")
                if not display_name:
                    continue
                if str(values.get("SystemComponent", "0")) == "1":
                    continue
                release_type = str(values.get("ReleaseType", "") or "").strip().lower()
                if release_type in SKIP_RELEASE_TYPES:
                    continue

                uninstall_string = str(values.get("UninstallString", "") or "").strip()
                if not uninstall_string:
                    continue

                item = {
                    "name": str(display_name).strip(),
                    "version": str(values.get("DisplayVersion", "") or "").strip(),
                    "publisher": str(values.get("Publisher", "") or "").strip(),
                    "install_location": str(values.get("InstallLocation", "") or "").strip(),
                    "uninstall_string": uninstall_string,
                    "quiet_uninstall_string": str(values.get("QuietUninstallString", "") or "").strip(),
                    "install_date": str(values.get("InstallDate", "") or "").strip(),
                    "size_kb": int(values.get("EstimatedSize", 0) or 0),
                    "hive": hive_name,
                    "key_path": subkey + "\\" + sub_name,
                    "key_name": sub_name,
                }
                dedup_key = (item["name"].lower(), item["version"].lower())
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                apps.append(item)
        finally:
            try:
                winreg.CloseKey(root)
            except OSError:
                pass

    apps.sort(key=lambda a: a["name"].lower())
    return apps


def build_uninstall_command(app: dict, silent: bool = False) -> str:
    """根据注册表信息拼出卸载命令行。"""
    if silent and app.get("quiet_uninstall_string"):
        return app["quiet_uninstall_string"]

    command = (app.get("uninstall_string") or "").strip()
    if not command:
        return ""

    if "msiexec" in command.lower():
        # MsiExec.exe /I{ProductCode} -> 改为卸载
        command = re.sub(r"/I(\s*\{)", r"/X\1", command, flags=re.IGNORECASE)
        command = re.sub(r"^\s*msiexec(\.exe)?\s+/I\s*", "msiexec.exe /X ", command, flags=re.IGNORECASE)
        if silent and "/q" not in command.lower():
            command += " /qn"
        return command
    return command


def uninstall_app(app: dict, silent: bool = False) -> dict:
    """启动卸载程序（不阻塞等待，卸载过程由被调用程序自行完成）。"""
    command = build_uninstall_command(app, silent=silent)
    if not command:
        return {"ok": False, "reason": "该程序未提供可用的卸载命令", "command": ""}
    try:
        subprocess.Popen(command, shell=True, close_fds=True)
        return {"ok": True, "command": command, "reason": ""}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "command": command, "reason": str(exc)}


def open_install_location(app: dict) -> dict:
    """打开程序的安装目录（若登记了安装位置）。"""
    location = (app.get("install_location") or "").strip().strip('"')
    if not location or not os.path.isdir(location):
        return {"ok": False, "reason": "该程序未登记有效的安装目录"}
    try:
        os.startfile(location)  # noqa: S606
        return {"ok": True, "reason": ""}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": str(exc)}
