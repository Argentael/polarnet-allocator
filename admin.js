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

  const controller=new AbortController()
  const log=add("details","")
  const title=document.createElement("summary")
  title.textContent="Журнал решений · последние 30"
  log.append(title)
  const filter=document.createElement("input")
  filter.type="search"
  filter.placeholder="Найти по ID, скваду или действию"
  filter.setAttribute("aria-label",filter.placeholder)
  filter.style.cssText="box-sizing:border-box;width:100%;margin-top:12px;padding:10px;color:inherit;background:transparent;border:1px solid #9889cd;border-radius:10px"
  log.append(filter)
  const list=document.createElement("div")
  log.append(list)
  const empty=el(log,"p","Ничего не найдено")
  empty.hidden=true
  filter.oninput=()=>{
    const query=filter.value.trim().toLowerCase()
    let matches=0
    for(const entry of list.children){
      entry.hidden=!entry.textContent.toLowerCase().includes(query)
      if(!entry.hidden)matches++
    }
    empty.hidden=matches>0||!list.children.length
  }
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
      filter.oninput()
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

function project(rows, limit, count, exclude=""){
  let left=count,free=0
  const steps=rows.map(r=>{
    const offline=r.state==="offline"||r.name===exclude
    const used=r.active+r.reserved
    const seats=offline?0:Math.max(0,limit-used)
    const take=Math.min(seats,left)
    const first=count-left+1
    left-=take
    free+=seats
    return {...r,offline,used,seats,take,first,last:count-left}
  })
  return {steps,left,free,placed:count-left,remaining:free-count+left}
}

function el(root,tag,text="",cls=""){
  const item=document.createElement(tag)
  item.textContent=text
  if(cls)item.className=cls
  root.append(item)
  return item
}
function action(root,title,fn){
  const btn=el(root,"button",title)
  btn.type="button"
  btn.onclick=fn
  return btn
}

function renderCapacity(root,data){
  root.replaceChildren()
  if(!data.rows)return
  root.className="pa-lab"
  const style=el(root,"style")
  style.textContent=`
.pa-lab{--ink:#f4f3ff;--muted:#b3b0ce;--line:#393453;--mint:#68e0bc;--lilac:#bcabff;--orange:#ffc37c;box-sizing:border-box;min-width:0;background:#100f20;border:1px solid #343050;border-radius:20px;margin:12px 0;color:var(--ink);font:14px/1.45 system-ui,sans-serif;overflow:hidden;white-space:normal;overflow-wrap:anywhere;font-variant-numeric:tabular-nums;container-type:inline-size}
.pa-lab *{box-sizing:border-box}
.pa-lab .pa-head{padding:22px 20px 19px;background:radial-gradient(ellipse at 92% -20%,#54389a77,transparent 70%),linear-gradient(120deg,#1d1935,#17142b)}
.pa-lab .pa-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.pa-lab .pa-over{font-size:10px;font-weight:750;letter-spacing:1.55px;color:var(--lilac);text-transform:uppercase}
.pa-lab .pa-major{font-size:clamp(20px,5cqi,26px);font-weight:730;letter-spacing:-.7px;margin:6px 0 15px}
.pa-lab .pa-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.pa-lab .pa-value{display:block;font-size:clamp(20px,5cqi,26px);font-weight:650;line-height:1.3}
.pa-lab .pa-muted,.pa-lab small{color:var(--muted);font-size:12px}
.pa-lab .pa-tabs{display:flex;border-bottom:1px solid var(--line);padding:0 12px;gap:10px}
.pa-lab button{background:#24213b;border:1px solid var(--line);border-radius:9px;color:var(--ink);font:inherit;font-weight:570;cursor:pointer;padding:7px 11px;transition:background .16s}
.pa-lab button:hover{background:#383155}
.pa-lab :focus-visible{outline:2px solid #b2a1ff;outline-offset:2px}
.pa-lab .pa-tabs button{flex:1;background:none;color:var(--muted);padding:14px 0;border:0;border-bottom:2px solid transparent;border-radius:0;font-size:13px}
.pa-lab .pa-tabs button[aria-pressed=true]{color:var(--ink);border-color:#b49aff}
.pa-lab .pa-body{padding:18px 20px}
.pa-lab .pa-card{margin-top:12px;padding:14px;background:#1a182d;border-radius:14px;border:1px solid var(--line)}
.pa-lab .pa-card:first-child{margin-top:0}
.pa-lab .pa-name{font-size:13px;font-weight:680;letter-spacing:.1px}
.pa-lab .pa-track{display:flex;height:9px;border-radius:6px;background:#36314f;overflow:hidden;margin:12px 0 9px}
.pa-lab .pa-track span{height:100%;transition:width .2s}
.pa-lab .pa-good{color:var(--mint)}
.pa-lab .pa-warn{color:var(--orange)}
.pa-lab .pa-note{padding:11px 13px;border-radius:11px;background:#2c2230;color:#ffcd9d;font-size:13px;margin:12px 0 0}
.pa-lab .pa-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:15px 0}
.pa-lab label{display:block;color:var(--muted);font-size:12px}
.pa-lab input,.pa-lab select{font:inherit;font-size:15px;background:#19172b;color:var(--ink);border:1px solid #484065;padding:10px;border-radius:10px;width:100%;margin-top:5px}
.pa-lab .pa-chips{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0}
.pa-lab .pa-chips button{font-size:12px}
.pa-lab .pa-result{margin-top:18px;border-top:1px solid var(--line);padding-top:16px}
.pa-lab .pa-legend{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px;font-size:12px}
.pa-lab .pa-line{padding:11px 0;border-bottom:1px solid var(--line)}
@container (max-width:380px){.pa-lab .pa-head,.pa-lab .pa-body{padding:14px 12px}.pa-lab .pa-tabs{gap:4px;padding:0 6px}.pa-lab .pa-tabs button{font-size:12px}.pa-lab .pa-card{padding:11px}.pa-lab .pa-muted{font-size:11px}.pa-lab .pa-form{gap:7px}}
@media(prefers-reduced-motion:reduce){.pa-lab *{transition:none!important}}
`
  function stats(parent,entries){
    const cards=el(parent,"div","","pa-stats")
    for(const [name,value,cls] of entries){
      const c=el(cards,"div")
      el(c,"span",name,"pa-muted")
      el(c,"strong",String(value),"pa-value "+(cls||""))
    }
  }
  function bar(root,used,take,limit,color){
    const track=el(root,"div","","pa-track")
    track.setAttribute("aria-hidden","true")
    for(const [n,bg] of [[used,color],[take,"#68e0bc"]]){
      const piece=el(track,"span")
      piece.style.width=Math.min(100,n*100/limit)+"%"
      piece.style.background=bg
    }
  }
  const header=el(root,"div","","pa-head")
  const top=el(header,"div","","pa-row")
  el(top,"div","Сейчас · следующий сквад","pa-over")
  el(top,"small",data.demo?"Демо":data.lab?"Запись включена":"Симуляция")
  el(header,"div",data.next||"Нет доступных мест","pa-major")
  const sum=k=>data.rows.reduce((v,r)=>v+r[k],0)
  stats(header,[["Активных",sum("active")],["Резерв",sum("reserved")],["Свободно",data.free,"pa-good"]])
  const tabs=el(root,"div","","pa-tabs")
  const body=el(root,"div","","pa-body")
  const screens=[]
  const controls=[]
  const titles=["Загрузка","Прогноз","Диагностика"]
  function show(i){
    screens.forEach((s,j)=>{s.hidden=i!==j;controls[j].setAttribute("aria-pressed",String(i===j))})
  }
  for(const [i,title] of titles.entries()){
    controls.push(action(tabs,title,()=>show(i)))
    screens.push(el(body,"div"))
  }
  const [overview,plan,diagnostics]=screens
  const labels={offline:"Недоступен",full:"Заполнен",critical:"От 95%",warning:"От 80%",ok:"Доступен"}
  const colors={ok:"#a58aff",warning:"#f8bb72",critical:"#fe8a63",full:"#ee7995",offline:"#918da8"}
  for(const r of data.rows){
    const used=r.active+r.reserved
    const panel=el(overview,"div","","pa-card")
    const row=el(panel,"div","","pa-row")
    el(row,"div",r.name,"pa-name")
    el(row,"small",labels[r.state],r.state==="ok"?"pa-good":"pa-warn")
    bar(panel,used,0,r.limit,colors[r.state])
    const line=el(panel,"div","","pa-row")
    el(line,"strong",used+" / "+r.limit)
    el(line,"span","Свободно "+r.free,"pa-muted")
    if(used>r.limit)el(panel,"div","Превышение на "+(used-r.limit),"pa-warn")
    if(r.reserved)el(panel,"small","Из них в резерве "+r.reserved)
    if(r.reason)el(panel,"div",r.reason,"pa-warn")
  }
  const inaccessible=data.rows.filter(r=>r.state==="offline")
  const shared=data.rows.some(r=>r.shared?.length)
  if(shared||inaccessible.length)action(el(overview,"div","","pa-chips"),"Проверить ноды →",()=>show(2))
  el(diagnostics,"strong","Доступность по данным панели")
  el(diagnostics,"div","Проверяются привязки сквадов. Сетевой тест не выполняется.","pa-muted")
  if(shared)el(diagnostics,"div","У сквадов есть общие ноды. Дополнительные места в скваде не увеличивают мощность этих серверов.","pa-note")
  for(const r of data.rows){
    const c=el(diagnostics,"div","","pa-card")
    el(c,"div",r.name,"pa-name")
    el(c,"div","Входящих подключений "+r.inbounds+" · Нод "+(r.nodes??"—"),"pa-muted")
    if(r.reason)el(c,"div",r.reason,"pa-warn")
    if(r.shared?.length)el(c,"div","Общие ноды с "+r.shared.join(", "),"pa-warn")
    if(!r.reason)el(c,"div","Доступен для расчёта","pa-good")
  }
  el(plan,"strong","Что будет при росте?")
  el(plan,"div","Только расчёт. Лимит, сквады и подписки останутся прежними.","pa-muted")
  const form=el(plan,"div","","pa-form")
  function numeric(label,initial){
    const field=el(el(form,"label",label),"input")
    field.type="number";field.min="1";field.max="100000";field.required=true;field.value=initial
    field.oninput=recalc
    return field
  }
  const count=numeric("Новые клиенты",100)
  const limit=numeric("Мест на сквад",data.limit)
  const exclude=el(el(plan,"label","Исключить из расчёта"),"select")
  el(exclude,"option","Все доступные сквады").value=""
  for(const r of data.rows)if(r.state!=="offline")el(exclude,"option",r.name).value=r.name
  exclude.onchange=recalc
  const chips=el(plan,"div","","pa-chips")
  for(const n of [10,50,100,250])action(chips,"+"+n,()=>{count.value=n;recalc()})
  action(chips,"Сбросить",()=>{count.value=100;limit.value=data.limit;exclude.value="";recalc()})
  const outcome=el(plan,"div","","pa-result")
  outcome.setAttribute("aria-live","polite")
  function recalc(){
    outcome.replaceChildren()
    if(!limit.validity.valid||!count.validity.valid){
      el(outcome,"div","Введите целые числа от 1 до 100 000.","pa-warn")
      return
    }
    const cap=limit.valueAsNumber
    const p=project(data.rows,cap,count.valueAsNumber,exclude.value)
    stats(outcome,[["Получат место",p.placed,"pa-good"],["Без места",p.left,p.left?"pa-warn":""],["Останется",p.remaining]])
    if(p.left)el(outcome,"div","Первый отказ — заявка №"+(p.placed+1)+". При таком лимите понадобится ещё сквадов — "+Math.ceil(p.left/cap)+".","pa-note")
    const key=el(outcome,"div","","pa-legend")
    el(key,"span","● Уже занято").style.color="#bbabff"
    el(key,"span","● Новые клиенты","pa-good")
    for(const r of p.steps){
      const card=el(outcome,"div","","pa-card")
      const row=el(card,"div","","pa-row")
      el(row,"strong",r.name,"pa-name")
      el(row,"strong","+"+r.take,r.take?"pa-good":"pa-muted")
      bar(card,r.used,r.take,cap,"#a58aff")
      el(card,"div",r.offline?"Исключён из прогноза":r.take?"Заявки №"+r.first+(r.take>1?"–"+r.last:"")+" · Занято "+(r.used+r.take)+" из "+cap:r.used>=cap?"Свободных мест нет":"Очередь не дошла","pa-muted")
    }
    el(el(outcome,"div","","pa-line"),"small","Без продлений и освобождения мест. Текущие резервы учитываются.")
  }
  recalc()
  show(0)
}
