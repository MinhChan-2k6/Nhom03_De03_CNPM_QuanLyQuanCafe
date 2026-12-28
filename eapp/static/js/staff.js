'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const token = document.querySelector('meta[name="staff-token"]').content;
  const money = n => n.toLocaleString('vi-VN') + ' ₫';
  const onQueue = !!$('changed');
  let busy = false, dirty = false;
  const initial = [...document.querySelectorAll('[data-waiting]')].map(a => Number(a.dataset.waiting));
  const selected = document.querySelector('[data-waiting][aria-current]');
  if (selected) {
    const list = selected.parentNode;
    list.scrollLeft = selected.offsetLeft - list.offsetLeft;
    list.scrollTop = Math.max(0, selected.offsetTop - list.offsetTop - list.clientHeight + selected.offsetHeight);
  }
  async function checkQueue() {
    if (document.hidden || busy || document.querySelector('dialog[open]')) return;
    try {
      const res = await fetch('/online-orders?check=1', {cache:'no-store'});
      if (!res.ok || res.redirected) return;
      const {ids} = await res.json();
      $('waiting-count').textContent = ids.length;
      if (onQueue && ids.join() !== initial.join()) {
        if (!dirty) { location.reload(); return; }
        $('changed').hidden = false;
        $('changed').textContent = ids.includes(Number(selected?.dataset.waiting))
          ? 'Danh sách đơn chờ đã thay đổi. Bạn có thể tiếp tục chỉnh đơn này.'
          : 'Đơn này đã được nhân viên khác xử lý. Hãy làm mới danh sách.';
      }
    } catch { /* Tiếp tục kiểm tra ở lần sau. */ }
  }
  setInterval(checkQueue, 15000);
  if (!$('editor-data')) return;
  const cfg = JSON.parse($('editor-data').textContent);
  const menu = new Map(cfg.menu.map(p => [p.id,p]));
  const toMap = items => new Map(items.map(c => [c.id,c.quantity]));
  let problem = cfg.problem;
  let items = toMap(cfg.items), replacing = null, verified = '', pending;
  const form = $('table-form');
  const message = text => {
    $('staff-error').hidden = !text;
    $('staff-error').textContent = text;
    if (text) $('staff-error').scrollIntoView({block:'nearest'});
  };
  function el(tag, text, css) {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (css) e.className = css;
    return e;
  }
  function button(text, label, fn, disabled=false) {
    const btn = el('button', text);
    btn.type = 'button';
    btn.setAttribute('aria-label',label);
    btn.disabled = disabled;
    btn.onclick = fn;
    return btn;
  }
  async function send(url, data, method='POST') {
    const res = await fetch(url, {method, headers:{'Content-Type':'application/json','X-Staff-Token':token},
      body:JSON.stringify(data)});
    if (res.redirected) throw Error('Phiên đã hết hạn. Hãy đăng nhập lại.');
    const body = await res.json();
    if (!res.ok || body.err_msg) throw Error(body.err_msg || 'Không thể cập nhật đơn.');
    return body;
  }
  function failure(err) {
    return err instanceof TypeError || err instanceof SyntaxError
      ? 'Chưa nhận được phản hồi. Hãy tải lại để kiểm tra trước khi gửi lại.' : err.message;
  }
  function bill(lines) {
    const entries = [...lines].map(([id,quantity]) => ({...menu.get(id),quantity}));
    const subtotal = entries.reduce((v,p)=>v+p.price*p.quantity,0);
    const count = entries.reduce((v,p)=>v+p.quantity,0);
    const fee = Math.floor(subtotal*cfg.fee/100 + 0.5);
    return {items:entries, count, subtotal, fee:cfg.fee, charge:fee, total:subtotal+fee, draft:cfg.draft};
  }
  function draw() {
    const data = bill(items);
    const root = $('lines');
    root.replaceChildren();
    if (!items.size) root.append(el('p','Chưa có món. Nhấn “+ Thêm món” để chọn.'));
    for (const p of data.items) {
      const line = el('div',undefined,'line');
      const title = el('div');
      title.append(el('strong',p.name),el('small',money(p.price)+' / '+p.unit));
      if (!p.active) title.append(el('small','Đã ngừng bán · Vui lòng đổi hoặc xóa','unavailable'));
      else if (!p.maximum) title.append(el('small','Hết món · '+p.missing.join(', '),'unavailable'));
      else if (p.quantity >= p.maximum) title.append(el('small','Tối đa '+p.maximum+' '+p.unit+' theo tồn khả dụng.'));
      const steps = el('div',undefined,'line-buttons steps');
      steps.append(button('−','Giảm '+p.name,()=>change(p.id,-1),p.quantity<=1),
        el('b',p.quantity),button('+','Tăng '+p.name,()=>change(p.id,1),data.count>=cfg.limit || !p.active || p.quantity>=p.maximum));
      const actions = el('div',undefined,'line-buttons actions');
      const remove = button('Xóa','Xóa '+p.name,()=>change(p.id,-p.quantity));
      remove.className = 'decline';
      actions.append(button('Đổi','Đổi '+p.name,()=>choose(p.id)),remove);
      line.append(title,steps,el('b',money(p.price*p.quantity),'amount'),actions);
      root.append(line);
    }
    $('quantity').textContent = data.count+' / '+cfg.limit+' món';
    $('subtotal').textContent = money(data.subtotal);
    $('fee').textContent = money(data.charge);
    $('total').textContent = money(data.total);
    $('restore').hidden = !dirty;
    $('send').disabled = busy || !!problem || !items.size || data.count>cfg.limit || data.items.some(p=>!p.active);
    $('add-dish').disabled = busy || data.count>=cfg.limit;
    if (form) document.querySelector('.cart-counter').textContent = data.count;
  }
  async function update(next) {
    if (busy) return;
    message('');
    if (bill(next).count > cfg.limit) return message('Mỗi đơn tối đa '+cfg.limit+' món.');
    busy = true;
    $('send').disabled = true;
    try {
      const result = form ? await send('/api/carts',bill(next),'PUT')
                          : await send('/api/staff/preview/'+cfg.receipt,bill(next));
      problem = result.problem;
      message(problem);
      items = next;
      dirty = JSON.stringify([...next]) !== JSON.stringify([...toMap(cfg.items)]);
    } catch (e) { message(failure(e)); }
    finally {busy = false;draw();}
  }
  function change(id, diff) {
    const next = new Map(items);
    const qty = (next.get(id)||0)+diff;
    if (qty>0) next.set(id,qty); else next.delete(id);
    update(next);
  }
  $('restore').onclick = () => update(toMap(cfg.items));
  const clean = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replaceAll('đ','d').trim();
  function filterDishes() {
    const root = $('choices');
    root.replaceChildren();
    for (const p of cfg.menu) {
      if (!p.active || p.id===replacing || !clean(p.name).includes(clean($('dish-search').value))) continue;
      const btn = button('',p.name,()=>{
        $('picker').close();
        const next = new Map(items);
        const qty = replacing ? next.get(replacing) : 1;
        if (replacing) next.delete(replacing);
        next.set(p.id,(next.get(p.id)||0)+qty);
        update(next);
      });
      btn.disabled = !p.maximum;
      btn.append(el('span',p.name+' · '+p.unit),el('b',p.maximum?money(p.price):'Hết món · '+p.missing.join(', ')));
      root.append(btn);
    }
    if (!root.childElementCount) root.append(el('p','Không tìm thấy món phù hợp.'));
    root.scrollTop = 0;
  }
  function choose(id) {
    if (busy) return;
    replacing = id;
    $('picker-title').textContent = id ? 'Đổi '+items.get(id)+' × '+menu.get(id).name : 'Thêm món';
    $('dish-search').value = '';
    filterDishes();
    $('picker').showModal();
    $('dish-search').focus();
  }
  $('dish-search').oninput = filterDishes;
  $('add-dish').onclick = () => choose(null);
  document.querySelectorAll('button[data-close]').forEach(btn=>btn.onclick=()=>btn.closest('dialog').close());
  async function finish(url, data) {
    if (busy) return;
    busy = true;
    $('send').disabled = true;
    message('');
    try {
      const result = await send(url,data);
      dirty = false;
      location.assign(result.redirect);
    } catch (e) {busy=false;message(failure(e));draw();}
  }
  function review() {
    if (busy || $('send').disabled) return;
    const data = bill(items);
    let label = '';
    if (form) {
      data.mode = form.elements.mode.value;
      data.table = $('table').valueAsNumber;
      data.username = $('username').value.trim();
      if (data.mode==='account' && (!verified || verified!==data.username)) {
        $('verified').className='invalid';
        $('verified').textContent='Hãy xác minh tài khoản trước khi gửi.';
        $('username').focus();
        return;
      }
      label = 'Bàn '+data.table+' · '+(data.mode==='guest'?'Khách vãng lai':$('verified').textContent);
    } else {
      label = document.querySelector('.editor h2').innerText + ' · ' + document.querySelector('.customer-title').textContent;
    }
    pending = data;
    $('final-review').textContent = label+'\n\n'+data.items.map(p=>p.quantity+' × '+p.name).join('\n')+
      '\n\nTổng thanh toán · '+money(data.total);
    $('confirm-order').showModal();
  }
  $('confirm-send').onclick = () => {
    $('confirm-order').close();
    finish(form?'/api/receipts':'/online-orders/'+cfg.receipt+'/accept', pending);
  };
  if (form) {
    const username = $('username');
    function resetCustomer() {
      verified = '';
      $('verified').textContent = '';
      $('identity').hidden = form.elements.mode.value==='guest';
      username.required = !$('identity').hidden;
    }
    username.oninput = resetCustomer;
    form.querySelectorAll('[name=mode]').forEach(e=>e.onchange=resetCustomer);
    resetCustomer();
    $('verify').onclick = async () => {
      if (busy || !username.reportValidity()) return;
      resetCustomer();
      const value = username.value.trim();
      busy = true;
      $('verify').disabled = true;
      try {
        const result = await send('/api/staff/customer',{username:value});
        if (value!==username.value.trim() || $('identity').hidden) return;
        verified=value;
        $('verified').className='';
        $('verified').textContent=result.name+' · @'+result.username;
      } catch (e) {
        $('verified').className='invalid';
        $('verified').textContent=failure(e);
      } finally {busy=false;$('verify').disabled=false;}
    };
    form.onsubmit = e => {e.preventDefault();review();};
  } else {
    $('send').onclick = review;
    $('reject').onclick = () => {if(!busy) $('reject-dialog').showModal();};
    $('reason').onchange = () => {
      $('custom').setCustomValidity('');
      $('custom').hidden = $('reason').value!=='custom';
      $('custom').required = !$('custom').hidden;
      if ($('custom').required) $('custom').focus();
    };
    $('custom').oninput = () => $('custom').setCustomValidity('');
    $('reject-form').onsubmit = e => {
      e.preventDefault();
      const reason = $('reason').value==='custom' ? $('custom').value.trim() : $('reason').value;
      if (!reason) {
        $('custom').setCustomValidity('Vui lòng nhập lý do.');
        $('custom').reportValidity();
        return;
      }
      $('reject-dialog').close();
      finish('/online-orders/'+cfg.receipt+'/reject',{reason});
    };
    window.addEventListener('beforeunload',e=>{if (dirty) { e.preventDefault(); e.returnValue=''; }});
  }
  draw();
  if (problem) message(problem);
})();
