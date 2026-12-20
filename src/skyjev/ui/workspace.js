(() => {
  const {app, spec, records, colors} = /*CONFIG*/;
  const root = document.querySelector('main');
  root.className = app;
  let current;
  // Only the judge reads this function. Model requests contain visible UI data.
  window.readRecords = () => structuredClone(records);

  function add(parent, tag, text, cls='') {
    const el = document.createElement(tag);
    el.textContent = text;
    el.className = cls;
    parent.append(el);
    return el;
  }

  function button(parent, label, run, cls='') {
    const el = add(parent, 'button', label, cls);
    el.type = 'button';
    el.onclick = run;
    return el;
  }

  function start(heading, back) {
    root.replaceChildren();
    window.scrollTo(0, 0);
    const header = add(root, 'header', '');
    add(header, 'strong', spec.title);
    if (back) button(header,'Back',back,'back');
    add(root, 'h1', heading);
  }

  function list() {
    start('All ' + spec.title.toLowerCase());
    const group = add(root, 'section', '', 'list');
    for (const row of records) {
      const el = button(group,row.name,() => {
        current = row;
        detail();
      });
      el.ariaLabel = row.name;
      add(el,'span',[...Object.values(row.fields), ...row.flags, row.marker].filter(Boolean).join('  ·  '));
    }
  }

  function detail(note='') {
    start(current.name, list);
    const info = [
      ...spec.menus.map(([field]) => field + ': ' + current.fields[field]),
      'Marker: ' + (current.marker || 'None')
    ];
    add(root,'p',info.join('  ·  '),'info');
    const flags = add(root, 'section', '', 'flags');
    for (const flag of spec.flags) {
      const active = current.flags.includes(flag);
      const toggle = button(flags, active ? flag+' ✓' : flag, () => {
        current.flags = spec.flags.filter(k => k === flag || current.flags.includes(k));
        detail(flag+' applied to '+current.name);
      });
      toggle.disabled = active;
    }
    const menus = add(root,'section','','options');
    for (const [field, options] of spec.menus)
      button(menus,field,() => pick(field,options));
    button(menus,'Marker',marker);
    button(root,'Edit '+spec.editor,edit,'edit');
    if (note) add(root,'p',note,'feedback');
  }

  function subpage(title) {
    start(title,() => detail());
    add(root, 'p', current.name, 'info');
    return add(root,'section','','options');
  }

  function pick(field, choices) {
    const group = subpage('Choose '+field);
    for (const choice of choices) {
      button(group,choice,() => {
        current.fields[field]=choice;
        detail(field+' set to '+choice+' for '+current.name);
      }).disabled = current.fields[field] === choice;
    }
  }

  function marker() {
    const group = subpage('Choose marker');
    for (const color of colors) {
      const swatch = button(group, '', () => {
        current.marker = color;
        detail('Marker set to '+color+' for '+current.name);
      }, 'swatch');
      // Same accessible label, geometry independent of hue. Pixel evidence is necessary.
      swatch.ariaLabel = 'Swatch';
      swatch.style.backgroundColor = {red:'#df3435',green:'#0ba05d',blue:'#1d65e3'}[color];
    }
  }

  function edit() {
    const group = subpage('Edit '+spec.editor);
    const field = add(group,'input','');
    field.type = 'text';
    field.ariaLabel = spec.editor;
    field.value = current.name;
    const save = button(group,'Save',() => {
      current.name = field.value;
      detail(spec.editor+' saved as '+current.name);
    }, 'primary');
    save.disabled = true;
    field.oninput = () => {
      save.disabled = !field.value.trim() || field.value === current.name;
    };
  }

  list();
})();
