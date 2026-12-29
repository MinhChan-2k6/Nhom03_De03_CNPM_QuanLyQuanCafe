'use strict';
(() => {
  const results = document.querySelector('#menu-results');
  if (results) {
    let loading = false;
    function count() {
      const out = results.querySelector('[data-total]');
      const n = results.querySelectorAll('article').length;
      out.textContent = n ? 'Đã hiển thị ' + n + ' / ' + out.dataset.total + ' món' : '';
    }
    count();
    results.addEventListener('click', async event => {
      const link = event.target.closest('a.more');
      if (!link || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      if (loading) return;
      loading = true;
      const url = new URL(link.href);
      url.searchParams.set('partial','1');
      link.textContent = 'Đang tải…';
      try {
        const response = await fetch(url);
        if (!response.ok || response.redirected) throw Error();
        const doc = new DOMParser().parseFromString(await response.text(),'text/html');
        const more = doc.querySelector('#more-area');
        const cards = Array.from(doc.querySelectorAll('[data-dish]')).filter(el =>
          !results.querySelector('[data-dish="'+el.dataset.dish+'"]'));
        if (!more) throw Error();
        results.querySelector('#dishes').append(...cards);
        results.querySelector('#more-area').replaceWith(more);
        count();
        if (cards.length) {
          cards[0].querySelector('button').focus({preventScroll:true});
          cards[0].scrollIntoView({block:'nearest'});
        }
      } catch {
        link.textContent = 'Tải lại món';
      } finally { loading = false; }
    });
  }

  const portrait = document.querySelector('#portrait');
  if (portrait) {
    const input = document.querySelector('[name=avatar]');
    let preview;
    const old = portrait.getAttribute('src');
    input.onchange = () => {
      const file = input.files[0];
      if (preview) URL.revokeObjectURL(preview);
      input.setCustomValidity('');
      if (file && file.size > 3*1024*1024) {
        input.setCustomValidity('Ảnh tối đa 3 MB.');
        input.reportValidity();
      }
      preview = file && input.validity.valid ? URL.createObjectURL(file) : null;
      portrait.hidden = !(preview || old);
      if (!portrait.hidden) portrait.src = preview || old;
    };
  }

  const feed = document.querySelector('#order-feed');
  if (!feed) return;
  const refresh = document.querySelector('#refresh-orders');
  const notice = document.querySelector('#refresh-status');
  let previous = null;
  let querying=false;
  let noticeUntil=0;
  async function checkPayment(button) {
    if (querying || document.hidden || refresh.disabled) return;
    querying=true;
    button.disabled=true;
    const {checkOrder,csrf,ref}=button.dataset;
    notice.textContent='Đang kiểm tra kết quả với VNPay…';
    try {
      const response=await fetch('/vnpay/status/'+checkOrder,{
        method:'POST',body:new URLSearchParams({csrf,ref})
      });
      if (response.status===403) {location.reload();return;}
      const data=await response.json();
      if (!response.ok && !data.refresh) throw Error();
      notice.textContent=data.message || 'Trạng thái đơn đã thay đổi.';
    } catch {
      notice.textContent='Chưa kiểm tra được. Vui lòng báo thu ngân và không thanh toán lại.';
    } finally {
      noticeUntil=Date.now()+12000;
      querying=false;
      button.disabled=false;
      await sync();
    }
  }
  feed.addEventListener('click',event=>{
    const button=event.target.closest('[data-check-order]');
    if (button) checkPayment(button);
  });
  async function sync(manual=false) {
    if (refresh.disabled || document.hidden || querying) return;
    refresh.disabled = true;
    try {
      const url = new URL(location.href);
      url.searchParams.set('partial','1');
      const response = await fetch(url,{cache:'no-store'});
      if (!response.ok) throw Error();
      const content = await response.text();
      const doc = new DOMParser().parseFromString(content,'text/html');
      if (!doc.querySelector('#history')) {location.reload();return;}
      if (content !== previous) {
        const states = new Map([...feed.querySelectorAll('details')].map(d=>[d.dataset.receipt,d.open]));
        for (const el of doc.querySelectorAll('details')) {
          if (states.has(el.dataset.receipt)) el.open = states.get(el.dataset.receipt);
        }
        feed.replaceChildren(...doc.body.children);
        previous = content;
      }
      if (manual || Date.now()>noticeUntil) notice.textContent = manual ? 'Đã cập nhật đơn hàng.' : '';
    } catch {
      notice.textContent = 'Chưa cập nhật được đơn hàng. Vui lòng thử lại.';
    } finally { refresh.disabled = false; }
  }
  refresh.onclick = () => sync(true);
  setInterval(() => sync(),15000);
  document.addEventListener('visibilitychange', () => sync());
})();
