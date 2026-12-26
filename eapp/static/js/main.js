"use strict";
const $ = s => document.querySelector(s);
const money = x => x.toLocaleString("vi-VN") + " ₫";
const plain = s => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replaceAll("đ", "d").trim();
const dialog = $("#cart");
let products = [], group = "all", limit = 8, cart, timer, busy = false;

function element(tag, text, cls) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
}
function action(text, label, handler, cls) {
    const el = element("button", text, cls);
    el.setAttribute("aria-label", label);
    el.onclick = handler;
    return el;
}
function photo(item) {
    if (!item.image) return element("span", "Mơ");
    const img = element("img");
    img.src = item.image;
    img.alt = item.name;
    img.loading = "lazy";
    return img;
}
async function api(path, method = "GET", body) {
    const response = await fetch("/api/" + path, {
        method, headers: {"Content-Type":"application/json","X-CSRF-Token":$('meta[name="csrf"]').content},
        body: JSON.stringify(body)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Có lỗi khi tải dữ liệu.");
    return data;
}
function toast(message) {
    clearTimeout(timer);
    $("#toast").textContent = message;
    $("#toast").hidden = false;
    timer = setTimeout(() => $("#toast").hidden = true, 2500);
}
function renderMenu() {
    const term = plain($("#query").value).replaceAll("cafe","ca phe");
    const list = products.filter(p => (group === "all" || p.category === group)
        && plain(p.name).replaceAll("cafe","ca phe").includes(term));
    $("#notice").textContent = list.length ? "" : products.length ? "Không tìm thấy món phù hợp." : "Quán đang cập nhật thực đơn.";
    $("#more").hidden = list.length <= limit;
    $("#products").replaceChildren();
    for (const item of list.slice(0, limit)) {
        const card = element("article"), picture = element("div", undefined, "photo");
        picture.append(photo(item));
        const row = element("div", money(item.price), "row");
        row.append(action("+", "Thêm " + item.name, () =>
            mutate("carts", "POST", {id:item.id}, "Đã thêm " + item.name), "plus"));
        card.append(picture, element("h3", item.name), element("p", item.description), row);
        $("#products").append(card);
    }
}
function renderCart(data) {
    cart = data;
    $("#count").textContent = cart.count;
    $("#open").setAttribute("aria-label", "Giỏ hàng, " + cart.count + " sản phẩm");
    $("#lines").replaceChildren();
    $("#warning").textContent = "";
    $("#checkout").hidden = !cart.count;
    if (!cart.count && !cart.unavailable.length) {
        $("#lines").append(element("p", "Giỏ hàng còn trống. Hãy chọn một món bạn thích nhé!"),
            action("Xem thực đơn", "Xem thực đơn", () => {dialog.close(); location.hash = "menu";}, "primary"));
    }
    for (const item of cart.items) {
        const line = element("div", undefined, "row");
        const title = element("div", item.name), qty = element("div", undefined, "quantity");
        const change = n => mutate("carts/" + item.id, n ? "PUT" : "DELETE", n ? {quantity:n} : undefined);
        qty.append(action("−","Giảm " + item.name,()=>change(item.quantity-1)),
            element("span",item.quantity), action("+","Tăng " + item.name,()=>change(item.quantity+1)),
            action("Xóa","Xóa " + item.name,()=>change(0)));
        title.append(qty);
        line.append(photo(item), title, element("b", money(item.amount)));
        $("#lines").append(line);
    }
    for (const id of cart.unavailable) {
        $("#lines").append(action("Món #" + id + " đã ngừng bán · Xóa", "Xóa món đã ngừng bán",
            () => mutate("carts/" + id, "DELETE"), "primary"));
    }
    $("#sub").textContent = money(cart.subtotal);
    $("#rate").textContent = "Phí phục vụ (" + (cart.rate_bp / 100).toLocaleString("vi-VN") + "%)";
    $("#fee").textContent = money(cart.fee);
    $("#total").textContent = money(cart.total);
    $("#send").disabled = cart.preview || cart.unavailable.length > 0;
    if (cart.preview && cart.count) $("#warning").textContent = "Thực đơn xem thử, chưa nhận đặt món.";
}
async function mutate(path, method, body, success) {
    if (busy) return;
    busy = true;
    const controls = document.querySelectorAll(".plus, #lines button:not(:disabled)");
    controls.forEach(btn => btn.disabled = true);
    try {
        renderCart(await api(path, method, body));
        if (success) toast(success);
    } catch (e) {
        if (dialog.open) $("#warning").textContent = e.message;
        else toast(e.message);
    } finally {
        controls.forEach(btn => btn.disabled = false);
        busy = false;
    }
}
async function load() {
    $("#retry").hidden = true;
    $("#notice").textContent = "Đang tải thực đơn…";
    try {
        const menu = await api("menu");
        products = menu.items;
        $("#preview").hidden = !menu.preview;
        $('[data-group="other"]').hidden = !products.some(p=>p.category==="other");
        renderMenu();
        renderCart(await api("carts"));
    } catch (e) {
        $("#notice").textContent = e.message;
        $("#retry").hidden = false;
    }
}
$("#retry").onclick = load;
$("#open").onclick = async () => {
    if (busy) return;
    busy = true;
    try {
        renderCart(await api("carts"));
        dialog.showModal();
    } catch(e) { toast(e.message); }
    finally { busy = false; }
};
$("#send").onclick = async () => {
    if (busy || !cart?.count) return;
    busy = true;
    $("#send").disabled = true;
    const mode = $('input[name="mode"]:checked').value;
    try {
        const order = await api("orders","POST",{mode, total:cart.total});
        $("#checkout").hidden = true;
        $("#count").textContent = "0";
        $("#open").setAttribute("aria-label","Giỏ hàng trống");
        $("#warning").textContent = "";
        $("#lines").replaceChildren(element("h3", "Đã gửi yêu cầu #" + order.id),
            element("p", (mode === "ONLINE" ? "Online" : "Tại quán") + " · Tạm tính " + money(order.total)),
            element("p","Hãy giữ mã yêu cầu để đối chiếu với nhân viên. Bạn chưa thanh toán."),
            action("Đóng", "Đóng xác nhận", () => dialog.close(), "primary"));
        cart = null;
    } catch (e) {
        try { renderCart(await api("carts")); } catch { $("#send").disabled = false; }
        $("#warning").textContent = e.message;
    } finally { busy = false; }
};
$("#close").onclick = () => dialog.close();
dialog.onclick = e => { if (e.clientX < dialog.getBoundingClientRect().left && e.target === dialog) dialog.close(); };
$("#query").oninput = () => {limit=8; renderMenu();};
$("#more").onclick = () => {limit+=8; renderMenu();};
document.querySelectorAll("[data-group]").forEach(btn => btn.onclick = () => {
    group = btn.dataset.group;
    document.querySelectorAll("[data-group]").forEach(b => b.setAttribute("aria-pressed", b===btn));
    limit=8; renderMenu();
});
const nav = $("#links");
$("#toggle").onclick = () => $("#toggle").setAttribute("aria-expanded", nav.classList.toggle("show"));
nav.onclick = () => {nav.classList.remove("show"); $("#toggle").setAttribute("aria-expanded","false");};
function highlight() {
    const active = window.scrollY + innerHeight >= document.body.offsetHeight-4 ? "#contact" :
        $("#about").getBoundingClientRect().top <= 120 ? "#about" :
        $("#menu").getBoundingClientRect().top <= 120 ? "#menu" : "#top";
    for (const a of nav.children) a.classList.toggle("active", a.hash === active || (active === "#menu" && a.pathname === "/menu"));
}
if ($("#about")) window.addEventListener("scroll",highlight,{passive:true});
const profile = $(".profile");
if (profile) {
    document.addEventListener("click", e => {
        if (!profile.contains(e.target)) profile.open = false;
        else {
            nav.classList.remove("show");
            $("#toggle").setAttribute("aria-expanded", "false");
        }
    });
    document.addEventListener("keydown", e => {
        if (e.key === "Escape" && profile.open) {
            profile.open = false;
            profile.querySelector("summary").focus();
        }
    });
}
load();
