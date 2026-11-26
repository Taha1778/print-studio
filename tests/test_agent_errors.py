import os,sys,subprocess,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
import agent_runner
class AgentErrorTests(unittest.TestCase):
 def test_prewrite_failures_have_specific_codes(self):
  cases=[(subprocess.TimeoutExpired('agy',100),'agent_timeout'),(subprocess.CalledProcessError(1,'agy',stderr='deadline exceeded'),'agent_timeout'),(subprocess.CalledProcessError(1,'agy',stderr='unauthenticated'),'agent_auth'),(subprocess.CalledProcessError(1,'agy',stderr='quota exceeded'),'agent_limit')]
  for failure,code in cases:
   with self.subTest(code=code),patch.dict(os.environ,{'AGY_ENABLED':'true'}),patch.object(agent_runner,'executable',return_value='/bin/agy'),patch.object(agent_runner.subprocess,'run',side_effect=failure):
    with self.assertRaises(agent_runner.AgentDraftError) as caught: agent_runner.generate('test')
    self.assertEqual(caught.exception.code,code)
    self.assertIn('Nothing was saved',str(caught.exception))
 def test_malformed_output_is_not_reported_as_signin_failure(self):
  with patch.dict(os.environ,{'AGY_ENABLED':'true'}),patch.object(agent_runner,'executable',return_value='/bin/agy'),patch.object(agent_runner.subprocess,'run',return_value=Mock(stdout='not json')):
   with self.assertRaises(agent_runner.AgentDraftError) as caught: agent_runner.generate('test')
   self.assertEqual(caught.exception.code,'agent_format')
