import os,sys,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
import antigravity_session as sessions
import agent_runner

class WarmSessionTests(unittest.TestCase):
 def setUp(self):
  sessions.close_all()
  self.addCleanup(sessions.close_all)
 def fake(self):
  session=Mock()
  session.lock=__import__('threading').Lock()
  session.process.poll.return_value=None
  session.last_used=__import__('time').monotonic()
  session.turns=0
  session.ask.return_value={'reply':'Hello'}
  return session
 def test_customer_sessions_are_reused_only_for_same_customer(self):
  first,second=self.fake(),self.fake()
  with patch.object(agent_runner,'enabled',return_value=True),patch.object(sessions,'Session',side_effect=[first,second]) as factory:
   sessions.generate('instagram:100','one');sessions.generate('instagram:100','two');sessions.generate('instagram:200','three')
   self.assertEqual(factory.call_count,2)
   self.assertEqual(first.ask.call_count,2)
   second.ask.assert_called_once_with('three',30)
 def test_eviction_does_not_reassign_customer_context(self):
  first,second,third=self.fake(),self.fake(),self.fake()
  with patch.object(agent_runner,'enabled',return_value=True),patch.object(sessions,'Session',side_effect=[first,second,third]):
   for key in ['a','b','c']:sessions.generate(key,'prompt')
   first.close.assert_called_once()
   self.assertNotIn('a',sessions.SESSIONS)
 def test_timeout_discards_process_before_next_request(self):
  failed,replacement=self.fake(),self.fake()
  failed.ask.side_effect=agent_runner.AgentDraftError('deadline','agent_timeout')
  with patch.object(agent_runner,'enabled',return_value=True),patch.object(sessions,'Session',side_effect=[failed,replacement]):
   with self.assertRaises(agent_runner.AgentDraftError):sessions.generate('a','one')
   self.assertNotIn('a',sessions.SESSIONS)
   sessions.generate('a','two')
   failed.close.assert_called_once()
   replacement.ask.assert_called_once()
 def test_application_credentials_are_not_inherited(self):
  with patch.dict(os.environ,{'INSTAGRAM_ACCESS_TOKEN':'secret','STUDIO_PASSWORD':'private','HOME':'/home/app'}):
   env=sessions.child_environment()
   self.assertNotIn('INSTAGRAM_ACCESS_TOKEN',env)
   self.assertNotIn('STUDIO_PASSWORD',env)
   self.assertEqual(env['HOME'],'/home/app')
