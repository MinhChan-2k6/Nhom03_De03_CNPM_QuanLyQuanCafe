"use strict";
const el=id=>document.getElementById(id);
const notice=el("notice");
function announce(message,error=false) {
    notice.hidden=false;
    notice.classList.toggle("warn",error);
    notice.textContent=message;
    notice.scrollIntoView({block:"nearest"});
}
if(sessionStorage.getItem("managerSaved")){
    announce(sessionStorage.getItem("managerSaved"));
    sessionStorage.removeItem("managerSaved");
}
if(el("mode")) el("mode").onchange=()=>{
    const field=el("period"), day=el("mode").value==="day";
    const current=field.value.slice(0,7)||field.dataset.now.slice(0,7);
    field.type=day?"date":"month";
    field.max=day?field.dataset.now:field.dataset.now.slice(0,7);
    field.value=day?(current===field.max.slice(0,7)?field.max:current+"-01"):current;
};
const entries=el("entries");
if(entries){
    const renumber=()=>entries.querySelectorAll(".number").forEach((b,i)=>b.textContent=i+1);
    function addRow(){
        entries.append(el("row").content.cloneNode(true));
        renumber();
    }
    el("addRow").onclick=addRow;
    entries.onclick=e=>{
        if(e.target.closest(".remove")){
            e.target.closest(".entry-row").remove();
            renumber();
        }
    };
    entries.oninput=e=>{
        if(e.target.name!=="material")return;
        const entry=Array.from(el("ingredients").options).find(o=>o.value===e.target.value);
        const unit=e.target.closest(".entry-row").querySelector("[name=unit]");
        if(entry) unit.value=entry.dataset.unit;
    };
    if(!entries.children.length)addRow();
    renumber();
}
const imageInput=el("dishImage"), imagePreview=el("dishImagePreview");
if(imageInput){
    let previewUrl;
    imageInput.addEventListener("change",()=>{
        if(previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl=undefined;
        imageInput.setCustomValidity("");
        const file=imageInput.files[0];
        if(file && file.size>5*1024*1024){
            imageInput.setCustomValidity("Ảnh món phải có dung lượng tối đa 5 MB.");
        }else if(file && file.type && !["image/jpeg","image/png","image/webp"].includes(file.type)){
            imageInput.setCustomValidity("Chọn ảnh JPG, PNG hoặc WebP.");
        }
        if(imageInput.validationMessage && file) imageInput.reportValidity();
        if(file && !imageInput.validationMessage){
            previewUrl=URL.createObjectURL(file);
            imagePreview.src=previewUrl;
            imagePreview.hidden=false;
        }else if(imagePreview.dataset.original){
            imagePreview.src=imagePreview.dataset.original;
            imagePreview.hidden=false;
        }else{
            imagePreview.removeAttribute("src");
            imagePreview.hidden=true;
        }
    });
}
let pending;
const review=el("review");
el("back").onclick=()=>review.close();
for(const form of document.querySelectorAll("form.save")){
    form.onsubmit=e=>{
        e.preventDefault();
        if(entries && form.contains(entries) && !entries.children.length){
            announce("Cần thêm ít nhất một dòng.",true); return;
        }
        const lines=[form.dataset.info];
        const image=form.querySelector('input[name="image"]');
        if(image && image.files.length) lines.push("Hình ảnh · "+image.files[0].name);
        const labels={name:"Tên",unit:"Đơn vị",price:"Giá mới (VNĐ)",rate:"Mức mới (%)",day:"Ngày",role:"Vai trò",active:"Trạng thái",phone:"Số điện thoại"};
        for(const input of form.elements){
            if(!labels[input.name] || input.closest(".entry-row") || input.type==="hidden")continue;
            lines.push(labels[input.name]+" · "+(input.selectedOptions?input.selectedOptions[0].text:input.value));
        }
        form.querySelectorAll(".entry-row").forEach((row,i)=>{
            const values=Array.from(row.querySelectorAll("input,select")).map(c=>c.selectedOptions?c.selectedOptions[0].text:c.value);
            lines.push((i+1)+". "+values.join(" · "));
        });
        el("summary").textContent=lines.filter(Boolean).join("\n");
        el("confirmTitle").textContent=form.dataset.title;
        pending=form;
        review.showModal();
    };
}
el("accept").onclick=async()=>{
    const form=pending;
    const data=new FormData(form);
    data.set("csrf",document.querySelector('meta[name="csrf"]').content);
    review.close();
    document.querySelector(".board").inert=true;
    try{
        const res=await fetch(form.action,{method:"POST",body:data});
        const result=await res.json();
        if(!res.ok){announce(result.error,true);return;}
        sessionStorage.setItem("managerSaved",form.dataset.success || "Đã lưu thành công.");
        location.assign(result.url);
    }catch{
        announce("Chưa xác nhận được kết quả. Hãy tải lại để kiểm tra trước khi thử lại.",true);
    }finally{document.querySelector(".board").inert=false;}
};
if(window.Chart){
    Chart.defaults.font.family="Be, sans-serif";
    Chart.defaults.color="#52665b";
    if(el("sales")){
        const values=JSON.parse(el("sales").dataset.values);
        new Chart(el("sales"),{type:"bar",data:{labels:values.map((_,i)=>i+1),datasets:[{
            label:"Doanh thu",data:values,backgroundColor:"#29644f",hoverBackgroundColor:"#ae512a",borderRadius:5
        }]},options:{maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{
            label:c=>c.raw.toLocaleString("vi-VN")+" ₫"
        }}},scales:{x:{grid:{display:false},ticks:{maxRotation:0,maxTicksLimit:11}},
            y:{beginAtZero:true,ticks:{precision:0,maxTicksLimit:6,callback:v=>v.toLocaleString("vi-VN")}}}}});
    }
    if(el("share")){
        const data=JSON.parse(el("share").dataset.values);
        new Chart(el("share"),{type:"doughnut",data:{labels:data.map(x=>x.name),datasets:[{
            data:data.map(x=>x.n),backgroundColor:["#193f34","#c4693c","#e9bb74","#709b89","#99504b","#b7c8a6","#edd6b6"]
        }]},options:{maintainAspectRatio:false,cutout:"65%",plugins:{legend:{display:false},
            tooltip:{callbacks:{label:c=>c.label+" · "+c.raw+" ("+data[c.dataIndex].share+"%)"}}}}});
    }
}
