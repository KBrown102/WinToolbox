# -*- coding: utf-8 -*-
"""Treeview 行对象池。

列表页的共同做法：给每行一个稳定的 iid（进程用 PID，程序用注册表键），
数据变化时不删表重建，而是

- 顺序没变：只 `item()` 改真正变了的单元格；
- 顺序变了：把已有行 `move()` 到目标位置，缺的补插，多出来的 `detach()` 进池；
- 一次只搬 CHUNK_ROWS 行，剩下的排到下一个事件循环，避免一次性插入几百行让界面顿一下。

池里的行对象不会被销毁，下次同样的 iid 再出现时直接 `move()` 搬回表里。
"""

import tkinter as tk


class RowPool:
    """按 iid 复用 Treeview 行。"""

    POOL_LIMIT = 240
    CHUNK_ROWS = 60

    def __init__(self, tree, pool_limit=None, chunk_rows=None):
        self.tree = tree
        self.pool_limit = pool_limit or self.POOL_LIMIT
        self.chunk_rows = chunk_rows or self.CHUNK_ROWS
        self._values = {}     # iid -> 上次写入的 values
        self._tags = {}       # iid -> 上次写入的 tags
        self._images = {}     # iid -> 上次写入的图标
        self.pool = {}        # 已离场但仍保留的 iid（对象池，按 iid 去重）
        self._render_job = None
        self._gen = 0

    # ------------------------------------------------------------ 对外
    def sync(self, rows):
        """把目标行清单同步进表格。

        rows: [(iid, values, tags, image), ...]，image 可以是 None。
        """
        tree = self.tree
        self._cancel_job()
        self._gen += 1
        wanted = set(row[0] for row in rows)
        for iid in tree.get_children():
            if iid not in wanted:
                self._park(iid)

        if [row[0] for row in rows] == list(tree.get_children()):
            for iid, values, tags, image in rows:
                self._refresh(iid, values, tags, image)
            return

        self._fill_step(rows, 0, self._gen)

    def drop(self, iid):
        """彻底移除一行（不进池）。"""
        self._values.pop(iid, None)
        self._tags.pop(iid, None)
        self._images.pop(iid, None)
        self.pool.pop(iid, None)
        if self.tree.exists(iid):
            self.tree.delete(iid)

    def reset(self):
        """清空表格与池。"""
        self._cancel_job()
        self._gen += 1
        self._values.clear()
        self._tags.clear()
        self._images.clear()
        self.pool.clear()
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

    # ------------------------------------------------------------ 内部
    def _cancel_job(self):
        if self._render_job is None:
            return
        try:
            self.tree.after_cancel(self._render_job)
        except (tk.TclError, AttributeError):
            pass
        self._render_job = None

    def _fill_step(self, rows, start, gen):
        if gen != self._gen:
            return
        tree = self.tree
        try:
            exists = bool(tree.winfo_exists())
        except tk.TclError:
            exists = False
        if not exists:
            return

        end = min(start + self.chunk_rows, len(rows))
        for index in range(start, end):
            iid, values, tags, image = rows[index]
            if tree.exists(iid):
                try:
                    tree.move(iid, "", index)
                except tk.TclError:
                    tree.insert("", index, iid=iid, values=values, tags=tags)
                    self._remember(iid, values, tags, image)
                    self.pool.pop(iid, None)
                    continue
                self.pool.pop(iid, None)
                self._refresh(iid, values, tags, image)
            else:
                kwargs = {"iid": iid, "values": values, "tags": tags}
                if image is not None:
                    kwargs["image"] = image
                tree.insert("", index, **kwargs)
                self._remember(iid, values, tags, image)

        if end < len(rows):
            self._render_job = tree.after(
                2, lambda: self._fill_step(rows, end, gen)
            )
        else:
            self._render_job = None

    def _refresh(self, iid, values, tags, image):
        tree = self.tree
        if self._values.get(iid) != values:
            tree.item(iid, values=values)
            self._values[iid] = values
        if self._tags.get(iid) != tags:
            tree.item(iid, tags=tags)
            self._tags[iid] = tags
        if self._images.get(iid) != image:
            tree.item(iid, image=image or "")
            self._images[iid] = image

    def _remember(self, iid, values, tags, image):
        self._values[iid] = values
        self._tags[iid] = tags
        self._images[iid] = image

    def _park(self, iid):
        try:
            self.tree.detach(iid)
        except tk.TclError:
            return
        self.pool[iid] = True
        while len(self.pool) > self.pool_limit:
            stale = next(iter(self.pool))
            self.pool.pop(stale, None)
            self._values.pop(stale, None)
            self._tags.pop(stale, None)
            self._images.pop(stale, None)
            if self.tree.exists(stale) and self.tree.parent(stale) == "":
                self.tree.delete(stale)
