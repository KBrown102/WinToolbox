/* 垃圾清理页：后台扫描 + 进度、分类、状态颜色 */
(function () {
  const { $, esc, fmtBytes, toast, rpc, confirm } = window.WT;

  const CATEGORIES = ['临时文件', '系统更新缓存', '日志与转储', '浏览器缓存', '缩略图缓存'];

  let rows = [];
  let timer = null;
  let polling = false;
  let signature = '';

  function pushLog(text) {
    const box = $('#disk-log');
    box.textContent += (box.textContent ? '\n' : '') + text;
    box.scrollTop = box.scrollHeight;
  }

  /* ---------------------------------------------------------------- 进度条 */

  function showBar(on) {
    const bar = $('#disk-scanbar');
    bar.hidden = !on;
  }

  function paintBar(state) {
    const total = state.total || rows.length || 1;
    const done = state.done || 0;
    const ratio = Math.round(done / total * 100);
    $('#disk-fill').style.width = ratio + '%';
    const bar = $('#disk-scanbar');
    if (state.running) {
      bar.classList.remove('done');
      $('#disk-scantext').textContent =
        `正在扫描 ${done}/${total} 项 · 已累加 ${state.files || 0} 个文件 · ${fmtBytes(state.size || 0)} · ${state.elapsed || 0}s`;
    } else {
      bar.classList.add('done');
      $('#disk-scantext').textContent =
        `扫描完成 · 用时 ${state.elapsed || 0}s · ${state.files || 0} 个文件 · ${fmtBytes(state.size || 0)}`;
    }
  }

  /* ---------------------------------------------------------------- 渲染 */

  function groups() {
    const map = new Map();
    rows.forEach(row => {
      const key = row.category || '临时文件';
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(row);
    });
    const keys = [...map.keys()].sort((left, right) => {
      const a = CATEGORIES.indexOf(left);
      const b = CATEGORIES.indexOf(right);
      return (a < 0 ? 99 : a) - (b < 0 ? 99 : b);
    });
    return keys.map(key => ({ key, rows: map.get(key) }));
  }

  function statusCell(row) {
    if (row.status === 'error') return '<span class="dot bad"></span>读不了';
    if (row.status === 'scanning') return '<span class="spin"></span>正在扫描';
    if (row.status === 'done') {
      return row.size > 0
        ? '<span class="dot warn"></span>有可清理项'
        : '<span class="dot ok"></span>已干净';
    }
    return '<span class="dot"></span>排队中';
  }

  function sizeCell(row) {
    if (row.status === 'waiting') return '—';
    if (!row.files && !row.size) return row.status === 'done' ? '0' : '…';
    return fmtBytes(row.size || 0);
  }

  function countCell(row) {
    if (row.status === 'waiting') return '—';
    return row.files || 0;
  }

  function groupHead(group) {
    const bad = group.rows.filter(row => row.status === 'done' && row.size > 0);
    const rest = group.rows.filter(row => row.status !== 'done');
    const sum = bad.reduce((total, row) => total + (row.size || 0), 0);
    let cls = '';
    let tail = '';
    if (rest.length) {
      const scanned = group.rows.filter(row => row.status === 'done' || row.status === 'error').length;
      const busy = group.rows.some(row => row.status === 'scanning');
      tail = busy ? `已扫 ${scanned} 项 · 正在扫` : `已扫 ${scanned} 项`;
    } else if (bad.length) {
      cls = 'warn';
      tail = `可清理 ${fmtBytes(sum)}`;
    } else {
      cls = 'ok';
      tail = '没有可清理的';
    }
    return `<tr class="group-row ${cls}"><td colspan="6">
      <span class="gname">${esc(group.key)}</span>
      <span class="gmeta">${group.rows.length} 项</span>
      <span class="gmeta">${tail}</span>
    </td></tr>`;
  }

  function render() {
    const box = $('#disk-table');
    if (!rows.length) {
      box.innerHTML = '<div class="notice" style="padding:28px">没有可清理的位置</div>';
      summary();
      return;
    }
    const body = groups().map(group => groupHead(group) + group.rows.map(row => {
      const pickable = row.status === 'done' && row.size > 0;
      return `<tr data-path="${esc(row.path)}" class="${row.checked ? 'on' : ''}">
        <td>${pickable
          ? `<span class="check${row.checked ? ' on' : ''}">✓</span>`
          : '<span class="check" style="opacity:.28"></span>'}</td>
        <td>
          <div>${esc(row.name)}${row.needAdmin ? ' <span class="tag warn">需管理员</span>' : ''}</div>
          <div class="path" style="font-size:11px">${esc(row.desc)}</div>
        </td>
        <td>${statusCell(row)}</td>
        <td class="num">${countCell(row)}</td>
        <td class="num">${sizeCell(row)}</td>
        <td class="path" title="${esc(row.path)}">${esc(row.path)}</td>
      </tr>`;
    }).join('')).join('');

    box.innerHTML = `<table class="table">
      <thead><tr>
        <th style="width:4.2%"></th><th style="width:22%">名称</th><th style="width:14%">状态</th>
        <th class="num" style="width:8%">文件数</th><th class="num" style="width:9%">占用</th>
        <th>路径</th>
      </tr></thead>
      <tbody>${body}</tbody>
    </table>`;
    summary();
  }

  function summary() {
    const checked = rows.filter(row => row.checked);
    const size = checked.reduce((sum, row) => sum + (row.size || 0), 0);
    const files = checked.reduce((sum, row) => sum + (row.files || 0), 0);
    $('#disk-count').textContent = checked.length
      ? `已选中 ${checked.length} 项 · ${files} 个文件 · ${fmtBytes(size)}`
      : '未选中';
  }

  function renderIfChanged() {
    const sign = rows.map(row => `${row.path}|${row.status}|${row.files}|${row.size}|${row.checked}`).join('~');
    if (sign === signature) return;
    signature = sign;
    render();
  }

  /* ---------------------------------------------------------------- 扫描 */

  async function load() {
    try {
      rows = (await rpc('disk_targets')).map(item => ({
        ...item,
        status: 'waiting',
        files: 0,
        size: 0,
        error: '',
        checked: false,
      }));
      signature = '';
      render();
      pushLog(`共发现 ${rows.length} 个可清理位置。`);
    } catch (err) {
      toast('读目标列表失败：' + (err.message || err), true);
    }
  }

  function applyState(state) {
    const items = state.items || [];
    items.forEach(item => {
      const row = rows.find(entry => entry.path === item.path);
      if (!row) return;
      row.status = item.status;
      row.files = item.files || 0;
      row.size = item.size || 0;
      row.error = item.error || '';
      if (row.status === 'done' && row.size > 0 && !row.touched) {
        row.checked = true;
        row.touched = true;
      }
    });
    paintBar(state);
    renderIfChanged();
    if (!state.running) finish(state);
  }

  function finish(state) {
    polling = false;
    if (timer) { clearTimeout(timer); timer = null; }
    $('#disk-scan').disabled = false;
    $('#disk-clean').disabled = false;
    const bad = rows.filter(row => row.status === 'done' && row.size > 0);
    const good = rows.filter(row => row.status === 'done' && row.size === 0);
    const sum = bad.reduce((total, row) => total + row.size, 0);
    const files = bad.reduce((total, row) => total + row.files, 0);
    $('#disk-count').textContent =
      `扫描完成 · 共 ${rows.length} 项 · ${bad.length} 项有可清理内容 · ${files} 个文件 · ${fmtBytes(sum)}`;
    $('#status-text').textContent = '垃圾扫描完成';
    pushLog(`扫描完成：${bad.length} 项有垃圾，${good.length} 项已经干净，合计 ${fmtBytes(sum)}。`);
    bad.forEach(row => pushLog(`  ${row.name}：${row.files} 个文件，${fmtBytes(row.size)}`));
    if (bad.length) pushLog('有可清理内容的项已默认勾选，检查一遍再点「清理选中项」。');
  }

  async function startScan() {
    if (polling) return;
    polling = true;
    rows.forEach(row => {
      row.status = 'waiting';
      row.files = 0;
      row.size = 0;
      row.error = '';
      row.checked = false;
      row.touched = false;
    });
    signature = '';
    render();
    showBar(true);
    $('#disk-fill').style.width = '0%';
    $('#disk-scan').disabled = true;
    $('#disk-clean').disabled = true;
    $('#status-text').textContent = '正在扫描垃圾文件 …';
    pushLog('开始扫描 …');
    try {
      const first = await rpc('disk_scan_start');
      applyState(first);
      tick();
    } catch (err) {
      polling = false;
      $('#disk-scan').disabled = false;
      $('#disk-clean').disabled = false;
      showBar(false);
      pushLog('扫描失败：' + (err.message || err));
      toast('扫描失败', true);
    }
  }

  function tick() {
    if (!polling) return;
    timer = setTimeout(async () => {
      if (!polling) return;
      if ($('#page-disk').hidden) {          // 切走了就别占着轮询，回来点重新扫描
        polling = false;
        $('#disk-scan').disabled = false;
        $('#disk-clean').disabled = false;
        return;
      }
      try {
        const state = await rpc('disk_scan_state');
        applyState(state);
        if (state.running) tick();
      } catch (err) {
        polling = false;
        $('#disk-scan').disabled = false;
        $('#disk-clean').disabled = false;
        pushLog('读扫描进度失败：' + (err.message || err));
      }
    }, 300);
  }

  /* ---------------------------------------------------------------- 清理 */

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
      rows.forEach(row => { row.checked = false; row.touched = false; });
      await startScan();
    } catch (err) {
      pushLog('清理失败：' + (err.message || err));
      toast('清理失败', true);
    } finally {
      $('#disk-clean').disabled = false;
    }
  }

  /* ---------------------------------------------------------------- 交互 */

  function mount() {
    $('#disk-scan').addEventListener('click', () => { startScan(); });
    $('#disk-clean').addEventListener('click', clean);
    $('#disk-all').addEventListener('click', () => {
      rows.forEach(row => { if (row.status === 'done' && row.size > 0) { row.checked = true; row.touched = true; } });
      signature = '';
      render();
    });
    $('#disk-none').addEventListener('click', () => {
      rows.forEach(row => { row.checked = false; row.touched = true; });
      signature = '';
      render();
    });

    $('#disk-table').addEventListener('click', event => {
      const tr = event.target.closest('tr[data-path]');
      if (!tr) return;
      const row = rows.find(entry => entry.path === tr.dataset.path);
      if (!row || row.status !== 'done' || !row.size) return;
      if (!event.target.closest('td:first-child')) return;
      row.checked = !row.checked;
      row.touched = true;
      signature = '';
      render();
    });

    $('#disk-table').addEventListener('contextmenu', event => {
      const tr = event.target.closest('tr[data-path]');
      if (!tr) return;
      event.preventDefault();
      const item = rows.find(entry => entry.path === tr.dataset.path);
      if (!item) return;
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
    onShow() {
      if (rows.length && rows.some(row => row.status === 'done')) { render(); return; }
      load().then(() => startScan()).catch(() => {});
    },
    refresh() { return load().then(() => startScan()); },
  };
})();
