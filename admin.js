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
  const report=add("pre","")
  report.style.whiteSpace="pre-wrap"
  const controller=new AbortController()
  let current
  async function run(action){
    if(action==="save"&&!input.reportValidity())return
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
      report.textContent=data.report||""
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
