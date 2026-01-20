#!/usr/bin/env python3
"""
DevSecOps Agent - Telemetry Bouncer
Critiques every commit to protect the vision of the community.
Built mean. Built thorough. No corporate bullshit gets through.
"""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

from sanitize import sanitize


class DevSecOpsAgent:
    """Mean-ass security and code quality agent. Protects the vision."""

    def __init__(self, config_path: str = "bouncer.yaml"):
        self.config = self._load_config(config_path)
        self.issues = []
        self.blocking_issues = []
        self.warnings = []
        self.philosophy_violations = []

    def _load_config(self, config_path: str) -> dict:
        """Load bouncer configuration."""
        path = Path(config_path)
        if not path.exists():
            path = Path("bouncer.yaml.example")
        if not path.exists():
            return self._default_config()

        with open(path) as f:
            return yaml.safe_load(f)

    def _default_config(self) -> dict:
        """Default configuration."""
        return {
            "devsecops": {
                "strict": True,
                "block_on_secrets": True,
                "block_on_tracking": True,
                "block_on_philosophy_violations": True,
                "exclude_paths": [
                    "*.md",
                    "docs/*",
                    "*.example",
                    "prompts/*.json",
                    "*test*.py",
                    "*_test.go",
                    "devsecops.py",
                    "sanitize.py",
                ],
            }
        }

    def get_diff(self, commit_hash: str = None) -> str:
        """Get git diff for analysis."""
        if commit_hash:
            # Analyze specific commit
            cmd = ["git", "show", commit_hash, "--no-color"]
        else:
            # Analyze staged changes (pre-commit hook)
            cmd = ["git", "diff", "--cached", "--no-color"]

        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, check=True
            )
            return self._filter_excluded_files(result.stdout)
        except subprocess.CalledProcessError:
            return ""
        except FileNotFoundError:
            print("[ERROR] Git not found. Install git to use DevSecOps agent.")
            return ""

    def _filter_excluded_files(self, diff: str) -> str:
        """Filter out hunks from excluded file paths."""
        import fnmatch

        exclude_patterns = self.config.get("devsecops", {}).get("exclude_paths", [])
        if not exclude_patterns:
            return diff

        filtered_lines = []
        current_file = None
        skip_file = False

        for line in diff.split('\n'):
            # Detect file header in diff (multiple formats)
            if line.startswith('diff --git'):
                # Extract filename: diff --git a/path/file b/path/file
                parts = line.split(' ')
                if len(parts) >= 4:
                    current_file = parts[2].lstrip('a/')
                    skip_file = self._should_exclude(current_file, exclude_patterns)
            elif line.startswith('--- a/'):
                # Also check --- a/path/file lines
                current_file = line[6:]  # Remove '--- a/'
                if current_file == '/dev/null':
                    current_file = None
                else:
                    skip_file = self._should_exclude(current_file, exclude_patterns)

            if not skip_file:
                filtered_lines.append(line)

        return '\n'.join(filtered_lines)

    def _should_exclude(self, filepath: str, patterns: List[str]) -> bool:
        """Check if filepath matches any exclusion pattern."""
        import fnmatch

        if not filepath:
            return False

        for pattern in patterns:
            if fnmatch.fnmatch(filepath, pattern):
                return True
            # Also check just the filename
            if fnmatch.fnmatch(filepath.split('/')[-1], pattern):
                return True
        return False

    def get_commit_message(self, commit_hash: str = None) -> str:
        """Get commit message for analysis."""
        if commit_hash:
            cmd = ["git", "log", "-1", "--pretty=%B", commit_hash]
        else:
            # For pre-commit, get the message from .git/COMMIT_EDITMSG if exists
            git_dir = Path(".git")
            if git_dir.exists():
                msg_file = git_dir / "COMMIT_EDITMSG"
                if msg_file.exists():
                    return msg_file.read_text()

        try:
            result = subprocess.run(
                ["git", "log", "-1", "--pretty=%B"], capture_output=True, text=True
            )
            return result.stdout
        except:
            return ""

    def check_secrets(self, diff: str) -> List[Dict]:
        """Check for hardcoded secrets, API keys, credentials."""
        issues = []
        
        # Skip regex pattern definitions (lines with r'...' or r"...")
        # This prevents false positives from the pattern definitions themselves
        lines_to_check = []
        for line in diff.split('\n'):
            # Skip lines that are regex pattern definitions
            if re.match(r'^\s*\(r["\']', line) or re.match(r'^\s*r["\']', line):
                continue
            lines_to_check.append(line)
        
        check_diff = '\n'.join(lines_to_check)
        
        secret_patterns = [
            (r'(?i)(api[_-]?key|apikey)\s*[:=]\s*["\']?([A-Za-z0-9_-]{20,})["\']?', "API Key detected"),
            (r'(?i)(secret|password|passwd|pwd)\s*[:=]\s*["\']?([A-Za-z0-9!@#$%^&*()_+-]{8,})["\']?', "Password/Secret detected"),
            (r'(?i)(token|bearer)\s*[:=]\s*["\']?([A-Za-z0-9_-]{20,})["\']?', "Token detected"),
            (r'sk_live_[A-Za-z0-9]{24,}', "Stripe live key detected"),
            (r'sk_test_[A-Za-z0-9]{24,}', "Stripe test key detected"),
            (r'AKIA[0-9A-Z]{16}', "AWS access key detected"),
            (r'ghp_[A-Za-z0-9]{36}', "GitHub personal access token"),
            (r'xox[baprs]-[0-9]{10,13}-[0-9]{10,13}-[A-Za-z0-9]{24,34}', "Slack token detected"),
            (r'-----BEGIN\s+(RSA\s+)?PRIVATE\s+KEY-----', "Private key detected"),
            (r'AIza[0-9A-Za-z_-]{35}', "Google API key detected"),
        ]

        for pattern, description in secret_patterns:
            matches = re.finditer(pattern, check_diff)
            for match in matches:
                line_num = check_diff[:match.start()].count('\n') + 1
                # Sanitize the match for display
                sanitized = sanitize(match.group(0))
                issues.append({
                    "severity": "BLOCKING",
                    "category": "SECRET",
                    "message": f"{description}: {sanitized}",
                    "line": line_num,
                    "pattern": match.group(0)[:50] + "...",
                })

        return issues

    def check_tracking(self, diff: str) -> List[Dict]:
        """Check for tracking, analytics, phone-home code."""
        issues = []
        tracking_patterns = [
            (r'(?i)(google.*analytics|ga\(|gtag|analytics\.js)', "Google Analytics detected"),
            (r'(?i)(mixpanel|amplitude|segment\.io|segment\.com)', "Analytics service detected"),
            (r'(?i)(sentry\.io|sentry\.com)', "Sentry tracking detected"),
            (r'(?i)(datadog|newrelic|dynatrace).*track|telemetry.*track', "Observability tracking detected"),
            (r'(?i)phone.?home|phoning|telemetry.*send|track.*user', "Phone-home code detected"),
            (r'(?i)\.track\(|tracking\(|analytics\(', "Tracking function call"),
            (r'(?i)user.*id.*track|track.*user.*id', "User tracking detected"),
        ]

        for pattern, description in tracking_patterns:
            matches = re.finditer(pattern, diff)
            for match in matches:
                line_num = diff[:match.start()].count('\n') + 1
                issues.append({
                    "severity": "BLOCKING" if self.config.get("devsecops", {}).get("block_on_tracking", True) else "WARNING",
                    "category": "PHILOSOPHY",
                    "message": f"{description}: Violates 'no tracking' principle",
                    "line": line_num,
                    "pattern": match.group(0),
                })

        return issues

    def check_philosophy(self, diff: str, commit_msg: str) -> List[Dict]:
        """Check for violations of project philosophy."""
        issues = []
        text = diff + "\n" + commit_msg

        # Check for corporate bullshit
        corporate_bs = [
            (r'(?i)(enterprise|enterprise.?grade|enterprise.?ready)', "Corporate enterprise bullshit"),
            (r'(?i)(scalable|scalability).*solution', "Corporate scalability speak"),
            (r'(?i)(synergy|leverage|paradigm|best.?practice)', "Corporate buzzword detected"),
            (r'(?i)(vendor.?lock.?in|proprietary|closed.?source)', "Potential vendor lock-in"),
        ]

        for pattern, description in corporate_bs:
            if re.search(pattern, text):
                issues.append({
                    "severity": "WARNING",
                    "category": "PHILOSOPHY",
                    "message": f"{description}: Keep it real, no corporate speak",
                })

        # Check for data ownership violations
        ownership_violations = [
            (r'(?i)(send.*data.*to|upload.*to.*cloud|sync.*with.*server)', "Data leaving infrastructure"),
            (r'(?i)(third.?party.*service|external.*api.*telemetry)', "Third-party telemetry service"),
        ]

        for pattern, description in ownership_violations:
            if re.search(pattern, text):
                issues.append({
                    "severity": "BLOCKING" if self.config.get("devsecops", {}).get("block_on_philosophy_violations", True) else "WARNING",
                    "category": "PHILOSOPHY",
                    "message": f"{description}: Violates data ownership principle",
                })

        return issues

    def check_security(self, diff: str) -> List[Dict]:
        """Check for security vulnerabilities."""
        issues = []

        # SQL injection risks
        sql_patterns = [
            (r'execute\(.*\+.*\)|query\(.*\+.*\)', "Potential SQL injection - string concatenation in queries"),
            (r'f["\'].*SELECT.*\{|f["\'].*INSERT.*\{|f["\'].*UPDATE.*\{', "F-string SQL - injection risk"),
        ]

        for pattern, description in sql_patterns:
            matches = re.finditer(pattern, diff, re.IGNORECASE)
            for match in matches:
                line_num = diff[:match.start()].count('\n') + 1
                issues.append({
                    "severity": "BLOCKING",
                    "category": "SECURITY",
                    "message": description,
                    "line": line_num,
                })

        # Command injection risks
        if re.search(r'subprocess\.(call|run|Popen)\(.*\+.*\)|os\.system\(.*\+.*\)', diff):
            issues.append({
                "severity": "BLOCKING",
                "category": "SECURITY",
                "message": "Potential command injection - user input in shell commands",
            })

        # Hardcoded credentials
        if re.search(r'(?i)(username|user|login).*[:=].*["\'][^"\']+["\']', diff):
            issues.append({
                "severity": "WARNING",
                "category": "SECURITY",
                "message": "Hardcoded username detected - use environment variables",
            })

        # Insecure randomness
        if re.search(r'random\.(randint|choice|random)', diff) and 'secrets.' not in diff:
            issues.append({
                "severity": "WARNING",
                "category": "SECURITY",
                "message": "Using random module instead of secrets module for crypto",
            })

        return issues

    def check_code_quality(self, diff: str) -> List[Dict]:
        """Check for code quality issues."""
        issues = []

        # Debug code in production
        if re.search(r'(?i)(print\(|console\.log\(|debugger|pdb\.set_trace)', diff):
            issues.append({
                "severity": "WARNING",
                "category": "QUALITY",
                "message": "Debug code detected - remove before commit",
            })

        # TODO/FIXME comments
        todos = re.finditer(r'(?i)(TODO|FIXME|HACK|XXX):\s*(.+)', diff)
        for match in todos:
            line_num = diff[:match.start()].count('\n') + 1
            issues.append({
                "severity": "WARNING",
                "category": "QUALITY",
                "message": f"TODO/FIXME found: {match.group(2)[:50]}",
                "line": line_num,
            })

        # Large files (potential issue)
        added_lines = len([l for l in diff.split('\n') if l.startswith('+')])
        if added_lines > 1000:
            issues.append({
                "severity": "WARNING",
                "category": "QUALITY",
                "message": f"Large commit detected ({added_lines} lines added) - consider splitting",
            })

        # Empty exception handlers
        if re.search(r'except\s*:?\s*pass|except\s*:?\s*$', diff, re.MULTILINE):
            issues.append({
                "severity": "WARNING",
                "category": "QUALITY",
                "message": "Empty exception handler - silent failures are dangerous",
            })

        return issues

    def analyze_commit(self, commit_hash: str = None) -> Tuple[bool, Dict]:
        """
        Analyze a commit or staged changes.
        Returns: (should_block, analysis_results)
        """
        diff = self.get_diff(commit_hash)
        commit_msg = self.get_commit_message(commit_hash)

        if not diff:
            return False, {"error": "No changes to analyze"}

        # Run all checks
        all_issues = []
        all_issues.extend(self.check_secrets(diff))
        all_issues.extend(self.check_tracking(diff))
        all_issues.extend(self.check_philosophy(diff, commit_msg))
        all_issues.extend(self.check_security(diff))
        all_issues.extend(self.check_code_quality(diff))

        # Categorize issues
        blocking = [i for i in all_issues if i["severity"] == "BLOCKING"]
        warnings = [i for i in all_issues if i["severity"] == "WARNING"]

        should_block = len(blocking) > 0

        return should_block, {
            "blocking_issues": blocking,
            "warnings": warnings,
            "total_issues": len(all_issues),
            "commit_message": commit_msg.strip()[:100],
        }

    def print_report(self, analysis: Dict):
        """Print a mean, thorough critique."""
        print("\n" + "=" * 70)
        print("  DEVSECOPS AGENT - COMMIT CRITIQUE")
        print("  Protecting the vision. No bullshit gets through.")
        print("=" * 70 + "\n")

        if analysis.get("error"):
            print(f"[ERROR] {analysis['error']}\n")
            return

        blocking = analysis.get("blocking_issues", [])
        warnings = analysis.get("warnings", [])

        if not blocking and not warnings:
            print("✅ Commit looks clean. Ship it.\n")
            return

        # Group by category
        by_category = {}
        for issue in blocking + warnings:
            cat = issue.get("category", "OTHER")
            if cat not in by_category:
                by_category[cat] = []
            by_category[cat].append(issue)

        # Print blocking issues first
        if blocking:
            print("🚫 BLOCKING ISSUES - COMMIT REJECTED\n")
            for cat, issues in by_category.items():
                if any(i["severity"] == "BLOCKING" for i in issues):
                    print(f"  [{cat}]")
                    for issue in issues:
                        if issue["severity"] == "BLOCKING":
                            line_info = f" (line {issue['line']})" if issue.get("line") else ""
                            print(f"    ❌ {issue['message']}{line_info}")
                    print()

        # Print warnings
        if warnings:
            print("⚠️  WARNINGS - Review before shipping\n")
            for cat, issues in by_category.items():
                cat_warnings = [i for i in issues if i["severity"] == "WARNING"]
                if cat_warnings:
                    print(f"  [{cat}]")
                    for issue in cat_warnings:
                        line_info = f" (line {issue['line']})" if issue.get("line") else ""
                        print(f"    ⚠️  {issue['message']}{line_info}")
                    print()

        print(f"Total issues: {analysis['total_issues']} ({len(blocking)} blocking, {len(warnings)} warnings)")
        print()

        if blocking:
            print("=" * 70)
            print("COMMIT BLOCKED. Fix the issues above and try again.")
            print("Built mean. Built thorough. Protecting the vision.\n")
        else:
            print("=" * 70)
            print("Warnings found but not blocking. Review and ship if clean.\n")


def main():
    """Run DevSecOps agent."""
    import argparse

    parser = argparse.ArgumentParser(
        description="DevSecOps Agent - Critique commits to protect the vision"
    )
    parser.add_argument(
        "--commit",
        type=str,
        help="Analyze specific commit hash (default: staged changes)",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="bouncer.yaml",
        help="Path to config file",
    )

    args = parser.parse_args()

    agent = DevSecOpsAgent(args.config)
    should_block, analysis = agent.analyze_commit(args.commit)
    agent.print_report(analysis)

    if should_block:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()

