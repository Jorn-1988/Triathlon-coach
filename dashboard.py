"""Genereert een zelfstandige dashboard-pagina (1 HTML-bestand, geen externe bronnen)."""
import datetime as dt
import json
import os

HEALTH = ("sleepSecs", "sleepScore", "hrv", "restingHR")

PAGE = """<!doctype html><html lang="nl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Triatlon-dashboard</title>
<style>
:root{--bg:#f4f5f7;--card:#fff;--tx:#1b1f24;--mut:#6b7280;--line:#e5e7eb}
@media(prefers-color-scheme:dark){:root{--bg:#0f1318;--card:#181e26;--tx:#e8ecf1;--mut:#97a1ad;--line:#2a323d}}
body{margin:0;background:var(--bg);color:var(--tx);font:15px system-ui,sans-serif;padding:12px;max-width:560px;margin:auto}
h1{font-size:20px;margin:6px 4px}h2{font-size:15px;margin:0 0 8px}.card{background:var(--card);border-radius:14px;padding:14px;margin:10px 0}
.kpi{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;text-align:center}.kpi b{display:block;font-size:22px}
.mut,.ax{color:var(--mut);fill:var(--mut);font-size:11px}svg{width:100%;height:auto}.lg{display:flex;gap:12px;font-size:12px;color:var(--mut)}
.lg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px}
.row{display:flex;justify-content:space-between;gap:8px;padding:7px 0;border-top:1px solid var(--line)}.row:first-of-type{border:0}
.tag{font-size:12px;padding:2px 8px;border-radius:99px;background:var(--line)}
</style></head><body><h1>Triatlon-dashboard</h1><div class="mut" id="upd" style="margin:0 4px 6px"></div>
<div id="app"></div>
<script>
const D=__DATA__;
const C={Swim:'#2e86de',Ride:'#e67e22',Run:'#27ae60'},L={Swim:'Zwemmen',Ride:'Fietsen',Run:'Lopen'};
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt=s=>{const h=Math.floor(s/3600),m=Math.round(s%3600/60);return h?h+'u'+String(m).padStart(2,'0'):m+' min'};
const ds=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const mon=s=>{const d=new Date(s+'T00:00');d.setDate(d.getDate()-(d.getDay()+6)%7);return ds(d)};
const card=(t,h)=>`<div class="card"><h2>${t}</h2>${h}</div>`;
const legend=s=>'<div class="lg">'+s.map(x=>`<span><i style="background:${x.c}"></i>${x.n}</span>`).join('')+'</div>';
function lines(labels,series,h=150){
 const w=340,p=26,all=series.flatMap(s=>s.v.filter(x=>x!=null));
 if(!all.length)return '<p class="mut">Nog geen data.</p>';
 const lo=Math.min(...all),hi=Math.max(...all),n=labels.length;
 const x=i=>p+i*(w-p-6)/Math.max(n-1,1),y=v=>h-18-(v-lo)/((hi-lo)||1)*(h-30);
 let s=`<svg viewBox="0 0 ${w} ${h}"><text x="0" y="12" class="ax">${Math.round(hi)}</text><text x="0" y="${h-20}" class="ax">${Math.round(lo)}</text>`+
 `<text x="${p}" y="${h-3}" class="ax">${labels[0].slice(5)}</text><text x="${w-6}" y="${h-3}" text-anchor="end" class="ax">${labels[n-1].slice(5)}</text>`;
 for(const se of series){let d='';se.v.forEach((v,i)=>{if(v!=null)d+=(d?'L':'M')+x(i).toFixed(1)+' '+y(v).toFixed(1)});s+=`<path d="${d}" fill="none" stroke="${se.c}" stroke-width="2"/>`}
 return s+'</svg>'+legend(series)}
const today=D.today,out=[];D.activities.sort((a,b)=>a.date<b.date?-1:1);
const wl=D.wellness.filter(w=>w.ctl!=null),last=wl[wl.length-1];
const rs=D.races.filter(r=>r.date>=today).sort((a,b)=>a.date<b.date?-1:1),race=rs[0],goal=rs.find(r=>r.priority==='A');
const days=r=>Math.round((new Date(r.date)-new Date(today))/864e5);
let k='';
if(last)k+=`<div class="kpi"><div><b>${last.ctl.toFixed(0)}</b><span class="mut">Fitheid</span></div><div><b>${last.atl.toFixed(0)}</b><span class="mut">Vermoeidheid</span></div><div><b>${(last.ctl-last.atl>0?'+':'')+(last.ctl-last.atl).toFixed(0)}</b><span class="mut">Vorm</span></div></div>`;
if(goal)k+=`<p style="margin:12px 0 0">Hoofddoel: <b>${esc(goal.name)}</b> over <b>${days(goal)} dagen</b></p>`;
if(race&&race!==goal)k+=`<p style="margin:6px 0 0">Eerstvolgende wedstrijd: <b>${esc(race.name)}</b> over <b>${days(race)} dagen</b> <span class="tag">${esc(race.priority)}</span></p>`;
out.push(card('Status',k||'<p class="mut">Nog geen data.</p>'));
if(D.readiness){const m={go:'Groen licht',easy:'Rustig aan',rest:'Rustdag'}[D.readiness.level];
 out.push(card('Herstel vandaag',`<b>${m}</b><p class="mut" style="margin:4px 0 0">${esc(D.readiness.reasons.join(' · '))}</p>`))}
if(last&&last.ctl>0){const r=last.atl/last.ctl,b=last.ctl<20?['Te weinig data','#95a5a6']:r<.8?['Laag','#2e86de']:r<1.5?['Optimaal','#27ae60']:r<2?['Hoog','#e67e22']:['Zeer hoog','#e74c3c'];
 out.push(card('Acute belasting',`<div class="kpi"><div><b>${last.atl.toFixed(0)}</b><span class="mut">Acute belasting</span></div><div><b style="color:${b[1]}">${b[0]}</b><span class="mut">Status</span></div><div><b>${r.toFixed(2)}</b><span class="mut">Ratio</span></div></div><p class="mut" style="margin:10px 0 0;font-size:12px">${last.ctl<20?'Je historiek is nog kort (fitheid is een gemiddelde over ongeveer 6 weken), dus ratio en vorm zijn nog niet betrouwbaar. ':''}Schatting van Intervals.icu (kortetermijn- tegenover langetermijnbelasting), niet de waarde van je Garmin.</p>`))}
const c0=new Date(today+'T00:00');c0.setDate(c0.getDate()-27);const cut=ds(c0),F=[0,0,0];
D.activities.filter(a=>a.date>=cut).forEach(a=>a.zl.forEach((v,i)=>F[i]+=v));const ft=F[0]+F[1]+F[2];
if(ft>0){const nm=['Laag aeroob','Hoog aeroob','Anaeroob'],cl=['#2e86de','#e67e22','#e74c3c'];
 out.push(card('Belastingsfocus (4 weken)',F.map((v,i)=>`<div style="margin:8px 0"><div class="row" style="border:0;padding:0 0 3px"><span>${nm[i]}</span><span class="mut">${(v/ft*100).toFixed(0)}% · ${v.toFixed(0)}</span></div><div style="background:var(--line);border-radius:6px;height:10px"><div style="width:${v/ft*100}%;background:${cl[i]};height:10px;border-radius:6px"></div></div></div>`).join('')+'<p class="mut" style="margin:10px 0 0;font-size:12px">Schatting op basis van tijd in hartslag- of vermogenszones. Garmin gebruikt eigen doelbereiken.</p>'))}
out.push(card('Fitheid en vermoeidheid',lines(wl.map(w=>w.id),[{n:'Fitheid',c:'#2e86de',v:wl.map(w=>w.ctl)},{n:'Vermoeidheid',c:'#e74c3c',v:wl.map(w=>w.atl)},{n:'Vorm',c:'#95a5a6',v:wl.map(w=>w.ctl-w.atl)}])));
const CAT=['Swim','Bike','Ebike','Run','Other'],CC={Swim:'#2e86de',Bike:'#e67e22',Ebike:'#f1c40f',Run:'#27ae60',Other:'#9b59b6'},CL={Swim:'Zwemmen',Bike:'Koersfiets',Ebike:'E-bike',Run:'Lopen',Other:'Overig'};
const m0=new Date(mon(today)+'T00:00'),dn=['Ma','Di','Wo','Do','Vr','Za','Zo'];
const wkDays=o=>Array.from({length:7},(_,i)=>{const x=new Date(m0);x.setDate(x.getDate()+i-7*o);return ds(x)});
const hrs=day=>{const r=Object.fromEntries(CAT.map(c=>[c,0]));D.activities.filter(a=>a.date===day).forEach(a=>r[a.cat]+=a.time/3600);return r};
const W=[wkDays(1),wkDays(0)].map(w=>w.map(hrs)),sum=r=>CAT.reduce((q,c)=>q+r[c],0),tot=w=>w.reduce((q,r)=>q+sum(r),0);
const mx=Math.max(1,...W.flat().map(sum));
const wkSvg=w=>{let s='<svg viewBox="0 0 340 125">';w.forEach((r,i)=>{let y=100;const t=sum(r);
 for(const c of CAT){const h=r[c]/mx*80;y-=h;if(h>0)s+=`<rect x="${10+i*47}" y="${y.toFixed(1)}" width="34" height="${h.toFixed(1)}" fill="${CC[c]}" rx="2"/>`}
 if(t>0)s+=`<text x="${27+i*47}" y="${(y-4).toFixed(1)}" text-anchor="middle" class="ax">${t.toFixed(1)}</text>`;
 s+=`<text x="${27+i*47}" y="118" text-anchor="middle" class="ax">${dn[i]}</text>`});return s+'</svg>'};
const ix=(new Date(today+'T00:00').getDay()+6)%7,dif=tot(W[1].slice(0,ix+1))-tot(W[0].slice(0,ix+1));
const used=CAT.filter(c=>W.flat().some(r=>r[c]>0)).map(c=>({n:CL[c],c:CC[c]}));
out.push(card('Uren per dag (uren boven elke balk)',`<b>Vorige week</b>${wkSvg(W[0])}<p style="margin:2px 0 12px">Totaal <b>${fmt(tot(W[0])*3600)}</b></p><b>Deze week</b>${wkSvg(W[1])}<p style="margin:2px 0 8px">Totaal <b>${fmt(tot(W[1])*3600)}</b> · ${dif>=0?'+':'−'}${fmt(Math.abs(dif)*3600)} ten opzichte van dezelfde dag vorige week</p>${legend(used)}`));
if(D.health){const w=D.wellness;
 out.push(card('Slaap (uren)',lines(w.map(x=>x.id),[{n:'Slaap',c:'#8e44ad',v:w.map(x=>x.sleepSecs?x.sleepSecs/3600:null)}])));
 out.push(card('HRV en rusthartslag',lines(w.map(x=>x.id),[{n:'HRV',c:'#16a085',v:w.map(x=>x.hrv)},{n:'Rusthartslag',c:'#e74c3c',v:w.map(x=>x.restingHR)}])))}
const row=(e,t)=>`<div class="row"><span>${e.cat?`<i style="color:${CC[e.cat]};font-style:normal">●</i> `:''}${esc(e.date.slice(5))} · ${esc(e.name)}${e.why?`<br><small class="mut">${esc(e.why)}</small>`:''}</span><span class="mut">${fmt(e[t])}</span></div>`;
out.push(card('Komende trainingen',D.events.map(e=>row(e,'time')).join('')||'<p class="mut">Niets gepland.</p>'));
out.push(card('Recent gedaan',D.activities.slice(-8).reverse().map(a=>row(a,'time')).join('')||'<p class="mut">Nog niets.</p>'));
document.getElementById('app').innerHTML=out.join('');document.getElementById('upd').textContent='Bijgewerkt '+D.updated;
</script></body></html>"""


def category(a, ebike_names):
    name = (a.get("name") or "").lower()
    t = a.get("type") or ""
    if t == "EBikeRide" or any(n in name for n in ebike_names):
        return "Ebike"
    return {
        "Swim": "Swim", "OpenWaterSwim": "Swim", "Ride": "Bike", "VirtualRide": "Bike",
        "GravelRide": "Bike", "MountainBikeRide": "Bike", "Run": "Run", "TrailRun": "Run", "VirtualRun": "Run",
    }.get(t, "Other")


def zone_split(a):
    """Verdeelt de trainingsbelasting in laag aeroob / hoog aeroob / anaeroob."""
    z = a.get("icu_hr_zone_times") or a.get("icu_zone_times")
    if z and isinstance(z[0], dict):
        z = [x.get("secs", 0) for x in z]
    z = [float(x or 0) for x in (z or [])]
    if sum(z) > 0:
        t = sum(z)
        return [sum(z[:2]) / t, sum(z[2:4]) / t, sum(z[4:]) / t]
    v = a.get("icu_intensity")
    if not v:
        return [0, 0, 0]
    v = v * 100 if v < 3 else v
    return [1, 0, 0] if v < 75 else [0, 1, 0] if v < 105 else [0, 0, 1]


def build(client, cfg, today, ready, out, why=None):
    old = (today - dt.timedelta(days=90)).isoformat()
    show_health = cfg.get("dashboard", {}).get("include_health", False)
    keep = ["id", "ctl", "atl"] + (list(HEALTH) if show_health else [])
    wl = client.wellness(old, today.isoformat())
    acts = client.get("/activities", oldest=old, newest=today.isoformat())
    evs = client.get(
        "/events",
        oldest=today.isoformat(),
        newest=(today + dt.timedelta(days=14)).isoformat(),
        category="WORKOUT",
    )
    hide = [h.lower() for h in cfg.get("dashboard", {}).get("hide_names", [])]
    acts = [a for a in acts if not any(h in (a.get("name") or "").lower() for h in hide)]
    ebikes = [n.lower() for n in cfg.get("dashboard", {}).get("ebike_names", ["e-bik", "ebike"])]
    data = {
        "today": today.isoformat(),
        "updated": dt.datetime.now().strftime("%d/%m %H:%M"),
        "health": show_health,
        "readiness": {"level": ready[0], "reasons": ready[1]} if show_health else None,
        "races": [dict(name=r["name"], date=r["date"], priority=r.get("priority", "C")) for r in cfg.get("races", [])],
        "wellness": [{k: w.get(k) for k in keep} for w in wl],
        "activities": [
            {"date": a["start_date_local"][:10], "type": a.get("type"), "cat": category(a, ebikes), "name": a.get("name", ""), "time": a.get("moving_time") or 0,
             "zl": [round((a.get("icu_training_load") or 0) * p, 1) for p in zone_split(a)]}
            for a in acts
        ],
        "events": [
            {"date": e["start_date_local"][:10], "name": e.get("name", ""), "time": e.get("moving_time") or 0,
             "why": (why or {}).get(e.get("external_id"), "")}
            for e in sorted(evs, key=lambda e: e["start_date_local"])
        ],
    }
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
