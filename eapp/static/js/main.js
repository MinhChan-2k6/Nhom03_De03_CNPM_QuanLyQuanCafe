function updateCartUI(data) {
    let elements = document.getElementsByClassName('cart-counter');
    for (let e of elements)
        e.innerText = data.total_quantity;

    elements = document.getElementsByClassName('cart-amount');
    for (let e of elements)
        e.innerText = data.total_amount.toLocaleString('vi');
}

function drawChart(data, labels, title, type='pie', canvasId='myChart') {
    const ctx = document.getElementById(canvasId);

    let colors = [];
    for (let i = 0; i < data.length; i++)
        colors.push(`rgb(${parseInt(Math.random()*255)}, ${parseInt(Math.random()*255)}, ${parseInt(Math.random()*255)})`);

    new Chart(ctx, {
      type: type,
      data: {
        labels: labels,
        datasets: [{
          label: title,
          data: data,
          borderWidth: 1,
          backgroundColor: colors
        }]
      },
      options: {
        scales: {
          y: {
            beginAtZero: true
          }
        }
      }
    });
}

// Dùng cùng giỏ trong phiên Flask trước và sau khi đăng nhập.
(() => {
  const page = document.querySelector('.shop-page');
  const staffToken = document.querySelector('meta[name=staff-token]')?.content;
  if (!page) return;
  let busy = false, timer;
  const note = document.querySelector('#cart-note');
  const form = document.querySelector('#send-cart');
  async function change(method, path, body) {
    if (busy) return;
    busy = true;
    try {
      const reply = await fetch((staffToken ? '/api/' : '/api/order/') + path, {
        method, headers: {'Content-Type':'application/json', ...(staffToken ? {'X-Staff-Token':staffToken} : {})},
        body: body ? JSON.stringify(body) : undefined
      });
      if (reply.redirected) {
        location.assign(staffToken ? '/login' : '/login?next=/order/cart');
        return;
      }
      const data = await reply.json();
      if (!reply.ok || data.err_msg) {
        alert(data.err_msg || 'Không thể cập nhật giỏ món.');
        busy = false;
        return;
      }
      if (path === 'submit') location.assign('/order/done');
      else if (path !== 'carts') location.reload();
      else {
        updateCartUI(data);
        note.textContent = (staffToken ? 'Đã thêm vào đơn · ' : 'Đã thêm vào giỏ · ') + data.total_quantity + ' món';
        note.hidden = false;
        clearTimeout(timer);
        timer = setTimeout(() => note.hidden=true, 1800);
        busy = false;
      }
    } catch {
      busy = false;
      alert('Không nhận được phản hồi. Hãy tải lại để kiểm tra trước khi thử lại.');
    }
  }
  page.addEventListener('click', e => {
    const btn = e.target.closest('button');
    if (!btn || busy) return;
    if (btn.hasAttribute('data-add')) return change('POST','carts',{id:Number(btn.dataset.add)});
    const row = btn.closest('.basket-row');
    if (!row) return;
    const path = 'carts/' + row.dataset.id;
    if (btn.dataset.step) {
      const quantity = Number(row.querySelector('.qty span').textContent) + Number(btn.dataset.step);
      change('PUT',path,{quantity});
    } else if (btn.hasAttribute('data-remove') && confirm('Bỏ món này khỏi giỏ?')) change('DELETE',path);
  });
  if (form) {
    const {channel, table_no: table} = form.elements;
    function syncTable() {
      table.required = channel.value === 'in_place';
      table.parentElement.hidden = !table.required;
    }
    syncTable();
    channel.onchange = syncTable;
    form.onsubmit = e => {
      e.preventDefault();
      if (!busy && confirm('Xác nhận gửi yêu cầu gọi món cho nhân viên phục vụ?')) {
        change('POST','submit',{channel:channel.value,table_no:table.valueAsNumber,total:Number(form.dataset.total)});
      }
    };
  }
})();
window.addEventListener('pageshow', event => {
  if (event.persisted && document.querySelector('.shop-nav')) location.reload();
});
