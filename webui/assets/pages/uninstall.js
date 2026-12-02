/* 应用卸载页 */
(function () {
  const { $, esc, toast, rpc, confirm, menu } = window.WT;
  let all = [];
  let view = [];
  let selected = null;   // 全量数组里的真实下标
  let loadedAt = 0;
  let refreshing = false;
  const TTL = 10000;

  function log(text) {
    const box = $('#un-log');
    box.textContent += (box.textContent ? '\n' : '') + text;
    box.scrollTop = box.scrollHeight;
  }

  function applyFilter() {
    const keyword = $('#un-filter').value.trim().toLowerCase();
    view = all.filter(row =>
      !keyword
      || row.name.toLowerCase().includes(keyword)
      || (row.publisher || '').toLowerCase().includes(keyword));
    render();
  }

  function sizeText(kb) {
    if (!kb) return '-';
    const mb = kb / 1024;
    return mb >= 1024 ? (mb / 1024).toFixed(2) + ' GB' : mb.toFixed(1) + ' MB';
  }

  function dateText(raw) {
    const text = String(raw || '').trim();
    if (!text) return '-';
    return /^\d{8}$/.test(text)
      ? `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
      : text;
  }

  function render() {
    const box = $('#un-table');
    if (!view.length) {
      box.innerHTML = '<div class="notice" style="padding:28px">没有匹配的程序</div>';
      $('#un-count').textContent = '0 个';
      return;
    }
    box.innerHTML = `<table class="table">
      <thead><tr>
        <th style="width:24%">名称</th><th style="width:12%">版本</th>
        <th style="width:17%">发布者</th><th style="width:11%">安装日期</th>
        <th class="num" style="width:10%">估算大小</th><th>安装位置</th>
      </tr></thead>
      <tbody>${view.map(row => `
        <tr data-i="${row._i}" class="${row._i === selected ? 'on' : ''}">
          <td>${esc(row.name)}</td>
          <td>${esc(row.version || '-')}</td>
          <td>${esc(row.publisher || '-')}</td>
          <td>${esc(dateText(row.installDate))}</td>
          <td class="num">${sizeText(row.sizeKb)}</td>
          <td class="path" title="${esc(row.location)}">${esc(row.location || '-')}</td>
        </tr>`).join('')}</tbody>
    </table>`;
    $('#un-count').textContent = view.length === all.length
      ? `共 ${all.length} 个`
      : `显示 ${view.length} 个（共 ${all.length} 个）`;
  }

  function currentRow() {
    return all[selected] || null;
  }

  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    $('#un-refresh').disabled = true;
    $('#status-text').textContent = '正在读取已安装程序 …';
    try {
      all = await rpc('apps_list');
      all.forEach((row, index) => { row._i = index; });
      loadedAt = Date.now();
      selected = null;
      applyFilter();
      $('#status-text').textContent = '程序列表已刷新';
      log(`共读取到 ${all.length} 个已安装程序`);
    } catch (err) {
      log('读取失败：' + (err.message || err));
      toast('读取程序列表失败', true);
    } finally {
      refreshing = false;
      $('#un-refresh').disabled = false;
    }
  }

  async function uninstall(silent) {
    const row = currentRow();
    if (!row) { toast('先选中一个程序', true); return; }
    let command = '';
    try { command = await rpc('app_command', row._i, silent); } catch (_) { command = row.uninstallString; }
    if (!command) { toast('这个程序没提供卸载命令', true); return; }
    const ok = await confirm({
      title: silent ? '静默卸载' : '卸载',
      body: `${row.name}\n版本 ${row.version || '-'} · ${row.publisher || '-'}\n\n` +
        `将执行：\n${command}\n\n卸载由程序自带的向导完成，可能弹窗。`,
      ok: silent ? '静默卸载' : '开始卸载',
      danger: true,
    });
    if (!ok) return;
    try {
      const result = await rpc('app_action', row._i, 'uninstall', silent);
      if (result.ok) {
        log(`已启动卸载：${row.name}`);
        $('#status-text').textContent = `已调起 ${row.name} 的卸载程序`;
        toast('已调起卸载程序');
      } else {
        log(`卸载失败：${result.reason}`);
        toast('卸载启动失败', true);
      }
    } catch (err) {
      log('卸载异常：' + (err.message || err));
      toast('卸载异常', true);
    }
  }

  async function openLocation() {
    const row = currentRow();
    if (!row) { toast('先选中一个程序', true); return; }
    try {
      const result = await rpc('app_action', row._i, 'open');
      if (result.ok) log('已打开安装目录：' + row.location);
      else toast(result.reason || '打不开安装目录', true);
    } catch (err) {
      toast(String(err.message || err), true);
    }
  }

  function bindTable() {
    const box = $('#un-table');
    box.addEventListener('click', event => {
      const tr = event.target.closest('tr[data-i]');
      if (!tr) return;
      selected = Number(tr.dataset.i);
      render();
    });
    box.addEventListener('dblclick', event => {
      const tr = event.target.closest('tr[data-i]');
      if (!tr) return;
      selected = Number(tr.dataset.i);
      render();
      uninstall(false);
    });
    box.addEventListener('contextmenu', event => {
      const tr = event.target.closest('tr[data-i]');
      if (!tr) return;
      event.preventDefault();
      selected = Number(tr.dataset.i);
      render();
      const row = currentRow();
      if (!row) return;
      menu(event.clientX, event.clientY, [
        ['打开安装目录', () => openLocation()],
        ['卸载该程序', () => uninstall(false)],
        ['静默卸载', () => uninstall(true)],
        ['复制程序名称', () => navigator.clipboard.writeText(row.name).then(() => toast('已复制名称'))],
        ['复制卸载命令', () => navigator.clipboard.writeText(row.uninstallString || '').then(() => toast('已复制命令'))],
        ['复制注册表位置', () => navigator.clipboard.writeText(row.keyPath || '').then(() => toast('已复制注册表路径'))],
      ]);
    });
  }

  function mount() {
    $('#un-refresh').addEventListener('click', refresh);
    $('#un-filter').addEventListener('input', applyFilter);
    $('#un-open').addEventListener('click', openLocation);
    $('#un-run').addEventListener('click', () => uninstall(false));
    $('#un-quiet').addEventListener('click', () => uninstall(true));
    bindTable();
  }

  mount();
  window.PAGES.uninstall = {
    onShow() {
      if (refreshing) return;
      if (!all.length || Date.now() - loadedAt > TTL) refresh();
      else applyFilter();
    },
    refresh() { return refresh(); },
  };
})();
