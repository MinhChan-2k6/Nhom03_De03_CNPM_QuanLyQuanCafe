"use strict";
const dialog = document.getElementById("confirm");
if (dialog) {
    const form = dialog.querySelector("form");
    const accept = document.getElementById("accept");
    const invoice = document.querySelector(".invoice h2").textContent;
    const total = document.querySelector(".grand strong").textContent;
    for (const action of ["pay","cancel"]) {
        document.getElementById(action).onclick = () => {
            const pay = action === "pay";
            form.action = form.dataset[action];
            document.getElementById("question").textContent = pay ? "Xác nhận thanh toán" : "Hủy hóa đơn?";
            document.getElementById("explain").textContent = invoice + " · " + total +
                (pay ? ". Chỉ xác nhận khi đã nhận đủ tiền. Hệ thống sẽ trừ nguyên liệu trong kho."
                     : ". Sau khi hủy, hóa đơn này sẽ không thể thanh toán.");
            accept.textContent = pay ? "Đã nhận đủ tiền" : "Xác nhận hủy";
            accept.classList.toggle("danger", !pay);
            dialog.showModal();
        };
    }
    document.getElementById("back").onclick = () => dialog.close();
    form.onsubmit = () => { accept.disabled = true; };
}
const printButton = document.getElementById("print");
if (printButton) {
    printButton.onclick = () => {
        const message = document.getElementById("printMessage");
        message.hidden = false;
        try { window.print(); }
        catch { message.textContent = "Không mở được hộp thoại in. Kiểm tra trình duyệt và máy in."; }
    };
}
