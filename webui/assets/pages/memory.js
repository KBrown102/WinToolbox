/* 内存清理页 */
(function () {
  const { $, esc, fmtBytes, fmtPercent, toast, rpc, confirm } = window.WT;
  const log = [];
  let busy = false;

  function pushLog(text) {
    log.push(text);
    const box = $('#mem-log');
    box.textContent = log.join('\n');
    box.scrollTop = box.scrollHeight;
  }

  function setBusy(on) {
    busy = on;
    ['mem-refresh', 'mem-clean', 'mem-purge', 'mem-flush'].forEach(id => {
      const node = document.getElementById(id);
      if (node) node.disabled = on;
    });
  }

  function paint(data) {
    $('#mem-total').textContent = fmtBytes(data.total);
    $('#mem-used').textContent = fmtBytes(data.used);
    $('#mem-avail').textContent = fmtBytes(data.available);
    $('#mem-percent').textContent = fmtPercent(data.percent);
    $('#mem-standby').textContent = data.detailsOk ? fmtBytes(data.standby) : '读取失败';
    $('#mem-free').textContent = data.detailsOk ? fmtBytes(data.free) : '—';
    $('#mem-commit').innerHTML =
      `${fmtBytes(data.commitUsed)}<small>/ ${fmtBytes(data.commitTotal)}</small>`;

    const bar = $('#mem-bar');
    const percent = Math.max(0, Math.min(100, Number(data.percent) || 0));
    bar.style.width = percent.toFixed(1) + '%';
    bar.classList.toggle('hot', percent >= 70 && percent < 90);
    bar.classList.toggle('full', percent >= 90);

    const tops = $('#mem-tops');
    tops.innerHTML = `<table class="table">
      <thead><tr><th>进程名</th><th class="num">PID</th><th class="num">内存占用</th></tr></thead>
      <tbody>${data.tops.map(row => `
        <tr data-pid="${row.pid}" data-exe="${esc(row.exe)}">
          <td>${esc(row.name)}</td>
          <td class="num">${row.pid}</td>
          <td class="num">${fmtBytes(row.memory)}</td>
        </tr>`).join('')}</tbody>
    </table>`;
    $('#mem-count').textContent = fmtPercent(data.percent) + ' 已用';
  }

  async function refresh() {
    setBusy(true);
    try {
      const started = performance.now();
      const data = await rpc('memory_status');
      paint(data);
      pushLog(`状态已更新 · ${Math.round(performance.now() - started)} ms · 可用 ${fmtBytes(data.available)}` +
              (data.detailsOk ? '' : ' · 明细读取失败'));
      return data;
    } catch (err) {
      pushLog('读内存状态失败：' + (err.message || err));
      toast('读内存状态失败：' + (err.message || err), true);
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function cleanMemory() {
    const ok = await confirm({
      title: '确认清理进程工作集',
      body: '将清空所有可访问进程的工作集。\n页面不会丢失，进程也不会被结束，但腾出来的页面大多会变成待机缓存或待写回的已修改页，可用内存往往变化不大。\n是否继续？',
      ok: '开始清理',
    });
    if (!ok) return;
    setBusy(true);
    pushLog('开始清理进程工作集 …');
    try {
      const result = await rpc('memory_clean');
      pushLog(`进程工作集：成功 ${result.success} 个 / 跳过或失败 ${result.failed} 个`);
      pushLog(`工作集摘除：${fmtBytes(result.trimmed)}（这部分从进程账上移走）`);
      pushLog(`可用内存变化：${fmtBytes(result.freed)}（摘除的页面多数转成待机缓存/已修改页，可用不会等额上涨）`);
      pushLog(`系统文件缓存释放：${result.cacheFlushed ? '成功' : '未生效（需要管理员权限）'}`);
      setBusy(false);
      await refresh();
    } catch (err) {
      pushLog('清理失败：' + (err.message || err));
      setBusy(false);
      toast('清理失败', true);
    }
  }

  async function purgeStandby() {
    const ok = await confirm({
      title: '清空待机列表',
      body: '会把当前所有可回收的缓存页丢掉：文件缓存随之失效，常用程序下次打开要重新读盘。\n可用内存不会因此变多（本来就已经算在里面），只是「已缓存」变成「空闲」。\n这一项就是电脑管家里「内存临时垃圾」对应的动作。是否继续？',
      ok: '清空待机',
      danger: true,
    });
    if (!ok) return;
    setBusy(true);
    pushLog('清空待机列表 …');
    try {
      const result = await rpc('memory_purge');
      if (result.before) {
        pushLog(`清理前：待机 ${fmtBytes(result.before.standby)} / 空闲 ${fmtBytes(result.before.free)}`);
      }
      pushLog(result.ok ? '清空待机列表：成功' : `清空待机列表：失败 ${result.error || ''}`);
      if (result.before && result.after) {
        pushLog(`清理后：待机 ${fmtBytes(result.after.standby)} / 空闲 ${fmtBytes(result.after.free)}`);
        pushLog(`待机减少 ${fmtBytes(Math.max(0, result.before.standby - result.after.standby))}，` +
                `空闲增加 ${fmtBytes(Math.max(0, result.after.free - result.before.free))}`);
      }
      setBusy(false);
      await refresh();
    } catch (err) {
      pushLog('清空待机列表异常：' + (err.message || err));
      setBusy(false);
      toast('清空待机失败', true);
    }
  }

  async function flushCache() {
    pushLog('尝试释放系统文件缓存 …');
    try {
      const ok = await rpc('memory_flush');
      pushLog('结果：' + (ok ? '成功' : '未生效，请以管理员身份运行后重试'));
      await refresh();
    } catch (err) {
      pushLog('释放失败：' + (err.message || err));
    }
  }

  function bindMenu() {
    const box = $('#mem-tops');
    box.addEventListener('contextmenu', async event => {
      const row = event.target.closest('tr[data-pid]');
      if (!row) return;
      event.preventDefault();
      const exe = row.dataset.exe || '';
      const pid = row.dataset.pid;
      const options = [];
      if (exe) options.push(['打开文件所在位置', () => rpc('open_folder', exe).then(p => pushLog('已打开目录：' + p)).catch(e => toast(String(e.message || e), true))]);
      if (exe) options.push(['启动该程序', () => rpc('open_path', exe).then(() => pushLog('已启动程序：' + exe)).catch(e => toast(String(e.message || e), true))]);
      options.push(['复制 PID', () => navigator.clipboard.writeText(pid).then(() => toast('已复制 PID'))]);
      if (exe) options.push(['复制进程路径', () => navigator.clipboard.writeText(exe).then(() => toast('已复制路径'))]);
      showMenu(event.clientX, event.clientY, options);
    });
    box.addEventListener('click', event => {
      const row = event.target.closest('tr[data-pid]');
      if (row && row.dataset.exe) {
        rpc('open_folder', row.dataset.exe).then(p => pushLog('已打开目录：' + p)).catch(() => {});
      }
    });
  }

  /* 轻量右键菜单，跟界面同一套明度 */
  function showMenu(x, y, items) {
    document.querySelectorAll('.ctx-menu').forEach(node => node.remove());
    const menu = document.createElement('div');
    menu.className = 'ctx-menu';
    menu.style.cssText = `position:fixed;left:${x}px;top:${y}px;z-index:60;min-width:158px;
      padding:5px;border-radius:10px;background:rgba(20,24,27,.95);
      backdrop-filter:blur(18px);box-shadow:0 12px 30px rgba(0,0,0,.45)`;
    items.forEach(([label, action]) => {
      const node = document.createElement('div');
      node.textContent = label;
      node.style.cssText = 'padding:7px 10px;border-radius:7px;font-size:12.5px;color:#dfe6e8;cursor:pointer';
      node.addEventListener('mouseenter', () => { node.style.background = 'rgba(255,255,255,.10)'; });
      node.addEventListener('mouseleave', () => { node.style.background = 'transparent'; });
      node.addEventListener('click', () => { menu.remove(); action(); });
      menu.appendChild(node);
    });
    document.body.appendChild(menu);
    const close = event => {
      if (!menu.contains(event.target)) { menu.remove(); document.removeEventListener('mousedown', close); }
    };
    setTimeout(() => document.addEventListener('mousedown', close), 0);
  }

  function mount() {
    $('#mem-refresh').addEventListener('click', () => refresh().then(() => toast('内存状态已刷新')).catch(() => {}));
    $('#mem-clean').addEventListener('click', cleanMemory);
    $('#mem-purge').addEventListener('click', purgeStandby);
    $('#mem-flush').addEventListener('click', flushCache);
    bindMenu();
    $('#mem-log').textContent = '就绪。';
  }

  mount();
  window.PAGES.memory = {
    onShow() { refresh().catch(() => {}); },
    refresh() { return refresh(); },
  };
})();
