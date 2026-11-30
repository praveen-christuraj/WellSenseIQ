/* ============================================================================
   WellSenseIQ — redesign samples chrome
   Renders the rail, topbar, icon sprite and the annotator every sample page
   uses. Pages declare the active module in `data-module` / `data-page` on <body>.
   ========================================================================= */
(function () {
  'use strict';

  /* ---- icon sprite (24px grid, 1.7 stroke, rounded joins) ---- */
  var ICONS = {
    dashboard: '<path d="M3.5 3.5h7v6h-7zM13.5 3.5h7v3h-7zM13.5 10.5h7v10h-7zM3.5 13.5h7v7h-7z"/>',
    users: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 20c.6-3.3 2.8-5 5.5-5s4.9 1.7 5.5 5"/><path d="M16 5.2a3 3 0 0 1 0 5.6M17.8 15.2c1.8.6 3 2.1 3.4 4.8"/>',
    shield: '<path d="M12 3.2 5 5.8v5.6c0 4.4 3 7.6 7 9.4 4-1.8 7-5 7-9.4V5.8Z"/><path d="m9 11.6 2.1 2.1 4-4.4"/>',
    database: '<ellipse cx="12" cy="5.6" rx="7" ry="2.6"/><path d="M5 5.6v12.8c0 1.5 3.1 2.6 7 2.6s7-1.1 7-2.6V5.6"/><path d="M5 12c0 1.5 3.1 2.6 7 2.6s7-1.1 7-2.6"/>',
    receipt: '<path d="M6 3.5h12v17l-2-1.4-2 1.4-2-1.4-2 1.4-2-1.4-2 1.4Z"/><path d="M9 8h6M9 11.5h6M9 15h4"/>',
    layers: '<path d="m12 3.5 8.5 4.6L12 12.7 3.5 8.1Z"/><path d="m4.5 12 7.5 4 7.5-4M4.5 15.8l7.5 4 7.5-4"/>',
    gauge: '<path d="M4 17a8 8 0 1 1 16 0"/><path d="m12 13 3.8-3.6"/><circle cx="12" cy="17" r="1.4"/>',
    drill: '<path d="M9 3.5h6v4.2l-2.2 1.9v5.6L17 17v3.5H7V17l4.2-1.8v-5.6L9 7.7Z"/>',
    chart: '<path d="M4 20V4"/><path d="M4 20h16"/><path d="M8 16v-4M12 16V8M16 16v-6M20 16v-9"/>',
    file: '<path d="M7 3.5h7l4 4v13H7Z"/><path d="M14 3.5v4h4M10 12h5M10 15.5h5"/>',
    tool: '<path d="M14.5 6.5a4 4 0 0 0 5 5L9 22l-3-3L16.5 8.5l-2-2Z" transform="translate(-1 -1)"/>',
    help: '<circle cx="12" cy="12" r="8.6"/><path d="M9.6 9.4a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .9-1 1.6v.4"/><circle cx="12" cy="16.7" r=".4"/>',
    settings: '<circle cx="12" cy="12" r="2.8"/><path d="M12 3.5v2.2M12 18.3v2.2M4.9 7.6l1.9 1.1M17.2 15.3l1.9 1.1M4.9 16.4l1.9-1.1M17.2 8.7l1.9-1.1"/>',
    chevronR: '<path d="m9.5 6 6 6-6 6"/>',
    chevronD: '<path d="m6 9.5 6 6 6-6"/>',
    chevronL: '<path d="m14.5 6-6 6 6 6"/>',
    search: '<circle cx="11" cy="11" r="6.4"/><path d="m20 20-4.2-4.2"/>',
    bell: '<path d="M6 16.5V11a6 6 0 1 1 12 0v5.5l1.6 2H4.4Z"/><path d="M10 20.5a2.2 2.2 0 0 0 4 0"/>',
    moon: '<path d="M20 14.2A8 8 0 0 1 9.8 4 8.2 8.2 0 1 0 20 14.2Z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.4 5.4l1.7 1.7M16.9 16.9l1.7 1.7M18.6 5.4l-1.7 1.7M7.1 16.9l-1.7 1.7"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    download: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5"/><path d="M5 19.5h14"/>',
    upload: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M5 19.5h14"/>',
    filter: '<path d="M4 5.5h16l-6.2 7.3v5.4L10.2 20v-7.2Z"/>',
    tune: '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="17" r="2"/>',
    arrowRight: '<path d="M4.5 12h15M13.5 6l6 6-6 6"/>',
    arrowUpRight: '<path d="M7 17 17 7M9 7h8v8"/>',
    arrowDown: '<path d="M12 4.5v15M6 13.5l6 6 6-6"/>',
    arrowUp: '<path d="M12 19.5v-15M6 10.5l6-6 6 6"/>',
    external: '<path d="M13.5 4.5H19.5v6"/><path d="m19 5-8.5 8.5"/><path d="M17 14v5.5H4.5V7H10"/>',
    check: '<path d="m4.5 12.5 5 5 10-11"/>',
    x: '<path d="m6 6 12 12M18 6 6 18"/>',
    info: '<circle cx="12" cy="12" r="8.6"/><path d="M12 11v5.4"/><circle cx="12" cy="8" r=".4"/>',
    warn: '<path d="M12 3.8 21 20H3Z"/><path d="M12 9.5v4.6"/><circle cx="12" cy="17" r=".4"/>',
    error: '<circle cx="12" cy="12" r="8.6"/><path d="M9 9l6 6M15 9l-6 6"/>',
    clock: '<circle cx="12" cy="12" r="8.6"/><path d="M12 7.4V12l3.2 2"/>',
    calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 9.8h17M8 3v3.6M16 3v3.6"/>',
    refresh: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3L19.5 9"/><path d="M19.5 4.5V9H15"/>',
    print: '<path d="M7 8V3.5h10V8"/><rect x="3.5" y="8" width="17" height="8.5" rx="1.6"/><path d="M7 13.5h10v7H7Z"/>',
    table: '<rect x="3.5" y="4.5" width="17" height="15" rx="1.8"/><path d="M3.5 9.4h17M3.5 14.3h17M9.5 9.4v10.1"/>',
    columns: '<rect x="3.5" y="4.5" width="17" height="15" rx="1.8"/><path d="M9.1 4.5v15M14.9 4.5v15"/>',
    sort: '<path d="M8 8.5h8M8 12h6M8 15.5h4"/>',
    expand: '<path d="M9 4.5H4.5V9M15 4.5h4.5V9M9 19.5H4.5V15M15 19.5h4.5V15"/>',
    collapse: '<path d="M4.5 9H9V4.5M19.5 9H15V4.5M4.5 15H9v4.5M19.5 15H15v4.5"/>',
    pin: '<path d="m9 4 6 2-1.4 5.2L17 14l-7 1-1.5 6-2-7.5L4 11l3.6-1.4Z"/>',
    more: '<circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/>',
    trash: '<path d="M4.5 6.5h15M9.5 6.5V4h5v2.5M7 6.5l.8 13.5h8.4L17 6.5"/><path d="M10.3 10.5v6M13.7 10.5v6"/>',
    edit: '<path d="M4.5 19.5h4L20 8l-4-4L4.5 15.5Z"/><path d="m14.5 5.5 4 4"/>',
    eye: '<path d="M2.5 12S5.8 5.8 12 5.8 21.5 12 21.5 12 18.2 18.2 12 18.2 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
    sliders: '<path d="M5 4v6M5 14v6M12 4v10M12 18v2M19 4v2M19 10v10"/><circle cx="5" cy="12" r="2"/><circle cx="12" cy="16" r="2"/><circle cx="19" cy="8" r="2"/>',
    flag: '<path d="M6 21V4"/><path d="M6 4.5h11l-2.5 4 2.5 4H6"/>',
    user: '<circle cx="12" cy="8.5" r="3.4"/><path d="M5 20c.8-3.6 3.6-5.4 7-5.4s6.2 1.8 7 5.4"/>',
    logout: '<path d="M9 4.5H5v15h4"/><path d="M13 8l4 4-4 4M17 12H9"/>',
    sparkle: '<path d="M12 3.5 13.8 9l5.5 1.8-5.5 1.8L12 18.2l-1.8-5.6L4.7 10.8 10.2 9Z"/><path d="M18.5 3.5v3M17 5h3"/>',
    bolt: '<path d="M13 3 5.5 13.5H11L10 21l7.5-10.5H12Z"/>',
    building: '<path d="M4.5 20.5V6l7-2.5V20.5"/><path d="M11.5 9.5H19v11M2.8 20.5h18.4"/><path d="M7.5 8h1M7.5 11.5h1M7.5 15h1M14.5 12.5h1M14.5 16h1"/>',
    target: '<circle cx="12" cy="12" r="8.4"/><circle cx="12" cy="12" r="4.6"/><circle cx="12" cy="12" r="1"/>',
    trendUp: '<path d="m3.5 16.5 6-6 4 4 7-7.5"/><path d="M15 7h5.5v5.5"/>',
    trendDown: '<path d="m3.5 7.5 6 6 4-4 7 7.5"/><path d="M15 17h5.5v-5.5"/>',
    money: '<rect x="2.8" y="6" width="18.4" height="12" rx="2"/><circle cx="12" cy="12" r="2.8"/><path d="M6 9.5v5M18 9.5v5"/>',
    droplet: '<path d="M12 3.5s6 6.2 6 10.4A6 6 0 0 1 6 13.9C6 9.7 12 3.5 12 3.5Z"/>',
    fuel: '<rect x="4" y="4.5" width="9" height="16" rx="1.5"/><path d="M6.5 7.5h4M13 9h2.5l1.8 2v6.2a1.8 1.8 0 0 1-3.6 0V13"/>',
    clipboard: '<rect x="5" y="4.5" width="14" height="17" rx="2"/><path d="M9 4.5V3h6v1.5M9 10h6M9 13.5h6M9 17h3"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l2.8-2.8a4 4 0 0 0-5.7-5.7L11.5 6.8"/><path d="M14 10a4 4 0 0 0-5.7 0l-2.8 2.8a4 4 0 0 0 5.7 5.7l1.3-1.3"/>',
    history: '<path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.5"/><path d="M4 4v4.5h4.5"/><path d="M12 8v4.3l3 1.8"/>',
    lock: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V7.8a3.5 3.5 0 0 1 7 0v2.7"/>',
    mail: '<rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="m4.5 7 7.5 6 7.5-6"/>',
    grid: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.4"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.4"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.4"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.4"/>',
    list: '<path d="M8.5 6h12M8.5 12h12M8.5 18h12"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    play: '<path d="M8 5v14l11-7Z"/>',
    pause: '<path d="M8 5v14M16 5v14"/>',
    dice: '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><circle cx="8.5" cy="8.5" r="1.1"/><circle cx="15.5" cy="8.5" r="1.1"/><circle cx="12" cy="12" r="1.1"/><circle cx="8.5" cy="15.5" r="1.1"/><circle cx="15.5" cy="15.5" r="1.1"/>',
    compare: '<path d="M4 7h11M4 7l3-3M4 7l3 3M20 17H9M20 17l-3-3M20 17l-3 3"/>',
    save: '<path d="M5 4h11l3 3v13H5Z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/>',
    folder: '<path d="M3.5 6.5h6l2 2h9v11h-17Z"/>',
    tag: '<path d="m12.5 3.5 8 8-7.5 7.5-8-8V3.5Z"/><circle cx="8.2" cy="8.2" r="1.2"/>',
    activity: '<path d="M3.5 12h4l2.5-7 4 14 2.5-7h4"/>',
    wifi: '<path d="M4 9.5a12 12 0 0 1 16 0M7 13a7.7 7.7 0 0 1 10 0M10 16.4a3.3 3.3 0 0 1 4 0"/><circle cx="12" cy="19.5" r=".6"/>',
    paperclip: '<path d="M20 11.5 12 19.5a5 5 0 0 1-7-7l8.5-8.5a3.4 3.4 0 0 1 4.8 4.8L9.6 17.5a1.8 1.8 0 0 1-2.5-2.5L15 7"/>',
    star: '<path d="m12 3.5 2.6 5.5 5.9.8-4.3 4.1 1.1 5.9L12 17l-5.3 2.8 1.1-5.9L3.5 9.8l5.9-.8Z"/>',
    copy: '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5v-4h-12v12h4"/>',
    archive: '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1.2"/><path d="M5 9v10.5h14V9M9.5 13h5"/>',
    inbox: '<path d="M3.5 13.5 6 4.5h12l2.5 9"/><path d="M3.5 13.5V20h17v-6.5"/><path d="M3.5 13.5h5l1 2h5l1-2h5"/>',
    globe: '<circle cx="12" cy="12" r="8.6"/><path d="M3.5 12h17M12 3.4c2.6 2.4 3.9 5.3 3.9 8.6S14.6 18.2 12 20.6c-2.6-2.4-3.9-5.3-3.9-8.6S9.4 5.8 12 3.4Z"/>',
    command: '<path d="M9 9h6v6H9Z"/><path d="M9 9V7a2.5 2.5 0 1 0-2.5 2.5H9Zm6 0h2.5A2.5 2.5 0 1 0 15 7v2Zm-6 6v2.5A2.5 2.5 0 1 1 6.5 15H9Zm6 0h2.5a2.5 2.5 0 1 1-2.5 2.5V15Z"/>',
    filterOff: '<path d="M4 5.5h16l-6.2 7.3v5.4L10.2 20v-7.2Z"/><path d="m4 3 17 17" stroke-linecap="round"/>',
    collapseAll: '<path d="m7 14 5-5 5 5"/><path d="m7 20 5-5 5 5"/><path d="m7 8 5-5 5 5"/>',
    building2: '<path d="M3.5 20.5V10l6-3.5V20.5"/><path d="M9.5 9h5l6 3.5v8M2 20.5h20"/><path d="M5.8 11.5h1.4M5.8 14.5h1.4M13 13h1.4M13 16.5h1.4"/>'
  };

  function icon(name, cls) {
    var path = ICONS[name] || ICONS.info;
    return '<svg class="ic ' + (cls || '') + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + path + '</svg>';
  }
  window.wsi = window.wsi || {};
  window.wsi.icon = icon;

  /* ---- navigation model (copy of the current app's rail, regrouped) ---- */
  var MODULES = [
    { id: 'command', label: 'Command', icon: 'gauge', items: [
      { t: 'Costing dashboard', h: 'dashboard.html' },
      { t: 'My work', h: '#', badge: 6 },
      { t: 'Approvals', h: 'table.html', badge: 4, tone: 'warn' }
    ] },
    { id: 'afe', label: 'AFE & cost', icon: 'receipt', items: [
      { t: 'AFE register', h: 'table.html' },
      { t: 'Cost estimation', h: '#' },
      { t: 'Costing sets & templates', h: '#' }
    ] },
    { id: 'daily', label: 'Daily cost', icon: 'drill', items: [
      { t: 'Daily cost register', h: 'form.html' },
      { t: 'Mud & chemicals', h: '#' },
      { t: 'Fuel & LIH', h: '#' },
      { t: 'Well cost analysis', h: '#' }
    ] },
    { id: 'wells', label: 'Rigs & wells', icon: 'layers', items: [
      { t: 'Portfolio overview', h: '#' },
      { t: 'Rigs', h: '#' },
      { t: 'Wells', h: '#' },
      { t: 'Blocks', h: '#' }
    ] },
    { id: 'ops', label: 'Well operations', icon: 'chart', items: [
      { t: 'Command centre', h: '#' },
      { t: 'Daily reports', h: '#' },
      { t: 'Well path', h: '#' }
    ] },
    { id: 'invoices', label: 'Invoices', icon: 'file', items: [
      { t: 'Invoice register', h: '#' },
      { t: 'New IDVS', h: '#' }
    ] },
    { id: 'master', label: 'Master data', icon: 'building', items: [
      { t: 'Services & vendors', h: '#' },
      { t: 'PO/SO orders', h: '#' }
    ] },
    { id: 'reports', label: 'Reports', icon: 'table', items: [
      { t: 'Report builder', h: '#' },
      { t: 'Well comparisons', h: '#' }
    ] },
    { id: 'admin', label: 'Workspace', icon: 'settings', items: [
      { t: 'People & roles', h: '#' },
      { t: 'Notifications', h: 'overlays.html' },
      { t: 'Audit log', h: '#' }
    ] }
  ];

  var current = document.body.dataset.module || 'command';
  var currentPage = document.body.dataset.page || 'Costing dashboard';

  function rail() {
    var groups = MODULES.map(function (m) {
      var open = m.id === current;
      var items = m.items.map(function (it) {
        var active = currentPage === it.t;
        var badge = it.badge ? '<span class="nav-badge" ' + (it.tone ? 'data-tone="' + it.tone + '"' : '') + '>' + it.badge + '</span>' : '';
        return '<a class="nav-item" href="' + it.h + '"' + (active ? ' aria-current="page"' : '') + '>' +
          icon(m.icon) + '<span>' + it.t + '</span>' + badge + '</a>';
      }).join('');
      return '<div class="nav-group">' +
        '<a class="nav-item" href="#" aria-expanded="' + (open ? 'true' : 'false') + '" data-group="' + m.id + '" onclick="return false">' +
        icon(m.icon) + '<span>' + m.label + '</span>' + icon('chevronR', 'chev') + '</a>' +
        (open ? '<div class="nav-sub">' + m.items.map(function (it) {
          return '<a href="' + it.h + '"' + (currentPage === it.t ? ' aria-current="page"' : '') + '>' + it.t + '</a>';
        }).join('') + '</div>' : '') +
        '</div>';
    }).join('');

    return '<aside class="rail" aria-label="Main navigation">' +
      '<div class="rail-brand">' +
        '<div class="mark">' + icon('drill') + '</div>' +
        '<div><div class="brand-word">WellSense<span>IQ</span></div><div class="brand-sub">Well operations</div></div>' +
      '</div>' +
      '<button class="ws-switch" type="button">' +
        '<span class="ws-avatar">NU</span>' +
        '<div style="min-width:0"><div class="ws-name">Niger Delta Upstream</div><div class="ws-env">Production · NG</div></div>' +
      '</button>' +
      '<nav class="rail-nav">' +
        '<div class="nav-label">Dock</div>' + groups +
      '</nav>' +
      '<div class="rail-foot">' +
        '<button class="rail-user" type="button">' +
          '<span class="avatar">AE</span>' +
          '<div style="min-width:0"><div class="ws-name">Adeola Eze</div><small>Workspace owner</small></div>' +
        '</button>' +
      '</div>' +
    '</aside>';
  }

  function topbar() {
    return '<header class="topbar">' +
      '<div class="crumbs">' +
        '<a href="index.html">' + (document.body.dataset.crumbRoot || 'WellSenseIQ') + '</a>' +
        '<span class="sep">' + icon('chevronR') + '</span>' +
        '<a href="#">' + currentPage + '</a>' +
        (document.body.dataset.crumb ? '<span class="sep">' + icon('chevronR') + '</span><span class="here">' + document.body.dataset.crumb + '</span>' : '') +
      '</div>' +
      '<div class="top-actions">' +
        '<button class="search-trigger" type="button" onclick="window.wsi.openCommand && window.wsi.openCommand()">' +
          icon('search') + '<span>Search or jump to…</span><span class="k"><span class="kbd">Ctrl</span><span class="kbd">K</span></span>' +
        '</button>' +
        '<button class="icon-btn" type="button" data-tip="Help & guide" title="Help & guide">' + icon('help') + '</button>' +
        '<button class="icon-btn" type="button" data-tip="Notifications" title="Notifications" onclick="window.wsi.openNotif && window.wsi.openNotif()">' + icon('bell') + '<span class="dot"></span></button>' +
        '<button class="icon-btn" type="button" data-theme-toggle title="Switch theme">' + icon('moon') + '</button>' +
        '<span style="width:5px"></span>' +
        '<button class="avatar" type="button" title="Adeola Eze — owner" style="border-width:0;cursor:pointer">AE</button>' +
      '</div>' +
    '</header>';
  }

  /* ---- notification tray (shared across samples) ---- */
  function notifTray() {
    return '<div class="popover" id="notifTray" style="position:fixed;right:14px;top:54px;width:min(380px,calc(100vw - 28px));display:none;z-index:64">' +
      '<div class="pop-head">' + icon('bell') + 'Notifications <span class="chip" data-tone="primary" style="margin-left:4px;height:19px;font-size:10px">6 new</span>' +
      '<button class="icon-btn" style="margin-left:auto;width:24px;height:24px" onclick="window.wsi.openNotif(false)">' + icon('x') + '</button></div>' +
      '<div style="max-height:390px;overflow-y:auto">' +
        [
          { tone: 'warn', ic: 'error', t: '<b>AFE 2026-014</b> is 9.2% over its approved estimate. Review committed items.', time: '12 min ago · Cost control', unread: 1 },
          { tone: '', ic: 'clipboard', t: '<b>C-12 mud chemistry</b> returned from the vendor with two quantities changed.', time: '38 min ago · Daily cost', unread: 1 },
          { tone: 'ok', ic: 'check', t: 'Your <b>Q4 drilling report</b> export finished — 132 KB, 3 sheets.', time: '1 h ago · Reports', unread: 1 },
          { tone: 'brass', ic: 'clock', t: '<b>7 daily sheets</b> are waiting for your review before period close.', time: '2 h ago · Daily cost', unread: 1 }
        ].map(function (n) {
          return '<div class="notif-item" data-unread="' + (n.unread ? 'true' : 'false') + '">' +
            '<span class="ni" data-tone="' + n.tone + '">' + icon(n.ic) + '</span>' +
            '<div style="min-width:0"><div class="nb">' + n.t + '</div><div class="nt">' + n.time + '</div></div>' +
            (n.unread ? '<span class="udot"></span>' : '') + '</div>';
        }).join('') +
        '<div class="notif-item" data-unread="false"><span class="ni" data-tone="ok">' + icon('check') + '</span>' +
        '<div><div class="nb"><b>Period close</b> for October completed with no unposted lines.</div><div class="nt">Yesterday · Finance</div></div></div>' +
      '</div>' +
      '<div class="pop-foot" style="display:flex;align-items:center"><a href="#" onclick="return false">See all notifications</a>' +
      '<button class="link-btn" style="margin-left:auto" onclick="window.wsi.toast(\'info\',\'All caught up\',\'Notifications marked as read.\')">Mark all read</button></div>' +
    '</div>';
  }

  /* ---- toasts ---- */
  function toastTone() { return document.getElementById('toasts') || (function () { var d = document.createElement('div'); d.className = 'toasts'; d.id = 'toasts'; document.body.appendChild(d); return d; })(); }
  var TOAST_ICON = { ok: 'check', warn: 'warn', danger: 'error', info: 'info' };
  window.wsi.toast = function (tone, title, message, action) {
    var host = toastTone();
    var el = document.createElement('div');
    el.className = 'toast'; el.setAttribute('data-tone', tone || 'ok'); el.setAttribute('role', 'status');
    el.innerHTML = '<span class="ti">' + icon(TOAST_ICON[tone] || 'info') + '</span>' +
      '<div class="tb"><div class="tt">' + title + '</div>' + (message ? '<div class="tm">' + message + '</div>' : '') +
      (action ? '<div class="ta"><button class="btn btn-sm btn-soft" type="button">' + action + '</button></div>' : '') +
      (tone === 'warn' || tone === 'info' ? '<div class="toast-progress"><i></i></div>' : '') + '</div>' +
      '<button class="tx" type="button" aria-label="Dismiss">' + icon('x') + '</button>';
    el.querySelector('.tx').addEventListener('click', function () { el.remove(); });
    host.appendChild(el);
    if (tone !== 'danger' && tone !== 'warn') setTimeout(function () { if (el.parentNode) el.remove(); }, 5200);
  };

  window.wsi.openNotif = function (force) {
    var tray = document.getElementById('notifTray');
    if (!tray) return;
    var open = force !== undefined ? force : tray.style.display === 'none';
    tray.style.display = open ? 'block' : 'none';
  };

  /* ---- theme ---- */
  function currentTheme() { return document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark'; }
  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    try { localStorage.setItem('wsi-sample-theme', theme); } catch (e) {}
    document.querySelectorAll('[data-theme-toggle]').forEach(function (b) { b.innerHTML = theme === 'dark' ? icon('sun') : icon('moon'); });
  }
  window.wsi.setTheme = applyTheme;
  window.wsi.theme = function () { return document.documentElement.getAttribute('data-theme') || 'light'; };

  /* ---- annotator: the "redesign notes" panel ---- */
  function annotator() {
    var notes = window.wsi.notes || [];
    if (!notes.length) return '';
    return '<div class="sample-note">' +
      '<button class="note-toggle" type="button" onclick="document.getElementById(\'notePanel\').dataset.open=document.getElementById(\'notePanel\').dataset.open===\'true\'?\'false\':\'true\'">' +
        icon('sparkle') + 'Redesign notes <span class="kbd">' + notes.length + '</span></button>' +
      '<div class="note-panel" id="notePanel" data-open="false">' +
        '<h5>' + (document.body.dataset.noteTitle || 'What changed here') + '</h5>' +
        '<div class="np-sub">' + (document.body.dataset.noteSub || 'Sample for the WellSenseIQ redesign proposal') + '</div>' +
        '<ul>' + notes.map(function (n) { return '<li>' + n + '</li>'; }).join('') + '</ul>' +
      '</div></div>';
  }

  /* ---- inject ---- */
  function mount() {
    // hydrate inline placeholders: <i data-i="money" class="ic"></i>
    document.querySelectorAll('[data-i]').forEach(function (el) {
      el.outerHTML = icon(el.getAttribute('data-i'), el.getAttribute('class') || '');
    });
    var shell = document.getElementById('shell');
    if (shell && shell.dataset.chrome !== 'none') {
      shell.insertAdjacentHTML('afterbegin', rail());
      var main = shell.querySelector('.main');
      if (main) main.insertAdjacentHTML('afterbegin', topbar());
      document.body.insertAdjacentHTML('beforeend', notifTray());
    }
    var note = annotator();
    if (note) document.body.insertAdjacentHTML('beforeend', note);
    // theme: saved preference wins, else light (dark pages set it in <head>)
    try {
      var saved = localStorage.getItem('wsi-sample-theme');
      if (saved) applyTheme(saved);
    } catch (e) {}
    document.querySelectorAll('[data-theme-toggle]').forEach(function (b) {
      b.addEventListener('click', function () { applyTheme(currentTheme()); });
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
