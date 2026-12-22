(async () => {
  // Use the already logged-in page to read its own session index. The token is
  // used only inside the page for this GET and is never returned or stored.
  try {
    const raw = localStorage.getItem('userToken');
    const token = raw && JSON.parse(raw).value;
    if (token) {
      const r = await fetch('/api/v0/chat_session/fetch_page?lte_cursor.pinned=false', {
        headers: {Authorization: 'Bearer ' + token},
        credentials: 'include'
      });
      if (r.ok) {
        const j = await r.json();
        const ds = (j.data && j.data.biz_data && j.data.biz_data.chat_sessions) || [];
        const items = ds.filter(s => s && s.id).map(s => ({
          id: s.id, title: s.title || '', url: 'https://chat.deepseek.com/a/chat/s/' + s.id,
          updated_at: s.updated_at ? Number(s.updated_at) * 1000 : null, bucket: ''
        }));
        if (items.length) return JSON.stringify({title: document.title, url: location.href, items, source: 'api'});
      }
    }
  } catch (e) {}
  const seen = new Set();
  const items = [];
  for (const a of document.querySelectorAll('a[href^="/a/chat/s/"]')) {
    const href = a.getAttribute('href') || '';
    const id = href.split('/').filter(Boolean).pop() || '';
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const parent = a.parentElement;
    let bucket = '';
    if (parent) {
      for (const ch of parent.children) {
        if (ch === a) break;
        const t = (ch.innerText || '').trim();
        if (t && !ch.querySelector('a[href^="/a/chat/s/"]')) bucket = t;
      }
    }
    const title = ((a.querySelector('.c08e6e93')?.innerText || a.innerText || '').trim().split('\n')[0] || '');
    items.push({id, title, url: new URL(href, location.origin).href, updated_at: null, bucket});
  }
  return JSON.stringify({title: document.title, url: location.href, items, source: 'dom'});
})()
