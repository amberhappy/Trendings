function selectPeriod(key) {
  document.querySelectorAll('.period-tabs button').forEach(button => button.classList.toggle('active', button.dataset.period === key));
  document.querySelectorAll('.period-content').forEach(panel => panel.classList.toggle('active', panel.id === `period-${key}`));
}

const avatarDiagnostics = [];
function avatarImageLoaded(img) {
  const box = img.closest('.avatar-box');
  if (box) box.dataset.avatarState = 'loaded';
  avatarDiagnostics.push({ owner: box?.dataset.owner, state: 'loaded', src: (img.getAttribute('src') || '').startsWith('data:') ? 'embedded data URI' : img.getAttribute('src'), naturalWidth: img.naturalWidth, naturalHeight: img.naturalHeight });
  updateDebugPanel();
}
function avatarImageFailed(img) {
  const box = img.closest('.avatar-box');
  if (box) {
    box.dataset.avatarState = 'failed';
    img.hidden = true;
    const fallback = box.querySelector('.avatar-fallback');
    if (fallback) fallback.hidden = false;
  }
  avatarDiagnostics.push({ owner: box?.dataset.owner, state: 'browser_load_failed', src: (img.getAttribute('src') || '').startsWith('data:') ? 'embedded data URI' : img.getAttribute('src'), currentSrc: (img.currentSrc || '').startsWith('data:') ? 'embedded data URI' : img.currentSrc });
  console.error('[avatar-debug] Browser failed to load local avatar', avatarDiagnostics[avatarDiagnostics.length - 1]);
  updateDebugPanel();
}
function updateDebugPanel(extra = {}) {
  const panel = document.getElementById('debug-output');
  if (!panel) return;
  const posters = [...document.querySelectorAll('.poster')].map(p => {
    const rect = p.getBoundingClientRect();
    const rows = [...p.querySelectorAll('.project-row')].map((r, i) => {
      const b = r.getBoundingClientRect();
      return { row: i + 1, rank: r.querySelector('.rank-number')?.textContent, x: +b.x.toFixed(2), y: +b.y.toFixed(2), width: +b.width.toFixed(2), height: +b.height.toFixed(2), right: +b.right.toFixed(2) };
    });
    return { id: p.id, width: +rect.width.toFixed(2), height: +rect.height.toFixed(2), scrollWidth: p.scrollWidth, scrollHeight: p.scrollHeight, rows };
  });
  const images = [...document.querySelectorAll('.avatar-box')].map(box => ({ owner: box.dataset.owner, state: box.dataset.avatarState, src: box.querySelector('img')?.getAttribute('src'), naturalWidth: box.querySelector('img')?.naturalWidth }));
  panel.textContent = JSON.stringify({ timestamp: new Date().toISOString(), imageCount: images.length, loadedImages: images.filter(x => x.state === 'loaded').length, failedImages: images.filter(x => x.state === 'failed').length, images, posters, ...extra }, null, 2);
}

async function exportPosterPng(id, button) {
  const originalText = button.textContent;
  button.disabled = true;
  button.textContent = '正在生成...';
  const debug = { posterId: id, stage: 'start', errors: [] };
  try {
    if (typeof html2canvas === 'undefined') throw new Error('PNG 导出组件加载失败，请检查网络后刷新页面。');
    const poster = document.getElementById(id);
    if (!poster) throw new Error(`找不到海报：${id}`);

    debug.posterRectBefore = (() => { const r = poster.getBoundingClientRect(); return { x:r.x, y:r.y, width:r.width, height:r.height, scrollWidth:poster.scrollWidth, scrollHeight:poster.scrollHeight }; })();
    debug.imageStatesBefore = [...poster.querySelectorAll('img')].map(img => ({ src:img.getAttribute('src'), complete:img.complete, naturalWidth:img.naturalWidth, naturalHeight:img.naturalHeight }));
    await document.fonts.ready;
    await Promise.all([...poster.querySelectorAll('img')].map(async img => {
      if (img.complete && img.naturalWidth > 0) return;
      await new Promise(resolve => {
        const done = () => resolve();
        img.addEventListener('load', done, { once:true });
        img.addEventListener('error', done, { once:true });
        setTimeout(done, 8000);
      });
    }));
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    debug.imageStatesAfter = [...poster.querySelectorAll('img')].map(img => ({ src:img.getAttribute('src'), complete:img.complete, naturalWidth:img.naturalWidth, naturalHeight:img.naturalHeight }));
    debug.rowRectsBefore = [...poster.querySelectorAll('.project-row')].map(row => { const r=row.getBoundingClientRect(); return { rank:row.querySelector('.rank-number')?.textContent, x:r.x, y:r.y, width:r.width, height:r.height, right:r.right, bottom:r.bottom }; });
    debug.stage = 'html2canvas';
    // Keep the original 1080px width, but capture the full poster height after
    // description wrapping has expanded any rows beyond their 111px minimum.
    const posterRect = poster.getBoundingClientRect();
    const captureWidth = Math.ceil(Math.max(posterRect.width, poster.scrollWidth));
    const captureHeight = Math.ceil(Math.max(posterRect.height, poster.scrollHeight));
    debug.captureSize = { width: captureWidth, height: captureHeight };

    const canvas = await html2canvas(poster, {
      backgroundColor: '#f7f3ea', scale: 1, width: captureWidth, height: captureHeight,
      windowWidth: captureWidth, windowHeight: captureHeight, scrollX: 0, scrollY: 0,
      useCORS: true, allowTaint: false, logging: true,
      onclone: clonedDocument => {
        const clonedPoster = clonedDocument.getElementById(id);
        if (!clonedPoster) return;
        clonedPoster.style.cssText += ';box-sizing:border-box!important;width:1080px!important;height:auto!important;min-height:1440px!important;min-width:1080px!important;max-width:1080px!important;transform:none!important;margin:0!important;overflow:visible!important;box-shadow:none!important;';
        const list = clonedPoster.querySelector('.project-list');
        if (list) list.style.cssText += ';box-sizing:border-box!important;display:grid!important;width:100%!important;height:auto!important;min-height:1110px!important;flex:0 0 auto!important;overflow:visible!important;grid-template-rows:repeat(10,minmax(111px,auto))!important;';
        clonedPoster.querySelectorAll('.project-row').forEach(row => {
          row.style.cssText += ';box-sizing:border-box!important;height:auto!important;min-height:111px!important;overflow:visible!important;';
        });
        const cloneRect = clonedPoster.getBoundingClientRect();
        debug.clonePosterRect = { x:cloneRect.x, y:cloneRect.y, width:cloneRect.width, height:cloneRect.height, scrollWidth:clonedPoster.scrollWidth, scrollHeight:clonedPoster.scrollHeight };
        debug.cloneRows = [...clonedPoster.querySelectorAll('.project-row')].map(row => { const r=row.getBoundingClientRect(); return { rank:row.querySelector('.rank-number')?.textContent.trim(), x:r.x, y:r.y, width:r.width, height:r.height, right:r.right, bottom:r.bottom }; });
        clonedPoster.querySelectorAll('.avatar-box img').forEach(img => { img.loading = 'eager'; });
      }
    });
    debug.canvas = { width: canvas.width, height: canvas.height };
    if (canvas.width !== captureWidth || canvas.height !== captureHeight) throw new Error(`导出尺寸异常：${canvas.width}×${canvas.height}，预期 ${captureWidth}×${captureHeight}`);
    debug.stage = 'download';
    const link = document.createElement('a'); link.download = `${id}.png`; link.href = canvas.toDataURL('image/png'); link.click();
    debug.stage = 'success';
  } catch (error) {
    debug.stage = 'failed'; debug.errors.push({ name:error.name, message:error.message, stack:error.stack });
    console.error('[png-debug]', debug);
    alert(`PNG 导出失败：${error.message}\n详细信息请查看页面下方“头像 / PNG 导出调试信息”或浏览器控制台。`);
  } finally {
    updateDebugPanel({ lastExport: debug });
    button.disabled = false; button.textContent = originalText;
  }
}
function printPoster(id) {
  document.querySelectorAll('.period-content').forEach(panel => panel.classList.toggle('print-active', panel.contains(document.getElementById(id))));
  window.print();
}
window.addEventListener('afterprint', () => document.querySelectorAll('.period-content').forEach(panel => panel.classList.remove('print-active')));
window.addEventListener('load', () => {
  updateDebugPanel();
  setTimeout(updateDebugPanel, 1200);
  console.info('[avatar-debug] diagnostics ready', { images:document.querySelectorAll('.avatar-box').length, posters:document.querySelectorAll('.poster').length });
});
