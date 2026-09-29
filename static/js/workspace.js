/* Shared interactions; all state-changing authorization remains server-side. */
(() => {
  const dialog = document.getElementById('evidence-dialog');
  let previousFocus;
  window.previewDocument = (value, title, isPdf) => {
    const url = new URL(value, location.href);
    if (!['http:', 'https:'].includes(url.protocol)) return;
    previousFocus = document.activeElement;
    document.getElementById('evidence-title').textContent = title || 'Vista previa de evidencia';
    document.getElementById('evidence-download').href = url.href;
    const content = document.getElementById('evidence-content');
    const media = document.createElement(isPdf || url.pathname.toLowerCase().endsWith('.pdf') ? 'iframe' : 'img');
    media.src = url.href;
    media.title = title || 'Documento adjunto';
    media.alt = title || 'Evidencia adjunta';
    content.replaceChildren(media);
    dialog.showModal();
  };
  window.openPreview = (url, title) => window.previewDocument(url, title);
  window.closePreviewModal = () => dialog.close();
  window.closePreview = window.closePreviewModal;
  window.closePreviewModalSafe = window.closePreviewModal;
  dialog.addEventListener('close', () => {
    document.getElementById('evidence-content').replaceChildren();
    previousFocus?.focus();
  });
  dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
  const toggle = document.getElementById('nav-toggle');
  const shade = document.querySelector('.sidebar-shade');
  function setNavigation(open) {
    document.body.classList.toggle('nav-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    shade.hidden = !open;
    if (open) document.querySelector('.workspace-link').focus(); else toggle.focus();
  }
  toggle.addEventListener('click', () => setNavigation(!document.body.classList.contains('nav-open')));
  shade.addEventListener('click', () => setNavigation(false));
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && document.body.classList.contains('nav-open')) setNavigation(false); });
  function enhance(root = document) {
    root.querySelectorAll('table').forEach(table => {
      if (table.parentElement.classList.contains('table-scroll')) return;
      const wrap = document.createElement('div'); wrap.className = 'table-scroll';
      wrap.tabIndex = 0; wrap.setAttribute('role', 'region'); wrap.setAttribute('aria-label', 'Tabla de registros');
      table.before(wrap); wrap.append(table);
    });
    root.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=submit]),select,textarea').forEach(input => {
      input.classList.add('form-control');
      if (input.required) input.setAttribute('aria-required', 'true');
    });
    root.querySelectorAll('.errorlist').forEach((errors, index) => {
      errors.classList.add('field-error'); errors.setAttribute('role', 'alert');
      if (!errors.id) errors.id = `field-error-${index}`;
      const container = errors.closest('.form-group, .field, td, div');
      const input = container?.querySelector('input:not([type=hidden]),select,textarea');
      if (input) {
        input.setAttribute('aria-invalid', 'true');
        input.setAttribute('aria-describedby', [input.getAttribute('aria-describedby'), errors.id].filter(Boolean).join(' '));
      }
    });
    root.querySelectorAll('button[title],a[title]').forEach(el => { if (!el.textContent.trim()) el.setAttribute('aria-label', el.title); });
    root.querySelectorAll('form').forEach(form => {
      if (form.dataset.enhanced) return;
      form.dataset.enhanced = 'true';
      if ((form.method || 'get').toLowerCase() === 'get' && !form.matches('[role="search"],[data-no-filter-enhance]') && form.querySelector('select,input:not([type=hidden])')) {
        form.setAttribute('aria-label', 'Filtrar registros');
        const clear = document.createElement('a'); clear.href = location.pathname; clear.className = 'filter-clear'; clear.textContent = 'Limpiar filtros'; form.append(clear);
      } else if (form.querySelector('[required]')) {
        const note = document.createElement('p'); note.className = 'required-note'; note.textContent = 'Completa los campos obligatorios indicados con *.'; form.prepend(note);
        form.querySelectorAll('[required][id]').forEach(input => {
          const label = form.querySelector(`label[for="${CSS.escape(input.id)}"]`);
          if (label && !label.textContent.includes('*')) label.append(' *');
        });
      }
    });
    window.lucide?.createIcons();
  }
  enhance();
  document.body.addEventListener('htmx:afterSwap', () => enhance());
  document.addEventListener('submit', e => {
    const form = e.target;
    if (form.method.toLowerCase() !== 'post' || form.hasAttribute('hx-post') || e.defaultPrevented) return;
    if (form.dataset.submitting) { e.preventDefault(); return; }
    form.dataset.submitting = 'true'; form.setAttribute('aria-busy', 'true');
    const submitter = e.submitter;
    if (submitter && !submitter.dataset.originalLabel) {
      submitter.dataset.originalLabel = submitter.innerHTML;
      submitter.textContent = 'Procesando…';
    }
    // Preserve the submitter's name/value; don't disable it before serialization.
    setTimeout(() => form.querySelectorAll('button[type=submit],input[type=submit]').forEach(b => { b.disabled = true; }), 0);
  });
  window.addEventListener('pageshow', () => document.querySelectorAll('form[data-submitting]').forEach(form => {
    delete form.dataset.submitting; form.removeAttribute('aria-busy');
    form.querySelectorAll('[type=submit]').forEach(b => {
      b.disabled = false;
      if (b.dataset.originalLabel) { b.innerHTML = b.dataset.originalLabel; delete b.dataset.originalLabel; }
    });
  }));
  document.body.addEventListener('htmx:responseError', () => {
    document.getElementById('feedback').textContent = 'No se pudo completar la operación. Revisa tu conexión y vuelve a intentarlo.';
  });
  document.body.addEventListener('htmx:wsError', () => {
    const status = document.getElementById('live-status');
    if (status) { status.className = 'alert alert-warning'; status.textContent = 'La actualización en tiempo real está desconectada. Puedes actualizar la página para ver los cambios.'; }
  });
  // Restore a list's last query only on explicit return links, never on a clear-filter link.
  const key = 'efintel-list:' + location.pathname;
  if (document.querySelector('.pagination')) sessionStorage.setItem(key, location.search);
  document.querySelectorAll('a').forEach(link => {
    if (!/volver|cancelar/i.test(link.textContent)) return;
    const url = new URL(link.href, location.href);
    if (url.origin === location.origin && !url.search) {
      url.search = sessionStorage.getItem('efintel-list:' + url.pathname) || ''; link.href = url.href;
    }
  });
})();
