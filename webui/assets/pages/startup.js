/* 启动项页 */
(function () {
  const { $, esc, toast, rpc, confirm, menu } = window.WT;
  let all = [];
  let view = [];
  let selected = null;      // all 里的真实下标
  let onlyEnabled = false;
  let refreshing = false;

  function log(text) {
    const box = $('#st-log');
    box.textContent += (box.textContent ? '\n' : '') + text;
    box.scrollTop = box.scrollHeight;
  }

  function applyFilter() {
    view = all.filter(item => (onlyEnabled ? item.enabled : true));
    render();
  }

  function sourceText(raw) {
    return String(raw || '-')
      .replace(/（当前用户）/g, '· 用户')
      .replace(/\(当前用户\)/g, '· 用户');
  }

  function render() {
    const box = $('#st-table');
    if (!view.length) {
      box.innerHTML = '<div class="notice" style="padding:28px">没有启动项</div>';
      $('#st-count').textContent = '0 项';
      return;
    }
    box.innerHTML = `<table class="table">
      <thead><tr>
        <th style="width:10%">状态</th><th style="width:24%">名称</th>
        <th>启动命令</th><th style="width:16%">来源</th>
      </tr></thead>
      <tbody>${view.map(item => `
        <tr data-i="${item._i}" class="${item._i === selected ? 'on' : ''}"
            style="${item.enabled ? '' : 'opacity:.58'}">
          <td><span class="tag${item.enabled ? '' : ' off'}">${item.enabled ? '已启用' : '已禁用'}</span></td>
          <td>${esc(item.name)}</td>
          <td class="path" title="${esc(item.command)}">${esc(item.command)}</td>
          <td class="path" title="${esc(item.label)}">${esc(sourceText(item.label))}</td>
        </tr>`).join('')}</tbody>
    </table>`;
    const enabled = view.filter(item => item.enabled).length;
    $('#st-count').textContent = `共 ${view.length} 项（启用 ${enabled}，禁用 ${view.length - enabled}）`;
  }

  function currentItem() {
    return all[selected] || null;
  }

  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    $('#st-refresh').disabled = true;
    $('#status-text').textContent = '正在读取启动项 …';
    try {
      all = await rpc('startup_list');
      all.forEach((item, index) => { item._i = index; });
      selected = null;
      applyFilter();
      $('#status-text').textContent = '启动项已刷新';
      log(`共读取到 ${all.length} 个启动项`);
    } catch (err) {
      log('读取启动项失败：' + (err.message || err));
      toast('读取失败', true);
    } finally {
      refreshing = false;
      $('#st-refresh').disabled = false;
    }
  }

  async function act(action) {
    const item = currentItem();
    if (!item) { toast('先选中一个启动项', true); return; }
    if (action === 'enable' && item.enabled) { toast('它已经是启用状态', true); return; }
    if (action === 'disable' && !item.enabled) { toast('它已经是禁用状态', true); return; }
    if (action === 'disable') {
      const ok = await confirm({
        title: '禁用启动项',
        body: `${item.name}\n\n禁用可逆：注册表项会备份进工具箱自己的键，随时能启用还原。`,
        ok: '禁用',
      });
      if (!ok) return;
    }
    if (action === 'delete') {
      const ok = await confirm({
        title: '删除启动项',
        body: `${item.name}\n\n这一步不可撤销，注册表项/启动文件夹里的文件会被移除。`,
        ok: '删除',
        danger: true,
      });
      if (!ok) return;
    }
    try {
      const result = await rpc('startup_action', item._i, action);
      const labels = { enable: '启用', disable: '禁用', delete: '删除' };
      if (result.ok) log(`已${labels[action]}：${item.name}`);
      else log(`${labels[action]}失败：${item.name}（${result.reason}）`);
      toast(result.ok ? `已${labels[action]}` : `${labels[action]}失败`, !result.ok);
      const keep = item.name;
      await refresh();
      selected = null;
      render();
      void keep;
    } catch (err) {
      log('操作异常：' + (err.message || err));
      toast('操作失败', true);
    }
  }

  /* 添加启动项：自绘表单 */
  function addDialog() {
    return new Promise(resolve => {
      const mask = document.createElement('div');
      mask.className = 'modal-mask';
      mask.innerHTML = `
        <div class="modal" style="width:520px">
          <h2>添加启动项</h2>
          <div class="field"><span class="k">名称</span><input class="input" id="ad-name" placeholder="显示在启动项列表里的名字"></div>
          <div class="field">
            <span class="k">命令</span>
            <input class="input" id="ad-command" placeholder='例："C:\\Program Files\\App\\app.exe"'>
            <button class="btn sm" id="ad-browse">浏览</button>
          </div>
          <div class="field">
            <span class="k">作用范围</span>
            <label style="display:flex;align-items:center;gap:6px;font-size:12.5px">
              <input type="radio" name="ad-hive" value="HKCU" checked> 当前用户（无需管理员）
            </label>
            <label style="display:flex;align-items:center;gap:6px;font-size:12.5px">
              <input type="radio" name="ad-hive" value="HKLM"> 所有用户（需管理员）
            </label>
          </div>
          <div class="foot">
            <button class="btn ghost" data-act="no">取消</button>
            <button class="btn primary" data-act="yes">确定添加</button>
          </div>
        </div>`;
      const close = answer => { mask.remove(); resolve(answer); };
      mask.querySelector('#ad-browse').addEventListener('click', async () => {
        try {
          const result = await rpc('pick_file');
          if (result.ok && result.path) mask.querySelector('#ad-command').value = '"' + result.path + '"';
          else if (!result.ok) toast(result.reason || '选择失败', true);
        } catch (err) { toast(String(err.message || err), true); }
      });
      mask.addEventListener('click', event => {
        const act = event.target.closest('[data-act]');
        if (act) {
          if (act.dataset.act === 'no') { close(null); return; }
          const name = mask.querySelector('#ad-name').value.trim();
          const command = mask.querySelector('#ad-command').value.trim();
          const hive = mask.querySelector('input[name="ad-hive"]:checked').value;
          close({ name, command, hive });
        } else if (event.target === mask) close(null);
      });
      document.body.appendChild(mask);
      mask.querySelector('#ad-name').focus();
    });
  }

  async function addItem() {
    const form = await addDialog();
    if (!form) return;
    if (!form.name || !form.command) { toast('名称和命令都得填', true); return; }
    try {
      const result = await rpc('startup_add', form.name, form.command, form.hive);
      if (result.ok) { log('已添加启动项：' + form.name); toast('已添加'); await refresh(); }
      else { log('添加失败：' + result.reason); toast(result.reason || '添加失败', true); }
    } catch (err) {
      toast(String(err.message || err), true);
    }
  }

  function bindTable() {
    const box = $('#st-table');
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
      const item = currentItem();
      if (item) act(item.enabled ? 'disable' : 'enable');
    });
    box.addEventListener('contextmenu', event => {
      const tr = event.target.closest('tr[data-i]');
      if (!tr) return;
      event.preventDefault();
      selected = Number(tr.dataset.i);
      render();
      const item = currentItem();
      if (!item) return;
      menu(event.clientX, event.clientY, [
        [item.enabled ? '禁用该启动项' : '启用该启动项', () => act(item.enabled ? 'disable' : 'enable')],
        ['删除该启动项', () => act('delete')],
        ['复制启动命令', () => navigator.clipboard.writeText(item.command).then(() => toast('已复制命令'))],
        ['复制名称', () => navigator.clipboard.writeText(item.name).then(() => toast('已复制名称'))],
      ]);
    });
  }

  function mount() {
    $('#st-refresh').addEventListener('click', refresh);
    $('#st-filter').addEventListener('click', () => {
      onlyEnabled = !onlyEnabled;
      $('#st-filter').classList.toggle('primary', onlyEnabled);
      $('#st-filter').classList.toggle('ghost', !onlyEnabled);
      applyFilter();
    });
    $('#st-add').addEventListener('click', addItem);
    $('#st-enable').addEventListener('click', () => act('enable'));
    $('#st-disable').addEventListener('click', () => act('disable'));
    $('#st-delete').addEventListener('click', () => act('delete'));
    bindTable();
  }

  mount();
  window.PAGES.startup = {
    onShow() { refresh(); },
    refresh() { return refresh(); },
  };
})();
