"""Create an offline preview from the same functions used in the MiniShop tab."""
from pathlib import Path
src=Path(__file__).with_name("admin.js").read_text()
ui=src[src.index("function project("):]
html="""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline';style-src 'unsafe-inline'">
<title>POLARNET · Allocator</title><style>
body{margin:0;background:radial-gradient(ellipse at 30% 0%,#28224e,transparent 65%),#0a0914;color:#f6f7ff;min-height:100vh;font:14px/1.5 system-ui,sans-serif}
main{width:min(600px,94%);margin:auto;padding:36px 0}
header{display:flex;align-items:center;justify-content:space-between;margin:0 6px 24px}
header b{letter-spacing:3px}header span{font-size:12px;color:#bdafff}footer{font-size:13px;color:#aeaccd;text-align:center;padding:8px 14px}
</style><main><header><b>POLARNET</b><span>Allocator · 0.3.0-beta.2</span></header>
<div id="app"></div><footer>Автономная демонстрация на тестовых данных. Сквады и ноды приведены для примера. Подключения к серверу нет.</footer>
</main><script>"""+ui+"""
const rows=[1,2].map(n=>({name:"ACCESS-CUSTOMERS-0"+n,active:n===1?10:0,reserved:0,limit:100,free:n===1?90:100,state:"ok",inbounds:2,nodes:1,shared:["ACCESS-CUSTOMERS-0"+(3-n)]}))
renderCapacity(document.getElementById("app"),{limit:100,rows,free:190,next:rows[0].name,lab:false,demo:true})
document.querySelectorAll(".pa-tabs button")[1].click()
</script></html>"""
Path("POLARNET-Allocator-Demo.html").write_text(html)
