'use strict';
(() => {
  const board=document.querySelector('[data-queue]');
  if (!board) return;
  const $=id=>document.getElementById(id);
  const selected=board.dataset.id;
  const original=JSON.parse(board.dataset.queue);
  let touched=false, submitting=false, checking=false;
  const cash=$('cash');
  if (cash) {
    const field=cash.elements.cash, total=Number(cash.elements.total.value);
    const fmt=n=>n.toLocaleString('vi-VN');
    function calculate() {
      const raw=field.value.replace(/[.\s]/g,'');
      const valid=/^\d{1,12}$/.test(raw);
      const diff=Number(raw)-total;
      if (valid) field.value=fmt(Number(raw));
      $('take').disabled=!valid||diff<0;
      $('change-label').textContent=valid && diff<0?'Còn thiếu':'Tiền thừa';
      $('change').textContent=valid?fmt(Math.abs(diff))+' ₫':'—';
      $('change').classList.toggle('short',valid&&diff<0);
      field.setCustomValidity(!raw||valid?'':'Chỉ nhập số tiền nguyên bằng đồng.');
    }
    field.oninput=()=>{touched=true;calculate();};
    document.querySelectorAll('[data-money]').forEach(btn=>btn.onclick=()=>{
      touched=true;field.value=btn.dataset.money;calculate();
    });
    document.querySelectorAll('[data-option]').forEach(btn=>btn.onclick=()=>{
      touched=true;
      document.querySelectorAll('[data-option]').forEach(b=>{
        b.setAttribute('aria-pressed',b===btn);
        $(b.dataset.option).hidden=b!==btn;
      });
    });
    calculate();
  }
  board.querySelectorAll('form').forEach(form=>form.onsubmit=e=>{
    if (submitting || (form.dataset.confirm && !confirm(form.dataset.confirm))) {
      e.preventDefault();return;
    }
    if (form===cash) cash.elements.cash.value=cash.elements.cash.value.replace(/[.\s]/g,'');
    submitting=true;
    form.querySelector('button:not([type=button])')?.setAttribute('disabled','');
  });
  if ($('filter-bill')) {
    const clean=s=>s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replaceAll('đ','d');
    $('filter-bill').oninput=e=>{
      const kw=clean(e.target.value.trim());
      touched=true;
      const links=[...document.querySelectorAll('.cash-list a')];
      links.forEach(a=>a.hidden=!clean(a.textContent).includes(kw));
      $('no-match').hidden=links.some(a=>!a.hidden);
    };
    const current=document.querySelector('.cash-list [aria-current]');
    if(current) {
      const parent=current.parentElement;
      parent.scrollLeft=current.offsetLeft;
      parent.scrollTop=Math.max(0,current.offsetTop+current.offsetHeight-parent.clientHeight);
    }
  }
  function displayCheck(info) {
    const field=$('transaction-no');
    if (!field || !info?.ref || field.form.elements.ref.value!==info.ref) return false;
    if (!field.value && info.number && document.activeElement!==field && !field.dataset.edited) {
      field.value=info.number;
    }
    const pending='Chưa ghi nhận';
    $('vnp-return').textContent=info.returned ? 'Đã nhận phản hồi có chữ ký hợp lệ' : pending;
    $('vnp-ipn').textContent=info.ipn ? 'RspCode '+info.ipn : 'Chưa ghi nhận IPN hợp lệ';
    $('vnp-checked').textContent=info.checked ? info.checked+' (GMT+7)' : 'Chưa tra cứu';
    $('vnp-codes').hidden=!info.codes;
    $('vnp-codes').textContent='Return · Mã phản hồi / trạng thái giao dịch · '+info.codes+' (chỉ để đối chiếu)';
    $('vnp-error').hidden=!info.error;
    $('vnp-error').textContent=info.error;
  }
  $('transaction-no')?.addEventListener('input',event=>{event.target.dataset.edited='1';});
  async function poll(){
    if (document.hidden || submitting || checking) return;
    checking=true;
    try {
      const res=await fetch('/cashier?poll=1&order='+selected,{cache:'no-store'});
      if (!res.ok||res.redirected) return;
      const result=await res.json();
      if (submitting) return;
      if (result.paid) return location.replace('/receipts/'+selected);
      displayCheck(result.vnpay);
      if (JSON.stringify(original)!==JSON.stringify(result.queue)) {
        $('cash-count').textContent=result.queue.length;
        const state=list=>list.find(entry=>entry[0]===Number(selected))?.[1];
        if (state(original)!==state(result.queue) || !touched) location.reload();
        else $('queue-change').hidden=false;
      }
    } catch { /* Nút Làm mới luôn khả dụng khi mất kết nối. */ }
    finally { checking=false; }
  }
  setInterval(poll,6000);
  document.addEventListener('visibilitychange',poll);
})();
