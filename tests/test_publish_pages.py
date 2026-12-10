"""The day loop publishes only its own files, on top of whatever is on gh-pages now."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_day_publish_keeps_files_pushed_since_the_clone(tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "gh-pages", str(remote))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", "-q", str(remote), str(seed))
    git(seed, "checkout", "-q", "-b", "gh-pages")
    (seed / "data").mkdir()
    (seed / "data" / "status.json").write_text('{"old": 1}')
    git(seed, "add", "-A")
    git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "site data")
    git(seed, "push", "-q", "origin", "gh-pages")

    pages = tmp_path / "pages"           # the loop's morning clone
    git(tmp_path, "clone", "-q", "--depth", "1", "--branch", "gh-pages", f"file://{remote}", str(pages))

    # a late nightly publishes new charts after the loop cloned
    (seed / "data" / "detail").mkdir()
    (seed / "data" / "detail" / "NEW.json").write_text("{}")
    git(seed, "add", "-A")
    git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--amend", "-m", "site data")
    git(seed, "push", "-q", "--force", "origin", "gh-pages")

    out = tmp_path / "out"               # the loop's own files
    out.mkdir()
    (out / "status.json").write_text('{"new": 1}')
    (out / "lows-1Y.json").write_text('{"period": "1Y"}')
    subprocess.run(["bash", str(ROOT / "tools/publish_pages.sh"), str(pages), str(out)], cwd=ROOT, check=True,
                   capture_output=True, text=True)

    check = tmp_path / "check"
    git(tmp_path, "clone", "-q", "--branch", "gh-pages", f"file://{remote}", str(check))
    assert (check / "data" / "detail" / "NEW.json").exists()          # nightly's work survived
    assert (check / "data" / "status.json").read_text() == '{"new": 1}'
    assert (check / "data" / "lows-1Y.json").exists() and (check / "index.html").exists()
    assert git(check, "rev-list", "--count", "HEAD") == "1"            # still a single commit
