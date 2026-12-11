"""Check selective method review and actual model delivery through commissioned visit owners."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
from http.server import ThreadingHTTPServer

from visit_fixture import VisitProvider, as_thread, commission, key, last_question, pin, put
from wb_python.agent_visits import VisitRuntime
from wb_python.profiles import pinned_module


def reverse_visit(path, plugins, cfg, source, host):
    """The original host now supplies its own two individuals to the original source."""
    root=path.parent
    policy=root/"affiliations.json"
    auth=json.loads(policy.read_bytes())
    role=deepcopy(auth["subjects"][0])
    role["subject"]["profile"]="field"
    auth["subjects"].append(role)
    put(policy,auth)
    helper=plugins/"wb-agent-profiles/scripts/affiliations.py"
    api=pinned_module(helper,pin(helper)["sha256"],"_reverse_affiliations")
    release=Path(cfg["release_policy"])
    release_cfg=json.loads(release.read_bytes())
    example=next(iter(release_cfg["sources"]["study"]["individuals"].values()))
    selected={}
    with api.affiliated_session(policy,workspace=str(root),profile="field",activation=1,sub=host,caller=host,
                                destination=role["subject"]["destination"],principal=cfg["principal"]) as (store,access):
        for foundation in ("P-Count","P-Units"):
            individual=store.create(access,key(),foundation,1,"Field measurement","Independent field perspective","review")["individual"]
            store.membership(access,key(),individual,True,0,"Register field visitor")
            grant=deepcopy(example)
            grant.update(hosts=["study"],foundation_sha256=json.loads(store._current(store._individual(individual))["foundation"])[2])
            selected[individual]=grant
    release_cfg["sources"]["field"]={"profile_id":"field","individuals":selected}
    put(release,release_cfg)
    cfg["hosts"]["study"]["sources"]["field"]=list(selected)
    cfg["episode_roots"]["field"]=str(root/"field-episodes")
    cfg["account_roots"]["field"]=str(root/"field-accounts")
    put(path,cfg)
    execute=VisitRuntime(path).execute
    with as_thread(source):
        group=execute("invite",dict(source="field",individuals=list(selected),operation=key(),question="Compare these samples."))
        assert all(r["host"]=="study" and r["run"]["state"]=="completed" for r in group["visits"])
        accounts={r["visit"]:dict(experience="I checked the receiving study: "+r["run"]["result"]["answer"],
                                  context="Study hosted a field specialist to examine a sample count.") for r in group["visits"]}
        completed=execute("return",dict(operation=key(),visits=list(accounts),accounts=accounts))
        assert all(r["state"]=="returned" for r in completed["visits"])
    with as_thread(host):
        account,=execute("recall",{})["accounts"]
        assert account["group"]==group["group"] and len(account["participants"])==2
        for person in selected:
            assert len(execute("recall",{"individual":person})["episodes"])==1
    print("Reverse direction: study hosted two field individuals; both returned to field with separate episodes and one group account.")


def verify(root, plugins, native):
    with ThreadingHTTPServer(("127.0.0.1",0),VisitProvider) as server:
        server.calls=[]
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            path,host,source,_,people=commission(root,plugins,native,server.server_port)
            cfg=json.loads(path.read_bytes())
            person=people[0]
            target="measurement"
            cfg["knowledge_helper"]=pin(plugins/"wb-agent-profiles/scripts/visit_knowledge.py")
            directory=root/"reviewed"
            directory.mkdir(mode=0o700)
            cfg["knowledge_sources"]={"study":dict(directory=str(directory),targets={
                target:dict(individuals=[person],origins=["field"],readers=["field"],providers=["study"],reviewers=[cfg["principal"]])})}
            cfg["hosts"]["study"]["sources"]={"study":[person]}
            release=Path(cfg["release_policy"])
            grants=json.loads(release.read_bytes())
            grants["sources"]["study"]["individuals"][person]["hosts"].append("study")
            put(release,grants)
            put(path,cfg)
            execute=VisitRuntime(path).execute
            with as_thread(host):
                [visit]=execute("invite",dict(source="study",individuals=[person],operation=key(),question="Compare measurements."))["visits"]
                submission=dict(visit=visit["visit"],run=visit["operation"],target=target,evidence="Paired measurements",
                                limitations="Requires persistent unit identifiers")
                candidates=[]
                for body in ("Compare repeated readings by sample key.","Treat missing matches as zero."):
                    op=key()
                    entry=execute("propose",dict(submission,operation=op,content=body))
                    assert entry==execute("propose",dict(submission,operation=op,content=body))
                    candidates.append(op)
            with as_thread(source):
                mailbox=dict(target=target,individual=person)
                assert len(execute("proposals",mailbox)["proposals"])==2
                approve=dict(mailbox,operation=key(),proposal=candidates[0],decision="accept",base=0)
                assert execute("review",approve)==execute("review",approve)
                decline=dict(mailbox,operation=key(),proposal=candidates[1],decision="decline",base=0)
                try:
                    execute("review",decline)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Stale base admitted")
                assert execute("review",dict(decline,base=1))["state"]=="declined"
                result=execute("proposals",mailbox)
                assert len(result["methods"])==1 and result["methods"][0]["revision"]==1
            with as_thread(host):
                [fresh]=execute("invite",dict(source="study",individuals=[person],operation=key(),question="Apply the approved method."))["visits"]
                assert fresh["run"]["state"]=="completed"
                packet=last_question(server.calls[-1])[0]
                assert packet["reviewed_methods"]==result["methods"]
                assert "missing matches as zero" not in json.dumps(packet)
                assert execute("status",dict(visit=visit["visit"]))["state"]=="open"
            reverse_visit(path,plugins,cfg,source,host)
            print("Two nominations; one accepted and one declined. Stale revision refused. Exact replay created one revision. One reviewed method entered a fresh native input.")
        finally:
            server.shutdown()
            thread.join()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugins",required=True,type=Path)
    parser.add_argument("--native",required=True,type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as location:
        verify(Path(location),args.plugins.resolve(),args.native.resolve())
