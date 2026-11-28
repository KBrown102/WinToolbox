# -*- coding: utf-8 -*-
"""文件粉碎组件：开关就是资源管理器右键菜单的注册/移除。"""

from modules import shell_menu


class ShredderManager(object):
    def __init__(self):
        self.enabled = False
        self.message = ""

    def apply(self, section):
        wanted = bool(section.get("enabled", True))
        installed = shell_menu.is_installed()
        if wanted and installed and shell_menu.current_command() == shell_menu.command_line():
            # 已注册且指向当前这份程序：不动注册表
            self.enabled = True
            self.message = "右键菜单已就绪"
            return self.enabled
        if wanted:
            # 未注册、或注册的是旧路径（换了版本 / 便携版与安装版互相顶掉）都要重写
            ok, text = shell_menu.install()
        elif installed:
            ok, text = shell_menu.uninstall()
        else:
            self.enabled = False
            self.message = "右键菜单已关闭"
            return self.enabled
        self.message = text
        self.enabled = wanted if ok else installed
        return self.enabled

    def stop(self):
        """退出程序时不动注册表：用户开着的右键菜单要留着下次用。"""
        return None


def create(root, hooks):
    return ShredderManager()
