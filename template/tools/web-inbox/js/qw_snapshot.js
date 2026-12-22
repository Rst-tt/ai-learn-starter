(() => {
  const ZERO = /\u200b/g;
  const BLOCK = new Set(['div','p','section','article','main','header','footer','aside','dl','dt','dd']);
  function txt(s) { return String(s || '').replace(ZERO, '').replace(/\u00a0/g, ' '); }
  function normalize(s) {
    s = txt(s).replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n');
    return s.trim();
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
    if (el.classList.contains('qk-md-katext')) {
      const t = (el.getAttribute('aria-label') || '').trim();
      if (!t) return '';
      const block = String(el.className).includes('qk-md-katext-block');
      return block ? `\n\n$$\n${t}\n$$\n\n` : `$${t}$`;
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
      let out = `\n\n| ${pad(rows[0]).join(' | ')} |\n| ${Array(width).fill('---').join(' | ')} |\n`;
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
    })).filter(im => im.src && !im.src.startsWith('data:image/svg')
      && !/\/static\/image\/(load-day|play-day)\.png/.test(im.src)
      && !/g\.alicdn\.com\/code\/npm\//.test(im.src));
  }
  const scroller = document.querySelector('#message-list-scroller');
  const rounds = [...document.querySelectorAll('.chat-round')].map((r, i) => {
    const id = r.getAttribute('data-chat') || ('round-' + i);
    const pos = r.getAttribute('data-chat-pos');
    const qCards = [...r.querySelectorAll('.message-card-wrap.question')];
    const qTexts = [];
    const qImages = [];
    for (const q of qCards) {
      const t = normalize(q.querySelector('.question-text-card')?.textContent || '');
      if (t) qTexts.push(t);
      qImages.push(...imgs(q));
    }
    const answers = [...r.querySelectorAll('.chat-answers-card-wrap')];
    let aMarkdown = [];
    let aImages = [];
    let incomplete = false;
    if (answers.length) {
      for (const a of answers) {
        const blocks = [...a.querySelectorAll('.qk-markdown')];
        if (blocks.length) {
          for (const b of blocks) { const s = normalize(md(b)); if (s) aMarkdown.push(s); }
        } else {
          const t = normalize(a.innerText || a.textContent || '');
          if (t) aMarkdown.push(t);
        }
        aImages.push(...imgs(a));
        if (/这条消息已停止/.test(a.innerText || '')) incomplete = true;
      }
    }
    const qMarkdown = qTexts.join('\n\n') || (qImages.length ? qImages.map((_, j) => `[图片 ${j + 1}]`).join('\n\n') : '');
    return {
      id, pos: pos ? Number(pos) : null,
      question: {
        markdown: qMarkdown, images: qImages,
        image_slots: r.querySelectorAll('.message-card-wrap.question img[src*="workspace-zb-cdn.qianwen.com"]').length
      },
      answer: {
        markdown: aMarkdown.join('\n\n'), images: aImages, image_slots: aImages.length,
        incomplete: incomplete || !aMarkdown.length
      }
    };
  });
  return JSON.stringify({
    title: document.title,
    url: location.href,
    scroll: scroller ? {height: scroller.scrollHeight, client: scroller.clientHeight, top: scroller.scrollTop} : null,
    rounds
  });
})()
