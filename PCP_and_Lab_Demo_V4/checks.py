"""Fast offline smoke tests of the real chat pipeline with model generation disabled."""
import csv
from types import SimpleNamespace
from sqlalchemy import select
from app.db.models import Conversation, PastFix, Message
from app.llm.ollama_client import OllamaUnavailable
from app.security.phi_guard import enforce_no_phi
from app.ingestion.code_tables import load_past_fixes


class Offline:
    def chat_text(self,messages,**kwargs):
        self.prompt=messages[-1]["content"]
        raise OllamaUnavailable("offline check")


def verify(answer,session_scope,here):
    def read(name):
        with (here/name).open(encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))
    runtime=SimpleNamespace(llm=Offline(),embedder=None,vector_store=None)
    with session_scope() as db:
        def ask(q,conv=None):
            enforce_no_phi([q],False)
            conv=conv or Conversation(context={},title="check")
            result=answer(db,conv,q,runtime=runtime)
            conv.context=result.context.to_dict()
            conv.messages.append(Message(role="assistant",content=result.content,details=result.details))
            return result.details
        def refs(d):
            return {f["fix_ref"] for f in d["fixes"]}
        f=here/"Sample_previous_fixes.csv"
        assert load_past_fixes(db,f.read_bytes(),f.name,data_origin="synthetic")==0
        rows=list(db.scalars(select(PastFix)))
        assert len(rows)==40 and all(r.data_origin=="synthetic" for r in rows)
        cases=read("Sample_previous_fixes.csv")
        for t in read("Case_questions.csv"):
            d=ask(t["question"])
            assert t["case"] in refs(d),(t,refs(d))
            assert t["case"] in runtime.llm.prompt and "Evidence reviewed" in runtime.llm.prompt
            assert t["note"] in [r["title"][-4:] for r in d["sources"]],t
            row=next(r for r in cases if r["fix_ref"]==t["case"])
            expected={r["fix_ref"] for r in cases if all(r[k]==row[k] for k in ("setting","payer","plan_type","group_code","carc","procedure","dx"))}
            assert refs(d)==expected,(t,refs(d),expected)
            assert any(r["outcome"]==t["outcome"] and r["fix_ref"]==t["case"] for r in d["fixes"])
            allowed = {r["Note"] for r in read(("Laboratory" if row["workflow"]=="Laboratory" else "Family_Medicine")+"/Policy_index.csv")}
            assert all(s["title"][-4:] in allowed for s in d["sources"]), t
        assert refs(ask("UHC commercial PPO. Independent lab CO-4 on 80053 DX E78.5")) == {"SYN-LAB-UH13"}
        assert refs(ask("UHC commercial PPO. Office lab CO-4 on 80053 DX E78.5")) == {"SYN-LAB-UH08"}
        assert not refs(ask("UHC commercial PPO. Independent lab CO-97 on 99214 DX I10"))
        assert not refs(ask("BCBS TX PPO. PCP office OA-18 on 82947 DX R73.9"))
        print("Four billing setting checks passed.")
        print("40 case rows verified, including both outcomes for two shared claim patterns.")
        for dx in read("DX_reference.csv"):
            d=ask("What does DX "+dx["dx"]+" mean?")
            assert any(v["code_type"]=="ICD-10-CM" and v["description"]==dx["description"] for v in d["codes"]),dx
            assert not d["fixes"]
        print("19 ICD-10-CM lookups verified.")
        for q in ["Aetna PPO CO-50 83036 E11.65","UHC Medicare Advantage PPO CO-151 83036 E11.9",
                  "Original Medicare CO-50 83036 E78.5","Original Medicare CO-50 80053 E11.65",
                  "Original Medicare CO-97 83036 E11.65","BCBS TX HMO CO-151 83036 E11.9",
                  "BCBS TX HMO or PPO CO-151 83036 E11.9","CO-50 83036 E11.65",
                  "Original Medicare CO-50 83036 DX E99.99","Original Medicare CO-50 83036 DX E11.65 DOS 2025-01-10"]:
            assert not refs(ask(q)),q
        conv=Conversation(context={},title="test")
        assert refs(ask("Original Medicare CO-50 83036 DX E11.9",conv))=={"SYN-LAB-MC01"}
        assert refs(ask("What about DX E11.65 instead?",conv))=={"SYN-LAB-MC02"}
        assert refs(ask("What evidence was used?",conv))=={"SYN-LAB-MC02"}
        print("10 exclusion checks and 3 sequential questions verified.")
        for t in read("Demo_questions.csv"):
            d=ask(t["Synthetic question"])
            candidates=[r["title"][-4:] for r in d["sources"]]
            if t["Expected note"]=="NONE":
                assert not candidates,(t,candidates)
            else:
                assert candidates[0]==t["Expected note"],(t,candidates)
        print("32 original policy retrieval checks verified.")
