export function mountView(view,target,props) {
  const box=document.createElement("section")
  box.style.cssText="max-width:640px;padding:20px;border:1px solid #9889cd55;border-radius:18px;background:#9080d00a"
  target.append(box)
  function add(tag,label) {
    const item=document.createElement(tag)
    item.textContent=label
    box.append(item)
    return item
  }
  add("strong","POLARNET Allocator")
  const mode=add("p","Подключение…")
  const label=add("label","Лимит на один сквад ")
  const input=document.createElement("input")
  input.type="number"
  input.min="1"
  input.max="100000"
  input.required=true
  input.style.cssText="width:90px;padding:8px;color:inherit;background:transparent;border:1px solid #9985db;border-radius:8px"
  label.append(input)
  add("p","Уменьшение лимита не переносит действующих клиентов.")
  const save=add("button","Сохранить лимит")
  const preview=add("button","Проверить распределение")
  for(const button of [save,preview]){
    button.type="button"
    button.style.cssText="padding:10px 14px;margin:4px;border:0;border-radius:10px;cursor:pointer;background:#6850c9;color:white"
  }
  const status=add("p","")
  status.setAttribute("role","status")
  const report=add("div","")
  report.style.whiteSpace="pre-wrap"
  const controller=new AbortController()
  let current
  async function run(action){
    if(action==="save"&&!input.reportValidity())return
    if(action==="preview"&&current!==undefined&&input.valueAsNumber!==current){status.textContent="Сначала сохраните новый лимит.";return}
    const options={signal:controller.signal,credentials:"same-origin",headers:{Accept:"application/json"}}
    save.disabled=preview.disabled=input.disabled=true
    status.textContent="Загрузка…"
    report.textContent=""
    try{
      if(action==="save"){
        options.method="POST"
        options.headers["Content-Type"]="application/json"
        const token=document.cookie.match(/(?:^|;\s*)rw_webapp_csrf=([^;]*)/)?.[1]
        if(token)options.headers["X-CSRF-Token"]=decodeURIComponent(token)
        options.body=JSON.stringify({limit:input.valueAsNumber})
      }
      const res=await fetch("/api/admin/polarnet-allocator"+(action==="preview"?"?preview=1":""),options)
      if(!res.ok)throw Error()
      const data=await res.json()
      current=data.limit
      input.value=current
      mode.textContent=data.lab?"Тестовый стенд · Запись назначений включена":"Симуляция · Назначения не меняются"
      status.textContent=action==="save"?"Лимит сохранён":""
      renderCapacity(report,data)
    }catch{
      status.textContent="Не удалось выполнить запрос. Проверьте права, доступ к панели и назначения."
    }finally{
      input.disabled=save.disabled=current===undefined
      preview.disabled=false
    }
  }
  save.onclick=()=>run("save")
  preview.onclick=()=>run("preview")
  run("load")
  return {box,controller}
}
export function unmountView(instance){
  instance.controller.abort()
  instance.box.remove()
}

function renderCapacity(root,data){
  root.replaceChildren()
  if(!data.rows){root.textContent=data.report||"";return}
  function line(parent,tag,value,style){
    const el=document.createElement(tag)
    el.style.cssText=style
    el.textContent=value
    parent.append(el)
    return el
  }
  line(root,"strong","Следующий — "+(data.next||"нет доступных мест"),"display:block")
  line(root,"p","Свободно мест в доступных сквадах — "+data.free,"margin:6px 0 16px")
  const labels={offline:"Недоступен",full:"Заполнен",critical:"От 95%",warning:"От 80%",ok:"Доступен"}
  for(const row of data.rows){
    const used=row.active+row.reserved
    const panel=line(root,"div","","padding:14px;margin:10px 0;border-radius:14px;border:1px solid "+(row.selected?"#9371fa":"#9985db55"))
    line(panel,"strong",row.name,"overflow-wrap:anywhere")
    line(panel,"div",labels[row.state]+" · "+used+" / "+row.limit,"margin:5px 0")
    const bar=line(panel,"div","","background:#9889cd33;height:8px;border-radius:8px;overflow:hidden")
    bar.setAttribute("aria-hidden","true")
    const color={ok:"#37b991",warning:"#f3aa37",critical:"#f27651",full:"#dc547c",offline:"#89859a"}[row.state]
    line(bar,"div","","height:100%;background:"+color+";width:"+Math.min(100,100*used/row.limit)+"%")
    line(panel,"div","Активны "+row.active+" · Резерв "+row.reserved+" · Свободно "+row.free,"font-size:14px;margin-top:8px")
  }
}
