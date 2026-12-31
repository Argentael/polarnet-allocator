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
  const warning=add("p","Включение импортирует текущие назначения и разрешит запись в Remnawave. Только для тестового магазина.")
  const confirmation=add("input","")
  confirmation.placeholder="Введите ALLOCATE"
  confirmation.setAttribute("aria-label","Подтвердите включение распределения")
  confirmation.style.cssText="width:100%;box-sizing:border-box;padding:10px;border-radius:8px;color:inherit;background:transparent;border:1px solid #9889cd"
  const activate=add("button","Импортировать и включить")
  const stop=add("button","Остановить распределение")
  for(const button of [save,preview,activate,stop]){
    button.type="button"
    button.style.cssText="padding:10px 14px;margin:4px;border:0;border-radius:10px;cursor:pointer;background:#6850c9;color:white"
  }
  stop.style.background="#ad2949"
  stop.hidden=activate.hidden=warning.hidden=confirmation.hidden=true
  activate.disabled=true
  const status=add("p","")
  status.setAttribute("role","status")
  const report=add("div","")
  report.style.whiteSpace="pre-wrap"
  const controller=new AbortController()
  const log=add("details","")
  const title=document.createElement("summary")
  title.textContent="Журнал решений · последние 30"
  log.append(title)
  const list=document.createElement("div")
  log.append(list)
  const labels={release:"Снятие резерва",enable:"Включение",stop:"Остановка",checkout:"Резерв",activation:"Активация",create:"Создание",extension:"Продление",switch:"Смена тарифа"}
  let current,revision,sequence=0,checked=false
  confirmation.oninput=()=>{activate.disabled=!checked||confirmation.value!=="ALLOCATE"}
  async function run(action){
    if(action==="save"&&!input.reportValidity())return
    if(action==="enable"&&(!checked||confirmation.value!=="ALLOCATE"||current!==input.valueAsNumber))return
    if(action==="enable")stop.hidden=false
    const id=++sequence
    checked=false
    activate.disabled=true
    if(action==="preview"&&current!==undefined&&input.valueAsNumber!==current){status.textContent="Сначала сохраните новый лимит.";return}
    const options={signal:controller.signal,credentials:"same-origin",headers:{Accept:"application/json"}}
    save.disabled=preview.disabled=input.disabled=true
    status.textContent="Загрузка…"
    report.textContent=""
    try{
      if(["save","enable","stop"].includes(action)){
        options.method="POST"
        options.headers["Content-Type"]="application/json"
        const token=document.cookie.match(/(?:^|;\s*)rw_webapp_csrf=([^;]*)/)?.[1]
        if(token)options.headers["X-CSRF-Token"]=decodeURIComponent(token)
        options.body=JSON.stringify({action,limit:input.valueAsNumber,revision,confirm:confirmation.value})
      }
      const res=await fetch("/api/admin/polarnet-allocator"+(action==="preview"?"?preview=1":""),options)
      if(!res.ok)throw Error()
      const data=await res.json()
      if(id!==sequence)return
      revision=data.revision
      current=data.limit
      checked=action==="preview"&&!data.lab&&data.rows.some(row=>row.state!=="offline")&&!data.rows.some(row=>row.active&&row.state==="offline")
      confirmation.value=""
      stop.hidden=!data.lab
      warning.hidden=data.lab
      confirmation.hidden=activate.hidden=!checked
      list.replaceChildren()
      for(const row of data.events){
        const record=document.createElement("div")
        record.style.cssText="padding:10px 0;border-bottom:1px solid #9889cd33;overflow-wrap:anywhere;font-size:13px"
        record.textContent=[new Date(row.happened).toLocaleString("ru-RU"),labels[row.event]||row.event,"ID "+row.actor,row.detail||row.squad].filter(Boolean).join(" · ")
        list.append(record)
      }
      if(!data.events.length)list.textContent="Записей пока нет"
      input.value=current
      mode.textContent=data.lab?"Распределение включено · Запись в Remnawave":"Симуляция · Назначения не меняются"
      status.textContent=({save:"Лимит сохранён",stop:"Новые назначения остановлены. Текущие операции могут завершиться.",enable:"Импорт выполнен. Распределение включено."})[action]||(!data.lab&&!checked?"Для включения сначала проверьте распределение.":"")
      renderCapacity(report,data)
    }catch{
      if(id!==sequence)return
      if(action==="enable"||action==="stop"){
        stop.hidden=false
        status.textContent="Статус не подтверждён. Обновите страницу или остановите распределение."
        return
      }
      status.textContent="Не удалось выполнить запрос. Проверьте права, доступ к панели и назначения."
    }finally{
      if(id!==sequence)return
      input.disabled=save.disabled=current===undefined
      preview.disabled=false
    }
  }
  activate.onclick=()=>run("enable")
  stop.onclick=()=>run("stop")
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
    line(panel,"div",labels[row.state]+" · "+used+" / "+row.limit+(used>row.limit?" · превышение на "+(used-row.limit):""),"margin:5px 0")
    const bar=line(panel,"div","","background:#9889cd33;height:8px;border-radius:8px;overflow:hidden")
    bar.setAttribute("aria-hidden","true")
    const color={ok:"#37b991",warning:"#f3aa37",critical:"#f27651",full:"#dc547c",offline:"#89859a"}[row.state]
    line(bar,"div","","height:100%;background:"+color+";width:"+Math.min(100,100*used/row.limit)+"%")
    line(panel,"div","Активны "+row.active+" · Резерв "+row.reserved+" · Свободно "+row.free,"font-size:14px;margin-top:8px")
  }
}
