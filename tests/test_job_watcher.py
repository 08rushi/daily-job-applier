import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import job_watcher


class JobWatcherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = job_watcher.load_json(job_watcher.BASE_DIR / "profile.json")
        self.candidate_skills = set(self.profile["candidate_skills"].keys())

    def test_skill_match_excludes_below_50_percent(self) -> None:
        # 1 matched (react) out of 4 recognized (react, angular, docker, aws) => 25%
        pct, matched, missing = job_watcher.compute_skill_match(
            "React developer needed with Angular, Docker, AWS",
            self.candidate_skills,
        )
        self.assertEqual(pct, 25)
        self.assertEqual(matched, ["react"])
        self.assertEqual(missing, ["angular", "aws", "docker"])

    def test_skill_match_includes_at_or_above_50_percent(self) -> None:
        pct, matched, missing = job_watcher.compute_skill_match(
            "React.js, TypeScript, Next.js, Redux Toolkit, Tailwind CSS, Docker",
            self.candidate_skills,
        )
        self.assertGreaterEqual(pct, 50)
        self.assertIn("react", matched)
        self.assertIn("typescript", matched)
        self.assertEqual(missing, ["docker"])

    def test_salary_parser_respects_12_lpa_floor(self) -> None:
        low_lpa, _ = job_watcher.parse_salary_lpa("CTC: 6 - 9 LPA")
        high_lpa, _ = job_watcher.parse_salary_lpa("Package: 14-18 LPA")
        undisclosed, label = job_watcher.parse_salary_lpa("Competitive salary")
        self.assertEqual(low_lpa, 9.0)
        self.assertEqual(high_lpa, 18.0)
        self.assertIsNone(undisclosed)
        self.assertIn("Undisclosed", label)

    def test_evaluate_jobs_tiers_and_deduplicates(self) -> None:
        raw = [
            {
                "id": "job-bangalore",
                "title": "Frontend Developer",
                "company": "Alpha",
                "location": "Bangalore, India",
                "url": "https://example.com/1",
                "salary_text": "15 LPA",
                "description": "React, TypeScript, Redux Toolkit, REST API",
                "source": "Test",
            },
            {
                "id": "job-pune",
                "title": "React Developer",
                "company": "Beta",
                "location": "Pune, India",
                "url": "https://example.com/2",
                "salary_text": "14 LPA",
                "description": "React, TypeScript, Next.js",
                "source": "Test",
            },
            {
                "id": "job-low-salary",
                "title": "React Developer",
                "company": "Gamma",
                "location": "Remote",
                "url": "https://example.com/3",
                "salary_text": "8 LPA",
                "description": "React, TypeScript",
                "source": "Test",
            },
            {
                "id": "job-already-seen",
                "title": "React Developer",
                "company": "Delta",
                "location": "Remote",
                "url": "https://example.com/4",
                "salary_text": "18 LPA",
                "description": "React, TypeScript",
                "source": "Test",
            },
        ]
        shortlisted, stats = job_watcher.evaluate_jobs(raw, self.profile, {"job-already-seen"})
        self.assertEqual(len(shortlisted), 2)
        self.assertEqual(shortlisted[0]["id"], "job-pune")
        self.assertEqual(shortlisted[0]["tier"], 1)
        self.assertEqual(shortlisted[1]["id"], "job-bangalore")
        self.assertEqual(shortlisted[1]["tier"], 2)
        self.assertEqual(stats["skipped_salary"], 1)
        self.assertEqual(stats["skipped_seen"], 1)

    def test_role_filter_excludes_unrelated_stacks(self) -> None:
        self.assertTrue(job_watcher.matches_target_role("Senior React.js Frontend Developer", self.profile))
        self.assertTrue(job_watcher.matches_target_role("MERN Stack Developer", self.profile))
        self.assertFalse(job_watcher.matches_target_role("Senior Software Engineer - C/C++, Linux", self.profile))
        self.assertFalse(job_watcher.matches_target_role("Software Engineer - Java (Backend)", self.profile))


if __name__ == "__main__":
    unittest.main()
