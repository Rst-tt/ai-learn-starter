(() => {
  const row = document.querySelector('.sider-scrollbar [data-session-id][data-session-switch-target="normal"]')
    || document.querySelector('[data-session-id][data-session-switch-target="normal"]');
  let items = [];
  if (row) {
    const key = Object.keys(row).find(k => k.startsWith('__reactFiber'));
    let f = key ? row[key] : null;
    for (let i = 0; i < 25 && f; i++, f = f.return) {
      const flat = f.memoizedProps && f.memoizedProps.flattenedItems;
      if (Array.isArray(flat)) {
        for (const it of flat) {
          const s = it && it.data && it.data.session;
          if (!s || !s.sessionId) continue;
          items.push({
            id: s.sessionId,
            title: s.summary || s.title || '',
            url: 'https://www.qianwen.com/chat/' + s.sessionId,
            created_at: Number(s.createTime || 0) || null,
            updated_at: Number(s.updatedTime || s.modifiedTime || 0) || null,
            bucket: ''
          });
        }
        break;
      }
    }
  }
  if (!items.length) {
    const seen = new Set();
    for (const r of document.querySelectorAll('.sider-scrollbar [data-session-id][data-session-switch-target="normal"]')) {
      const id = r.getAttribute('data-session-id');
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const t = (r.querySelector('.text-ellipsis')?.textContent || r.textContent || '').trim();
      items.push({id, title: t, url: 'https://www.qianwen.com/chat/' + id, created_at: null, updated_at: null, bucket: ''});
    }
  }
  return JSON.stringify({title: document.title, url: location.href, items});
})()
