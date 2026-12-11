"""One commissioned study per Notebook socket, including other active siblings of the same account."""
from contextlib import nullcontext
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from wb_python.errors import WorkbenchError
from wb_python.managed_broker import ManagedPeer
from wb_python.visit_gateway import NotebookVisitGateway, NotebookVisitServer


class GatewayBoundary(unittest.TestCase):
    def test_socket_requires_both_peer_identities_and_the_commissioned_thread(self):
        target = dict(profile="research", activation=2, thread=str(uuid4()), session=str(uuid4()))
        sibling = dict(target, thread=str(uuid4()), session=str(uuid4()))
        requests = []
        class Runtime:
            def execute(self, action, data, *, binding, principal):
                requests.append((binding, principal))
                return {"agents":[], "visits":[]}

        root_uid = os.geteuid()
        client_uid, other_uid = 65035, 65036
        gateway = NotebookVisitGateway(Runtime(), principal="researcher", endpoint="commissioned", origin=target)
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "visiting.sock"
            with NotebookVisitServer(path, client_uid, lambda:nullcontext(gateway)) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    peer = ManagedPeer(path, other_uid, "researcher")
                    def observed(sock):
                        return other_uid if threading.current_thread() is threading.main_thread() else client_uid
                    with patch("wb_python.managed_broker.peer_uid", side_effect=observed):
                        self.assertEqual(peer.request("visit-origin",{}), target)
                        self.assertEqual(peer.request("visit",dict(target,action="discover",data={}))["visits"],[])
                        for other in (sibling, dict(target, activation=1), dict(target, profile="foreign")):
                            with self.assertRaises(WorkbenchError) as refused:
                                peer.request("visit", dict(other,action="discover",data={}))
                            self.assertEqual(refused.exception.code,"permission_denied")
                        with self.assertRaises(WorkbenchError):
                            peer.request("submit",{})
                        with self.assertRaises(WorkbenchError):
                            ManagedPeer(path,other_uid,"other").request("visit-origin",{})
                    self.assertNotEqual(root_uid, other_uid)
                    with self.assertRaises(WorkbenchError):
                        peer.request("visit",dict(target,action="discover",data={}))
                    self.assertEqual(requests,[({**target, "endpoint":"commissioned"}, "researcher")])
                finally:
                    server.shutdown()
                    worker.join()
