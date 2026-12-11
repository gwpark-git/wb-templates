"""Optional explicit host proposals and source-side scientific review."""
from contextlib import contextmanager
from hashlib import sha256

from .contracts import fields,native_id,text
from .errors import require
from .profiles import pinned_module


class VisitKnowledge:
    def _knowledge(self, source, target, individual):
        conf = self.cfg.get("knowledge_sources", {}).get(source, {})
        grant = conf.get("targets", {}).get(target)
        require(grant and individual in grant["individuals"], "visit_unavailable", "No approved source method target.")
        pin = self.cfg["knowledge_helper"]
        owner = pinned_module(pin["path"],pin["sha256"],"_wb_visited_methods")
        return owner,conf["directory"],grant

    def reviewed_visit_methods(self,row,provider):
        source, individual = row["source"],row["individual"]
        conf = self.cfg.get("knowledge_sources",{}).get(source,{})
        result = []
        for target, grant in conf.get("targets",{}).items():
            if individual in grant["individuals"] and self.host in grant["readers"] and provider in grant["providers"]:
                owner, directory, _ = self._knowledge(source,target,individual)
                result.extend(owner.methods(directory,source,target,individual))
        return result

    def propose(self,data):
        fields(data,("visit","run","operation","target","content","evidence","limitations"))
        visit,run,operation = (native_id(data[k]) for k in ("visit","run","operation"))
        row = self.store.get(self.host,self.thread,visit)
        prior = self.store.lookup(self.host,self.thread,visit,run)
        require(prior["state"]=="completed", "visit_unavailable", "A verified completed run is required.")
        source,individual = row["source"],row["individual"]
        target = text(data["target"],128)
        owner,directory,grant = self._knowledge(source,target,individual)
        require(self.host in grant["origins"],"visit_unavailable","This host has no proposal route.")
        request = {k:text(data[k],65536) for k in ("content","evidence","limitations")}
        request.update(source=source,target=target,host=self.host,thread=self.thread,individual=individual,
                       visit=visit,run=run,turn=prior["result"]["turn"],principal=self.principal,
                       input_sha256=prior["result"]["native_input_sha256"],
                       answer_sha256=sha256(prior["result"]["answer"].encode()).hexdigest())
        with self.authorize("read",row):
            return owner.propose(directory,operation,request)

    @contextmanager
    def _review_target(self,data):
        target,individual = text(data["target"],128),text(data["individual"],128)
        owner,directory,grant = self._knowledge(self.host,target,individual)
        require(self.principal in grant["reviewers"],"visit_unavailable","No source reviewer grant.")
        with self.current(), self.release(self.host,individual,self.host_cfg["settings"]["provider"],"recall"):
            yield owner,directory,(self.host,target,individual)

    def proposals(self,data):
        fields(data,("target","individual"))
        with self._review_target(data) as (owner,directory,subject):
            return {"proposals":owner.proposals(directory,*subject),"methods":owner.methods(directory,*subject)}

    def review(self,data):
        fields(data,("target","individual","operation","proposal","decision","base"))
        with self._review_target(data) as (owner,directory,subject):
            return owner.review(directory,native_id(data["operation"]),native_id(data["proposal"]),
                                *subject,self.principal,data["decision"],data["base"])
