from contextlib import asynccontextmanager
from datetime import datetime,timezone
from fastapi import FastAPI,Depends,HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import Base,engine,get_db,migrate_demo_orphan_customer_reference
from app import models
from app.schemas import IncidentCreate,IncidentOut,ApprovalRequest
from app.agent import build_graph
from app.services import create_plan,history
from langgraph.types import Command
from langgraph.checkpoint.postgres import PostgresSaver
from app.config import settings

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    migrate_demo_orphan_customer_reference()
    with PostgresSaver.from_conn_string(settings.checkpoint_database_url) as checkpointer:
        checkpointer.setup()
        app.state.checkpointer=checkpointer
        yield

app=FastAPI(title="Autonomous IT / ERP Incident Agent",version="1.0.0",lifespan=lifespan)

@app.get("/",include_in_schema=False)
def dashboard():
    from fastapi.responses import HTMLResponse
    return HTMLResponse('''<!doctype html><html><head><title>Incident Desk</title><style>body{font:16px system-ui;max-width:1000px;margin:40px auto;background:#f4f6f8;color:#17212b}h1{color:#183b56}.card{background:white;padding:18px;margin:12px 0;border-radius:8px;box-shadow:0 1px 5px #ccd}button{padding:8px 14px;margin:4px;cursor:pointer}pre{white-space:pre-wrap}</style></head><body><h1>ERP Incident Desk</h1><p>Investigate incidents and review approval proposals.</p><button onclick="load()">Refresh incidents</button><div id="items"></div><script>async function load(){let rows=await(await fetch('/incidents')).json();document.querySelector('#items').innerHTML=rows.map(x=>`<section class="card"><b>#${x.id} ${x.title}</b> — ${x.status}<p>${x.description}</p><button onclick="investigate(${x.id})">Investigate</button><pre id="r${x.id}"></pre></section>`).join('')}async function investigate(id){let r=await fetch(`/incidents/${id}/investigations`,{method:'POST'});let d=await r.json();document.querySelector('#r'+id).textContent=JSON.stringify(d,null,2);if(d.plan?.plan_id){let box=document.querySelector('#r'+id).parentElement;box.insertAdjacentHTML('beforeend',`<button onclick="decide(${id},${d.plan.plan_id},${d.plan.version},true)">Approve</button><button onclick="decide(${id},${d.plan.plan_id},${d.plan.version},false)">Reject</button>`);}}async function decide(i,p,v,a){let who=prompt('Approver identity');if(!who)return;let r=await fetch(`/incidents/${i}/approval`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({plan_id:p,version:v,approved:a,approver:who})});document.querySelector('#r'+i).textContent=JSON.stringify(await r.json(),null,2);load()}load()</script></body></html>''')

@app.get("/health")
def health(): return {"status":"ok"}

@app.post("/incidents",response_model=IncidentOut,status_code=201)
def create_incident(body:IncidentCreate,db:Session=Depends(get_db)):
    row=models.Incident(**body.model_dump());db.add(row);db.commit();db.refresh(row);return row

@app.get("/incidents",response_model=list[IncidentOut])
def list_incidents(db:Session=Depends(get_db)):
    return list(db.scalars(select(models.Incident).order_by(models.Incident.id.desc())))

@app.get("/incidents/{incident_id}")
def get_incident(incident_id:int,db:Session=Depends(get_db)):
    row=db.get(models.Incident,incident_id)
    if not row:raise HTTPException(404,"Incident not found")
    return {"incident":row,"history":list(db.scalars(select(models.InvestigationHistory).where(models.InvestigationHistory.incident_id==incident_id))),"plans":list(db.scalars(select(models.RemediationPlan).where(models.RemediationPlan.incident_id==incident_id)))}

@app.post("/incidents/{incident_id}/investigations")
def investigate(incident_id:int,db:Session=Depends(get_db)):
    inc=db.get(models.Incident,incident_id)
    if not inc:raise HTTPException(404,"Incident not found")
    if inc.status in {"AWAITING_APPROVAL","RESOLVED"}:
        raise HTTPException(409,f"Incident is {inc.status}; create a new incident to start another workflow")
    db.info["checkpointer"]=app.state.checkpointer
    inc.status="INVESTIGATING";db.commit();graph=build_graph(db);cfg={"configurable":{"thread_id":f"incident-{incident_id}"}}
    try:state=graph.invoke({"incident_id":incident_id},cfg)
    except Exception as exc:inc.status="FAILED";db.commit();raise HTTPException(500,f"Investigation failed: {exc}")
    if state.get("plan") and state.get("plan",{}).get("safe_to_execute"):
        p=create_plan(db,incident_id,state["plan"]);state["plan"]["plan_id"]=p.id;state["plan"]["version"]=p.version
        history(db,incident_id,"PLAN_CREATED",{"plan_id":p.id,"version":p.version,"plan":p.plan})
    elif state.get("status"):
        inc.status=state["status"];db.commit()
    if state.get("status")=="AWAITING_APPROVAL":
        inc.status="AWAITING_APPROVAL";db.commit()
    return {"incident_id":incident_id,"status":state.get("status"),"root_cause":state.get("root_cause"),"evidence":state.get("evidence",[]),"confidence":state.get("confidence"),"severity":state.get("severity"),"affected_component":state.get("affected_component"),"potential_impact":state.get("potential_impact"),"recommendation":state.get("recommendation"),"database":state.get("database"),"logs":state.get("logs"),"rules":state.get("rules",[]),"plan":state.get("plan")}

@app.post("/incidents/{incident_id}/approval")
def decide(incident_id:int,body:ApprovalRequest,db:Session=Depends(get_db)):
    p=db.scalar(select(models.RemediationPlan).where(models.RemediationPlan.id==body.plan_id).with_for_update())
    if not p or p.incident_id!=incident_id:raise HTTPException(404,"Plan not found")
    if p.version!=body.version or p.status!="PENDING":raise HTTPException(409,"Stale or consumed plan")
    expires=p.expires_at if p.expires_at.tzinfo else p.expires_at.replace(tzinfo=timezone.utc)
    if expires<datetime.now(timezone.utc):
        p.status="EXPIRED";inc=db.get(models.Incident,incident_id);inc.status="MANUAL_INVESTIGATION";db.commit()
        raise HTTPException(409,"Approval expired; incident requires manual investigation")
    p.status="APPROVED" if body.approved else "REJECTED"
    db.add(models.AuditLog(incident_id=incident_id,action=f"PLAN_{p.status}",actor=body.approver,details={"plan_id":p.id,"version":p.version}));db.commit()
    db.info["checkpointer"]=app.state.checkpointer
    graph=build_graph(db);cfg={"configurable":{"thread_id":f"incident-{incident_id}"}}
    checkpoint=graph.get_state(cfg)
    if not checkpoint.next or checkpoint.values.get("plan")!=p.plan:
        p.status="STALE";db.commit();raise HTTPException(409,"Approval does not match the exact pending proposal")
    try:result=graph.invoke(Command(resume={"plan_id":p.id,"plan_version":p.version,"approver":body.approver,"approved":body.approved}),cfg)
    except Exception as exc:
        p.status="FAILED";incident=db.get(models.Incident,incident_id);incident.status="MANUAL_INVESTIGATION"
        db.add(models.AuditLog(incident_id=incident_id,action="REMEDIATION_FAILED",actor=body.approver,details={"plan_id":p.id,"error":str(exc)}));db.commit()
        raise HTTPException(409,"Workflow could not complete; incident moved to manual investigation")
    return {"status":result.get("status"),"execution":result.get("execution"),"verification":result.get("verification"),"executed":bool(result.get("execution",{}).get("success"))}

@app.get("/incidents/{incident_id}/history")
def get_history(incident_id:int,db:Session=Depends(get_db)):
    if not db.get(models.Incident,incident_id):raise HTTPException(404,"Incident not found")
    return list(db.scalars(select(models.InvestigationHistory).where(models.InvestigationHistory.incident_id==incident_id).order_by(models.InvestigationHistory.id)))

@app.get("/incidents/{incident_id}/remediation")
def get_plans(incident_id:int,db:Session=Depends(get_db)):
    if not db.get(models.Incident,incident_id):raise HTTPException(404,"Incident not found")
    return list(db.scalars(select(models.RemediationPlan).where(models.RemediationPlan.incident_id==incident_id)))

@app.get("/remediation/{plan_id}")
def get_plan(plan_id:int,db:Session=Depends(get_db)):
    plan=db.get(models.RemediationPlan,plan_id)
    if not plan:raise HTTPException(404,"Plan not found")
    return plan
