from typing import TypedDict
import httpx
from langgraph.graph import StateGraph,START,END
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import interrupt
from app import models
from app.config import settings
from app.services import get_order_evidence,find_rules,history
from app.remediation import execute_plan

class State(TypedDict,total=False):
    incident_id:int;title:str;description:str;order_id:int|None;database:dict;logs:dict;rules:list;root_cause:str;evidence:list;confidence:float;severity:str;affected_component:str;potential_impact:str;recommendation:str;plan:dict;approval:dict;execution:dict;verification:dict;status:str
def build_graph(db):
    def receive(s):
        i=db.get(models.Incident,s["incident_id"])
        if not i:raise ValueError("Incident not found")
        return {"title":i.title,"description":i.description,"order_id":i.order_id}
    def investigate(s):return {"database":get_order_evidence(db,s["order_id"])} if s.get("order_id") else {"database":{}}
    def logs(s):
        try:return {"logs":httpx.get(f"{settings.log_service_url}/logs/order/{s['order_id']}",timeout=5).json()} if s.get("order_id") else {"logs":{}}
        except (httpx.HTTPError,ValueError):return {"logs":{"error":"Log service unavailable"}}
    def rules(s):return {"rules":find_rules(s["title"]+" "+s["description"])}
    def analyze(s):
        o=s.get("database",{}).get("order") or {};l=s.get("logs",{});rs=s.get("rules",[])
        if o.get("tax_code") is None and l.get("error_code")=="TAX_CODE_REQUIRED" and any("tax code" in x["text"].lower() for x in rs):
            return {"root_cause":f"Order #{s['order_id']} failed billing synchronization because its tax code is missing.","confidence":.98,"severity":"MEDIUM","affected_component":"Billing synchronization","potential_impact":"This order cannot produce a billing record until its required tax code is restored.","recommendation":"Apply the customer-configured tax code and retry billing synchronization after approval.","evidence":[{"source":"database","finding":"tax_code is NULL"},{"source":"application_logs","finding":l.get("message")},{"source":"knowledge_base","finding":"Valid tax code required before billing."}]}
        return {"root_cause":"Evidence insufficient or conflicting; manual investigation required.","confidence":.2,"severity":"UNASSESSED","affected_component":"Unknown","potential_impact":"Impact cannot be assessed safely from the available records.","recommendation":"Collect additional records and resolve conflicting evidence before proposing a change.","evidence":[{"source":"database","finding":str(o)},{"source":"application_logs","finding":str(l)},{"source":"knowledge_base","finding":str(rs)}]}
    def propose(s):
        data=s.get("database",{});order=data.get("order") or {};customer=data.get("customer") or {};target=customer.get("billing_tax_code")
        if s.get("confidence",0)<.8 or not order or target not in {"GST_5","GST_12","GST_18","GST_28"}:return {"plan":{"safe_to_execute":False,"reason":"Insufficient evidence or no verified customer tax configuration","requires_approval":True},"status":"NEEDS_MANUAL_REVIEW"}
        return {"plan":{"operation":"SET_TAX_CODE_AND_RETRY","record_id":s["order_id"],"field":"tax_code","value":target,"safe_to_execute":True,"requires_approval":True,"summary":"Set the customer-verified tax code and retry billing synchronization."},"status":"AWAITING_APPROVAL"}
    def approve(s):return {"approval":interrupt({"incident_id":s["incident_id"],"root_cause":s["root_cause"],"plan":s["plan"]})}
    def execute(s):
        a=s["approval"]
        if a.get("plan_version")!=1 or a.get("approved") is not True:raise ValueError("Approval is invalid or plan version does not match")
        return {"execution":execute_plan(db,s["plan"],a["plan_id"],s["incident_id"],a["approver"]),"status":"VERIFYING"}
    def verify(s):
        e=get_order_evidence(db,s["order_id"]);o=e.get("order") or {};b=e.get("billing") or {}
        ok=(o.get("tax_code")==s["plan"].get("value") and o.get("billing_sync_status")=="SUCCEEDED" and b.get("status")=="SYNCED")
        return {"verification":{"success":ok,"database":e},"status":"RESOLVED" if ok else "MANUAL_INVESTIGATION"}
    def reject(s):
        return {"status":"REJECTED"}
    def update(s):
        i=db.get(models.Incident,s["incident_id"]);i.status=s["status"]
        history(db,i.id,"WORKFLOW_UPDATED",{"cause":s.get("root_cause"),"status":s["status"],"execution":s.get("execution"),"verification":s.get("verification")})
        return {}
    g=StateGraph(State)
    nodes={"receive_incident":receive,"investigate_database":investigate,"inspect_application_logs":logs,"retrieve_business_rules":rules,"analyze_root_cause":analyze,"generate_remediation_plan":propose,"human_approval":approve,"execute_remediation":execute,"verify_resolution":verify,"update_incident":update}
    for n,f in nodes.items():g.add_node(n,f)
    for a,b in [(START,"receive_incident"),("receive_incident","investigate_database"),("investigate_database","inspect_application_logs"),("inspect_application_logs","retrieve_business_rules"),("retrieve_business_rules","analyze_root_cause"),("analyze_root_cause","generate_remediation_plan")]:g.add_edge(a,b)
    g.add_conditional_edges("generate_remediation_plan",lambda s:"human_approval" if s["status"]=="AWAITING_APPROVAL" else "update_incident")
    g.add_conditional_edges("human_approval",lambda s:"execute_remediation" if s.get("approval",{}).get("approved") else "reject_approval")
    g.add_node("reject_approval",reject)
    for a,b in [("execute_remediation","verify_resolution"),("verify_resolution","update_incident"),("reject_approval","update_incident"),("update_incident",END)]:g.add_edge(a,b)
    saver=db.info.get("checkpointer")
    if saver is None:raise RuntimeError("LangGraph Postgres checkpointer is not initialized")
    return g.compile(checkpointer=saver)
