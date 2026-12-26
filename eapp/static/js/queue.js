// Cập nhật danh sách bên cạnh, giữ nguyên các dòng nhân viên đang chỉnh.
(() => {
    const list=document.querySelector(".tickets[data-live]");
    if(!list)return;
    let refreshing=false;
    const selected=node=>node.querySelector("[aria-current]")?.dataset.key;
    const keys=node=>Array.from(node.querySelectorAll("a"),a=>a.dataset.key).join(",");
    setInterval(async()=>{
        if(refreshing || document.hidden || document.querySelector("dialog[open],.invoice[inert]"))return;
        refreshing=true;
        try{
            const url=new URL(location.href);
            const current=list.querySelector("[aria-current]");
            if(current) url.search=new URL(current.href).search;
            const res=await fetch(url,{cache:"no-store"});
            if(!res.ok || res.redirected)return;
            const doc=new DOMParser().parseFromString(await res.text(),"text/html");
            const next=doc.querySelector(".tickets[data-live]");
            if(!next || keys(next)===keys(list) || document.querySelector("dialog[open],.invoice[inert]"))return;
            if(selected(next)!==selected(list)){
                if(!document.querySelector("#submitBill:not([hidden])")){
                    location.replace(next.querySelector("[aria-current]")?.getAttribute("href") || location.pathname);
                    return;
                }
                const info=document.querySelector("#error");
                info.textContent="Đơn này đã hết hạn hoặc thay đổi. Vui lòng tải lại.";
                document.querySelector("#submitBill").hidden=true;
                document.querySelector("#reloadOrder").hidden=false;
                const cancel=document.querySelector("#cancelOrder");
                if(cancel)cancel.hidden=true;
                for(const a of next.querySelectorAll("a"))a.removeAttribute("aria-current");
            }
            list.replaceChildren(...next.children);
            document.querySelector("aside .badge").textContent=doc.querySelector("aside .badge").textContent;
        }catch{ /* Thử lại ở lần tiếp theo. */ }
        finally{refreshing=false;}
    },4000);
})();
