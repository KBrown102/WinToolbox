/* 垃圾清理页 */
(function () {
  const { $, esc, fmtBytes, toast, rpc, confirm } = window.WT;
  let rows = [];
  let scanning = false;

  function pushLog(text) {
    const box = $('#disk-log');
    box.textContent += (box.textContent ? '\n' : '') + text;
    box.scrollTop = box.scrollHeight;
  }

  function summary() {
    const checked = rows.filter(row => row.checked);
    const size = checked.reduce((sum, row) => sum + (row.size || 0), 0);
    const files = checked.reduce((sum, row) => sum + (row.files || 0), 0);
    $('#disk-count').textContent = checked.length
      ? `已选中 ${checked.length} 项 · ${files} 个文件 · ${fmtBytes(size)}`
      : '未选中';
  }

  function render() {
    const box = $('#disk-table');
    if (!rows.length) {
      box.innerHTML = '<div class="notice" style="padding:28px">没有可清理的位置</div>';
      return;
    }
    box.innerHTML = `<table class="table">
      <thead><tr>
        <th style="width:4.2%"></th><th style="width:25%">名称</th><th style="width:27%">路径</th>
        <th class="num" style="width:8%">文件数</th><th class="num" style="width:9.5%">占用</th><th>说明</th>
      </tr></thead>
      <tbody>${rows.map((row, index) => `
        <tr data-i="${index}" class="${row.checked ? 'on' : ''}">
          <td><span class="check${row.checked ? ' on' : ''}">✓</span></td>
          <td>${esc(row.name)}${row.needAdmin ? ' <span class="tag warn">需管理员</span>' : ''}</td>
          <td class="path" title="${esc(row.path)}">${esc(row.path)}</td>
          <td class="num">${row.files == null ? '—' : row.files}</td>
          <td class="num">${row.size == null ? '—' : fmtBytes(row.size)}</td>
          <td class="path" title="${esc(row.desc)}">${esc(row.desc)}</td>
        </tr>`).join('')}</tbody>
    </table>`;
    summary();
  }

  async function load() {
    try {
      rows = (await rpc('disk_targets')).map(item => ({ ...item, checked: false, size: null, files: null }));
      render();
      pushLog(`共发现 ${rows.length} 个可清理位置。`);
    } catch (err) {
      toast('读目标列表失败：' + (err.message || err), true);
    }
  }

  async function scan() {
    if (scanning) return;
    scanning = true;
    $('#disk-scan').disabled = true;
    $('#disk-clean').disabled = true;
    $('#status-text').textContent = '正在扫描垃圾文件 …';
    pushLog('开始扫描 …');
    try {
      const stats = await rpc('disk_scan');
      stats.forEach(item => {
        const row = rows.find(r => r.path === item.path);
        if (!row) return;
        row.size = item.size;
        row.files = item.files;
        pushLog(`${row.name}：${item.files} 个文件，${fmtBytes(item.size)}（${row.path}）`);
      });
      render();
      const total = stats.reduce((sum, item) => sum + item.size, 0);
      const files = stats.reduce((sum, item) => sum + item.files, 0);
      $('#disk-count').textContent = `扫描完成 · ${files} 个文件 · 合计 ${fmtBytes(total)}`;
      $('#status-text').textContent = '垃圾扫描完成';
    } catch (err) {
      pushLog('扫描失败：' + (err.message || err));
      toast('扫描失败', true);
    } finally {
      scanning = false;
      $('#disk-scan').disabled = false;
      $('#disk-clean').disabled = false;
    }
  }

  async function clean() {
    const checked = rows.filter(row => row.checked);
    if (!checked.length) {
      toast('先勾选要清理的位置', true);
      return;
    }
    const size = checked.reduce((sum, row) => sum + (row.size || 0), 0);
    const files = checked.reduce((sum, row) => sum + (row.files || 0), 0);
    const ok = await confirm({
      title: '确认清理',
      body: `将删除以下 ${checked.length} 个位置中的 ${files} 个文件，预计释放 ${fmtBytes(size)}。\n\n` +
            '注意：\n1. 删除的是临时文件与缓存，属于不可恢复操作；\n' +
            '2. 正在被程序占用的文件会自动跳过；\n3. 不会删除任何目录结构和个人资料。',
      ok: '开始清理',
      danger: true,
    });
    if (!ok) return;
    $('#disk-clean').disabled = true;
    $('#status-text').textContent = '正在清理 …';
    try {
      const result = await rpc('disk_clean', checked.map(row => row.path));
      if (result.error) { pushLog(result.error); toast(result.error, true); return; }
      result.results.forEach(item => {
        pushLog(`${item.name}：删除 ${item.deleted} 个，跳过 ${item.failed} 个，释放 ${fmtBytes(item.freed)}`);
        (item.errors || []).forEach(text => pushLog('    跳过：' + text));
      });
      pushLog(`合计：删除 ${result.deleted} 个文件，跳过 ${result.failed} 个，释放 ${fmtBytes(result.freed)}`);
      $('#status-text').textContent = '垃圾清理完成';
      toast(`释放 ${fmtBytes(result.freed)}`);
      rows.forEach(row => { row.checked = false; });
      await scan();
    } catch (err) {
      pushLog('清理失败：' + (err.message || err));
      toast('清理失败', true);
    } finally {
      $('#disk-clean').disabled = false;
    }
  }

  function mount() {
    $('#disk-scan').addEventListener('click', scan);
    $('#disk-clean').addEventListener('click', clean);
    $('#disk-all').addEventListener('click', () => { rows.forEach(row => { row.checked = true; }); render(); });
    $('#disk-none').addEventListener('click', () => { rows.forEach(row => { row.checked = false; }); render(); });

    $('#disk-table').addEventListener('click', event => {
      const row = event.target.closest('tr[data-i]');
      if (!row) return;
      const item = rows[Number(row.dataset.i)];
      if (event.target.closest('.check') || event.target.closest('td:first-child')) {
        item.checked = !item.checked;
        render();
      }
    });

    $('#disk-table').addEventListener('contextmenu', event => {
      const row = event.target.closest('tr[data-i]');
      if (!row) return;
      event.preventDefault();
      const item = rows[Number(row.dataset.i)];
      const menu = document.createElement('div');
      menu.style.cssText = `position:fixed;left:${event.clientX}px;top:${event.clientY}px;z-index:60;
        min-width:150px;padding:5px;border-radius:10px;background:rgba(20,24,27,.95);
        backdrop-filter:blur(18px);box-shadow:0 12px 30px rgba(0,0,0,.45)`;
      const entries = [
        ['打开该位置', () => rpc('open_path', item.path).then(() => pushLog('已打开：' + item.path)).catch(e => toast(String(e.message || e), true))],
        ['复制路径', () => navigator.clipboard.writeText(item.path).then(() => toast('已复制路径'))],
      ];
      entries.forEach(([label, action]) => {
        const node = document.createElement('div');
        node.textContent = label;
        node.style.cssText = 'padding:7px 10px;border-radius:7px;font-size:12.5px;color:#dfe6e8;cursor:pointer';
        node.addEventListener('mouseenter', () => { node.style.background = 'rgba(255,255,255,.10)'; });
        node.addEventListener('mouseleave', () => { node.style.background = 'transparent'; });
        node.addEventListener('click', () => { menu.remove(); action(); });
        menu.appendChild(node);
      });
      document.body.appendChild(menu);
      const close = ev => { if (!menu.contains(ev.target)) { menu.remove(); document.removeEventListener('mousedown', close); } };
      setTimeout(() => document.addEventListener('mousedown', close), 0);
    });
  }

  mount();
  window.PAGES.disk = {
    onShow() { load().then(scan).catch(() => {}); },
    refresh() { return load().then(scan); },
  };
})();
