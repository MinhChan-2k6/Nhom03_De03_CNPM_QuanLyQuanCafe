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
    if (!response.ok) {
        const error = new Error(data.error || "Có lỗi khi tải dữ liệu.");
        if (response.status === 401) error.loginUrl = data.login_url;
        throw error;
    }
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
    updateCheckoutMode();
}
function needsOnlineLogin() {
    return $('input[name="mode"]:checked').value === "ONLINE" && dialog.dataset.authenticated !== "true";
}
function updateCheckoutMode() {
    const needsLogin = needsOnlineLogin();
    $("#onlineLogin").hidden = !needsLogin;
    $("#send").textContent = needsLogin ? "Đăng nhập để đặt online" : "Gửi yêu cầu gọi món";
}
document.querySelectorAll('input[name="mode"]').forEach(input => input.addEventListener("change", updateCheckoutMode));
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
        if (new URLSearchParams(location.search).get("checkout") === "online") {
            $('input[name="mode"][value="ONLINE"]').checked = true;
            updateCheckoutMode();
            if (!dialog.open) dialog.showModal();
            refreshOrders();
            const url = new URL(location.href);
            url.searchParams.delete("checkout");
            history.replaceState(null,"",url);
        }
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
        refreshOrders();
    } catch(e) { toast(e.message); }
    finally { busy = false; }
};
$("#send").onclick = async () => {
    if (busy || !cart?.count) return;
    if (needsOnlineLogin()) {
        location.assign(dialog.dataset.loginUrl);
        return;
    }
    busy = true;
    $("#send").disabled = true;
    const mode = $('input[name="mode"]:checked').value;
    try {
        const order = await api("orders","POST",{mode, total:cart.total});
        $("#checkout").hidden = true;
        $("#count").textContent = "0";
        $("#open").setAttribute("aria-label","Giỏ hàng trống");
        $("#warning").textContent = "";
        $("#lines").replaceChildren();
        lastView="";
        $("#tracking").hidden=false;
        $("#tracking").textContent="Đã gửi yêu cầu #"+order.id+" · "+money(order.total);
        dialog.scrollTop=0;
        await refreshOrders();
        cart = null;
    } catch (e) {
        if (e.loginUrl) { location.assign(e.loginUrl); return; }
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
load().then(()=>{
    if(location.hash==="#don-hang") $("#open").click();
});

const tracking=$("#tracking");
let revision=0, lastView="", processing=false;
const statusLabels={
    WAIT:"Đã gửi yêu cầu",DESK:"Chờ thu ngân mở thanh toán",READY:"Có thể thanh toán ngay",PAYING:"Đang chờ VNPay xác nhận",
    PAID:"Đã thanh toán · Chờ đối soát",CASH:"Thanh toán tại quầy",
    DONE:"Đã hoàn tất",EXPIRED:"Hết 2 phút duyệt đơn",CANCEL:"Đơn đã hủy"
};
function tickOrders(){
    for(const node of tracking.querySelectorAll("[data-deadline]")){
        const s=Math.max(0,Math.ceil((Number(node.dataset.deadline)-Date.now())/1000));
        node.textContent=s?Math.floor(s/60)+":"+String(s%60).padStart(2,"0"):"0:00";
        node.parentElement.style.setProperty("--remaining",s/120*100+"%");
    }
}
const recent=$("#recentOrders");
const checked=new Map();
function orderCard(order){
    const card=element("section",undefined,"track-card");
    card.dataset.order=order.id;
    card.append(element("small",(order.mode==="ONLINE"?"Online":"Tại quán")+" · Đơn #"+order.id),
        element("h3",statusLabels[order.status]));
    if(order.status==="WAIT" && order.left!==null){
        const box=element("div","Thời gian chờ duyệt","track-clock");
        const clock=element("strong");
        clock.dataset.deadline=Date.now()+order.left*1000;
        box.append(clock);
        card.append(box,element("p","Đơn tự hết hạn nếu quán chưa duyệt trong 2 phút."));
    }
    if(order.status==="WAIT" && order.left===null)card.append(element("p","Đang chờ phục vụ xác nhận món."));
    for(const item of order.details){
        const row=element("div",undefined,"bill-item");
        row.append(element("span",item.name+" × "+item.qty),element("span",money(item.qty*item.price)));
        card.append(row);
    }
    if(order.total!==null){
        const row=element("div",undefined,"bill-item due");
        row.append(element("b","Tổng cộng"),element("b",money(order.total)));
        card.append(row);
    }
    const msg=element("p","","pay-message");
    msg.setAttribute("role","status");
    if(order.status==="PAYING"){
        msg.textContent="Nếu đã trả tiền, bạn không cần thanh toán lại.";
        const btn=action("Kiểm tra giao dịch","Kiểm tra giao dịch đơn "+order.id,
            ()=>checkOrder(order.id),"verify-order");
        card.append(msg,btn);
    }else if(order.status==="READY"){
        const title="Thanh toán bằng VNPay Sandbox";
        const btn=action(title,title+" cho đơn "+order.id,async()=>{
            if(processing)return;
            const tab=window.open("about:blank","_blank");
            if(!tab){msg.textContent="Cho phép mở tab mới để thanh toán.";return;}
            tab.opener=null;
            tab.document.title="Đang mở VNPay…";
            processing=btn.disabled=true;
            ++revision;
            try{
                const data=await api("my-orders/"+order.id+"/pay","POST",{total:order.total});
                checked.set(order.id,Date.now());
                tab.location.replace(data.url);
                btn.hidden=true;
                msg.textContent="Đã mở VNPay trong tab mới.";
            }catch(e){tab.close();msg.textContent=e.message;}
            finally{processing=btn.disabled=false;refreshOrders();}
        },"primary");
        card.append(msg,btn);
    }
    return card;
}
const querying=new Set(), nextCheck=new Map(), checkCount=new Map();
async function checkOrder(id){
    if(querying.has(id))return;
    nextCheck.set(id,Date.now()+65000);
    const card=tracking.querySelector('[data-order="'+id+'"]');
    const btn=card?.querySelector(".verify-order");
    if(!btn)return;
    checked.set(id,Date.now());
    querying.add(id);
    btn.disabled=true;
    const msg=card.querySelector(".pay-message");
    msg.textContent="Đang tra cứu với VNPay…";
    try{
        const data=await api("my-orders/"+id+"/check","POST",{});
        if(data.status==="PAYING"){
            const count=(checkCount.get(id)||0)+1;
            checkCount.set(id,count);
            const delay=data.retry||65;
            nextCheck.set(id,count<6 ? Date.now()+delay*1000 : Infinity);
            msg.textContent="Mã "+data.code+" · Chưa có xác nhận. "+(count<6?"Hệ thống sẽ tự kiểm tra lại. ":"Hãy báo nhân viên. ")+"Không thanh toán lại.";
        }
    }catch(e){msg.textContent=e.message;}
    finally{querying.delete(id);btn.disabled=false;refreshOrders();}
}
function historyLine(o){
    const row=element("div",undefined,"bill-item");
    row.append(element("span","#"+o.id+" · "+statusLabels[o.status]),element("b",o.total===null?"":money(o.total)));
    return row;
}
async function refreshOrders(){
    if(processing)return;
    const seq=++revision;
    try{
        const {orders}=await api("my-orders");
        if(seq!==revision || processing)return;
        const view=JSON.stringify(orders,(k,v)=>k==="left"?undefined:v);
        if(view!==lastView){
            const active=orders.filter(o=>!["EXPIRED","CANCEL","DONE","PAID"].includes(o.status));
            const old=orders.filter(o=>!active.includes(o));
            const previous=tracking.querySelectorAll("[data-order]");
            const finished=Array.from(previous).map(n=>old.find(o=>o.id===Number(n.dataset.order))).find(Boolean);
            if(finished)toastInCart("#"+finished.id+" · "+statusLabels[finished.status]);
            tracking.replaceChildren(...active.map(orderCard));
            tracking.hidden=!active.length;
            recent.hidden=!old.length;
            recent.querySelector("summary").textContent="Đơn gần đây ("+old.length+")";
            recent.querySelector("div").replaceChildren(...old.map(historyLine));
            lastView=view;
            if($("#warning").dataset.network) {$("#warning").textContent="";delete $("#warning").dataset.network;}
        }
        for(const o of orders){
            const node=tracking.querySelector('[data-order="'+o.id+'"]');
            const clock=node?.querySelector("[data-deadline]");
            if(clock)clock.dataset.deadline=Date.now()+o.left*1000;
            if(o.status==="PAYING" && (!checked.has(o.id) ||
                Date.now()>=(nextCheck.get(o.id)??(checked.get(o.id)+25000)))) checkOrder(o.id);
        }
        tickOrders();
    }catch(e){$("#warning").dataset.network="1";$("#warning").textContent="Không cập nhật được trạng thái. Đang thử lại…";}
}
let cartTimer;
function toastInCart(text){
    let bar=$("#cartResult");
    if(!bar){bar=element("p");bar.id="cartResult";bar.setAttribute("role","status");tracking.before(bar);}
    bar.textContent=text;bar.hidden=false;
    clearTimeout(cartTimer);
    cartTimer=setTimeout(()=>bar.hidden=true,12000);
}
function onReturn(){
    if(!dialog.open||document.hidden)return;
    refreshOrders();
    for(const node of tracking.querySelectorAll("[data-order]")){
        const id=Number(node.dataset.order);
        if(Date.now()-(checked.get(id)||0)>5000)checkOrder(id);
    }
}
window.addEventListener("focus",onReturn);
window.addEventListener("pageshow",onReturn);
document.addEventListener("visibilitychange",onReturn);
setInterval(tickOrders,500);
setInterval(()=>{if(dialog.open && !document.hidden)refreshOrders();},2500);
