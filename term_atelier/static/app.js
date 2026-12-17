/* 术语工坊 前端 — 无构建、无框架依赖的原生 ES2020 应用 */
(() => {
  'use strict';

  const LANGS = [
    ['zh', '中文', '中国'],            ['en', 'English', '英国 / 美国 / 澳大利亚'],
    ['de', 'Deutsch', '德国 / 奥地利 / 瑞士'], ['ja', '日本語', '日本'],
    ['es', 'Español', '西班牙 / 拉美'], ['fr', 'Français', '法国 / 比利时 / 瑞士'],
    ['ko', '한국어', '韩国'],          ['ru', 'Русский', '俄罗斯'],
    ['pt', 'Português', '葡萄牙 / 巴西'], ['it', 'Italiano', '意大利'],
    ['ar', 'العربية', '阿拉伯地区'],   ['vi', 'Tiếng Việt', '越南'],
    ['th', 'ไทย', '泰国'],             ['id', 'Bahasa Indonesia', '印度尼西亚'],
    ['tr', 'Türkçe', '土耳其'],        ['nl', 'Nederlands', '荷兰 / 比利时'],
  ];
  // ISO 国家代码 → 中文名：地区下拉显示「美国 · US」而不是光秃秃的代码
  const COUNTRY_NAMES = {
    US: '美国', GB: '英国', AU: '澳大利亚', CA: '加拿大', NZ: '新西兰', IN: '印度',
    SG: '新加坡', MY: '马来西亚', TH: '泰国', VN: '越南', ID: '印度尼西亚', PH: '菲律宾',
    JP: '日本', KR: '韩国', TW: '中国台湾', HK: '中国香港', MO: '中国澳门',
    DE: '德国', AT: '奥地利', CH: '瑞士', FR: '法国', BE: '比利时', ES: '西班牙',
    MX: '墨西哥', AR: '阿根廷', CO: '哥伦比亚', CL: '智利', PE: '秘鲁', BR: '巴西',
    IT: '意大利', NL: '荷兰', PT: '葡萄牙', SE: '瑞典', PL: '波兰', RU: '俄罗斯',
    TR: '土耳其', AE: '阿联酋', SA: '沙特阿拉伯', EG: '埃及', ZA: '南非', IL: '以色列',
    PK: '巴基斯坦', BD: '孟加拉国', NG: '尼日利亚', KE: '肯尼亚', UA: '乌克兰',
  };
  const countryLabel = (code) => (COUNTRY_NAMES[code] ? `${COUNTRY_NAMES[code]} · ${code}` : code);
  const REGISTERS = [['formal', '正式'], ['technical', '技术文档'], ['casual', '口语/客服']];
  const STATUS_LABEL = { candidate: '待审核', approved: '已启用', retired: '已停用' };
  // 纠错专用：单次纠错默认只是「待提炼」素材，AI 提炼+人工确认（或手动启用）才注入
  const CORR_LABEL = { candidate: '待提炼', approved: '已启用', retired: '已归档' };
  const GUARD_LABEL = { clean: '通过', rewritten: '已改写', degraded: '需人工确认' };

  const state = {
    brand: localStorage.getItem('ta.brand') || 'kingdee_cloud_star',
    version: localStorage.getItem('ta.version') || 'v8',
    project: localStorage.getItem('ta.project') || '*',
    view: 'translate',
    overview: null,
    personas: [],
    plugins: [],
    models: [],
    activeModel: '',
    modelStatus: null,
    translate: {
      // 默认值来自「设置 → 翻译默认」，没设置过就用出厂默认
      source: localStorage.getItem('ta.pref_src') || 'zh',
      target: localStorage.getItem('ta.pref_dst') || 'en',
      domain: localStorage.getItem('ta.pref_domain') || '',
      persona: localStorage.getItem('ta.pref_persona') || '',
      country: localStorage.getItem('ta.pref_country') || '',
      deep: localStorage.getItem('ta.pref_deep') !== '0',
      polish: localStorage.getItem('ta.pref_polish') === '1',
      text: '', result: null, busy: false, run: null, polish_style: '',
    },
    history: { q: '', editedOnly: false, limit: 50, items: [], total: 0 },
    learn: {
      content: '', title: '', kind: 'doc', source: 'zh', target: 'en', domain: '',
      report: null, busy: false, tab: 'terms', examples: [],
      scope: 'general', brand: '*', version: '*', project: '*',
    },
    terms: { items: [], status: '', q: '', scopeFilter: 'current', loaded: false },
    corrections: { items: [], status: '', q: '', scopeFilter: 'current', loaded: false },
    settings: null,
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'html') node.innerHTML = value;
      else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
      else if (key === 'value') node.value = value;
      else if (key === 'checked') node.checked = !!value;
      else if (key === 'disabled') node.disabled = !!value;
      else node.setAttribute(key, value === true ? '' : value);
    }
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  // 线性小图标（feather 风格，stroke 用 currentColor，自动跟随主题与文字色）。
  function icon(paths, size = 13) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', size); svg.setAttribute('height', size);
    svg.setAttribute('fill', 'none'); svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '2'); svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.style.flex = 'none';
    for (const d of paths) {
      const p = document.createElementNS(ns, 'path');
      p.setAttribute('d', d);
      svg.append(p);
    }
    return svg;
  }
  const ICONS = {
    copy: ['M9 9h11v11a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V11', 'M15 5H5a2 2 0 0 0-2 2v10'],
    paste: ['M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2', 'M9 2h6v4H9z'],
    exitZen: ['M4 14h6v6', 'M20 10h-6V4', 'M14 10L21 3', 'M3 21l7-7'],
    enterZen: ['M15 3h6v6', 'M9 21H3v-6', 'M21 3l-7 7', 'M3 21l7-7'],
    pip: ['M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z', 'M8 21h13', 'M16 3v4', 'M21 7h-5'],
  };
  // select 宽度自适应当前选中项文字：原生 select 按最长选项占宽，选中短项会留大片空白。
  function autosizeSelect(select, extra = 22) {
    const measure = document.createElement('span');
    measure.style.cssText = 'position:absolute;left:-9999px;top:0;white-space:pre;visibility:hidden;';
    const apply = () => {
      const cs = getComputedStyle(select);
      measure.style.fontFamily = cs.fontFamily;
      measure.style.fontSize = cs.fontSize;
      measure.style.fontWeight = cs.fontWeight;
      measure.style.letterSpacing = cs.letterSpacing;
      measure.textContent = select.options[select.selectedIndex]?.text || '';
      document.body.appendChild(measure);
      const w = Math.ceil(measure.getBoundingClientRect().width);
      measure.remove();
      select.style.width = `${Math.max(28, w + extra)}px`;
    };
    select.addEventListener('change', apply);
    requestAnimationFrame(apply); // 等入 DOM、样式生效后再量
    return apply;
  }


  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
    ));
  }

  let toastTimer = null;
  // ---- 即时翻译会话持久化：刷新页面不丢原文/译文/过程；「新会话」清空 ----
  const TRANSLATE_SESSION_KEY = 'ta.session';
  function saveTranslateSession() {
    const t = state.translate;
    try {
      localStorage.setItem(TRANSLATE_SESSION_KEY, JSON.stringify({
        text: t.text || '', result: t.result || null, run: t.run || null,
      }));
    } catch (_) { /* storage full: ignore */ }
  }
  function loadTranslateSession() {
    try {
      const saved = JSON.parse(localStorage.getItem(TRANSLATE_SESSION_KEY) || 'null');
      if (!saved || typeof saved !== 'object') return;
      const t = state.translate;
      if (typeof saved.text === 'string') t.text = saved.text;
      if (saved.result) t.result = saved.result;
      if (saved.run && saved.run.steps) t.run = saved.run;
    } catch (_) { /* corrupt storage: ignore */ }
  }
  function clearTranslateSession() {
    try { localStorage.removeItem(TRANSLATE_SESSION_KEY); } catch (_) { /* ignore */ }
  }

  function toast(message, isError = false) {
    const node = $('#toast');
    node.textContent = message;
    node.classList.toggle('err', isError);
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { node.hidden = true; }, isError ? 5200 : 2600);
  }

  async function api(path, options = {}) {
    const init = { headers: { 'Content-Type': 'application/json' }, ...options };
    if (init.body && typeof init.body !== 'string') init.body = JSON.stringify(init.body);
    const response = await fetch(path, init);
    let payload = null;
    try { payload = await response.json(); } catch (_) { /* no body */ }
    if (!response.ok) {
      let detail = payload && (payload.detail || payload.error);
      if (Array.isArray(detail)) detail = detail.map((item) => `${item.loc?.join('.')}: ${item.msg}`).join('；');
      throw new Error(detail || `请求失败（HTTP ${response.status}）`);
    }
    return payload;
  }
  // 把译文按段落 id 回填原文件并触发下载；返回未翻译保留原文的段数（单个与批量共用）
  async function exportDocument(file, segs, states, baseName) {
    const mapping = {};
    const fallback = [];
    segs.forEach((s, i) => {
      const st = states[i];
      if (st && st.translation) mapping[s.id] = st.translation;
      else fallback.push(s.text);
    });
    const form = new FormData();
    form.append('file', file, file.name);
    form.append('translations', JSON.stringify(mapping));
    const response = await fetch('/api/export-document', { method: 'POST', body: form });
    if (!response.ok) {
      let detail = '';
      try { detail = (await response.json()).detail || ''; } catch (_) { /* ignore */ }
      throw new Error(detail || `导出失败（HTTP ${response.status}）`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = el('a', { href: url, download: `${baseName || 'translated'}.translated${(file.name.match(/\.[^.]+$/) || [''])[0]}` });
    a.click();
    URL.revokeObjectURL(url);
    return fallback.length;
  }

  /** Upload a document and get its extracted plain text. */
  async function uploadDocument(file) {
    const form = new FormData();
    form.append('file', file, file.name);
    const response = await fetch('/api/parse-document', { method: 'POST', body: form });
    let payload = null;
    try { payload = await response.json(); } catch (_) { /* no body */ }
    if (!response.ok) {
      const detail = payload && (payload.detail || payload.error);
      throw new Error(detail || `解析失败（HTTP ${response.status}）`);
    }
    return payload;
  }

  /** Upload a document and get ordered segments with locators for format-preserving export. */
  async function uploadSegments(file) {
    const form = new FormData();
    form.append('file', file, file.name);
    const response = await fetch('/api/parse-segments', { method: 'POST', body: form });
    let payload = null;
    try { payload = await response.json(); } catch (_) { /* no body */ }
    if (!response.ok) {
      const detail = payload && (payload.detail || payload.error);
      throw new Error(detail || `解析失败（HTTP ${response.status}）`);
    }
    return payload;
  }

  function langName(code) {
    const found = LANGS.find(([key]) => key === code);
    return found ? found[1] : code;
  }

  function langOptions(selected, { includeAuto = false } = {}) {
    const options = LANGS.map(([code, name, region]) =>
      el('option', { value: code, selected: code === selected },
        region ? `${name} · ${region}` : name)
    );
    return options;
  }

  // 产品代码 → 显示名；找不到就退回代码本身。
  function productName(id) {
    if (!id || id === '*') return id || '';
    const p = (state.overview?.products || []).find((x) => x.id === id);
    return (p && p.name) || id;
  }

  // 输入框里允许填产品代码或产品名称，统一解析回品牌 id。
  function resolveBrand(value) {
    const v = (value || '').trim();
    if (!v) return 'kingdee_cloud_star';
    const products = state.overview?.products || [];
    const byId = products.find((p) => p.id === v);
    if (byId) return byId.id;
    const byName = products.find((p) => (p.name || '').trim() === v);
    return byName ? byName.id : v;
  }

  // 当前工作范围的可读文案：产品显示名称，项目为 * 时显示「通用」。
  function scopeLabel() {
    return `${productName(state.brand)} · ${state.version} · ${state.project === '*' ? '通用' : state.project}`;
  }

  function scopeText(brand, version, project) {
    const fmt = (v) => (!v || v === '*' ? '通用' : v);
    return `${!brand || brand === '*' ? '通用' : productName(brand)} · ${fmt(version)} · ${fmt(project)}`;
  }

  // 业务域建议：当前项目有自己的分类就用项目的，否则用产品的。
  // 翻译偏好统一存本机：翻译页偏好区、小窗、设置页共用同一份 ta.pref_*，改一处处处复用
  function savePref(patch) {
    const keys = { source: 'ta.pref_src', target: 'ta.pref_dst', domain: 'ta.pref_domain',
      persona: 'ta.pref_persona', country: 'ta.pref_country' };
    for (const [k, v] of Object.entries(patch)) {
      if (keys[k]) localStorage.setItem(keys[k], String(v ?? ''));
      else if (k === 'deep') localStorage.setItem('ta.pref_deep', v ? '1' : '0');
      else if (k === 'polish') localStorage.setItem('ta.pref_polish', v ? '1' : '0');
    }
  }

  function domainSuggestions() {
    const proj = (state.overview?.projects || []).find((p) => p.id === state.project);
    if (proj && (proj.domains || []).length) return proj.domains;
    return ((state.overview?.products || []).find((p) => p.id === state.brand) || {}).domains || [];
  }

  // 条目范围徽章：项目 > 产品 > 通用。
  function scopeBadge(item) {
    if (item.project && item.project !== '*') {
      return el('span', { class: 'tag neutral', title: `项目范围：${item.project}` }, `项目 ${item.project}`);
    }
    if (item.brand && item.brand !== '*') {
      return el('span', { class: 'tag neutral', title: `产品范围：${productName(item.brand)}（${item.brand}）` }, `产品 ${productName(item.brand)}`);
    }
    return el('span', { class: 'tag neutral' }, '通用');
  }

  // 「适用范围」下拉 + 品牌/版本/项目三个输入框（仍可手工改）。
  // 编辑已有条目时按现值反推：project 非 * → 按项目；brand 非 * → 按产品；否则通用。
  function scopeFields(item) {
    const scope = item
      ? (item.project && item.project !== '*' ? 'project' : (item.brand && item.brand !== '*' ? 'brand' : 'general'))
      : 'general';
    const scopeSel = el('select', { class: 'input' },
      el('option', { value: 'general', selected: scope === 'general' }, '通用（所有产品与项目）'),
      el('option', { value: 'current', selected: scope === 'current' }, '当前范围'),
      el('option', { value: 'brand', selected: scope === 'brand' }, '按产品'),
      el('option', { value: 'project', selected: scope === 'project' }, '按项目'));
    const brand = el('input', { class: 'input', value: item?.brand || '*', placeholder: '*（通用）', autocomplete: 'off' });
    const version = el('input', { class: 'input', value: item?.version || '*', placeholder: '*（通用）', autocomplete: 'off' });
    const project = el('input', { class: 'input', value: item?.project || '*', placeholder: '*（通用）', autocomplete: 'off' });
    attachCombo(brand, 'brand');
    attachCombo(version, 'version');
    attachCombo(project, 'project');
    scopeSel.addEventListener('change', () => {
      const v = scopeSel.value;
      if (v === 'general') { brand.value = '*'; version.value = '*'; project.value = '*'; }
      else if (v === 'current') { brand.value = state.brand; version.value = state.version; project.value = state.project; }
      else if (v === 'brand') { brand.value = state.brand; version.value = '*'; project.value = '*'; }
      else {
        brand.value = '*'; version.value = '*';
        project.value = state.project !== '*' ? state.project : ((state.overview?.projects || [])[0] || {}).id || '*';
      }
    });
    return { scopeSel, brand, version, project };
  }

  // ------------------------------------------------------------------ modal
  function openModal({ title, body, actions = [], onMount, size }) {
    const dialog = $('#modal');
    dialog.classList.toggle('wide', size === 'wide');
    dialog.classList.toggle('mid', size === 'mid');
    $('#modal-title').textContent = title;
    const bodyNode = $('#modal-body');
    const footNode = $('#modal-foot');
    bodyNode.replaceChildren();
    footNode.replaceChildren();
    if (typeof body === 'string') bodyNode.innerHTML = body;
    else if (body) bodyNode.append(body);
    for (const action of actions) {
      footNode.append(el('button', {
        type: 'button',
        class: `btn ${action.class || ''}`,
        onclick: action.onClick,
      }, action.label));
    }
    footNode.append(el('button', { type: 'button', class: 'btn ghost', onclick: () => dialog.close() }, '取消'));
    if (onMount) onMount(bodyNode);
    dialog.showModal();
  }
  $('#modal-close').addEventListener('click', () => $('#modal').close());

  // 侧栏可折叠：折成 56px 图标条（印章/01 02/后端状态），状态存本机刷新保持。
  const railToggle = $('#rail-toggle');
  function applyRailFold() {
    const folded = localStorage.getItem('ta.rail_fold') === '1';
    document.body.classList.toggle('rail-folded', folded);
    if (railToggle) {
      railToggle.textContent = folded ? '▸' : '◂';
      railToggle.title = folded ? '展开侧栏' : '收起侧栏';
    }
  }
  if (railToggle) {
    railToggle.addEventListener('click', () => {
      localStorage.setItem('ta.rail_fold', document.body.classList.contains('rail-folded') ? '0' : '1');
      applyRailFold();
    });
  }
  applyRailFold();

  // 精简模式（zen）：隐藏侧栏与页头，顶栏强制折成摘要，只留翻译主体。
  // 入口：侧栏 ⛶ 按钮或 Ctrl/Cmd+Shift+Z；退出：右上角按钮或同一快捷键。状态存本机。
  function applyZen() {
    document.body.classList.toggle('zen', localStorage.getItem('ta.zen') === '1');
  }
  let zenRequestedFs = false;
  function toggleZen() {
    const enter = !document.body.classList.contains('zen');
    localStorage.setItem('ta.zen', enter ? '1' : '0');
    applyZen();
    // 地址栏网页 JS 管不了，但全屏 API 能把它藏掉：进精简顺带全屏，退出精简还原。
    // （更彻底的办法：浏览器地址栏旁「安装应用」，装成独立窗口，天生没有地址栏。）
    if (enter && !document.fullscreenElement) {
      const req = document.documentElement.requestFullscreen?.();
      if (req) req.then(() => { zenRequestedFs = true; }).catch(() => {});
    } else if (!enter && zenRequestedFs && document.fullscreenElement) {
      zenRequestedFs = false;
      document.exitFullscreen?.().catch(() => {});
    }
    renderView();
  }
  const zenToggle = $('#zen-toggle');
  if (zenToggle) zenToggle.addEventListener('click', toggleZen);
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && (e.key === 'Z' || e.key === 'z')) {
      e.preventDefault();
      toggleZen();
    } else if (e.key === 'Escape' && document.body.classList.contains('zen')
        && !$('#modal').open && !drawerOpen()) {
      // Esc 退出精简：Aa 面板开着先收面板；弹窗/抽屉开着让它们先关
      const panel = document.querySelector('.ta-panel:not([hidden])');
      if (panel) { panel.hidden = true; return; }
      e.preventDefault();
      toggleZen();
    }
  });
  applyZen();
  // 进入精简钮用线性图标：扩张箭头
  if (zenToggle) zenToggle.replaceChildren(icon(ICONS.enterZen, 13));

  // 弹出小窗：Chrome 新弹窗模型下是无地址栏的独立小窗，浮在主窗口上层。
  // 小窗加载本页 ?mini=1，由 boot 分支渲染精简迷你界面（独立上下文、独立状态）。
  const isMini = new URLSearchParams(location.search).get('mini') === '1';
  function openMini() {
    const w = window.open('/?mini=1', 'ta-mini', 'width=430,height=640');
    if (w) w.focus();
    else toast('小窗被浏览器拦截，请允许本站弹出窗口', true);
  }
  function renderMini() {
    const t = state.translate;
    const pair = el('span', { class: 'mini-pair' }, `${t.source} → ${t.target}`);
    const srcSel = el('select', { class: 'mini-sel' }, langOptions(t.source));
    const dstSel = el('select', { class: 'mini-sel' }, langOptions(t.target));
    const syncPair = () => { t.source = srcSel.value; t.target = dstSel.value; pair.textContent = `${t.source} → ${t.target}`; savePref({ source: t.source, target: t.target }); };
    srcSel.addEventListener('change', syncPair);
    dstSel.addEventListener('change', syncPair);
    const ta = el('textarea', { class: 'mini-in', placeholder: '粘贴要翻译的内容（Ctrl+Enter 翻译）' });
    ta.value = t.text || '';
    ta.addEventListener('input', () => { t.text = ta.value; });
    const status = el('span', { class: 'mini-status' }, '就绪');
    const runBtn = el('button', { class: 'btn primary sm' }, '翻译');
    const copyBtn = el('button', { class: 'btn sm' }, '复制');
    const ans = el('div', { class: 'mini-answer' }, '译文将显示在这里');
    const doRun = async () => {
      if (!ta.value.trim()) { status.textContent = '先粘贴原文'; return; }
      if (runBtn.disabled) return;
      runBtn.disabled = true; copyBtn.disabled = true;
      status.textContent = '翻译中'; ans.textContent = '';
      t.text = ta.value;
      try {
        const started = await api('/api/agent/translate', {
          method: 'POST',
          body: {
            text: t.text, source_lang: t.source, target_lang: t.target,
            brand: state.brand, version: state.version, project: state.project,
            domain: t.domain.trim() || null, persona_id: t.persona || null,
            polish: !!t.polish, polish_style: t.polish ? (t.polish_style || null) : null,
            country: t.country || null, deep: t.deep !== false, max_rounds: 2, show_prompt: false,
          },
        });
        let run;
        for (;;) {
          await new Promise((r) => setTimeout(r, 400));
          run = await api(`/api/agent/runs/${encodeURIComponent(started.run_id)}`);
          if (run.status === 'done' || run.status === 'error' || run.status === 'failed') break;
        }
        if (run.status === 'done') {
          ans.textContent = (run.result && run.result.translation) || '（空）';
          status.textContent = '完成';
          copyBtn.disabled = false;
        } else {
          status.textContent = '翻译失败';
          ans.textContent = run.error || '运行失败';
        }
      } catch (err) { status.textContent = '出错'; ans.textContent = err.message; }
      runBtn.disabled = false;
    };
    runBtn.addEventListener('click', doRun);
    copyBtn.addEventListener('click', async () => {
      if (!ans.textContent || ans.textContent === '译文将显示在这里') return;
      try { await navigator.clipboard.writeText(ans.textContent); } catch (_) { /* 忽略 */ }
      copyBtn.textContent = '已复制';
      setTimeout(() => { copyBtn.textContent = '复制'; }, 1200);
    });
    ta.addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); doRun(); } });
    document.body.append(el('div', { class: 'mini-wrap' },
      el('div', { class: 'mini-head' }, el('span', {}, '术语工坊 · 小窗'), pair),
      el('div', { class: 'mini-langs' }, srcSel, el('span', { class: 'mini-arrow' }, '→'), dstSel),
      ta,
      el('div', { class: 'mini-row' }, runBtn, copyBtn, status),
      ans));
    document.title = '术语工坊 · 小窗';
    ta.focus();
  }

  // ---------------------------------------------------------------- themes
  // 主题档位与配色移植自 astock-platform（浅色/深色/高端/国色 + 自定义），
  // 只改 CSS 变量，不动任何功能；选择存本机 localStorage。
  const LS_THEME = 'ta_theme';
  const LS_CUSTOM = 'ta_theme_custom';
  const CUSTOM_DEFAULT = { bg: '#f7f4ee', card: '#ffffff', ink: '#2b2b2b', pri: '#3b5f8a' };
  const CUSTOM_PRESETS = [
    { name: '米白', bg: '#f7f4ee', card: '#ffffff', ink: '#2b2b2b', pri: '#3b5f8a' },
    { name: '淡蓝', bg: '#eef3fb', card: '#ffffff', ink: '#16202e', pri: '#2f5f9e' },
    { name: '淡青', bg: '#eef6f7', card: '#ffffff', ink: '#14262a', pri: '#0f7b8a' },
    { name: '宣纸', bg: '#f5f0e6', card: '#fffdf6', ink: '#2a2620', pri: '#3b5f8a' },
    { name: '暖灰', bg: '#f5f4f2', card: '#fffefc', ink: '#26241f', pri: '#7c5c46' },
    { name: '深灰蓝', bg: '#1b2430', card: '#232f3d', ink: '#e6edf5', pri: '#63a8ff' },
    { name: '墨绿夜', bg: '#101c18', card: '#17261f', ink: '#e3efe6', pri: '#4fbf8a' },
    { name: '绛紫夜', bg: '#140f1c', card: '#1d1628', ink: '#f0eaf7', pri: '#b48bff' },
    { name: '鎏金夜', bg: '#0f0d08', card: '#17140d', ink: '#f5eeda', pri: '#d9a441' },
    { name: '高端黑红', bg: '#0c0d0f', card: '#14161a', ink: '#f0f2f4', pri: '#f5453f' },
    { name: '深空灰', bg: '#1c1c1e', card: '#26262a', ink: '#f5f5f7', pri: '#2f95ff' },
    { name: '纯黑', bg: '#000000', card: '#101014', ink: '#f2f2f2', pri: '#5aa2ff' },
  ];
  const THEME_GROUPS = [
    { label: '浅色系', options: [
      ['paper', '米白·墨绿（默认）', ['#f4f1e9', '#fffdf8', '#1f5c55', '#c6402b']],
      ['feishu', '宝蓝·大厂规范', ['#f7f8fa', '#ffffff', '#3370ff', '#f54a45']],
      ['mist', '雾蓝灰', ['#e9edf2', '#ffffff', '#3d5a73', '#a8483c']],
      ['xuanzhi', '宣纸·靛蓝', ['#f5f0e6', '#fffdf6', '#3b5f8a', '#b0432f']],
    ] },
    { label: '深色系', options: [
      ['ink', '墨黑', ['#101114', '#17181c', '#5aa2ff', '#e2565c']],
      ['midnight', '黛蓝夜', ['#1b2430', '#232f3d', '#63a8ff', '#e2565c']],
      ['forest', '墨绿夜', ['#101c18', '#17261f', '#4fbf8a', '#e07a5f']],
      ['plum', '绛紫夜', ['#140f1c', '#1d1628', '#b48bff', '#ff7aa2']],
      ['gilt', '鎏金夜', ['#0f0d08', '#17140d', '#d9a441', '#e2565c']],
      ['space', '深空灰', ['#1c1c1e', '#26262a', '#2f95ff', '#ff453a']],
    ] },
    { label: '高端', options: [
      ['noirred', '黑红', ['#0c0d0f', '#14161a', '#f5453f', '#c9ced6']],
      ['camelgold', '驼金', ['#101423', '#181d2e', '#c9a25c', '#e2565c']],
    ] },
    { label: '国色', options: [
      ['haitang', '海棠红', ['#fdf0f1', '#fffafb', '#c02740', '#1f5c55']],
      ['yaqing', '鸦青', ['#12161a', '#1a2026', '#7d99a5', '#d8431f']],
      ['qinglv', '青绿', ['#eef6f7', '#ffffff', '#0f7b8a', '#c02740']],
      ['qiuxiang', '秋香', ['#f6f4e8', '#fffdf4', '#6a7b3f', '#a8552f']],
      ['luoxia', '落霞', ['#fdf1ea', '#fffaf4', '#a85a12', '#c02740']],
      ['zitan', '紫棠', ['#171226', '#201a33', '#9a7bd0', '#e2565c']],
      ['zhushi', '赭石', ['#1a1512', '#241d18', '#d99a5c', '#c05a3f']],
    ] },
    { label: '自定义', options: [['custom', '自定义', null]] },
  ];

  const LS_FONTS = 'ta_fonts';
  const FONT_EN = [
    ['system-ui', '系统默认'], ['Segoe UI', 'Segoe UI'], ['Roboto', 'Roboto'],
    ['Helvetica Neue', 'Helvetica Neue'], ['Arial', 'Arial'], ['Georgia', 'Georgia（衬线）'],
  ];
  const FONT_ZH = [
    ['Noto Sans CJK SC', '思源黑体'], ['PingFang SC', '苹方'], ['Microsoft YaHei', '微软雅黑'],
    ['Noto Serif CJK SC', '思源宋体（衬线）'], ['Songti SC', '宋体'], ['KaiTi', '楷体'],
  ];
  const FONT_JA = [
    ['Noto Sans CJK JP', 'Noto Sans CJK JP'], ['Hiragino Sans', 'Hiragino Sans'],
    ['Yu Gothic', 'Yu Gothic'], ['Meiryo', 'Meiryo'],
  ];
  const FONT_KO = [
    ['Noto Sans CJK KR', 'Noto Sans CJK KR'], ['Apple SD Gothic Neo', 'Apple SD Gothic Neo'],
    ['Malgun Gothic', 'Malgun Gothic'],
  ];
  const FONT_TH = [
    ['Noto Sans Thai', 'Noto Sans Thai'], ['Leelawadee UI', 'Leelawadee UI'], ['Tahoma', 'Tahoma'],
  ];
  const FONT_AR = [
    ['Noto Naskh Arabic', 'Noto Naskh Arabic'], ['Geeza Pro', 'Geeza Pro'], ['Tahoma', 'Tahoma'],
  ];
  const FONT_RU = [
    ['Noto Sans', 'Noto Sans'], ['Segoe UI', 'Segoe UI'], ['Helvetica Neue', 'Helvetica Neue'],
  ];
  // 按文字（script）配字体；越南语用拉丁字母，走「拉丁」字体。选不到的字体名浏览器自然回退。
  const SCRIPT_FONTS = {
    en: { label: '拉丁', options: FONT_EN },
    zh: { label: '简体中文', options: FONT_ZH },
    ja: { label: '日语', options: FONT_JA },
    ko: { label: '韩语', options: FONT_KO },
    th: { label: '泰语', options: FONT_TH },
    ar: { label: '阿拉伯语', options: FONT_AR },
    ru: { label: '西里尔（俄语）', options: FONT_RU },
  };
  const PANE_FONT_OPTIONS = [
    ['auto', '自动（跟随语言对）'],
    ...Object.entries(SCRIPT_FONTS).map(([key, meta]) => [key, meta.label]),
  ];
  const FONT_DEFAULTS = {
    en: 'system-ui', zh: 'Noto Sans CJK SC', ja: 'Noto Sans CJK JP', ko: 'Noto Sans CJK KR',
    th: 'Noto Sans Thai', ar: 'Noto Naskh Arabic', ru: 'Noto Sans', src: 'auto', dst: 'auto',
  };
  function fontPrefs() {
    // 旧格式（只有 en/zh）自动补齐新字段，向后兼容。
    try { return { ...FONT_DEFAULTS, ...(JSON.parse(localStorage.getItem(LS_FONTS) || '{}')) }; }
    catch (_) { return { ...FONT_DEFAULTS }; }
  }
  // 语言 → 文字桶：vi 等拉丁语言与其余未知语言都归「拉丁」。
  function langScript(lang) {
    return ({ zh: 'zh', ja: 'ja', ko: 'ko', th: 'th', ar: 'ar', ru: 'ru' })[lang] || 'en';
  }
  function scriptFontStack(f, script) {
    if (script === 'en') return 'var(--font-en)';
    if (script === 'zh') return 'var(--font-zh)';
    return `"${f[script] || 'system-ui'}", var(--font-en), var(--font-zh), system-ui, sans-serif`;
  }
  function applyFonts(prefs) {
    const f = prefs || fontPrefs();
    const root = document.documentElement;
    root.style.setProperty('--font-en', `"${f.en}", system-ui, sans-serif`);
    root.style.setProperty('--serif-en', `"${f.en}", Georgia, serif`);
    root.style.setProperty('--font-zh', `"${f.zh}", "Noto Sans CJK SC", sans-serif`);
    root.style.setProperty('--serif-zh', `"${f.zh}", "Noto Serif CJK SC", serif`);
    // 原文区 / 译文区字体：auto 时按翻译页当前语言对选栈，手动选了语言就用选的。
    const srcScript = f.src === 'auto' ? langScript(state.translate.source) : f.src;
    const dstScript = f.dst === 'auto' ? langScript(state.translate.target) : f.dst;
    root.style.setProperty('--font-src', scriptFontStack(f, srcScript));
    root.style.setProperty('--font-dst', scriptFontStack(f, dstScript));
    localStorage.setItem(LS_FONTS, JSON.stringify(f));
    // 原文区 / 译文区的字号与颜色（框上方工具条设置，存本机，刷新自动恢复）。
    [['ta.agent_fs', '--src-fs'], ['ta.answer_fs', '--answer-fs']].forEach(([ls, cssVar]) => {
      const v = parseInt(localStorage.getItem(ls) || '0', 10);
      if (v >= 12) root.style.setProperty(cssVar, `${v}px`); else root.style.removeProperty(cssVar);
    });
    [['ta.agent_color', '--src-color'], ['ta.answer_color', '--answer-color']].forEach(([ls, cssVar]) => {
      const v = localStorage.getItem(ls) || '';
      if (v) root.style.setProperty(cssVar, v); else root.style.removeProperty(cssVar);
    });
    Object.keys(SCRIPT_FONTS).forEach((key) => {
      const n = $(`#font-${key}`); if (n) n.value = f[key];
    });
    [['#font-src', 'src'], ['#font-dst', 'dst']].forEach(([sel, key]) => {
      const n = $(sel); if (n) n.value = f[key];
    });
    const tf = $('#ta-tool-font'); if (tf) tf.value = f.src;
    // Aa 面板打开时，按语种字体选择框实时跟随。
    $$('.ta-script-sel').forEach((s) => { s.value = f[s.dataset.script]; });
  }
  // 语言对切换后重算原文区 / 译文区字体变量。
  function updatePaneFonts() { applyFonts(); }

  function currentTheme() { return localStorage.getItem(LS_THEME) || 'paper'; }
  function customColors() {
    try { return { ...CUSTOM_DEFAULT, ...(JSON.parse(localStorage.getItem(LS_CUSTOM) || '{}')) }; }
    catch (_) { return { ...CUSTOM_DEFAULT }; }
  }
  function applyTheme(key, colors) {
    const root = document.documentElement;
    ['--c-bg', '--c-card', '--c-ink', '--c-pri'].forEach((v) => root.style.removeProperty(v));
    root.dataset.theme = key;
    if (key === 'custom') {
      const c = colors || customColors();
      root.style.setProperty('--c-bg', c.bg);
      root.style.setProperty('--c-card', c.card);
      root.style.setProperty('--c-ink', c.ink);
      root.style.setProperty('--c-pri', c.pri);
    }
    localStorage.setItem(LS_THEME, key);
    $$('.theme-swatch').forEach((b) => b.classList.toggle('active', b.dataset.theme === key));
    const sel = document.getElementById('theme-select');
    if (sel) sel.value = key;
  }
  function openCustomThemeModal() {
    const c = customColors();
    const inputs = {
      bg: el('input', { type: 'color', value: c.bg, class: 'color-in' }),
      card: el('input', { type: 'color', value: c.card, class: 'color-in' }),
      ink: el('input', { type: 'color', value: c.ink, class: 'color-in' }),
      pri: el('input', { type: 'color', value: c.pri, class: 'color-in' }),
    };
    const live = () => applyTheme('custom', { bg: inputs.bg.value, card: inputs.card.value, ink: inputs.ink.value, pri: inputs.pri.value });
    Object.values(inputs).forEach((i) => { i.oninput = live; });
    const presets = el('div', { class: 'preset-row', style: 'flex-wrap:wrap' }, ...CUSTOM_PRESETS.map((pt) => el('button', {
      type: 'button', class: 'btn sm ghost',
      onclick: () => { inputs.bg.value = pt.bg; inputs.card.value = pt.card; inputs.ink.value = pt.ink; inputs.pri.value = pt.pri; live(); },
    },
      el('span', { class: 'theme-dots', style: 'margin-right:6px' }, ...[pt.bg, pt.card, pt.pri].map((cc) => el('i', { style: `background:${cc}` }))),
      pt.name)));
    openModal({
      size: 'wide',
      title: '自定义主题',
      body: el('div', { class: 'stack' },
        el('div', { class: 'row' },
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '背景'), inputs.bg),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '卡片'), inputs.card),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '文字'), inputs.ink),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '主色'), inputs.pri)),
        el('p', { class: 'small muted', style: 'margin:0' }, '改动即时预览；只存本机浏览器，不碰服务器数据。'),
        presets),
      actions: [
        { label: '恢复默认', class: 'ghost', onClick: () => { localStorage.removeItem(LS_CUSTOM); applyTheme('paper'); $('#modal').close(); } },
        { label: '保存', class: 'primary', onClick: () => {
          localStorage.setItem(LS_CUSTOM, JSON.stringify({ bg: inputs.bg.value, card: inputs.card.value, ink: inputs.ink.value, pri: inputs.pri.value }));
          applyTheme('custom'); $('#modal').close(); toast('自定义主题已保存');
        } },
      ],
    });
  }

  // ------------------------------------------------------------------ scope
  function syncScope() {
    $('#scope-brand').value = productName(state.brand);
    $('#scope-version').value = state.version;
    $('#scope-project').value = state.project;
    localStorage.setItem('ta.brand', state.brand);
    localStorage.setItem('ta.version', state.version);
    localStorage.setItem('ta.project', state.project);
  }

  // Scope edits update state immediately but only re-render on Enter. Re-rendering
  // on blur would replace the element the user just clicked on.
  function readScope() {
    const brand = resolveBrand($('#scope-brand').value);
    const version = $('#scope-version').value.trim() || 'v8';
    const project = $('#scope-project').value.trim() || '*';
    state.brand = brand;
    state.version = version;
    state.project = project;
    syncScope();
    state.terms.loaded = false;
    state.corrections.loaded = false;
  }
  function applyScope() {
    readScope();
    renderView();
  }
  attachCombo($('#scope-brand'), 'brand', applyScope);
  attachCombo($('#scope-version'), 'version', applyScope);
  attachCombo($('#scope-project'), 'project', applyScope);
  ['#scope-brand', '#scope-version', '#scope-project'].forEach((selector) => {
    const node = $(selector);
    node.addEventListener('input', () => { readScope(); });
    node.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') { event.preventDefault(); node.blur(); applyScope(); }
    });
  });

  // ---- 自制范围下拉：跟随主题、细边框，替代原生 datalist 的粗弹窗 ----
  let comboPop = null;
  function closeCombo() {
    if (!comboPop) return;
    comboPop.input._comboOpen = false;
    comboPop.node.remove();
    comboPop = null;
  }

  // 候选项 = 配置的产品/项目 + 数据里出现过的范围 + 当前输入值。
  function scopeOptions(kind) {
    const products = state.overview?.products || [];
    const projects = state.overview?.projects || [];
    const brands = new Set(['*', state.brand, ...products.map((p) => p.id)]);
    const versions = new Set(['*', state.version]);
    const projectSet = new Set(['*', state.project, ...projects.map((p) => p.id)]);
    (state.overview?.scopes || []).forEach(({ brand, version, project }) => {
      brands.add(brand); versions.add(version);
      if (project) projectSet.add(project);
    });
    products.forEach((p) => {
      if (p.id === state.brand) (p.versions || []).forEach((v) => versions.add(v));
    });
    const nameOf = (id) => (products.find((p) => p.id === id) || {}).name || '';
    const projName = (id) => (projects.find((x) => x.id === id) || {}).name || '';
    if (kind === 'brand') return Array.from(brands).map((v) => ({ value: v, label: v === '*' ? '通用（*）' : nameOf(v) }));
    if (kind === 'version') return Array.from(versions).map((v) => ({ value: v, label: v === '*' ? '通用（*）' : '' }));
    return Array.from(projectSet).map((v) => ({
      value: v, label: v === '*' ? '通用（所有产品与项目）' : projName(v),
    }));
  }

  // optsFn 可传自定义候选源（如业务域建议），默认按 kind 取范围候选。
  function attachCombo(input, kind, onPick, optsFn) {
    const show = () => {
      if (input._comboSilent) return;
      const q = input.value.trim().toLowerCase();
      // 值为 * 或空时不过滤：表单里 * 表示通用，应看到全部候选而不是空列表。
      const opts = (optsFn ? optsFn() : scopeOptions(kind)).filter((o) =>
        !q || q === '*' || o.value.toLowerCase().includes(q) || (o.label || '').toLowerCase().includes(q));
      closeCombo();
      if (!opts.length) return;
      const pop = el('div', { class: 'combo-pop' });
      const pick = (o) => {
        closeCombo();
        input._comboSilent = true;
        input.value = o.value;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input._comboSilent = false;
        if (onPick) onPick();
      };
      const items = opts.map((o) => el('div', { class: 'combo-opt', role: 'option',
        onmousedown: (e) => { e.preventDefault(); pick(o); } },
        el('span', { class: 'v' }, o.label || o.value),
        o.label && o.label !== o.value && o.value !== '*' ? el('span', { class: 'n' }, o.value) : null));
      pop.append(...items);
      document.body.appendChild(pop);
      const rect = input.getBoundingClientRect();
      pop.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - pop.offsetWidth - 8))}px`;
      pop.style.top = `${rect.bottom + 4}px`;
      pop.style.minWidth = `${Math.max(rect.width, 190)}px`;
      // 与原生 select 同规则：下方放不下就向上翻，同一行里方向才不打架
      const ph = pop.offsetHeight;
      if (rect.bottom + 4 + ph > window.innerHeight - 8 && rect.top - 4 - ph > 8) {
        pop.style.top = `${Math.max(8, rect.top - 4 - ph)}px`;
      }
      comboPop = { node: pop, items, opts, idx: -1, input, pick };
      input._comboOpen = true;
    };
    const move = (delta) => {
      if (!comboPop || comboPop.input !== input) {
        show();
        if (!comboPop) return;
      }
      const n = comboPop.items.length;
      comboPop.idx = (comboPop.idx + delta + n) % n;
      comboPop.items.forEach((it, i) => it.classList.toggle('active', i === comboPop.idx));
      comboPop.items[comboPop.idx].scrollIntoView({ block: 'nearest' });
    };
    input.addEventListener('focus', show);
    input.addEventListener('input', show);
    // 只关自己的弹窗：焦点从 A 移到 B 时，A 的 blur 延时不能把 B 刚弹出的窗口关掉。
    input.addEventListener('blur', () => setTimeout(() => {
      if (comboPop && comboPop.input === input) closeCombo();
    }, 150));
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { e.preventDefault(); move(1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
      else if (e.key === 'Escape') { closeCombo(); }
      else if (e.key === 'Enter' && comboPop && comboPop.input === input) {
        e.preventDefault();
        if (comboPop.idx >= 0) comboPop.pick(comboPop.opts[comboPop.idx]);
        else closeCombo();
      }
    });
  }

  // ---- 全局主题化 select 弹层：拦截原生弹窗（白底、加粗、窄小、不跟主题），
  // 统一换成与 attachCombo 同款的 .combo-pop。个别 select 想保留原生行为加 data-raw-select。
  function openSelectCombo(sel) {
    closeCombo();
    const opts = Array.from(sel.options).map((o) => ({ value: o.value, label: o.textContent.trim() }));
    if (opts.length < 2) return;
    const pick = (o) => {
      closeCombo();
      if (sel.value !== o.value) {
        sel.value = o.value;
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      }
    };
    const pop = el('div', { class: 'combo-pop' });
    const items = opts.map((o) => el('div', { class: 'combo-opt', role: 'option',
      onmousedown: (e) => { e.preventDefault(); pick(o); } },
      el('span', { class: 'v' }, o.label)));
    pop.append(...items);
    // dialog 在 top-layer：弹层必须挂进 dialog 才会盖在其内容之上
    (sel.closest('dialog') || document.body).append(pop);
    const rect = sel.getBoundingClientRect();
    pop.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - pop.offsetWidth - 8))}px`;
    pop.style.top = `${rect.bottom + 4}px`;
    pop.style.minWidth = `${Math.max(rect.width, 170)}px`;
    const ph = pop.offsetHeight;
    if (rect.bottom + 4 + ph > window.innerHeight - 8 && rect.top - 4 - ph > 8) {
      pop.style.top = `${Math.max(8, rect.top - 4 - ph)}px`;
    }
    const idx = opts.findIndex((o) => o.value === sel.value);
    if (idx >= 0) items[idx].classList.add('active');
    comboPop = { node: pop, items, opts, idx, input: sel, pick };
    sel._comboOpen = true;
  }
  document.addEventListener('pointerdown', (e) => {
    const sel = e.target instanceof Element ? e.target.closest('select') : null;
    if (!sel || sel.disabled || sel.multiple || sel.hasAttribute('data-raw-select')) return;
    const wasOpen = comboPop && comboPop.input === sel;
    e.preventDefault();
    sel.focus({ preventScroll: true });
    if (wasOpen) closeCombo(); else openSelectCombo(sel);
  }, true);
  document.addEventListener('keydown', (e) => {
    const sel = e.target instanceof Element && e.target.tagName === 'SELECT' ? e.target : null;
    if (!sel || sel.hasAttribute('data-raw-select')) return;
    if (e.key === 'Escape' && comboPop && comboPop.input === sel) {
      e.preventDefault(); e.stopPropagation(); closeCombo();
    } else if (e.key === 'Enter' || e.key === ' ') {
      if (comboPop && comboPop.input === sel && comboPop.idx >= 0) {
        e.preventDefault(); comboPop.pick(comboPop.opts[comboPop.idx]);
      } else if (!comboPop || comboPop.input !== sel) { e.preventDefault(); openSelectCombo(sel); }
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!comboPop || comboPop.input !== sel) { openSelectCombo(sel); return; }
      const n = comboPop.items.length;
      comboPop.idx = (comboPop.idx + (e.key === 'ArrowDown' ? 1 : n - 1) + n) % n;
      comboPop.items.forEach((it, i) => it.classList.toggle('active', i === comboPop.idx));
      comboPop.items[comboPop.idx].scrollIntoView({ block: 'nearest' });
    }
  });
  document.addEventListener('focusout', (e) => {
    if (comboPop && comboPop.input === e.target) {
      const input = comboPop.input;
      setTimeout(() => { if (comboPop && comboPop.input === input) closeCombo(); }, 150);
    }
  });

  // 点面板外任意处关闭 Aa 样式面板（全局只注册一次）。
  // 注意：面板内按钮点击后会重建面板，冒泡到 document 时 target 已脱离 DOM，
  // 这种情况（isConnected=false）属于内部点击，不能关面板。
  document.addEventListener('click', (e) => {
    const p = document.querySelector('.ta-panel:not([hidden])');
    if (p && e.target.isConnected && !p.contains(e.target) && !e.target.closest('.ta-aa')) {
      p.hidden = true;
      const aa = document.querySelector('.ta-aa');
      if (aa) aa.classList.remove('active');
    }
  });

  // ------------------------------------------------------------------ chrome
  const VIEW_META = {
    translate: { eyebrow: 'QUICK', title: '即时翻译', sub: '翻译单段文本；检索、起草、校订与守卫过程实时展开。' },
    docs: { eyebrow: 'DOCS', title: '文档翻译', sub: '上传或粘贴文档，逐段翻译；沿用同一套术语、纠错与人设，支持导出原格式。' },
    learn: { eyebrow: 'STUDY', title: '学习', sub: '从文档或群聊中抽取候选术语与纠错，确认后生效。' },
    terms: { eyebrow: 'GLOSSARY', title: '术语表', sub: '按产品、版本、项目隔离；仅已启用术语进入翻译。' },
    corrections: { eyebrow: 'MEMORY', title: '纠错记忆', sub: '记录“不要这样译，要那样译”；已启用条目注入翻译并经守卫复核。' },
    personas: { eyebrow: 'VOICE', title: '人设', sub: '设定称呼、语气与面向；可新建、复制、编辑。' },
    polish: { eyebrow: 'POLISH', title: '润色场景', sub: '“先润色原文”的场景库：内置 15 个，支持自定义。' },
    history: { eyebrow: 'CONVERSATIONS', title: '历史对话', sub: '翻译自动留档；可回看、修改译文并提炼人设。' },
    plugins: { eyebrow: 'PLUGINS', title: '插件', sub: '插件文件夹：术语包、人设、提示词补充与可选钩子。' },
    settings: { eyebrow: 'SETTINGS', title: '设置', sub: 'OpenAI 兼容协议：Ollama、llama.cpp、vLLM 或云端 API。' },
  };

  const DRAWER_VIEWS = new Set(['learn', 'terms', 'corrections', 'personas', 'polish', 'plugins', 'history', 'settings']);
  const DRAWER_TABS = [
    ['learn', '学习'], ['terms', '术语表'], ['corrections', '纠错记忆'],
    ['personas', '人设'], ['polish', '润色场景'], ['plugins', '插件市场'], ['history', '历史对话'], ['settings', '设置'],
  ];

  function drawerOpen() { return DRAWER_VIEWS.has(state.view); }
  function activeView() { return drawerOpen() ? $('#drawer-body') : document.getElementById('view'); }
  function activeActions() { return drawerOpen() ? $('#drawer-actions') : document.getElementById('page-actions'); }

  function buildDrawerTabs() {
    $('#drawer-tabs').replaceChildren(...DRAWER_TABS.map(([key, label]) => el('a',
      { href: `#/${key}`, 'data-view': key }, label)));
  }

  function setDrawerChrome(view) {
    const meta = VIEW_META[view] || VIEW_META.translate;
    $('#drawer-eyebrow').textContent = meta.eyebrow;
    $('#drawer-title').textContent = meta.title;
    $$('#drawer-tabs a').forEach((a) => a.classList.toggle('active', a.dataset.view === view));
  }

  function closeDrawer() { location.hash = '#/translate'; }

  function setChrome(view) {
    const inDrawer = DRAWER_VIEWS.has(view);
    const meta = VIEW_META[inDrawer ? 'translate' : view] || VIEW_META.translate;
    $('#page-eyebrow').textContent = meta.eyebrow;
    $('#page-title').textContent = meta.title;
    $('#page-sub').textContent = meta.sub;
    $$('.nav a').forEach((link) => link.classList.toggle('active', link.dataset.view === view));
    const drawerBtn = $('#open-drawer');
    if (drawerBtn) drawerBtn.classList.toggle('active', inDrawer);
    if (inDrawer) setDrawerChrome(view);
  }

  async function refreshOverview() {
    try {
      state.overview = await api('/api/overview');
      const backend = state.overview.backend;
      const routing = state.overview.backend_status || {};
      const pill = $('#backend-pill');
      pill.classList.remove('live', 'demo', 'error');
      if (backend.backend === 'mock' || routing.mock) {
        pill.classList.add('demo');
        $('#backend-label').textContent = '演示模式（离线）';
      } else if (routing.active_model) {
        pill.classList.add('live');
        $('#backend-label').textContent = `已选 ${routing.active_model.name || routing.active_model.model} · ${routing.active_model.model}`;
      } else if (backend.backend === 'auto' || routing.mode === 'auto') {
        pill.classList.add('live');
        $('#backend-label').textContent = routing.local?.reachable
          ? `自动路由 · 探测到 ${routing.local.model || routing.local.base_url}`
          : '自动路由 · 未探测到本机端点';
      } else {
        pill.classList.add('live');
        $('#backend-label').textContent = `已配置 · ${backend.model}`;
      }
    } catch (error) {
      $('#backend-pill').classList.add('error');
      $('#backend-label').textContent = '无法连接本地服务';
    }
    await refreshRailHistory();
  }

  async function refreshRailHistory() {
    const box = $('#rail-history');
    try {
      // 左栏「最近会话」= 翻译对话 + 文档翻译会话，按时间合并排序、集中展示
      const [histRes, docRes] = await Promise.all([
        api(`/api/history?brand=${encodeURIComponent(state.brand)}&version=${encodeURIComponent(state.version)}&project=${encodeURIComponent(state.project)}&limit=8`),
        api(`/api/doc-sessions?brand=${encodeURIComponent(state.brand)}&version=${encodeURIComponent(state.version)}&project=${encodeURIComponent(state.project)}&limit=8`).catch(() => ({ items: [] })),
      ]);
      const rows = [
        ...(histRes.items || []).map((entry) => ({ kind: 'hist', at: entry.created_at || '', entry })),
        ...(docRes.items || []).map((item) => ({ kind: 'doc', at: item.updated_at || item.created_at || '', item })),
      ].sort((a, b) => String(b.at).localeCompare(String(a.at))).slice(0, 12);
      if (!rows.length) { box.hidden = true; return; }
      box.hidden = false;
      const onDocs = currentView() === 'docs';
      const currentDocId = localStorage.getItem('ta.doc_session');
      $('#rail-history-list').replaceChildren(...rows.map((row) => {
        if (row.kind === 'hist') {
          const entry = row.entry;
          return el('button', {
            class: `rail-hist-item${entry.id === state.lastLoadedHistory ? ' active' : ''}`,
            'data-hist-id': entry.id,
            title: entry.source_text,
            onclick: () => loadHistoryToHome(entry),
          },
            el('span', { class: 'rail-hist-src' }, entry.source_text),
            el('span', { class: 'rail-hist-meta' },
              `${entry.source_lang}→${entry.target_lang}`,
              entry.edited ? el('span', { class: 'rail-hist-edited' }, '已修改') : null,
              el('span', { style: 'flex:1' }),
              (entry.created_at || '').slice(5, 16)));
        }
        const item = row.item;
        const list = item.chunks || [];
        const done = list.filter((c) => c.status === 'done').length;
        return el('button', {
          class: `rail-hist-item${onDocs && currentDocId === item.id ? ' active' : ''}`,
          'data-doc-id': item.id,
          title: item.filename || '粘贴文本',
          onclick: () => {
            localStorage.setItem('ta.doc_session', item.id);
            if (currentView() === 'docs') renderView(); else location.hash = '#/docs';
          },
        },
          el('span', { class: 'rail-hist-src' }, item.filename || '粘贴文本'),
          el('span', { class: 'rail-hist-meta' },
            el('span', { class: 'rail-hist-doc' }, '文档'),
            `${item.source_lang}→${item.target_lang}`,
            el('span', { style: 'flex:1' }),
            `${done}/${list.length} 段`,
            (item.updated_at || item.created_at || '').slice(5, 16)));
      }));
    } catch (_) { box.hidden = true; }
  }

  function loadHistoryToHome(entry) {
    // Load a past conversation back onto the home page: source text in the
    // input, its saved translation shown as the last result (editable via
    // 「修改译文」, which records a correction against this history id).
    const t = state.translate;
    t.text = entry.source_text;
    t.result = {
      translation: entry.final_text,
      history_id: entry.id,
      guard_status: entry.guard_status,
      backend: '', model: entry.model || '',
      persona: null, used_plugins: [], term_hits: [], memory_hits: [],
    };
    t.run = entry.steps && entry.steps.length ? { steps: entry.steps } : null;
    saveTranslateSession();
    state.lastLoadedHistory = entry.id;
    $$('.rail-hist-item').forEach((item) => item.classList.toggle('active', item.dataset.histId === entry.id));
    if (location.hash !== '#/translate') location.hash = '#/translate';
    else renderView();
  }

  async function refreshPersonas() {
    state.personas = await api('/api/personas');
  }

  async function refreshPlugins() {
    state.plugins = await api('/api/plugins');
  }

  async function refreshModels() {
    try {
      const payload = await api('/api/models');
      state.models = payload.models || [];
      state.activeModel = payload.active_model || '';
      state.modelStatus = payload.status || null;
    } catch (_) { /* older backend or transient error */ }
  }

  function pairMatches(pattern, pair) {
    if (!pattern || pattern === '*' || pattern === pair) return true;
    const [ps, pt] = String(pattern).split('-');
    const [s, t] = pair.split('-');
    return (ps === '*' || ps === s) && (pt === '*' || pt === t);
  }

  function modelScopeText(m) {
    const bits = [];
    if (m.lang_pairs && m.lang_pairs.length) bits.push(m.lang_pairs.join(', '));
    if (m.domains && m.domains.length) bits.push(m.domains.join(', '));
    return bits.length ? bits.join(' · ') : '通用';
  }

  function scopedModelFor(pair, domain) {
    return state.models.find((m) => {
      if (!(m.lang_pairs?.length || m.domains?.length)) return false;
      if (m.lang_pairs?.length && !m.lang_pairs.some((p) => pairMatches(p, pair))) return false;
      if (m.domains?.length && !(domain && m.domains.some((d) => d === '*' || d === domain))) return false;
      return true;
    });
  }

  function currentModelLabel() {
    const t = state.translate;
    const pair = `${t.source}-${t.target}`;
    const domain = (t.domain || '').trim();
    const scoped = scopedModelFor(pair, domain);
    if (scoped) return `专用 · ${scoped.name || scoped.model} · ${scoped.model}`;
    const active = state.models.find((m) => m.id === state.activeModel);
    if (active) return `${active.name || active.model} · ${active.model}`;
    const status = state.modelStatus || {};
    if (status.active_model) return `${status.active_model.name || status.active_model.model} · ${status.active_model.model}`;
    if (status.mock) return '演示模式';
    if (status.local && status.local.reachable) return `自动探测 · ${status.local.model}`;
    if (status.cloud && status.cloud.configured) return `云端 · ${status.cloud.model}`;
    return '未配置模型';
  }

  function refreshModelTag() {
    const tag = document.querySelector('#current-model-tag');
    if (tag) tag.textContent = currentModelLabel();
  }

  // ---- 共用翻译菜单：即时翻译与文档翻译复用同一套语言对/模型/深度/润色/偏好控件 ----
  // 排版同款（.pane-lang 胶囊、.model-pick、details.prefs），状态同一份（state.translate + ta.pref_*）。
  async function buildTranslationMenu(t, { onLangChange, onModelChange } = {}) {
    if (!state.polishStyles) {
      try {
        const st = await api('/api/settings');
        state.polishStyles = ((st.config || {}).polish || {}).styles || [];
      } catch (_) { state.polishStyles = []; }
    }
    let countryOptions = [];
    try {
      const pluginList = await api('/api/plugins');
      const set = new Set();
      (pluginList.plugins || []).forEach((pl) => (pl.countries || []).forEach((c) => set.add(c)));
      countryOptions = Array.from(set).sort((a, b) => (COUNTRY_NAMES[a] || a).localeCompare(COUNTRY_NAMES[b] || b, 'zh'));
    } catch (_) { /* optional */ }
    const sourceSelect = el('select', { onchange: (e) => { t.source = e.target.value; refreshModelTag(); savePref({ source: t.source }); if (onLangChange) onLangChange(); } }, langOptions(t.source));
    const targetSelect = el('select', { onchange: (e) => { t.target = e.target.value; refreshModelTag(); savePref({ target: t.target }); if (onLangChange) onLangChange(); } }, langOptions(t.target));
    autosizeSelect(sourceSelect);
    autosizeSelect(targetSelect);
    const langGroup = el('span', { class: 'ta-fold' },
      el('span', { class: 'pane-lang' }, '源语言', sourceSelect),
      el('span', { class: 'ta-arrow' }, '→'),
      el('span', { class: 'pane-lang' }, '目标语言', targetSelect));
    const modelSelect = el('select', {
      onchange: async (e) => {
        const id = e.target.value;
        try {
          if (id) await api(`/api/models/${encodeURIComponent(id)}/activate`, { method: 'POST' });
          else await api('/api/models/deactivate', { method: 'POST' });
          await refreshModels();
          await refreshOverview();
          refreshModelTag();
          applyFold();
          if (onModelChange) onModelChange();
          toast(`已切换到：${currentModelLabel()}`);
        } catch (error) { toast(error.message, true); }
      },
    },
      el('option', { value: '', selected: !state.activeModel }, '自动路由 / 探测'),
      state.models.map((m) => el('option', { value: m.id, selected: m.id === state.activeModel },
        `${m.name || m.model} · ${m.model}`))
    );
    autosizeSelect(modelSelect);
    const modelRight = el('span', { class: 'ta-fold' },
      el('label', { class: 'model-pick' },
        el('span', { class: 'small muted' }, '模型'),
        modelSelect
      ),
      el('span', { class: 'tag neutral', id: 'current-model-tag', title: '当前使用的模型' }, currentModelLabel()),
      el('span', { class: 'small muted', title: '当前工作范围（产品 · 版本 · 项目）' }, scopeLabel()));
    const deepToggle = el('input', { type: 'checkbox', checked: t.deep !== false, onchange: (e) => { t.deep = e.target.checked; savePref({ deep: t.deep }); } });
    const polishStyleSelect = el('select', { class: 'input', style: 'height:28px;padding:3px 8px;font-size:12.5px;width:auto;max-width:150px',
      onchange: (e) => { t.polish_style = e.target.value; } },
      el('option', { value: '', selected: !t.polish_style }, '默认（见设置）'),
      (state.polishStyles || []).map((st) => el('option', {
        value: st.key, selected: st.key === t.polish_style, title: st.instruction || '',
      }, st.label || st.key)));
    // 紧凑内联：下拉在前、文字在后，出现/隐藏都不改变标题行高度
    const polishStyleWrap = el('label', { class: 'inline-toggle', style: t.polish ? '' : 'display:none' },
      polishStyleSelect, el('span', { class: 'small muted' }, '润色场景'));
    const polishToggle = el('input', { type: 'checkbox', checked: !!t.polish,
      onchange: (e) => { t.polish = e.target.checked; polishStyleWrap.style.display = t.polish ? '' : 'none'; savePref({ polish: t.polish }); } });
    const toggleRow = el('div', { class: 'row row-tight', style: 'align-items:center;margin-top:10px;min-height:28px' },
      el('label', { class: 'inline-toggle' }, deepToggle, '深度思考（多轮自校订）'),
      el('label', { class: 'inline-toggle', title: '先用原文语言润色：补礼貌用语、修错别字，意思与编号不变' }, polishToggle, '先润色原文'),
      polishStyleWrap,
      el('span', { class: 'spacer' }));
    const personaSelect = el('select', { class: 'input pref-ctl', onchange: (e) => { t.persona = e.target.value; savePref({ persona: t.persona }); } },
      el('option', { value: '' }, '自动选择（按品牌/版本/语言对匹配）'),
      state.personas.map((persona) => el('option', {
        value: persona.id, selected: persona.id === t.persona,
      }, `${persona.name} · ${persona.lang_pair === '*' ? '通用' : persona.lang_pair}${persona.origin.startsWith('plugin:') ? ' · 插件' : ''}`))
    );
    const countrySelect = el('select', { class: 'input pref-ctl', onchange: (e) => { t.country = e.target.value; savePref({ country: t.country }); } },
      el('option', { value: '', selected: !t.country }, '自动（不限定地区）'),
      countryOptions.map((c) => el('option', { value: c, selected: c === t.country }, countryLabel(c))));
    const prefs = el('details', { class: 'prefs' },
      el('summary', {}, '翻译偏好',
        el('span', { class: 'prefs-hint' }, '人设、业务域、目标地区（可选）'),
        el('span', { class: 'prefs-chev' }, '▾')),
      el('div', { class: 'prefs-row' },
        el('label', { class: 'pref-field' }, el('span', { class: 'lbl' }, '人设'), personaSelect),
        el('label', { class: 'pref-field' }, el('span', { class: 'lbl' }, '业务域（可选）'),
          el('input', { class: 'input pref-ctl', style: 'width:180px', placeholder: '如 财务 / 供应链 / 平台', value: t.domain,
            oninput: (e) => { t.domain = e.target.value; refreshModelTag(); savePref({ domain: t.domain }); } })),
        el('label', { class: 'pref-field' }, el('span', { class: 'lbl' }, '目标地区（禁词）'), countrySelect)));
    // ---- 顶栏可折叠：语言对/模型设定好后折成一行摘要（两页共用，偏好存 ta.top_fold）----
    const foldSum = el('span', { class: 'ta-fold-sum', title: '点击展开重新选择' });
    foldSum.addEventListener('click', () => setFold(false));
    const foldBtn = el('button', { class: 'ta-fold-btn' });
    foldBtn.addEventListener('click', () => setFold(localStorage.getItem('ta.top_fold') !== '1'));
    function foldSummary() {
      const s = sourceSelect.options[sourceSelect.selectedIndex]?.text || t.source;
      const d = targetSelect.options[targetSelect.selectedIndex]?.text || t.target;
      foldSum.textContent = `${s} → ${d} · ${currentModelLabel()}`;
    }
    function applyFold() {
      // 精简模式下强制折成摘要（不覆盖用户自己的 ta.top_fold 偏好）
      const folded = document.body.classList.contains('zen') || localStorage.getItem('ta.top_fold') === '1';
      langGroup.style.display = folded ? 'none' : 'inline-flex';
      modelRight.style.display = folded ? 'none' : 'inline-flex';
      foldSum.style.display = folded ? 'inline-flex' : 'none';
      if (folded) foldSummary();
      foldBtn.textContent = folded ? '▸' : '▾';
      foldBtn.title = folded ? '展开语言对 / 模型选择' : '收起为一行摘要（设定好后不用一直看）';
    }
    function setFold(folded) {
      localStorage.setItem('ta.top_fold', folded ? '1' : '0');
      applyFold();
    }
    // 挂载到 DOM 后调用：自适应宽度 + 业务域自制下拉
    function finish() {
      autosizeSelect(personaSelect, 26);
      autosizeSelect(countrySelect, 26);
      const domainInput = prefs.querySelector('.prefs-row input.pref-ctl');
      if (domainInput) {
        attachCombo(domainInput, 'domain', null,
          () => domainSuggestions().map((d) => ({ value: d, label: '' })));
      }
    }
    return { langGroup, sourceSelect, targetSelect, modelRight, modelSelect, toggleRow, prefs, finish,
      foldSum, foldBtn, applyFold };
  }

  // ---------------------------------------------------------------- history
  async function refreshHistory() {
    const h = state.history;
    const params = new URLSearchParams({ limit: String(h.limit), offset: '0' });
    if (h.q.trim()) params.set('q', h.q.trim());
    if (h.editedOnly) params.set('edited_only', 'true');
    params.set('project', state.project);
    try {
      const data = await api(`/api/history?${params.toString()}`);
      h.items = data.items || [];
      h.total = data.total || 0;
    } catch (error) {
      h.items = [];
      h.total = 0;
      toast(error.message, true);
    }
  }

  async function distillPersona(button) {
    const t = state.translate;
    const label = button ? button.textContent : '';
    if (button) { button.disabled = true; button.textContent = '提炼中（可能要几十秒）'; }
    try {
      const res = await api('/api/personas/distill', {
        method: 'POST',
        body: {
          brand: state.brand, version: state.version, project: state.project,
          source_lang: t.source, target_lang: t.target,
        },
      });
      await refreshPersonas();
      toast(`已提炼人设「${res.persona.name}」 · ${res.note}`);
      renderView();
    } catch (error) {
      toast(error.message, true);
    } finally {
      if (button) { button.disabled = false; button.textContent = label; }
    }
  }

  function openHistoryDetail(entry) {
    const stepsBox = el('div', { class: 'trajectory' });
    if ((entry.steps || []).length) renderStepsInto(stepsBox, entry.steps);
    else stepsBox.append(el('p', { class: 'small muted' }, '这条记录没有保存思考过程（旧记录或一次性翻译）。'));
    openModal({
      size: 'wide',
      title: `完整记录 · ${entry.source_lang}→${entry.target_lang} · ${entry.created_at.slice(0, 16).replace('T', ' ')}`,
      body: el('div', { class: 'stack' },
        el('div', {},
          el('p', { class: 'lbl', style: 'margin:0 0 4px' }, '原文'),
          el('p', { class: 'small src-text', style: 'margin:0;white-space:pre-wrap;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:10px 12px' }, entry.source_text)),
        entry.polished_source ? el('div', {},
          el('p', { class: 'lbl', style: 'margin:0 0 4px' }, '润色后原文（实际送去翻译的）'),
          el('p', { class: 'small polished-src', style: 'margin:0;white-space:pre-wrap;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:10px 12px' }, entry.polished_source)) : null,
        el('div', {},
          el('p', { class: 'lbl', style: 'margin:0 0 4px' }, `思考过程（${(entry.steps || []).length} 步）`),
          stepsBox),
        el('div', {},
          el('p', { class: 'lbl', style: 'margin:0 0 4px' }, '最终译文'),
          el('p', { class: 'dst-text', style: 'margin:0;white-space:pre-wrap;line-height:1.7;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:10px 12px' }, entry.final_text),
          el('div', { style: 'margin-top:6px;display:flex;gap:6px;flex-wrap:wrap' },
            entry.edited ? el('span', { class: 'tag approved' }, '已人工修正') : null,
            entry.guard_status && entry.guard_status !== 'clean'
              ? el('span', { class: `tag ${entry.guard_status}` }, `守卫：${GUARD_LABEL[entry.guard_status] || entry.guard_status}`) : null,
            entry.model ? el('span', { class: 'tag neutral' }, entry.model) : null,
            entry.project && entry.project !== '*' ? el('span', { class: 'tag neutral' }, `项目 ${entry.project}`) : null))),
    });
  }

  function openHistoryEditModal(entry) {
    const area = el('textarea', { class: 'input', rows: 5 }, entry.final_text);
    openModal({
      size: 'wide',
      title: '修改译文（自动记为纠错记忆）',
      body: el('div', { class: 'stack' },
        el('p', { class: 'small muted', style: 'margin:0' }, `原文：${entry.source_text}`),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '修正后的译文'), area),
        el('p', { class: 'small muted', style: 'margin:0' },
          '旧译文记为被拒绝，新译文记为待提炼纠错（启用后生效）。'),
      ),
      actions: [{
        label: '保存修改', class: 'primary',
        onClick: async () => {
          const value = area.value.trim();
          if (!value) { toast('译文不能为空', true); return; }
          try {
            const res = await api(`/api/history/${entry.id}`, { method: 'PUT', body: { final_text: value } });
            $('#modal').close();
            toast(res.correction ? '已保存，并写入纠错记忆（已启用）' : '译文已保存（内容未变化）');
            await refreshHistory();
            renderView();
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
  }

  async function buildDocSessionsCard() {
    try {
      const res = await api(`/api/doc-sessions?brand=${encodeURIComponent(state.brand)}&version=${encodeURIComponent(state.version)}&project=${encodeURIComponent(state.project)}&limit=12`);
      const items = res.items || [];
      if (!items.length) return null;
      return el('section', { class: 'card' },
        el('div', { class: 'card-head' }, el('div', {},
          el('h2', { class: 'card-title' }, '文档翻译历史'),
          el('p', { class: 'card-sub' }, '整篇文档翻译记录；打开可恢复译文与过程。'))),
        el('div', { class: 'stack' }, items.map((item) => {
          const chunkList = item.chunks || [];
          const done = chunkList.filter((c) => c.status === 'done').length;
          return el('div', { class: 'row row-tight', style: 'align-items:center;gap:10px;flex-wrap:wrap' },
            el('span', { class: 'small muted', style: 'white-space:nowrap' }, (item.updated_at || item.created_at || '').slice(0, 16).replace('T', ' ')),
            el('span', { style: 'font-weight:600' }, item.filename || '（粘贴文本）'),
            el('span', { class: 'tag neutral' }, `${item.source_lang}→${item.target_lang}`),
            el('span', { class: 'small muted' }, `${done}/${chunkList.length} 段已译`),
            el('span', { class: 'spacer' }),
            el('button', { class: 'btn sm', onclick: () => {
              localStorage.setItem('ta.doc_session', item.id);
              if (currentView() === 'docs') renderView(); else location.hash = '#/docs';
            } }, '打开'),
            el('button', { class: 'btn sm ghost', onclick: async () => {
              try {
                await api(`/api/doc-sessions/${encodeURIComponent(item.id)}`, { method: 'DELETE' });
                toast('已删除文档翻译记录');
                refreshRailHistory();
                renderView();
              } catch (error) { toast(error.message, true); }
            } }, '删除'));
        })));
    } catch (_) { return null; }
  }

  async function renderHistory() {
    await refreshHistory();
    const h = state.history;
    activeActions().replaceChildren(
      el('button', {
        class: 'btn primary', title: '从历史对话与已启用纠错中提炼一个可编辑人设',
        onclick: (event) => distillPersona(event.target),
      }, '从历史提炼人设'),
      el('button', { class: 'btn', onclick: () => { refreshHistory().then(renderView); } }, '刷新'),
    );
    const filter = el('div', { class: 'row', style: 'align-items:flex-end' },
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '搜索'),
        el('input', {
          class: 'input', placeholder: '原文 / 译文', value: h.q,
          oninput: (e) => { h.q = e.target.value; },
          onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); renderView(); } },
        })),
      el('label', { class: 'field', style: 'flex:0 0 auto' },
        el('span', { class: 'lbl' }, '筛选'),
        el('select', {
          class: 'input', onchange: (e) => { h.editedOnly = e.target.value === 'edited'; renderView(); },
        },
          el('option', { value: '' }, '全部对话'),
          el('option', { value: 'edited', selected: h.editedOnly }, '只看我修改过的'))),
      el('div', { class: 'field', style: 'flex:0 0 auto' },
        el('button', { class: 'btn', onclick: () => { renderView(); } }, '筛选')),
      el('div', { class: 'field', style: 'flex:0 0 auto;justify-content:flex-end' },
        el('span', { class: 'small muted' }, `共 ${h.total} 条记录`)),
    );
    const table = h.items.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'data' },
      el('thead', {}, el('tr', {},
        el('th', {}, '时间'), el('th', {}, '语言对'), el('th', {}, '原文'),
        el('th', {}, '译文 / 标记'), el('th', {}, '操作'))),
      el('tbody', {}, h.items.map((entry) => el('tr', {},
        el('td', { class: 'small muted', style: 'white-space:nowrap' }, (entry.created_at || '').slice(0, 16).replace('T', ' ')),
        el('td', { class: 'mono small', style: 'white-space:nowrap' }, `${entry.source_lang}→${entry.target_lang}`),
        el('td', { class: 'cell-source' }, entry.source_text),
        el('td', { class: 'cell-note' },
          entry.final_text,
          el('div', { style: 'margin-top:4px;display:flex;gap:6px;flex-wrap:wrap' },
            entry.edited ? el('span', { class: 'tag approved' }, '已人工修正') : null,
            entry.guard_status && entry.guard_status !== 'clean'
              ? el('span', { class: `tag ${entry.guard_status}` }, `守卫：${GUARD_LABEL[entry.guard_status] || entry.guard_status}`) : null,
            entry.model ? el('span', { class: 'tag neutral' }, entry.model) : null,
            entry.project && entry.project !== '*' ? el('span', { class: 'tag neutral' }, `项目 ${entry.project}`) : null)),
        el('td', { class: 'cell-actions', style: 'white-space:nowrap' },
          el('button', { class: 'btn sm ghost', onclick: () => openHistoryDetail(entry) }, '查看'),
          el('button', { class: 'btn sm primary', onclick: () => openHistoryEditModal(entry) }, '修改'),
          el('button', {
            class: 'btn sm ghost',
            onclick: () => {
              state.translate.text = entry.source_text;
              state.translate.source = entry.source_lang;
              state.translate.target = entry.target_lang;
              state.translate.result = null;
              state.translate.run = entry.steps && entry.steps.length ? { steps: entry.steps } : null;
              saveTranslateSession();
              location.hash = '#/translate';
              toast('已填入翻译页，可重新运行');
            },
          }, '填入'),
          el('button', {
            class: 'btn sm ghost',
            onclick: async () => {
              if (!window.confirm('删除这条历史记录？')) return;
              try {
                await api(`/api/history/${entry.id}`, { method: 'DELETE' });
                toast('已删除');
                await refreshHistory();
                renderView();
              } catch (error) { toast(error.message, true); }
            },
          }, '删除')),
      )))
    )) : emptyBlock('还没有翻译记录', '到「翻译」页跑一次，这里就会自动留档每一次原文与译文。');
    const docCard = await buildDocSessionsCard();
    activeView().replaceChildren(
      el('section', { class: 'card' }, filter),
      el('section', { class: 'card card-flush' }, table),
      ...(docCard ? [docCard] : []),
    );
  }

  // ------------------------------------------------------------------ router
  // ================================================================== docs 工作台
  // 切分：按空行分段合并到 ~1200 字/段；单段超长按行再切；保持原文顺序与结构。
  function splitDoc(text, max = 1200) {
    const paras = String(text).replace(/\r\n/g, '\n').split(/\n{2,}/);
    const out = [];
    let buf = '';
    const push = (s) => { const v = s.trim(); if (v) out.push(v); };
    for (const raw of paras) {
      const p = raw.trimEnd();
      if (!p) continue;
      if (buf && (buf + '\n\n' + p).length > max) { push(buf); buf = p; }
      else buf = buf ? `${buf}\n\n${p}` : p;
      while (buf.length > max * 1.6) {
        const cut = buf.lastIndexOf('\n', max);
        if (cut <= 0) { push(buf.slice(0, max)); buf = buf.slice(max); }
        else { push(buf.slice(0, cut)); buf = buf.slice(cut + 1); }
      }
    }
    push(buf);
    return out;
  }

  async function renderDocs() {
    const t = state.translate;
    let chunks = [];
    let running = false;
    const chunkStates = [];   // { status, translation, steps, result, error }
    let sourceFile = null;        // 上传的原文件（用于原格式导出）
    let segments = null;          // [{ id, text, kind }]，有则按段 id 回填
    let canExport = false;
    // 导出模式：format=回填原格式（docx/xlsx/pptx）；text=下载译文全文（txt/md，结构与原文一致）
    let exportMode = null;
    let exportTextExt = null;
    function setExportMode(mode, ext) {
      exportMode = mode; exportTextExt = ext;
      exportBtn.hidden = !mode;
      exportBtn.textContent = mode === 'text' ? '导出译文' : '导出原格式';
      exportBtn.title = mode === 'text'
        ? '下载译文全文文件（Markdown/文本结构与原文一致）'
        : '把译文按段落 id 回填到原文件（保留样式/表格/幻灯片）';
    }
    // txt/md 虽不能回填原格式，但译文本身就是同结构文档，可直接下载
    function textExportExt(name) {
      const ext = (String(name || '').match(/\.[^.]+$/) || [''])[0].toLowerCase();
      if (ext === '.md' || ext === '.markdown') return 'md';
      if (ext === '.txt') return 'txt';
      return null;
    }
    function downloadText(text, filename) {
      const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = el('a', { href: url, download: filename });
      a.click();
      URL.revokeObjectURL(url);
    }
    const status = el('p', { class: 'small muted', style: 'margin:0' }, '上传或粘贴文档后开始。');
    const fileInput = el('input', {
      class: 'input', type: 'file', multiple: true,
      accept: '.txt,.md,.markdown,.docx,.pdf,.xlsx,.xlsm,.pptx,.csv,.html,.htm,text/plain,text/markdown',
      style: 'padding:4px 8px',
      onchange: async () => {
        const files = fileInput.files ? Array.from(fileInput.files) : [];
        if (!files.length) return;
        if (running) { toast('正在翻译，先等完成', true); fileInput.value = ''; return; }
        if (files.length === 1) await loadSingleFile(files[0]);
        else await runBatch(files);
        fileInput.value = '';
      },
    });
    async function loadSingleFile(f) {
      fileInput.dataset.name = f.name.replace(/\.[^.]+$/, '');
      sourceFile = f;
      status.textContent = `正在解析 ${f.name}`;
      try {
        // 后端解析：txt/md/docx/pdf/xlsx/pptx/html/csv；docx/xlsx/pptx 带段落定位，
        // 翻译完可回填原格式导出
        const parsed = await uploadSegments(f);
        segments = parsed.segments || [];
        canExport = !!parsed.can_export;
        setExportMode(canExport ? 'format' : (textExportExt(f.name) ? 'text' : null), textExportExt(f.name));
        docSessionId = null; localStorage.removeItem('ta.doc_session');
        paste.value = String(parsed.text || '');
        if (segments.length) chunks = segments.map((s) => s.text);
        refresh(true);
      } catch (error) {
        status.textContent = `解析失败：${error.message}`;
        toast(error.message, true);
      }
    }
    // 语言对与即时翻译共用（同一份 ta.pref_src / ta.pref_dst）
    // 复用即时翻译的整套翻译菜单：语言对 / 模型 / 深度思考 / 先润色原文 / 翻译偏好（人设、业务域、地区）
    await refreshModels();
    const menu = await buildTranslationMenu(t, { onLangChange: () => refreshGlossary() });
    const swapBtn = el('button', { class: 'btn sm ghost', title: '交换语言', onclick: () => {
      const tmp = t.source; t.source = t.target; t.target = tmp;
      savePref({ source: t.source, target: t.target });
      menu.sourceSelect.value = t.source; menu.targetSelect.value = t.target;
      refreshModelTag(); refreshGlossary(); menu.applyFold();
    } }, '⇄ 交换语言');
    const paste = el('textarea', { class: 'input', rows: 10, style: 'font-size:13px;line-height:1.6', placeholder: '或直接粘贴全文（Markdown / 纯文本）' });
    paste.addEventListener('input', () => refresh(false));
    const runBtn = el('button', { class: 'btn primary', disabled: true }, '开始翻译');
    const exportBtn = el('button', { class: 'btn', hidden: true,
      title: '把译文按段落 id 回填到原文件（保留样式/表格/幻灯片）',
    }, '导出原格式');
    const bar = el('div', { class: 'doc-bar' }, el('span', { class: 'doc-bar-fill' }));
    const barWrap = el('div', { class: 'doc-progress', hidden: true }, bar,
      el('span', { class: 'doc-bar-text' }, ''));
    const chunkList = el('div', { class: 'doc-chunks' });
    const chunksCard = el('div', { class: 'card', hidden: true }, chunkList);
    // 批量翻译结果列表（一次选多个文件时出现）
    const batchList = el('div', { class: 'doc-batch' });
    const batchCard = el('div', { class: 'card', hidden: true },
      el('p', { class: 'lbl', style: 'margin:0 0 6px' }, '批量翻译'), batchList);
    const outText = el('div', { style: 'white-space:pre-wrap;line-height:1.7;font-size:14px' });
    const outWrap = el('div', { class: 'card' },
      el('p', { class: 'small muted', style: 'margin:0 0 8px' }, '译文全文：'),
      outText,
      el('div', { class: 'row', style: 'margin-top:10px;gap:8px' },
        el('button', { class: 'btn', onclick: () => copyText(outWrap.dataset.text, '已复制全文') }, '复制全文'),
        el('button', { class: 'btn', onclick: () => {
          const blob = new Blob([outWrap.dataset.text || ''], { type: 'text/markdown' });
          const a = el('a', { href: URL.createObjectURL(blob), download: `${fileInput.dataset.name || 'translated'}.md` });
          a.click();
        } }, '下载 .md')));
    const summaryBox = el('div', { class: 'doc-summary' });
    const glossaryBox = el('div', { class: 'doc-summary', hidden: true });
    let glossaryTimer = null;
    let docGlossary = null;   // 全篇预扫描结果，作为每段的「文档术语表」注入
    let contextMode = localStorage.getItem('ta.doc_ctx') !== '0';
    let docSessionId = localStorage.getItem('ta.doc_session') || null;
    outText.textContent = '译文会显示在这里（点“开始翻译”后生成）。';
    async function saveDocSession() {
      if (!chunks.length) return;
      const payload = {
        id: docSessionId || '',
        filename: fileInput.dataset.name || '',
        brand: state.brand, version: state.version, project: state.project,
        source_lang: t.source, target_lang: t.target,
        source_text: paste.value,
        chunks: chunks.map((text, i) => {
          const st = chunkStates[i] || {};
          return {
            text, translation: st.translation || '', status: st.status || 'queued',
            error: st.error || '', steps: st.steps || [], result: st.result || null,
          };
        }),
      };
      try {
        const saved = await api('/api/doc-sessions', { method: 'POST', body: payload });
        if (saved && saved.id) {
          docSessionId = saved.id;
          localStorage.setItem('ta.doc_session', docSessionId);
        }
      } catch (_) { /* history is best-effort */ }
    }

    async function refreshGlossary() {
      const text = paste.value.trim();
      if (!text) { glossaryBox.hidden = true; return; }
      try {
        const g = await api('/api/docs/glossary', {
          method: 'POST',
          body: {
            text, source_lang: t.source, target_lang: t.target,
            brand: state.brand, version: state.version, project: state.project,
            domain: (t.domain || '').trim() || null,
          },
        });
        docGlossary = g;
        if (!g.term_total && !g.correction_total) { glossaryBox.hidden = true; return; }
        const chip = (source, target, title) => el('span', { class: 'hit', title: title || '' },
          source, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, target));
        glossaryBox.hidden = false;
        glossaryBox.replaceChildren(...[
          el('p', { class: 'lbl', style: 'margin:0 0 6px' },
            `本文档术语表（预扫描）：术语 ${g.term_total} 条 · 纠错/规则 ${g.correction_total} 条`),
          g.term_total ? el('div', { class: 'know-row' },
            el('span', { class: 'know-label' }, `术语 ${g.term_total} 条`),
            el('div', { class: 'hits' }, g.terms.slice(0, 20).map((x) => chip(x.source, x.target,
              [x.domain ? `域 ${x.domain}` : '', x.origin ? `来源 ${x.origin}` : ''].filter(Boolean).join(' · '))))) : null,
          g.correction_total ? el('div', { class: 'know-row' },
            el('span', { class: 'know-label' }, `纠错/规则 ${g.correction_total} 条`),
            el('div', { class: 'hits' }, g.corrections.slice(0, 20).map((x) => chip(x.source, x.accepted,
              [x.note || '', x.rejected && x.rejected.length ? `被否：${x.rejected.join(' / ')}` : ''].filter(Boolean).join(' · '))))) : null,
          el('p', { class: 'small muted', style: 'margin:6px 0 0' },
            '每段注入以上术语与纠错，保持跨段一致。'),
        ].filter(Boolean));
      } catch (_) { /* 预扫描失败不影响翻译 */ }
    }

    function setBar(done, total) {
      barWrap.hidden = false;
      const pct = total ? Math.round((done / total) * 100) : 0;
      bar.firstElementChild.style.width = `${pct}%`;
      barWrap.lastElementChild.textContent = `${done}/${total} 段 · ${pct}%`;
    }

    function chunkCard(index, total, state) {
      const st = state || {};
      const head = el('div', { class: 'doc-chunk-head' },
        el('span', { class: 'doc-chunk-idx' }, `第 ${index + 1}/${total} 段`),
        el('span', { class: `doc-chunk-status ${st.status || 'queued'}` }, st.status === 'done' ? '完成'
          : st.status === 'running' ? '翻译中' : st.status === 'error' ? '失败' : '排队中'),
        el('span', { class: 'spacer' }),
        st.steps && st.steps.length
          ? el('span', { class: 'small muted' }, `${st.steps.length} 步`)
          : null);
      const src = el('details', { class: 'doc-src' }, el('summary', {}, '原文'),
        el('p', { class: 'doc-src-text' }, chunks[index] || ''));
      const dst = el('div', { class: 'doc-dst' },
        st.translation ? el('p', { class: 'doc-dst-text' }, st.translation)
          : el('p', { class: 'small muted' }, st.error ? `失败：${st.error}` : '等待翻译'));
      const traj = st.steps && st.steps.length
        ? el('details', { class: 'doc-traj' },
          el('summary', {}, `思考过程（${st.steps.length} 步）`),
          (() => { const box = el('div', { class: 'trajectory' }); renderStepsInto(box, st.steps); return box; })())
        : null;
      const resultMeta = st.result ? el('div', { class: 'doc-meta' },
        el('span', { class: `tag ${st.result.guard_status}` }, `守卫：${GUARD_LABEL[st.result.guard_status] || st.result.guard_status}`),
        el('span', { class: 'tag neutral' }, `${st.result.backend === 'mock' ? '演示模式' : '模型'} · ${st.result.model || '—'}`),
        (st.result.term_hits || []).length ? el('span', { class: 'tag neutral' }, `术语 ${st.result.term_hits.length}`) : null,
        (st.result.memory_hits || []).length ? el('span', { class: 'tag neutral' }, `纠错/规则 ${st.result.memory_hits.length}`) : null,
        ...(st.result.used_plugins || []).map((id) => el('span', { class: 'tag neutral' }, `插件：${id}`))
      ) : null;
      const copyBtn = st.translation ? el('button', {
        class: 'btn sm ghost', onclick: () => copyText(st.translation, `已复制第 ${index + 1} 段译文`),
      }, '复制本段') : null;
      // 失败段可单独重试（只重译这一段，成功段不动）
      const retryBtn = st.status === 'error' ? el('button', {
        class: 'btn sm', title: '只重译这一段',
        onclick: async () => {
          if (running) { toast('正在翻译，先等完成', true); return; }
          running = true;
          runBtn.disabled = true;
          const ok = await runChunk(index);
          running = false;
          runBtn.disabled = false;
          refreshAfterChunks();
          if (ok) {
            toast(`第 ${index + 1} 段已重试成功`);
            if (!failedIndexes().length) status.textContent = `全部 ${chunks.length} 段已翻译。`;
          } else {
            toast(`第 ${index + 1} 段仍失败`, true);
          }
        },
      }, '重试本段') : null;
      // 每段可单独打开查看：原文 / 译文 / 思考过程全展开
      const viewBtn = el('button', { class: 'btn sm ghost', title: '单独查看这一段原文、译文与思考过程',
        onclick: () => openChunkModal(index) }, '查看');
      return el('article', { class: 'doc-chunk', 'data-index': String(index) },
        head, src, dst,
        el('div', { class: 'row', style: 'gap:8px;align-items:center;flex-wrap:wrap' }, resultMeta, viewBtn, copyBtn, retryBtn),
        traj);
    }
    function chunkModalView(index) {
      const st = chunkStates[index] || {};
      const label = st.status === 'done' ? '完成'
        : st.status === 'running' ? '翻译中' : st.status === 'error' ? '失败' : '排队中';
      const body = el('div', { style: 'display:flex;flex-direction:column;gap:10px' });
      if (st.result) {
        body.append(el('div', { class: 'row', style: 'gap:8px;flex-wrap:wrap' },
          el('span', { class: `tag ${st.result.guard_status}` }, `守卫：${GUARD_LABEL[st.result.guard_status] || st.result.guard_status}`),
          el('span', { class: 'tag neutral' }, `${st.result.backend === 'mock' ? '演示模式' : '模型'} · ${st.result.model || '—'}`),
          ...(st.result.used_plugins || []).map((id) => el('span', { class: 'tag neutral' }, `插件：${id}`))));
      }
      body.append(
        el('p', { class: 'lbl', style: 'margin:0' }, '原文'),
        el('div', { class: 'doc-modal-text' }, chunks[index] || ''),
        el('p', { class: 'lbl', style: 'margin:0' }, '译文'),
        st.translation ? el('div', { class: 'doc-modal-text' }, st.translation)
          : el('div', { class: 'doc-modal-text muted' }, st.error ? `失败：${st.error}` : '尚未翻译'));
      if (st.steps && st.steps.length) {
        const traj = el('div', { class: 'trajectory' });
        renderStepsInto(traj, st.steps);
        body.append(el('p', { class: 'lbl', style: 'margin:0' }, `思考过程（${st.steps.length} 步）`), traj);
      }
      return {
        title: `第 ${index + 1}/${chunks.length} 段 · ${label}`, body,
        actions: st.translation ? [{ label: '复制译文', class: 'primary', onClick: () => {
          $('#modal').close();
          copyText(st.translation, `已复制第 ${index + 1} 段译文`);
        } }] : [],
      };
    }
    function openChunkModal(index) {
      const dialog = $('#modal');
      const sigOf = () => {
        const st = chunkStates[index] || {};
        return `${st.status || ''}|${(st.steps || []).length}|${(st.translation || '').length}|${st.error || ''}`;
      };
      const paint = () => {
        const view = chunkModalView(index);
        openModal({ ...view, size: 'wide' });
        // 弹窗打开期间跟着翻译进度刷新：中途打开也能看到译文与思考过程长出来
        let lastSig = sigOf();
        clearInterval(paint._timer);
        paint._timer = setInterval(() => {
          if (!dialog.open) { clearInterval(paint._timer); return; }
          const sig = sigOf();
          if (sig === lastSig) return;
          lastSig = sig;
          const v = chunkModalView(index);
          $('#modal-title').textContent = v.title;
          $('#modal-body').replaceChildren(v.body);
          const foot = $('#modal-foot');
          foot.replaceChildren();
          for (const action of v.actions) {
            foot.append(el('button', { type: 'button', class: `btn ${action.class || ''}`, onclick: action.onClick }, action.label));
          }
          foot.append(el('button', { type: 'button', class: 'btn ghost', onclick: () => dialog.close() }, '取消'));
        }, 500);
        dialog.addEventListener('close', () => clearInterval(paint._timer), { once: true });
      };
      paint();
    }

    function renderChunks() {
      chunkList.replaceChildren(...chunks.map((_, i) => chunkCard(i, chunks.length, chunkStates[i])));
    }
    function rebuildOutput() {
      // 全文 = 每段译文（失败段保留原文）
      const out = chunks.map((c, i) => (chunkStates[i] && chunkStates[i].translation) || c);
      outWrap.hidden = false;
      outWrap.dataset.text = out.join('\n\n');
      outText.textContent = outWrap.dataset.text;
    }
    function failedIndexes() {
      return chunkStates.map((st, i) => (st && st.status === 'error' ? i : -1)).filter((i) => i >= 0);
    }
    function refreshAfterChunks() {
      renderSummary();
      refreshRailHistory();
      retryFailedBtn.hidden = !failedIndexes().length;
      setBar(chunkStates.filter((st) => st && st.status === 'done').length, chunks.length);
    }
    // 单段翻译：更新该段状态/卡片/全文/会话存档；返回是否成功（失败保留原文与错误信息）
    async function runChunk(index) {
      chunkStates[index] = { status: 'running', steps: (chunkStates[index] && chunkStates[index].steps) || [] };
      renderChunks();
      const card = chunkList.querySelector(`.doc-chunk[data-index="${index}"]`);
      let ok = false;
      try {
        const result = await translateChunk(index, (steps) => {
          chunkStates[index].steps = steps;
          if (card) {
            const old = card.querySelector('.doc-traj');
            const traj = el('details', { class: 'doc-traj', open: true },
              el('summary', {}, `思考过程（${steps.length} 步）`),
              (() => { const box = el('div', { class: 'trajectory' }); renderStepsInto(box, steps); return box; })());
            if (old) old.replaceWith(traj); else card.append(traj);
            const st = card.querySelector('.doc-chunk-status');
            if (st) st.textContent = '翻译中';
          }
        });
        chunkStates[index] = { status: 'done', translation: (result && result.translation) || '', steps: chunkStates[index].steps, result };
        ok = true;
      } catch (error) {
        chunkStates[index] = { status: 'error', error: error.message, steps: chunkStates[index].steps };
      }
      renderChunks();
      rebuildOutput();
      saveDocSession();
      return ok;
    }

    function aggregateKnowledge() {
      // 汇总全篇实际引用的知识（术语/纠错/规则/插件），给一个总览
      const termMap = new Map();
      const corrMap = new Map();
      const plugins = new Set();
      let persona = null;
      let guardBad = 0;
      let stepsTotal = 0;
      for (const st of chunkStates) {
        if (!st) continue;
        stepsTotal += (st.steps || []).length;
        const r = st.result;
        if (!r) continue;
        if (r.guard_status && r.guard_status !== 'clean') guardBad += 1;
        if (r.persona && r.persona.name) persona = r.persona.name;
        (r.used_plugins || []).forEach((id) => plugins.add(id));
        (r.term_hits || []).forEach((x) => termMap.set(`${x.source_term}=>${x.target_term}`, x));
        (r.memory_hits || []).forEach((x) => corrMap.set(`${x.source_span}=>${x.accepted}`, x));
      }
      if (!termMap.size && !corrMap.size && !plugins.size && !stepsTotal) return null;
      return { terms: [...termMap.values()], corrections: [...corrMap.values()],
        plugins: [...plugins], persona, guardBad, stepsTotal };
    }

    // 「为什么没用上」透明化：当前范围内可用资产 vs 本篇实际命中
    // （术语/纠错只注入文中出现的词；插件按品牌/版本/语言对生效）
    async function coverageNote(agg) {
      const b = encodeURIComponent(state.brand), v = encodeURIComponent(state.version);
      const pj = encodeURIComponent(state.project || '*');
      const sl = t.source, tl = t.target;
      const qs = (s, d) => `brand=${b}&version=${v}&project=${pj}&source_lang=${s}&target_lang=${d}&status=approved`;
      let termsPair, termsRev, corrPair, corrRev, plug;
      try {
        [termsPair, termsRev, corrPair, corrRev, plug] = await Promise.all([
          api(`/api/terms?${qs(sl, tl)}`), api(`/api/terms?${qs(tl, sl)}`),
          api(`/api/corrections?${qs(sl, tl)}`), api(`/api/corrections?${qs(tl, sl)}`),
          api('/api/plugins'),
        ]);
      } catch (_) { return null; }
      const inScope = (p, s, d) => p.enabled
        && (p.brands.includes('*') || p.brands.includes(state.brand))
        && (p.versions.includes('*') || p.versions.includes(state.version))
        && (p.source_langs.includes('*') || p.source_langs.includes(s))
        && (p.target_langs.includes('*') || p.target_langs.includes(d));
      const plugins = (plug && plug.plugins) || [];
      const plugNow = plugins.filter((p) => inScope(p, sl, tl));
      const plugRev = plugins.filter((p) => inScope(p, tl, sl));
      const parts = [`当前语言对 ${langName(sl)}→${langName(tl)} 范围内：术语 ${termsPair.length} 条 · 纠错 ${corrPair.length} 条 · 生效插件 ${plugNow.length} 个`];
      if (agg) {
        parts.push(`本篇命中术语 ${agg.terms.length} 条、纠错 ${agg.corrections.length} 条（只注入文中出现的词，其余不注入以免干扰）`);
      } else if (termsPair.length || corrPair.length || plugNow.length) {
        parts.push('本篇文本未出现范围内术语与纠错词条，故未注入');
        if (plugNow.length) parts.push('插件提示词与禁词仍生效');
      } else {
        const rev = termsRev.length + corrRev.length + plugRev.length;
        parts.push(rev
          ? `该语言对暂无知识资产；反向 ${langName(tl)}→${langName(sl)} 有术语 ${termsRev.length} 条、纠错 ${corrRev.length} 条、插件 ${plugRev.length} 个——术语与插件按语言对生效，换语言对即启用`
          : '当前范围内暂无知识资产，可在术语表添加术语或在插件页启用匹配插件');
      }
      return el('p', { class: 'know-meta', style: 'margin-top:8px' }, parts.join('；'));
    }
    async function renderSummary() {
      const agg = aggregateKnowledge();
      const cov = await coverageNote(agg);
      if (!agg && !cov) { summaryBox.replaceChildren(); summaryBox.hidden = true; return; }
      summaryBox.hidden = false;
      if (!agg) {
        summaryBox.replaceChildren(
          el('p', { class: 'lbl', style: 'margin:0 0 6px' }, '本篇知识覆盖'), cov);
        return;
      }
      const bits = [];
      if (agg.persona) bits.push(`人设 ${agg.persona}`);
      if (agg.plugins.length) bits.push(`插件 ${agg.plugins.join(', ')}`);
      if (agg.stepsTotal) bits.push(`共 ${agg.stepsTotal} 步思考`);
      if (agg.guardBad) bits.push(`${agg.guardBad} 段被守卫改写`);
      const chip = (source, target, title) => el('span', { class: 'hit', title: title || '' },
        source, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, target));
      summaryBox.replaceChildren(...[
        el('p', { class: 'lbl', style: 'margin:0 0 6px' }, '本篇引用到的知识（汇总）'),
        bits.length ? el('p', { class: 'know-meta' }, bits.join(' · ')) : null,
        agg.terms.length ? el('div', { class: 'know-row' },
          el('span', { class: 'know-label' }, `术语 ${agg.terms.length} 条`),
          el('div', { class: 'hits' }, agg.terms.slice(0, 20).map((x) => chip(x.source_term, x.target_term,
            [x.domain ? `域 ${x.domain}` : '', x.origin ? `来源 ${x.origin}` : ''].filter(Boolean).join(' · '))))) : null,
        agg.corrections.length ? el('div', { class: 'know-row' },
          el('span', { class: 'know-label' }, `纠错/规则 ${agg.corrections.length} 条`),
          el('div', { class: 'hits' }, agg.corrections.slice(0, 20).map((x) => chip(x.source_span, x.accepted,
            [x.note || '', x.rejected && x.rejected.length ? `被否：${x.rejected.join(' / ')}` : ''].filter(Boolean).join(' · '))))) : null,
        cov,
      ].filter(Boolean));
    }

    function refresh(keepSegments = false) {
      if (running) return;
      if (!keepSegments) {
        // 手工粘贴/改文本：按空行重新切段，上传文档的分段/导出能力随之失效
        segments = null; canExport = false; exportBtn.hidden = true;
        chunks = splitDoc(paste.value);
        docSessionId = null; localStorage.removeItem('ta.doc_session');
      }
      chunkStates.length = 0;
      chunksCard.hidden = !chunks.length;
      renderChunks();
      summaryBox.hidden = true; retryFailedBtn.hidden = true;
      const n = paste.value.trim().length;
      status.textContent = n
        ? `已载入 ${n} 字符，切为 ${chunks.length} 段`
        : '上传或粘贴文档后开始。';
      runBtn.disabled = !n;
      clearTimeout(glossaryTimer);
      if (n) glossaryTimer = setTimeout(refreshGlossary, 350);
    }

    async function translateChunk(index, onUpdate) {
      const body = {
        text: chunks[index], source_lang: t.source, target_lang: t.target,
        brand: state.brand, version: state.version, project: state.project,
        domain: (t.domain || '').trim() || null, persona_id: t.persona || null,
        polish: !!t.polish, polish_style: t.polish ? (t.polish_style || null) : null,
        country: t.country || null, deep: t.deep !== false, max_rounds: 2, show_prompt: false,
      };
      // 跨段上下文：上一段原文/译文（保证指代、时态、用词衔接）+ 全篇术语表（跨段译法一致）
      if (contextMode && index > 0) {
        body.prev_source = chunks[index - 1].slice(-1200);
        body.prev_translation = (chunkStates[index - 1]?.translation || '').slice(-1200);
      }
      if (contextMode && docGlossary && docGlossary.terms?.length) {
        body.doc_terms = docGlossary.terms.slice(0, 80).map((x) => ({ source: x.source, target: x.target }));
      }
      const started = await api('/api/agent/translate', { method: 'POST', body });
      for (;;) {
        await new Promise((r) => setTimeout(r, 400));
        const run = await api(`/api/agent/runs/${encodeURIComponent(started.run_id)}`);
        onUpdate(run.steps || []);
        if (run.status === 'done') return run.result || { translation: '' };
        if (run.status === 'error' || run.status === 'failed') throw new Error(run.error || '该段翻译失败');
      }
    }

    runBtn.onclick = async () => {
      if (running || !chunks.length) return;
      running = true;
      runBtn.disabled = true;
      retryFailedBtn.disabled = true;
      paste.readOnly = true;
      chunkStates.length = 0;
      chunks.forEach(() => chunkStates.push({ status: 'queued', steps: [] }));
      chunksCard.hidden = false;
      renderChunks();
      summaryBox.hidden = true;
      retryFailedBtn.hidden = true;
      outWrap.hidden = false;
      outText.textContent = '翻译中';
      saveDocSession();
      setBar(0, chunks.length);
      let failed = 0;
      for (let i = 0; i < chunks.length; i += 1) {
        runBtn.textContent = `翻译中 ${i + 1}/${chunks.length}`;
        if (!await runChunk(i)) failed += 1;
        setBar(i + 1, chunks.length);
      }
      renderSummary();
      runBtn.textContent = '开始翻译';
      runBtn.disabled = false;
      retryFailedBtn.disabled = false;
      paste.readOnly = false;
      running = false;
      refreshAfterChunks();
      status.textContent = failed
        ? `完成：${chunks.length} 段，${failed} 段失败（已保留原文），可逐段或整批重试。`
        : `完成：${chunks.length} 段已翻译并拼装全文。`;
    };
    exportBtn.onclick = async () => {
      if (exportMode === 'text') {
        const text = outWrap.dataset.text || chunkStates.map((st) => st.translation || '').join('\n\n');
        if (!text.trim()) { toast('还没有译文可导出', true); return; }
        downloadText(text, `${fileInput.dataset.name || 'translated'}.translated.${exportTextExt || 'txt'}`);
        toast('已导出译文文件（结构与原文一致）');
        return;
      }
      if (!sourceFile) { toast('请先上传原文档再导出', true); return; }
      if (!(segments && segments.length === chunks.length)) {
        toast('当前内容不是上传文档分段，无法回填原格式', true); return;
      }
      exportBtn.disabled = true;
      exportBtn.textContent = '导出中';
      try {
        const fb = await exportDocument(sourceFile, segments, chunkStates, fileInput.dataset.name);
        toast(fb ? `已导出（${fb} 段未翻译，保留原文）` : '已导出原格式文档');
      } catch (error) {
        toast(error.message, true);
      } finally {
        exportBtn.disabled = false;
        exportBtn.textContent = '导出原格式';
      }
    };
    // 批量：多个文件按顺序逐个解析+翻译；每个文件独立成一条文档会话，
    // 列表行可「打开」（载入主视图继续看/重试）或「导出」（回填原格式）
    async function runBatch(files) {
      running = true;
      runBtn.disabled = true;
      paste.readOnly = true;
      batchCard.hidden = false;
      batchList.replaceChildren();
      summaryBox.hidden = true;
      glossaryBox.hidden = true;
      retryFailedBtn.hidden = true;
      const rows = files.map((f) => {
        const statusEl = el('span', { class: 'small muted' }, '排队中');
        const actions = el('span', { class: 'row', style: 'gap:8px' });
        batchList.append(el('div', { class: 'doc-batch-row' },
          el('span', { class: 'doc-batch-name', title: f.name }, f.name), statusEl,
          el('span', { class: 'spacer' }), actions));
        return { statusEl, actions };
      });
      let doneChunks = 0;
      let failedChunks = 0;
      let failedFiles = 0;
      for (let k = 0; k < files.length; k += 1) {
        const f = files[k];
        const r = rows[k];
        r.statusEl.textContent = '解析中';
        try {
          const parsed = await uploadSegments(f);
          sourceFile = f;
          segments = parsed.segments || [];
          canExport = !!parsed.can_export;
          setExportMode(canExport ? 'format' : (textExportExt(f.name) ? 'text' : null), textExportExt(f.name));
          docSessionId = null; localStorage.removeItem('ta.doc_session');
          fileInput.dataset.name = f.name.replace(/\.[^.]+$/, '');
          paste.value = String(parsed.text || '');
          chunks = segments.length ? segments.map((s) => s.text) : splitDoc(paste.value);
          chunkStates.length = 0;
          chunks.forEach(() => chunkStates.push({ status: 'queued', steps: [] }));
          docGlossary = null;
          chunksCard.hidden = false;
          renderChunks();
          outWrap.hidden = false;
          outText.textContent = '翻译中';
          let failed = 0;
          for (let i = 0; i < chunks.length; i += 1) {
            r.statusEl.textContent = `翻译中 ${i + 1}/${chunks.length}`;
            status.textContent = `文件 ${k + 1}/${files.length} · ${f.name} · 第 ${i + 1}/${chunks.length} 段`;
            if (!await runChunk(i)) failed += 1;
            doneChunks += 1;
            setBar(doneChunks, doneChunks + (chunks.length - i - 1));
          }
          failedChunks += failed;
          const snap = { file: f, name: f.name, segments: segments.slice(), canExport, textExt: textExportExt(f.name),
            states: chunkStates.map((st) => ({ ...st })), sessionId: docSessionId };
          r.statusEl.textContent = failed ? `完成（${failed} 段失败）` : '完成';
          if (snap.sessionId) {
            r.actions.append(el('button', { class: 'btn sm ghost', onclick: () => {
              localStorage.setItem('ta.doc_session', snap.sessionId);
              docSessionId = snap.sessionId;
              sourceFile = snap.file; segments = snap.segments; canExport = snap.canExport;
              setExportMode(snap.canExport ? 'format' : (snap.textExt ? 'text' : null), snap.textExt);
              restoreDocSession();
            } }, '打开'));
          }
          if ((snap.canExport && snap.segments.length === snap.states.length) || snap.textExt) {
            r.actions.append(el('button', { class: 'btn sm ghost', onclick: async (ev) => {
              const btn = ev.currentTarget;
              btn.disabled = true;
              try {
                if (snap.canExport) {
                  const fb = await exportDocument(snap.file, snap.segments, snap.states, snap.name.replace(/\.[^.]+$/, ''));
                  toast(fb ? `已导出（${fb} 段未翻译，保留原文）` : '已导出原格式文档');
                } else {
                  const text = snap.states.map((st) => st.translation || '').join('\n\n');
                  downloadText(text, `${snap.name.replace(/\.[^.]+$/, '')}.translated.${snap.textExt}`);
                  toast('已导出译文文件（结构与原文一致）');
                }
              } catch (error) { toast(error.message, true); } finally { btn.disabled = false; }
            } }, snap.canExport ? '导出' : '导出译文'));
          }
        } catch (error) {
          failedFiles += 1;
          r.statusEl.textContent = `失败：${error.message}`;
        }
      }
      running = false;
      runBtn.disabled = !chunks.length;
      paste.readOnly = false;
      renderSummary();
      refreshRailHistory();
      status.textContent = `批量完成：${files.length} 个文件`
        + (failedFiles ? `，${failedFiles} 个文件失败` : '')
        + (failedChunks ? `，${failedChunks} 段失败（已保留原文）` : '')
        + '。每个文件已单独保存，可从左栏「最近会话」或上表打开。';
    }
    const newDocBtn = el('button', { class: 'btn sm ghost', title: '清空当前文档与译文，开始新的文档翻译' }, '＋ 新文档');
    newDocBtn.onclick = () => {
      if (running) { toast('正在翻译，先等完成', true); return; }
      docSessionId = null; localStorage.removeItem('ta.doc_session');
      sourceFile = null; segments = null; canExport = false; exportBtn.hidden = true;
      chunks = []; chunkStates.length = 0;
      paste.value = ''; paste.readOnly = false;
      outWrap.dataset.text = '';
      outText.textContent = '译文会显示在这里（点“开始翻译”后生成）。';
      chunksCard.hidden = true; summaryBox.hidden = true; glossaryBox.hidden = true;
      barWrap.hidden = true; docGlossary = null; retryFailedBtn.hidden = true;
      batchCard.hidden = true; batchList.replaceChildren();
      renderChunks();
       status.textContent = '已开始新文档：上传或粘贴全文后开始。';
       runBtn.disabled = true;
     };
    // 整批只重译失败段（成功段保持不动，跨段上下文照常带上）
    const retryFailedBtn = el('button', { class: 'btn sm ghost', hidden: true,
      title: '只重译失败的段落，成功段落保持不动',
      onclick: async () => {
        if (running) { toast('正在翻译，先等完成', true); return; }
        const idx = failedIndexes();
        if (!idx.length) { toast('没有失败段落', true); return; }
        running = true;
        runBtn.disabled = true;
        retryFailedBtn.disabled = true;
        let still = 0;
        for (let k = 0; k < idx.length; k += 1) {
          retryFailedBtn.textContent = `重试 ${k + 1}/${idx.length}`;
          if (!await runChunk(idx[k])) still += 1;
        }
        retryFailedBtn.textContent = '重试失败段';
        retryFailedBtn.disabled = false;
        runBtn.disabled = false;
        running = false;
        refreshAfterChunks();
        status.textContent = still
          ? `重试后仍有 ${still} 段失败（已保留原文）。`
          : `全部 ${chunks.length} 段已翻译。`;
      },
    }, '重试失败段');
    // 顶部动作区对齐即时翻译：＋ 新文档 / ⇄ 交换语言 放卡片头，开始翻译与导出留在页面右上
    activeActions().replaceChildren(exportBtn, runBtn);
    // 与即时翻译同款窗口排版：card-head → agent-topline（语言对 | 模型/范围）→ 正文 → 开关行 → 翻译偏好
    const topCard = el('section', { class: 'card agent-window' },
      el('div', { class: 'card-head' },
        el('div', {}, el('h2', { class: 'card-title' }, '文档翻译'),
          el('p', { class: 'card-sub' }, '上传或粘贴文档，逐段翻译。')),
        el('div', { class: 'row row-tight', style: 'min-height:30px;align-items:center' }, newDocBtn, swapBtn)),
      el('div', { class: 'agent-topline' },
        menu.langGroup,
        menu.foldSum,
        el('span', { class: 'spacer' }),
        menu.modelRight,
        menu.foldBtn),
      el('div', { style: 'padding:16px 22px 18px;display:flex;flex-direction:column;gap:12px' },
        el('div', { class: 'row', style: 'align-items:flex-end;gap:10px;flex-wrap:wrap' },
          el('label', { class: 'field', style: 'flex:1 1 320px' }, el('span', { class: 'lbl', title: '支持 txt / md / docx / pdf / xlsx / pptx / html / csv' }, '上传文档'), fileInput),
          el('p', { class: 'small muted', style: 'margin:0;flex:1 1 260px' }, '设置与即时翻译共用。')),
        el('label', { class: 'inline-toggle', title: '带上上一段与全篇术语，保持跨段一致；关闭可省 token' },
          el('input', { type: 'checkbox', checked: contextMode,
            onchange: (e) => { contextMode = e.target.checked; localStorage.setItem('ta.doc_ctx', contextMode ? '1' : '0'); } }),
          '跨段上下文（上一段原文/译文 + 文档术语表）'),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '文档全文'), paste),
        menu.toggleRow,
        menu.prefs,
        el('div', { class: 'row', style: 'align-items:center;gap:10px;flex-wrap:wrap' }, status, retryFailedBtn),
        barWrap));
    activeView().replaceChildren(
      topCard,
      batchCard,
      glossaryBox,
      chunksCard,
      summaryBox,
      outWrap);
    menu.finish();
    menu.applyFold();

    // 恢复上次文档翻译会话（刷新页面不丢译文与过程）
    async function restoreDocSession() {
      if (!docSessionId) return;
      try {
        const s = await api(`/api/doc-sessions/${encodeURIComponent(docSessionId)}`);
        if (!s || !s.chunks || !s.chunks.length) return;
        paste.value = s.source_text || s.chunks.map((c) => c.text).join('\n\n');
        if (s.source_lang && s.target_lang) {
          t.source = s.source_lang; t.target = s.target_lang;
          savePref({ source: t.source, target: t.target });
          menu.sourceSelect.value = t.source; menu.targetSelect.value = t.target;
        }
        chunks = s.chunks.map((c) => c.text);
        chunkStates.length = 0;
        s.chunks.forEach((c) => chunkStates.push({
          status: c.status || 'queued', translation: c.translation || '',
          error: c.error || '', steps: c.steps || [], result: c.result || null,
        }));
        fileInput.dataset.name = (s.filename || 'translated').replace(/\.[^.]+$/, '');
        // 刷新恢复后原文件对象已丢，txt/md 仍可直接下载译文全文
        const tExt = textExportExt(s.filename || '');
        if (tExt && chunkStates.some((st) => st.translation)) setExportMode('text', tExt);
        chunksCard.hidden = !chunks.length;
        renderChunks();
        const out = chunkStates.map((st) => st.translation || '');
        outWrap.hidden = false;
        outWrap.dataset.text = out.join('\n\n');
        outText.textContent = outWrap.dataset.text || '译文会显示在这里（点“开始翻译”后生成）。';
        if (chunkStates.some((st) => st.status === 'done')) setBar(chunks.length, chunks.length);
        renderSummary();
        retryFailedBtn.hidden = !failedIndexes().length;
        runBtn.disabled = !chunks.length;
        status.textContent = `已恢复上次文档翻译：${s.filename || '（粘贴文本）'} · ${chunks.length} 段（${(s.updated_at || '').slice(0, 16).replace('T', ' ')}）`;
        refreshGlossary();
      } catch (_) {
        docSessionId = null; localStorage.removeItem('ta.doc_session');
      }
    }
    await restoreDocSession();
    refreshRailHistory();
  }

  const routes = {
    translate: renderTranslate,
    docs: renderDocs,
    learn: renderLearn,
    terms: renderTerms,
    corrections: renderCorrections,
    personas: renderPersonas,
    polish: renderPolish,
    plugins: renderPlugins,
    history: renderHistory,
    settings: renderSettings,
  };

  function currentView() {
    const hash = location.hash.replace(/^#\/?/, '') || 'translate';
    return routes[hash] ? hash : 'translate';
  }

  async function navigate() {
    state.view = currentView();
    if (DRAWER_VIEWS.has(state.view)) state.lastDrawerView = state.view;
    setChrome(state.view);
    const open = DRAWER_VIEWS.has(state.view);
    const drawer = $('#drawer');
    const mask = $('#drawer-mask');
    if (open) {
      drawer.hidden = false;
      mask.hidden = false;
      // 抽屉打开时锁定主页滚动：滚抽屉/抽屉内列表时主页不再跟着动
      document.body.classList.add('drawer-open');
      requestAnimationFrame(() => drawer.classList.add('open'));
    } else {
      drawer.classList.remove('open');
      document.body.classList.remove('drawer-open');
      window.setTimeout(() => { drawer.hidden = true; mask.hidden = true; }, 240);
    }
    activeActions().replaceChildren();
    activeView().replaceChildren(el('div', { class: 'empty' }, '加载中'));
    try {
      await routes[state.view]();
    } catch (error) {
      activeView().replaceChildren(el('div', { class: 'card' },
        el('div', { class: 'empty' },
          el('strong', {}, '这一页没有加载出来'),
          error.message || String(error),
          el('div', { style: 'margin-top:12px' },
            el('button', { class: 'btn', onclick: () => navigate() }, '重试'))
        )));
    }
  }

  function renderView() { navigate(); }

  window.addEventListener('hashchange', navigate);
  $$('.nav a').forEach((link) => link.addEventListener('click', (event) => {
    if (link.getAttribute('href') === location.hash) { event.preventDefault(); navigate(); }
  }));

  // =================================================================== translate
  const AGENT_STEP_META = {
    polish:   { icon: '✳', label: '润色' },
    retrieve: { icon: '◈', label: '检索' },
    plan:     { icon: '◇', label: '规划' },
    draft:    { icon: '✎', label: '初稿' },
    review:   { icon: '◎', label: '校订' },
    guards:   { icon: '✓', label: '守卫' },
    final:    { icon: '✔', label: '完成' },
    error:    { icon: '!', label: '失败' },
    info:     { icon: '·', label: '信息' },
  };

  async function renderTranslate() {
    const t = state.translate;
    const view = activeView();
    await refreshModels();

    const menu = await buildTranslationMenu(t, {
      onLangChange: () => updatePaneFonts(),
      onModelChange: () => renderView(),
    });

    let sessionSaveTimer = null;
    const queueSaveSession = () => {
      clearTimeout(sessionSaveTimer);
      sessionSaveTimer = setTimeout(saveTranslateSession, 400);
    };
    const textArea = el('textarea', {
      class: 'input agent-input',
      placeholder: '粘贴 ERP 技术文档、报错信息或客户群聊内容\n例如：保存凭证时提示"成本中心未启用"，请联系系统管理员。',
      spellcheck: 'false',
      oninput: (e) => { t.text = e.target.value; counter.textContent = `${e.target.value.length} 字符`; queueSaveSession(); },
    }, t.text);

    const counter = el('span', { class: 'small muted' }, `${t.text.length} 字符`);
    // 原文框高度：默认约 A4，可拖底边调高；拖动结果记在本机，「↕ A4」一键复位。
    const LS_H = 'ta.agent_h';
    const savedH = parseInt(localStorage.getItem(LS_H) || '0', 10);
    if (savedH >= 120) textArea.style.height = `${savedH}px`;
    let hTimer = null;
    new ResizeObserver(() => {
      clearTimeout(hTimer);
      hTimer = setTimeout(() => localStorage.setItem(LS_H, String(textArea.offsetHeight)), 300);
    }).observe(textArea);
    const heightReset = el('button', {
      class: 'btn sm ghost', title: '恢复默认高度（A4 半页）',
      onclick: () => { textArea.style.height = ''; localStorage.removeItem(LS_H); },
    }, '↕ ½A4');
    // 整条底边拖拽手柄：原生 resize 只有右下角小三角不好找，这条随便哪里都能拖。
    const grip = el('div', { class: 'ta-grip', title: '上下拖动调高度 · 双击复位' });
    grip.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      const startY = e.clientY;
      const startH = textArea.offsetHeight;
      grip.classList.add('dragging');
      const move = (ev) => { textArea.style.height = `${Math.max(120, startH + ev.clientY - startY)}px`; };
      const up = () => {
        grip.classList.remove('dragging');
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
    });
    grip.addEventListener('dblclick', () => { textArea.style.height = ''; localStorage.removeItem(LS_H); });
    // ---- 框上方工具条：只留 Aa（点开样式面板）与复制 ----
    const SCRIPT_LABELS = { auto: '自动（按语种分别设置）', en: '固定：拉丁', zh: '固定：中文', ja: '固定：日文', ko: '固定：韩文', th: '固定：泰文', ar: '固定：阿拉伯', ru: '固定：西里尔' };
    const PALETTE = [['默认', ''], ['蓝', '#2563a8'], ['红', '#c6402b'], ['绿', '#2c6e49'], ['橙', '#b08a3e']];
    const FS_PRESETS = [14, 15, 16, 17, 18, 20, 24];
    const taPanel = el('div', { class: 'ta-panel' });
    taPanel.hidden = true;
    function buildTaPanel() {
      const f = fontPrefs();
      const curFs = parseInt(localStorage.getItem('ta.agent_fs') || '16', 10);
      const curColor = localStorage.getItem('ta.agent_color') || '';
      const modeSel = el('select', {
        onchange: (e) => { applyFonts({ ...fontPrefs(), src: e.target.value }); buildTaPanel(); },
      }, ...Object.entries(SCRIPT_LABELS).map(([v, l]) => el('option', { value: v, selected: f.src === v }, l)));
      // 自动模式：按语种分别设字体（与设置页同一份配置，双向同步）
      const scriptGrid = el('div', { class: 'ta-grid' },
        ...Object.entries(SCRIPT_FONTS).map(([key, meta]) => el('label', { class: 'ta-field' },
          el('span', {}, meta.label),
          el('select', {
            class: 'ta-script-sel', 'data-script': key,
            onchange: (e) => applyFonts({ ...fontPrefs(), [key]: e.target.value }),
          }, ...meta.options.map(([v, l]) => el('option', { value: v, selected: v === f[key] }, l))))));
      scriptGrid.style.display = f.src === 'auto' ? '' : 'none';
      const fsRow = el('div', { class: 'ta-chips' },
        ...FS_PRESETS.map((px) => el('button', {
          class: `ta-chip${px === curFs ? ' active' : ''}`, title: `${px}px`,
          onclick: () => { localStorage.setItem('ta.agent_fs', String(px)); applyFonts(); buildTaPanel(); },
        }, String(px))),
        el('input', {
          class: 'ta-fs-custom', type: 'number', min: 10, max: 72,
          value: FS_PRESETS.includes(curFs) ? '' : String(curFs), placeholder: '自定义',
          title: '自定义字号（10-72px）',
          oninput: (e) => {
            const v = parseInt(e.target.value, 10);
            if (v >= 10 && v <= 72) { localStorage.setItem('ta.agent_fs', String(v)); applyFonts(); }
          },
        }));
      const colorRow = el('div', { class: 'ta-color-row' },
        ...PALETTE.map(([label, hex]) => el('button', {
          class: `ta-swatch${(hex || '') === curColor ? ' active' : ''}`,
          title: `文字颜色 · ${label}`,
          style: hex ? `background:${hex}` : 'background:var(--ink)',
          onclick: () => { localStorage.setItem('ta.agent_color', hex); applyFonts(); buildTaPanel(); },
        })),
        el('input', {
          type: 'color', value: curColor || '#16201d', title: '自定义颜色',
          oninput: (e) => { localStorage.setItem('ta.agent_color', e.target.value); applyFonts(); },
        }),
        el('span', { class: 'small muted' }, '自定义'));
      taPanel.replaceChildren(
        el('h4', {}, '字体'), modeSel, scriptGrid,
        el('h4', { class: 'ta-h2' }, '字号（px）'), fsRow,
        el('h4', { class: 'ta-h2' }, '文字颜色（给自己标重点，不带进译文）'), colorRow,
        el('button', {
          class: 'btn sm ghost ta-apply',
          title: '把原文区的字体/字号/颜色同样应用到译文区',
          onclick: () => {
            const ff = fontPrefs();
            localStorage.setItem('ta.answer_fs', localStorage.getItem('ta.agent_fs') || '');
            localStorage.setItem('ta.answer_color', localStorage.getItem('ta.agent_color') || '');
            applyFonts({ ...ff, dst: ff.src });
            toast('已把原文区的字体/字号/颜色应用到译文区');
          },
        }, '应用到译文区'));
    }
    const aaBtn = el('button', { class: 'ta-aa', title: '原文区样式：字体 / 字号 / 颜色', onclick: (e) => {
      e.stopPropagation();
      const open = taPanel.hidden;
      taPanel.hidden = !open;
      aaBtn.classList.toggle('active', open);
      if (!open) return;
      buildTaPanel();
      document.body.appendChild(taPanel);
      const r = aaBtn.getBoundingClientRect();
      taPanel.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - taPanel.offsetWidth - 12))}px`;
      taPanel.style.top = `${r.bottom + 6}px`;
    } }, 'Aa');
    const copySrc = el('button', {
      class: 'btn sm', title: '复制原文',
      onclick: async () => {
        if (!textArea.value.trim()) { toast('原文为空', true); return; }
        try { await navigator.clipboard.writeText(textArea.value); }
        catch (_) { textArea.select(); document.execCommand('copy'); }
        toast('已复制原文');
      },
    }, icon(ICONS.copy), '复制');
    const pasteSrc = el('button', {
      class: 'btn sm', title: '粘贴原文（框内已有内容则换行追加）',
      onclick: async () => {
        let txt = '';
        try { txt = await navigator.clipboard.readText(); }
        catch (_) { toast('浏览器未授权读取剪贴板，请在原文框内 Ctrl+V 粘贴', true); return; }
        if (!txt.trim()) { toast('剪贴板为空', true); return; }
        textArea.value = textArea.value.trim() ? `${textArea.value.replace(/\s+$/, '')}\n${txt}` : txt;
        t.text = textArea.value;
        counter.textContent = `${t.text.length} 字符`;
        textArea.focus();
        toast('已粘贴原文');
      },
    }, icon(ICONS.paste), '粘贴');
    // ---- 顶栏可折叠：语言对/模型设定好后折成一行摘要，不用一直看到 ----
    const foldGroup = menu.langGroup;
    const miniBtn = el('button', {
      class: 'btn sm', title: '弹出小窗翻译（浮于上层，无地址栏）',
      onclick: openMini,
    }, icon(ICONS.pip), '小窗');
    const foldRight = menu.modelRight;
    const foldSum = menu.foldSum;
    const foldBtn = menu.foldBtn;
    menu.applyFold();

    const trajectory = el('div', { class: 'trajectory', id: 'trajectory' });
    const answer = el('div', { class: 'agent-answer', id: 'agent-answer' });
    const statusLine = el('div', { class: 'agent-status muted small', id: 'agent-status' },
      t.result ? '上一次运行已完成。修改原文后可重新运行。' : '输入原文后开始翻译；过程与译文显示在此处。');

    const runBtn = el('button', {
      id: 'run-agent', class: 'btn primary', disabled: t.busy,
      onclick: () => startAgentRun(t, textArea, trajectory, answer, statusLine, runBtn),
    }, t.busy ? '运行中' : '开始智能翻译');

    const copyBtn = el('button', {
      id: 'copy-translation', class: 'btn sm ghost', disabled: !t.result,
      title: '复制译文（Ctrl/Cmd+Shift+C）',
      onclick: () => copyTranslation(),
    }, '复制译文');
    const teachBtn = el('button', {
      id: 'teach-correction', class: 'btn sm ghost', disabled: !t.result,
      title: '纠错（Ctrl/Cmd+Shift+T）',
      onclick: () => openTeachModal(t.text, t.result?.translation || '', t),
    }, '这译法不对');

    const windowCard = el('section', { class: 'card agent-window' },
      el('div', { class: 'card-head' },
        el('div', {}, el('h2', { class: 'card-title' }, '智能翻译'),
          el('p', { class: 'card-sub' }, '输入原文，查看检索、起草、校订与守卫过程。')),
        el('div', { class: 'row row-tight', style: 'min-height:30px;align-items:center' },
          el('button', {
            class: 'btn sm ghost', title: '清空当前原文/译文/过程，开始新的翻译会话',
            onclick: () => {
              t.text = ''; t.result = null; t.run = null; t.busy = false;
              clearTranslateSession();
              state.lastLoadedHistory = null;
              renderView();
              toast('已开始新会话');
            },
          }, '＋ 新会话'),
          el('button', {
            class: 'btn sm ghost', title: '交换语言', onclick: () => {
              const tmp = t.source; t.source = t.target; t.target = tmp;
              savePref({ source: t.source, target: t.target });
              t.result = null; saveTranslateSession(); updatePaneFonts(); renderView();
            },
          }, '⇄ 交换语言')
        )
      ),
      el('div', { class: 'agent-topline' },
        foldGroup, foldSum,
        el('span', { class: 'ta-sep' }),
        miniBtn, aaBtn, copySrc, pasteSrc,
        el('span', { class: 'spacer' }),
        foldRight,
        foldBtn,
      ),
      textArea,
      grip,
      menu.toggleRow,
      el('div', { class: 'agent-controls' },
        counter,
        heightReset,
        el('span', { class: 'shortcut-hint' }, 'Ctrl/Cmd+Enter 翻译'),
        el('span', { class: 'spacer' }), runBtn,
      ),
      statusLine,
      trajectory,
      answer,
      el('div', { class: 'agent-actions' }, copyBtn, teachBtn,
        el('span', { class: 'spacer' }),
        el('span', { class: 'small muted' }, t.result ? `模型：${t.result.model || '—'}` : '')
      )
    );

    // Target countries come from enabled plugins' locale packs.
    // 偏好收进翻译窗口内部：控件与顶栏同规格（24px、渐变底、自适应宽），mono 标签
    menu.prefs.style.marginTop = '12px';
    windowCard.append(menu.prefs);

    view.replaceChildren(windowCard);
    menu.finish();
    if (t.result) renderAgentResultInto(answer, t.result);
    else answer.replaceChildren(el('p', { class: 'small muted', style: 'margin:0;padding:10px 2px' }, '译文将显示在这里。'));
    if (t.run && t.run.steps && t.run.steps.length) renderStepsInto(trajectory, t.run.steps);
    else if (!t.run || !t.run.steps || !t.run.steps.length) trajectory.replaceChildren(el('p', { class: 'small muted', style: 'margin:0;padding:10px 2px' }, '思考过程将显示在这里。'));

    if (!state.overview || state.overview.stats.terms === 0) {
      view.append(el('p', { class: 'small muted', style: 'margin:14px 4px 0' },
        `当前范围还没有术语；可在「学习」导入或到「术语表」新增。`));
    }
  }

  // 引用知识面板：把「这一步到底注入了哪些知识」摊开给人看（术语/纠错/规则/语义/人设/插件/禁词）
  function knowledgePanel(k) {
    if (!k || typeof k !== 'object') return null;
    const terms = k.terms || [];
    const corrections = k.corrections || [];
    const semantic = k.semantic_terms || [];
    const banned = k.banned || [];
    const bits = [];
    if (k.scope) {
      bits.push(`范围 ${k.scope.brand}/${k.scope.version}/${k.scope.project}${k.scope.domain ? ` · 域 ${k.scope.domain}` : ''}`);
    }
    if (k.persona && k.persona.name) bits.push(`人设 ${k.persona.name}`);
    if (k.plugins && k.plugins.length) bits.push(`插件 ${k.plugins.map((p) => p.id).join(', ')}`);
    if (k.history_examples) bits.push(`历史示例 ${k.history_examples} 条`);
    if (k.banned && k.banned.length) bits.push(`地区禁词 ${k.banned.length} 条`);
    if (k.truncated) bits.push('超出上限已裁剪');
    const chip = (source, target, title) => el('span', { class: 'hit', title: title || '' },
      source, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, target));
    const termList = terms.slice(0, 16).map((t) => chip(t.source, t.target,
      [t.domain ? `域 ${t.domain}` : '', t.origin ? `来源 ${t.origin}` : '',
       t.aliases && t.aliases.length ? `别名 ${t.aliases.join(' / ')}` : ''].filter(Boolean).join(' · ')));
    const corrList = corrections.slice(0, 10).map((c) => chip(c.source, c.accepted,
      [c.rejected && c.rejected.length ? `被否：${c.rejected.join(' / ')}` : '',
       c.note || '', c.origin ? `来源 ${c.origin}` : ''].filter(Boolean).join(' · ')));
    const semList = semantic.slice(0, 10).map((t) => chip(t.source, t.target, '语义参考（不作为硬约束）'));
    const rows = [];
    if (bits.length) rows.push(el('p', { class: 'know-meta' }, bits.join(' · ')));
    if (termList.length) {
      rows.push(el('div', { class: 'know-row' },
        el('span', { class: 'know-label' }, `术语 ${k.term_total ?? terms.length} 条`),
        el('div', { class: 'hits' }, termList),
        (k.term_total || terms.length) > termList.length
          ? el('span', { class: 'small muted' }, `等共 ${k.term_total || terms.length} 条`) : null));
    }
    if (corrList.length) {
      rows.push(el('div', { class: 'know-row' },
        el('span', { class: 'know-label' }, `纠错/规则 ${k.correction_total ?? corrections.length} 条`),
        el('div', { class: 'hits' }, corrList),
        (k.correction_total || corrections.length) > corrList.length
          ? el('span', { class: 'small muted' }, `等共 ${k.correction_total || corrections.length} 条`) : null));
    }
    if (semList.length) {
      rows.push(el('div', { class: 'know-row' },
        el('span', { class: 'know-label' }, '语义参考'), el('div', { class: 'hits' }, semList)));
    }
    if (!rows.length) {
      rows.push(el('p', { class: 'know-meta' }, '本次没有命中任何术语或纠错记忆'));
    }
    return el('div', { class: 'know-panel' }, rows);
  }

  function renderStepsInto(container, steps) {
    container.replaceChildren();
    for (const step of steps) {
      const meta = AGENT_STEP_META[step.kind] || AGENT_STEP_META.info;
      const data = step.data && Object.keys(step.data).length ? step.data : null;
      const knowledge = data && (step.kind === 'retrieve' || data.terms || data.corrections)
        ? knowledgePanel(data) : null;
      container.append(el('div', { class: 'traj-step', 'data-kind': step.kind },
        el('span', { class: 'traj-icon' }, meta.icon),
        el('div', { class: 'traj-text' },
          el('div', { class: 'traj-title' }, meta.label, ' · ', step.title),
          step.detail ? el('div', { class: 'traj-detail' }, step.detail) : null,
          knowledge ? el('details', { class: 'traj-know', open: step.kind === 'retrieve' },
            el('summary', {}, '本次引用了哪些知识'), knowledge) : null
        ),
        el('span', { class: 'traj-time' }, step.elapsed_ms ? `${step.elapsed_ms}ms` : '')
      ));
    }
    container.scrollTop = container.scrollHeight;
  }

  function renderAgentResultInto(container, result) {
    container.replaceChildren();
    const textEl = el('div', { class: 'answer-text' }, result.translation);
    const answerBox = el('div', {}, textEl);
    if (result.history_id) {
      const editBtn = el('button', { class: 'btn sm ghost', style: 'margin-top:6px' }, '修改译文（记为纠错）');
      editBtn.onclick = () => {
        const area = el('textarea', { class: 'input', rows: 4 }, result.translation);
        const save = el('button', { class: 'btn sm primary' }, '保存修改');
        const cancel = el('button', { class: 'btn sm ghost' }, '取消');
        save.onclick = async () => {
          const value = area.value.trim();
          if (!value) { toast('译文不能为空', true); return; }
          try {
            const res = await api(`/api/history/${result.history_id}`, { method: 'PUT', body: { final_text: value } });
            result.translation = value;
            textEl.replaceChildren(value);
            answerBox.replaceChildren(textEl, editBtn);
            toast(res.correction ? '已保存修改，并记为纠错记忆（已启用）' : '译文已保存（内容未变化）');
            refreshRailHistory();
          } catch (error) { toast(error.message, true); }
        };
        cancel.onclick = () => answerBox.replaceChildren(textEl, editBtn);
        answerBox.replaceChildren(area, el('div', { style: 'display:flex;gap:8px;margin-top:6px' }, save, cancel));
        area.focus();
      };
      answerBox.append(editBtn);
    }
    if (result.polished_source) {
      container.append(el('details', { class: 'prompt', style: 'margin-bottom:8px' },
        el('summary', {}, '已先润色原文（礼貌 / 清晰），下面是润色后的原文'),
        el('p', { class: 'small polished-src', style: 'margin:8px 0 0;white-space:pre-wrap' }, result.polished_source)));
    }
    container.append(
      el('div', { class: 'answer-head' },
        el('span', { class: `tag ${result.guard_status}` }, `守卫：${GUARD_LABEL[result.guard_status] || result.guard_status}`),
        el('span', { class: 'tag neutral' }, `${result.backend === 'mock' ? '演示模式' : '模型'} · ${result.model || '—'}`),
        result.persona ? el('span', { class: 'tag neutral' }, `人设：${result.persona.name}`) : null,
        ...(result.used_plugins || []).map((id) => el('span', { class: 'tag neutral' }, `插件：${id}`))
      ),
      answerBox
    );
    const terms = (result.term_hits || []).slice(0, 12);
    if (terms.length) {
      container.append(el('div', { class: 'hits', style: 'margin-top:10px' },
        terms.map((term) => el('span', { class: 'hit', title: term.domain || '' },
          term.source_term, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, term.target_term)))));
    }
    const corrections = (result.memory_hits || []).slice(0, 10);
    if (corrections.length) {
      container.append(el('div', { style: 'margin-top:10px' },
        el('p', { class: 'lbl', style: 'margin:0 0 5px' }, `命中的纠错 / 全局规则（${corrections.length}）`),
        el('div', { class: 'hits' }, corrections.map((item) => el('span', {
          class: 'hit', title: [item.note || '', item.rejected && item.rejected.length ? `被否：${item.rejected.join(' / ')}` : ''].filter(Boolean).join(' · '),
        }, item.source_span, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, item.accepted))))));
    }
    if ((result.guard_notes || []).length) {
      container.append(el('ul', { class: 'notes', style: 'margin-top:10px' },
        result.guard_notes.map((note) => el('li', { class: note.startsWith('heuristic') ? 'degraded' : '' }, note))));
    }
  }

  async function startAgentRun(t, textArea, trajectory, answer, statusLine, runBtn) {
    if (!textArea.value.trim()) { toast('请先输入要翻译的原文', true); textArea.focus(); return; }
    t.text = textArea.value;
    t.busy = true;
    runBtn.disabled = true;
    runBtn.textContent = '运行中';
    statusLine.textContent = '已提交到后台智能体，正在逐步执行';
    trajectory.replaceChildren();
    answer.replaceChildren(el('p', { class: 'small muted', style: 'margin:0;padding:10px 2px' }, '翻译中'));
    saveTranslateSession();
    try {
      const started = await api('/api/agent/translate', {
        method: 'POST',
        body: {
          text: t.text, source_lang: t.source, target_lang: t.target,
          brand: state.brand, version: state.version, project: state.project,
          domain: t.domain.trim() || null,
          persona_id: t.persona || null,
          polish: !!t.polish, polish_style: t.polish ? (t.polish_style || null) : null,
          country: t.country || null,
          deep: t.deep !== false, max_rounds: 2, show_prompt: false,
        },
      });
      const runId = started.run_id;
      // Poll until the background run finishes. Each poll refreshes the trajectory.
      while (true) {
        await new Promise((resolve) => setTimeout(resolve, 300));
        const run = await api(`/api/agent/runs/${encodeURIComponent(runId)}`);
        t.run = run;
        renderStepsInto(trajectory, run.steps || []);
        saveTranslateSession();
        if (run.status === 'done') {
          t.result = run.result;
          t.busy = false;
          saveTranslateSession();
          statusLine.textContent = '运行完成。最终译文如下。';
          renderAgentResultInto(answer, run.result);
          // Re-enable the result buttons: they were created disabled before
          // this run had a result and never got refreshed in place.
          const copy = document.getElementById('copy-translation');
          const teach = document.getElementById('teach-correction');
          if (copy) copy.disabled = false;
          if (teach) teach.disabled = false;
          refreshOverview();  // refresh badges + rail recent list
          break;
        }
        if (run.status === 'error') {
          t.busy = false;
          saveTranslateSession();
          statusLine.textContent = `运行失败：${run.error || '未知错误'}`;
          toast(run.error || '运行失败', true);
          break;
        }
      }
      runBtn.disabled = false;
      runBtn.textContent = '开始智能翻译';
    } catch (error) {
      t.busy = false;
      runBtn.disabled = false;
      runBtn.textContent = '开始智能翻译';
      statusLine.textContent = `提交失败：${error.message || error}`;
      toast(error.message || '启动失败', true);
    }
  }

  /** Copy text, falling back to execCommand on plain http (no secure context). */
  async function copyText(value, okMessage = '已复制') {
    const text = value || '';
    if (!text) { toast('没有可复制的内容', true); return false; }
    try {
      await navigator.clipboard.writeText(text);
      toast(okMessage);
      return true;
    } catch (_) {
      const area = document.createElement('textarea');
      area.value = text;
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.append(area);
      area.select();
      const ok = document.execCommand && document.execCommand('copy');
      area.remove();
      toast(ok ? okMessage : '浏览器不允许访问剪贴板，请手动选中复制', !ok);
      return !!ok;
    }
  }

  async function copyTranslation() {
    const result = state.translate.result;
    if (!result) { toast('还没有译文可复制', true); return; }
    await copyText(result.translation, '译文已复制');
  }

  // Global shortcuts, registered once. Ctrl on Windows/Linux, Cmd on macOS.
  document.addEventListener('keydown', (event) => {
    const mod = event.ctrlKey || event.metaKey;
    if (!mod) return;
    const key = event.key.toLowerCase();
    if (key === 'enter' && currentView() === 'translate') {
      event.preventDefault();
      const run = document.getElementById('run-agent');
      if (run && !run.disabled) run.click();
    } else if (key === 'c' && event.shiftKey && state.translate.result) {
      event.preventDefault();
      copyTranslation();
    } else if (key === 't' && event.shiftKey && state.translate.result) {
      event.preventDefault();
      const teach = document.getElementById('teach-correction');
      if (teach && !teach.disabled) teach.click();
    }
  });

  function renderResult(result) {
    const notes = el('ul', { class: 'notes' });
    for (const note of result.guard_notes || []) {
      const kind = note.startsWith('heuristic') ? 'degraded' : note.startsWith('reject-guard') ? 'rewritten' : '';
      notes.append(el('li', { class: kind }, note));
    }
    const termHits = (result.term_hits || []).map((term) =>
      el('span', { class: 'hit', title: term.domain || '' },
        term.source_term, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, term.target_term))
    );
    const memoryHits = (result.memory_hits || []).map((item) =>
      el('span', { class: 'hit', title: item.note || '' },
        item.source_span, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, item.accepted))
    );
    const body = el('div', { class: 'stack' },
      el('div', { class: 'result-meta' },
        el('span', { class: `tag ${result.guard_status}` }, `守卫：${GUARD_LABEL[result.guard_status] || result.guard_status}`),
        el('span', { class: 'tag neutral' }, `${result.backend === 'mock' ? '演示模式' : '模型'} · ${result.model || '—'}`),
        result.persona ? el('span', { class: 'tag neutral' }, `人设：${result.persona.name}`) : null,
        ...(result.used_plugins || []).map((id) => el('span', { class: 'tag neutral' }, `插件：${id}`)),
      ),
      notes.children.length ? notes : null,
      termHits.length ? el('div', {}, el('p', { class: 'small muted', style: 'margin:0 0 6px' }, `命中术语（${termHits.length}）`), el('div', { class: 'hits' }, termHits)) : null,
      memoryHits.length ? el('div', {}, el('p', { class: 'small muted', style: 'margin:0 0 6px' }, `命中纠错记忆（${memoryHits.length}）`), el('div', { class: 'hits' }, memoryHits)) : null,
      result.prompt_system ? el('details', { class: 'prompt' },
        el('summary', {}, '查看实际发送给模型的系统提示词'),
        el('pre', {}, result.prompt_system)
      ) : null,
    );
    return el('section', { class: 'card' }, el('div', { class: 'card-head' },
      el('div', {}, el('h2', { class: 'card-title' }, '本次结果'), el('p', { class: 'card-sub' }, '守卫复核后的译文与依据'))
    ), body);
  }

  function openTeachModal(sourceText, badText, t) {
    const form = el('div', { class: 'stack' });
    const sourceInput = el('textarea', { class: 'input', rows: 2 }, sourceText || '');
    const badInput = el('input', { class: 'input', value: badText || '', placeholder: '不想要的译法' });
    const goodInput = el('input', { class: 'input', placeholder: '应采用的译法' });
    const noteInput = el('input', { class: 'input', placeholder: '备注（可选）' });
    form.append(
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '源片段'), sourceInput),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '被拒绝的译法'), badInput),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '认可的译法'), goodInput),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '备注'), noteInput),
      el('p', { class: 'small muted', style: 'margin:0' }, `将写入 ${scopeText(state.brand, state.version, state.project)} · ${t.source}→${t.target}，默认进入待审核队列。`)
    );
    openModal({
      size: 'wide',
      title: '教它一个纠错',
      body: form,
      actions: [{
        label: '保存并启用', class: 'primary',
        onClick: async () => {
          if (!goodInput.value.trim()) { toast('请填写认可的译法', true); goodInput.focus(); return; }
          try {
            await api('/api/corrections', {
              method: 'POST',
              body: {
                brand: state.brand, version: state.version, project: state.project,
                source_lang: t.source, target_lang: t.target,
                source_span: sourceInput.value.trim(),
                accepted: goodInput.value.trim(),
                rejected: badInput.value.trim() ? [badInput.value.trim()] : [],
                note: noteInput.value.trim() || null,
                status: 'approved', origin: 'taught',
              },
            });
            $('#modal').close();
            toast('已写入纠错记忆并启用，下次翻译立即生效');
            state.corrections.loaded = false;
            refreshOverview();
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
    setTimeout(() => goodInput.focus(), 50);
  }

  // =================================================================== learn
  async function renderLearn() {
    const l = state.learn;
    const view = activeView();
    const examples = l.examples.length ? l.examples : await api('/api/examples').catch(() => []);
    l.examples = examples;

    const contentArea = el('textarea', {
      class: 'input', rows: 12,
      placeholder: '粘贴技术文档、实施手册片段或客户群聊记录\n\n示例：\n成本中心 = Cost Center\n凭证不要翻译成 Certificate，应翻译成 Voucher',
      oninput: (e) => { l.content = e.target.value; },
    }, l.content);

    const titleInput = el('input', {
      class: 'input', placeholder: '来源标题，如《云星空 V8 财务模块实施手册》',
      value: l.title, oninput: (e) => { l.title = e.target.value; },
    });

    async function loadUploadedFile(file) {
      if (!file) return;
      if (file.size > 8 * 1024 * 1024) { toast('文件超过 8 MB，请截取需要的片段再导入', true); return; }
      try {
        toast(`正在解析 ${file.name}`);
        const parsed = await uploadDocument(file);
        contentArea.value = parsed.text || '';
        l.content = contentArea.value;
        if (!titleInput.value.trim()) { titleInput.value = file.name; l.title = file.name; }
        toast(`已提取 ${parsed.chars} 字：${file.name}`);
      } catch (error) {
        toast(error.message || '文件解析失败', true);
      }
    }

    const fileInput = el('input', {
      type: 'file',
      accept: '.txt,.md,.markdown,.csv,.tsv,.json,.jsonl,.log,.xml,.yaml,.yml,.pdf,.docx,.xlsx,.xlsm,.pptx,.html,.htm,.rtf,.eml,.py,.js,.sql',
      style: 'display:none',
      onchange: async (e) => { await loadUploadedFile(e.target.files?.[0]); e.target.value = ''; },
    });

    const folderInput = el('input', {
      type: 'file', webkitdirectory: true, directory: true, multiple: true, style: 'display:none',
    });
    const folderStatus = el('p', { class: 'small muted', style: 'margin:0' }, '');
    const drop = el('div', { class: 'drop-zone' },
      el('strong', {}, '拖入任意文件'),
      '（PDF / Word / Excel / PPT / txt / md / csv / html），或 ',
      el('button', { type: 'button', class: 'btn sm', onclick: () => fileInput.click() }, '选择文件'),
      el('button', { type: 'button', class: 'btn sm', onclick: () => folderInput.click() }, '选择文件夹批量学习'),
      el('div', { class: 'small', style: 'margin-top:6px' }, '本机解析；解析结果可检查后再学习。')
    );
    ['dragenter', 'dragover'].forEach((name) => drop.addEventListener(name, (event) => {
      event.preventDefault(); drop.classList.add('drag');
    }));
    ['dragleave', 'drop'].forEach((name) => drop.addEventListener(name, (event) => {
      event.preventDefault(); drop.classList.remove('drag');
    }));
    drop.addEventListener('drop', async (event) => {
      await loadUploadedFile(event.dataTransfer?.files?.[0]);
    });

    // Whole-folder learning: parse every supported file in the picked folder
    // and run the extraction on each one, with visible progress.
    async function learnFolder(files) {
      let exts = ['.txt', '.md'];
      try {
        const formats = await api('/api/parse/formats');
        if (formats.extensions?.length) exts = formats.extensions;
      } catch (_) { /* keep defaults */ }
      const supported = (name) => exts.some((ext) => name.toLowerCase().endsWith(ext));
      const picked = files.filter((file) => supported(file.name)).slice(0, 60);
      if (!picked.length) {
        toast('文件夹里没有支持的文档。', true);
        return;
      }
      l.busy = true;
      learnBtn.disabled = true;
      let terms = 0;
      let corrections = 0;
      let skipped = 0;
      const failed = [];
      for (let index = 0; index < picked.length; index += 1) {
        const file = picked[index];
        const label = file.webkitRelativePath || file.name;
        folderStatus.textContent = `正在学习 ${index + 1}/${picked.length}：${label}`;
        folderStatus.style.color = 'var(--ok)';
        try {
          const parsed = await uploadDocument(file);
          const text = (parsed.text || '').trim();
          if (text.length < 20) { skipped += 1; continue; }
          const report = await api('/api/learn', {
            method: 'POST',
            body: {
              content: text, title: label, kind: l.kind,
              source_lang: l.source, target_lang: l.target,
              brand: l.brand.trim() || '*', version: l.version.trim() || '*', project: l.project.trim() || '*',
              domain: l.domain.trim() || null,
            },
          });
          terms += report.terms_added.length;
          corrections += report.corrections_added.length;
        } catch (error) {
          skipped += 1;
          if (failed.length < 3) failed.push(`${file.name}：${error.message || '解析失败'}`);
        }
      }
      l.busy = false;
      learnBtn.disabled = false;
      learnBtn.textContent = '开始学习';
      folderStatus.textContent = `批量学习完成：${picked.length - skipped} 个文件 → 候选术语 ${terms} 条、纠错 ${corrections} 条（已进入待审核）`
        + (skipped ? `；跳过 ${skipped} 个` : '')
        + (failed.length ? `。失败示例：${failed.join('；')}` : '');
      toast(`文件夹学习完成：候选术语 ${terms} 条、纠错 ${corrections} 条`);
      await refreshOverview();
    }
    folderInput.onchange = async () => {
      const files = Array.from(folderInput.files || []);
      folderInput.value = '';
      if (files.length) await learnFolder(files);
    };

    const kindSelect = el('select', { class: 'input', onchange: (e) => { l.kind = e.target.value; } },
      el('option', { value: 'doc', selected: l.kind === 'doc' }, '技术文档'),
      el('option', { value: 'chat', selected: l.kind === 'chat' }, '群聊记录'),
      el('option', { value: 'other', selected: l.kind === 'other' }, '其他')
    );
    const sourceSelect = el('select', { class: 'input', onchange: (e) => { l.source = e.target.value; } }, langOptions(l.source));
    const targetSelect = el('select', { class: 'input', onchange: (e) => { l.target = e.target.value; } }, langOptions(l.target));

    // 写入范围：默认「通用」；下拉联动品牌/版本/项目三个输入框（仍可手工改）。
    const learnScopeSel = el('select', { class: 'input' },
      el('option', { value: 'general', selected: !['current', 'brand', 'project'].includes(l.scope) }, '通用（默认）'),
      el('option', { value: 'current', selected: l.scope === 'current' }, '当前范围'),
      el('option', { value: 'brand', selected: l.scope === 'brand' }, '按产品'),
      el('option', { value: 'project', selected: l.scope === 'project' }, '按项目'));
    const learnPreview = el('p', { class: 'small muted', style: 'margin:0' }, '');
    function updateLearnPreview() {
      learnPreview.textContent = `将写入 ${scopeText(l.brand.trim() || '*', l.version.trim() || '*', l.project.trim() || '*')}；候选会进入待审核队列。`;
    }
    const learnBrand = el('input', { class: 'input', value: l.brand, placeholder: '*（通用）', autocomplete: 'off',
      oninput: (e) => { l.brand = e.target.value; updateLearnPreview(); } });
    const learnVersion = el('input', { class: 'input', value: l.version, placeholder: '*（通用）', autocomplete: 'off',
      oninput: (e) => { l.version = e.target.value; updateLearnPreview(); } });
    const learnProject = el('input', { class: 'input', value: l.project, placeholder: '*（通用）', autocomplete: 'off',
      oninput: (e) => { l.project = e.target.value; updateLearnPreview(); } });
    attachCombo(learnBrand, 'brand');
    attachCombo(learnVersion, 'version');
    attachCombo(learnProject, 'project');
    function applyLearnScope() {
      const v = learnScopeSel.value;
      l.scope = v;
      if (v === 'general') { l.brand = '*'; l.version = '*'; l.project = '*'; }
      else if (v === 'current') { l.brand = state.brand; l.version = state.version; l.project = state.project; }
      else if (v === 'brand') { l.brand = state.brand; l.version = '*'; l.project = '*'; }
      else {
        l.brand = '*'; l.version = '*';
        l.project = state.project !== '*' ? state.project : ((state.overview?.projects || [])[0] || {}).id || '*';
      }
      learnBrand.value = l.brand; learnVersion.value = l.version; learnProject.value = l.project;
      updateLearnPreview();
    }
    learnScopeSel.addEventListener('change', applyLearnScope);
    updateLearnPreview();

    const learnBtn = el('button', {
      class: 'btn primary', disabled: l.busy,
      onclick: async () => {
        if (!contentArea.value.trim()) { toast('请先粘贴或导入一段文本', true); contentArea.focus(); return; }
        l.content = contentArea.value;
        l.title = titleInput.value.trim() || '未命名文档';
        l.busy = true;
        learnBtn.disabled = true;
        learnBtn.textContent = '正在抽取候选';
        try {
          l.report = await api('/api/learn', {
            method: 'POST',
            body: {
              content: l.content, title: l.title, kind: l.kind,
              source_lang: l.source, target_lang: l.target,
              brand: l.brand.trim() || '*', version: l.version.trim() || '*', project: l.project.trim() || '*',
              domain: l.domain.trim() || null,
            },
          });
          toast(`抽取完成：术语 ${l.report.terms_added.length} 条，纠错 ${l.report.corrections_added.length} 条`);
          l.tab = l.report.corrections_added.length > l.report.terms_added.length ? 'corrections' : 'terms';
          l.busy = false;
          await refreshOverview();
          renderView();
        } catch (error) {
          l.busy = false;
          toast(error.message || '抽取失败', true);
          renderView();
        }
      },
    }, l.busy ? '正在抽取候选' : '开始学习');

    const exampleSelect = el('select', {
      class: 'input',
      onchange: (e) => {
        const found = examples.find((item) => item.name === e.target.value);
        if (found) {
          contentArea.value = found.content;
          l.content = found.content;
          if (!titleInput.value) { titleInput.value = found.name; l.title = found.name; }
          toast(`已载入示例 ${found.name}`);
        }
      },
    }, el('option', { value: '' }, '载入一段示例'), examples.map((item) => el('option', { value: item.name }, item.name)));

    view.replaceChildren(
      el('section', { class: 'card' },
        el('div', { class: 'card-head' },
          el('div', {}, el('h2', { class: 'card-title' }, '导入文本'), el('p', { class: 'card-sub' }, '抽取偏重召回；审核负责精度'))
        ),
        el('div', { class: 'stack' },
          el('div', { class: 'row' },
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '写入范围'), learnScopeSel),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '品牌（* 通用）'), learnBrand),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '版本（* 通用）'), learnVersion),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '项目（* 通用）'), learnProject)),
          learnPreview,
          el('div', { class: 'row' },
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '来源标题'), titleInput),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '类型'), kindSelect),
          ),
          el('div', { class: 'row' },
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '源语言'), sourceSelect),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '目标语言'), targetSelect),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '业务域（可选）'),
              el('input', { class: 'input', placeholder: '如 财务', value: l.domain, oninput: (e) => { l.domain = e.target.value; } })
            ),
          ),
          drop, fileInput, folderInput, folderStatus, contentArea,
          el('div', { class: 'row row-tight', style: 'align-items:center' },
            exampleSelect, el('span', { class: 'spacer', style: 'flex:1' }), learnBtn
          ),
        )
      )
    );

    if (l.report) view.append(renderReport(l.report));
    view.append(await renderPending());
  }

  function renderReport(report) {
    const stats = el('div', { class: 'report-stats' },
      stat(report.terms_added.length, '新候选术语', 'ok'),
      stat(report.corrections_added.length, '新候选纠错', 'ok'),
      stat(report.duplicates.length, '重复跳过'),
      stat(report.conflicts.length, '冲突需确认', report.conflicts.length ? 'warn' : ''),
    );
    const body = el('div', { class: 'stack' },
      el('p', { class: 'small muted', style: 'margin:0' },
        report.used_llm ? '由模型抽取。' : '由规则抽取（未配置真实模型，或模型输出不可解析）。',
        ` 来源：${report.title}`
      ),
      el('p', { class: 'small', style: 'margin:0' },
        '学习结果进入「术语表」与「纠错记忆」的待审核队列，启用后生效。'),
      stats,
    );
    if (report.notes.length) body.append(el('ul', { class: 'notes' }, report.notes.map((note) => el('li', {}, note))));
    if (report.conflicts.length) {
      body.append(el('div', {}, el('p', { class: 'small muted', style: 'margin:0 0 6px' }, '冲突（同一原文出现不同译法，已进入候选并标注）'),
        el('ul', { class: 'notes' }, report.conflicts.map((item) => el('li', { class: 'degraded' }, item)))));
    }
    return el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {}, el('h2', { class: 'card-title' }, '本次抽取报告'),
        el('p', { class: 'card-sub' }, '以下候选都在待审核队列中，尚未生效'))),
      body);
  }

  function stat(value, label, tone = '') {
    return el('div', { class: `stat ${tone}` }, el('div', { class: 'num' }, String(value)), el('div', { class: 'lbl' }, label));
  }

  async function renderPending() {
    const [terms, corrections] = await Promise.all([
      api(`/api/terms?brand=${encodeURIComponent(state.brand)}&version=${encodeURIComponent(state.version)}&project=${encodeURIComponent(state.project)}&status=candidate`),
      api(`/api/corrections?brand=${encodeURIComponent(state.brand)}&version=${encodeURIComponent(state.version)}&project=${encodeURIComponent(state.project)}&status=candidate`),
    ]);
    const l = state.learn;
    if (l.tab === 'terms' && terms.length === 0 && corrections.length) l.tab = 'corrections';
    if (l.tab === 'corrections' && corrections.length === 0 && terms.length) l.tab = 'terms';
    const tabs = el('div', { class: 'pending-tabs' },
      el('button', { type: 'button', class: l.tab === 'terms' ? 'active' : '', onclick: () => { l.tab = 'terms'; renderView(); } }, `术语 ${terms.length}`),
      el('button', { type: 'button', class: l.tab === 'corrections' ? 'active' : '', onclick: () => { l.tab = 'corrections'; renderView(); } }, `纠错 ${corrections.length}`),
    );
    let table;
    if (l.tab === 'terms') {
      table = terms.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'data' },
        el('thead', {}, el('tr', {}, el('th', {}, '原文'), el('th', {}, '译文'), el('th', {}, '语言对'), el('th', {}, '来源'), el('th', {}, '操作'))),
        el('tbody', {}, terms.map((item) => el('tr', {},
          el('td', { class: 'cell-source' }, item.source_term),
          el('td', { class: 'cell-target' }, item.target_term),
          el('td', { class: 'mono' }, `${item.source_lang}→${item.target_lang}`),
          el('td', { class: 'cell-note' }, item.source_ref || '—', item.note ? el('div', { class: 'small', style: 'color:var(--seal)' }, item.note) : null),
          el('td', { class: 'cell-actions' },
            el('button', { class: 'btn sm primary', onclick: () => reviewItem('terms', item.id, 'approved') }, '启用'),
            el('button', { class: 'btn sm ghost', onclick: () => reviewItem('terms', item.id, 'retired') }, '忽略'),
          )
        )))
      )) : emptyBlock('没有待审核的术语', '导入一段包含“原文 = 译文”或“原文（译文）”的文档试试。');
    } else {
      table = corrections.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'data' },
        el('thead', {}, el('tr', {}, el('th', {}, '源片段'), el('th', {}, '认可译法'), el('th', {}, '拒绝译法'), el('th', {}, '来源'), el('th', {}, '操作'))),
        el('tbody', {}, corrections.map((item) => el('tr', {},
          el('td', { class: 'cell-source' }, item.source_span),
          el('td', { class: 'cell-target' }, item.accepted),
          el('td', { class: 'mono small' }, (item.rejected || []).join(', ') || '—'),
          el('td', { class: 'cell-note' }, item.source_ref || '—', item.note ? el('div', { class: 'small', style: 'color:var(--seal)' }, item.note) : null),
          el('td', { class: 'cell-actions' },
            el('button', { class: 'btn sm primary', onclick: () => reviewItem('corrections', item.id, 'approved') }, '启用'),
            el('button', { class: 'btn sm ghost', onclick: () => reviewItem('corrections', item.id, 'retired') }, '忽略'),
          )
        )))
      )) : emptyBlock('没有待审核的纠错', '在翻译页点“这译法不对”，或在文档里写“不要翻译成 X，应该翻译成 Y”。');
    }
    return el('section', { class: 'card' },
      el('div', { class: 'card-head' },
        el('div', {}, el('h2', { class: 'card-title' }, '待审核候选'), el('p', { class: 'card-sub' }, scopeLabel())),
        tabs),
      table);
  }

  function emptyBlock(title, hint) {
    return el('div', { class: 'empty' }, el('strong', {}, title), hint);
  }

  async function reviewItem(kind, id, status) {
    try {
      await api(`/api/${kind}/${encodeURIComponent(id)}`, { method: 'PATCH', body: { status } });
      toast(status === 'approved' ? '已启用，将进入翻译链路' : '已忽略');
      state.terms.loaded = false;
      state.corrections.loaded = false;
      await refreshOverview();
      renderView();
    } catch (error) { toast(error.message, true); }
  }

  // =================================================================== terms
  function termForm(item = null) {
    const form = el('div', { class: 'stack' });
    const isEdit = !!item;
    const scope = scopeFields(item);
    const fields = {
      scopeSel: scope.scopeSel, brand: scope.brand, version: scope.version, project: scope.project,
      source_term: el('input', { class: 'input', value: item?.source_term || '' }),
      target_term: el('input', { class: 'input', value: item?.target_term || '' }),
      source_lang: el('select', { class: 'input' }, langOptions(item?.source_lang || 'zh')),
      target_lang: el('select', { class: 'input' }, langOptions(item?.target_lang || 'en')),
      domain: el('input', { class: 'input', value: item?.domain || '', placeholder: '可选，如 财务' }),
      aliases: el('input', { class: 'input', value: (item?.aliases || []).join('；'), placeholder: '目标语别名，用分号分隔' }),
      note: el('input', { class: 'input', value: item?.note || '', placeholder: '备注' }),
      status: el('select', { class: 'input' },
        Object.entries(STATUS_LABEL).map(([key, label]) => el('option', { value: key, selected: (item?.status || 'approved') === key }, label))
      ),
    };
    form.append(
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '适用范围'), fields.scopeSel),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '品牌（* 通用）'), fields.brand),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '版本（* 通用）'), fields.version),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '项目（* 通用）'), fields.project),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '源术语'), fields.source_term),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '目标术语'), fields.target_term),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '源语言'), fields.source_lang),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '目标语言'), fields.target_lang),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '业务域'), fields.domain),
      ),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '别名（译文侧可接受的写法）'), fields.aliases),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '状态'), fields.status),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '备注'), fields.note),
      ),
    );
    return { form, fields };
  }

  function openTermModal(item = null) {
    const { form, fields } = termForm(item);
    openModal({
      size: 'wide',
      title: item ? '编辑术语' : '新增术语',
      body: form,
      actions: [{
        label: item ? '保存' : '添加', class: 'primary',
        onClick: async () => {
          const source = fields.source_term.value.trim();
          const target = fields.target_term.value.trim();
          if (!source || !target) { toast('源术语和目标术语都必填', true); return; }
          const body = {
            brand: fields.brand.value.trim() || '*',
            version: fields.version.value.trim() || '*',
            project: fields.project.value.trim() || '*',
            source_lang: fields.source_lang.value,
            target_lang: fields.target_lang.value,
            domain: fields.domain.value.trim() || null,
            source_term: source,
            target_term: target,
            aliases: fields.aliases.value.split(/[;；]/).map((s) => s.trim()).filter(Boolean),
            note: fields.note.value.trim() || null,
            status: fields.status.value,
            origin: item?.origin || 'manual',
          };
          try {
            if (item) await api(`/api/terms/${item.id}`, { method: 'PATCH', body });
            else await api('/api/terms', { method: 'POST', body });
            $('#modal').close();
            toast(item ? '术语已保存' : '术语已添加');
            state.terms.loaded = false;
            await refreshOverview();
            renderView();
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
  }

  async function renderTerms() {
    const t = state.terms;
    const sf = t.scopeFilter || 'current';
    const params = new URLSearchParams({ brand: state.brand, version: state.version });
    if (sf === 'all') params.set('all_scopes', 'true');
    else params.set('project', state.project);
    if (t.status) params.set('status', t.status);
    if (t.q.trim()) params.set('q', t.q.trim());
    let items = await api(`/api/terms?${params}`);
    if (sf === 'project') items = items.filter((it) => it.project === state.project && it.project !== '*');
    else if (sf === 'general') items = items.filter((it) => it.project === '*');
    t.items = items;
    t.loaded = true;
    activeActions().replaceChildren(
      el('button', { class: 'btn primary', onclick: () => openTermModal() }, '新增术语')
    );
    const filter = el('div', { class: 'row', style: 'align-items:flex-end' },
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '搜索'),
        el('input', {
          class: 'input', placeholder: '原文 / 译文 / 别名', value: t.q,
          oninput: (e) => { t.q = e.target.value; },
          onkeydown: (e) => { if (e.key === 'Enter') renderView(); },
        })),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '状态'),
        el('select', { class: 'input', onchange: (e) => { t.status = e.target.value; renderView(); } },
          el('option', { value: '' }, '全部'),
          Object.entries(STATUS_LABEL).map(([key, label]) => el('option', { value: key, selected: t.status === key }, label)))),
      el('label', { class: 'field', style: 'flex:0 0 auto' }, el('span', { class: 'lbl' }, '范围'),
        el('select', { class: 'input', onchange: (e) => { t.scopeFilter = e.target.value; renderView(); } },
          el('option', { value: 'current', selected: sf === 'current' }, '当前范围+通用'),
          el('option', { value: 'project', selected: sf === 'project' }, '仅当前项目'),
          el('option', { value: 'general', selected: sf === 'general' }, '仅通用'),
          el('option', { value: 'all', selected: sf === 'all' }, '全部'))),
      el('div', { class: 'field', style: 'flex:0 0 auto' },
        el('button', { class: 'btn', onclick: () => { renderView(); } }, '筛选')),
    );
    const table = t.items.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'data' },
      el('thead', {}, el('tr', {},
        el('th', {}, '源术语'), el('th', {}, '目标术语'), el('th', {}, '语言对'), el('th', {}, '范围'), el('th', {}, '业务域'),
        el('th', {}, '状态'), el('th', {}, '来源'), el('th', {}, '操作'))),
      el('tbody', {}, t.items.map((item) => el('tr', {},
        el('td', { class: 'cell-source' }, item.source_term,
          item.aliases.length ? el('div', { class: 'small muted' }, `别名：${item.aliases.join(' / ')}`) : null),
        el('td', { class: 'cell-target' }, item.target_term),
        el('td', { class: 'mono small' }, `${item.source_lang}→${item.target_lang}`),
        el('td', { style: 'white-space:nowrap' }, scopeBadge(item)),
        el('td', { class: 'small' }, item.domain || '—'),
        el('td', {}, el('span', { class: `tag ${item.status}` }, STATUS_LABEL[item.status] || item.status)),
        el('td', { class: 'cell-note' }, item.source_ref || '—', item.note ? el('div', { class: 'small' }, item.note) : null),
        el('td', { class: 'cell-actions' },
          item.status !== 'approved' ? el('button', { class: 'btn sm primary', onclick: () => reviewItem('terms', item.id, 'approved') }, '启用') : null,
          item.status === 'approved' ? el('button', { class: 'btn sm ghost', onclick: () => reviewItem('terms', item.id, 'retired') }, '停用') : null,
          el('button', { class: 'btn sm ghost', onclick: () => openTermModal(item) }, '编辑'),
          el('button', { class: 'btn sm ghost', onclick: () => deleteItem('terms', item.id) }, '删除'),
        )
      )))
    )) : emptyBlock('这个范围还没有术语', '点右上角“新增术语”，或到「学习」导入文档自动抽取。');
    activeView().replaceChildren(
      el('section', { class: 'card' }, filter),
      el('section', { class: 'card card-flush' }, table),
    );
  }

  async function deleteItem(kind, id) {
    if (!window.confirm('确定删除？此操作不可撤销。')) return;
    try {
      await api(`/api/${kind}/${encodeURIComponent(id)}`, { method: 'DELETE' });
      toast('已删除');
      state[kind].loaded = false;
      await refreshOverview();
      renderView();
    } catch (error) { toast(error.message, true); }
  }

  // =============================================================== corrections
  function correctionForm(item = null, preset = {}) {
    const scope = scopeFields(item);
    const fields = {
      scopeSel: scope.scopeSel, brand: scope.brand, version: scope.version, project: scope.project,
      source_span: el('textarea', { class: 'input', rows: 4, style: 'min-height:96px', value: preset.source_span ?? item?.source_span ?? '' }),
      accepted: el('textarea', { class: 'input', rows: 4, style: 'min-height:96px', value: item?.accepted || '' }),
      rejected: el('textarea', { class: 'input', rows: 3, style: 'min-height:64px', value: (item?.rejected || []).join('；'), placeholder: '多个用分号分隔' }),
      source_lang: el('select', { class: 'input' }, langOptions(item?.source_lang || 'zh')),
      target_lang: el('select', { class: 'input' }, langOptions(item?.target_lang || 'en')),
      domain: el('input', { class: 'input', value: item?.domain || '', placeholder: '可选' }),
      note: el('textarea', { class: 'input', rows: 3, style: 'min-height:64px', value: item?.note || '', placeholder: '为什么这样译' }),
      status: el('select', { class: 'input' },
        Object.entries(CORR_LABEL).map(([key, label]) => el('option', { value: key, selected: (preset.status ?? item?.status ?? 'approved') === key }, label))),
    };
    const form = el('div', { class: 'stack' },
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '适用范围'), fields.scopeSel),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '品牌（* 通用）'), fields.brand),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '版本（* 通用）'), fields.version),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '项目（* 通用）'), fields.project),
      ),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '源片段'), fields.source_span),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '认可的译法'), fields.accepted),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '被拒绝的译法'), fields.rejected),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '源语言'), fields.source_lang),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '目标语言'), fields.target_lang),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '业务域'), fields.domain),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '状态'), fields.status),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '备注'), fields.note),
      ),
    );
    return { form, fields };
  }

  function openCorrectionModal(item = null, preset = {}) {
    const { form, fields } = correctionForm(item, preset);
    openModal({
      title: item ? '编辑纠错记忆' : (preset.source_span === '*' ? '新增全局规则' : '新增纠错记忆'),
      size: 'wide',
      body: form,
      actions: [{
        label: item ? '保存' : '添加', class: 'primary',
        onClick: async () => {
          if (!fields.source_span.value.trim() || !fields.accepted.value.trim()) {
            toast('源片段和认可译法必填', true); return;
          }
          const body = {
            brand: fields.brand.value.trim() || '*',
            version: fields.version.value.trim() || '*',
            project: fields.project.value.trim() || '*',
            source_lang: fields.source_lang.value,
            target_lang: fields.target_lang.value,
            domain: fields.domain.value.trim() || null,
            source_span: fields.source_span.value.trim(),
            accepted: fields.accepted.value.trim(),
            rejected: fields.rejected.value.split(/[;；]/).map((s) => s.trim()).filter(Boolean),
            note: fields.note.value.trim() || null,
            status: fields.status.value,
            origin: item?.origin || 'manual',
          };
          try {
            if (item) await api(`/api/corrections/${item.id}`, { method: 'PATCH', body });
            else await api('/api/corrections', { method: 'POST', body });
            $('#modal').close();
            toast(item ? '纠错记忆已保存' : '纠错记忆已添加');
            state.corrections.loaded = false;
            await refreshOverview();
            renderView();
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
  }

  async function renderCorrections() {
    const c = state.corrections;
    const sf = c.scopeFilter || 'current';
    const params = new URLSearchParams({ brand: state.brand, version: state.version });
    if (sf === 'all') params.set('all_scopes', 'true');
    else params.set('project', state.project);
    if (c.status && c.status !== 'any') params.set('status', c.status);
    if (c.q.trim()) params.set('q', c.q.trim());
    let items = await api(`/api/corrections?${params}`);
    if (sf === 'project') items = items.filter((it) => it.project === state.project && it.project !== '*');
    else if (sf === 'general') items = items.filter((it) => it.project === '*');
    c.items = items;
    c.loaded = true;
    // 提炼：按「语言对+源片段+认可译法」找重复组，一键并成一条（后端合并拒绝译法）
    async function consolidate() {
      const body = c.scopeFilter === 'all' ? {} : { brand: state.brand, version: state.version };
      const res = await api('/api/corrections/consolidate', { method: 'POST', body });
      toast(res.merged ? `已提炼合并 ${res.merged} 条重复纠错` : '没有发现重复条目');
      renderView();
    }
    activeActions().replaceChildren(
      el('button', { class: 'btn', 'data-distill': '1', title: '分析未归档纠错并生成规则建议；读过的自动归档', onclick: (e) => distillRules(e, false) }, 'AI 提炼'),
      el('button', { class: 'btn ghost', 'data-distill': '1', title: '连同已归档历史一起重读提炼', onclick: (e) => distillRules(e, true) }, 'AI 提炼（含归档）'),
      el('button', { class: 'btn', title: '合并源片段与译法都相同的重复纠错', onclick: consolidate }, '合并重复'),
      el('button', { class: 'btn primary', onclick: () => openCorrectionModal() }, '新增纠错'),
      el('button', { class: 'btn', title: '新增全局规则（源片段 *，启用后每次翻译注入）', onclick: () => openCorrectionModal(null, { source_span: '*', status: 'approved' }) }, '新增规则'),
    );
    async function distillRules(ev, includeArchived) {
      const btns = [...document.querySelectorAll('[data-distill]')];
      btns.forEach((b) => { b.disabled = true; });
      if (ev && ev.currentTarget) ev.currentTarget.textContent = '提炼中';
      try {
        const res = await api('/api/corrections/distill', {
          method: 'POST',
          body: {
            brand: state.brand, version: state.version, project: state.project,
            source_lang: state.translate.source, target_lang: state.translate.target,
            include_archived: !!includeArchived,
          },
        });
        toast(res.note || `已生成 ${res.rules.length} 条提案`);
        renderView();
      } catch (err) {
        toast(err.message, true);
        btns.forEach((b) => { b.disabled = false; });
        if (ev && ev.currentTarget) ev.currentTarget.textContent = includeArchived ? 'AI 提炼（含归档）' : 'AI 提炼';
      }
    }
    // 全局规则（AI 提炼、人工启用）与单次纠错分开管理：单次纠错不动全局。
    // 默认视图不含归档：提炼过的属于「历史」，只在归档区或状态筛选「已归档」时才出现。
    const visible = c.status ? c.items : c.items.filter((it) => it.status !== 'retired');
    const rules = visible.filter((it) => it.source_span === '*');
    const raws = visible.filter((it) => it.source_span !== '*');
    const activeRules = rules.filter((it) => it.status === 'approved');
    const proposals = rules.filter((it) => it.status === 'candidate');
    const archivedRaws = c.items.filter((it) => it.source_span !== '*' && it.status === 'retired');
    const freshRaws = raws.filter((it) => it.status !== 'retired');
    let purgeDays = 30;
    async function purgeArchived() {
      const cut = Date.now() - purgeDays * 86400000;
      const old = archivedRaws.filter((it) => {
        const t = Date.parse(it.updated_at || it.created_at || '');
        return Number.isFinite(t) && t < cut;
      });
      if (!old.length) { toast(`没有早于 ${purgeDays} 天的归档可删`, true); return; }
      if (!window.confirm(`删除 ${old.length} 条早于 ${purgeDays} 天的归档纠错？`)) return;
      let done = 0;
      for (const it of old) {
        try { await api(`/api/corrections/${it.id}`, { method: 'DELETE' }); done += 1; } catch (e) { /* 单条失败继续 */ }
      }
      toast(`已删除 ${done} 条归档`);
      state.corrections.loaded = false;
      renderView();
    }
    const filter = el('div', { class: 'row', style: 'align-items:flex-end' },
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '搜索'),
        el('input', {
          class: 'input', placeholder: '源片段 / 译法', value: c.q,
          oninput: (e) => { c.q = e.target.value; },
          onkeydown: (e) => { if (e.key === 'Enter') renderView(); },
        })),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '状态'),
        el('select', { class: 'input', onchange: (e) => { c.status = e.target.value; renderView(); } },
          el('option', { value: '', selected: !c.status }, '未归档（默认）'),
          el('option', { value: 'any', selected: c.status === 'any' }, '全部（含归档）'),
          Object.entries(CORR_LABEL).map(([key, label]) => el('option', { value: key, selected: c.status === key }, label)))),
      el('label', { class: 'field', style: 'flex:0 0 auto' }, el('span', { class: 'lbl' }, '范围'),
        el('select', { class: 'input', onchange: (e) => { c.scopeFilter = e.target.value; renderView(); } },
          el('option', { value: 'current', selected: sf === 'current' }, '当前范围+通用'),
          el('option', { value: 'project', selected: sf === 'project' }, '仅当前项目'),
          el('option', { value: 'general', selected: sf === 'general' }, '仅通用'),
          el('option', { value: 'all', selected: sf === 'all' }, '全部'))),
      el('div', { class: 'field', style: 'flex:0 0 auto' },
        el('button', { class: 'btn', onclick: () => { renderView(); } }, '筛选')),
    );
    const table = raws.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'data' },
      el('thead', {}, el('tr', {},
        el('th', {}, '原文/片段'), el('th', {}, '纠错后'), el('th', {}, '原译法（被否）'), el('th', {}, '语言对'), el('th', {}, '范围'),
        el('th', {}, '状态'), el('th', {}, '来源'), el('th', {}, '操作'))),
      el('tbody', {}, raws.map((item) => el('tr', {},
        el('td', { class: 'cell-source', title: item.source_span }, item.source_span),
        el('td', { class: 'cell-target', title: item.accepted }, item.accepted),
        el('td', { class: 'mono small', title: (item.rejected || []).join(' / ') }, (item.rejected || []).join(' / ') || '—'),
        el('td', { class: 'mono small' }, `${item.source_lang}→${item.target_lang}`),
        el('td', { style: 'white-space:nowrap' }, scopeBadge(item)),
        el('td', {}, el('span', { class: `tag ${item.status}` }, CORR_LABEL[item.status] || item.status)),
        el('td', { class: 'cell-note' }, item.source_ref || '—', item.note ? el('div', { class: 'small' }, item.note) : null),
        el('td', { class: 'cell-actions' },
          item.status !== 'approved' ? el('button', { class: 'btn sm primary', onclick: () => reviewItem('corrections', item.id, 'approved') }, '启用') : null,
          item.status === 'approved' ? el('button', { class: 'btn sm ghost', onclick: () => reviewItem('corrections', item.id, 'retired') }, '停用') : null,
          el('button', { class: 'btn sm ghost', onclick: () => openCorrectionModal(item) }, '编辑'),
          el('button', { class: 'btn sm ghost', onclick: () => deleteItem('corrections', item.id) }, '删除'),
        )
      )))
    )) : emptyBlock('还没有纠错记忆', '点右上角“新增纠错”，或在翻译页对译文点“这译法不对”。');
    const groups = new Map();
    raws.forEach((it) => {
      const key = `${it.source_lang}→${it.target_lang}|${it.source_span}|${it.accepted}`;
      groups.set(key, (groups.get(key) || 0) + 1);
    });
    const dupGroups = [...groups.values()].filter((n) => n > 1).length;
    const approved = raws.filter((it) => it.status === 'approved').length;
    const pending = raws.filter((it) => it.status === 'candidate').length;
    const digest = el('section', { class: 'card corr-digest' },
      el('div', { class: 'digest-stats' },
        el('span', { class: 'digest-num' }, `未归档纠错 ${freshRaws.length} 条`),
        el('span', { class: 'tag approved' }, `已启用 ${approved}`),
        el('span', { class: 'tag candidate' }, `待提炼 ${pending}`),
        activeRules.length ? el('span', { class: 'tag approved' }, `生效规则 ${activeRules.length}`) : null,
        proposals.length ? el('span', { class: 'tag candidate' }, `AI 提案待确认 ${proposals.length}`) : null,
        archivedRaws.length ? el('span', { class: 'tag retired' }, `已归档 ${archivedRaws.length}`) : null,
        dupGroups
          ? el('span', { class: 'tag candidate' }, `重复 ${dupGroups} 组`)
          : el('span', { class: 'small muted' }, '无重复'),
        el('span', { class: 'small muted', style: 'margin-left:auto' }, '待提炼纠错不注入；AI 提炼经确认后全局生效；读过的自动归档。')),
      rules.length ? el('div', { class: 'digest-rules' },
        activeRules.length ? el('div', {},
          el('p', { class: 'digest-rules-title' }, '生效规则（每次翻译都注入）'),
          el('ul', { class: 'digest-feed' }, activeRules.map((it) => el('li', {},
            el('span', { class: 'digest-good' }, it.accepted),
            el('span', { class: 'digest-meta' }, it.note || ''),
            el('button', { class: 'btn sm ghost', onclick: () => openCorrectionModal(it) }, '编辑'),
            el('button', { class: 'btn sm ghost', onclick: () => reviewItem('corrections', it.id, 'retired') }, '停用'),
            el('button', { class: 'btn sm ghost', onclick: () => deleteItem('corrections', it.id) }, '删除'))))) : null,
        proposals.length ? el('div', {},
          el('p', { class: 'digest-rules-title' }, 'AI 提炼建议（点「启用」才进入全局，忽略即作废）'),
          el('ul', { class: 'digest-feed' }, proposals.map((it) => el('li', {},
            el('span', {}, it.accepted),
            el('span', { class: 'digest-meta' }, it.note || ''),
            el('button', { class: 'btn sm ghost', onclick: () => openCorrectionModal(it) }, '编辑'),
            el('button', { class: 'btn sm primary', onclick: () => reviewItem('corrections', it.id, 'approved') }, '启用'),
            el('button', { class: 'btn sm ghost', onclick: () => reviewItem('corrections', it.id, 'retired') }, '忽略'),
            el('button', { class: 'btn sm ghost', onclick: () => deleteItem('corrections', it.id) }, '删除'))))) : null) : null,
      el('details', { class: 'digest-archived' },
        el('summary', {}, archivedRaws.length
          ? `历史归档 ${archivedRaws.length} 条（已提炼的历史纠错，不重复喂 AI）`
          : '历史归档（暂无）：AI 提炼读过的纠错会自动归档'),
        archivedRaws.length ? el('div', { class: 'row', style: 'margin:10px 0 6px;align-items:flex-end;gap:8px' },
          el('label', { class: 'field', style: 'flex:0 0 auto' }, el('span', { class: 'lbl' }, '清理范围'),
            el('select', { class: 'input pref-ctl', onchange: (e) => { purgeDays = Number(e.target.value); } },
              [7, 30, 90, 180].map((d) => el('option', { value: String(d), selected: d === 30 }, `早于 ${d} 天`)))),
          el('button', { class: 'btn sm', onclick: purgeArchived }, '批量删除更早归档')) : null,
        archivedRaws.length ? el('ul', { class: 'digest-feed' }, archivedRaws.slice(0, 200).map((it) => el('li', {},
          el('span', { class: 'digest-src' }, `「${(it.source_span || '').slice(0, 48)}」`),
          el('span', { class: 'digest-good' }, `→ ${(it.accepted || '').slice(0, 64)}`),
          el('span', { class: 'digest-meta' }, `${(it.updated_at || it.created_at || '').slice(0, 10)} · ${(it.note || '').slice(0, 40)}`),
          el('button', { class: 'btn sm ghost', onclick: () => deleteItem('corrections', it.id) }, '删除')))) : null),
      freshRaws.length ? el('div', {},
        el('p', { class: 'digest-rules-title' }, '新增纠错（未提炼，等待 AI 归纳）'),
        el('ul', { class: 'digest-feed' }, freshRaws.slice(0, 6).map((it) => el('li', {},
          el('span', { class: 'digest-src' }, `「${it.source_span}」`),
          (it.rejected || []).length ? el('span', { class: 'digest-bad' }, `别译作 ${(it.rejected || []).join('、')}`) : null,
          el('span', { class: 'digest-good' }, `→ 译作「${it.accepted}」`),
          el('span', { class: 'digest-meta' }, `${it.source_lang}→${it.target_lang} · ${CORR_LABEL[it.status] || it.status}${it.source_ref ? ` · ${it.source_ref}` : ''}`))))) : null);
    activeView().replaceChildren(
      digest,
      el('section', { class: 'card' }, filter),
      el('section', { class: 'card card-flush' }, table),
    );
  }

  // ================================================================= personas
  function personaForm(item = null) {
    const fields = {
      name: el('input', { class: 'input', value: item?.name || '' }),
      brand: el('input', { class: 'input', value: item?.brand || state.brand, placeholder: '*' }),
      version: el('input', { class: 'input', value: item?.version || state.version, placeholder: '*' }),
      project: el('input', { class: 'input', value: item?.project || '*', placeholder: '*' }),
      lang_pair: el('input', { class: 'input', value: item?.lang_pair || '*', placeholder: 'zh-en 或 *' }),
      tone: el('select', { class: 'input' },
        REGISTERS.map(([key, label]) => el('option', { value: key, selected: (item?.tone || 'formal') === key }, label))),
      system_prompt: el('textarea', { class: 'input', rows: 12 }, item?.system_prompt || ''),
      examples: el('textarea', {
        class: 'input', rows: 6,
        placeholder: '每行一组：原文 => 译文',
      }, (item?.examples || []).map((ex) => `${ex.source} => ${ex.target}`).join('\n')),
    };
    const form = el('div', { class: 'stack' },
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '名称'), fields.name),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '语域'), fields.tone),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '品牌（* 为通用）'), fields.brand),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '版本（* 为通用）'), fields.version),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '项目（* 为通用）'), fields.project),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '语言对（* 为通用）'), fields.lang_pair),
      ),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '系统提示词'), fields.system_prompt),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '风格示例（每行“原文 => 译文”）'), fields.examples),
    );
    return { form, fields };
  }

  function openPersonaModal(item = null) {
    const { form, fields } = personaForm(item);
    openModal({
      size: 'wide',
      title: item ? '编辑人设' : '新建人设',
      body: form,
      actions: [{
        label: '保存', class: 'primary',
        onClick: async () => {
          if (!fields.name.value.trim() || !fields.system_prompt.value.trim()) {
            toast('名称和系统提示词必填', true); return;
          }
          const examples = fields.examples.value.split('\n').map((line) => {
            const index = line.indexOf('=>');
            if (index === -1) return null;
            const source = line.slice(0, index).trim();
            const target = line.slice(index + 2).trim();
            return source && target ? { source, target } : null;
          }).filter(Boolean);
          const body = {
            id: item?.id || null,
            name: fields.name.value.trim(),
            brand: fields.brand.value.trim() || '*',
            version: fields.version.value.trim() || '*',
            project: fields.project.value.trim() || '*',
            lang_pair: fields.lang_pair.value.trim() || '*',
            tone: fields.tone.value,
            system_prompt: fields.system_prompt.value.trim(),
            examples,
          };
          try {
            await api('/api/personas', { method: 'POST', body });
            $('#modal').close();
            toast('人设已保存');
            await refreshPersonas();
            renderView();
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
  }

  async function renderPersonas() {
    await refreshPersonas();
    activeActions().replaceChildren(
      el('button', { class: 'btn primary', onclick: () => openPersonaModal() }, '新建人设'),
      el('button', {
        class: 'btn', title: '从历史对话与已启用纠错中提炼一个可编辑人设',
        onclick: (event) => distillPersona(event.target),
      }, '从历史提炼人设'),
    );
    const grid = el('div', { class: 'persona-grid' });
    for (const persona of state.personas) {
      const active = state.translate.persona === persona.id;
      const fromPlugin = persona.origin.startsWith('plugin:');
      // 内置与插件人设都可以编辑：内置是本地数据；插件人设的修改会存为本地覆盖，
      // 删除覆盖后又恢复插件原始人设。只有非内置、非插件的人设可以删除。
      const editable = true;
      const deletable = !persona.readonly && !fromPlugin;
      grid.append(el('article', { class: `persona-card${active ? ' active' : ''}` },
        el('div', { style: 'display:flex;align-items:center;justify-content:space-between;gap:8px' },
          el('h3', { class: 'persona-name' }, persona.name),
          active ? el('span', { class: 'tag approved' }, '翻译页使用中') : null),
        el('div', { class: 'persona-meta' },
          el('span', { class: 'tag neutral' }, persona.brand === '*' && persona.version === '*' ? '通用' : `${persona.brand} · ${persona.version}`),
          persona.project && persona.project !== '*' ? el('span', { class: 'tag neutral' }, `项目 ${persona.project}`) : null,
          el('span', { class: 'tag neutral' }, persona.lang_pair === '*' ? '所有语言对' : persona.lang_pair),
          el('span', { class: 'tag neutral' }, REGISTERS.find(([k]) => k === persona.tone)?.[1] || persona.tone),
          persona.origin.startsWith('plugin:') ? el('span', {
            class: persona.plugin_enabled === false ? 'tag retired' : 'tag candidate',
          }, persona.plugin_enabled === false ? '插件·未启用' : '插件') : null,
          persona.readonly ? el('span', { class: 'tag retired' }, '内置') : null,
        ),
        el('p', { class: 'persona-prompt' }, persona.system_prompt),
        el('div', { class: 'persona-actions' },
          el('button', {
            class: 'btn sm', onclick: () => { state.translate.persona = persona.id; toast(`翻译页将使用「${persona.name}」`); renderView(); },
          }, '设为默认'),
          el('button', {
            class: 'btn sm ghost', onclick: () => openPersonaModal({
              ...persona, id: '', name: `${persona.name} 副本`,
            }),
          }, '复制'),
          editable ? el('button', { class: 'btn sm ghost', onclick: () => openPersonaModal(persona) }, '编辑') : null,
          deletable ? el('button', {
            class: 'btn sm ghost',
            onclick: async () => {
              if (!window.confirm(`删除人设「${persona.name}」？`)) return;
              try {
                await api(`/api/personas/${persona.id}`, { method: 'DELETE' });
                toast('已删除');
                await refreshPersonas();
                renderView();
              } catch (error) { toast(error.message, true); }
            },
          }, '删除') : null,
        )
      ));
    }
    activeView().replaceChildren(grid);
  }

  // ================================================================== polish
  // 内置场景 key：可编辑、不可删除；默认场景也不可删除。
  const POLISH_BUILTIN_KEYS = new Set([
    'email', 'work_chat', 'private_chat', 'group_chat', 'announcement',
    'ticket_reply', 'escalation', 'incident_notice', 'meeting_notes', 'release_note',
    'faq', 'guide', 'quick_reply', 'formal_letter', 'training',
  ]);

  async function savePolishConfig(styles, defaultStyle) {
    await api('/api/settings', { method: 'PUT', body: { polish: { default_style: defaultStyle, styles } } });
    state.polishStyles = null;  // 翻译页「润色场景」下拉立即重新加载
    state.settings = null;
  }

  function uniquePolishKey(key, styles) {
    let candidate = `${key}_copy`;
    let i = 2;
    while (styles.some((st) => st.key === candidate)) candidate = `${key}_copy${i++}`;
    return candidate;
  }

  function openPolishModal(style, allStyles, defaultStyle, isNew) {
    const keyInput = el('input', {
      class: 'input', value: style?.key || '', spellcheck: 'false',
      placeholder: 'id（小写字母开头，可用数字 / 下划线，如 sms_reply）', disabled: !isNew,
    });
    const labelInput = el('input', { class: 'input', value: style?.label || '', placeholder: '中文名，如：短信回复' });
    const instructionInput = el('textarea', {
      class: 'input', rows: 6,
      placeholder: '场景要求建议用英文写，例如：This is an SMS reply: one short sentence, answer first, no greeting; keep numbers and codes exact.',
    }, style?.instruction || '');
    openModal({
      size: 'wide',
      title: isNew ? '新建润色场景' : `编辑场景 · ${style?.label || style?.key}`,
      body: el('div', { class: 'stack' },
        el('div', { class: 'row' },
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, 'id（key）'), keyInput),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '名称（label）'), labelInput)),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '场景要求（instruction，喂给模型）'), instructionInput),
        el('p', { class: 'small muted', style: 'margin:0' },
          'id 用小写字母、数字或下划线；编号、错误码、菜单路径默认原样保留。')),
      actions: [{
        label: '保存', class: 'primary',
        onClick: async () => {
          const key = keyInput.value.trim();
          if (!/^[a-z][a-z0-9_]*$/.test(key)) { toast('id 需小写字母开头，只含小写字母、数字、下划线', true); return; }
          if (isNew && allStyles.some((st) => st.key === key)) { toast(`id「${key}」已存在`, true); return; }
          const entry = { key, label: labelInput.value.trim() || key, instruction: instructionInput.value.trim() };
          const styles = isNew ? [...allStyles, entry] : allStyles.map((st) => (st.key === style.key ? entry : st));
          const def = styles.some((st) => st.key === defaultStyle) ? defaultStyle : ((styles[0] || {}).key || '');
          try {
            await savePolishConfig(styles, def);
            $('#modal').close();
            toast(isNew ? `已新建场景「${entry.label}」，翻译页即可选用` : '场景已保存');
            renderView();
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
    if (isNew) setTimeout(() => keyInput.focus(), 50);
  }

  async function renderPolish() {
    const payload = await api('/api/settings');
    state.settings = payload;
    const polishCfg = payload.config.polish || { default_style: 'email', styles: [] };
    const styles = polishCfg.styles || [];
    const defaultStyle = styles.some((st) => st.key === polishCfg.default_style)
      ? polishCfg.default_style : ((styles[0] || {}).key || '');
    activeActions().replaceChildren(
      el('button', { class: 'btn primary', onclick: () => openPolishModal(null, styles, defaultStyle, true) }, '＋ 新建场景'));
    const grid = el('div', { class: 'persona-grid' });
    for (const st of styles) {
      const builtin = POLISH_BUILTIN_KEYS.has(st.key);
      const isDefault = st.key === defaultStyle;
      grid.append(el('article', { class: `persona-card${isDefault ? ' active' : ''}` },
        el('div', { style: 'display:flex;align-items:center;justify-content:space-between;gap:8px' },
          el('h3', { class: 'persona-name' }, st.label || st.key),
          isDefault ? el('span', { class: 'tag approved' }, '默认场景') : null),
        el('div', { class: 'persona-meta' },
          el('span', { class: 'tag neutral mono' }, st.key),
          builtin ? el('span', { class: 'tag retired' }, '内置') : null),
        el('p', { class: 'persona-prompt' }, st.instruction || '（没有填写场景要求）'),
        el('div', { class: 'persona-actions' },
          el('button', { class: 'btn sm', onclick: () => openPolishModal(st, styles, defaultStyle, false) }, '编辑'),
          el('button', {
            class: 'btn sm ghost',
            onclick: () => openPolishModal(
              { ...st, key: uniquePolishKey(st.key, styles), label: `${st.label || st.key} 副本` },
              styles, defaultStyle, true),
          }, '复制'),
          !isDefault && !builtin ? el('button', {
            class: 'btn sm ghost',
            onclick: async () => {
              if (!window.confirm(`删除场景「${st.label || st.key}」？`)) return;
              try {
                await savePolishConfig(styles.filter((x) => x.key !== st.key), defaultStyle);
                toast('场景已删除');
                renderView();
              } catch (error) { toast(error.message, true); }
            },
          }, '删除') : null,
          !isDefault ? el('button', {
            class: 'btn sm ghost', title: '翻译页未选场景时使用它',
            onclick: async () => {
              try {
                await savePolishConfig(styles, st.key);
                toast(`已将「${st.label || st.key}」设为默认场景`);
                renderView();
              } catch (error) { toast(error.message, true); }
            },
          }, '设为默认') : null),
        (isDefault || !builtin) ? null : el('p', { class: 'small muted', style: 'margin:0' }, '内置场景可编辑、不可删除；默认场景也不可删除。')));
    }
    activeView().replaceChildren(styles.length
      ? grid
      : el('section', { class: 'card' }, emptyBlock('还没有润色场景', '点右上角「＋ 新建场景」新建一个。')));
  }

  // ================================================================== plugins
  async function renderPlugins() {
    await refreshPlugins();
    const root = state.plugins.plugin_root;
    const installed = state.plugins.plugins;
    let market = [];
    try { market = (await api('/api/marketplace')).plugins || []; } catch (_) { /* market optional */ }

    activeActions().replaceChildren(
      el('button', { class: 'btn', onclick: () => openPluginEditor(null) }, '＋ 新建插件'),
      el('button', {
        class: 'btn', onclick: async () => {
          try { await api('/api/plugins/reload', { method: 'POST' }); await refreshPlugins(); renderView(); toast('已重新扫描插件目录'); }
          catch (error) { toast(error.message, true); }
        },
      }, '重新扫描')
    );

    // ---- installed plugins ----
    const list = el('div', { class: 'plugin-list' });
    for (const plugin of installed) {
      const broken = !!plugin.error;
      list.append(el('article', { class: `plugin-card${plugin.enabled ? '' : ' off'}${broken ? ' broken' : ''}` },
        el('div', { class: 'plugin-head' },
          el('h3', { class: 'plugin-name' }, plugin.name),
          broken ? el('span', { class: 'tag degraded' }, '加载失败')
            : el('button', {
                type: 'button', class: 'switch', role: 'switch',
                'aria-checked': plugin.enabled ? 'true' : 'false',
                'aria-label': `${plugin.enabled ? '停用' : '启用'} ${plugin.name}`,
                onclick: async () => {
                  try {
                    await api(`/api/plugins/${encodeURIComponent(plugin.id)}/toggle`, { method: 'POST', body: { enabled: !plugin.enabled } });
                    await refreshPlugins(); renderView();
                    toast(plugin.enabled ? '已停用插件' : '已启用插件');
                  } catch (error) { toast(error.message, true); }
                },
              })
        ),
        el('p', { class: 'plugin-desc' }, plugin.description || '（没有描述）'),
        broken ? el('p', { class: 'plugin-error' }, plugin.error) : el('div', { class: 'plugin-meta' },
          `id: ${plugin.id} · v${plugin.version}`,
          plugin.countries?.length ? ` · ${plugin.countries.join('/')}` : '',
          ` · 术语 ${plugin.term_count} · 人设 ${plugin.persona_count}`
        ),
        el('div', { class: 'plugin-meta' },
          `语言对：${(plugin.source_langs || ['*']).join(',')} → ${(plugin.target_langs || ['*']).join(',')}`,
          broken ? null : el('span', { class: 'tag neutral', style: 'margin-left:6px' },
            plugin.target_langs?.includes('*') ? '所有目标语言生效' : `仅目标语言 ${plugin.target_langs?.join('/')} 时生效`)),
        plugin.prompt ? el('p', { class: 'small muted', style: 'margin:0' }, plugin.prompt) : null,
        el('div', { class: 'plugin-foot' },
          el('button', { class: 'btn sm', onclick: () => openPluginDetail(plugin.id) }, '查看 / 编辑'),
          el('button', {
            class: 'btn sm ghost', onclick: async () => {
              if (!window.confirm(`卸载插件「${plugin.name}」？这会删除它的文件夹。`)) return;
              try { await api(`/api/plugins/${encodeURIComponent(plugin.id)}`, { method: 'DELETE' }); await refreshPlugins(); renderView(); toast('插件已卸载'); }
              catch (error) { toast(error.message, true); }
            },
          }, '卸载')
        )
      ));
    }
    if (!list.children.length) {
      list.append(el('div', { class: 'empty' }, el('strong', {}, '还没有安装插件'), '从下方插件市场一键安装，或点右上角新建。'));
    }

    // ---- marketplace ----
    const marketList = el('div', { class: 'plugin-list' });
    for (const item of market) {
      marketList.append(el('article', { class: 'plugin-card' },
        el('div', { class: 'plugin-head' },
          el('h3', { class: 'plugin-name' }, item.name),
          item.installed ? el('span', { class: 'tag approved' }, '已安装')
            : el('button', {
                class: 'btn sm primary', onclick: async () => {
                  try { await api(`/api/marketplace/install/${encodeURIComponent(item.id)}`, { method: 'POST' }); await refreshPlugins(); renderView(); toast(`已安装「${item.name}」`); }
                  catch (error) { toast(error.message, true); }
                },
              }, '安装')
        ),
        el('p', { class: 'plugin-desc' }, item.description || ''),
        el('div', { class: 'plugin-meta' },
          `id: ${item.id} · v${item.version}`, item.countries?.length ? ` · ${item.countries.join('/')}` : '',
          ` · 术语 ${item.term_count || 0} · 人设 ${item.persona_count || 0}`),
        el('div', { class: 'plugin-meta' }, `语言对：${(item.source_langs || ['*']).join(',')} → ${(item.target_langs || ['*']).join(',')}`),
        el('div', { class: 'plugin-foot' },
          el('button', { class: 'btn sm ghost', onclick: () => openMarketPreview(item) }, '查看详情')
        )
      ));
    }
    if (!marketList.children.length) {
      marketList.append(el('div', { class: 'empty' }, '插件市场暂时不可用。'));
    }

    const guide = el('details', { class: 'prompt' },
      el('summary', {}, '怎么制作插件？（三种方式，不用写代码）'),
      el('div', { class: 'stack', style: 'margin-top:10px' },
        el('p', { class: 'small', style: 'margin:0' },
          '① 点「＋ 新建插件」：填写名称、语言范围、术语与人设，保存即启用。'),
        el('p', { class: 'small', style: 'margin:0' },
          `② 或把插件文件夹放入 ${root}/（含 plugin.json，可选 hooks.py），点「重新扫描」识别。`),
        el('pre', {}, '{\n  \"id\": \"my-pack\",\n  \"name\": \"我的术语包\",\n  \"version\": \"0.1.0\",\n  \"description\": \"财务模块海外运维术语\",\n  \"brands\": [\"kingdee_cloud_star\"],\n  \"versions\": [\"v8\"],\n  \"source_langs\": [\"zh\"],\n  \"target_langs\": [\"en\"],\n  \"prompt\": \"补充给模型的领域说明（可选）\",\n  \"terms\": [\n    { \"source_term\": \"成本中心\", \"target_term\": \"Cost Center\", \"domain\": \"财务\" }\n  ],\n  \"personas\": [\n    { \"name\": \"海外运维顾问\", \"lang_pair\": \"zh-en\", \"system_prompt\": \"Write short, polite support replies.\" }\n  ]\n}'),
        el('p', { class: 'small', style: 'margin:0' },
          '③ 或在下方插件市场一键安装官方术语包。'),
      ));
    activeView().replaceChildren(
      el('section', { class: 'card' },
        el('div', { class: 'card-head' },
          el('div', {}, el('h2', { class: 'card-title' }, '我的插件'),
            el('p', { class: 'card-sub' }, `扫描目录：${root}。点「查看 / 编辑」可修改术语、人设和提示词，改完即时生效。`))),
        guide,
        list
      ),
      el('section', { class: 'card' },
        el('div', { class: 'card-head' },
          el('div', {}, el('h2', { class: 'card-title' }, '插件市场'),
            el('p', { class: 'card-sub' }, '一键安装国家/行业术语包；也可以点右上角「新建插件」完全自己定义。'))),
        marketList
      )
    );
  }

  function marketPreviewBody(item) {
    const body = el('div', { class: 'stack' },
      el('p', { class: 'muted small', style: 'margin:0' }, item.description || ''),
      el('div', { class: 'kv' },
        el('dt', {}, 'id'), el('dd', { class: 'mono' }, item.id),
        el('dt', {}, '国家/地区'), el('dd', {}, (item.countries || []).join('、') || '通用'),
        el('dt', {}, '语言对'), el('dd', {}, `${(item.source_langs || ['*']).join(',')} → ${(item.target_langs || ['*']).join(',')}`),
        el('dt', {}, '品牌/版本'), el('dd', {}, `${(item.brands || ['*']).join(',')} · ${(item.versions || ['*']).join(',')}`),
      ),
      item.prompt ? el('div', {}, el('strong', { class: 'small' }, '提示词补充'), el('p', { class: 'small muted', style: 'margin:4px 0 0' }, item.prompt)) : null,
      el('div', {}, el('strong', { class: 'small' }, `术语（${(item.terms || []).length}）`),
        (item.terms || []).length ? el('div', { class: 'hits', style: 'margin-top:6px' },
          item.terms.map((t) => el('span', { class: 'hit' }, t.source_term, el('span', { class: 'arrow' }, '→'), el('span', { class: 'to' }, t.target_term))))
          : el('p', { class: 'small muted' }, '无'))
    );
    return body;
  }

  function openMarketPreview(item) {
    openModal({
      title: item.name,
      body: marketPreviewBody(item),
      actions: [item.installed ? null : {
        label: '安装此插件', class: 'primary',
        onClick: async () => {
          try {
            await api(`/api/marketplace/install/${encodeURIComponent(item.id)}`, { method: 'POST' });
            $('#modal').close(); await refreshPlugins(); renderView(); toast(`已安装「${item.name}」，可点“查看 / 编辑”继续修改`);
          } catch (error) { toast(error.message, true); }
        },
      }].filter(Boolean),
    });
  }

  async function openPluginDetail(pluginId) {
    let detail;
    try { detail = await api(`/api/plugins/${encodeURIComponent(pluginId)}/detail`); }
    catch (error) { toast(error.message, true); return; }
    openPluginEditor(detail);
  }

  async function openPluginEditor(detail) {
    const isNew = !detail;
    const d = detail || {
      id: '', name: '', version: '0.1.0', description: '', countries: [],
      brands: ['*'], versions: ['*'], source_langs: ['zh'], target_langs: ['en'],
      prompt: '', terms: [], personas: [], persona_refs: [],
    };
    let localPersonas = [];
    try {
      localPersonas = (await api('/api/personas')).filter((p) => !(p.origin || '').startsWith('plugin:'));
    } catch (_) { /* picker degrades to empty */ }
    const fields = {
      id: el('input', { class: 'input', value: d.id || '', placeholder: 'my-erp-pack', disabled: !isNew }),
      name: el('input', { class: 'input', value: d.name || '' }),
      version: el('input', { class: 'input', value: d.version || '0.1.0' }),
      description: el('input', { class: 'input', value: d.description || '' }),
      countries: el('input', { class: 'input', value: (d.countries || []).join(', '), placeholder: 'US, GB, DE' }),
      brands: el('input', { class: 'input', value: (d.brands || ['*']).join(', ') }),
      versions: el('input', { class: 'input', value: (d.versions || ['*']).join(', ') }),
      source_langs: el('input', { class: 'input', value: (d.source_langs || ['zh']).join(', ') }),
      target_langs: el('input', { class: 'input', value: (d.target_langs || ['en']).join(', ') }),
      prompt: el('textarea', { class: 'input', rows: 3 }, d.prompt || ''),
    };
    // terms editor: one per line "源术语 => 目标术语 [| 域] [| 别名]" using a textarea
    const termsText = el('textarea', { class: 'input', rows: 7,
      placeholder: '成本中心 => Cost Center | 财务\n凭证 => Voucher | 财务 | Receipt,Voucher',
    }, (d.terms || []).map((t) => {
      let line = `${t.source_term} => ${t.target_term}`;
      if (t.domain) line += ` | ${t.domain}`;
      if ((t.aliases || []).length) line += ` | ${t.aliases.join(',')}`;
      return line;
    }).join('\n'));
    const personasText = el('textarea', { class: 'input', rows: 5,
      placeholder: '每行一个人设：名称 | zh-en | 这里是系统提示词',
    }, (d.personas || []).map((p) => `${p.name} | ${p.lang_pair} | ${p.system_prompt}`).join('\n'));

    // Reference already-maintained personas: the plugin bundles them, but the
    // personas themselves stay editable in the persona library.
    const bannedText = el('textarea', { class: 'input', rows: 4,
      placeholder: '每行一个禁词：词 | 国家（* 为所有地区）| 说明\n例如：guys | * | 客户沟通避免过度口语',
    }, (d.banned || []).map((b) => `${b.word} | ${b.country || '*'} | ${b.note || ''}`).join('\n'));

    const refs = new Set((d.persona_refs || []).map(String));
    const personaChecks = localPersonas.map((p) => el('label',
      { style: 'display:flex;gap:8px;align-items:center;padding:3px 0' },
      el('input', { type: 'checkbox', checked: refs.has(p.id), 'data-pid': p.id }),
      el('span', {}, p.name),
      el('span', { class: 'small muted' },
        `${p.lang_pair === '*' ? '通用' : p.lang_pair}${p.readonly ? ' · 内置' : ''}`)));
    const personaPicker = el('div',
      { style: 'border:1px solid var(--line);border-radius:6px;padding:8px 10px;max-height:190px;overflow-y:auto' },
      personaChecks.length ? personaChecks : el('span', { class: 'small muted' }, '人设库里还没有本地人设；先到「人设」页新建，再回来勾选。'));

    const split = (v) => String(v || '').split(/[,，]/).map((x) => x.trim()).filter(Boolean);
    const body = el('div', { class: 'stack' },
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '插件 id'), fields.id),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '名称'), fields.name),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '版本'), fields.version),
      ),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '描述'), fields.description),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '国家/地区'), fields.countries),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '品牌'), fields.brands),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '版本'), fields.versions),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '源语言'), fields.source_langs),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '目标语言'), fields.target_langs),
      ),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '提示词补充（追加到系统提示词）'), fields.prompt),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '术语（每行一条：源 => 目标 | 域 | 别名）'), termsText),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '引用已维护的人设（随插件打包）'), personaPicker),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '插件自带人设（每行：名称 | 语言对 | 系统提示词）'), personasText),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, '地区禁词（每行：词 | 国家 | 说明）'), bannedText),
      el('p', { class: 'small muted', style: 'margin:0' }, '保存后立即生效，不需要重启。'),
    );
    openModal({
      size: 'wide',
      title: isNew ? '新建插件' : `编辑插件 · ${d.name}`,
      body,
      actions: [{
        label: isNew ? '创建插件' : '保存修改', class: 'primary',
        onClick: async () => {
          const id = (fields.id.value || '').trim();
          if (!id || !fields.name.value.trim()) { toast('插件 id 和名称必填', true); return; }
          const sourceLangs = split(fields.source_langs.value);
          const targetLangs = split(fields.target_langs.value);
          const terms = termsText.value.split('\n').map((line) => {
            const parts = line.split('|').map((x) => x.trim());
            const pair = parts[0] || '';
            const idx = pair.indexOf('=>');
            if (idx === -1) return null;
            const source_term = pair.slice(0, idx).trim();
            const target_term = pair.slice(idx + 2).trim();
            if (!source_term || !target_term) return null;
            return {
              source_term, target_term,
              source_lang: sourceLangs[0] || 'zh', target_lang: targetLangs[0] || 'en',
              domain: parts[1] || null,
              aliases: parts[2] ? split(parts[2]) : [],
            };
          }).filter(Boolean);
          const personas = personasText.value.split('\n').map((line) => {
            const parts = line.split('|').map((x) => x.trim());
            if (parts.length < 3 || !parts[0] || !parts[2]) return null;
            return { name: parts[0], lang_pair: parts[1] || '*', register: 'formal', system_prompt: parts.slice(2).join('|').trim() };
          }).filter(Boolean);
          const personaRefs = Array.from(personaPicker.querySelectorAll('input[type=checkbox]'))
            .filter((box) => box.checked)
            .map((box) => box.getAttribute('data-pid'));
          const banned = bannedText.value.split('\n').map((line) => {
            const parts = line.split('|').map((x) => x.trim());
            if (!parts[0]) return null;
            return { word: parts[0], country: (parts[1] || '*').toUpperCase(), note: parts[2] || '' };
          }).filter(Boolean);
          const payload = {
            id,
            persona_refs: personaRefs,
            banned,
            name: fields.name.value.trim(),
            version: fields.version.value.trim() || '0.1.0',
            description: fields.description.value.trim(),
            countries: split(fields.countries.value),
            brands: split(fields.brands.value) || ['*'],
            versions: split(fields.versions.value) || ['*'],
            source_langs: sourceLangs,
            target_langs: targetLangs,
            prompt: fields.prompt.value.trim(),
            terms, personas,
          };
          try {
            if (isNew) await api('/api/plugins/create', { method: 'POST', body: payload });
            else await api(`/api/plugins/${encodeURIComponent(d.id)}`, { method: 'PUT', body: payload });
            $('#modal').close(); await refreshPlugins(); renderView();
            toast(isNew ? '插件已创建' : '插件已保存，修改即时生效');
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
    if (isNew) setTimeout(() => fields.id.focus(), 60);
  }

  // ================================================================= settings
  function buildModelsCard() {
    const card = el('section', { class: 'card', id: 'models-card' });
    async function reload() {
      let payload;
      try { payload = await api('/api/models'); }
      catch (error) { card.replaceChildren(el('p', { class: 'muted' }, error.message)); return; }
      const models = payload.models || [];
      const active = payload.active_model || '';
      const rows = models.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'data' },
        el('thead', {}, el('tr', {}, el('th', {}, '名称'), el('th', {}, '模型'), el('th', {}, 'Base URL'), el('th', {}, '类型'), el('th', {}, '适用范围'), el('th', {}, '状态'), el('th', {}, '操作'))),
        el('tbody', {}, models.map((m) => el('tr', {},
          el('td', {}, m.name || m.model),
          el('td', { class: 'mono small' }, m.model),
          el('td', { class: 'cell-note' }, m.base_url),
          el('td', {}, el('span', { class: 'tag neutral' }, m.kind === 'cloud' ? '云端' : '本地')),
          el('td', { class: 'small' }, modelScopeText(m)),
          el('td', {}, m.id === active ? el('span', { class: 'tag approved' }, '当前使用') : el('span', { class: 'tag retired' }, '未选用')),
          el('td', { class: 'cell-actions' },
            m.id === active
              ? el('button', { class: 'btn sm ghost', onclick: async () => {
                  try { await api('/api/models/deactivate', { method: 'POST' }); await reload(); await refreshOverview(); toast('已取消手选模型，恢复自动路由'); }
                  catch (error) { toast(error.message, true); }
                } }, '取消选用')
              : el('button', { class: 'btn sm primary', onclick: async () => {
                  try { await api(`/api/models/${encodeURIComponent(m.id)}/activate`, { method: 'POST' }); await reload(); await refreshOverview(); toast(`已切换到 ${m.name || m.model}`); }
                  catch (error) { toast(error.message, true); }
                } }, '设为当前'),
            el('button', { class: 'btn sm ghost', onclick: () => openModelEditor(m, reload) }, '编辑'),
            el('button', { class: 'btn sm ghost', onclick: async () => {
              toast('正在测试连接');
              try { const r = await api(`/api/models/${encodeURIComponent(m.id)}/test`, { method: 'POST' }); toast(r.message); }
              catch (error) { toast(error.message, true); }
            } }, '测试'),
            el('button', { class: 'btn sm ghost', onclick: async () => {
              if (!window.confirm(`删除模型「${m.name || m.model}」？`)) return;
              try { await api(`/api/models/${encodeURIComponent(m.id)}`, { method: 'DELETE' }); await reload(); await refreshOverview(); toast('模型已删除'); }
              catch (error) { toast(error.message, true); }
            } }, '删除')
          )
        )))
      )) : el('div', { class: 'empty' }, el('strong', {}, '还没有添加模型'), '点击下方按钮添加第一个模型，之后可在翻译页随时切换。');
      card.replaceChildren(
        el('div', { class: 'card-head' },
          el('div', {}, el('h2', { class: 'card-title' }, '我的模型'),
            el('p', { class: 'card-sub' }, '保存多个模型（本地/云端），在翻译页顶部切换。')),
          el('button', { class: 'btn primary sm', onclick: () => openModelEditor(null, reload) }, '＋ 添加模型')),
        rows
      );
    }
    reload();
    return card;
  }

  function openModelEditor(model, afterSave) {
    const isNew = !model;
    const m = model || { name: '', base_url: 'http://localhost:11434/v1', model: '', api_key: '', kind: 'local' };
    const fields = {
      name: el('input', { class: 'input', value: m.name || '', placeholder: '如：本机 Qwen / DeepSeek 云端' }),
      base_url: el('input', { class: 'input', value: m.base_url || '', placeholder: 'http://localhost:11434/v1' }),
      model: el('input', { class: 'input', value: m.model || '', placeholder: 'qwen2.5:14b / deepseek-chat' }),
      api_key: el('input', { class: 'input', type: 'password', value: m.api_key || '', placeholder: '本地可留空；云端填 API Key', autocomplete: 'off' }),
      kind: el('select', { class: 'input' },
        el('option', { value: 'local', selected: (m.kind || 'local') === 'local' }, '本地（Ollama / llama.cpp / vLLM）'),
        el('option', { value: 'cloud', selected: m.kind === 'cloud' }, '云端（DeepSeek / OpenAI 兼容）')),
      timeout: el('input', { class: 'input', type: 'number', min: '5', step: '1', value: m.timeout ?? 120 }),
      temperature: el('input', { class: 'input', type: 'number', min: '0', max: '2', step: '0.1', value: m.temperature ?? 0.2 }),
      lang_pairs: el('input', { class: 'input', value: (m.lang_pairs || []).join(', '), placeholder: '如 zh-en, *-en（留空=所有语言对）' }),
      domains: el('input', { class: 'input', value: (m.domains || []).join(', '), placeholder: '如 财务, 供应链（留空=所有业务域）' }),
    };
    const presets = el('div', { class: 'preset-row' },
      [
        ['Ollama', 'http://localhost:11434/v1', 'qwen2.5:14b', 'local'],
        ['llama.cpp', 'http://localhost:8082/v1', 'local-model', 'local'],
        ['DeepSeek', 'https://api.deepseek.com/v1', 'deepseek-chat', 'cloud'],
        ['OpenAI', 'https://api.openai.com/v1', 'gpt-4o-mini', 'cloud'],
      ].map(([label, url, modelName, kind]) => el('button', {
        type: 'button', class: 'btn sm ghost',
        onclick: () => {
          fields.base_url.value = url; fields.model.value = modelName;
          fields.kind.value = kind;
          if (!fields.name.value) fields.name.value = label;
        },
      }, label))
    );
    const body = el('div', { class: 'stack' },
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '显示名称'), fields.name),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '类型'), fields.kind),
      ),
      el('div', { class: 'preset-row' }, el('span', { class: 'small muted', style: 'align-self:center' }, '快速填入：'), presets),
      el('label', { class: 'field' }, el('span', { class: 'lbl' }, 'Base URL'), fields.base_url),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '模型名'), fields.model),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, 'API Key'), fields.api_key),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '超时（秒）'), fields.timeout),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, 'Temperature'), fields.temperature),
      ),
      el('div', { class: 'row' },
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '专用语言对'), fields.lang_pairs),
        el('label', { class: 'field' }, el('span', { class: 'lbl' }, '专用业务域'), fields.domains),
      ),
      el('p', { class: 'small muted', style: 'margin:0' }, '仅匹配指定语言对/业务域的请求使用该模型。')
    );
    openModal({
      size: 'wide',
      title: isNew ? '添加模型' : `编辑模型 · ${m.name || m.model}`,
      body,
      actions: [{
        label: '保存', class: 'primary',
        onClick: async () => {
          if (!fields.base_url.value.trim() || !fields.model.value.trim()) {
            toast('Base URL 和模型名必填', true); return;
          }
          const payload = {
            name: fields.name.value.trim() || fields.model.value.trim(),
            base_url: fields.base_url.value.trim(),
            model: fields.model.value.trim(),
            api_key: fields.api_key.value,
            kind: fields.kind.value,
            timeout: Number(fields.timeout.value) || 120,
            temperature: Number(fields.temperature.value),
            lang_pairs: fields.lang_pairs.value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
            domains: fields.domains.value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
          };
          try {
            if (isNew) await api('/api/models', { method: 'POST', body: payload });
            else await api(`/api/models/${encodeURIComponent(m.id)}`, { method: 'PUT', body: payload });
            $('#modal').close();
            toast(isNew ? '模型已添加' : '模型已保存');
            await afterSave();
            await refreshOverview();
            // 模型名/范围变了：本页「按用途分配模型」等下拉立即重建，避免显示旧值。
            if (state.view === 'settings') renderView();
          } catch (error) { toast(error.message, true); }
        },
      }],
    });
    if (isNew) setTimeout(() => fields.name.focus(), 50);
  }

  async function renderSettings() {
    const payload = await api('/api/settings');
    state.settings = payload;
    const cfg = payload.config;
    const b = cfg.backend;
    const r = cfg.routing || { mode: 'auto', draft_local: true, review_cloud: true, failover: true, local_candidates: [] };
    const fields = {
      backend: el('select', { class: 'input', onchange: (e) => { b.backend = e.target.value; syncBackendFields(); } },
        el('option', { value: 'mock', selected: b.backend === 'mock' }, '演示模式（离线，不调用模型）'),
        el('option', { value: 'auto', selected: b.backend === 'auto' }, '★ 自动适配（先探测本机，找不到就用云端）'),
        el('option', { value: 'openai', selected: b.backend === 'openai' }, 'OpenAI 兼容端点（固定地址）')),
      base_url: el('input', { class: 'input', value: b.base_url, placeholder: 'http://localhost:11434/v1' }),
      api_key: el('input', { class: 'input', type: 'password', value: b.api_key, placeholder: '本地服务可留空', autocomplete: 'off' }),
      model: el('input', { class: 'input', value: b.model, placeholder: 'qwen2.5:14b' }),
      cloud_base_url: el('input', { class: 'input', value: b.cloud_base_url || 'https://api.deepseek.com/v1' }),
      cloud_api_key: el('input', { class: 'input', type: 'password', value: b.cloud_api_key || '', placeholder: 'sk-xxxxxxxx（保存在本机 data/config.json）', autocomplete: 'off' }),
      cloud_model: el('input', { class: 'input', value: b.cloud_model || 'deepseek-chat' }),
      temperature: el('input', { class: 'input', type: 'number', step: '0.1', min: '0', max: '2', value: b.temperature }),
      timeout: el('input', { class: 'input', type: 'number', step: '1', min: '5', value: b.timeout }),
    };
    const routeMode = el('select', { class: 'input', onchange: (e) => { r.mode = e.target.value; } },
      el('option', { value: 'auto', selected: r.mode === 'auto' }, '自动：本机优先，找不到用云端'),
      el('option', { value: 'local', selected: r.mode === 'local' }, '仅本地模型'),
      el('option', { value: 'cloud', selected: r.mode === 'cloud' }, '仅云端模型'));
    const draftLocal = el('input', { type: 'checkbox', checked: r.draft_local !== false });
    const reviewCloud = el('input', { type: 'checkbox', checked: r.review_cloud !== false });
    const failover = el('input', { type: 'checkbox', checked: r.failover !== false });

    function syncBackendFields() {
      const mode = fields.backend.value;
      [fields.base_url, fields.api_key, fields.model].forEach((node) => { node.disabled = mode === 'mock'; });
      [fields.cloud_base_url, fields.cloud_api_key, fields.cloud_model].forEach((node) => { node.disabled = mode === 'mock'; });
    }
    syncBackendFields();
    const presets = el('div', { class: 'preset-row' },
      [
        ['Ollama', 'http://localhost:11434/v1', 'qwen2.5:14b'],
        ['llama.cpp', 'http://localhost:8080/v1', 'local-model'],
        ['vLLM', 'http://localhost:8000/v1', 'Qwen/Qwen2.5-14B-Instruct'],
        ['DeepSeek', 'https://api.deepseek.com/v1', 'deepseek-chat'],
      ].map(([label, url, model]) => el('button', {
        type: 'button', class: 'btn sm ghost',
        onclick: () => {
          fields.backend.value = 'openai';
          fields.base_url.value = url;
          fields.model.value = model;
          syncBackendFields();
        },
      }, label))
    );
    const testResult = el('p', { class: 'small muted', style: 'margin:0' }, '保存后可测试连接。');
    const testBtn = el('button', {
      class: 'btn', onclick: async () => {
        testResult.textContent = '正在连接';
        try {
          const result = await api('/api/settings/test', {
            method: 'POST',
            body: {
              backend: fields.backend.value,
              base_url: fields.base_url.value.trim(),
              api_key: fields.api_key.value,
              model: fields.model.value.trim(),
            },
          });
          testResult.textContent = `${result.message}${result.models?.length ? ` 模型：${result.models.slice(0, 6).join(', ')}` : ''}`;
          testResult.style.color = 'var(--ok)';
        } catch (error) {
          testResult.textContent = error.message;
          testResult.style.color = 'var(--seal)';
        }
      },
    }, '测试连接');
    const statusBox = el('div', { class: 'status-box small', id: 'backend-status' }, '正在探测本机端点');
    async function refreshStatus() {
      try {
        const s = await api('/api/backend/status');
        statusBox.replaceChildren(
          el('div', {}, el('strong', {}, '本机模型：'),
            s.mock ? '演示模式' : (s.local?.reachable
              ? `已检测到 ${s.local.base_url}（${s.local.models?.slice(0, 4).join(', ') || s.local.model || '模型'}）`
              : `未检测到${s.local?.last_error ? `（${s.local.last_error.slice(0, 80)}）` : ''}`)),
          el('div', {}, el('strong', {}, '云端：'),
            s.cloud?.configured ? `已配置 ${s.cloud.base_url} · ${s.cloud.model}` : '未配置 API Key'),
          el('div', {}, el('strong', {}, '当前路由：'), s.mode || '—',
            s.last_used ? ` · 上次使用：${s.last_used}` : ''),
        );
      } catch (error) { statusBox.textContent = `状态读取失败：${error.message}`; }
    }
    refreshStatus();

    const saveBtn = el('button', {
      class: 'btn primary', onclick: async () => {
        const body = {
          backend: {
            backend: fields.backend.value,
            base_url: fields.base_url.value.trim(),
            api_key: fields.api_key.value,
            model: fields.model.value.trim(),
            cloud_base_url: fields.cloud_base_url.value.trim(),
            cloud_api_key: fields.cloud_api_key.value,
            cloud_model: fields.cloud_model.value.trim(),
            temperature: Number(fields.temperature.value),
            timeout: Number(fields.timeout.value),
          },
          routing: {
            mode: routeMode.value,
            draft_local: draftLocal.checked,
            review_cloud: reviewCloud.checked,
            failover: failover.checked,
          },
          quality: {
            min_ratio: Number(minRatio.value),
            max_ratio: Number(maxRatio.value),
          },
          default_brand: defaultBrand.value.trim() || cfg.default_brand,
          default_version: defaultVersion.value.trim() || cfg.default_version,
        };
        try {
          await api('/api/settings', { method: 'PUT', body });
          toast('设置已保存并生效，正在重新探测本机端点');
          await refreshOverview();
          await refreshStatus();
          renderView();
        } catch (error) { toast(error.message, true); }
      },
    }, '保存设置');

    const minRatio = el('input', { class: 'input', type: 'number', step: '0.05', min: '0', value: cfg.quality.min_ratio });
    const maxRatio = el('input', { class: 'input', type: 'number', step: '0.1', min: '0.1', value: cfg.quality.max_ratio });
    const defaultBrand = el('input', { class: 'input', value: cfg.default_brand });
    const defaultVersion = el('input', { class: 'input', value: cfg.default_version });

    const modelsCard = buildModelsCard();

    // Borrowed idea (per-task model config): each pipeline task can pin its own
    // model + timeout + max_tokens, e.g. local small model drafts, cloud reviews.
    const TASK_LABELS = [
      ['draft', '翻译初稿', '生成第一版译文'],
      ['review', '深度校订', '深度思考的第二轮校订'],
      ['learn', '学习抽取', '从文档 / 群聊抽取候选术语'],
      ['distill', '人设提炼', '从历史对话提炼人设'],
    ];
    const tm = cfg.task_models || {};
    const fileCfg = cfg.files || { max_upload_mib: 8, max_text_mib: 8 };
    const taskFields = {};
    const taskRows = TASK_LABELS.map(([key, label, hint]) => {
      const cur = tm[key] || {};
      const modelSel = el('select', { class: 'input' },
        el('option', { value: '', selected: !cur.model_id }, '跟随当前模型 / 自动路由'),
        ...(cfg.models || []).map((m) => el('option', {
          value: m.id, selected: cur.model_id === m.id,
        }, `${m.name || m.model} · ${m.model}`)));
      const timeout = el('input', { class: 'input', type: 'number', min: '5', step: '1', placeholder: '跟随模型', value: cur.timeout ?? '' });
      const maxTokens = el('input', { class: 'input', type: 'number', min: '64', step: '1', placeholder: '默认', value: cur.max_tokens ?? '' });
      taskFields[key] = { modelSel, timeout, maxTokens };
      return el('div', { class: 'row', style: 'align-items:flex-end' },
        el('label', { class: 'field', style: 'flex:2 1 240px' },
          el('span', { class: 'lbl' }, label, el('span', { class: 'small muted', style: 'margin-left:6px' }, hint)), modelSel),
        el('label', { class: 'field', style: 'flex:1 1 120px' }, el('span', { class: 'lbl' }, '超时（秒）'), timeout),
        el('label', { class: 'field', style: 'flex:1 1 120px' }, el('span', { class: 'lbl' }, 'max_tokens'), maxTokens));
    });
    const uploadMib = el('input', { class: 'input', type: 'number', min: '1', step: '1', value: fileCfg.max_upload_mib ?? 8 });
    const textMib = el('input', { class: 'input', type: 'number', min: '1', step: '1', value: fileCfg.max_text_mib ?? 8 });
    const taskSaveBtn = el('button', {
      class: 'btn primary',
      onclick: async () => {
        const taskModels = {};
        for (const [key] of TASK_LABELS) {
          const f = taskFields[key];
          const entry = { model_id: f.modelSel.value };
          if (f.timeout.value.trim()) entry.timeout = Number(f.timeout.value);
          if (f.maxTokens.value.trim()) entry.max_tokens = Number(f.maxTokens.value);
          taskModels[key] = entry;
        }
        try {
          await api('/api/settings', { method: 'PUT', body: {
            task_models: taskModels,
            files: { max_upload_mib: Number(uploadMib.value) || 8, max_text_mib: Number(textMib.value) || 8 },
          } });
          toast('任务分工已保存并生效');
          renderView();
        } catch (error) { toast(error.message, true); }
      },
    }, '保存任务分工');
    const taskCard = el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { class: 'card-title' }, '按用途分配模型'),
        el('p', { class: 'card-sub' }, '初稿、校订、学习抽取、人设提炼可分别指定模型与超时。'))),
      el('div', { class: 'stack' },
        ...taskRows,
        el('div', { class: 'row' },
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '文档上传上限（MB）'), uploadMib),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '学习文本上限（MB）'), textMib)),
        el('div', { class: 'row row-tight', style: 'align-items:center' }, taskSaveBtn),
      ));

    // ---- knowledge: semantic recall + how much knowledge gets injected ----
    const emb = cfg.embedding || {};
    const ret = cfg.retrieval || {};
    const embEnabled = el('input', { type: 'checkbox', checked: !!emb.enabled });
    const embUrl = el('input', { class: 'input', value: emb.base_url || 'http://localhost:8083/v1' });
    const embModel = el('input', { class: 'input', value: emb.model || 'bge-small-zh-v1.5' });
    const embKey = el('input', { class: 'input', type: 'password', value: emb.api_key || '', placeholder: '云端 API 才需要' });
    const embTimeout = el('input', { class: 'input', type: 'number', min: '5', step: '5', value: String(emb.timeout ?? 30) });
    const embBatch = el('input', { class: 'input', type: 'number', min: '1', step: '1', value: String(emb.batch_size ?? 32) });
    const maxTerms = el('input', { class: 'input', type: 'number', min: '5', step: '5', value: String(ret.max_terms ?? 40) });
    const maxCorr = el('input', { class: 'input', type: 'number', min: '3', step: '1', value: String(ret.max_corrections ?? 15) });
    const maxHist = el('input', { class: 'input', type: 'number', min: '0', step: '1', value: String(ret.max_history ?? 3) });
    const budget = el('input', { class: 'input', type: 'number', min: '1000', step: '500', value: String(ret.budget_chars ?? 6000) });
    const chunkChars = el('input', { class: 'input', type: 'number', min: '0', step: '100', value: String(ret.chunk_chars ?? 1200) });
    const vecTopK = el('input', { class: 'input', type: 'number', min: '1', step: '1', value: String(ret.vector_top_k ?? 12) });
    const vecMin = el('input', { class: 'input', type: 'number', min: '0', max: '1', step: '0.05', value: String(ret.vector_min_score ?? 0.35) });
    const embTestResult = el('span', { class: 'small muted' }, '');
    const reindexResult = el('span', { class: 'small muted' }, '');
    let knowledgeCounts = {};
    try {
      const kstatus = await api('/api/knowledge/status');
      knowledgeCounts = kstatus.counts || {};
      if (kstatus.last_error) embTestResult.textContent = `上次语义错误：${kstatus.last_error}`;
    } catch (_) { /* status optional */ }
    const countsText = `已建索引：术语 ${knowledgeCounts.term || 0} · 纠错 ${knowledgeCounts.correction || 0} · 历史 ${knowledgeCounts.history || 0}`;
    const embTestBtn = el('button', { class: 'btn', onclick: async () => {
      embTestResult.textContent = '正在测试';
      try {
        const probe = await api('/api/embeddings/test', { method: 'POST' });
        embTestResult.textContent = probe.ok ? `连通，向量维度 ${probe.dimension}` : `失败：${probe.error}`;
      } catch (error) { embTestResult.textContent = `失败：${error.message}`; }
    } }, '测试连接');
    const reindexBtn = el('button', { class: 'btn', onclick: async () => {
      reindexBtn.disabled = true;
      reindexResult.textContent = '正在重建（逐条向量化，术语多时需稍候）';
      try {
        const out = await api('/api/knowledge/reindex', { method: 'POST' });
        reindexResult.textContent = out.ok
          ? `完成：术语 ${out.terms} · 纠错 ${out.corrections} · 历史 ${out.history}`
          : `失败：${out.error}`;
      } catch (error) { reindexResult.textContent = `失败：${error.message}`; }
      finally { reindexBtn.disabled = false; }
    } }, '重建索引');
    const retrievalSaveBtn = el('button', { class: 'btn primary', onclick: async () => {
      try {
        await api('/api/settings', { method: 'PUT', body: {
          embedding: {
            enabled: embEnabled.checked,
            base_url: embUrl.value.trim(),
            model: embModel.value.trim(),
            api_key: embKey.value,
            timeout: Number(embTimeout.value) || 30,
            batch_size: Number(embBatch.value) || 32,
          },
          retrieval: {
            max_terms: Number(maxTerms.value) || 40,
            max_corrections: Number(maxCorr.value) || 15,
            max_history: Number(maxHist.value) || 3,
            budget_chars: Number(budget.value) || 6000,
            chunk_chars: Number(chunkChars.value) || 1200,
            vector_top_k: Number(vecTopK.value) || 12,
            vector_min_score: Number(vecMin.value) || 0.35,
          },
        } });
        toast('检索设置已保存，立即生效');
      } catch (error) { toast(error.message, true); }
    } }, '保存检索设置');
    const knowledgeCard = el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { class: 'card-title' }, '知识检索与投喂'),
        el('p', { class: 'card-sub' }, '先筛后喂：词面精确命中 + 可选语义召回，按打分截断并受预算约束。'))),
      el('div', { class: 'stack' },
        el('label', { class: 'check' }, embEnabled, el('span', {}, '启用语义检索（可选，失败自动回退词面）')),
        el('div', { class: 'row' },
          el('label', { class: 'field', style: 'flex:2 1 260px' }, el('span', { class: 'lbl' }, 'Embedding Base URL（OpenAI 兼容 /v1）'), embUrl),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '模型名'), embModel)),
        el('div', { class: 'row' },
          el('label', { class: 'field', style: 'flex:2 1 260px' }, el('span', { class: 'lbl' }, 'API Key（本机小模型可留空）'), embKey),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '超时（秒）'), embTimeout),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '批量条数'), embBatch)),
        el('p', { class: 'small muted', style: 'margin:0' },
          '本地可用 llama.cpp / Ollama 加载 bge-small-zh / bge-base-zh；云端可填 SiliconFlow BGE-M3。'),
        el('div', { class: 'row row-tight', style: 'align-items:center' }, embTestBtn, embTestResult),
        el('div', { class: 'row row-tight', style: 'align-items:center' }, reindexBtn, reindexResult,
          el('span', { class: 'small muted' }, countsText)),
        el('div', { class: 'row' },
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '注入术语上限（条）'), maxTerms),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '注入纠错上限（条）'), maxCorr),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '历史对话示例（条）'), maxHist)),
        el('div', { class: 'row' },
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '知识区预算（字符）'), budget),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '分段阈值（字符，0 不分段）'), chunkChars),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '语义候选数'), vecTopK),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '语义相似度下限'), vecMin)),
        el('div', { class: 'row row-tight', style: 'align-items:center' }, retrievalSaveBtn),
      ));

    // ---- 润色场景（先润色原文）：已升级为独立管理页，这里只留入口 ----
    const polishCard = el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { class: 'card-title' }, '润色场景（先润色原文）'),
        el('p', { class: 'card-sub' }, '按场景要求润色原文；内置 15 个场景，支持自定义。'))),
      el('div', { class: 'row row-tight', style: 'align-items:center' },
        el('a', { class: 'btn sm primary', href: '#/polish' }, '打开「润色场景」管理页'),
        el('span', { class: 'small muted' }, '编号、错误码、菜单路径始终原样保留；未选场景时使用默认。')));

    const themeSelect = el('select', { class: 'input', id: 'theme-select', onchange: (e) => applyTheme(e.target.value) },
      ...THEME_GROUPS.map((g) => el('optgroup', { label: g.label },
        ...g.options.map(([key, label]) => el('option', { value: key, selected: key === currentTheme() }, label)))));
    const appearanceCard = el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { class: 'card-title' }, '外观与主题'),
        el('p', { class: 'card-sub' }, '18 套配色 + 自定义四色，仅存本机浏览器。'))),
      el('div', { class: 'stack' },
        el('div', { class: 'row', style: 'align-items:center' },
          el('label', { class: 'field', style: 'flex:0 0 260px' }, el('span', { class: 'lbl' }, '主题'), themeSelect),
          el('button', { class: 'btn sm ghost', onclick: () => openCustomThemeModal() }, '自定义'),
          el('button', { class: 'btn sm ghost', onclick: () => { localStorage.removeItem(LS_CUSTOM); applyTheme('paper'); toast('已恢复默认主题'); } }, '恢复默认')),
        el('div', { class: 'row', style: 'align-items:center' },
          ...Object.entries(SCRIPT_FONTS).map(([key, meta]) => el('label', { class: 'field', style: 'flex:1 1 230px' },
            el('span', { class: 'lbl' }, meta.label),
            el('select', { class: 'input', id: `font-${key}`, onchange: (e) => applyFonts({ ...fontPrefs(), [key]: e.target.value }) },
              ...meta.options.map(([v, l]) => el('option', { value: v, selected: v === fontPrefs()[key] }, l)))))),
        el('div', { class: 'row', style: 'align-items:center' },
          ...[['src', '原文区字体'], ['dst', '译文区字体']].map(([key, label]) => el('label', { class: 'field', style: 'flex:1 1 230px' },
            el('span', { class: 'lbl' }, label),
            el('select', { class: 'input', id: `font-${key}`, onchange: (e) => applyFonts({ ...fontPrefs(), [key]: e.target.value }) },
              ...PANE_FONT_OPTIONS.map(([v, l]) => el('option', { value: v, selected: v === fontPrefs()[key] }, l))))),
          el('span', { class: 'small muted', style: 'align-self:center' }, '「自动」跟随翻译页语言对；即时预览，只存本机。'))));

    // ---- 产品与分类（品牌/版本/业务域，供主页工作范围与术语隔离用）----
    const productList = el('div', { class: 'stack', style: 'gap:8px' });
    const productRows = [];
    function productRow(pr) {
      const id = el('input', { class: 'input', value: pr.id || '', placeholder: '产品 id（英文，如 sap_s4）' });
      const name = el('input', { class: 'input', value: pr.name || '', placeholder: '产品名' });
      const versions = el('input', { class: 'input', value: (pr.versions || []).join(', '), placeholder: '版本，逗号分隔' });
      const domains = el('input', { class: 'input', value: (pr.domains || []).join(', '), placeholder: '业务域分类，逗号分隔' });
      const row = { id, name, versions, domains };
      const del = el('button', { class: 'btn sm ghost' }, '删除');
      del.onclick = () => { const i = productRows.indexOf(row); if (i >= 0) productRows.splice(i, 1); wrap.remove(); };
      const wrap = el('div', { class: 'row', style: 'align-items:flex-end;margin:0' },
        el('label', { class: 'field', style: 'flex:1 1 150px' }, el('span', { class: 'lbl' }, '产品 id'), id),
        el('label', { class: 'field', style: 'flex:1 1 130px' }, el('span', { class: 'lbl' }, '名称'), name),
        el('label', { class: 'field', style: 'flex:0 0 130px' }, el('span', { class: 'lbl' }, '版本'), versions),
        el('label', { class: 'field', style: 'flex:1 1 180px' }, el('span', { class: 'lbl' }, '业务域分类'), domains),
        del);
      productRows.push(row);
      productList.append(wrap);
      return row;
    }
    (cfg.products || []).forEach(productRow);
    const addProductBtn = el('button', { class: 'btn sm ghost' }, '＋ 新增产品');
    addProductBtn.onclick = () => productRow({});
    const saveProductsBtn = el('button', { class: 'btn sm primary' }, '保存产品列表');
    saveProductsBtn.onclick = async () => {
      const products = productRows
        .map((row) => ({
          id: row.id.value.trim(),
          name: row.name.value.trim(),
          versions: row.versions.value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
          domains: row.domains.value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
        }))
        .filter((pr) => pr.id);
      if (!products.length) { toast('至少保留一个产品', true); return; }
      try {
        await api('/api/settings', { method: 'PUT', body: { products } });
        await refreshOverview();
        toast('产品列表已保存，主页「当前工作范围」即可选到');
      } catch (error) { toast(error.message, true); }
    };
    const productsCard = el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { class: 'card-title' }, '产品与分类'),
        el('p', { class: 'card-sub' }, '产品线定义版本与业务域；术语、纠错、人设按产品隔离。'))),
      el('div', { class: 'stack' },
        productList,
        el('div', { class: 'row row-tight', style: 'align-items:center' }, addProductBtn,
          el('span', { class: 'small muted', style: 'margin-left:auto' }, '删除只影响选择列表，不删已有术语数据'),
          saveProductsBtn)));

    // ---- 项目（客户 / 实施项目范围：术语、纠错、人设、学习都可绑定到项目）----
    const projectCfgList = el('div', { class: 'stack', style: 'gap:8px' });
    const projectCfgRows = [];
    function projectCfgRow(pr) {
      const id = el('input', { class: 'input', value: pr.id || '', placeholder: '项目 id（英文，如 acme_rollout）' });
      const name = el('input', { class: 'input', value: pr.name || '', placeholder: '项目名' });
      const brands = el('input', { class: 'input', value: (pr.brands || ['*']).join(', '), placeholder: '关联产品 id，逗号分隔（* 为全部）' });
      const domains = el('input', { class: 'input', value: (pr.domains || []).join(', '), placeholder: '业务域分类，逗号分隔' });
      const note = el('input', { class: 'input', value: pr.note || '', placeholder: '备注（可选）' });
      const row = { id, name, brands, domains, note };
      const del = el('button', { class: 'btn sm ghost' }, '删除');
      del.onclick = () => { const i = projectCfgRows.indexOf(row); if (i >= 0) projectCfgRows.splice(i, 1); wrap.remove(); };
      const wrap = el('div', { class: 'row', style: 'align-items:flex-end;margin:0' },
        el('label', { class: 'field', style: 'flex:1 1 140px' }, el('span', { class: 'lbl' }, '项目 id'), id),
        el('label', { class: 'field', style: 'flex:1 1 120px' }, el('span', { class: 'lbl' }, '名称'), name),
        el('label', { class: 'field', style: 'flex:1 1 150px' }, el('span', { class: 'lbl' }, '关联产品'), brands),
        el('label', { class: 'field', style: 'flex:1 1 150px' }, el('span', { class: 'lbl' }, '业务域分类'), domains),
        el('label', { class: 'field', style: 'flex:1 1 140px' }, el('span', { class: 'lbl' }, '备注'), note),
        del);
      projectCfgRows.push(row);
      projectCfgList.append(wrap);
      return row;
    }
    (cfg.projects || []).forEach(projectCfgRow);
    const addProjectBtn = el('button', { class: 'btn sm ghost' }, '＋ 添加项目');
    addProjectBtn.onclick = () => projectCfgRow({});
    const saveProjectsBtn = el('button', { class: 'btn sm primary' }, '保存项目列表');
    saveProjectsBtn.onclick = async () => {
      const projects = projectCfgRows
        .map((row) => ({
          id: row.id.value.trim(),
          name: row.name.value.trim(),
          brands: row.brands.value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
          domains: row.domains.value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
          note: row.note.value.trim(),
        }))
        .filter((pr) => pr.id);
      try {
        await api('/api/settings', { method: 'PUT', body: { projects } });
        await refreshOverview();
        toast('项目列表已保存，左上角「当前工作范围」即可选到');
      } catch (error) { toast(error.message, true); }
    };
    const projectsCard = el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { class: 'card-title' }, '项目'),
        el('p', { class: 'card-sub' }, '项目用于客户/实施差异；项目词条优先于通用词条。'))),
      el('div', { class: 'stack' },
        projectCfgList,
        el('div', { class: 'row row-tight', style: 'align-items:center' }, addProjectBtn,
          el('span', { class: 'small muted', style: 'margin-left:auto' }, '删除只影响选择列表，不删已有数据'),
          saveProjectsBtn)));

    // ---- 翻译默认：翻译页打开时的默认值，存本机（ta.pref_*）----
    const pref = {
      src: el('select', { class: 'input pref-ctl' }, langOptions(state.translate.source)),
      dst: el('select', { class: 'input pref-ctl' }, langOptions(state.translate.target)),
      domain: el('input', { class: 'input pref-ctl', value: state.translate.domain, placeholder: '留空 = 自动' }),
      persona: el('select', { class: 'input pref-ctl' },
        el('option', { value: '', selected: !state.translate.persona }, '自动选择'),
        state.personas.map((p) => el('option', { value: p.id, selected: p.id === state.translate.persona }, p.name))),
      country: el('select', { class: 'input pref-ctl' }, el('option', { value: '', selected: !state.translate.country }, '自动（不限定地区）')),
      deep: el('input', { type: 'checkbox', checked: state.translate.deep !== false }),
      polish: el('input', { type: 'checkbox', checked: !!state.translate.polish }),
    };
    try {
      const pluginList = await api('/api/plugins');
      const set = new Set();
      (pluginList.plugins || []).forEach((pl) => (pl.countries || []).forEach((c) => set.add(c)));
      [...set].sort((a, b) => (COUNTRY_NAMES[a] || a).localeCompare(COUNTRY_NAMES[b] || b, 'zh'))
        .forEach((c) => pref.country.append(el('option', { value: c, selected: c === state.translate.country }, countryLabel(c))));
    } catch (_) { /* 插件列表拿不到就不给地区选项 */ }
    const savePrefsBtn = el('button', { class: 'btn primary', onclick: () => {
      localStorage.setItem('ta.pref_src', pref.src.value);
      localStorage.setItem('ta.pref_dst', pref.dst.value);
      localStorage.setItem('ta.pref_domain', pref.domain.value.trim());
      localStorage.setItem('ta.pref_persona', pref.persona.value);
      localStorage.setItem('ta.pref_country', pref.country.value);
      localStorage.setItem('ta.pref_deep', pref.deep.checked ? '1' : '0');
      localStorage.setItem('ta.pref_polish', pref.polish.checked ? '1' : '0');
      Object.assign(state.translate, {
        source: pref.src.value, target: pref.dst.value, domain: pref.domain.value.trim(),
        persona: pref.persona.value, country: pref.country.value,
        deep: pref.deep.checked, polish: pref.polish.checked,
      });
      toast('已保存翻译默认，下次打开翻译页生效');
    } }, '保存默认偏好');
    const prefsCard = el('section', { class: 'card' },
      el('div', { class: 'card-head' }, el('div', {},
        el('h2', { class: 'card-title' }, '翻译默认'),
        el('p', { class: 'card-sub' }, '翻译页默认值；存在本机，翻译页内可临时修改。'))),
      el('div', { class: 'stack' },
        el('div', { class: 'row' },
          el('label', { class: 'field', style: 'flex:1 1 160px' }, el('span', { class: 'lbl' }, '默认源语言'), pref.src),
          el('label', { class: 'field', style: 'flex:1 1 160px' }, el('span', { class: 'lbl' }, '默认目标语言'), pref.dst)),
        el('div', { class: 'row' },
          el('label', { class: 'field', style: 'flex:1 1 200px' }, el('span', { class: 'lbl' }, '默认业务域'), pref.domain),
          el('label', { class: 'field', style: 'flex:1 1 200px' }, el('span', { class: 'lbl' }, '默认人设'), pref.persona),
          el('label', { class: 'field', style: 'flex:1 1 160px' }, el('span', { class: 'lbl' }, '默认目标地区'), pref.country)),
        el('div', { class: 'row row-tight', style: 'align-items:center' },
          el('label', { class: 'inline-toggle' }, pref.deep, '深度思考（多步智能体）'),
          el('label', { class: 'inline-toggle' }, pref.polish, '先润色原文'),
          el('span', { class: 'small muted', style: 'margin-left:auto' }, ''),
          savePrefsBtn)));

    activeView().replaceChildren(
      prefsCard,
      modelsCard,
      taskCard,
      knowledgeCard,
      polishCard,
      appearanceCard,
      productsCard,
      projectsCard,
      el('section', { class: 'card' },
        el('div', { class: 'card-head' }, el('div', {}, el('h2', { class: 'card-title' }, '推理后端'),
          el('p', { class: 'card-sub' }, 'OpenAI 兼容协议：Ollama / llama.cpp / vLLM 或云端 API。'))),
        el('div', { class: 'stack' },
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '后端类型'), fields.backend),
          el('div', { class: 'preset-row' }, el('span', { class: 'small muted', style: 'align-self:center' }, '快速填入：'), presets),
          el('div', { class: 'row' },
            el('label', { class: 'field', style: 'flex:2 1 260px' }, el('span', { class: 'lbl' }, 'Base URL'), fields.base_url),
            el('label', { class: 'field', style: 'flex:1 1 180px' }, el('span', { class: 'lbl' }, '模型名'), fields.model),
          ),
          el('div', { class: 'row' },
            el('label', { class: 'field', style: 'flex:2 1 260px' }, el('span', { class: 'lbl' }, 'API Key（保存在本机 data/config.json）'), fields.api_key),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, 'Temperature'), fields.temperature),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '超时（秒）'), fields.timeout),
          ),
          el('div', { class: 'row row-tight', style: 'align-items:center' }, testBtn, testResult),
          el('p', { class: 'small muted', style: 'margin:0' },
            'Windows 推荐 Ollama 或 llama.cpp；高并发可用 vLLM。'),
        )
      ),
      el('section', { class: 'card' },
        el('div', { class: 'card-head' },
          el('div', {}, el('h2', { class: 'card-title' }, '端点状态'),
            el('p', { class: 'card-sub' }, '本地端点自动探测结果')),
          el('button', {
            class: 'btn sm', onclick: async () => {
              statusBox.textContent = '正在重新探测';
              try { await api('/api/backend/refresh', { method: 'POST' }); await refreshStatus(); toast('已重新探测本机端点'); }
              catch (error) { toast(error.message, true); }
            },
          }, '刷新探测')
        ),
        statusBox
      ),
      el('section', { class: 'card' },
        el('div', { class: 'card-head' }, el('div', {}, el('h2', { class: 'card-title' }, '云端备用端点'),
          el('p', { class: 'card-sub' }, '自动模式下本机不可用时的备用端点。'))),
        el('div', { class: 'stack' },
          el('div', { class: 'row' },
            el('label', { class: 'field', style: 'flex:2 1 260px' }, el('span', { class: 'lbl' }, '云端 Base URL'), fields.cloud_base_url),
            el('label', { class: 'field', style: 'flex:1 1 180px' }, el('span', { class: 'lbl' }, '云端模型名'), fields.cloud_model),
          ),
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '云端 API Key'), fields.cloud_api_key),
        )
      ),
      el('section', { class: 'card' },
        el('div', { class: 'card-head' }, el('div', {}, el('h2', { class: 'card-title' }, '智能路由'),
          el('p', { class: 'card-sub' }, '初稿走本机、校订走云端；端点失败自动切换。'))),
        el('div', { class: 'stack' },
          el('label', { class: 'field' }, el('span', { class: 'lbl' }, '路由模式'), routeMode),
          el('div', { class: 'row' },
            el('label', { class: 'inline-toggle' }, draftLocal, '初稿使用本地模型'),
            el('label', { class: 'inline-toggle' }, reviewCloud, '深度校订使用云端模型'),
            el('label', { class: 'inline-toggle' }, failover, '端点故障自动转移'),
          ),
        )
      ),
      el('section', { class: 'card' },
        el('div', { class: 'card-head' }, el('div', {}, el('h2', { class: 'card-title' }, '工作范围与质量阈值'),
          el('p', { class: 'card-sub' }, '默认品牌/版本用于新会话；质量阈值用于长度比检查。'))),
        el('div', { class: 'stack' },
          el('div', { class: 'row' },
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '默认品牌'), defaultBrand),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '默认版本'), defaultVersion),
          ),
          el('div', { class: 'row' },
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '译文/原文 最小长度比'), minRatio),
            el('label', { class: 'field' }, el('span', { class: 'lbl' }, '译文/原文 最大长度比'), maxRatio),
          ),
          el('div', { class: 'row row-tight', style: 'align-items:center' }, saveBtn),
        )
      ),
      el('section', { class: 'card' },
        el('h2', { class: 'card-title' }, '本机数据'),
        el('dl', { class: 'kv' },
          el('dt', {}, '数据目录'), el('dd', { class: 'mono small' }, payload.data_dir),
          el('dt', {}, '插件目录'), el('dd', { class: 'mono small' }, payload.plugin_root),
          el('dt', {}, '数据库'), el('dd', { class: 'mono small' }, `${payload.data_dir}/atelier.db`),
          el('dt', {}, '配置'), el('dd', { class: 'mono small' }, `${payload.data_dir}/config.json`),
        ),
        el('p', { class: 'small muted', style: 'margin:10px 0 0' }, '备份 data/ 目录即可迁移术语、纠错、人设与设置。'),
      )
    );
  }

  // ================================================================== boot
  async function boot() {
    buildDrawerTabs();
    applyTheme(currentTheme());
    applyFonts();
    loadTranslateSession();
    if (isMini) {
      // 小窗模式：只渲染迷你翻译界面，跳过完整界面装配（状态从本机/默认值来）
      document.body.classList.add('mini-mode');
      renderMini();
      return;
    }
    $('#open-drawer').addEventListener('click', () => {
      location.hash = state.lastDrawerView && DRAWER_VIEWS.has(state.lastDrawerView)
        ? `#/${state.lastDrawerView}` : '#/settings';
    });
    $('#drawer-close').addEventListener('click', closeDrawer);
    $('#drawer-mask').addEventListener('click', closeDrawer);
    window.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && drawerOpen() && !$('#modal').open) closeDrawer();
    });
    await refreshOverview();
    await refreshPersonas().catch(() => {});
    syncScope();
    navigate();
  }

  boot();
})();
