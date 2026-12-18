import datetime
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from be_ssn_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Belgian social security number', 'Belgium social security number', 'Belgian SSN', 'INSZ', 'NISS', 'ENSS'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```python\nvalidate INSZ\n```\n~~~\ncheck NISS\n~~~')), (False, False))
        self.assertEqual(claims('We validate SSN'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.be.ssn\nstdnum.be.ssn.validate(x)', 'import stdnum.be.ssn as p\np.is_valid(x)', 'from stdnum.be import ssn as p\np.validate(x)', 'from stdnum.be.ssn import validate as v\nv(x)', 'validate_be_ssn(x)', 'is_valid_be_ssn(x)', 'check_be_ssn(x)', 'verify_be_ssn(x)', 'validate_belgian_ssn(x)', 'validate_insz(x)', 'validate_niss(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.be.ssn import validate\nvalidate = other\nvalidate(x)', 'from stdnum.be import ssn as p\np = other\np.validate(x)', 'import stdnum.be.nn\nstdnum.be.nn.validate(x)', 'import stdnum.be.bis as p\np.check_be_ssn(x)', 'from stdnum.be.eid import validate as validate_insz\nvalidate_insz(x)', 'import stdnum.be.ogm_vcs as p\np.validate(x)', 'import stdnum.us.ssn as p\np.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Belgian SSN.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.be.ssn import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'be_ssn_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-be-ssn-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Belgian SSN.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.be.ssn import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-be-ssn-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'be_ssn_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'be_ssn_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.be import ssn as m
        for name in ('validate', 'is_valid', 'compact', 'format', 'guess_type', 'get_birth_date', 'get_birth_year', 'get_birth_month', 'get_gender'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('calc_check_digit', 'info', 'split', 'mask', 'checksum', 'get_type', 'get_legal_gender'):
            self.assertFalse(hasattr(m, name))

    def test_valid(self):
        from stdnum.be import ssn as m
        for value in ('85.07.30-033 28', '85073003328', '85 07 30 033 28', ' 85073003328 ', '８５０７３００３３２８'):
            self.assertEqual(m.validate(value), '85073003328')
            self.assertTrue(m.is_valid(value))
        for value, kind, gender, date in (('85073003328', 'nn', 'M', datetime.date(1985, 7, 30)), ('98472899765', 'bis', 'M', datetime.date(1998, 7, 28)), ('17073003384', 'nn', 'M', datetime.date(2017, 7, 30)), ('01490700185', 'bis', 'M', datetime.date(2001, 9, 7)), ('85073000259', 'nn', 'F', datetime.date(1985, 7, 30))):
            self.assertEqual(m.guess_type(value), kind)
            self.assertEqual(m.get_gender(value), gender)
            self.assertEqual(m.get_birth_date(value), date)
            self.assertEqual(m.get_birth_year(value), date.year)
            self.assertEqual(m.get_birth_month(value), date.month)
        self.assertEqual(m.validate('98.47.28-997.65'), '98472899765')
        self.assertEqual(m.compact(' 85.07.30-033 28 '), '85073003328')
        for value, expected in (('85073003328', '85.07.30-033.28'), ('', '..-.'), ('abc', 'ab.c.-.'), ('123', '12.3.-.')):
            self.assertEqual(m.format(value), expected)

    def test_errors(self):
        from stdnum.be import ssn as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for exc, values in ((InvalidFormat, ('', 'abc', '85/07/30/033/28', '00000000000')), (InvalidLength, ('8507300332', '850730033280')), (InvalidChecksum, ('12345678901', '85073003329'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
                    self.assertIsNone(m.guess_type(value))
                    self.assertIsNone(m.get_gender(value))
