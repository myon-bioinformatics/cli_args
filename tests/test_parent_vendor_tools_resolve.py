"""Live resolution of parent vendor tooling (opt-in via network marker)."""
import importlib.util, re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_resolve():
    spec = importlib.util.spec_from_file_location(
        "parent_vendor_tools_resolve",
        ROOT / "scripts/parent_vendor_tools_resolve.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.mark.network
def test_resolve_parent_vendor_tools_head_matches_github_api():
    resolve = _load_resolve()
    resolved = resolve.resolve_parent_vendor_tools_head()
    assert resolved["repository"] == resolve.PARENT_REPOSITORY
    assert resolved["repository_id"] == resolve.EXPECTED_REPOSITORY_ID
    assert re.fullmatch(r"[0-9a-f]{40}", str(resolved["sha"]))


def test_resolver_uses_verified_ref_and_rejects_identity_mismatch(monkeypatch):
    resolve = _load_resolve()
    calls = []
    class IdentityError(RuntimeError):
        pass
    def verify(repo, ref, **kwargs):
        calls.append((repo, ref, kwargs))
        return {"repository": repo, "repository_id": kwargs["expected_id"], "sha": "a" * 40}
    provider = {"verified_repo_ref": verify, "Error": IdentityError}
    monkeypatch.setattr(resolve, "_identity", lambda: provider)
    assert resolve.resolve_parent_vendor_tools_head() == {
        "repository": resolve.PARENT_REPOSITORY, "repository_id": resolve.EXPECTED_REPOSITORY_ID,
        "branch": "main", "sha": "a" * 40}
    assert calls == [(resolve.PARENT_REPOSITORY, "refs/heads/main",
                      {"expected_id": resolve.EXPECTED_REPOSITORY_ID, "expected_branch": "main"})]
    def reject(*args, **kwargs):
        raise IdentityError("repository_identity_mismatch")
    provider["verified_repo_ref"] = reject
    with pytest.raises(SystemExit, match="repository_identity_mismatch"):
        resolve.resolve_parent_vendor_tools_head()


def test_missing_or_modified_provider_is_rejected_before_execution(tmp_path, monkeypatch):
    resolve = _load_resolve()
    source = tmp_path / "gh_identity.py"
    monkeypatch.setattr(resolve, "IDENTITY_SOURCE", source)
    with pytest.raises(SystemExit, match="checkout is required"):
        resolve._identity()
    source.write_text("raise AssertionError('must not execute unverified code')\n")
    with pytest.raises(SystemExit, match="digest mismatch"):
        resolve._identity()
