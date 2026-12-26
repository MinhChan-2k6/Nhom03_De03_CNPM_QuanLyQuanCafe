"use strict";
const byId = id => document.getElementById(id);
const money = value => value.toLocaleString("vi-VN") + " ₫";
const normalize = s => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"").replaceAll("đ","d").trim();
const notice = sessionStorage.getItem("invoiceNotice");
if (notice) {
    byId("result").textContent = notice;
    byId("result").hidden = false;
    sessionStorage.removeItem("invoiceNotice");
}
if (byId("data")) setup(JSON.parse(byId("data").textContent));

function setup({key,items, menu, rate, saved, endpoint}) {
    const submit = byId("submitBill"), picker = byId("picker");
    const active = new Set(menu.map(m => m.id));
    let total, busy = false, limit = 8, dirty = false;
    window.addEventListener("beforeunload", event => {
        if (dirty) {event.preventDefault(); event.returnValue = true;}
    });
    function make(tag, text, cls) {
        const node = document.createElement(tag);
        if (text != null) node.textContent = text;
        if (cls) node.className = cls;
        return node;
    }
    function button(label, title, action, cls) {
        const b = make("button", label, cls);
        b.setAttribute("aria-label", title);
        b.onclick = action;
        return b;
    }
    function picture(el, item) {
        if (item.image) {
            const img = make("img");
            img.src = item.image;
            img.alt = "";
            el.prepend(img);
        }
    }
    function calculate() {
        let subtotal = 0, message = "";
        if (!items.length || items.length > 10) message = "Hóa đơn cần từ 1 đến 10 món.";
        items.forEach((item,i) => {
            const valid = Number.isInteger(item.quantity) && item.quantity > 0 && item.quantity <= 2147483647;
            if (!valid) message = "Số lượng phải là số nguyên dương hợp lệ.";
            if (!saved && !active.has(item.id)) message = item.name + " đã ngừng bán. Hãy bỏ hoặc đổi món.";
            const amount = valid ? item.price * item.quantity : 0;
            subtotal += amount;
            byId("amount"+i).textContent = valid ? money(amount) : "—";
        });
        if (rate == null) message = "Chưa có quy định phí phục vụ.";
        const fee = Number((BigInt(subtotal)*BigInt(rate ?? 0)+5000n)/10000n);
        total = subtotal + fee;
        if (!Number.isSafeInteger(total)) message = "Tổng tiền quá lớn. Kiểm tra lại số lượng.";
        byId("limit").textContent = items.length + " / 10 món";
        byId("subtotal").textContent = money(subtotal);
        byId("feeLabel").textContent = "Phí phục vụ (" + (rate/100).toLocaleString("vi-VN") + "%)";
        byId("fee").textContent = money(fee);
        byId("total").textContent = money(total);
        byId("error").textContent = message;
        submit.disabled = busy || !!message;
    }
    function render() {
        const body = byId("rows");
        body.replaceChildren();
        items.forEach((item,i) => {
            const row = body.insertRow();
            row.insertCell().textContent = i+1;
            const name = make("div", item.name, "dish");
            picture(name,item);
            row.insertCell().append(name);
            row.insertCell().textContent = item.unit;
            const qty = row.insertCell();
            row.insertCell().textContent = money(item.price);
            row.insertCell().id = "amount"+i;
            const remove = row.insertCell();
            if (saved) {qty.textContent = item.quantity; return;}
            const box = make("div",null,"step");
            const field = make("input");
            field.type = "number";
            field.min = 1;
            field.max = 2147483647;
            field.value = item.quantity;
            field.setAttribute("aria-label","Số lượng "+item.name);
            field.oninput = () => {dirty=true; item.quantity=Number(field.value); calculate();};
            function adjust(delta) {
                field.value = Math.max(1,Math.trunc(Number(field.value))+delta);
                field.oninput();
            }
            box.append(button("−","Giảm "+item.name,()=>adjust(-1)),field,
                       button("+","Tăng "+item.name,()=>adjust(1)));
            qty.append(box);
            remove.append(button("×","Bỏ "+item.name,()=>{
                dirty=true; items.splice(i,1); render();
            },"remove"));
        });
        calculate();
    }
    function choices() {
        const term = normalize(byId("find").value), group = byId("category").value;
        const list = menu.filter(m=>(!group || m.category===group) && normalize(m.name).includes(term));
        const box = byId("choices");
        box.replaceChildren();
        if (!list.length) box.textContent = "Không tìm thấy món.";
        for (const food of list.slice(0,limit)) {
            const existing = items.find(i=>i.id===food.id);
            const add = button(food.name,"Thêm "+food.name,()=>{
                if (existing) existing.quantity++;
                else items.push({...food,quantity:1});
                dirty=true; render(); picker.close();
            },"choice");
            add.disabled = !existing && items.length>=10;
            picture(add,food);
            add.append(make("b",money(food.price)));
            box.append(add);
        }
        byId("nextPage").hidden = limit>=list.length;
    }
    if (!saved) {
        byId("add").onclick = () => {limit=8; choices(); picker.showModal(); byId("find").focus();};
        byId("dismiss").onclick = () => picker.close();
        byId("find").oninput = byId("category").onchange = () => {limit=8; choices();};
        byId("nextPage").onclick = () => {limit+=8; choices();};
    }
    byId("reloadOrder").onclick=()=>{dirty=false;};
    submit.onclick = async () => {
        if (busy || !confirm(saved ? "Gửi lại hóa đơn #"+saved+" cho thu ngân?" :
            "Xác nhận lập hóa đơn "+money(total)+" và gửi cho thu ngân?")) return;
        busy = true;
        document.querySelector(".invoice").inert = true;
        try {
            const res = await fetch(endpoint,{method:"POST",headers:{
                "Content-Type":"application/json","X-CSRF-Token":document.querySelector('meta[name="csrf"]').content
            },body:JSON.stringify(saved ? {} : {items:items.map(({id,name,unit,quantity,price})=>({id,name,unit,quantity,price})),total,rate})});
            const data = await res.json();
            if (!res.ok) {
                if (res.status===409) {
                    byId("reloadOrder").hidden=false;
                    submit.hidden=true;
                }
                if (data.saved) {dirty=false; submit.disabled=true;}
                byId("error").textContent = data.error;
                return;
            }
            dirty = false;
            sessionStorage.setItem("invoiceNotice","Đã gửi hóa đơn #"+data.id+" cho thu ngân.");
            location.replace("/order");
        } catch {
            byId("error").textContent = "Chưa xác nhận được kết quả. Hãy tải lại để kiểm tra trước khi gửi lại.";
        } finally {
            busy = false;
            document.querySelector(".invoice").inert = false;
        }
    };
    render();
}

setInterval(()=>document.querySelectorAll("[data-left]").forEach(node=>{
    if(!node.dataset.until)node.dataset.until=Date.now()+Number(node.dataset.left)*1000;
    const until=Number(node.dataset.until);
    const tick=()=>{
        const s=Math.max(0,Math.ceil((until-Date.now())/1000));
        node.textContent=s?"Còn "+Math.floor(s/60)+":"+String(s%60).padStart(2,"0")+" để duyệt":"Đã hết hạn";
    };
    tick();
}),500);
