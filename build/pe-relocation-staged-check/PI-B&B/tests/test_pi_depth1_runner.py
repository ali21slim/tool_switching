"""Stored-data reporting and status tests. No scientific solver execution."""
import contextlib,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import run_pi_depth1_expert_pilot_v1 as pilot
class RunnerTests(unittest.TestCase):
 def test_fixed_cohort_and_missing_reports_are_read_only(self):
  cases=pilot.audit_cases();self.assertEqual(tuple(c['instance_id'] for c in cases),pilot.IDS);self.assertNotIn('phase2_full_n12_candidate005',pilot.IDS)
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   out=Path(folder);(out/'raw').mkdir();(out/'manifest.json').write_text('{}')
   with patch.object(pilot,'OUT',out),patch.object(pilot,'prepared',return_value={}),patch.object(pilot,'cases',return_value=cases),patch.object(pilot.subprocess,'Popen',side_effect=AssertionError('Report/status launched solver')),contextlib.redirect_stdout(io.StringIO()):
    pilot.report();first=pilot.sha(out/'REPORT.md');pilot.report();self.assertEqual(first,pilot.sha(out/'REPORT.md'));pilot.status()
   verification=json.loads((out/'verification.json').read_text());self.assertEqual(verification['missing_modes'],10);self.assertEqual(verification['complete_paired_cases'],0);self.assertEqual(verification['attempted_modes'],0)
 def test_report_aggregate_arithmetic(self):
  rows=[dict(status='COMPLETE',B_PI=100,V1_root_only=80,H_online=60,root_only_oracle_retention=.4,online_oracle_retention=.8),dict(status='COMPLETE',B_PI=50,V1_root_only=50,H_online=40,root_only_oracle_retention=0.,online_oracle_retention=.5),dict(status='INCOMPLETE')]
  result=pilot.summarize(rows,'fixture');self.assertEqual(result['complete'],2);self.assertEqual(result['root_only_aggregate_nodes_saved'],20);self.assertEqual(result['online_aggregate_nodes_saved'],50);self.assertEqual(result['root_only_ties'],1);self.assertEqual(result['online_wins'],2)
if __name__=='__main__':unittest.main()
