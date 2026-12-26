from __future__ import annotations
import json, tempfile, unittest, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
class SafetyTests(unittest.TestCase):
 def read(self,p): return (ROOT/p).read_text(encoding="utf8")
 def test_global_safety_rules_have_unique_landing(self):
  c=self.read("CLAUDE.md")
  for x in ["01_data/rawdata/","先问用户","停下回查最早来源","编造结果","results/results.yaml","回显凭证","不执行","不自行安装","force push","原始图像","观察性研究不写因果","不静默换包、换方法或切换分析语言","必要局限、方案偏离、阴性"]: self.assertIn(x,c)
 def test_review_confidentiality_and_blind_review(self):
  c=self.read("skills/manuscript-peer-review/SKILL.md")
  for x in ["不把稿件","不尝试识别双盲作者","不联系作者"]: self.assertIn(x,c)
 def test_delivery_defaults_to_reference_and_requires_authority(self):
  r=ROOT/"skills/epi-project-audit/scripts/consulting_scaffold.R"
  with tempfile.TemporaryDirectory() as d:
   code=f'source({json.dumps(str(r))}); create_delivery_pack("x", root={json.dumps(d)})'
   subprocess.run(["Rscript","--vanilla","-e",code],check=True)
   self.assertFalse((Path(d)/"x"/"data").exists())
   code=f'source({json.dumps(str(r))}); create_delivery_pack("x", root={json.dumps(d)}, data_policy="include")'
   self.assertNotEqual(subprocess.run(["Rscript","--vanilla","-e",code],capture_output=True).returncode,0)
   code=f'source({json.dumps(str(r))}); create_delivery_pack("y", root={json.dumps(d)}, data_policy="include", data_authority="ok")'
   subprocess.run(["Rscript","--vanilla","-e",code],check=True)
   self.assertTrue((Path(d)/"y"/"data").exists())
 def test_initializer_validate_package_roundtrip(self):
  with tempfile.TemporaryDirectory() as d:
   parent=Path(d)/"skills"; parent.mkdir(); script=ROOT/"skills/epiagentkit-maintenance/scripts/init_skill.py"
   subprocess.run([sys.executable,str(script),"demo-skill","--path",str(parent)],check=True)
   skill=parent/"demo-skill"; [p.unlink() for p in skill.rglob("*") if p.is_file() and p.name != "SKILL.md"]; (skill/"SKILL.md").write_text("---\nname: demo-skill\ndescription: demo trigger\n---\n\nDo it.\n",encoding="utf8")
   q=ROOT/"skills/epiagentkit-maintenance/scripts/quick_validate.py";subprocess.run([sys.executable,str(q),str(skill)],check=True)
   z=ROOT/"skills/epiagentkit-maintenance/scripts/package_skill.py";subprocess.run([sys.executable,str(z),str(skill),d],check=True);self.assertTrue(any(Path(d).glob("*.skill")))
 def test_merged_routes_point_to_real_references(self):
  cases=json.loads((ROOT/"scripts/skill_routing_cases.json").read_text(encoding="utf8"))["cases"]
  branches={x.get("branch") for x in cases}
  for x in ["maintenance","sysu","sysu-thesis","vector","delivery","read-only"]: self.assertIn(x,branches)
if __name__=="__main__": unittest.main()

