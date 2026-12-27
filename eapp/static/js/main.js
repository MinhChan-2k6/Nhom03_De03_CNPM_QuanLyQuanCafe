function updateCartUI(data) {
    let elements = document.getElementsByClassName('cart-counter');
    for (let e of elements)
        e.innerText = data.total_quantity;

    elements = document.getElementsByClassName('cart-amount');
    for (let e of elements)
        e.innerText = data.total_amount.toLocaleString('vi');
}

function callCartApi(method, url, body) {
    return fetch(url, {
        method: method,
        body: body ? JSON.stringify(body) : undefined,
        headers: {'Content-Type': 'application/json'}
    }).then(res => res.json().then(data => ({ok: res.ok, data: data})));
}

function addToCart(id, api='/api/carts') {
    callCartApi('post', api, {'id': id}).then(({ok, data}) => {
        if (ok)
            updateCartUI(data);
        else
            alert(data.err_msg);
    });
}

function updateCart(id, obj, api='/api/carts') {
    callCartApi('put', `${api}/${id}`, {'quantity': parseInt(obj.value)}).then(({ok, data}) => {
        if (!ok)
            alert(data.err_msg);

        location.reload();   // tính lại tổng cộng, phí phục vụ, tổng thanh toán
    });
}

function deleteCart(id, api='/api/carts') {
    if (confirm("Bạn chắc chắn bỏ món này không?") === true) {
        callCartApi('delete', `${api}/${id}`).then(() => location.reload());
    }
}

function sendOrder() {
    if (confirm("Bạn chắc chắn gửi đơn đặt món không?") === true) {
        callCartApi('post', '/api/order/submit', {}).then(({ok, data}) => {
            if (ok && data.status === 200)
                location.href = '/order/done';
            else
                alert(data.err_msg || 'Hệ thống đang bị lỗi, vui lòng thử lại!');
        });
    }
}

function sendReceipt() {
    if (confirm("Bạn chắc chắn lập hóa đơn và gửi thu ngân không?") === true) {
        callCartApi('post', '/api/receipts', {
            'channel': document.getElementById('channel').value,
            'table_no': document.getElementById('table_no').value,
            'customer_name': document.getElementById('customer_name').value
        }).then(({ok, data}) => {
            if (ok && data.status === 200)
                location.href = `/receipts/${data.receipt_id}`;
            else
                alert(data.err_msg || 'Hệ thống đang bị lỗi, vui lòng thử lại!');
        });
    }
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
