'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const dialog = $('stock-dialog');
  if (!dialog) return;
  const form = $('stock-form');
  const past = dialog.dataset.past === '1';
  const counted = $('counted');
  let data;

  // Dùng cùng 9 chữ số thập phân với DECIMAL trong MySQL.
  const scaled = text => {
    const [whole, fraction = ''] = text.trim().split(/[.,]/);
    return BigInt(whole + fraction.padEnd(9,'0'));
  };
  const signed = value => {
    const digits = (value < 0n ? -value : value).toString().padStart(10,'0');
    const fraction = digits.slice(-9).replace(/0+$/, '');
    return (value < 0n ? '−' : value > 0n ? '+' : '') + digits.slice(0,-9) + (fraction ? ',' + fraction : '');
  };
  function preview() {
    const input = counted.value.trim();
    let error = '', message = '';
    if (!/^[0-9]{1,15}([.,][0-9]{1,9})?$/.test(input)) {
      error = 'Nhập số không âm, tối đa 9 chữ số sau dấu phẩy.';
    } else {
      const amount = scaled(input);
      const delta = amount - scaled(data.expected);
      const physical = amount - scaled(data.actual);
      if (amount < scaled(data.held)) error = 'Tồn kiểm kê thấp hơn lượng đang giữ cho hóa đơn.';
      else if (!delta && !physical) error = 'Số liệu đã khớp. Không cần lập phiếu.';
      else {
        message = 'Điều chỉnh sổ ' + signed(delta) + ' ' + data.unit;
        if (!past) message += physical ? ' · Thay đổi tồn kho ' + signed(physical) + ' ' + data.unit : ' · Giữ nguyên tồn kho';
      }
    }
    $('adjust-preview').textContent = error || message;
    $('adjust-preview').classList.toggle('invalid', !!error);
    counted.setCustomValidity(error);
    $('save-adjust').disabled = !!error;
  }
  document.querySelectorAll('[data-adjust]').forEach(button => button.onclick = () => {
    data = button.dataset;
    form.reset();
    form.elements.ingredient_id.value = data.adjust;
    form.elements.version.value = data.version;
    $('ingredient-title').textContent = data.name;
    $('count-unit').textContent = data.unit || 'đơn vị';
    $('book').textContent = data.expected;
    $('recorded').textContent = data.actual;
    if (!past) $('held').textContent = data.held;
    counted.value = data.actual;
    $('reason').setCustomValidity('');
    preview();
    dialog.showModal();
    if (past) $('reason').focus();
    else { counted.focus(); counted.select(); }
  });
  counted.oninput = () => { form.elements.confirmed.checked = false; preview(); };
  $('reason').oninput = () => $('reason').setCustomValidity($('reason').value.trim() ? '' : 'Hãy nhập lý do cụ thể.');
  $('cancel-adjust').onclick = () => dialog.close();
  form.onsubmit = () => { $('save-adjust').disabled = true; };
})();
