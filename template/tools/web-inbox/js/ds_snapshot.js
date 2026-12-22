(() => {
  const ZERO = /\u200b/g;
  const BLOCK = new Set(['div','p','section','article','main','header','footer','aside','dl','dt','dd']);
  function txt(s) { return String(s || '').replace(ZERO, '').replace(/\u00a0/g, ' '); }
  function normalize(s) {
    s = txt(s).replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n');
    return s.trim();
  }
  function texOf(el) {
    const a = el.querySelector('annotation[encoding="application/x-tex"]');
    return a ? a.textContent.trim() : '';
  }
  function childrenMd(el) {
    let out = '';
    for (const ch of el.childNodes) out += md(ch);
    return out;
  }
  function md(node) {
    if (!node) return '';
    if (node.nodeType === 3) return txt(node.nodeValue).replace(/\s+/g, ' ');
    if (node.nodeType !== 1) return '';
    const el = node, tag = el.tagName.toLowerCase();
    if (['script','style','svg','button','noscript','template','select','textarea'].includes(tag)) return '';
    if (el.classList.contains('katex-display')) {
      const t = texOf(el);
      return t ? `\n\n$$\n${t}\n$$\n\n` : '';
    }
    if (el.classList.contains('katex')) {
      const t = texOf(el);
      if (!t) return '';
      const disp = !!el.closest('.katex-display');
      return disp ? `\n\n$$\n${t}\n$$\n\n` : `$${t}$`;
    }
    if (tag === 'pre') {
      let codeEl = el.querySelector('code') || el;
      let code = codeEl.textContent.replace(ZERO, '');
      let lang = '';
      const cls = String((codeEl.className || '') + ' ' + (el.className || ''));
      const m = cls.match(/(?:language-|lang-)([\w+#-]+)/);
      if (m) lang = m[1];
      const fence = code.includes('```') ? '````' : '```';
      return `\n\n${fence}${lang}\n${code.replace(/\n+$/, '')}\n${fence}\n\n`;
    }
    if (tag === 'table') {
      const rows = [...el.querySelectorAll('tr')].map(tr => [...tr.children].filter(c => ['TD','TH'].includes(c.tagName)).map(c => normalize(md(c)).replace(/\n+/g, '<br>').replace(/\|/g, '\\|')));
      if (!rows.length) return '';
      const width = Math.max(...rows.map(r => r.length));
      const pad = r => { const a = r.slice(); while (a.length < width) a.push(''); return a; };
      const first = rows[0];
      let out = `\n\n| ${pad(first).join(' | ')} |\n| ${Array(width).fill('---').join(' | ')} |\n`;
      for (const r of rows.slice(1)) out += `| ${pad(r).join(' | ')} |\n`;
      return out + '\n';
    }
    if (tag === 'ul' || tag === 'ol') {
      let idx = Number(el.getAttribute('start') || 1);
      const lines = [];
      for (const li of [...el.children].filter(c => c.tagName === 'LI')) {
        let body = '';
        const subs = [];
        for (const ch of li.childNodes) {
          if (ch.nodeType === 1 && (ch.tagName === 'UL' || ch.tagName === 'OL')) subs.push(ch);
          else body += md(ch);
        }
        body = normalize(body).replace(/\n/g, ' ');
        lines.push(`${tag === 'ol' ? (idx++) + '. ' : '- '}${body}`);
        for (const sub of subs) lines.push(md(sub).trim().split('\n').map(l => '  ' + l).join('\n'));
      }
      return '\n\n' + lines.join('\n') + '\n\n';
    }
    if (tag === 'blockquote') {
      const body = normalize(childrenMd(el));
      return '\n\n' + body.split('\n').map(l => '> ' + l).join('\n') + '\n\n';
    }
    if (tag === 'br') return '\n';
    if (tag === 'hr') return '\n\n---\n\n';
    if (/^h[1-6]$/.test(tag)) {
      const body = normalize(childrenMd(el)).replace(/\n+/g, ' ');
      return body ? `\n\n${'#'.repeat(Number(tag[1]))} ${body}\n\n` : '';
    }
    if (tag === 'img') return `[图片${el.alt ? ': ' + txt(el.alt) : ''}]`;
    if (tag === 'a') {
      const label = normalize(childrenMd(el));
      const href = el.getAttribute('href') || '';
      return href && label ? `[${label}](${href})` : label;
    }
    if (tag === 'strong' || tag === 'b') { const b = normalize(childrenMd(el)).replace(/\n+/g, ' '); return b ? `**${b}**` : ''; }
    if (tag === 'em' || tag === 'i') { const b = normalize(childrenMd(el)).replace(/\n+/g, ' '); return b ? `*${b}*` : ''; }
    if (tag === 'del' || tag === 's') { const b = normalize(childrenMd(el)).replace(/\n+/g, ' '); return b ? `~~${b}~~` : ''; }
    if (tag === 'code') { const b = txt(el.textContent).replace(/\n/g, ' ').trim(); return b ? '`' + b.replace(/`/g, '\\`') + '`' : ''; }
    let inner = childrenMd(el);
    if (BLOCK.has(tag)) return `\n\n${inner}\n\n`;
    return inner;
  }
  function imgs(root) {
    if (!root) return [];
    return [...root.querySelectorAll('img')].map((im, i) => ({
      index: i + 1,
      src: im.currentSrc || im.src || '',
      alt: im.alt || '',
      width: im.naturalWidth || 0,
      height: im.naturalHeight || 0
    })).filter(im => im.src && !im.src.startsWith('data:image/svg'));
  }
  const list = document.querySelector('.ds-virtual-list');
  let scroller = list;
  while (scroller && !(scroller.scrollHeight > scroller.clientHeight + 5)) scroller = scroller.parentElement;
  const items = [...document.querySelectorAll('.ds-virtual-list-visible-items > [data-virtual-list-item-key]')].map(item => {
    const key = item.getAttribute('data-virtual-list-item-key');
    const user = item.classList.contains('_9663006') || !!item.querySelector('.ds-message .fbb737a4');
    if (user) {
      const root = item.querySelector('.ds-message .fbb737a4') || item.querySelector('.ds-message');
      const images = imgs(root || item);
      let markdown = root ? normalize(md(root)) : '';
      if (!markdown && images.length) markdown = images.map((_, i) => `[图片 ${i + 1}]`).join('\n\n');
      return { key, role: 'user', markdown, images };
    }
    const root = item.querySelector('.ds-assistant-message-main-content');
    const markdown = root ? normalize(md(root)) : '';
    return {
      key, role: 'assistant', markdown, images: imgs(root),
      complete: !!root && markdown.length > 0,
      stopped: /内容由 AI 生成/.test(markdown) ? false : false
    };
  });
  return JSON.stringify({
    title: document.title,
    url: location.href,
    scroll: scroller ? {height: scroller.scrollHeight, client: scroller.clientHeight, top: scroller.scrollTop} : null,
    items
  });
})()
