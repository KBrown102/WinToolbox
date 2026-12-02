/* 进程管理页 */
(function () {
  const { $, esc, fmtBytes, toast, rpc, confirm, menu } = window.WT;
  let all = [];
  let view = [];
  let selected = null;
  let loadedAt = 0;
  let refreshing = false;
  const TTL = 10000;

  function log(text) {
    const box = $('#proc-log');
    box.textContent += (box.textContent ? '\n' : '') + text;
    box.scrollTop = box.scrollHeight;
  }

  function setBusy(on) {
    refreshing = on;
    document.getElementById('proc-refresh').disabled = on;
  }

  function shortUser(text) {
    const raw = String(text || '').trim();
    if (!raw) return '-';
    return raw.split('\\').pop() || raw;
  }

  function sortRows(rows) {
    const mode = $('#proc-sort').value;
    const copy = rows.slice();
    if (mode === 'CPU 占用') return copy.sort((a, b) => b.cpu - a.cpu);
    if (mode === '进程名') return copy.sort((a, b) => a.name.localeCompare(b.name, 'zh'));
    if (mode === 'PID') return copy.sort((a, b) => a.pid - b.pid);
    return copy.sort((a, b) => b.memory - a.memory);
  }

  function applyFilter() {
    const keyword = $('#proc-filter').value.trim().toLowerCase();
    let rows = all;
    if (keyword) {
      rows = all.filter(row =>
        row.name.toLowerCase().includes(keyword)
        || String(row.pid) === keyword
        || (row.exe || '').toLowerCase().includes(keyword));
    }
    view = sortRows(rows);
    render();
  }

  function render() {
    const box = $('#proc-table');
    if (!view.length) {
      box.innerHTML = '<div class="notice" style="padding:28px">没有匹配的进程</div>';
      $('#proc-count').textContent = '0 个';
      return;
    }
    const total = view.reduce((sum, row) => sum + row.memory, 0);
    box.innerHTML = `<table class="table">
      <thead><tr>
        <th style="width:18%">进程名</th><th class="num" style="width:9%">PID</th>
        <th class="num" style="width:8%">CPU</th><th class="num" style="width:9%">内存</th>
        <th style="width:8%">状态</th><th style="width:14%">用户</th><th>路径</th>
      </tr></thead>
      <tbody>${view.map(row => `
        <tr data-pid="${row.pid}" class="${row.pid === selected ? 'on' : ''}"
            style="${row.protected ? 'opacity:.55' : ''}">
          <td>${esc(row.name)}</td>
          <td class="num">${row.pid}</td>
          <td class="num">${row.cpu.toFixed(1)}%</td>
          <td class="num">${fmtBytes(row.memory)}</td>
          <td>${esc(row.status)}</td>
          <td title="${esc(row.user)}">${esc(shortUser(row.user))}</td>
          <td class="path" title="${esc(row.exe)}">${esc(row.exe)}</td>
        </tr>`).join('')}</tbody>
    </table>`;
    $('#proc-count').textContent =
      `${view.length} 个 · 合计 ${fmtBytes(total)}`;
  }

  async function refresh() {
    if (refreshing) return;
    setBusy(true);
    $('#status-text').textContent = '正在读取进程列表 …';
    try {
      all = await rpc('process_list');
      loadedAt = Date.now();
      if (selected != null && !all.some(row => row.pid === selected)) selected = null;
      applyFilter();
      $('#status-text').textContent = '进程列表已刷新';
      log(`读取到 ${all.length} 个进程`);
    } catch (err) {
      log('读取进程失败：' + (err.message || err));
      toast('读取进程失败', true);
    } finally {
      setBusy(false);
    }
  }

  function currentRow() {
    return view.find(row => row.pid === selected) || null;
  }

  async function showDetail(pid) {
    const target = pid != null ? pid : selected;
    if (target == null) { toast('先选中一个进程', true); return; }
    const box = $('#proc-detail-box');
    box.textContent = '读取中 …';
    try {
      const d = await rpc('process_detail', target);
      box.textContent = [
        `进程名：${d.name}`,
        `PID：${d.pid}    父进程：${d.parent}`,
        `状态：${d.status}    用户：${d.user}`,
        `内存：${fmtBytes(d.memory)}（${(d.memory_percent || 0).toFixed(2)}%）`,
        `CPU：${(d.cpu_percent || 0).toFixed(1)}%`,
        `线程：${d.threads}    句柄：${d.handles}    连接：${d.connections}`,
        `启动时间：${d.create_text || '-'}`,
        `可执行：${d.exe || '-'}`,
        `工作目录：${d.cwd || '-'}`,
        `命令行：${d.cmdline || '-'}`,
      ].join('\n');
    } catch (err) {
      box.textContent = '读取失败：' + (err.message || err);
    }
  }

  async function kill(force) {
    const row = currentRow();
    if (!row) { toast('先选中一个进程', true); return; }
    const ok = await confirm({
      title: force ? '强制结束进程' : '结束进程',
      body: `${row.name}（PID ${row.pid}）\n\n` +
        (force
          ? '强制结束不给程序保存数据的机会，可能丢数据或让程序异常。'
          : '会先尝试正常关闭，不行再走系统结束。'),
      ok: force ? '强制结束' : '结束',
      danger: true,
    });
    if (!ok) return;
    try {
      const result = await rpc('process_kill', row.pid, force);
      if (result.ok) log(`已结束 ${result.name}（PID ${row.pid}，方式：${result.method}）`);
      else log(`未能结束 ${result.name}（PID ${row.pid}）：${result.reason}`);
      toast(result.ok ? '已结束' : '未能结束', !result.ok);
      await refresh();
    } catch (err) {
      log('结束进程异常：' + (err.message || err));
      toast('结束失败', true);
    }
  }

  async function suspendOrResume(action) {
    const row = currentRow();
    if (!row) { toast('先选中一个进程', true); return; }
    try {
      const result = action === 'suspend'
        ? await rpc('process_suspend', row.pid)
        : await rpc('process_resume', row.pid);
      const ok = typeof result === 'object' ? result.ok : result;
      log(`${action === 'suspend' ? '挂起' : '恢复'} ${row.name}（PID ${row.pid}）：${ok ? '成功' : (result && result.reason) || '失败'}`);
      toast(ok ? '已操作' : '操作失败', !ok);
    } catch (err) {
      log('操作失败：' + (err.message || err));
      toast('操作失败', true);
    }
  }

  function bindTable() {
    const box = $('#proc-table');
    box.addEventListener('click', event => {
      const tr = event.target.closest('tr[data-pid]');
      if (!tr) return;
      selected = Number(tr.dataset.pid);
      render();
    });
    box.addEventListener('dblclick', event => {
      const tr = event.target.closest('tr[data-pid]');
      if (!tr) return;
      selected = Number(tr.dataset.pid);
      render();
      showDetail(selected);
    });
    box.addEventListener('contextmenu', event => {
      const tr = event.target.closest('tr[data-pid]');
      if (!tr) return;
      event.preventDefault();
      selected = Number(tr.dataset.pid);
      render();
      const row = currentRow();
      if (!row) return;
      const exe = row.exe || '';
      menu(event.clientX, event.clientY, [
        ['查看进程详情', () => showDetail(row.pid)],
        ['打开文件所在位置', () => rpc('open_folder', exe).then(p => log('已打开目录：' + p)).catch(e => toast(String(e.message || e), true))],
        ['启动该程序', () => rpc('open_path', exe).then(() => log('已启动：' + exe)).catch(e => toast(String(e.message || e), true))],
        ['复制进程路径', () => navigator.clipboard.writeText(exe).then(() => toast('已复制路径'))],
        ['复制进程名', () => navigator.clipboard.writeText(row.name).then(() => toast('已复制名称'))],
        ['复制 PID', () => navigator.clipboard.writeText(String(row.pid)).then(() => toast('已复制 PID'))],
        ['结束进程', () => kill(false)],
        ['强制结束进程', () => kill(true)],
      ]);
    });
  }

  function mount() {
    $('#proc-refresh').addEventListener('click', refresh);
    $('#proc-filter').addEventListener('input', applyFilter);
    $('#proc-sort').addEventListener('change', applyFilter);
    $('#proc-detail').addEventListener('click', () => showDetail());
    $('#proc-kill').addEventListener('click', () => kill(false));
    $('#proc-force').addEventListener('click', () => kill(true));
    $('#proc-suspend').addEventListener('click', () => suspendOrResume('suspend'));
    $('#proc-resume').addEventListener('click', () => suspendOrResume('resume'));
    bindTable();
  }

  mount();
  window.PAGES.process = {
    onShow() {
      if (refreshing) return;
      if (!all.length || Date.now() - loadedAt > TTL) refresh();
      else applyFilter();
    },
    refresh() { return refresh(); },
  };
})();
