"""Paired LocalTransport fixtures with a real endpoint and a synthetic native peer."""
import json
import tempfile
import unittest
import uuid

from wb_client import Client, ClientError
from wb_python import LocalTransport, Workbench
from wb_python.endpoint import OperatorPolicy
from test_foundation import FakeNative, FakeProfiles, THREAD, PARENT, TURN, CWD


class EndpointWire(LocalTransport):
    def __init__(self, policy, native):
        super().__init__(policy)
        endpoint = self._endpoint
        profiles = FakeProfiles()
        endpoint._profiles = profiles
        endpoint._workbench = Workbench(profiles, allowed_threads=(THREAD,),caller_thread=PARENT,
                                        enabled_operations=('read','resume','submit','start'),
                                        receipt_log=endpoint._receipt_log(),_native=native)
        self.calls = []
        self.failure = None

    def exchange(self, raw):
        parsed = json.loads(raw)
        self.calls.append((parsed['operation'],len(raw)))
        result = super().exchange(raw)
        if parsed['operation'] == self.failure:
            raise OSError('synthetic reply lost')
        return result


class Capacity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.native = FakeNative()
        self.conf = dict(schema='wb.python.endpoint-policy.v2',principal='synthetic-admin',
                         capacity={'role':'Admin'},operations=['session.attach','request.submit','request.start',
                                                              'request.result','request.status','request.events'],
                         profiles=['selected'],threads={THREAD:'selected'},workspace=CWD,caller_thread=PARENT,
                         receipt_root=self.temp.name,native_socket='/synthetic/native',
                         profile_helper={'path':'/synthetic/helper','sha256':'a'*64})
        self.wire = EndpointWire(OperatorPolicy.from_dict(self.conf),self.native)
        self.client = Client(self.wire)
        self.session = self.client.attach('selected',THREAD)
        self.action = str(uuid.uuid4())

    def test_large_approved_action_and_verified_paged_return(self):
        message = 'x'*80000
        fragments = ['한글'*3000]+[f'cell-{index}' for index in range(13)]+['\nlast sentinel']
        request = self.session.submit_expanded(message,context=fragments,action_id=self.action)
        queued = self.native.queued[0]
        self.assertNotEqual(queued['clientUserMessageId'],self.action)
        self.assertEqual(queued['input'][0]['text'],message)
        self.assertEqual([x['text'] for x in queued['input'][1:]],['Explicitly selected context:\n'+x for x in fragments])
        self.assertEqual(sum(op=='request.commit' for op,n in self.wire.calls),1)
        self.assertGreater(sum(op=='request.chunk' for op,n in self.wire.calls),1)
        self.assertLessEqual(max(n for _,n in self.wire.calls),65536)
        replay=self.session.submit_expanded(message,context=fragments,action_id=self.action)
        self.assertEqual(replay.handle,request.handle)
        self.assertEqual(self.native.writes,[('submit',THREAD)])
        request.start()
        self.native.turn_rows[0]['status']='completed'
        answer='선택'*340000
        self.native.item_rows=[{'turnId':TURN,'item':{'type':'userMessage','id':'u1','clientId':queued['clientUserMessageId']}},
                              {'turnId':TURN,'item':{'type':'agentMessage','id':'answer','text':answer,'phase':'final_answer'}}]
        value=request.result_expanded()
        self.assertEqual(value['messages'][0]['text'],answer)
        self.assertGreater(sum(op=='request.result_page' for op,n in self.wire.calls),3)

    def test_unknown_ack_is_read_only_recoverable(self):
        self.wire.failure='request.commit'
        with self.assertRaises(ClientError) as failed:
            self.session.submit_expanded('accepted exactly once',action_id=self.action)
        self.assertTrue(failed.exception.acceptance_unknown)
        self.wire.failure=None
        digest=failed.exception.known_reference['request_sha256']
        recovered=self.session.recover_expanded(self.action,digest)
        self.assertEqual(recovered.request_sha256,digest)
        self.assertEqual(self.native.writes,[('submit',THREAD)])

    def test_policy_independent_of_caller_and_no_legacy_downgrade(self):
        ordinary=EndpointWire(OperatorPolicy.from_dict({**self.conf,'capacity':{'role':'Ordinary'}}),FakeNative())
        reader=Client(ordinary).attach('selected',THREAD)
        facts=reader.capacity()
        self.assertIsNone(facts['available_input_tokens'])
        self.assertEqual((facts['role'],facts['fragment_count']),('Ordinary',8))
        with self.assertRaises(ClientError):
            reader.submit_expanded('x'*40000,action_id=self.action,capacity=self.session.capacity())
        self.assertFalse(any(op=='request.commit' for op,n in ordinary.calls))
        old={k:v for k,v in self.conf.items() if k!='capacity'}
        old['schema']='wb.python.endpoint-policy.v1'
        old_session=Client(EndpointWire(OperatorPolicy.from_dict(old),self.native)).attach('selected',THREAD)
        with self.assertRaises(ClientError) as unsupported:
            old_session.capacity()
        self.assertEqual(unsupported.exception.code,'unsupported_operation')

    def test_lost_chunk_does_not_dispatch_incomplete_request(self):
        self.wire.failure='request.chunk'
        with self.assertRaises(ClientError) as error:
            self.session.submit_expanded('x'*95000,action_id=self.action)
        self.assertFalse(error.exception.acceptance_unknown)
        self.assertEqual(self.native.writes,[])
        self.wire.failure=None
        request=self.session.submit_expanded('x'*95000,action_id=self.action)
        self.assertEqual(self.native.writes,[('submit',THREAD)])
        self.assertEqual(request.native['client_user_message_id'], self.native.queued[0]['clientUserMessageId'])

if __name__ == '__main__':
    unittest.main(verbosity=2)
