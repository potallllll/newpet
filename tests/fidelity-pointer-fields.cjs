'use strict'
// A real pointer must hit the editable element before the browser inserts text.
// Native-only picker/switch payloads are explicitly separate from trusted keystrokes.
module.exports=function({ev,wait,click,send}){
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)',H=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 const field=label=>v('[aria-label="'+label+'"]')+'[0]'
 const fill=async(label,value,target=field(label))=>{await click('编辑：'+label,target);for(const type of ['keyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key:'a',code:'KeyA',modifiers:2,windowsVirtualKeyCode:65});if(value)await send('Input.insertText',{text:value});else for(const type of ['keyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key:'Backspace',code:'Backspace',windowsVirtualKeyCode:8});await wait(target+'.value==='+JSON.stringify(value))}
 const change=async(el,value)=>{await wait(el);await ev(el+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(value)+'},bubbles:true}))')}
 const dialogs=()=>ev('window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement("dialog");const title=document.createElement("h3");title.textContent=opt.title;d.append(title,document.createTextNode(opt.content));for(const [s,c] of [["返回不修改",false],[opt.confirmText||"确认",true]]){const b=document.createElement("button");b.style.cssText="min-width:70px;min-height:44px";b.textContent=s;b.onclick=()=>{d.close();d.remove();resolve({confirm:c})};d.append(b)}document.body.append(d);d.showModal()})')
 return {v,H,field,fill,change,dialogs}
}
