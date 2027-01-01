/* Only next-games carries a separate tip-off time. Home expires at tip-off. */
(() => {
  function check() {
    const now = Date.now();
    let delay = 60000;
    document.querySelectorAll('[data-preview-valid-until]').forEach(box => {
      const deadline = Date.parse(box.dataset.previewValidUntil);
      if (!Number.isFinite(deadline) || box.dataset.previewExpired) return;
      const phase = box.querySelector('.phase-label');
      if (now < deadline) {
        const start = Date.parse(box.dataset.previewStart);
        delay = Math.min(delay, deadline - now, start > now ? start - now : Infinity);
        if (phase && now >= start && phase.textContent === '試合前 ／ 今季平均 EFF') {
          phase.textContent = '試合当日 ／ 今季平均 EFF';
        }
        return;
      }
      box.dataset.previewExpired = 'true';
      box.querySelectorAll('.preview-selection,.fixture-date,.next-fixtures').forEach(e => e.hidden = true);
      if (phase) phase.textContent = '次戦情報 ／ 再確認待ち';
      const note = document.createElement('p');
      note.className = 'schedule-warning';
      note.setAttribute('role', 'status');
      const reason = box.dataset.previewStart ? '開催日が終わったか、' : '試合開始時刻または';
      note.textContent = reason + '資料の有効期限を過ぎたため、選手表を非表示にしています。次の更新まで公式日程をご確認ください。';
      (box.querySelector('h1,h2') || box).insertAdjacentElement('afterend', note);
      const link = box.querySelector('.primary-action');
      if (link) link.textContent = '日程と更新状況を見る →';
    });
    setTimeout(check, delay);
  }
  check();
})();
